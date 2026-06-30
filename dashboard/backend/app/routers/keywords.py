from fastapi import APIRouter, Body, HTTPException
from app.config import settings
import app.store as store

router = APIRouter(tags=["keywords"])

FIXED_KEYWORDS = ["Android", "Apple", "Samsung", "Google", "iPhone", "Linux"]


@router.get("/keywords")
def get_keywords():
    return {"keywords": store.get_all_keywords_summary()}


@router.post("/keywords")
def set_keywords(payload: dict = Body(...)):
    raw: list = payload.get("keywords", [])
    keywords = [k.strip() for k in raw if isinstance(k, str) and k.strip()][:10]
    if not keywords:
        raise HTTPException(status_code=400, detail="At least one keyword is required")

    # Always include fixed keywords — they cannot be removed
    merged = list(dict.fromkeys(FIXED_KEYWORDS + [k for k in keywords if k not in FIXED_KEYWORDS]))[:10]

    store.set_active_keywords(merged)

    published = False
    if not settings.use_mock:
        from app.kafka.producer import publish_keywords
        published = publish_keywords(merged)

    return {"keywords": merged, "published": published}
