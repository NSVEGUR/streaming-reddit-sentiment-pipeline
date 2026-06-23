import json
from pathlib import Path

from ml.training.retrain import (
    append_labeled_rows,
    get_next_version,
    load_existing_ids,
    run_retraining_loop,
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


class FakeAnalyzer:
    def polarity_scores(self, text: str) -> dict[str, float]:
        lowered = text.lower()
        if "love" in lowered:
            return {"compound": 0.8}
        if "hate" in lowered:
            return {"compound": -0.7}
        return {"compound": 0.0}


def clean_comment(comment_id: str, body: str) -> dict:
    return {
        "id": comment_id,
        "created_utc": 1554076800,
        "subreddit": "technology",
        "language": "en",
        "tokens": body.lower().split(),
        "original_body": body,
    }


def test_run_retraining_loop_appends_labeled_rows(tmp_path: Path):
    labeled_path = tmp_path / "labeled.jsonl"
    registry_path = tmp_path / "models"
    calls = []

    def fake_train(*args, **kwargs):
        calls.append((args, kwargs))
        return {"version_dir": str(registry_path / "v1")}

    summary = run_retraining_loop(
        [
            clean_comment("a", "I love Android"),
            clean_comment("b", "The phone exists"),
            clean_comment("c", "I hate this battery"),
        ],
        labeled_path,
        registry_path,
        retrain_every=10,
        analyzer=FakeAnalyzer(),
        train_func=fake_train,
    )

    saved = [
        json.loads(line)
        for line in labeled_path.read_text(encoding="utf-8").splitlines()
    ]
    assert summary["seen"] == 3
    assert summary["labeled"] == 2
    assert summary["skipped"] == 1
    assert summary["retrained"] == 0
    assert [row["id"] for row in saved] == ["a", "c"]
    assert calls == []


def test_run_retraining_loop_triggers_training(tmp_path: Path):
    labeled_path = tmp_path / "labeled.jsonl"
    registry_path = tmp_path / "models"
    registry_path.mkdir()
    (registry_path / "v1").mkdir()
    calls = []

    def fake_train(*args, **kwargs):
        calls.append((args, kwargs))
        return {"version_dir": str(registry_path / "v2")}

    summary = run_retraining_loop(
        [
            clean_comment("a", "I love Android"),
            clean_comment("b", "I hate this battery"),
        ],
        labeled_path,
        registry_path,
        retrain_every=2,
        analyzer=FakeAnalyzer(),
        train_func=fake_train,
    )

    assert summary["retrained"] == 1
    assert summary["latest_version"] == "v2"
    assert calls[0][0][:3] == (labeled_path, registry_path, "v2")


def test_run_retraining_loop_skips_duplicate_ids(tmp_path: Path):
    labeled_path = tmp_path / "labeled.jsonl"
    labeled_path.write_text(
        json.dumps({"id": "a", "tokens": ["love"], "label": 1}) + "\n",
        encoding="utf-8",
    )

    summary = run_retraining_loop(
        [
            clean_comment("a", "I love Android"),
            clean_comment("b", "I love Apple"),
        ],
        labeled_path,
        tmp_path / "models",
        retrain_every=10,
        analyzer=FakeAnalyzer(),
        train_func=lambda *args, **kwargs: {},
    )

    saved = [
        json.loads(line)
        for line in labeled_path.read_text(encoding="utf-8").splitlines()
    ]
    assert summary["labeled"] == 1
    assert summary["skipped"] == 1
    assert [row["id"] for row in saved] == ["a", "b"]


def test_run_retraining_loop_reuses_default_analyzer(tmp_path: Path, monkeypatch):
    calls = []

    def fake_create_analyzer():
        calls.append("created")
        return FakeAnalyzer()

    monkeypatch.setattr("ml.training.retrain.create_vader_analyzer", fake_create_analyzer)

    summary = run_retraining_loop(
        [
            clean_comment("a", "I love Android"),
            clean_comment("b", "I hate this battery"),
        ],
        tmp_path / "labeled.jsonl",
        tmp_path / "models",
        retrain_every=10,
        train_func=lambda *args, **kwargs: {},
    )

    assert calls == ["created"]
    assert summary["labeled"] == 2
