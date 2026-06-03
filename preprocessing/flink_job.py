import json
import os

from cleaner import preprocess_comment

RAW_TOPIC = "reddit.comments.raw"
CLEAN_TOPIC = "reddit.comments.clean"
GROUP_ID = "group.preprocessing"

def process_message(message: str) -> str:
    try: 
        raw = json.loads(message)
        clean = preprocess_comment(raw)
        return json.dumps(clean, ensure_ascii=False)
    except Exception as exc:
        print("Skipping bad message: {}".format(exc))
        return None
    
def main():
    from pyflink.common import WatermarkStrategy 
    from pyflink.common.typeinfo import Types
    from pyflink.common.serialization import SimpleStringSchema
    from pyflink.datastream import StreamExecutionEnvironment
    from pyflink.datastream.connectors.kafka import (
        KafkaOffsetsInitializer,
        KafkaRecordSerializationSchema,
        KafkaSink,
        KafkaSource,
    )

    broker = os.getenv("KAFKA_BROKER", "localhost:9092")

    env = StreamExecutionEnvironment.get_execution_environment()
    env.set_parallelism(3)

    source = (
        KafkaSource.builder()
        .set_bootstrap_servers(broker)
        .set_topics(RAW_TOPIC)
        .set_group_id(GROUP_ID)
        .set_starting_offsets(KafkaOffsetsInitializer.earliest())
        .set_value_only_deserializer(SimpleStringSchema())
        .build()
    )

    raw_stream = env.from_source(
        source,
        WatermarkStrategy.no_watermarks(),
        "reddit-comments-raw-source",
    )

    clean_stream = raw_stream.map(process_message,output_type=Types.STRING()).filter(lambda value: value is not None)

    sink = (
        KafkaSink.builder()
        .set_bootstrap_servers(broker)
        .set_record_serializer(
            KafkaRecordSerializationSchema.builder()
            .set_topic(CLEAN_TOPIC)
            .set_value_serialization_schema(SimpleStringSchema())
            .build()
        )
        .build()
    )

    clean_stream.sink_to(sink)

    env.execute("reddit-comments-preprocessing")

if __name__ == "__main__":
    main()
