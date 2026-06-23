"""Retraining utility helpers."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Callable, Iterable, Iterator

from ml.training.label_data import SentimentAnalyzer, create_vader_analyzer, label_comment
from ml.training.train import train_and_save

CLEAN_TOPIC = "reddit.comments.clean"
DEFAULT_GROUP_ID = "group.training"
DEFAULT_RETRAIN_EVERY = 10000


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


def create_consumer(broker: str, group_id: str = DEFAULT_GROUP_ID):
    try:
        from confluent_kafka import Consumer
    except ImportError as exc:
        raise RuntimeError(
            "confluent-kafka is required for live retraining. Install "
            "`ml/training/requirements.txt` first."
        ) from exc

    consumer = Consumer(
        {
            "bootstrap.servers": broker,
            "group.id": group_id,
            "auto.offset.reset": "earliest",
            "enable.auto.commit": True,
        }
    )
    consumer.subscribe([CLEAN_TOPIC])
    return consumer


def iter_clean_messages(consumer) -> Iterator[dict]:
    while True:
        message = consumer.poll(1.0)
        if message is None:
            continue
        if message.error():
            print(f"Skipping Kafka error: {message.error()}")
            continue
        try:
            yield json.loads(message.value().decode("utf-8"))
        except Exception as exc:
            print(f"Skipping bad clean message: {exc}")


def run_retraining_loop(
    clean_messages: Iterable[dict],
    labeled_path: str | Path,
    registry_path: str | Path,
    retrain_every: int = DEFAULT_RETRAIN_EVERY,
    max_messages: int | None = None,
    analyzer: SentimentAnalyzer | None = None,
    train_func: Callable[..., dict] = train_and_save,
) -> dict[str, int | str | None]:
    analyzer = analyzer or create_vader_analyzer()
    existing_ids = load_existing_ids(labeled_path)
    buffer: list[dict] = []
    seen = 0
    labeled = 0
    skipped = 0
    retrained = 0
    latest_version: str | None = None

    for clean in clean_messages:
        seen += 1
        comment_id = clean.get("id")
        if isinstance(comment_id, str) and comment_id in existing_ids:
            skipped += 1
        else:
            row = label_comment(clean, analyzer=analyzer)
            if row is None:
                skipped += 1
            else:
                buffer.append(row)
                existing_ids.add(row["id"])
                labeled += 1

        if len(buffer) >= retrain_every:
            append_labeled_rows(buffer, labeled_path)
            buffer.clear()
            latest_version = get_next_version(registry_path)
            train_func(
                labeled_path,
                registry_path,
                latest_version,
                notes=f"Retrained after {labeled} new labeled comments.",
            )
            retrained += 1

        if max_messages is not None and seen >= max_messages:
            break

    if buffer:
        append_labeled_rows(buffer, labeled_path)

    return {
        "seen": seen,
        "labeled": labeled,
        "skipped": skipped,
        "retrained": retrained,
        "latest_version": latest_version,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run P4 live retraining.")
    parser.add_argument(
        "--broker",
        default=os.getenv("KAFKA_BROKER", "localhost:9094"),
        help="Kafka bootstrap server.",
    )
    parser.add_argument(
        "--group-id",
        default=os.getenv("TRAINING_GROUP_ID", DEFAULT_GROUP_ID),
        help="Kafka consumer group id.",
    )
    parser.add_argument(
        "--labeled-path",
        default=os.getenv(
            "LABELED_DATA_PATH",
            "ml/training/data/labeled_cumulative.jsonl",
        ),
        help="Cumulative labeled JSONL path.",
    )
    parser.add_argument(
        "--registry",
        default=os.getenv("MODEL_REGISTRY_PATH", "./models"),
        help="Model registry path.",
    )
    parser.add_argument(
        "--retrain-every",
        type=int,
        default=int(os.getenv("RETRAIN_EVERY_N", str(DEFAULT_RETRAIN_EVERY))),
        help="Retrain after this many new labeled rows.",
    )
    parser.add_argument(
        "--max-messages",
        type=int,
        default=None,
        help="Optional local test limit.",
    )
    args = parser.parse_args()

    consumer = create_consumer(args.broker, args.group_id)
    summary = run_retraining_loop(
        iter_clean_messages(consumer),
        args.labeled_path,
        args.registry,
        retrain_every=args.retrain_every,
        max_messages=args.max_messages,
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
