from typing import Annotated, Optional
from fastapi import APIRouter, Query
import app.store as store

router = APIRouter(tags=["sentiment"])

_VALID_RANGES = {"1h", "6h", "24h", "7d", "30d"}


@router.get("/sentiment")
def get_sentiment(
    keyword: str,
    limit: int = 100,
    range: Optional[str] = None,
):
    time_range = range if range in _VALID_RANGES else None
    data = store.get_series(keyword, limit=limit, time_range=time_range)
    return {"keyword": keyword, "data_points": data}


@router.get("/sentiment/compare")
def compare_sentiment(
    kw: Annotated[list[str], Query()] = [],
    range: Optional[str] = None,
):
    time_range = range if range in _VALID_RANGES else None
    series: dict[str, list] = {}
    for keyword in kw:
        series[keyword] = store.get_series(keyword, limit=720, time_range=time_range)
    return {"range": time_range or "all", "series": series}


@router.get("/overview")
def get_overview():
    return store.get_overview()
