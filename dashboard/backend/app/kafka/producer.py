import json
import logging
import time

logger = logging.getLogger(__name__)
_producer = None


def init(broker: str) -> None:
    global _producer
    try:
        from confluent_kafka import Producer
        _producer = Producer({"bootstrap.servers": broker})
        logger.info("Kafka producer initialised - broker=%s", broker)
    except ImportError:
        logger.warning("confluent_kafka not installed - keyword publishes will be no-ops")
    except Exception as exc:
        logger.warning("Kafka producer init failed (%s) - keyword publishes will be no-ops", exc)


def publish_keywords(keywords: list[str]) -> bool:
    if _producer is None:
        return False
    try:
        msg = {"keywords": keywords, "requested_at_utc": int(time.time())}
        _producer.produce(
            "sentiment.keyword.requests",
            key="active-keywords",
            value=json.dumps(msg, ensure_ascii=False).encode("utf-8"),
        )
        _producer.poll(0)
        logger.info("Published keyword set: %s", keywords)
        return True
    except Exception as exc:
        logger.error("Failed to publish keywords: %s", exc)
        return False


def publish_backfill_request(keyword: str) -> bool:
    if _producer is None:
        return False
    try:
        msg = {"keyword": keyword, "requested_at_utc": int(time.time())}
        _producer.produce(
            "sentiment.backfill.requests",
            key=keyword,
            value=json.dumps(msg, ensure_ascii=False).encode("utf-8"),
        )
        _producer.poll(0)
        logger.info("Published backfill request for %s", keyword)
        return True
    except Exception as exc:
        logger.error("Failed to publish backfill request for %s: %s", keyword, exc)
        return False


def flush() -> None:
    if _producer is not None:
        _producer.flush(timeout=5.0)
