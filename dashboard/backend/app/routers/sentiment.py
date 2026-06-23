"""
Sentiment data endpoints.

GET /api/sentiment          — time series for one keyword (screens 03, 04)
GET /api/sentiment/compare  — multi-keyword comparison (screen 02 — THE demo screen)
GET /api/overview           — global KPI aggregates (screen 01)
"""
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
    """
    Time series for a single keyword.

    - **keyword**: exact keyword string (case-sensitive, matches what was submitted via POST /api/keywords)
    - **limit**: max number of windows to return (most recent N)
    - **range**: optional time window filter — 1h | 6h | 24h | 7d | 30d

    Screens: 03 (Deep-dive), 04 (stream fallback — poll latest windows)
    """
    time_range = range if range in _VALID_RANGES else None
    data = store.get_series(keyword, limit=limit, time_range=time_range)
    return {"keyword": keyword, "data_points": data}


@router.get("/sentiment/compare")
def compare_sentiment(
    kw: Annotated[list[str], Query()] = [],
    range: Optional[str] = None,
):
    """
    Multi-keyword time series for side-by-side comparison.

    Pass **kw** multiple times:  ?kw=Android&kw=Apple&range=7d

    Screen: 02 (Compare — the grading demo screen)
    """
    time_range = range if range in _VALID_RANGES else None
    series: dict[str, list] = {}
    for keyword in kw:
        series[keyword] = store.get_series(keyword, limit=720, time_range=time_range)
    return {"range": time_range or "all", "series": series}


@router.get("/overview")
def get_overview():
    """
    Global KPI aggregates computed across all tracked keywords.

    Returns: total keywords, avg positive %, total 24h comments,
             active_since timestamp, and top/bottom movers.

    Screen: 01 (Overview — KPI strip + movers row)
    """
    return store.get_overview()
