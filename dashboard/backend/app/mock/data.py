import math
from datetime import datetime, timezone
import time

BASE_UTC = 1_554_076_800  # Apr 1, 2019 00:00 UTC
WINDOW_HOURS = 720        # 30 days × 24 h

# mean=base positive %, amplitude=±swing, phase=sine offset
KEYWORDS: dict[str, dict] = {
    # Tech Giants
    "Apple":       {"mean": 64.0, "amplitude": 10.0, "phase": 0.0},
    "Google":      {"mean": 72.0, "amplitude": 6.0,  "phase": 0.7},
    "Microsoft":   {"mean": 70.0, "amplitude": 7.0,  "phase": 1.2},
    "Amazon":      {"mean": 56.0, "amplitude": 9.0,  "phase": 2.1},
    "Samsung":     {"mean": 68.0, "amplitude": 7.0,  "phase": 2.3},
    # Streaming & Social
    "Netflix":     {"mean": 73.0, "amplitude": 8.0,  "phase": 0.5},
    "YouTube":     {"mean": 62.0, "amplitude": 10.0, "phase": 1.8},
    "Spotify":     {"mean": 74.0, "amplitude": 6.0,  "phase": 3.0},
    "Twitter":     {"mean": 55.0, "amplitude": 11.0, "phase": 2.4},
    # Gaming
    "PlayStation": {"mean": 71.0, "amplitude": 8.0,  "phase": 0.3},
    "Xbox":        {"mean": 65.0, "amplitude": 9.0,  "phase": 1.5},
    "Nintendo":    {"mean": 76.0, "amplitude": 7.0,  "phase": 2.8},
    "Steam":       {"mean": 73.0, "amplitude": 6.0,  "phase": 0.9},
    # Tech & EVs
    "Tesla":       {"mean": 68.0, "amplitude": 12.0, "phase": 1.1},
    "NVIDIA":      {"mean": 71.0, "amplitude": 8.0,  "phase": 3.2},
    "Linux":       {"mean": 78.0, "amplitude": 5.0,  "phase": 1.8},
    "Huawei":      {"mean": 46.0, "amplitude": 10.0, "phase": 0.4},
    # Politics
    "Trump":       {"mean": 40.0, "amplitude": 13.0, "phase": 2.5},
    "Putin":       {"mean": 48.0, "amplitude": 11.0, "phase": 1.3},
    "Modi":        {"mean": 58.0, "amplitude": 9.0,  "phase": 0.8},
    "Mueller":     {"mean": 52.0, "amplitude": 14.0, "phase": 3.1},
    "Brexit":      {"mean": 44.0, "amplitude": 12.0, "phase": 2.0},
    "Merkel":      {"mean": 63.0, "amplitude": 8.0,  "phase": 1.6},
    # Pop Culture
    "GameOfThrones": {"mean": 68.0, "amplitude": 12.0, "phase": 0.2},
    "Avengers":      {"mean": 82.0, "amplitude": 8.0,  "phase": 0.6},
}

_LANGUAGES = ["en", "en", "en", "en", "en", "en", "en", "de", "fr", "unknown"]

_KEYWORD_SUBREDDITS: dict[str, list[str]] = {
    "Apple":       ["r/apple", "r/iphone", "r/MacOS", "r/technology"],
    "Google":      ["r/google", "r/Android", "r/googlepixel", "r/technology"],
    "Microsoft":   ["r/microsoft", "r/windows", "r/surface", "r/technology"],
    "Amazon":      ["r/amazon", "r/aws", "r/technology", "r/deals"],
    "Samsung":     ["r/samsung", "r/Android", "r/GalaxyS10", "r/technology"],
    "Netflix":     ["r/netflix", "r/television", "r/movies", "r/entertainment"],
    "YouTube":     ["r/youtube", "r/technology", "r/gaming", "r/videos"],
    "Spotify":     ["r/spotify", "r/music", "r/hiphopheads", "r/indieheads"],
    "Twitter":     ["r/twitter", "r/technology", "r/socialmedia", "r/news"],
    "PlayStation": ["r/PS4", "r/playstation", "r/gaming", "r/PS5"],
    "Xbox":        ["r/xboxone", "r/gaming", "r/XboxSeriesX", "r/pcgaming"],
    "Nintendo":    ["r/nintendo", "r/NintendoSwitch", "r/gaming", "r/pokemon"],
    "Steam":       ["r/steam", "r/pcgaming", "r/patientgamers", "r/gamedeals"],
    "Tesla":       ["r/teslamotors", "r/electricvehicles", "r/Cars", "r/technology"],
    "NVIDIA":      ["r/nvidia", "r/pcgaming", "r/hardware", "r/buildapc"],
    "Linux":       ["r/linux", "r/linuxmasterrace", "r/ubuntu", "r/openSUSE"],
    "Huawei":      ["r/Huawei", "r/technology", "r/Android", "r/worldnews"],
    "Trump":       ["r/politics", "r/worldnews", "r/news", "r/PoliticalDiscussion"],
    "Putin":       ["r/worldnews", "r/russia", "r/geopolitics", "r/news"],
    "Modi":        ["r/india", "r/worldnews", "r/IndiaSpeaks", "r/news"],
    "Mueller":     ["r/politics", "r/news", "r/worldnews", "r/law"],
    "Brexit":      ["r/unitedkingdom", "r/worldnews", "r/europe", "r/politics"],
    "Merkel":      ["r/europe", "r/worldnews", "r/germany", "r/politics"],
    "GameOfThrones": ["r/gameofthrones", "r/television", "r/freefolk", "r/movies"],
    "Avengers":    ["r/marvelstudios", "r/movies", "r/comics", "r/entertainment"],
}

