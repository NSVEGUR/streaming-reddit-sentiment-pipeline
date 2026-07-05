import os
import json
import pickle
from collections import defaultdict
from pyflink.datastream import StreamExecutionEnvironment
from pyflink.datastream.connectors.kafka import KafkaSource, KafkaOffsetsInitializer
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
from http.server import BaseHTTPRequestHandler, HTTPServer


class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"status":"ok"}')

    def log_message(self, *args):
        pass


from ml.inference.scoring import load_model, score_clean_comment

MODEL_REGISTRY = os.getenv("MODEL_REGISTRY_PATH", "/models")
BROKER = os.getenv("KAFKA_BROKER", "localhost:9094")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")
WINDOW_SECONDS = int(os.getenv("WINDOW_SECONDS", "3600"))
HOT_RELOAD_SECONDS = int(os.getenv("HOT_RELOAD_SECONDS", 5))
COMMENT_RETENTION_SECONDS = int(os.getenv("COMMENT_RETENTION_SECONDS", str(180 * 24 * 3600)))
REDIS_COMMENT_KEY_PREFIX = os.getenv("REDIS_COMMENT_KEY_PREFIX", "sentiment:comment:")
REDIS_COMMENT_TIME_KEY = os.getenv("REDIS_COMMENT_TIME_KEY", "sentiment:comments_by_time")
REDIS_CLEANUP_INTERVAL = int(os.getenv("REDIS_CLEANUP_INTERVAL", "10000"))

KEYWORD_MODE = os.getenv("KEYWORD_MODE", "STATIC").upper()

KEYWORDS_DESCRIPTOR = MapStateDescriptor(
    "tracked_keywords_state", Types.STRING(), Types.STRING()
)

# Fallback keywords for local testing
TRACKED_KEYWORDS = [
    k.strip() for k in os.getenv("KEYWORDS", "Android,Apple").split(",") if k.strip()
]


class SentimentInferenceBroadcastFunction(BroadcastProcessFunction):
    """
    High-Parallelism Inference Engine.
    Scores text and outputs raw match signals.
    """

    def __init__(self, fallback_keywords, mode):
        self.fallback_keywords = fallback_keywords
        self.mode = mode
        self.redis = None
        self.processed_count = 0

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
        try:
            import redis

            self.redis = redis.from_url(
                REDIS_URL,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=5,
            )
            self.redis.ping()
            print(f"Redis comment cache connected: {REDIS_URL}")
        except Exception as e:
            self.redis = None
            print(f"Redis comment cache unavailable - continuing without cache: {e}")

    def _cache_scored_comment(self, clean: dict, prediction: int) -> None:
        if self.redis is None:
            return

        comment_id = clean.get("id")
        created_utc = clean.get("created_utc")
        if not comment_id or created_utc is None:
            return

        try:
            created_utc = int(created_utc)
            payload = {
                "id": str(comment_id),
                "created_utc": created_utc,
                "subreddit": clean.get("subreddit") or "",
                "language": clean.get("language") or "unknown",
                "original_body": clean.get("original_body") or "",
                "tokens": clean.get("tokens") or [],
                "sentiment_label": int(prediction),
                "model_version": _model_version,
            }
            pipe = self.redis.pipeline(transaction=False)
            pipe.setex(
                f"{REDIS_COMMENT_KEY_PREFIX}{comment_id}",
                COMMENT_RETENTION_SECONDS,
                json.dumps(payload, ensure_ascii=False),
            )
            pipe.zadd(REDIS_COMMENT_TIME_KEY, {str(comment_id): created_utc})

            self.processed_count += 1
            if REDIS_CLEANUP_INTERVAL > 0 and self.processed_count % REDIS_CLEANUP_INTERVAL == 0:
                pipe.zremrangebyscore(
                    REDIS_COMMENT_TIME_KEY,
                    "-inf",
                    created_utc - COMMENT_RETENTION_SECONDS,
                )
            pipe.execute()
        except Exception as e:
            print(f"Redis comment cache write failed: {e}")

    def process_element(self, clean_json, ctx):
        """Processes each comment coming from reddit.comments.clean"""
        try:
            clean = json.loads(clean_json)
            tokens = clean.get("tokens", [])
            if not tokens:
                return

            vec = _embedder.transform_one(tokens)
            pred = int(_clf.predict([vec])[0])
            self._cache_scored_comment(clean, pred)

            if self.mode == "STATIC":
                active_keywords = self.fallback_keywords
            else:
                state = ctx.get_broadcast_state(KEYWORDS_DESCRIPTOR)
                active_keywords = [key for key, val in state.items()]
                if not active_keywords:
                    return

            body_lower = clean.get("original_body", "").lower()

            ts = clean["created_utc"]
            window_start = (ts // WINDOW_SECONDS) * WINDOW_SECONDS
            window_end = window_start + WINDOW_SECONDS

            for keyword in active_keywords:
                if keyword.lower() in body_lower:
                    # Pass raw parameters down the stream to be partitioned cleanly
                    yield (
                        keyword,
                        window_start,
                        window_end,
                        pred,
                        _model_version,
                        clean.get("subreddit") or "",
                        clean.get("original_body") or "",
                        clean.get("created_utc"),
                        clean.get("language") or "unknown",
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
        (
            keyword,
            window_start,
            window_end,
            pred,
            model_version,
            subreddit,
            original_body,
            created_utc,
            language,
        ) = value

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
    """Callback function to hot-reload global variables inside the worker."""
    global _clf, _embedder, _model_version
    print("Reloading model")
    _clf, _embedder, _model_version, _ = load_model(MODEL_REGISTRY)


# Global model state (loaded once, hot-reloaded periodically)
_clf, _embedder, _model_version = None, None, "unknown"


def _ensure_model_loaded():
    global _clf, _embedder, _model_version
    if _clf is None:
        _clf, _embedder, _model_version, metadata = load_model(MODEL_REGISTRY)
        print(
            f"Loaded model {metadata['version']} "
            f"(accuracy={metadata.get('accuracy', 'unknown')})"
        )


def main():
    env = StreamExecutionEnvironment.get_execution_environment()
    env.set_parallelism(5)
    env.add_jars("file:///opt/flink/lib/flink-sql-connector-kafka-1.17.0.jar")

    source = (
        KafkaSource.builder()
        .set_bootstrap_servers(BROKER)
        .set_topics("reddit.comments.clean")
        .set_group_id("group.inference")
        .set_starting_offsets(KafkaOffsetsInitializer.earliest())
        .set_value_only_deserializer(SimpleStringSchema())
        .build()
    )
    stream = env.from_source(source, WatermarkStrategy.no_watermarks(), "clean-source")

    keyword_source = (
        KafkaSource.builder()
        .set_bootstrap_servers(BROKER)
        .set_topics("sentiment.keyword.requests")
        .set_group_id("group.inference.keywords")
        .set_starting_offsets(KafkaOffsetsInitializer.latest())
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
                Types.STRING(),
                Types.LONG(),
                Types.LONG(),
                Types.INT(),
                Types.STRING(),
                Types.STRING(),
                Types.STRING(),
                Types.LONG(),
                Types.STRING(),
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

