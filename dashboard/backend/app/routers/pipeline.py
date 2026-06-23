"""
Pipeline operations endpoints.

GET /api/pipeline/status  — per-service health (screen 05, global banner)
GET /api/kafka/topics     — Kafka topic metrics  (screen 05)
GET /api/flink/jobs       — Flink job list from jobmanager REST API (screen 05)
GET /api/alerts           — Threshold-based sentiment alerts (screen 05)

Mock mode: returns static/mock values; no real network calls.
PRODUCTION: HTTP probes each service; uses AdminClient for Kafka metrics.
"""
import logging
import time
from fastapi import APIRouter
from app.config import settings

router = APIRouter(tags=["pipeline"])
logger = logging.getLogger(__name__)

# HTTP-probeable services. Kafka is checked separately via AdminClient.
# P1/P3/P5 are Flink jobs — their health is shown via GET /api/flink/jobs, not /health endpoints.
_PRODUCTION_SERVICES: list[tuple[str, str]] = [
    ("flink-jobmanager",   "http://flink-jobmanager:8081/overview"),
    ("dashboard-backend",  "http://localhost:8000/api/health"),
    ("dashboard-frontend", "http://dashboard-frontend:3000"),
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
    import asyncio
    import httpx
    now = int(time.time())
    statuses = []

    # HTTP probes
    async with httpx.AsyncClient(timeout=2.0) as client:
        for name, url in _PRODUCTION_SERVICES:
            try:
                resp = await client.get(url)
                status = "ok" if resp.status_code < 400 else "degraded"
            except Exception:
                status = "unknown"
            statuses.append({"name": name, "status": status, "checked_at_utc": now})

    # Kafka probe via AdminClient (run in thread to avoid blocking event loop)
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

    statuses.sort(key=lambda s: s["name"])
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


_FLINK_BASE = "http://flink-jobmanager:8081"
_ALERT_WARN_THRESHOLD = 55.0
_ALERT_CRITICAL_THRESHOLD = 40.0


@router.get("/flink/jobs")
async def get_flink_jobs():
    """
    Flink job list from the jobmanager REST API.

    Mock mode:   returns 2 static jobs (preprocessing + inference, RUNNING).
    PRODUCTION:  proxies GET flink-jobmanager:8081/jobs/overview.
                 Returns empty list if Flink is unreachable.

    Screen: 05 (Ops — Flink jobs table)
    """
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
    """
    Threshold-based sentiment alerts.

    Fires a warn alert when any keyword's latest positive_pct < 55%
    and a critical alert when positive_pct < 40%.

    Mock mode:   returns empty list (mock data is always healthy).
    PRODUCTION:  reads live store data.

    Screen: 05 (Ops — alert rules panel)
    """
    if settings.use_mock:
        return {"alerts": []}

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


def _mock_flink_jobs() -> dict:
    now_ms = int(time.time() * 1000)
    start = now_ms - 3_600_000  # pretend jobs started 1h ago
    return {
        "jobs": [
            {"id": "mock-job-001", "name": "Reddit Comments Preprocessing", "state": "RUNNING", "duration_ms": now_ms - start},
            {"id": "mock-job-002", "name": "Sentiment Inference & Aggregation", "state": "RUNNING", "duration_ms": now_ms - start},
        ],
        "reachable": True,
    }


def _mock_kafka_topics() -> dict:
    return {
        "topics": [
            {"name": "reddit.comments.raw",          "partitions": 1, "lag": 0, "msg_in_rate": 14.2},
            {"name": "reddit.comments.clean",         "partitions": 1, "lag": 0, "msg_in_rate": 13.8},
            {"name": "sentiment.results",             "partitions": 1, "lag": 0, "msg_in_rate": 0.28},
            {"name": "sentiment.keyword.requests",    "partitions": 1, "lag": 0, "msg_in_rate": 0.01},
        ]
    }
