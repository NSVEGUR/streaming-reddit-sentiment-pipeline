"""
preprocessing/flink_job.py

PyFlink streaming job implementing a two-stage preprocessing pipeline:

    Stage 1  reddit.comments.raw      ->  reddit.comments.filtered
             (fast: placeholder/bot filter, HTML/URL strip)
             Parallelism: PARALLELISM_STAGE_1  (lower — stage is cheap)

    Stage 2  reddit.comments.filtered ->  reddit.comments.clean
             (heavy: contraction expansion, language detection, tokenisation)
             Parallelism: PARALLELISM_STAGE_2  (higher — stage is expensive)

Both stages run concurrently as independent Flink operator chains reading
from and writing to separate Kafka topics, so the fast stage is never
blocked waiting for the slow stage to finish.

Health check HTTP server runs on port 8090 so Docker can verify the job
is alive without inspecting Flink internals.
"""

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Optional

from cleaner import stage_1_fast_clean, stage_2_heavy_nlp

# ── Kafka topic names (from CONTRACTS.md) ────────────────────────────────
RAW_TOPIC      = "reddit.comments.raw"
FILTERED_TOPIC = "reddit.comments.filtered"
CLEAN_TOPIC    = "reddit.comments.clean"

# ── Consumer group IDs ────────────────────────────────────────────────────
STAGE_1_GROUP_ID = "group.preprocessing.stage1"
STAGE_2_GROUP_ID = "group.preprocessing.stage2"

# ── Parallelism (different per stage — stage 2 is ~20x heavier) ──────────
PARALLELISM_STAGE_1 = int(os.getenv("PARALLELISM_STAGE_1", "5"))
PARALLELISM_STAGE_2 = int(os.getenv("PARALLELISM_STAGE_2", "15"))

# ── Infrastructure ────────────────────────────────────────────────────────
DEFAULT_BROKER              = "kafka:9092"
DEFAULT_KAFKA_CONNECTOR_JAR = (
    "file:///opt/flink/lib/flink-sql-connector-kafka-1.17.0.jar"
)


# ── Health check server ───────────────────────────────────────────────────
class _HealthHandler(BaseHTTPRequestHandler):
    """Minimal HTTP handler — returns 200 OK for any GET request."""

    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"status": "ok", "service": "preprocessing"}')

    def log_message(self, *args) -> None:
        pass  # silence default access log noise


# ── User Defined functions ─────────────────────────────────────────────────────────
def process_stage_1(message: str) -> Optional[str]:
    """
    Flink map UDF for Stage 1.
    Deserialises the raw Kafka message, runs stage_1_fast_clean, and
    returns the intermediate result as a JSON string for the filtered topic.
    Returns None on any error so the filter step can drop the record cleanly.
    """
    try:
        raw               = json.loads(message)
        intermediate_data = stage_1_fast_clean(raw)
        return json.dumps(intermediate_data, ensure_ascii=False)
    except Exception as exc:
        print(f"[Stage 1] processing error: {exc}")
        return None


def process_stage_2(message: str) -> Optional[str]:
    """
    Flink map UDF for Stage 2.
    Deserialises the filtered intermediate record, runs stage_2_heavy_nlp,
    and returns the final Schema B JSON string for the clean topic.
    Returns None on any error so the filter step can drop the record cleanly.
    """
    try:
        intermediate_data = json.loads(message)
        final_clean_data  = stage_2_heavy_nlp(intermediate_data)
        return json.dumps(final_clean_data, ensure_ascii=False)
    except Exception as exc:
        print(f"[Stage 2] processing error: {exc}")
        return None


# ── Main Flink job ────────────────────────────────────────────────────────
def main() -> None:
    from pyflink.common import WatermarkStrategy
    from pyflink.common.restart_strategy import RestartStrategies
    from pyflink.common.serialization import SimpleStringSchema
    from pyflink.common.typeinfo import Types
    from pyflink.datastream import StreamExecutionEnvironment
    from pyflink.datastream.connectors.kafka import (
        KafkaOffsetResetStrategy,
        KafkaOffsetsInitializer,
        KafkaRecordSerializationSchema,
        KafkaSink,
        KafkaSource,
    )

    broker              = os.getenv("KAFKA_BROKER",        DEFAULT_BROKER)
    kafka_connector_jar = os.getenv("KAFKA_CONNECTOR_JAR", DEFAULT_KAFKA_CONNECTOR_JAR)

    def build_source(topic: str, group_id: str) -> KafkaSource:
        return (
            KafkaSource.builder()
            .set_bootstrap_servers(broker)
            .set_topics(topic)
            .set_group_id(group_id)
            .set_starting_offsets(
                KafkaOffsetsInitializer.committed_offsets(KafkaOffsetResetStrategy.EARLIEST)
            )
            .set_value_only_deserializer(SimpleStringSchema())
            .build()
        )

    def build_sink(topic: str) -> KafkaSink:
        return (
            KafkaSink.builder()
            .set_bootstrap_servers(broker)
            .set_record_serializer(
                KafkaRecordSerializationSchema.builder()
                .set_topic(topic)
                .set_value_serialization_schema(SimpleStringSchema())
                .build()
            )
            .build()
        )

    env = StreamExecutionEnvironment.get_execution_environment()
    env.set_python_executable("python3")


    env.enable_checkpointing(10000)
    env.set_restart_strategy(
        RestartStrategies.fixed_delay_restart(3, 10000)
    )

    if kafka_connector_jar:
        env.add_jars(kafka_connector_jar)

    # ── Stage 1: raw -> filtered ─────────────────────────────────────────
    # Lower parallelism — this stage is fast (no NLP, no regex per comment)
    (
        env.from_source(
            build_source(RAW_TOPIC, STAGE_1_GROUP_ID),
            WatermarkStrategy.no_watermarks(),
            "source-reddit-comments-raw",
        )
        .map(process_stage_1, output_type=Types.STRING())
        .set_parallelism(PARALLELISM_STAGE_1)
        .filter(lambda value: value is not None)
        .set_parallelism(PARALLELISM_STAGE_1)
        .sink_to(build_sink(FILTERED_TOPIC))
        .set_parallelism(PARALLELISM_STAGE_1)
    )

    # ── Stage 2: filtered -> clean ────────────────────────────────────────
    # Higher parallelism — contraction expansion + langdetect + tokenisation
    # makes this stage ~20x heavier than Stage 1 per comment
    (
        env.from_source(
            build_source(FILTERED_TOPIC, STAGE_2_GROUP_ID),
            WatermarkStrategy.no_watermarks(),
            "source-reddit-comments-filtered",
        )
        .map(process_stage_2, output_type=Types.STRING())
        .set_parallelism(PARALLELISM_STAGE_2)
        .filter(lambda value: value is not None)
        .set_parallelism(PARALLELISM_STAGE_2)
        .sink_to(build_sink(CLEAN_TOPIC))
        .set_parallelism(PARALLELISM_STAGE_2)
    )

    # start health check server before blocking on env.execute()
    threading.Thread(
        target=HTTPServer(("0.0.0.0", 8090), _HealthHandler).serve_forever,
        daemon=True,
    ).start()
    print(
        f"Preprocessing pipeline starting — "
        f"Stage1 parallelism={PARALLELISM_STAGE_1}, "
        f"Stage2 parallelism={PARALLELISM_STAGE_2}"
    )

    env.execute("reddit-preprocessing-pipeline")


if __name__ == "__main__":
    main()