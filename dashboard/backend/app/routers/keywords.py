import time

from fastapi import APIRouter, Body, HTTPException
from app.config import settings
import app.store as store

router = APIRouter(tags=["keywords"])

_BACKFILL_TIMEOUT_SECONDS = 3600


def _get_backfill_status(keyword: str) -> str | None:
    if settings.use_mock:
        return None
    from app import redis_client
    status = redis_client.load_backfill_status(keyword)
    if status is not None:
        return status
    requested_at = redis_client.load_backfill_requested_at(keyword)
    if requested_at is None:
        return None
    if time.time() - requested_at > _BACKFILL_TIMEOUT_SECONDS:
        return "failed"
    return "running"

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


def _prune_groups(
    groups: dict[str, list[str]], keywords: list[str]
) -> dict[str, list[str]]:
    active = set(keywords)
    return {
        gname: list(dict.fromkeys(kw for kw in gkws if kw in active))
        for gname, gkws in groups.items()
    }


@router.get("/keywords")
def get_keywords():
    groups = _prune_groups(_get_current_groups(), store.get_active_keywords())
    summaries = store.get_all_keywords_summary()
    for s in summaries:
        s["group"] = _keyword_to_group(s["keyword"], groups)
        s["backfill_status"] = _get_backfill_status(s["keyword"])
    return {"keywords": summaries, "groups": groups}


@router.post("/backfill-status")
def report_backfill_status(payload: dict = Body(...)):
    keyword = payload.get("keyword")
    status = payload.get("status")
    if not isinstance(keyword, str) or status not in ("done", "failed"):
        raise HTTPException(status_code=400, detail="keyword and status(done|failed) required")

    if not settings.use_mock:
        from app import redis_client
        redis_client.save_backfill_status(keyword, status)
    return {"ok": True}


@router.post("/keywords")
def set_keywords(payload: dict = Body(...)):
    raw: list = payload.get("keywords", [])
    cleaned = [k.strip() for k in raw if isinstance(k, str) and k.strip()]
    keywords = list(dict.fromkeys(cleaned))[:50]
    if not keywords:
        raise HTTPException(status_code=400, detail="At least one keyword is required")

    new_groups: dict | None = payload.get("groups")
    if new_groups is not None:
        if not isinstance(new_groups, dict):
            raise HTTPException(status_code=400, detail="groups must be an object")
        for gname, gkws in new_groups.items():
            if not isinstance(gname, str) or not isinstance(gkws, list):
                raise HTTPException(status_code=400, detail="groups must map strings to arrays")
    else:
        new_groups = _get_current_groups()

    pruned_groups = _prune_groups(new_groups, keywords)
    if not settings.use_mock:
        try:
            from app import redis_client
            redis_client.save_groups(pruned_groups)
        except Exception:
            pass

    store.set_active_keywords(keywords)

    published = False
    if not settings.use_mock:
        from app.kafka.producer import publish_keywords, publish_backfill_request
        from app import redis_client
        published = publish_keywords(keywords)

        for kw in keywords:
            if store.get_series(kw) or _get_backfill_status(kw) in ("done", "running"):
                continue
            publish_backfill_request(kw)
            redis_client.save_backfill_requested_at(kw, time.time())

    return {"keywords": keywords, "published": published, "groups": pruned_groups}