_MOCK_BODIES: dict[str, list[str]] = {
    "Apple": [
        "The new AirPods are incredible, best earbuds I have ever used.",
        "Apple's pricing is getting ridiculous, $1000 for a monitor stand.",
        "iOS 12 made my older iPhone feel brand new, huge improvement.",
    ],
    "Google": [
        "Google Photos is still the best photo backup solution available.",
        "Google keeps killing products and I am tired of investing in them.",
        "The Pixel 3 camera is unmatched for low-light photography.",
    ],
    "Microsoft": [
        "Windows 10 is actually solid now after all the recent updates.",
        "Microsoft acquiring GitHub was genuinely good for developers.",
        "Azure keeps improving and the tooling gets better every quarter.",
    ],
    "Amazon": [
        "Prime delivery is still the best thing Amazon has ever done.",
        "Amazon warehouse workers deserve far better conditions and pay.",
        "AWS services are powerful but the pricing complexity is maddening.",
    ],
    "Samsung": [
        "The Galaxy S10 OLED display is absolutely stunning to look at.",
        "Samsung One UI is a massive improvement over the old TouchWiz.",
        "Samsung customer support is non-existent when things go wrong.",
    ],
    "Netflix": [
        "Stranger Things Season 3 looks incredible, cannot wait for July.",
        "Netflix keeps cancelling shows right when they start getting good.",
        "The money Netflix is putting into originals is genuinely impressive.",
    ],
    "YouTube": [
        "YouTube Premium is worth it just to have background play and no ads.",
        "The algorithm keeps burying small channels and it is getting worse.",
        "YouTube Rewind 2018 was a disaster, hopefully this year is different.",
    ],
    "Spotify": [
        "Spotify Wrapped is the best end-of-year feature any app has ever done.",
        "The podcast integration is genuinely useful now.",
        "Daily mixes are incredibly accurate, I love this app.",
    ],
    "Twitter": [
        "Twitter has become a cesspool of bots and misinformation.",
        "The new threads feature makes long conversations actually readable.",
        "Twitter's handling of hate speech is completely inconsistent.",
    ],
    "PlayStation": [
        "God of War winning GOTY was absolutely deserved, a true masterpiece.",
        "PS Plus free games have been genuinely great this year.",
        "PlayStation exclusives continue to be miles ahead of the competition.",
    ],
    "Xbox": [
        "Xbox Game Pass is the best value deal in gaming right now.",
        "Microsoft is making all the right moves with Xbox these days.",
        "Xbox exclusives need serious work to compete with PlayStation.",
    ],
    "Nintendo": [
        "The Nintendo Switch is the best gaming device I have ever owned.",
        "Breath of the Wild changed what open world games could be.",
        "Nintendo's online service is embarrassingly behind competitors.",
    ],
    "Steam": [
        "Steam sales are still the best way to build a game library cheaply.",
        "Steam customer support is genuinely terrible compared to other platforms.",
        "Valve needs to release something, just communicate with the community.",
    ],
    "Tesla": [
        "The Model 3 is genuinely changing how people think about EVs.",
        "Elon's tweets are going to get Tesla into serious regulatory trouble.",
        "Tesla Autopilot has improved dramatically with the recent OTA updates.",
    ],
    "NVIDIA": [
        "The RTX 2080 Ti ray tracing performance is absolutely jaw-dropping.",
        "NVIDIA's pricing on RTX cards is completely predatory right now.",
        "DLSS is a game-changer for performance without sacrificing image quality.",
    ],
    "Linux": [
        "Switched to Linux full time and have not looked back in two years.",
        "Gaming on Linux has come so far thanks to Proton and Steam.",
        "Linux on the desktop still is not ready for non-technical users.",
    ],
    "Huawei": [
        "Huawei phones have incredible hardware at very competitive prices.",
        "The US ban on Huawei is going to damage global tech supply chains.",
        "Huawei 5G infrastructure concerns are a serious geopolitical issue.",
    ],
    "Trump": [
        "The Mueller report findings are more damaging than the White House admits.",
        "Trump tariff policy is hurting American businesses and consumers.",
        "The economy looks decent on paper but income inequality keeps rising.",
    ],
    "Putin": [
        "Putin's election interference in western democracies is well documented.",
        "Russia's economy is dangerously dependent on oil prices.",
        "The situation in eastern Ukraine remains unresolved with no path forward.",
    ],
    "Modi": [
        "India's election is historic, the largest democratic exercise on earth.",
        "Modi's economic policies have shown very mixed results for rural areas.",
        "The BJP campaign this year is extremely well organised across every state.",
    ],
    "Mueller": [
        "The Mueller report reveals obstruction of justice evidence in plain sight.",
        "After two years the investigation is finally delivering its conclusions.",
        "The political fallout from this report will last for years.",
    ],
    "Brexit": [
        "Theresa May's deal has been rejected three times now, unbelievable.",
        "The extension to October gives parliament more time but no better options.",
        "A second referendum looks more likely with every passing week.",
    ],
    "Merkel": [
        "Merkel's steady approach to Brexit negotiations has been crucial for the EU.",
        "Germany's economic slowdown is putting pressure on the coalition.",
        "Merkel remains one of the most respected and effective leaders in Europe.",
    ],
    "GameOfThrones": [
        "Season 8 premiere was incredible, the Winterfell battle is going to be epic.",
        "The Long Night episode was visually stunning but too dark on some screens.",
        "Game of Thrones deserves every Emmy it has ever won, absolute television.",
    ],
    "Avengers": [
        "Avengers Endgame is the most anticipated movie in Marvel history by far.",
        "The snap reversal theory makes so much sense rewatching Infinity War.",
        "I cried multiple times during Endgame, what an incredible conclusion.",
    ],
}

