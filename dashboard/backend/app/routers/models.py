"""
Health check and model registry endpoints.

GET /api/health        — liveness probe (contracted in CONTRACTS.md §8)
GET /api/models        — model version list (screen 06)
GET /api/models/drift  — sentiment drift score computed from live window data (screen 06)

Mock mode:  returns 3 deterministic model versions from mock/data.py.
PRODUCTION: reads /models/*/metadata.json from the shared Docker volume
            (MODEL_REGISTRY_PATH env var, owned by P4).
"""
import json
import logging
import os
from pathlib import Path
from fastapi import APIRouter
from app.config import settings
from app.mock.data import MOCK_MODELS

router = APIRouter(tags=["models"])
logger = logging.getLogger(__name__)


@router.get("/health")
def health():
    """Liveness probe. Required by CONTRACTS.md §8."""
    return {"status": "ok"}


@router.get("/models")
def get_models():
    """
    All model versions with metadata.

    Mock mode:   returns 3 mock versions (v1=0.81, v2=0.87, v3=0.91 accuracy).
    PRODUCTION:  reads MODEL_REGISTRY_PATH/*/metadata.json
                 (path is /models, mounted shared volume, owned by P4).
                 Returns empty list — not an error — if volume not yet mounted.

    Fields returned per version: version, trained_at_utc, training_samples,
    accuracy, f1 (if P4 adds it), embedding, notes, is_latest.

    Screen: 06 (Model Registry — versions table + accuracy bars + A/B lines)
    """
    if settings.use_mock:
        latest = next((m["version"] for m in MOCK_MODELS if m["is_latest"]), None)
        return {"versions": MOCK_MODELS, "latest": latest}

    return _read_registry()


def _read_registry() -> dict:
    # PRODUCTION: read /models volume written by P4.
    # Confirm with P4 whether they add f1/precision/recall/confusion_matrix to metadata.json.
    registry = Path(settings.model_registry_path)
    if not registry.exists():
        logger.info("Model registry path %s not found — returning empty list", registry)
        return {"versions": [], "latest": None}

    latest_target: str | None = None
    latest_link = registry / "latest"
    if latest_link.is_symlink():
        latest_target = os.path.basename(os.readlink(str(latest_link)))

    versions = []
    for version_dir in sorted(registry.iterdir()):
        if not version_dir.is_dir() or version_dir.name == "latest":
            continue
        meta_file = version_dir / "metadata.json"
        if not meta_file.exists():
            continue
        try:
            meta: dict = json.loads(meta_file.read_text(encoding="utf-8"))
            meta["is_latest"] = (version_dir.name == latest_target)
            # Graceful defaults for fields P4 may not have added yet
            meta.setdefault("f1", None)
            meta.setdefault("precision", None)
            meta.setdefault("recall", None)
            meta.setdefault("confusion_matrix", None)
            versions.append(meta)
        except Exception as exc:
            logger.error("Failed to read %s: %s", meta_file, exc)

    return {"versions": versions, "latest": latest_target}


@router.get("/models/drift")
def get_drift():
    """
    Sentiment drift score — std deviation of positive_pct over the last 7 days per keyword.

    Low std dev (~2–3) = stable predictions. High (~8+) = predictions varying a lot = possible drift.

    Mock mode:   returns deterministic realistic values per keyword.
    PRODUCTION:  reads live store data for all active keywords.

    Screen: 06 (Model Registry — drift index panel)
    """
    if settings.use_mock:
        return _mock_drift()

    import app.store as store
    summaries = []
    for kw in store.get_active_keywords():
        points = store.get_series(kw, limit=168, time_range="7d")
        if len(points) < 3:
            continue
        pcts = [p["positive_pct"] for p in points]
        mean = sum(pcts) / len(pcts)
        std = (sum((x - mean) ** 2 for x in pcts) / len(pcts)) ** 0.5
        summaries.append({
            "keyword": kw,
            "std_dev": round(std, 2),
            "mean_pct": round(mean, 1),
            "windows": len(points),
        })
    overall = round(sum(s["std_dev"] for s in summaries) / len(summaries), 2) if summaries else 0.0
    return {"drift_score": overall, "keywords": summaries}


def _mock_drift() -> dict:
    from app.mock.data import KEYWORDS
    import math
    keywords = []
    for i, kw in enumerate(KEYWORDS):
        cfg = KEYWORDS[kw]
        # amplitude of the sine wave gives realistic std dev estimate
        std = round(cfg["amplitude"] * 0.7 + 0.5, 2)
        keywords.append({
            "keyword": kw,
            "std_dev": std,
            "mean_pct": cfg["mean"],
            "windows": 168,
        })
    overall = round(sum(k["std_dev"] for k in keywords) / len(keywords), 2)
    return {"drift_score": overall, "keywords": keywords}
