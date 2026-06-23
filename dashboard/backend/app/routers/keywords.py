"""
Keyword management endpoints (contracted in CONTRACTS.md §8).

GET  /api/keywords  — watchlist data for screen 01
POST /api/keywords  — update active keyword set; publishes Schema D in production
"""
from fastapi import APIRouter, Body, HTTPException
from app.config import settings
import app.store as store

router = APIRouter(tags=["keywords"])


@router.get("/keywords")
def get_keywords():
    """
    All tracked keywords with their latest snapshot stats and 24h delta.

    Screen: 01 (Overview — watchlist table, sortable)
    """
    return {"keywords": store.get_all_keywords_summary()}


@router.post("/keywords")
def set_keywords(payload: dict = Body(...)):
    """
    Update the active keyword set (1–10 keywords per CONTRACTS.md Schema D rules).

    Mock mode:   updates in-memory active keyword list only; returns published=false.
    PRODUCTION:  also publishes Schema D to sentiment.keyword.requests so P5 can
                 start producing aggregates for the new set.

    Screens: 01 (keyword manager chips), 02 (keyword pill +add button)
    """
    raw: list = payload.get("keywords", [])
    keywords = [k.strip() for k in raw if isinstance(k, str) and k.strip()][:10]
    if not keywords:
        raise HTTPException(status_code=400, detail="At least one keyword is required")

    store.set_active_keywords(keywords)

    published = False
    if not settings.use_mock:
        # PRODUCTION: publish Schema D so P5 begins tracking the new keyword set
        from app.kafka.producer import publish_keywords
        published = publish_keywords(keywords)

    return {"keywords": keywords, "published": published}
