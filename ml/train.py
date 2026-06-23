import os
import json
from confluent_kafka import Consumer

BROKER = os.getenv("KAFKA_BROKER", "kafka:9092")
MODEL_PATH = os.getenv("MODEL_REGISTRY_PATH", "/models")
RETRAIN_EVERY = int(os.getenv("RETRAIN_EVERY_N", "10000"))

def main():
    consumer = Consumer({
        "bootstrap.servers": BROKER,
        "group.id": "group.training",
        "auto.offset.reset": "earliest"
    })
    consumer.subscribe(["reddit.comments.clean"])

    buffer = []
    total = 0

    while True:
        msg = consumer.poll(1.0)
        if not msg or msg.error():
            continue

        clean = json.loads(msg.value().decode())
        total += 1

        #training logic here

        if total % RETRAIN_EVERY == 0:
            pass  # triggers retraining here

if __name__ == "__main__":
    main()