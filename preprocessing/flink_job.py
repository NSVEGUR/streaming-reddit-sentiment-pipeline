import json
import os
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
from cleaner import preprocess_comment

BROKER = os.getenv("KAFKA_BROKER", "kafka:9092")


def build_source(topic, group_id):
    return (
        KafkaSource.builder()
        .set_bootstrap_servers(BROKER)
        .set_topics(topic)
        .set_group_id(group_id)
        .set_starting_offsets(KafkaOffsetsInitializer.earliest())
        .set_value_only_deserializer(SimpleStringSchema())
        .build()
    )


def build_sink(topic):
    return (
        KafkaSink.builder()
        .set_bootstrap_servers(BROKER)
        .set_record_serializer(
            KafkaRecordSerializationSchema.builder()
            .set_topic(topic)
            .set_value_serialization_schema(SimpleStringSchema())
            .build()
        )
        .build()
    )


# stage 1 - just filter out placeholders, pass everything else through unchanged
def stage1_basic_clean(message: str) -> str:
    try:
        raw = json.loads(message)
        body = raw.get("body", "")
        if body.strip().lower() in {"[removed]", "[deleted]", ""}:
            return None
        return message
    except Exception as e:
        print("stage1 error:", e)
        return None


# stage 2 - full cleaning via cleaner.py
#eg Tokenization, lowercasing, punctuation removal, etc.
def stage2_full_clean(message: str) -> str:
    try:
        raw = json.loads(message)
        clean = preprocess_comment(raw)
        return json.dumps(clean, ensure_ascii=False)
    except Exception as e:
        print("stage2 error:", e)
        return None


def main():
    env = StreamExecutionEnvironment.get_execution_environment()
    # set parallelism to 5 for better throughput according to the new architecture
    env.set_parallelism(5)

    # stage 1 - raw -> filtered (drop placeholders)
    raw_stream = env.from_source(
        build_source("reddit.comments.raw", "group.preprocessing.stage1"),
        WatermarkStrategy.no_watermarks(),
        "source-raw"
    )

    filtered_stream = (
        raw_stream
        .map(stage1_basic_clean, output_type=Types.STRING())
        .filter(lambda x: x is not None)
    )
    filtered_stream.sink_to(build_sink("reddit.comments.filtered"))

    # stage 2 - filtered -> clean (full cleaning)
    filtered_input = env.from_source(
        build_source("reddit.comments.filtered", "group.preprocessing.stage2"),
        WatermarkStrategy.no_watermarks(),
        "source-filtered"
    )

    clean_stream = (
        filtered_input
        .map(stage2_full_clean, output_type=Types.STRING())
        .filter(lambda x: x is not None)
    )
    clean_stream.sink_to(build_sink("reddit.comments.clean"))

    env.execute("reddit-preprocessing-pipeline")


if __name__ == "__main__":
    main()