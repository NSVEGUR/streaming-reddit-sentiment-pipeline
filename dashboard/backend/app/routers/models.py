"""
Health check and model registry endpoints.

GET /api/health   — liveness probe (contracted in CONTRACTS.md §8)
GET /api/models   — model version list (screen 06)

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
