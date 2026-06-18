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

MODEL_REGISTRY = os.getenv("MODEL_REGISTRY_PATH", "/models")
BROKER = os.getenv("KAFKA_BROKER", "localhost:9094")
WINDOW_SECONDS = int(os.getenv("WINDOW_SECONDS", "3600"))  # 1 hour default

# Fallback keywords for local testing. Final integration should update this from
# `sentiment.keyword.requests` using Flink broadcast state or an equivalent
# documented control path.
TRACKED_KEYWORDS = [
    k.strip() for k in os.getenv("KEYWORDS", "Android,Apple").split(",") if k.strip()
]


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

    # FlatMap: one clean comment → 0 or more aggregate updates.
    # Keep parallelism at 1 for this prototype. If you increase parallelism,
    # replace `_window_counts` with keyed Flink window state.
    # score_comment now emits (key, value) tuples where key is `<keyword>|<window_start_utc>`
    result_stream = stream.flat_map(
        score_comment, output_type=Types.TUPLE([Types.STRING(), Types.STRING()])
    )

    sink = (
        KafkaSink.builder()
        .set_bootstrap_servers(BROKER)
        .set_record_serializer(
            KafkaRecordSerializationSchema.builder()
            .set_topic("sentiment.results")
            .set_key_serialization_schema(SimpleStringSchema())
            .set_value_serialization_schema(SimpleStringSchema())
            .build()
        )
        .build()
    )

    result_stream.sink_to(sink)
    env.execute("sentiment-inference")


if __name__ == "__main__":
    main()

