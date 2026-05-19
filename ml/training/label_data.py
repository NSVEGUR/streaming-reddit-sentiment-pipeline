"""Label Schema B comments for sentiment model training.

The assignment allows lexicons such as VADER for labeling data, but the deployed
sentiment method must be a trained model. This module therefore produces labels
for P4's training set; it is not the final inference method.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Protocol


POSITIVE_LABEL = 1
NEGATIVE_LABEL = 0
POSITIVE_THRESHOLD = 0.05
NEGATIVE_THRESHOLD = -0.05


class SentimentAnalyzer(Protocol):
    def polarity_scores(self, text: str) -> dict[str, float]:
        """Return sentiment scores containing at least a `compound` value."""


def create_vader_analyzer() -> SentimentAnalyzer:
    """Create the VADER analyzer used for label generation."""
    try:
        from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
    except ImportError as exc:
        raise RuntimeError(
            "vaderSentiment is required for real labeling. Install "
            "`ml/training/requirements.txt` first."
        ) from exc
    return SentimentIntensityAnalyzer()


def validate_clean_comment(clean: dict[str, Any]) -> list[str]:
    """Return schema/quality errors that make a comment unusable for labeling."""
    errors: list[str] = []
    required = {
        "id": str,
        "created_utc": int,
        "subreddit": str,
        "language": str,
        "tokens": list,
        "original_body": str,
    }
    for field, expected_type in required.items():
        if field not in clean:
            errors.append(f"missing {field}")
        elif not isinstance(clean[field], expected_type):
            errors.append(f"{field} must be {expected_type.__name__}")

    tokens = clean.get("tokens")
    if isinstance(tokens, list) and not all(isinstance(token, str) for token in tokens):
        errors.append("tokens must contain only strings")
    return errors


def label_comment(
    clean: dict[str, Any],
    analyzer: SentimentAnalyzer | None = None,
) -> dict[str, Any] | None:
    """Convert one Schema B comment into a labeled training example.

    Returns `None` when the comment is neutral or unsuitable for training.
    """
    if validate_clean_comment(clean):
        return None
    if clean["language"] != "en":
        return None
    if not clean["tokens"]:
        return None

    text = clean["original_body"].strip()
    if not text or text.lower() in {"[deleted]", "[removed]", "deleted", "removed"}:
        return None

    analyzer = analyzer or create_vader_analyzer()
    compound = float(analyzer.polarity_scores(text).get("compound", 0.0))

    if compound >= POSITIVE_THRESHOLD:
        label = POSITIVE_LABEL
    elif compound <= NEGATIVE_THRESHOLD:
        label = NEGATIVE_LABEL
    else:
        return None

    return {
        "id": clean["id"],
        "created_utc": clean["created_utc"],
        "subreddit": clean["subreddit"],
        "tokens": clean["tokens"],
        "label": label,
        "compound": compound,
        "language": clean["language"],
    }


def build_labeled_dataset(
    input_path: str | Path,
    output_path: str | Path,
    analyzer: SentimentAnalyzer | None = None,
) -> dict[str, int]:
    """Label a JSONL file of Schema B comments and write JSONL training rows."""
    analyzer = analyzer or create_vader_analyzer()
    counts = {"positive": 0, "negative": 0, "skipped": 0}

    with Path(input_path).open(encoding="utf-8") as source, Path(output_path).open(
        "w", encoding="utf-8"
    ) as target:
        for line in source:
            if not line.strip():
                continue
            labeled = label_comment(json.loads(line), analyzer=analyzer)
            if labeled is None:
                counts["skipped"] += 1
                continue

            target.write(json.dumps(labeled, ensure_ascii=False) + "\n")
            if labeled["label"] == POSITIVE_LABEL:
                counts["positive"] += 1
            else:
                counts["negative"] += 1

    return counts


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Build P4 labeled sentiment data.")
    parser.add_argument("--input", required=True, help="Schema B JSONL input path")
    parser.add_argument("--output", required=True, help="Labeled JSONL output path")
    args = parser.parse_args()

    summary = build_labeled_dataset(args.input, args.output)
    print(json.dumps(summary, indent=2))
