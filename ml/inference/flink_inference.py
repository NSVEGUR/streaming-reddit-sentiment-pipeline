import os
import json
import pickle
from collections import defaultdict
from pyflink.datastream import StreamExecutionEnvironment
from pyflink.datastream.connectors.kafka import KafkaSource, KafkaOffsetsInitializer, KafkaOffsetResetStrategy
from pyflink.common.restart_strategy import RestartStrategies
from pyflink.common.serialization import SimpleStringSchema
from pyflink.common import WatermarkStrategy
from pyflink.common.typeinfo import Types
from pyflink.datastream.state import (
    MapStateDescriptor,
    ValueStateDescriptor,
)
from pyflink.datastream.functions import (
    BroadcastProcessFunction,
    KeyedProcessFunction,
)
from pyflink.table import StreamTableEnvironment
import time
import threading
import queue
import subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer
from rapidfuzz import process, fuzz


class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"status":"ok"}')

    def log_message(self, *args):
        pass

from ml.inference.scoring import load_model

MODEL_REGISTRY = os.getenv("MODEL_REGISTRY_PATH", "/models")
BROKER = os.getenv("KAFKA_BROKER", "localhost:9094")
WINDOW_SECONDS = int(os.getenv("WINDOW_SECONDS", "3600"))
HOT_RELOAD_SECONDS = int(os.getenv("HOT_RELOAD_SECONDS", 5))

KEYWORD_MODE = os.getenv("KEYWORD_MODE", "STATIC").upper()

KEYWORDS_DESCRIPTOR = MapStateDescriptor(
    "tracked_keywords_state", Types.STRING(), Types.STRING()
)

# Fallback keywords for local testing
TRACKED_KEYWORDS = [
    k.strip() for k in os.getenv("KEYWORDS", "Android,Apple").split(",") if k.strip()
]


def keyword_matches(keyword: str, body_lower: str, body_words: list) -> bool:
    kw_lower = keyword.lower()
    
    # Multi-word handling
    if " " in kw_lower:
        return fuzz.partial_ratio(kw_lower, body_lower) >= 85
    
    # Strict exact matching for very short keywords
    if len(kw_lower) < 5:
        return kw_lower in body_words

    # Fuzzy matching for longer single words
    return bool(
        process.extract(kw_lower, body_words, scorer=fuzz.ratio, score_cutoff=85)
    )

