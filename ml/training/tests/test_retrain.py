import json
from pathlib import Path

from ml.training.retrain import (
    append_labeled_rows,
    get_next_version,
    load_existing_ids,
)


def test_get_next_version_starts_at_v1(tmp_path: Path):
    assert get_next_version(tmp_path / "models") == "v1"


def test_get_next_version_skips_non_version_dirs(tmp_path: Path):
    registry = tmp_path / "models"
    registry.mkdir()
    (registry / "v1").mkdir()
    (registry / "v3").mkdir()
    (registry / "latest").symlink_to(registry / "v3")
    (registry / "notes").mkdir()
    (registry / "vbad").mkdir()

    assert get_next_version(registry) == "v4"


def test_load_existing_ids_reads_jsonl(tmp_path: Path):
    labeled_path = tmp_path / "labeled.jsonl"
    rows = [
        {"id": "a", "tokens": ["love"], "label": 1},
        {"id": "b", "tokens": ["hate"], "label": 0},
        {"tokens": ["missing"], "label": 1},
    ]
    labeled_path.write_text(
        "\n".join(json.dumps(row) for row in rows) + "\n",
        encoding="utf-8",
    )

    assert load_existing_ids(labeled_path) == {"a", "b"}


def test_load_existing_ids_returns_empty_for_missing_file(tmp_path: Path):
    assert load_existing_ids(tmp_path / "missing.jsonl") == set()


def test_append_labeled_rows_writes_jsonl(tmp_path: Path):
    labeled_path = tmp_path / "training" / "labeled.jsonl"
    rows = [
        {"id": "a", "tokens": ["love"], "label": 1},
        {"id": "b", "tokens": ["hate"], "label": 0},
    ]

    written = append_labeled_rows(rows, labeled_path)

    saved = [
        json.loads(line)
        for line in labeled_path.read_text(encoding="utf-8").splitlines()
    ]
    assert written == 2
    assert saved == rows
