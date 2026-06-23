"""
Pipeline operations endpoints.

GET /api/pipeline/status  — per-service health (screen 05, global banner)
GET /api/kafka/topics     — Kafka topic metrics  (screen 05)

Mock mode: returns static/mock values; no real network calls.
PRODUCTION: HTTP probes each service; uses AdminClient for Kafka metrics.
"""
import logging
import time
from fastapi import APIRouter
from app.config import settings

router = APIRouter(tags=["pipeline"])
logger = logging.getLogger(__name__)

# PRODUCTION: fill in health-check URLs as each team member exposes /health.
# Confirm with P2 which ports each container exposes inside the Docker network.
_PRODUCTION_SERVICES: list[tuple[str, str]] = [
    ("flink-jobmanager",   "http://flink-jobmanager:8081/overview"),
    ("dashboard-backend",  "http://localhost:8000/api/health"),
    # ("data-provider",    "http://data-provider:<port>/health"),   # ask P1
    # ("preprocessing",    "http://preprocessing:<port>/health"),   # ask P3
    # ("ml-inference",     "http://ml-inference:<port>/health"),    # ask P5
]


@router.get("/pipeline/status")
async def get_pipeline_status():
    """
    Health status for all pipeline services.

    Mock mode:   all services return status "mock" — no real probes.
    PRODUCTION:  HTTP GET to each service's /health with 2s timeout.
                 Update _PRODUCTION_SERVICES list as each person exposes an endpoint.

    Screen: 05 (Ops — services strip), global PipelineHealthBanner in layout.
    """
    if settings.use_mock:
        return _mock_status()

    # PRODUCTION: real health probes
    import httpx
    statuses = []
    async with httpx.AsyncClient(timeout=2.0) as client:
        for name, url in _PRODUCTION_SERVICES:
            try:
                resp = await client.get(url)
                status = "ok" if resp.status_code < 400 else "degraded"
            except Exception:
                status = "unknown"
            statuses.append({"name": name, "status": status, "checked_at_utc": int(time.time())})
    return {"services": statuses}


@router.get("/kafka/topics")
def get_kafka_topics():
    """
    Kafka topic metrics (partitions, consumer lag, message rate).

    Mock mode:   static mock numbers sized to match the mock dataset volume.
    PRODUCTION:  confluent_kafka AdminClient — real consumer group offsets.
                 Confirm Kafka admin port with P2 before enabling.

    Screen: 05 (Ops — Kafka topics table)
    """
    if settings.use_mock:
        return _mock_kafka_topics()

    # PRODUCTION: real AdminClient metrics
    try:
        from confluent_kafka.admin import AdminClient
        admin = AdminClient({"bootstrap.servers": settings.kafka_broker})
        metadata = admin.list_topics(timeout=5)
        topics = []
        for name, topic_meta in metadata.topics.items():
            if name.startswith("_"):  # skip internal Kafka topics
                continue
            topics.append({
                "name": name,
                "partitions": len(topic_meta.partitions),
                # PRODUCTION: compute real lag from committed vs latest offsets
                # using admin.list_consumer_group_offsets() — implement when P2 confirms setup
                "lag": 0,
                "msg_in_rate": 0.0,
            })
        return {"topics": topics}
    except Exception as exc:
        logger.error("Kafka admin call failed: %s — returning mock topics", exc)
        return _mock_kafka_topics()


# ── mock helpers ──────────────────────────────────────────────────────────────

def _mock_status() -> dict:
    now = int(time.time())
    services = [
        "kafka", "zookeeper", "flink-jobmanager", "flink-taskmanager",
        "data-provider", "preprocessing", "ml-trainer", "ml-inference",
        "dashboard-frontend",
    ]
    rows = [{"name": s, "status": "mock", "checked_at_utc": now} for s in services]
    rows.append({"name": "dashboard-backend", "status": "ok", "checked_at_utc": now})
    rows.sort(key=lambda r: r["name"])
    return {"services": rows}


def _mock_kafka_topics() -> dict:
    return {
        "topics": [
            {"name": "reddit.comments.raw",          "partitions": 1, "lag": 0, "msg_in_rate": 14.2},
            {"name": "reddit.comments.clean",         "partitions": 1, "lag": 0, "msg_in_rate": 13.8},
            {"name": "sentiment.results",             "partitions": 1, "lag": 0, "msg_in_rate": 0.28},
            {"name": "sentiment.keyword.requests",    "partitions": 1, "lag": 0, "msg_in_rate": 0.01},
        ]
    }