class SentimentInferenceBroadcastFunction(BroadcastProcessFunction):
    """
    High-Parallelism Inference Engine.
    Scores text and outputs raw match signals.
    """

    def __init__(self, fallback_keywords, mode):
        self.fallback_keywords = fallback_keywords
        self.mode = mode

    def open(self, runtime_context):
        """
        Runs once inside the TaskManager Python worker process when it boots up. This is where the model-hot-reload thread is launched.
        """
        _ensure_model_loaded()

        def watch_loop():
            current = _model_version
            print(f"Model watcher started at {current}")
            while True:
                time.sleep(5)
                try:
                    meta_path = os.path.join(MODEL_REGISTRY, "latest", "metadata.json")
                    if os.path.exists(meta_path):
                        with open(meta_path) as f:
                            latest = json.load(f)["version"]
                        if latest != current:
                            print(f"New model version found: {current} -> {latest}")
                            reload_model()
                            current = latest
                except Exception as e:
                    print(f"Error checking model registry: {e}")

        watcher_thread = threading.Thread(target=watch_loop, daemon=True)
        watcher_thread.start()

    def process_element(self, clean_json, ctx):
        """Processes each comment coming from reddit.comments.clean"""
        if not _model_ready:
            return
        
        try:
            clean = json.loads(clean_json)
            tokens = clean.get("tokens", [])
            if not tokens:
                return

            if self.mode == "STATIC":
                active_keywords = self.fallback_keywords
            else:
                state = ctx.get_broadcast_state(KEYWORDS_DESCRIPTOR)
                active_keywords = [key for key, val in state.items()]
                if not active_keywords:
                    return


            body_lower = clean.get("original_body", "").lower()
            body_words = body_lower.split()
            matched_keywords = [
                kw for kw in active_keywords
                if keyword_matches(kw, body_lower, body_words)
            ]
            if not matched_keywords:
                return

            vec = _embedder.transform_one(tokens)
            pred = _clf.predict([vec])[0]

            ts = clean["created_utc"]
            window_start = (ts // WINDOW_SECONDS) * WINDOW_SECONDS
            window_end = window_start + WINDOW_SECONDS

            subreddit = clean.get("subreddit") or ""
            original_body = clean.get("original_body") or ""
            language = clean.get("language") or "unknown"

            for keyword in matched_keywords:
                # Pass raw parameters down the stream to be partitioned cleanly
                yield (
                    keyword, window_start, window_end, int(pred), _model_version,
                    subreddit, original_body, ts, language,
                )

        except Exception as e:
            print(f"Inference error: {e}")

    def process_broadcast_element(self, keyword_json, ctx):
        """Processes live dashboard adjustments from sentiment.keyword.requests"""
        try:
            req = json.loads(keyword_json)
            new_keywords = req.get("keywords", [])
            print(f"🔄 Broadcast received! Updating keywords to: {new_keywords}")
            state = ctx.get_broadcast_state(KEYWORDS_DESCRIPTOR)
            old_keys = [k for k, v in state.items()]
            for k in old_keys:
                state.remove(k)
            for kw in new_keywords:
                state.put(kw, "active")
        except Exception as e:
            print(f"Error updating broadcast keywords: {e}")


class WindowAggregateFunction(KeyedProcessFunction):
    """
    Thread-Safe State Aggregator.
    Flink shuffles data so the same key always lands here. Keeps score via fault-tolerant ValueState.
    """

    def __init__(self):
        self.counts_state = None

    def open(self, runtime_context):
        # State schema tracks a tuple of: (positive_count, negative_count)
        descriptor = ValueStateDescriptor(
            "window_counts", Types.TUPLE([Types.INT(), Types.INT()])
        )
        self.counts_state = runtime_context.get_state(descriptor)

    def process_element(self, value, ctx):
        keyword, window_start, window_end, pred, model_version, subreddit, original_body, created_utc, language = value

        # Fetch current state metrics safely from Flink memory storage
        current_counts = self.counts_state.value()
        if current_counts is None:
            current_counts = (0, 0)

        positive, negative = current_counts
        if pred == 1:
            positive += 1
        else:
            negative += 1

        # Commit updated state metrics back into Flink's managed state engine
        self.counts_state.update((positive, negative))

        total = positive + negative
        positive_pct = round(positive / total * 100, 1)

        result = {
            "keyword": keyword,
            "window_start_utc": window_start,
            "window_end_utc": window_end,
            "positive_count": positive,
            "negative_count": negative,
            "total_count": total,
            "positive_pct": positive_pct,
            "negative_pct": round(100.0 - positive_pct, 1),
            "model_version": model_version,
            "subreddit": subreddit,
            "original_body": original_body,
            "created_utc": created_utc,
            "language": language,
        }

        kafka_key = f"{keyword}|{window_start}"
        yield (kafka_key, json.dumps(result, ensure_ascii=False))


def reload_model():
    """Callback function to hot-reload global variables inside the worker safely."""
    global _clf, _embedder, _model_version
    print("New model deployment detected. Attempting to hot-reload...")
    try:
        # Load to temporary variables first to prevent blowing up the current active stream model
        new_clf, new_embedder, new_version, _ = load_model(MODEL_REGISTRY)
        
        _clf = new_clf
        _embedder = new_embedder
        _model_version = new_version
        print(f"Model successfully hot-reloaded to version: {_model_version}")
    except Exception as e:
        print(f"Failed to hot-reload new model. Keeping previous version ({_model_version}). Error: {e}")


# Global model state (loaded once, hot-reloaded periodically)
_clf, _embedder, _model_version = None, None, "unknown"
_model_ready = False


def _ensure_model_loaded():
    global _clf, _model_ready
    
    # If already loaded or already initializing, don't spin up another thread
    if _clf is not None or threading.current_thread().name == "initial-model-loader":
        return

    def bootstrap_loop():
        global _clf, _embedder, _model_version, _model_ready
        while _clf is None:
            try:
                print(f"🔄 [Background] Checking model registry at {MODEL_REGISTRY}...")
                _clf, _embedder, _model_version, metadata = load_model(MODEL_REGISTRY)
                _model_ready = True
                print(
                    f"✅ [Background] Successfully loaded model {metadata['version']} "
                    f"(accuracy={metadata.get('accuracy', 'unknown')})"
                )
            except Exception as e:
                print(f"⚠️ [Background] Model registry not ready ({e}). Retrying in 10 seconds...")
                time.sleep(10)

    # Launch it off the main gRPC thread
    t = threading.Thread(target=bootstrap_loop, daemon=True, name="initial-model-loader")
    t.start()



DASHBOARD_BACKEND_URL = os.getenv("DASHBOARD_BACKEND_URL", "http://dashboard-backend:8000")


def _report_backfill_status(keyword: str, status: str) -> None:
    import urllib.request

    try:
        req = urllib.request.Request(
            f"{DASHBOARD_BACKEND_URL}/api/backfill-status",
            data=json.dumps({"keyword": keyword, "status": status}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=5)
    except Exception as exc:
        print(f"Failed to report backfill status for {keyword!r}: {exc}")


_backfill_queue: "queue.Queue[tuple[str, object]]" = queue.Queue()
_backfill_ack_queue: "queue.Queue[object]" = queue.Queue()


def _backfill_worker():
    # Runs backfill jobs one at a time, off the Kafka poll loop. A single
    # keyword's bounded scan over the full clean topic can take well over
    # librdkafka's default max.poll.interval.ms (5 min) - running it inline
    # in _backfill_listener()'s poll loop previously starved that loop long
    # enough for the consumer to be kicked from its group mid-scan, silently
    # killing all future backfill requests until the container restarted.
    while True:
        keyword, msg = _backfill_queue.get()
        print(f"Backfill requested for {keyword!r} - running bounded job")
        try:
            child_env = dict(os.environ)
            child_env["PYFLINK_GATEWAY_DISABLED"] = "false"
            subprocess.run(
                [
                    "python3", "/app/ml/inference/backfill_job.py",
                    "--keyword", keyword,
                ],
                check=True,
                timeout=3600,
                env=child_env,
            )
            print(f"Backfill job for {keyword!r} finished")
            _report_backfill_status(keyword, "done")
        except Exception as exc:
            print(f"Backfill submission for {keyword!r} failed: {exc}")
            _report_backfill_status(keyword, "failed")
        finally:
            _backfill_ack_queue.put(msg)


def _backfill_listener():
    try:
        from confluent_kafka import Consumer, KafkaError
    except ImportError:
        print("confluent_kafka not installed - backfill listener thread exiting")
        return

    consumer = Consumer({
        "bootstrap.servers": BROKER,
        "group.id": "ml-inference-backfill-trigger",
        "enable.auto.commit": False,
        "auto.offset.reset": "earliest",
    })
    try:
        consumer.subscribe(["sentiment.backfill.requests"])
    except Exception as exc:
        print(f"Backfill listener subscribe failed ({exc}) - thread exiting")
        return

    threading.Thread(target=_backfill_worker, daemon=True, name="backfill-worker").start()

    print("Backfill listener ready on sentiment.backfill.requests")
    while True:
        while True:
            try:
                done_msg = _backfill_ack_queue.get_nowait()
            except queue.Empty:
                break
            consumer.commit(done_msg, asynchronous=True)

        msg = consumer.poll(timeout=1.0)
        if msg is None:
            continue
        if msg.error():
            if msg.error().code() != KafkaError._PARTITION_EOF:
                print(f"Backfill listener error: {msg.error()}")
            continue

        try:
            request = json.loads(msg.value().decode("utf-8"))
            keyword = request["keyword"]
        except Exception as exc:
            print(f"Bad backfill request message: {exc}")
            consumer.commit(msg, asynchronous=True)
            continue

        _backfill_queue.put((keyword, msg))


def main():
    threading.Thread(target=_backfill_listener, daemon=True, name="backfill-listener").start()
    threading.Thread(
        target=HTTPServer(("0.0.0.0", 8091), _HealthHandler).serve_forever,
        daemon=True,
    ).start()

    env = StreamExecutionEnvironment.get_execution_environment()
    env.set_parallelism(int(os.getenv("INFERENCE_PARALLELISM", "5")))

    env.enable_checkpointing(10000)
    env.set_restart_strategy(
        RestartStrategies.fixed_delay_restart(60, 10000)
    )

    env.add_jars("file:///opt/flink/lib/flink-sql-connector-kafka-1.17.0.jar")

    source = (
        KafkaSource.builder()
        .set_bootstrap_servers(BROKER)
        .set_topics("reddit.comments.clean")
        .set_group_id("group.inference")
        .set_starting_offsets(
            KafkaOffsetsInitializer.committed_offsets(KafkaOffsetResetStrategy.EARLIEST)
        )
        .set_value_only_deserializer(SimpleStringSchema())
        .build()
    )
    stream = env.from_source(source, WatermarkStrategy.no_watermarks(), "clean-source")

    keyword_source = (
        KafkaSource.builder()
        .set_bootstrap_servers(BROKER)
        .set_topics("sentiment.keyword.requests")
        .set_group_id("group.inference.keywords")
        .set_starting_offsets(KafkaOffsetsInitializer.earliest())
        .set_value_only_deserializer(SimpleStringSchema())
        .build()
    )
    keyword_stream = env.from_source(
        keyword_source, WatermarkStrategy.no_watermarks(), "keyword-source"
    )
    broadcast_keyword_stream = keyword_stream.broadcast(KEYWORDS_DESCRIPTOR)

    # Emit raw match signals from the parallel evaluation phase
    raw_matches = stream.connect(broadcast_keyword_stream).process(
        SentimentInferenceBroadcastFunction(TRACKED_KEYWORDS, mode=KEYWORD_MODE),
        output_type=Types.TUPLE(
            [
                Types.STRING(), Types.LONG(), Types.LONG(), Types.INT(), Types.STRING(),
                Types.STRING(), Types.STRING(), Types.LONG(), Types.STRING(),
            ]
        ),
    )

    # Group the stream logically by (keyword, window_start_utc)
    keyed_stream = raw_matches.key_by(lambda x: (x[0], x[1]))

    # Process calculations statefully using Flink-managed memory slots
    result_stream = keyed_stream.process(
        WindowAggregateFunction(),
        output_type=Types.TUPLE([Types.STRING(), Types.STRING()]),
    )

    # Setup Table API sink
    t_env = StreamTableEnvironment.create(env)
    t_env.get_config().set("pipeline.name", "sentiment-inference")

    t_env.execute_sql(f"""
        CREATE TABLE kafka_sink (
            key_str STRING,
            value_str STRING
        ) WITH (
            'connector' = 'kafka',
            'topic' = 'sentiment.results',
            'properties.bootstrap.servers' = '{BROKER}',
            'key.format' = 'raw',
            'key.fields' = 'key_str',
            'value.format' = 'raw',
            'value.fields-include' = 'EXCEPT_KEY'
        )
    """)

    result_table = t_env.from_data_stream(result_stream).alias("key_str", "value_str")

    print("Submitting scaled sentiment-inference pipeline with cluster KeyedState")
    table_result = result_table.execute_insert("kafka_sink")
    table_result.wait()


if __name__ == "__main__":
    main()




