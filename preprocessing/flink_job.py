# importing required libraries
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Optional


class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"status":"ok"}')

    def log_message(self, *args):
        pass

# P3 preprocessing logic to convert Schema A dictionaries to Schema B dictionaries
from cleaner import preprocess_comment

# kafka topics from CONTRACTS.md
# P1 writes raw Reddit comments to RAW_TOPIC
# P3 reads RAW_TOPIC, applies preprocessing, and writes Schema B to CLEAN_TOPIC for P5
RAW_TOPIC = "reddit.comments.raw"
CLEAN_TOPIC = "reddit.comments.clean"
GROUP_ID = "group.preprocessing"

# defaults for Docker/Flink. Override KAFKA_BROKER with localhost:9094 when running locally
DEFAULT_BROKER = "kafka:9092"
DEFAULT_KAFKA_CONNECTOR_JAR = "file:///opt/flink/lib/flink-sql-connector-kafka-1.17.0.jar"

# converting one raw Kafka message from Schema A JSON into Schema B JSON
# bad messages return None and are filtered out before writing to Kafka
def process_message(message: str) -> Optional[str]:
    try: 
        raw = json.loads(message)
        clean = preprocess_comment(raw)
        return json.dumps(clean, ensure_ascii=False)
    except Exception as exc:
        print("Skipping bad message: {}".format(exc))
        return None
    
def main():
    # importing PyFlink here so local cleaner tests can run without Flink installed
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

    # using Kafka/Flink settings from envt variables
    # if they are not set, using Docker defaults defined above
    broker = os.getenv("KAFKA_BROKER", DEFAULT_BROKER)
    kafka_connector_jar = os.getenv("KAFKA_CONNECTOR_JAR", DEFAULT_KAFKA_CONNECTOR_JAR)

    # creating Flink streaming envt and running job with 3 parallel tasks 
    env = StreamExecutionEnvironment.get_execution_environment()
    env.set_parallelism(3)

    # kafka connector JAR must be available inside the Flink container
    # P2 should mount/copy it to /jars or override KAFKA_CONNECTOR_JAR
    if kafka_connector_jar:
        env.add_jars(kafka_connector_jar)

    # kafka source consumes raw comments produced by P1
    source = (
        KafkaSource.builder()
        .set_bootstrap_servers(broker)
        .set_topics(RAW_TOPIC)
        .set_group_id(GROUP_ID)
        .set_starting_offsets(KafkaOffsetsInitializer.earliest())
        .set_value_only_deserializer(SimpleStringSchema())
        .build()
    )

    # creating Flink stream from Kafka source
    raw_stream = env.from_source(
        source,
        WatermarkStrategy.no_watermarks(),
        "reddit-comments-raw-source",
    )

    # flink preprocessing step - applying P3 cleaner to every raw comment
    clean_stream = raw_stream.map(
        process_message,
        output_type=Types.STRING(),
    ).filter(lambda value: value is not None)

    # kafka sink publishes cleaned Schema B comments for P5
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

    # attaching Kafka sink to cleaned stream 
    # sends every cleaned Schema B message to reddit.comments.clean
    clean_stream.sink_to(sink)

    # start health server before blocking execute call
    threading.Thread(
        target=HTTPServer(("0.0.0.0", 8090), _HealthHandler).serve_forever,
        daemon=True,
    ).start()

    # starting Flink job
    env.execute("reddit-comments-preprocessing")

# running main() only when this file is executed directly 
if __name__ == "__main__":
    main()
