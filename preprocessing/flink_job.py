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

from cleaner import stage_1_fast_clean, stage_2_heavy_nlp

# --- ENVIRONMENT & CONFIGURATION ---
BROKER = os.getenv("KAFKA_BROKER", "kafka:9092")

# Hardcoded to 5 to map exactly 1:1 with our Kafka topic partitions. 
# Prevents idle TaskManager slots and avoids data skew.
# Change it when implementing Autoscaling
PARALLELISM = 5 

# --- KAFKA CONNECTORS ---
# We use SimpleStringSchema across the board and handle JSON serialization 
# manually inside the map functions. It avoids Flink's strict type-system 
# headaches when dealing with deeply nested or schema-less JSON payloads.

def build_source(topic: str, group_id: str) -> KafkaSource:
    """Constructs a Kafka Source to read raw strings from the earliest available offset."""
    return (
        KafkaSource.builder()
        .set_bootstrap_servers(BROKER)
        .set_topics(topic)
        .set_group_id(group_id)
        .set_starting_offsets(KafkaOffsetsInitializer.earliest())
        .set_value_only_deserializer(SimpleStringSchema())
        .build()
    )


def build_sink(topic: str) -> KafkaSink:
    """Constructs a Kafka Sink to write processed strings back to the broker."""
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

# --- PROCESSING LOGIC ---
# This stage is divided into 2 distinct Flink jobs to optimize resource usage and 
# avoid unnecessary NLP processing on irrelevant messages.

def process_stage_1(message: str) -> str:
    """
    Deserializes raw JSON, executes the fast-pass cleaning (HTML/URLs), 
    and evaluates if the message should bypass NLP processing.
    Fast-pass cleanup (HTML/URLs). 
    Try/except acts as a dead-letter filter—malformed messages are 
    caught here and returning None allows us to filter them out downstream.
    """
    try:
        raw = json.loads(message)
        intermediate_data = stage_1_fast_clean(raw)
        return json.dumps(intermediate_data, ensure_ascii=False)
    except Exception as e:
        print(f"Stage 1 Execution Error: {e}")
        return None


def process_stage_2(message: str) -> str:
    """
    Deserializes intermediate JSON, executes heavy NLP tasks (tokenization, 
    langdetect) only if valid, and outputs the final Schema B payload.
    Fast-pass cleanup (HTML/URLs). 
    Try/except acts as a dead-letter filter—malformed messages are 
    caught here and returning None allows us to filter them out downstream.
    """
    try:
        intermediate_data = json.loads(message)
        final_clean_data = stage_2_heavy_nlp(intermediate_data)
        return json.dumps(final_clean_data, ensure_ascii=False)
    except Exception as e:
        print(f"Stage 2 Execution Error: {e}")
        return None


def main():
    
    
    env = StreamExecutionEnvironment.get_execution_environment()
    env.set_parallelism(PARALLELISM) 
    
    # Ensures Flink workers use the local python env with our pip dependencies 
    env.set_python_executable("python3")

    # ---------------------------------------------------------
    # STAGE 1: Raw Ingestion & Light Filtering
    # ---------------------------------------------------------
    (
        env.from_source(
            build_source("reddit.comments.raw", "group.preprocessing.stage1"),
            WatermarkStrategy.no_watermarks(),
            "source-raw"
        )
        .map(process_stage_1, output_type=Types.STRING())
        .filter(lambda x: x is not None)
        .sink_to(build_sink("reddit.comments.filtered")) 
    )

    # ---------------------------------------------------------
    # STAGE 2: Heavy NLP & Final Output
    # ---------------------------------------------------------
    # Reads from the intermediate topic created above. This decoupled 
    # approach gives us a buffer in Kafka if the heavy NLP tasks lag behind.
    (
        env.from_source(
            build_source("reddit.comments.filtered", "group.preprocessing.stage2"),
            WatermarkStrategy.no_watermarks(),
            "source-filtered"
        )
        .map(process_stage_2, output_type=Types.STRING())
        .filter(lambda x: x is not None) # Drop NLP failures
        .sink_to(build_sink("reddit.comments.clean"))
    )

    # Trigger Cluster Execution
    env.execute("reddit-preprocessing-pipeline")


if __name__ == "__main__":
    main()