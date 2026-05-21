import os
import json
from pyflink.datastream import StreamExecutionEnvironment
from pyflink.datastream.connectors.kafka import (
    KafkaSource, KafkaSink,
    KafkaRecordSerializationSchema,
    KafkaOffsetsInitializer
)
from pyflink.common.serialization import SimpleStringSchema
from pyflink.common import WatermarkStrategy

BROKER = os.getenv("KAFKA_BROKER", "kafka:9092")
RAW_TOPIC = "reddit.comments.raw"
CLEAN_TOPIC = "reddit.comments.clean"
GROUP = "group.preprocessing"

# P3 - you need to fill this function
# check contracts.md for what goes in and what comes out
def clean_comment(raw):
    body = raw.get("body", "")
    
    # TODO p3 - add real tokenizer here, this is just temporary
    tokens = body.split()
    
    # TODO p3 - use langdetect library here
    lang = "en"
    
    # TODO p3 - add stemming, stopword removal, emoji handling
    
    return {
        "id": raw.get("id", ""),
        "created_utc": raw.get("created_utc", 0),
        "subreddit": raw.get("subreddit", ""),
        "language": lang,
        "tokens": tokens,
        "original_body": body   # keep original, p5 needs this for keyword matching
    }


def process(msg):
    try:
        raw = json.loads(msg)
        result = clean_comment(raw)
        return json.dumps(result, ensure_ascii=False)  # ensure_ascii false for emojis
    except Exception as e:
        print("something went wrong with this message:", e)
        return None


def main():
    env = StreamExecutionEnvironment.get_execution_environment()
    
    # 3 because we have 3 partitions in kafka for this topic
    env.set_parallelism(3)
    
    # need this jar for kafka connector, make sure its in /jars folder
    env.add_jars("file:///jars/flink-sql-connector-kafka-1.17.0.jar")

    # connect to kafka and read from raw topic
    # earliest means start from beginning, not just new messages
    source = (
        KafkaSource.builder()
        .set_bootstrap_servers(BROKER)
        .set_topics(RAW_TOPIC)
        .set_group_id(GROUP)
        .set_starting_offsets(KafkaOffsetsInitializer.earliest())
        .set_value_only_deserializer(SimpleStringSchema())
        .build()
    )

    stream = env.from_source(
        source,
        WatermarkStrategy.no_watermarks(),
        "raw-kafka-source"
    )

    # run each message through clean_comment function
    # filter removes any messages that failed processing
    cleaned = stream.map(process).filter(lambda x: x is not None)

    # send cleaned messages to reddit.comments.clean topic
    sink = (
        KafkaSink.builder()
        .set_bootstrap_servers(BROKER)
        .set_record_serializer(
            KafkaRecordSerializationSchema.builder()
            .set_topic(CLEAN_TOPIC)
            .set_value_serialization_schema(SimpleStringSchema())
            .build()
        )
        .build()
    )

    cleaned.sink_to(sink)
    env.execute("preprocessing-job")


if __name__ == "__main__":
    main()# preprocessing job
