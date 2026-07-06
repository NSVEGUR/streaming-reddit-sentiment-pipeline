import argparse
import json

from rapidfuzz import process, fuzz

from pyflink.common import WatermarkStrategy
from pyflink.common.serialization import SimpleStringSchema
from pyflink.common.typeinfo import Types
from pyflink.datastream import StreamExecutionEnvironment
from pyflink.datastream.connectors.kafka import KafkaOffsetsInitializer, KafkaSource
from pyflink.datastream.functions import ProcessFunction
from pyflink.table import StreamTableEnvironment

import ml.inference.flink_inference as fi
from ml.inference.flink_inference import WindowAggregateFunction

BROKER = fi.BROKER
WINDOW_SECONDS = fi.WINDOW_SECONDS


class SingleKeywordScoreFunction(ProcessFunction):
    """Scores reddit.comments.clean against exactly one keyword - the
    one-time historical scan for a newly-added keyword, not the live
    multi-keyword broadcast path in flink_inference.py.
    """

    def __init__(self, keyword: str):
        self.keyword = keyword

    def open(self, runtime_context):
        fi._ensure_model_loaded()

    def process_element(self, clean_json, ctx):
        try:
            clean = json.loads(clean_json)
            tokens = clean.get("tokens", [])
            if not tokens:
                return

            body_lower = clean.get("original_body", "").lower()

            if not process.extract(
                self.keyword.lower(), body_lower.split(), scorer=fuzz.ratio, score_cutoff=85
            ):
                return

            vec = fi._embedder.transform_one(tokens)
            pred = fi._clf.predict([vec])[0]

            ts = clean["created_utc"]
            window_start = (ts // WINDOW_SECONDS) * WINDOW_SECONDS
            window_end = window_start + WINDOW_SECONDS

            subreddit = clean.get("subreddit") or ""
            original_body = clean.get("original_body") or ""
            language = clean.get("language") or "unknown"

            yield (
                self.keyword, window_start, window_end, int(pred), fi._model_version,
                subreddit, original_body, ts, language,
            )
        except Exception as e:
            print(f"Backfill scoring error: {e}")


def run(keyword: str) -> None:
    env = StreamExecutionEnvironment.get_execution_environment()
    env.set_parallelism(5)
    env.add_jars("file:///opt/flink/lib/flink-sql-connector-kafka-1.17.0.jar")

    source = (
        KafkaSource.builder()
        .set_bootstrap_servers(BROKER)
        # Each keyword gets its own consumer group so its one-time scan never
        # shares/steals committed offsets with any other job.
        .set_group_id(f"group.backfill.{keyword}")
        .set_topics("reddit.comments.clean")
        .set_starting_offsets(KafkaOffsetsInitializer.earliest())
        # Bounded at the current end offset - the job terminates on its own
        # once it catches up, no manual watermark/high-water-mark bookkeeping
        # needed.
        .set_bounded(KafkaOffsetsInitializer.latest())
        .set_value_only_deserializer(SimpleStringSchema())
        .build()
    )
    stream = env.from_source(
        source, WatermarkStrategy.no_watermarks(), f"backfill-source-{keyword}"
    )

    matches = stream.process(
        SingleKeywordScoreFunction(keyword),
        output_type=Types.TUPLE(
            [
                Types.STRING(), Types.LONG(), Types.LONG(), Types.INT(), Types.STRING(),
                Types.STRING(), Types.STRING(), Types.LONG(), Types.STRING(),
            ]
        ),
    )

    keyed_stream = matches.key_by(lambda x: (x[0], x[1]))
    result_stream = keyed_stream.process(
        WindowAggregateFunction(),
        output_type=Types.TUPLE([Types.STRING(), Types.STRING()]),
    )

    t_env = StreamTableEnvironment.create(env)
    t_env.get_config().set("pipeline.name", f"sentiment-backfill-{keyword}")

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

    print(f"Running bounded backfill scan for keyword={keyword!r}")
    table_result = result_table.execute_insert("kafka_sink")
    try:
        table_result.wait()
    except Exception as exc:
        print(f"table_result.wait() raised during teardown (ignored): {exc}")
    print(f"Backfill scan finished for keyword={keyword!r}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--keyword", required=True)
    args = parser.parse_args()
    run(args.keyword)


if __name__ == "__main__":
    main()
