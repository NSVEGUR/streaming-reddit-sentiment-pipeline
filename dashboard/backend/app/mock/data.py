import math
from datetime import datetime, timezone
import time

BASE_UTC = 1_554_076_800  # Apr 1, 2019 00:00 UTC
WINDOW_HOURS = 720        # 30 days × 24 h

KEYWORDS: dict[str, dict] = {
    "Android": {"mean": 74.0, "amplitude": 8.0,  "phase": 0.0},
    "Apple":   {"mean": 64.0, "amplitude": 10.0, "phase": 1.1},
    "Samsung": {"mean": 68.0, "amplitude": 7.0,  "phase": 2.3},
    "Google":  {"mean": 72.0, "amplitude": 6.0,  "phase": 0.7},
    "iPhone":  {"mean": 61.0, "amplitude": 9.0,  "phase": 3.5},
    "Linux":   {"mean": 78.0, "amplitude": 5.0,  "phase": 1.8},
}

_LANGUAGES = ["en", "en", "en", "en", "en", "en", "en", "de", "fr", "unknown"]

_KEYWORD_SUBREDDITS: dict[str, list[str]] = {
    "Android":  ["r/Android", "r/androidapps", "r/GooglePixel", "r/technology"],
    "Apple":    ["r/apple", "r/iphone", "r/MacOS", "r/technology"],
    "Samsung":  ["r/samsung", "r/Android", "r/GalaxyS24", "r/technology"],
    "Google":   ["r/google", "r/Android", "r/googlepixel", "r/technology"],
    "iPhone":   ["r/iphone", "r/apple", "r/ios", "r/technology"],
    "Linux":    ["r/linux", "r/linuxmasterrace", "r/ubuntu", "r/openSUSE"],
}

_MOCK_BODIES: dict[str, list[str]] = {
    "Android": [
        "The new Android update is incredible, battery life improved massively.",
        "Android fragmentation is still a real problem in 2019.",
        "Just switched from iPhone to Android and loving the customization.",
    ],
    "Apple":   [
        "Apple's ecosystem lock-in is getting worse every year.",
        "The new MacBook Pro is hands down the best laptop I've owned.",
        "Apple quality control has really dropped lately, very disappointed.",
    ],
    "Samsung": [
        "Samsung's OLED displays are still the best on any phone.",
        "TouchWiz was awful but One UI is actually pretty good now.",
        "Samsung support is non-existent when something goes wrong.",
    ],
    "Google":  [
        "Google Photos is genuinely one of the best free apps available.",
        "Google keeps killing products and I'm tired of investing in them.",
        "Pixel camera software is still unmatched for computational photography.",
    ],
    "iPhone":  [
        "iPhone XS Max is absolutely worth the premium, amazing camera.",
        "iOS updates keep making my older iPhone slower every release.",
        "Face ID is so much better than Touch ID once you're used to it.",
    ],
    "Linux":   [
        "Switched to Linux full time and haven't looked back in two years.",
        "Gaming on Linux has come a long way thanks to Proton and Steam.",
        "Linux on the desktop is still not ready for non-technical users.",
    ],
}

# Android controversy: windows 336–360 (day 15) → positive_pct drops to ~40%
_SPIKE_KW    = "Android"
_SPIKE_START = 336
_SPIKE_END   = 360

# 3 mock model versions returned by GET /api/models
MOCK_MODELS: list[dict] = [
    {
        "version": "v1",
        "trained_at_utc": 1_554_076_800,
        "training_samples": 45_000,
        "accuracy": 0.81,
        "f1": 0.79,
        "embedding": "word2vec",
        "notes": "Baseline model",
        "is_latest": False,
        "confusion_matrix": [[3240, 760], [950, 3050]],
    },
    {
        "version": "v2",
        "trained_at_utc": 1_556_668_800,
        "training_samples": 72_000,
        "accuracy": 0.87,
        "f1": 0.86,
        "embedding": "word2vec",
        "notes": "Improved tokenisation",
        "is_latest": False,
        "confusion_matrix": [[3915, 585], [585, 3915]],
    },
    {
        "version": "v3",
        "trained_at_utc": 1_559_347_200,
        "training_samples": 98_000,
        "accuracy": 0.91,
        "f1": 0.90,
        "embedding": "word2vec-300d",
        "notes": "Best accuracy to date - current production",
        "is_latest": True,
        "confusion_matrix": [[4095, 405], [360, 4140]],
    },
]


