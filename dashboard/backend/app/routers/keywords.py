from fastapi import APIRouter, Body, HTTPException
from app.config import settings
import app.store as store

router = APIRouter(tags=["keywords"])


@router.get("/keywords")
def get_keywords():
    return {"keywords": store.get_all_keywords_summary()}


@router.post("/keywords")
def set_keywords(payload: dict = Body(...)):
    raw: list = payload.get("keywords", [])
    keywords = [k.strip() for k in raw if isinstance(k, str) and k.strip()][:10]
    if not keywords:
        raise HTTPException(status_code=400, detail="At least one keyword is required")

    store.set_active_keywords(keywords)

    published = False
    if not settings.use_mock:
        from app.kafka.producer import publish_keywords
        published = publish_keywords(keywords)

    return {"keywords": keywords, "published": published}
