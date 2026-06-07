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

from cleaner import (
    clean_reddit_markup,
    replace_urls,
    expand_contractions,
    tokenize,
    detect_language,
    is_placeholder_comment
)

BROKER = os.getenv("KAFKA_BROKER", "kafka:9092")

# helper to build kafka source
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

# stage 1 - basic cleaning (fast)

def stage1_basic_clean(message: str) -> str:
    try:
        raw = json.loads(message)
        body = raw.get("body", "")

        if is_placeholder_comment(body):
            return None

        processed = clean_reddit_markup(body)
        processed = replace_urls(processed)
        processed = expand_contractions(processed)

        raw["processed_body"] = processed
        return json.dumps(raw, ensure_ascii=False)
    except Exception as e:
        print("stage1 error:", e)
        return None

# stage 2 - tokenisation (fast)
def stage2_tokenise(message: str) -> str:
    try:
        data = json.loads(message)
        body = data.get("processed_body", "")
        data["tokens"] = tokenize(body)
        return json.dumps(data, ensure_ascii=False)
    except Exception as e:
        print("stage2 error:", e)
        return None

# stage 3 - language detection (slow - runs in parallel on 5 workers)
def stage3_detect_language(message: str) -> str:
    try:
        data = json.loads(message)
        body = data.get("processed_body", "")

        return json.dumps({
            "id":            data["id"],
            "created_utc":   data["created_utc"],
            "subreddit":     data["subreddit"],
            "language":      detect_language(body),
            "tokens":        data["tokens"],
            "original_body": data["body"],
        }, ensure_ascii=False)
    except Exception as e:
        print("stage3 error:", e)
        return None


def main():
    env = StreamExecutionEnvironment.get_execution_environment()
    env.set_parallelism(5)  # matches partition count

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

    filtered_input = env.from_source(
        build_source("reddit.comments.filtered", "group.preprocessing.stage2"),
        WatermarkStrategy.no_watermarks(),
        "source-filtered"
    )

    tokenised_stream = (
        filtered_input
        .map(stage2_tokenise, output_type=Types.STRING())
        .filter(lambda x: x is not None)
    )
    tokenised_stream.sink_to(build_sink("reddit.comments.tokenised"))

    tokenised_input = env.from_source(
        build_source("reddit.comments.tokenised", "group.preprocessing.stage3"),
        WatermarkStrategy.no_watermarks(),
        "source-tokenised"
    )

    clean_stream = (
        tokenised_input
        .map(stage3_detect_language, output_type=Types.STRING())
        .filter(lambda x: x is not None)
    )
    clean_stream.sink_to(build_sink("reddit.comments.clean"))

    env.execute("reddit-preprocessing-pipeline")

if __name__ == "__main__":
    main()