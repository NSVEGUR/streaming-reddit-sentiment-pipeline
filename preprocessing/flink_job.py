import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Optional

from cleaner import stage_1_fast_clean, stage_2_heavy_nlp


RAW_TOPIC = "reddit.comments.raw"
FILTERED_TOPIC = "reddit.comments.filtered"
CLEAN_TOPIC = "reddit.comments.clean"
STAGE_1_GROUP_ID = "group.preprocessing.stage1"
STAGE_2_GROUP_ID = "group.preprocessing.stage2"
DEFAULT_BROKER = "kafka:9092"
DEFAULT_KAFKA_CONNECTOR_JAR = (
    "file:///opt/flink/lib/flink-sql-connector-kafka-1.17.0.jar"
)
PARALLELISM = 5


class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"status":"ok"}')

    def log_message(self, *args):
        pass


def process_stage_1(message: str) -> Optional[str]:
    try:
        raw = json.loads(message)
        intermediate_data = stage_1_fast_clean(raw)
        return json.dumps(intermediate_data, ensure_ascii=False)
    except Exception as exc:
        print(f"Stage 1 execution error: {exc}")
        return None


def process_stage_2(message: str) -> Optional[str]:
    try:
        intermediate_data = json.loads(message)
        final_clean_data = stage_2_heavy_nlp(intermediate_data)
        return json.dumps(final_clean_data, ensure_ascii=False)
    except Exception as exc:
        print(f"Stage 2 execution error: {exc}")
        return None


def main():
    from pyflink.common import WatermarkStrategy
    from pyflink.common.serialization import SimpleStringSchema
    from pyflink.common.typeinfo import Types
    from pyflink.datastream import StreamExecutionEnvironment
    from pyflink.datastream.connectors.kafka import (
        KafkaOffsetsInitializer,
        KafkaRecordSerializationSchema,
        KafkaSink,
        KafkaSource,
    )

    broker = os.getenv("KAFKA_BROKER", DEFAULT_BROKER)
    kafka_connector_jar = os.getenv("KAFKA_CONNECTOR_JAR", DEFAULT_KAFKA_CONNECTOR_JAR)

    def build_source(topic: str, group_id: str) -> KafkaSource:
        return (
            KafkaSource.builder()
            .set_bootstrap_servers(broker)
            .set_topics(topic)
            .set_group_id(group_id)
            .set_starting_offsets(KafkaOffsetsInitializer.earliest())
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
    env.set_parallelism(PARALLELISM)
    env.set_python_executable("python3")

    if kafka_connector_jar:
        env.add_jars(kafka_connector_jar)

    (
        env.from_source(
            build_source(RAW_TOPIC, STAGE_1_GROUP_ID),
            WatermarkStrategy.no_watermarks(),
            "reddit-comments-raw-source",
        )
        .map(process_stage_1, output_type=Types.STRING())
        .filter(lambda value: value is not None)
        .sink_to(build_sink(FILTERED_TOPIC))
    )

    (
        env.from_source(
            build_source(FILTERED_TOPIC, STAGE_2_GROUP_ID),
            WatermarkStrategy.no_watermarks(),
            "reddit-comments-filtered-source",
        )
        .map(process_stage_2, output_type=Types.STRING())
        .filter(lambda value: value is not None)
        .sink_to(build_sink(CLEAN_TOPIC))
    )

    threading.Thread(
        target=HTTPServer(("0.0.0.0", 8090), _HealthHandler).serve_forever,
        daemon=True,
    ).start()

    env.execute("reddit-preprocessing-pipeline")


if __name__ == "__main__":
    main()