# GoT Season 8 premiere (Apr 14) — positive excitement spike
# window 312 = 312h after Apr 1 = Apr 14 00:00
_GOT_KW          = "GameOfThrones"
_GOT_SPIKE_START = 300
_GOT_SPIKE_END   = 348

# Avengers: Endgame release (Apr 26) — peak hype spike
# window 600 = 600h after Apr 1 = Apr 25 00:00
_AVENGERS_KW          = "Avengers"
_AVENGERS_SPIKE_START = 588
_AVENGERS_SPIKE_END   = 636

# Mueller Report release (Apr 18) — polarising sentiment spike
# window 408 = 408h after Apr 1 = Apr 18 00:00
_MUELLER_KW          = "Mueller"
_MUELLER_SPIKE_START = 396
_MUELLER_SPIKE_END   = 444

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
    return datetime.fromtimestamp(ts, tz=timezone.utc).weekday() >= 5


def _total_count(window_index: int) -> int:
    pseudo = ((window_index * 6_271 + 1) % 251) / 251.0
    if _is_weekend(window_index):
        return int(50 + pseudo * 130)
    return int(150 + pseudo * 250)


def _generate_window(keyword: str, window_index: int) -> dict:
    cfg = KEYWORDS[keyword]

    positive_pct = cfg["mean"] + cfg["amplitude"] * math.sin(
        2 * math.pi * window_index / 168.0 + cfg["phase"]
    )

    # GoT Season 8 premiere excitement spike
    if keyword == _GOT_KW and _GOT_SPIKE_START <= window_index < _GOT_SPIKE_END:
        progress = (window_index - _GOT_SPIKE_START) / (_GOT_SPIKE_END - _GOT_SPIKE_START)
        positive_pct = 85.0 + 8.0 * math.sin(math.pi * progress)

    # Avengers: Endgame release hype spike
    if keyword == _AVENGERS_KW and _AVENGERS_SPIKE_START <= window_index < _AVENGERS_SPIKE_END:
        progress = (window_index - _AVENGERS_SPIKE_START) / (_AVENGERS_SPIKE_END - _AVENGERS_SPIKE_START)
        positive_pct = 90.0 + 5.0 * math.sin(math.pi * progress)

    # Mueller Report release — polarising spike
    if keyword == _MUELLER_KW and _MUELLER_SPIKE_START <= window_index < _MUELLER_SPIKE_END:
        progress = (window_index - _MUELLER_SPIKE_START) / (_MUELLER_SPIKE_END - _MUELLER_SPIKE_START)
        positive_pct = 65.0 + 18.0 * math.sin(math.pi * progress)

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
    start = now_ms - 3_600_000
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
            {"name": "reddit.comments.raw",       "partitions": 1, "lag": 0, "msg_in_rate": 14.2},
            {"name": "reddit.comments.clean",      "partitions": 1, "lag": 0, "msg_in_rate": 13.8},
            {"name": "sentiment.results",          "partitions": 1, "lag": 0, "msg_in_rate": 0.28},
            {"name": "sentiment.keyword.requests", "partitions": 1, "lag": 0, "msg_in_rate": 0.01},
        ]
    }


def _mock_drift() -> dict:
    keywords = []
    for kw, cfg in KEYWORDS.items():
        std = round(cfg["amplitude"] * 0.7 + 0.5, 2)
        keywords.append({
            "keyword": kw,
            "std_dev": std,
            "mean_pct": cfg["mean"],
            "windows": 168,
        })
    overall = round(sum(k["std_dev"] for k in keywords) / len(keywords), 2)
    return {"drift_score": overall, "keywords": keywords}
