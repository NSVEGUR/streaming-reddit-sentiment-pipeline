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
        logger.warning("confluent_kafka not installed - falling back to mock data")
        _fallback_to_mock()
        return

    c = Consumer({
        "bootstrap.servers": broker,
        "group.id": group_id,
        "enable.auto.commit": False,  # never commit — always replay from beginning on restart
    })

    # Use assign() + OFFSET_BEGINNING to bypass any previously committed offsets.
    # subscribe() respects committed offsets; assign() with explicit offset does not.
    try:
        from confluent_kafka import TopicPartition, OFFSET_BEGINNING
        meta = c.list_topics("sentiment.results", timeout=5)
        partitions = [
            TopicPartition("sentiment.results", pid, OFFSET_BEGINNING)
            for pid in meta.topics["sentiment.results"].partitions.keys()
        ]
        c.assign(partitions)
        logger.info("Kafka consumer assigned to sentiment.results from OFFSET_BEGINNING (%d partitions)", len(partitions))
    except Exception as exc:
        logger.warning("Kafka assign failed (%s) - falling back to mock data", exc)
        c.close()
        _fallback_to_mock()
        return

    # Probe connectivity
    try:
        msg = c.poll(timeout=3.0)
    except Exception as exc:
        logger.warning("Kafka first poll failed (%s) - falling back to mock data", exc)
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
                # Only meaningful for live data — historical replays (>1h old) show None
                "processing_latency_ms": (
                    max(0, int((time.time() - data["window_end_utc"]) * 1000))
                    if time.time() - data["window_end_utc"] < 3600
                    else None
                ),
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
    logger.info("Kafka unreachable - loading mock data as fallback")
    from app.mock.data import seed_store
    seed_store()
