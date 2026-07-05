import threading
from collections import defaultdict

from fastapi import APIRouter, Body, HTTPException
from app.config import settings
import app.store as store

router = APIRouter(tags=["keywords"])

DEFAULT_KEYWORD_GROUPS: dict[str, list[str]] = {
    "Tech Giants":        ["Apple", "Google", "Microsoft", "Amazon", "Samsung"],
    "Streaming & Social": ["Netflix", "YouTube", "Spotify", "Twitter"],
    "Gaming":             ["PlayStation", "Xbox", "Nintendo", "Steam"],
    "Tech & EVs":         ["Tesla", "NVIDIA", "Linux", "Huawei"],
    "Politics":           ["Trump", "Putin", "Modi", "Mueller", "Brexit", "Merkel"],
    "Pop Culture":        ["GameOfThrones", "Avengers"],
}

ALL_DEFAULT_KEYWORDS: list[str] = [
    kw for kws in DEFAULT_KEYWORD_GROUPS.values() for kw in kws
]


def _get_current_groups() -> dict[str, list[str]]:
    if not settings.use_mock:
        try:
            from app import redis_client
            loaded = redis_client.load_groups()
            if loaded is not None:
                return loaded
        except Exception:
            pass
    return DEFAULT_KEYWORD_GROUPS


def _keyword_to_group(keyword: str, groups: dict[str, list[str]]) -> str | None:
    for group_name, kws in groups.items():
        if keyword in kws:
            return group_name
    return None


def _get_backfill_status(keyword: str) -> str | None:
    if settings.use_mock:
        return None
    try:
        from app import redis_client
        return redis_client.load_backfill_status(keyword)
    except Exception:
        return None


def _aggregate_cached_keyword(keyword: str) -> int:
    from app import redis_client

    latest_utc = redis_client.latest_scored_comment_utc()
    if latest_utc is None:
        return 0

    cutoff_utc = latest_utc - settings.comment_retention_seconds
    keyword_lower = keyword.lower()
    windows: dict[int, dict] = defaultdict(
        lambda: {
            "positive_count": 0,
            "negative_count": 0,
            "subreddit": None,
            "original_body": None,
            "created_utc": None,
            "language": "unknown",
            "model_version": "unknown",
        }
    )

    for comment in redis_client.iter_scored_comments_since(cutoff_utc):
        body = comment.get("original_body") or ""
        if keyword_lower not in body.lower():
            continue

        created_utc = int(comment["created_utc"])
        window_start = (created_utc // settings.window_seconds) * settings.window_seconds
        bucket = windows[window_start]
        if int(comment.get("sentiment_label", 0)) == 1:
            bucket["positive_count"] += 1
        else:
            bucket["negative_count"] += 1

        bucket["subreddit"] = comment.get("subreddit")
        bucket["original_body"] = body
        bucket["created_utc"] = created_utc
        bucket["language"] = comment.get("language", "unknown")
        bucket["model_version"] = comment.get("model_version", "unknown")

    points: list[dict] = []
    for window_start, bucket in sorted(windows.items()):
        positive = bucket["positive_count"]
        negative = bucket["negative_count"]
        total = positive + negative
        if total == 0:
            continue
        positive_pct = round(positive / total * 100, 1)
        points.append({
            "window_start_utc": window_start,
            "window_end_utc": window_start + settings.window_seconds,
            "positive_count": positive,
            "negative_count": negative,
            "total_count": total,
            "positive_pct": positive_pct,
            "negative_pct": round(100.0 - positive_pct, 1),
            "model_version": bucket["model_version"],
            "subreddit": bucket["subreddit"],
            "original_body": bucket["original_body"],
            "created_utc": bucket["created_utc"],
            "language": bucket["language"],
            "processing_latency_ms": None,
        })

    store.bulk_upsert(keyword, points)
    return len(points)


def _run_cached_backfill(keyword: str) -> None:
    try:
        from app import redis_client
        point_count = _aggregate_cached_keyword(keyword)
        redis_client.save_backfill_status(keyword, "done")
        print(f"Cached Redis backfill finished for {keyword!r}: {point_count} windows")
    except Exception as exc:
        try:
            from app import redis_client
            redis_client.save_backfill_status(keyword, "failed")
        except Exception:
            pass
        print(f"Cached Redis backfill failed for {keyword!r}: {exc}")


def _start_cached_backfill(keyword: str) -> bool:
    if settings.use_mock:
        return False
    if store.get_series(keyword):
        return False
    status = _get_backfill_status(keyword)
    if status in ("running", "done"):
        return False

    from app import redis_client
    redis_client.save_backfill_status(keyword, "running")
    thread = threading.Thread(
        target=_run_cached_backfill,
        args=(keyword,),
        daemon=True,
        name=f"redis-backfill-{keyword}",
    )
    thread.start()
    return True


@router.get("/keywords")
def get_keywords():
    groups = _get_current_groups()
    summaries = store.get_all_keywords_summary()
    for s in summaries:
        s["group"] = _keyword_to_group(s["keyword"], groups)
        s["backfill_status"] = _get_backfill_status(s["keyword"])
    return {"keywords": summaries, "groups": groups}


@router.post("/keywords")
def set_keywords(payload: dict = Body(...)):
    raw: list = payload.get("keywords", [])
    keywords = [k.strip() for k in raw if isinstance(k, str) and k.strip()][:50]
    if not keywords:
        raise HTTPException(status_code=400, detail="At least one keyword is required")

    new_groups: dict | None = payload.get("groups")
    if new_groups is not None:
        if not isinstance(new_groups, dict):
            raise HTTPException(status_code=400, detail="groups must be an object")
        for gname, gkws in new_groups.items():
            if not isinstance(gname, str) or not isinstance(gkws, list):
                raise HTTPException(status_code=400, detail="groups must map strings to arrays")
        if not settings.use_mock:
            try:
                from app import redis_client
                redis_client.save_groups(new_groups)
            except Exception:
                pass

    store.set_active_keywords(keywords)

    published = False
    backfill_started: list[str] = []
    if not settings.use_mock:
        from app.kafka.producer import publish_keywords
        published = publish_keywords(keywords)
        for keyword in keywords:
            if _start_cached_backfill(keyword):
                backfill_started.append(keyword)

    return {
        "keywords": keywords,
        "published": published,
        "backfill_started": backfill_started,
    }

