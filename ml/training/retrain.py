"""Retraining utility helpers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable


def get_next_version(registry_path: str | Path) -> str:
    registry = Path(registry_path)
    versions: list[int] = []

    if not registry.exists():
        return "v1"

    for child in registry.iterdir():
        if not child.is_dir() or not child.name.startswith("v"):
            continue
        suffix = child.name[1:]
        if suffix.isdigit():
            versions.append(int(suffix))

    return f"v{max(versions, default=0) + 1}"


def load_existing_ids(labeled_path: str | Path) -> set[str]:
    path = Path(labeled_path)
    if not path.exists():
        return set()

    ids: set[str] = set()
    with path.open(encoding="utf-8") as source:
        for line in source:
            if not line.strip():
                continue
            item = json.loads(line)
            comment_id = item.get("id")
            if isinstance(comment_id, str) and comment_id:
                ids.add(comment_id)

    return ids


def append_labeled_rows(rows: Iterable[dict], labeled_path: str | Path) -> int:
    path = Path(labeled_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    written = 0
    with path.open("a", encoding="utf-8") as target:
        for row in rows:
            target.write(json.dumps(row, ensure_ascii=False) + "\n")
            written += 1

    return written
