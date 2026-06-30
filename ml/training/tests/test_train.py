import json
from pathlib import Path

from ml.training.train import (
    load_labeled,
    train_and_save,
    train_model,
    write_model_registry,
)


def write_labeled(path: Path) -> None:
    rows = [
        {"tokens": ["love", "great", "phone"], "label": 1},
        {"tokens": ["great", "battery", "love"], "label": 1},
        {"tokens": ["happy", "fast", "screen"], "label": 1},
        {"tokens": ["hate", "bad", "phone"], "label": 0},
        {"tokens": ["bad", "battery", "hate"], "label": 0},
        {"tokens": ["slow", "broken", "screen"], "label": 0},
    ]
    path.write_text(
        "\n".join(json.dumps(row) for row in rows) + "\n",
        encoding="utf-8",
    )


def test_load_labeled_reads_tokens_and_labels(tmp_path: Path):
    labeled_path = tmp_path / "labeled.jsonl"
    write_labeled(labeled_path)

    token_lists, labels = load_labeled(labeled_path)

    assert token_lists[0] == ["love", "great", "phone"]
    assert labels.tolist() == [1, 1, 1, 0, 0, 0]


def test_train_model_returns_metrics(tmp_path: Path):
    labeled_path = tmp_path / "labeled.jsonl"
    write_labeled(labeled_path)
    token_lists, labels = load_labeled(labeled_path)

    model, embedder, metrics = train_model(
        token_lists,
        labels,
        max_features=20,
        test_size=0.34,
    )

    assert embedder.name == "tfidf"
    assert hasattr(model, "predict")
    assert 0.0 <= metrics["accuracy"] <= 1.0
    assert metrics["positive_samples"] == 3
    assert metrics["negative_samples"] == 3


def test_write_model_registry_creates_contract_files(tmp_path: Path):
    labeled_path = tmp_path / "labeled.jsonl"
    registry_path = tmp_path / "models"
    write_labeled(labeled_path)
    token_lists, labels = load_labeled(labeled_path)
    model, embedder, metrics = train_model(token_lists, labels, max_features=20)

    version_dir = write_model_registry(
        model,
        embedder,
        metrics,
        registry_path,
        "v1",
        notes="test model",
    )

    assert (version_dir / "model.pkl").exists()
    assert (version_dir / "vectorizer.pkl").exists()
    assert (version_dir / "metadata.json").exists()
    assert (registry_path / "latest").exists()
    assert (registry_path / "latest").readlink() == Path("v1")

    metadata = json.loads((version_dir / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["version"] == "v1"
    assert metadata["input_schema"] == "reddit.comments.clean/v1"
    assert metadata["output_schema"] == "sentiment.results/v1"
    assert metadata["embedding"] == "tfidf"
    assert metadata["embedding_version"] == "v1"
    assert "model_version" in metadata["result_required_fields"]
    assert metadata["result_context_fields"] == [
        "subreddit",
        "original_body",
        "created_utc",
    ]
    assert metadata["notes"] == "test model"


def test_train_and_save_end_to_end(tmp_path: Path):
    labeled_path = tmp_path / "labeled.jsonl"
    registry_path = tmp_path / "models"
    write_labeled(labeled_path)

    summary = train_and_save(
        labeled_path,
        registry_path,
        "v1",
        max_features=20,
    )

    assert summary["version_dir"] == str(registry_path / "v1")
    assert (registry_path / "v1" / "model.pkl").exists()
    assert (registry_path / "v1" / "vectorizer.pkl").exists()
    assert (registry_path / "v1" / "metadata.json").exists()
