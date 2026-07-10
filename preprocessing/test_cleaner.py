"""
Small executable checks for cleaner.py.

These tests intentionally match the current production behavior on 'main':
only English comments are emitted to the clean topic, while placeholder,
bot/moderation, empty, short/unknown-language, and non-English records return 'None'.
"""

import json
import sys

from cleaner import preprocess_comment, preprocess_json_line, stage_1_fast_clean

# Make emoji output readable in Windows terminals
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# Build a small raw Reddit comment for tests
def raw_comment(comment_id: str, body: str, subreddit: str = "technology") -> dict:
    # Build a minimal Schema A-like Reddit comment for tests.
    return {
        "id": comment_id,
        "author": "some_user",
        "created_utc": 1554076800,
        "body": body,
        "score": 42,
        "subreddit": subreddit,
        "controversiality": 0,
    }

# Check that the cleaner returns the expected Schema B fields
def assert_schema_b(clean: dict, raw: dict) -> None:
    assert set(clean) == {
        "id",
        "created_utc",
        "subreddit",
        "language",
        "tokens",
        "original_body",
    }
    assert clean["id"] == raw["id"]
    assert clean["created_utc"] == raw["created_utc"]
    assert clean["subreddit"] == raw["subreddit"]
    assert clean["original_body"] == raw["body"]
    assert clean["language"] == "en"
    assert isinstance(clean["tokens"], list)

# Basic English comments should become clean Schema B records
def test_basic_english_comment() -> tuple[dict, dict]:
    raw = raw_comment(
        "basic1",
        "This Android phone is really good and I love the camera quality!",
    )
    clean = preprocess_comment(raw)

    assert clean is not None
    assert_schema_b(clean, raw)
    assert "Android" in clean["tokens"]
    assert "good" in clean["tokens"]
    assert "love" in clean["tokens"]
    assert "!" in clean["tokens"]
    assert "author" not in clean
    assert "score" not in clean
    return raw, clean

# Contractions should expand so negation is preserved 
def test_negation_and_contractions() -> tuple[dict, dict]:
    raw = raw_comment(
        "contract1",
        "This phone doesn't work and I will not buy it again because it is bad.",
    )
    clean = preprocess_comment(raw)

    assert clean is not None
    assert "not" in clean["tokens"]
    assert "work" in clean["tokens"]
    assert "bad" in clean["tokens"]
    assert "doesn" not in clean["tokens"]
    return raw, clean

# Uppercase contractions should keep their emphasis
def test_uppercase_contraction_preserves_intensity() -> tuple[dict, dict]:
    raw = raw_comment(
        "caps1",
        "This phone DOESN'T work and I WILL NOT recommend it to anyone.",
    )
    clean = preprocess_comment(raw)

    assert clean is not None
    assert "NOT" in clean["tokens"]
    assert "WILL" in clean["tokens"]
    assert "DOESN" not in clean["tokens"]
    return raw, clean

# Emojis, emoticons, and !/? should survive tokenization
def test_emoji_emoticon_and_punctuation_preserved() -> tuple[dict, dict]:
    raw = raw_comment(
        "emoji1",
        "This update is amazing and the battery life feels great :) 😍!",
    )
    clean = preprocess_comment(raw)

    assert clean is not None
    assert ":)" in clean["tokens"]
    assert "😍" in clean["tokens"]
    assert "!" in clean["tokens"]
    return raw, clean

# URLs should be removed without leaving URL fragments as tokens
def test_urls_are_removed_from_processing_copy() -> tuple[dict, dict]:
    raw = raw_comment(
        "url1",
        "This useful template link is helpful for everyone https://imgur.com/YvQkKSg",
    )
    intermediate = stage_1_fast_clean(raw)
    clean = preprocess_comment(raw)

    assert "https" not in intermediate["processed_body"]
    assert "imgur" not in intermediate["processed_body"]
    assert clean is not None
    assert "URL" not in clean["tokens"]
    assert "https" not in clean["tokens"]
    assert "imgur" not in clean["tokens"]
    assert "com" not in clean["tokens"]
    return raw, clean

