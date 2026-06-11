"""Build labeled data for P4 training."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ml.training.label_data import build_labeled_dataset


def build_training_data(
    clean_input: str | Path,
    labeled_output: str | Path,
) -> dict[str, int]:
    """Build labeled JSONL from Schema B comments."""
    output_path = Path(labeled_output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    return build_labeled_dataset(clean_input, output_path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build P4 labeled training data.")
    parser.add_argument(
        "--input",
        default="docs/sample_clean_1000.jsonl",
        help="Schema B clean JSONL input.",
    )
    parser.add_argument(
        "--output",
        default="ml/training/data/labeled.jsonl",
        help="Labeled JSONL output.",
    )
    args = parser.parse_args()

    summary = build_training_data(args.input, args.output)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