def _is_weekend(window_index: int) -> bool:
    ts = BASE_UTC + window_index * 3600
    return datetime.fromtimestamp(ts, tz=timezone.utc).weekday() >= 5  # Sat=5, Sun=6


def _total_count(window_index: int) -> int:
    pseudo = ((window_index * 6_271 + 1) % 251) / 251.0  # deterministic 0..1
    if _is_weekend(window_index):
        return int(50 + pseudo * 130)   # 50–180
    return int(150 + pseudo * 250)      # 150–400


def _generate_window(keyword: str, window_index: int) -> dict:
    cfg = KEYWORDS[keyword]

    # Weekly sine wave (period = 168 h = 7 days)
    positive_pct = cfg["mean"] + cfg["amplitude"] * math.sin(
        2 * math.pi * window_index / 168.0 + cfg["phase"]
    )

    # Controversy spike for Android on day 15
    if keyword == _SPIKE_KW and _SPIKE_START <= window_index < _SPIKE_END:
        progress = (window_index - _SPIKE_START) / (_SPIKE_END - _SPIKE_START)
        positive_pct = 38.0 + 6.0 * math.sin(math.pi * progress)

    positive_pct = round(max(5.0, min(95.0, positive_pct)), 1)
    negative_pct = round(100.0 - positive_pct, 1)

    total = _total_count(window_index)
    positive_count = round(total * positive_pct / 100)
    negative_count = total - positive_count

    window_start = BASE_UTC + window_index * 3600
    subreddits = _KEYWORD_SUBREDDITS.get(keyword, ["r/technology"])
    subreddit = subreddits[window_index % len(subreddits)]
    bodies = _MOCK_BODIES.get(keyword, ["Sample comment"])
    original_body = bodies[window_index % len(bodies)]
    return {
        "window_start_utc": window_start,
        "window_end_utc":   window_start + 3600,
        "positive_pct":     positive_pct,
        "negative_pct":     negative_pct,
        "positive_count":   positive_count,
        "negative_count":   negative_count,
        "total_count":      total,
        "model_version":    "mock-v1",
        "subreddit":             subreddit,
        "original_body":         original_body,
        "language":              _LANGUAGES[(window_index + abs(hash(keyword))) % len(_LANGUAGES)],
        "processing_latency_ms": 250 + (window_index * 17 + abs(hash(keyword)) % 100) % 600,
    }


def seed_store() -> None:
    import app.store as store
    data = {
        keyword: [_generate_window(keyword, i) for i in range(WINDOW_HOURS)]
        for keyword in KEYWORDS
    }
    store.bulk_load(data)  # bypasses Redis write-through - mock data must never reach Redis
    store.set_active_keywords(list(KEYWORDS.keys()))

def _mock_status() -> dict:
    now = int(time.time())
    services = [
        "kafka", "zookeeper", "flink-jobmanager", "flink-taskmanager",
        "data-provider", "preprocessing", "ml-trainer", "ml-inference",
        "dashboard-frontend",
    ]
    rows = [{"name": s, "status": "mock", "checked_at_utc": now} for s in services]
    rows.append({"name": "dashboard-backend", "status": "ok", "checked_at_utc": now})
    rows.append({"name": "redis", "status": "mock", "checked_at_utc": now})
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

def _mock_drift() -> dict:
    from app.mock.data import KEYWORDS
    import math
    keywords = []
    for i, kw in enumerate(KEYWORDS):
        cfg = KEYWORDS[kw]
        # amplitude of the sine wave gives realistic std dev estimate
        std = round(cfg["amplitude"] * 0.7 + 0.5, 2)
        keywords.append({
            "keyword": kw,
            "std_dev": std,
            "mean_pct": cfg["mean"],
            "windows": 168,
        })
    overall = round(sum(k["std_dev"] for k in keywords) / len(keywords), 2)
    return {"drift_score": overall, "keywords": keywords}
