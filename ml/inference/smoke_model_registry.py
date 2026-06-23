"""Smoke test model registry handoff."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from docs.validate_schemas import validate
from ml.inference.scoring import load_model, new_window_counts, score_clean_comment


def parse_keywords(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def iter_clean_comments(path: Path):
    with path.open(encoding="utf-8") as source:
        for line in source:
            if line.strip():
                yield json.loads(line)


def run_smoke(
    registry: Path,
    sample_file: Path,
    keywords: list[str],
    window_seconds: int,
) -> dict:
    model, embedder, version, metadata = load_model(registry)
    counts = new_window_counts()

    for clean in iter_clean_comments(sample_file):
        scored = score_clean_comment(
            clean,
            model,
            embedder,
            version,
            keywords,
            window_seconds,
            counts,
        )
        if not scored:
            continue

        key, result = scored[0]
        errors = validate("results", result)
        if errors:
            raise ValueError(f"Invalid Schema C output: {errors}")

        return {
            "ok": True,
            "model_version": version,
            "accuracy": metadata.get("accuracy"),
            "kafka_key": key,
            "result": result,
        }

    raise ValueError("No sample comment matched the requested keywords.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Smoke test P4/P5 model handoff.")
    parser.add_argument("--registry", default="./models", help="Model registry path.")
    parser.add_argument(
        "--sample-file",
        default="docs/sample_clean_1000.jsonl",
        help="Schema B JSONL sample.",
    )
    parser.add_argument(
        "--keywords",
        default="Android,Apple",
        help="Comma-separated keywords.",
    )
    parser.add_argument("--window-seconds", type=int, default=3600)
    args = parser.parse_args()

    summary = run_smoke(
        Path(args.registry),
        Path(args.sample_file),
        parse_keywords(args.keywords),
        args.window_seconds,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
