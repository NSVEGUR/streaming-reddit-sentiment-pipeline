"""Train and save the P4 sentiment model."""

from __future__ import annotations

import argparse
import json
import os
import pickle
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import train_test_split

from ml.inference.embeddings import TokenEmbedder

INPUT_SCHEMA = "reddit.comments.clean/v1"
OUTPUT_SCHEMA = "sentiment.results/v1"
RESULT_REQUIRED_FIELDS = [
    "keyword",
    "window_start_utc",
    "window_end_utc",
    "positive_count",
    "negative_count",
    "total_count",
    "positive_pct",
    "negative_pct",
    "model_version",
]
RESULT_CONTEXT_FIELDS = ["subreddit", "original_body", "created_utc"]


def load_labeled(path: str | Path) -> tuple[list[list[str]], np.ndarray]:
    """Load labeled JSONL."""
    token_lists: list[list[str]] = []
    labels: list[int] = []

    with Path(path).open(encoding="utf-8") as source:
        for line in source:
            if not line.strip():
                continue
            item = json.loads(line)
            token_lists.append(item["tokens"])
            labels.append(int(item["label"]))

    if not token_lists:
        raise ValueError("No labeled rows found.")

    return token_lists, np.array(labels, dtype=int)


def train_model(
    token_lists: list[list[str]],
    labels: np.ndarray,
    max_features: int = 10000,
    test_size: float = 0.2,
    random_state: int = 42,
) -> tuple[LogisticRegression, TokenEmbedder, dict]:
    """Train classifier."""
    if len(set(labels.tolist())) < 2:
        raise ValueError("Training needs both positive and negative labels.")

    embedder = TokenEmbedder(max_features=max_features)
    embedder.fit(token_lists)
    vectors = embedder.transform(token_lists)

    stratify = labels if min(np.bincount(labels)) >= 2 else None
    x_train, x_test, y_train, y_test = train_test_split(
        vectors,
        labels,
        test_size=test_size,
        random_state=random_state,
        stratify=stratify,
    )

    model = LogisticRegression(
        class_weight="balanced",
        max_iter=1000,
        random_state=random_state,
    )
    model.fit(x_train, y_train)

    predictions = model.predict(x_test)
    report = classification_report(
        y_test,
        predictions,
        output_dict=True,
        zero_division=0,
    )
    counts = np.bincount(labels, minlength=2)
    cm = confusion_matrix(y_test, predictions).tolist()
    metrics = {
        "accuracy": round(float(accuracy_score(y_test, predictions)), 4),
        "precision": round(float(report["weighted avg"]["precision"]), 4),
        "recall": round(float(report["weighted avg"]["recall"]), 4),
        "f1": round(float(report["weighted avg"]["f1-score"]), 4),
        "confusion_matrix": cm,
        "training_samples": int(len(x_train)),
        "test_samples": int(len(x_test)),
        "positive_samples": int(counts[1]),
        "negative_samples": int(counts[0]),
        "max_features": int(max_features),
    }
    return model, embedder, metrics


def write_model_registry(
    model: LogisticRegression,
    embedder: TokenEmbedder,
    metrics: dict,
    registry_path: str | Path,
    version: str,
    notes: str = "",
) -> Path:
    """Write registry files."""
    registry = Path(registry_path)
    version_dir = registry / version
    version_dir.mkdir(parents=True, exist_ok=True)

    with (version_dir / "model.pkl").open("wb") as target:
        pickle.dump(model, target)
    with (version_dir / "vectorizer.pkl").open("wb") as target:
        pickle.dump(embedder, target)

    metadata = {
        "version": version,
        "trained_at_utc": int(datetime.now(timezone.utc).timestamp()),
        "input_schema": INPUT_SCHEMA,
        "output_schema": OUTPUT_SCHEMA,
        "result_required_fields": RESULT_REQUIRED_FIELDS,
        "result_context_fields": RESULT_CONTEXT_FIELDS,
        "training_samples": metrics["training_samples"],
        "test_samples": metrics["test_samples"],
        "accuracy": metrics["accuracy"],
        "precision": metrics["precision"],
        "recall": metrics["recall"],
        "f1": metrics["f1"],
        "confusion_matrix": metrics["confusion_matrix"],
        "positive_samples": metrics["positive_samples"],
        "negative_samples": metrics["negative_samples"],
        "embedding": embedder.name,
        "embedding_version": embedder.version,
        "max_features": metrics["max_features"],
        "notes": notes,
    }
    with (version_dir / "metadata.json").open("w", encoding="utf-8") as target:
        json.dump(metadata, target, indent=2)

    # latest link
    latest = registry / "latest"
    temp = registry / f".latest-{version}"
    if temp.exists() or temp.is_symlink():
        temp.unlink()
    try:
        temp.symlink_to(version_dir.resolve(), target_is_directory=True)
        os.replace(temp, latest)
    except OSError:
        if latest.exists() or latest.is_symlink():
            if latest.is_dir() and not latest.is_symlink():
                raise
            latest.unlink()
        latest.write_text(version, encoding="utf-8")

    return version_dir


def train_and_save(
    labeled_path: str | Path,
    registry_path: str | Path,
    version: str,
    max_features: int = 10000,
    notes: str = "",
) -> dict:
    """Train and save."""
    token_lists, labels = load_labeled(labeled_path)
    model, embedder, metrics = train_model(
        token_lists,
        labels,
        max_features=max_features,
    )
    version_dir = write_model_registry(
        model,
        embedder,
        metrics,
        registry_path,
        version,
        notes=notes,
    )
    return {"version_dir": str(version_dir), **metrics}


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the P4 sentiment model.")
    parser.add_argument(
        "--input",
        default="ml/training/data/labeled.jsonl",
        help="Labeled JSONL input.",
    )
    parser.add_argument(
        "--registry",
        default=os.getenv("MODEL_REGISTRY_PATH", "./models"),
        help="Model registry path.",
    )
    parser.add_argument(
        "--version",
        default=os.getenv("MODEL_VERSION", "v1"),
        help="Model version.",
    )
    parser.add_argument(
        "--max-features",
        type=int,
        default=10000,
        help="TF-IDF max features.",
    )
    parser.add_argument("--notes", default="", help="Metadata notes.")
    args = parser.parse_args()

    summary = train_and_save(
        args.input,
        args.registry,
        args.version,
        max_features=args.max_features,
        notes=args.notes,
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
