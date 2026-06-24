import os
import json
from pyflink.datastream import StreamExecutionEnvironment
from pyflink.datastream.connectors.kafka import (
    KafkaSource,
    KafkaOffsetsInitializer,
)
from pyflink.common.serialization import SimpleStringSchema
from pyflink.common import WatermarkStrategy
from pyflink.common.typeinfo import Types
from pyflink.datastream.state import MapStateDescriptor
from pyflink.datastream.functions import BroadcastProcessFunction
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

from ml.inference.scoring import load_model, new_window_counts, score_clean_comment

MODEL_REGISTRY = os.getenv("MODEL_REGISTRY_PATH", "/models")
BROKER = os.getenv("KAFKA_BROKER", "localhost:9094")
WINDOW_SECONDS = int(os.getenv("WINDOW_SECONDS", "3600"))
KEYWORD_MODE = os.getenv("KEYWORD_MODE", "STATIC").upper()

KEYWORDS_DESCRIPTOR = MapStateDescriptor(
    "tracked_keywords_state", Types.STRING(), Types.STRING()
)

TRACKED_KEYWORDS = [
    k.strip() for k in os.getenv("KEYWORDS", "Android,Apple").split(",") if k.strip()
]


class SentimentInferenceBroadcastFunction(BroadcastProcessFunction):
    def __init__(self, fallback_keywords, mode):
        self.fallback_keywords = fallback_keywords
        self.mode = mode

    def open(self, runtime_context):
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
                # Fall back to default keywords until first broadcast is received
                if not active_keywords:
                    active_keywords = self.fallback_keywords

            for kafka_key, result in score_clean_comment(
                clean,
                _clf,
                _embedder,
                _model_version,
                active_keywords,
                WINDOW_SECONDS,
                _window_counts,
            ):
                yield (kafka_key, json.dumps(result, ensure_ascii=False))

        except Exception as e:
            print(f"Inference error: {e}")

    def process_broadcast_element(self, keyword_json, ctx):
        try:
            req = json.loads(keyword_json)
            new_keywords = req.get("keywords", [])
            print(f"Broadcast keywords: {new_keywords}")

            state = ctx.get_broadcast_state(KEYWORDS_DESCRIPTOR)

            old_keys = [k for k, v in state.items()]
            for k in old_keys:
                state.remove(k)

            for kw in new_keywords:
                state.put(kw, "active")
        except Exception as e:
            print(f"Error updating broadcast keywords: {e}")


def reload_model():
    global _clf, _embedder, _model_version
    print("Reloading model")
    _clf, _embedder, _model_version, _ = load_model(MODEL_REGISTRY)


_clf, _embedder, _model_version = None, None, "unknown"

# Prototype state
_window_counts = new_window_counts()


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
    env.set_parallelism(1)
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
        output_type=Types.TUPLE([Types.STRING(), Types.STRING()]),
    )

    t_env = StreamTableEnvironment.create(env)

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

    t_env.get_config().set("pipeline.name", "sentiment-inference")

    print("Submitting sentiment-inference pipeline")

    table_result = result_table.execute_insert("kafka_sink")

    # start health server before blocking wait call
    threading.Thread(
        target=HTTPServer(("0.0.0.0", 8091), _HealthHandler).serve_forever,
        daemon=True,
    ).start()

    table_result.wait()


if __name__ == "__main__":
    main()
