from ml.inference.scoring import latest_model_dir, new_window_counts, score_clean_comment


class FakeEmbedder:
    def transform_one(self, tokens):
        return tokens


class FakeModel:
    def __init__(self, prediction):
        self.prediction = prediction

    def predict(self, vectors):
        return [self.prediction]


def clean_comment(body="I love Android"):
    return {
        "id": "c1",
        "created_utc": 1554076810,
        "subreddit": "technology",
        "language": "en",
        "tokens": ["love", "android"],
        "original_body": body,
    }


def test_score_clean_comment_emits_schema_c_context():
    counts = new_window_counts()

    scored = score_clean_comment(
        clean_comment(),
        FakeModel(1),
        FakeEmbedder(),
        "v1",
        ["Android"],
        3600,
        counts,
    )

    key, result = scored[0]
    assert key == "Android|1554076800"
    assert result["positive_count"] == 1
    assert result["negative_count"] == 0
    assert result["positive_pct"] == 100.0
    assert result["negative_pct"] == 0.0
    assert result["model_version"] == "v1"
    assert result["subreddit"] == "technology"
    assert result["original_body"] == "I love Android"
    assert result["created_utc"] == 1554076810


def test_score_clean_comment_accumulates_per_keyword_window():
    counts = new_window_counts()
    model = FakeModel(0)

    first = score_clean_comment(
        clean_comment("Android battery is bad"),
        model,
        FakeEmbedder(),
        "v1",
        ["Android"],
        3600,
        counts,
    )
    second = score_clean_comment(
        clean_comment("Android screen is bad"),
        model,
        FakeEmbedder(),
        "v1",
        ["Android"],
        3600,
        counts,
    )

    assert first[0][1]["total_count"] == 1
    assert second[0][1]["total_count"] == 2
    assert second[0][1]["negative_count"] == 2


def test_score_clean_comment_skips_non_matching_keyword():
    scored = score_clean_comment(
        clean_comment("No tracked word here"),
        FakeModel(1),
        FakeEmbedder(),
        "v1",
        ["Android"],
        3600,
        new_window_counts(),
    )

    assert scored == []


def test_latest_model_dir_supports_text_pointer(tmp_path):
    version_dir = tmp_path / "v1"
    version_dir.mkdir()
    (tmp_path / "latest").write_text("v1", encoding="utf-8")

    assert latest_model_dir(tmp_path) == version_dir
