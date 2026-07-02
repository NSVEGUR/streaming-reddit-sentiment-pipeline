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


@router.get("/keywords")
def get_keywords():
    groups = _get_current_groups()
    summaries = store.get_all_keywords_summary()
    for s in summaries:
        s["group"] = _keyword_to_group(s["keyword"], groups)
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
    if not settings.use_mock:
        from app.kafka.producer import publish_keywords
        published = publish_keywords(keywords)

    return {"keywords": keywords, "published": published}
