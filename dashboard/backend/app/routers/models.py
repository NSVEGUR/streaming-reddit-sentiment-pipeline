import json
import logging
import os
from pathlib import Path
from fastapi import APIRouter
from app.config import settings
from app.mock.data import MOCK_MODELS, _mock_drift

router = APIRouter(tags=["models"])
logger = logging.getLogger(__name__)


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/models")
def get_models():
    if settings.use_mock:
        latest = next((m["version"] for m in MOCK_MODELS if m["is_latest"]), None)
        return {"versions": MOCK_MODELS, "latest": latest}

    return _read_registry()


def _read_registry() -> dict:
    registry = Path(settings.model_registry_path)
    if not registry.exists():
        logger.info("Model registry path %s not found - returning empty list", registry)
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
    if settings.use_mock:
        return _mock_drift()

    import app.store as store
    summaries = []
    for kw in store.get_visible_keywords():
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