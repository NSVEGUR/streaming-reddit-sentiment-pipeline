"""
Kafka consumer for Schema C messages from sentiment.results.

PRODUCTION: This module is the only live data path.
            Started as a daemon thread at app startup when USE_MOCK=false.
            On any connection failure it falls back to mock data automatically.

To add confluent-kafka:
    uv add confluent-kafka
    (also requires librdkafka: brew install librdkafka  OR  apt-get install librdkafka-dev)
"""
import json
import logging
import threading
import time

logger = logging.getLogger(__name__)
_thread: threading.Thread | None = None


def start(broker: str, group_id: str) -> None:
    global _thread
    _thread = threading.Thread(
        target=_run,
        args=(broker, group_id),
        daemon=True,
        name="kafka-consumer",
    )
    _thread.start()


def _run(broker: str, group_id: str) -> None:
    # PRODUCTION: consumes Schema C from sentiment.results.
    try:
        from confluent_kafka import Consumer, KafkaError
    except ImportError:
        logger.warning("confluent_kafka not installed — falling back to mock data")
        _fallback_to_mock()
        return

    c = Consumer({
        "bootstrap.servers": broker,
        "group.id": group_id,
        "auto.offset.reset": "earliest",
    })
    c.subscribe(["sentiment.results"])
    logger.info("Kafka consumer started — broker=%s group=%s", broker, group_id)

    # Probe connectivity: first poll with a generous timeout
    try:
        msg = c.poll(timeout=8.0)
    except Exception as exc:
        logger.warning("Kafka first poll failed (%s) — falling back to mock data", exc)
        c.close()
        _fallback_to_mock()
        return

    import app.store as store

    def _process(raw_msg) -> None:
        try:
            data = json.loads(raw_msg.value().decode("utf-8"))
            point = {
                "window_start_utc":      data["window_start_utc"],
                "window_end_utc":        data["window_end_utc"],
                "positive_pct":          data["positive_pct"],
                "negative_pct":          data["negative_pct"],
                "positive_count":        data.get("positive_count", 0),
                "negative_count":        data.get("negative_count", 0),
                "total_count":           data["total_count"],
                "model_version":         data.get("model_version", "unknown"),
                "subreddit":             data.get("subreddit"),
                "original_body":         data.get("original_body"),
                "language":              data.get("language", "unknown"),
                "processing_latency_ms": max(0, int((time.time() - data["window_end_utc"]) * 1000)),
            }
            store.upsert(data["keyword"], point)
        except Exception as exc:
            logger.error("Failed to process Kafka message: %s", exc)

    if msg is not None and not msg.error():
        _process(msg)

    while True:
        msg = c.poll(timeout=1.0)
        if msg is None:
            continue
        if msg.error():
            if msg.error().code() != KafkaError._PARTITION_EOF:
                logger.error("Kafka consumer error: %s", msg.error())
            continue
        _process(msg)


def _fallback_to_mock() -> None:
    logger.info("Kafka unreachable — loading mock data as fallback")
    from app.mock.data import seed_store
    seed_store()
