import logging
import time
from fastapi import APIRouter
from app.config import settings
from app.mock.data import _mock_status, _mock_kafka_topics, _mock_flink_jobs

router = APIRouter(tags=["pipeline"])
logger = logging.getLogger(__name__)

_FLINK_BASE = "http://flink-jobmanager:8081"
_ALERT_WARN_THRESHOLD = 55.0
_ALERT_CRITICAL_THRESHOLD = 40.0

_PRODUCTION_SERVICES: list[tuple[str, str]] = [
    ("flink-jobmanager",   f"{_FLINK_BASE}/overview"),
    ("preprocessing",      "http://preprocessing:8090/health"),
    ("ml-inference",       "http://ml-inference:8091/health"),
    ("dashboard-backend",  "http://localhost:8000/api/health"),
    ("dashboard-frontend", "http://dashboard-frontend:3000"),
]

_UNPROBED_SERVICES: list[str] = []  # data-provider and zookeeper excluded from monitoring


@router.get("/pipeline/status")
async def get_pipeline_status():
    if settings.use_mock:
        return _mock_status()

    import asyncio
    import httpx
    now = int(time.time())
    statuses = []

    async with httpx.AsyncClient(timeout=2.0) as client:
        for name, url in _PRODUCTION_SERVICES:
            try:
                resp = await client.get(url)
                status = "ok" if resp.status_code < 400 else "degraded"
            except Exception:
                status = "unknown"
            statuses.append({"name": name, "status": status, "checked_at_utc": now})

        try:
            resp = await client.get(f"{_FLINK_BASE}/taskmanagers")
            tms = resp.json().get("taskmanagers", [])
            tm_status = "ok" if any(t.get("slotsNumber", 0) > 0 for t in tms) else "degraded"
        except Exception:
            tm_status = "unknown"
        statuses.append({"name": "flink-taskmanager", "status": tm_status, "checked_at_utc": now})

    # Kafka - AdminClient in a thread (blocking call, avoid blocking event loop)
    def _check_kafka() -> str:
        try:
            from confluent_kafka.admin import AdminClient
            admin = AdminClient({"bootstrap.servers": settings.kafka_broker,
                                 "socket.timeout.ms": 2000})
            admin.list_topics(timeout=2)
            return "ok"
        except Exception:
            return "unknown"

    kafka_status = await asyncio.to_thread(_check_kafka)
    statuses.append({"name": "kafka", "status": kafka_status, "checked_at_utc": now})

    def _check_redis() -> str:
        from app import redis_client
        return redis_client.health()

    redis_status = await asyncio.to_thread(_check_redis)
    statuses.append({"name": "redis", "status": redis_status, "checked_at_utc": now})

    for name in _UNPROBED_SERVICES:
        statuses.append({"name": name, "status": "unknown", "checked_at_utc": now})

    statuses.sort(key=lambda s: s["name"])
    return {"services": statuses}


@router.get("/kafka/topics")
def get_kafka_topics():
    if settings.use_mock:
        return _mock_kafka_topics()

    try:
        from confluent_kafka.admin import AdminClient
        from confluent_kafka import Consumer, TopicPartition

        admin = AdminClient({"bootstrap.servers": settings.kafka_broker})
        metadata = admin.list_topics(timeout=5)

        # Temporary consumer to read committed offsets + watermarks for lag
        temp = Consumer({
            "bootstrap.servers": settings.kafka_broker,
            "group.id": settings.kafka_consumer_group,
        })

        topics = []
        try:
            for name, topic_meta in metadata.topics.items():
                if name.startswith("_"):  # skip internal Kafka topics
                    continue
                partition_ids = list(topic_meta.partitions.keys())
                tps = [TopicPartition(name, p) for p in partition_ids]

                total_lag = 0
                try:
                    committed = temp.committed(tps, timeout=2)
                    for tp in committed:
                        _, high = temp.get_watermark_offsets(
                            TopicPartition(name, tp.partition), timeout=2
                        )
                        committed_offset = tp.offset if tp.offset >= 0 else 0
                        total_lag += max(0, high - committed_offset)
                except Exception:
                    total_lag = 0

                topics.append({
                    "name": name,
                    "partitions": len(partition_ids),
                    "lag": total_lag,
                    "msg_in_rate": 0.0,
                })
        finally:
            temp.close()

        return {"topics": topics}
    except Exception as exc:
        logger.error("Kafka admin call failed: %s - returning mock topics", exc)
        return _mock_kafka_topics()


@router.get("/flink/jobs")
async def get_flink_jobs():
    if settings.use_mock:
        return _mock_flink_jobs()

    import httpx
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(f"{_FLINK_BASE}/jobs/overview")
            resp.raise_for_status()
            raw = resp.json()
            jobs = [
                {
                    "id": j.get("jid", ""),
                    "name": j.get("name", "unknown"),
                    "state": j.get("state", "UNKNOWN"),
                    "duration_ms": j.get("duration", 0),
                }
                for j in raw.get("jobs", [])
            ]
            return {"jobs": jobs, "reachable": True}
    except Exception as exc:
        logger.warning("Flink jobmanager unreachable: %s", exc)
        return {"jobs": [], "reachable": False}


@router.get("/alerts")
def get_alerts():
    import app.store as store
    summaries = store.get_all_keywords_summary()
    alerts = []
    now = int(time.time())
    for s in summaries:
        pct = s["latest_positive_pct"]
        if pct < _ALERT_CRITICAL_THRESHOLD:
            alerts.append({
                "level": "critical",
                "keyword": s["keyword"],
                "message": f"{s['keyword']} positive sentiment critically low: {pct:.1f}%",
                "checked_at_utc": now,
            })
        elif pct < _ALERT_WARN_THRESHOLD:
            alerts.append({
                "level": "warn",
                "keyword": s["keyword"],
                "message": f"{s['keyword']} positive sentiment below threshold: {pct:.1f}%",
                "checked_at_utc": now,
            })
    return {"alerts": alerts}
