from cleaner import preprocess_comment


def test_basic_comment():
    raw = {
        "id": "abc123",
        "author": "some_user",
        "created_utc": 1554076800,
        "body": "I love my Android phone!",
        "score": 42,
        "subreddit": "technology",
        "controversiality": 0,
    }

    clean = preprocess_comment(raw)

    assert clean["id"] == raw["id"]
    assert clean["created_utc"] == raw["created_utc"]
    assert clean["subreddit"] == raw["subreddit"]
    assert clean["original_body"] == raw["body"]
    assert isinstance(clean["tokens"], list)
    assert "love" in clean["tokens"]
    assert "android" in clean["tokens"]
    assert "!" in clean["tokens"]
    assert "author" not in clean
    assert "score" not in clean
    assert "controversiality" not in clean


def test_negation_is_kept():
    raw = {
        "id": "neg1",
        "author": "user",
        "created_utc": 1554076801,
        "body": "This is not good",
        "score": 1,
        "subreddit": "technology",
        "controversiality": 0,
    }

    clean = preprocess_comment(raw)

    assert "not" in clean["tokens"]
    assert "good" in clean["tokens"]


def test_question_and_exclamation_are_kept():
    raw = {
        "id": "punct1",
        "author": "user",
        "created_utc": 1554076802,
        "body": "Apple is terrible?!",
        "score": 1,
        "subreddit": "technology",
        "controversiality": 0,
    }

    clean = preprocess_comment(raw)

    assert "apple" in clean["tokens"]
    assert "terrible" in clean["tokens"]
    assert "?!" in clean["tokens"] or "?" in clean["tokens"] or "!" in clean["tokens"]


def test_schema_b_fields_only():
    raw = {
        "id": "schema1",
        "author": "user",
        "created_utc": 1554076803,
        "body": "The phone is bad",
        "score": -2,
        "subreddit": "technology",
        "controversiality": 0,
    }

    clean = preprocess_comment(raw)

    assert set(clean) == {
        "id",
        "created_utc",
        "subreddit",
        "language",
        "tokens",
        "original_body",
    }


if __name__ == "__main__":
    test_basic_comment()
    test_negation_is_kept()
    test_question_and_exclamation_are_kept()
    test_schema_b_fields_only()
    print("All cleaner tests passed.")
