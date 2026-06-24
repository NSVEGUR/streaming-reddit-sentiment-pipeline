import threading
from typing import Optional

_data: dict[str, list[dict]] = {}
_active_keywords: list[str] = []
_lock = threading.Lock()

RANGE_SECONDS: dict[str, int] = {
    "1h":  3_600,
    "6h":  21_600,
    "24h": 86_400,
    "7d":  604_800,
    "30d": 2_592_000,
}


def upsert(keyword: str, point: dict) -> None:
    with _lock:
        if keyword not in _data:
            _data[keyword] = []
        bucket = _data[keyword]
        for i, existing in enumerate(bucket):
            if existing["window_start_utc"] == point["window_start_utc"]:
                bucket[i] = point
                return
        bucket.append(point)
        bucket.sort(key=lambda p: p["window_start_utc"])


def get_series(
    keyword: str,
    limit: int = 100,
    time_range: Optional[str] = None,
) -> list[dict]:
    with _lock:
        data = list(_data.get(keyword, []))
    if not data:
        return []
    if time_range and time_range in RANGE_SECONDS:
        cutoff = data[-1]["window_end_utc"] - RANGE_SECONDS[time_range]
        data = [p for p in data if p["window_start_utc"] >= cutoff]
    return data[-limit:] if limit > 0 else data


def get_all_keywords_summary() -> list[dict]:
    with _lock:
        snapshot = {kw: list(pts) for kw, pts in _data.items() if pts}
        active = list(_active_keywords)

    # When active keywords are set, only show those — respects removals even if _data still has old entries
    visible = set(active) if active else set(snapshot.keys())

    result = []
    for kw, points in snapshot.items():
        if kw not in visible:
            continue
        latest = points[-1]
        now_approx = latest["window_end_utc"]
        cutoff = now_approx - 86_400

        points_24h = [p for p in points if p["window_start_utc"] >= cutoff]
        prev_points = [p for p in points if p["window_end_utc"] <= cutoff]

        prev_pct = prev_points[-1]["positive_pct"] if prev_points else latest["positive_pct"]
        delta = round(latest["positive_pct"] - prev_pct, 1)
        total_24h = sum(p["total_count"] for p in points_24h)

        result.append({
            "keyword": kw,
            "latest_positive_pct": latest["positive_pct"],
            "latest_negative_pct": latest["negative_pct"],
            "delta_24h": delta,
            "total_count_24h": total_24h,
            "last_seen_utc": latest["window_end_utc"],
        })

    # Include active keywords that have no data yet so the UI shows them immediately
    tracked = {r["keyword"] for r in result}
    for kw in active:
        if kw not in tracked:
            result.append({
                "keyword": kw,
                "latest_positive_pct": 0.0,
                "latest_negative_pct": 0.0,
                "delta_24h": 0.0,
                "total_count_24h": 0,
                "last_seen_utc": None,
            })

    result.sort(key=lambda r: r["keyword"])
    return result


def get_overview() -> dict:
    with _lock:
        snapshot = {kw: list(pts) for kw, pts in _data.items() if pts}

    if not snapshot:
        return {
            "total_keywords": 0,
            "avg_positive_pct": 0.0,
            "total_comments_24h": 0,
            "active_since_utc": None,
            "movers": [],
        }

    now_approx = max(pts[-1]["window_end_utc"] for pts in snapshot.values())
    cutoff = now_approx - 86_400

    positive_pcts: list[float] = []
    total_24h = 0
    active_since: Optional[int] = None
    movers: list[dict] = []

    for kw, points in snapshot.items():
        latest = points[-1]
        positive_pcts.append(latest["positive_pct"])

        pts_24h = [p for p in points if p["window_start_utc"] >= cutoff]
        prev_pts = [p for p in points if p["window_end_utc"] <= cutoff]
        total_24h += sum(p["total_count"] for p in pts_24h)

        first_ts = points[0]["window_start_utc"]
        if active_since is None or first_ts < active_since:
            active_since = first_ts

        prev_pct = prev_pts[-1]["positive_pct"] if prev_pts else latest["positive_pct"]
        delta = round(latest["positive_pct"] - prev_pct, 1)
        movers.append({
            "keyword": kw,
            "delta_24h": delta,
            "direction": "up" if delta >= 0 else "down",
            "latest_positive_pct": latest["positive_pct"],
        })

    movers.sort(key=lambda m: m["delta_24h"], reverse=True)

    return {
        "total_keywords": len(snapshot),
        "avg_positive_pct": round(sum(positive_pcts) / len(positive_pcts), 1),
        "total_comments_24h": total_24h,
        "active_since_utc": active_since,
        "movers": movers,
    }


def set_active_keywords(keywords: list[str]) -> None:
    global _active_keywords
    with _lock:
        _active_keywords = list(keywords)


def get_active_keywords() -> list[str]:
    with _lock:
        return list(_active_keywords)


def get_visible_keywords() -> list[str]:
    """Active keywords if set, otherwise all keywords that have data.
    Use this instead of get_active_keywords() so drift/alerts work
    after a backend restart before keywords are re-published."""
    with _lock:
        if _active_keywords:
            return list(_active_keywords)
        return [kw for kw, pts in _data.items() if pts]


def clear() -> None:
    with _lock:
        _data.clear()
        _active_keywords.clear()
