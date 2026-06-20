import os
import json
import pickle
import numpy as np
from collections import defaultdict
from datetime import datetime, timezone
from pyflink.datastream import StreamExecutionEnvironment
from pyflink.datastream.connectors.kafka import (
    KafkaSource,
    KafkaSink,
    KafkaRecordSerializationSchema,
    KafkaOffsetsInitializer,
)
from pyflink.common.serialization import SimpleStringSchema
from pyflink.common import WatermarkStrategy
from pyflink.common.typeinfo import Types
from pyflink.datastream.state import MapStateDescriptor
from pyflink.datastream.functions import BroadcastProcessFunction
from pyflink.common.serialization import SerializationSchema
from pyflink.table import StreamTableEnvironment
import time
import threading

MODEL_REGISTRY = os.getenv("MODEL_REGISTRY_PATH", "/models")
BROKER = os.getenv("KAFKA_BROKER", "localhost:9094")
WINDOW_SECONDS = int(os.getenv("WINDOW_SECONDS", "3600"))  # 1 hour default
# Mode selection: STATIC (use defaults only) or DYNAMIC (use kafka topic starting empty)
KEYWORD_MODE = os.getenv("KEYWORD_MODE", "STATIC").upper()

KEYWORDS_DESCRIPTOR = MapStateDescriptor(
    "tracked_keywords_state", Types.STRING(), Types.STRING()
)

# Fallback keywords for local testing. Final integration should update this from
# `sentiment.keyword.requests` using Flink broadcast state or an equivalent
# documented control path.
TRACKED_KEYWORDS = [
    k.strip() for k in os.getenv("KEYWORDS", "Android,Apple").split(",") if k.strip()
]


class SentimentInferenceBroadcastFunction(BroadcastProcessFunction):
    def __init__(self, fallback_keywords, mode):
        self.fallback_keywords = fallback_keywords
        self.mode = mode

    def open(self, runtime_context):
        """
        Runs once inside the TaskManager Python worker process when it boots up. This is the thread is launched.
        """
        # 1. Ensure the base model is initially loaded when worker starts
        _ensure_model_loaded()

        # 2. Define the watch function locally or import it
        def watch_loop():
            current = _model_version
            print(
                f"👀 Background Model Watcher started thread. Tracking version: {current}"
            )
            while True:
                # 💡 TIP: Set to 5 seconds for local testing so you don't wait a full minute!
                time.sleep(5)
                try:
                    meta_path = os.path.join(MODEL_REGISTRY, "latest", "metadata.json")
                    if os.path.exists(meta_path):
                        with open(meta_path) as f:
                            latest = json.load(f)["version"]
                        if latest != current:
                            print(
                                f"🔔 New model version detected on disk: {current} → {latest}!"
                            )
                            reload_model()
                            current = latest
                except Exception as e:
                    print(f"Error checking model registry: {e}")

        # 3. Spin up the watcher loop inside a daemon thread
        # (Daemon means it will automatically close down cleanly when Flink stops the job)
        watcher_thread = threading.Thread(target=watch_loop, daemon=True)
        watcher_thread.start()

    def process_element(self, clean_json, ctx):
        """Processes each comment coming from reddit.comments.clean"""
        try:
            clean = json.loads(clean_json)
            tokens = clean.get("tokens", [])
            if not tokens:
                return

            # --- STRICT MODE FILTERING ---
            if self.mode == "STATIC":
                # Only use your hardcoded defaults
                active_keywords = self.fallback_keywords
            else:
                # DYNAMIC MODE: Read exclusively from Broadcast State
                state = ctx.get_broadcast_state(KEYWORDS_DESCRIPTOR)
                active_keywords = [key for key, val in state.items()]

                # If nothing has been published yet, active_keywords is empty.
                # We exit early because we have no words to track!
                if not active_keywords:
                    return
            # -----------------------------

            # Score the comment
            vec = _embedder.transform_one(tokens)
            pred = _clf.predict([vec])[0]
            body_lower = clean.get("original_body", "").lower()

            ts = clean["created_utc"]
            window_start = (ts // WINDOW_SECONDS) * WINDOW_SECONDS
            window_end = window_start + WINDOW_SECONDS

            for keyword in active_keywords:
                if keyword.lower() in body_lower:
                    state_key = (keyword, window_start)
                    if pred == 1:
                        _window_counts[state_key]["positive"] += 1
                    else:
                        _window_counts[state_key]["negative"] += 1

                    positive = _window_counts[state_key]["positive"]
                    negative = _window_counts[state_key]["negative"]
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
                        "model_version": _model_version,
                        "subreddit": clean.get("subreddit", None),
                        "original_body": clean.get("original_body", None),
                        "created_utc": clean.get("created_utc", None),
                    }
                    kafka_key = f"{keyword}|{window_start}"
                    yield (kafka_key, json.dumps(result, ensure_ascii=False))

        except Exception as e:
            print(f"Inference error: {e}")

    def process_broadcast_element(self, keyword_json, ctx):
        """Processes live dashboard adjustments from sentiment.keyword.requests"""
        try:
            req = json.loads(keyword_json)
            new_keywords = req.get("keywords", [])
            print(f"🔄 Broadcast received! Updating keywords to: {new_keywords}")

            state = ctx.get_broadcast_state(KEYWORDS_DESCRIPTOR)

            # Clear old keywords out of state
            old_keys = [k for k, v in state.items()]
            for k in old_keys:
                state.remove(k)

            # Store new ones
            for kw in new_keywords:
                state.put(kw, "active")
        except Exception as e:
            print(f"Error updating broadcast keywords: {e}")