# Markdown link text should stay, but the link target should be removed
def test_markdown_visible_text_is_preserved() -> tuple[dict, dict]:
    raw = raw_comment(
        "markdown1",
        "This helpful article explains the issue and gives context: [read guide](https://example.com/path)",
    )
    clean = preprocess_comment(raw)

    assert clean is not None
    assert "read" in clean["tokens"]
    assert "guide" in clean["tokens"]
    assert "example" not in clean["tokens"]
    return raw, clean

# HTML entities, Reddit quotes, and zero-width markers should be cleaned
def test_html_quotes_and_zero_width_cleanup() -> tuple[dict, dict]:
    raw = raw_comment(
        "markup1",
        "&gt; We don't do that here\n\nThis useful text &amp;#x200B; stays readable.",
    )
    clean = preprocess_comment(raw)

    assert clean is not None
    assert "gt" not in clean["tokens"]
    assert "amp" not in clean["tokens"]
    assert "x200b" not in clean["tokens"]
    assert "useful" in clean["tokens"]
    assert "readable" in clean["tokens"]
    return raw, clean

# Reddit placeholder comments should not reach the clean topic
def test_placeholder_comment_is_dropped() -> tuple[dict, None]:
    raw = raw_comment("removed1", "[removed]", subreddit="AskReddit")
    clean = preprocess_comment(raw)

    assert clean is None
    return raw, clean

# Bot/moderation templates should be dropped before NLP
def test_bot_moderation_comment_is_dropped() -> tuple[dict, None]:
    raw = raw_comment(
        "bot1",
        "Your post has been automatically removed. I am a bot, and this action was performed automatically.",
        subreddit="AskReddit",
    )
    clean = preprocess_comment(raw)

    assert clean is None
    return raw, clean

# Very short text is too unreliable for language detection and should be dropped
def test_short_unknown_language_comment_is_dropped() -> tuple[dict, None]:
    raw = raw_comment("short1", "Not good")
    clean = preprocess_comment(raw)

    assert clean is None
    return raw, clean

# Non-English comments are filtered out of the clean topic
def test_non_english_comment_is_dropped() -> tuple[dict, None]:
    raw = raw_comment(
        "nonen1",
        "Das ist ein wirklich gutes Beispiel und ich mag dieses Telefon sehr.",
    )
    clean = preprocess_comment(raw)

    assert clean is None
    return raw, clean

# JSONL helper should return None when the cleaner drops a record
def test_preprocess_json_line_skips_dropped_records() -> tuple[dict, None]:
    raw = raw_comment("jsondrop1", "[deleted]", subreddit="AskReddit")
    clean_line = preprocess_json_line(json.dumps(raw))

    assert clean_line is None
    return raw, clean_line

# Print each check in a readable demo format
def print_case(name: str, raw: dict, clean: dict | None) -> None:
    print("=" * 72)
    print(name)
    print("Original body:")
    print(raw["body"])
    print("Clean output:")
    print(json.dumps(clean, ensure_ascii=False, indent=2))

# Run all checks when this file is executed directly
if __name__ == "__main__":
    demo_cases = [
        ("Basic English comment", test_basic_english_comment),
        ("Negation and contractions", test_negation_and_contractions),
        ("Uppercase contraction intensity", test_uppercase_contraction_preserves_intensity),
        ("Emoji, emoticon, and punctuation", test_emoji_emoticon_and_punctuation_preserved),
        ("URL removal", test_urls_are_removed_from_processing_copy),
        ("Markdown visible text", test_markdown_visible_text_is_preserved),
        ("HTML, quote, and zero-width cleanup", test_html_quotes_and_zero_width_cleanup),
        ("Placeholder is dropped", test_placeholder_comment_is_dropped),
        ("Bot/moderation is dropped", test_bot_moderation_comment_is_dropped),
        ("Short unknown-language comment is dropped", test_short_unknown_language_comment_is_dropped),
        ("Non-English comment is dropped", test_non_english_comment_is_dropped),
        ("JSONL wrapper skips dropped records", test_preprocess_json_line_skips_dropped_records),
    ]

    # Execute each check and print its input/output pair
    for case_name, test_func in demo_cases:
        raw_comment_data, clean_comment_data = test_func()
        print_case(case_name, raw_comment_data, clean_comment_data)

    print("=" * 72)
    # Show a final success message after all checks pass
    print(f"All {len(demo_cases)} cleaner checks passed.")
