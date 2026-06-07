import os
import json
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

BROKER = os.getenv("KAFKA_BROKER", "kafka:9092")
MODEL_PATH = os.getenv("MODEL_REGISTRY_PATH", "/models/latest")
WINDOW = int(os.getenv("WINDOW_SECONDS", "3600"))
KEYWORDS = [k.strip() for k in os.getenv("KEYWORDS", "Android,Apple").split(",")]

def process(msg):
    clean = json.loads(msg)

    # inference logic here
    # output must follow Schema C from CONTRACTS.md
    # {keyword, window_start_utc, window_end_utc,
    #  positive_count, negative_count, total_count,
    #  positive_pct, negative_pct, model_version}

    return []

def main():
    env = StreamExecutionEnvironment.get_execution_environment()
    env.set_parallelism(3)

    source = (
        KafkaSource.builder()
        .set_bootstrap_servers(BROKER)
        .set_topics("reddit.comments.clean")
        .set_group_id("group.inference")
        .set_starting_offsets(KafkaOffsetsInitializer.earliest())
        .set_value_only_deserializer(SimpleStringSchema())
        .build()
    )

    stream = env.from_source(
        source,
        WatermarkStrategy.no_watermarks(),
        "clean-source"
    )

    result_stream = (
        stream
        .flat_map(process)
        .filter(lambda x: x is not None)
    )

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
    env.execute("sentiment-inference")

if __name__ == "__main__":
    main()