def load_model(registry: str):
    """Load model and vectorizer from the latest version."""
    latest = os.path.join(registry, "latest")
    with open(os.path.join(latest, "model.pkl"), "rb") as f:
        clf = pickle.load(f)
    with open(os.path.join(latest, "vectorizer.pkl"), "rb") as f:
        embedder = pickle.load(f)
    with open(os.path.join(latest, "metadata.json")) as f:
        meta = json.load(f)
    print(f"Loaded model {meta['version']} (accuracy={meta['accuracy']})")
    return clf, embedder, meta["version"]


def reload_model():
    """Callback function to hot-reload global variables inside the worker."""
    global _clf, _embedder, _model_version
    print("🔄 Hot-reloading model components into worker memory...")
    _clf, _embedder, _model_version = load_model(MODEL_REGISTRY)


# Global model state (loaded once, hot-reloaded periodically)
_clf, _embedder, _model_version = None, None, "unknown"

# Prototype aggregate state. Keep Flink parallelism at 1 while using this
# in-memory version. The production-quality version should use keyed Flink
# window state, but this still emits valid Schema C aggregate updates.
_window_counts = defaultdict(lambda: {"positive": 0, "negative": 0})


def _ensure_model_loaded():
    global _clf, _embedder, _model_version
    if _clf is None:
        _clf, _embedder, _model_version = load_model(MODEL_REGISTRY)


def score_comment(clean_json: str) -> list[tuple[str, str]]:
    """
    Returns Schema C aggregate-update JSON strings.
    A single comment can update multiple keyword/window aggregates.
    """
    _ensure_model_loaded()
    try:
        clean = json.loads(clean_json)
        tokens = clean.get("tokens", [])
        if not tokens:
            return []

        # Score the comment
        vec = _embedder.transform_one(tokens)
        pred = _clf.predict([vec])[0]  # 0 = negative, 1 = positive
        body_lower = clean.get("original_body", "").lower()

        results = []
        ts = clean["created_utc"]
        window_start = (ts // WINDOW_SECONDS) * WINDOW_SECONDS
        window_end = window_start + WINDOW_SECONDS

        for keyword in TRACKED_KEYWORDS:
            if keyword.lower() in body_lower:
                state_key = (keyword, window_start)
                if pred == 1:
                    _window_counts[state_key]["positive"] += 1
                else:
                    _window_counts[state_key]["negative"] += 1

                positive = _window_counts[state_key]["positive"]
                negative = _window_counts[state_key]["negative"]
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
                    "model_version": _model_version,
                }
                # Kafka message key must be `<keyword>|<window_start_utc>` per Schema C
                key = f"{keyword}|{window_start}"
                results.append((key, json.dumps(result, ensure_ascii=False)))
        return results

    except Exception as e:
        print(f"Inference error: {e}")
        return []


def main():
    env = StreamExecutionEnvironment.get_execution_environment()
    env.set_parallelism(1)  # keep at 1 for now; increase after testing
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

    result_stream = stream.connect(broadcast_keyword_stream).process(
        SentimentInferenceBroadcastFunction(TRACKED_KEYWORDS, mode=KEYWORD_MODE),
        # 🔄 Updated from Types.STRING() to a Tuple of Strings
        output_type=Types.TUPLE([Types.STRING(), Types.STRING()]),
    )

    # FlatMap: one clean comment → 0 or more aggregate updates.
    # Keep parallelism at 1 for this prototype. If you increase parallelism,
    # replace `_window_counts` with keyed Flink window state.
    # score_comment now emits (key, value) tuples where key is `<keyword>|<window_start_utc>`

    # result_stream = stream.flat_map(
    #     score_comment, output_type=Types.TUPLE([Types.STRING(), Types.STRING()])
    # )

    sink = (
        KafkaSink.builder()
        .set_bootstrap_servers(BROKER)
        .set_record_serializer(
            KafkaRecordSerializationSchema.builder()
            .set_topic("sentiment.results")
            .set_value_serialization_schema(SimpleStringSchema())
            .build()
        )
        .build()
    )

    result_stream.sink_to(sink)

    # 1. Initialize the Table Environment alongside your stream environment
    t_env = StreamTableEnvironment.create(env)

    # 2. Declare your Kafka Sink Table using SQL.
    # Flink SQL's 'raw' format takes strings and writes them directly to Kafka as raw bytes.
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

    # 3. Turn your DataStream tuple into a Table and map fields to your SQL columns
    result_table = t_env.from_data_stream(result_stream).alias("key_str", "value_str")

    t_env.get_config().set("pipeline.name", "sentiment-inference")

    # 4. Write out to Kafka and trigger execution
    print("🚀 Submitting sentiment-inference pipeline with Keyed partitioning...")

    table_result = result_table.execute_insert("kafka_sink")
    table_result.wait()

    # NOTE: Remove `env.execute()` from the very bottom of your script.
    # `execute_insert()` handles the pipeline execution automatically!

    # env.execute("sentiment-inference")


if __name__ == "__main__":
    main()

