import json
from pathlib import Path

from ml.training.label_data import (
    NEGATIVE_LABEL,
    POSITIVE_LABEL,
    build_labeled_dataset,
    label_comment,
    validate_clean_comment,
)


class FakeAnalyzer:
    def polarity_scores(self, text: str) -> dict[str, float]:
        lowered = text.lower()
        if "love" in lowered:
            return {"compound": 0.8}
        if "hate" in lowered:
            return {"compound": -0.7}
        return {"compound": 0.0}


def test_label_comment_positive():
    clean = {
        "id": "x1",
        "created_utc": 1554076800,
        "subreddit": "technology",
        "language": "en",
        "tokens": ["love", "android"],
        "original_body": "I love Android",
    }

    labeled = label_comment(clean, analyzer=FakeAnalyzer())

    assert labeled is not None
    assert labeled["label"] == POSITIVE_LABEL
    assert labeled["tokens"] == ["love", "android"]


def test_label_comment_negative():
    clean = {
        "id": "x2",
        "created_utc": 1554076800,
        "subreddit": "technology",
        "language": "en",
        "tokens": ["hate", "battery"],
        "original_body": "I hate this battery",
    }

    labeled = label_comment(clean, analyzer=FakeAnalyzer())

    assert labeled is not None
    assert labeled["label"] == NEGATIVE_LABEL


def test_label_comment_skips_neutral_non_english_and_removed():
    base = {
        "id": "x3",
        "created_utc": 1554076800,
        "subreddit": "technology",
        "language": "en",
        "tokens": ["phone"],
        "original_body": "The phone exists",
    }

    assert label_comment(base, analyzer=FakeAnalyzer()) is None
    assert label_comment({**base, "language": "de"}, analyzer=FakeAnalyzer()) is None
    assert label_comment({**base, "original_body": "[removed]"}, analyzer=FakeAnalyzer()) is None


def test_validate_clean_comment_reports_schema_errors():
    errors = validate_clean_comment({"id": 123, "tokens": ["ok", 42]})

    assert "id must be str" in errors
    assert "tokens must contain only strings" in errors
    assert "missing created_utc" in errors


def test_build_labeled_dataset(tmp_path: Path):
    source = Path(__file__).parent / "fixtures" / "sample_clean_tiny.jsonl"
    output = tmp_path / "labeled.jsonl"

    summary = build_labeled_dataset(source, output, analyzer=FakeAnalyzer())

    assert summary == {"positive": 1, "negative": 1, "skipped": 3}
    rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert [row["id"] for row in rows] == ["pos1", "neg1"]
