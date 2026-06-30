'''
Demo/test cases for cleaner.py
Each test builds a small Schema A comment, runs preprocess_comment(), and checks that the Schema B output keeps the expected fields/tokens.
'''
import json
import sys

from cleaner import preprocess_comment

# ensuring emojis are printed correctly
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# printing original and cleaned output 
def print_case(name, raw, clean):
    print("=" * 72)
    print(name)
    print("Original body:")
    print(raw["body"])
    print("Clean output:")
    print(json.dumps(clean, ensure_ascii=False, indent=2))
    print()

# basic positive comment: checks stopword removal, casing preservation, and field dropping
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
    assert "Android" in clean["tokens"]
    assert "!" in clean["tokens"]
    assert "author" not in clean
    assert "score" not in clean
    assert "controversiality" not in clean
    return raw, clean

# negation is important for sentiment, so "not" must not be removed as a stopword
def test_negation_kept():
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
    return raw, clean

# contractions expanded so that negation is preserved for sentiment analysis
def test_contractions_preserve_negation():
    raw = {
        "id": "contract1",
        "author": "user",
        "created_utc": 1554076810,
        "body": "I don't like this phone and it won't work",
        "score": -1,
        "subreddit": "technology",
        "controversiality": 0,
    }

    clean = preprocess_comment(raw)

    assert "not" in clean["tokens"]
    assert "like" in clean["tokens"]
    assert "work" in clean["tokens"]
    assert "don" not in clean["tokens"]
    assert "won" not in clean["tokens"]
    return raw, clean


# uppercase contractions keep intensity after expansion
def test_uppercase_contractions_preserve_casing():
    raw = {
        "id": "contract_caps1",
        "author": "user",
        "created_utc": 1554076812,
        "body": "I DON'T like this phone and it WON'T work",
        "score": 5,
        "subreddit": "technology",
        "controversiality": 0,
    }

    clean = preprocess_comment(raw)

    assert "NOT" in clean["tokens"]
    assert "WILL" in clean["tokens"]
    assert "DON" not in clean["tokens"]
    assert "WON" not in clean["tokens"]
    return raw, clean


# contractions from Reddit comments expanded
def test_contraction_expanded():
    raw = {
        "id": "contract2",
        "author": "user",
        "created_utc": 1554076811,
        "body": "I don’t think it’s good",
        "score": -1,
        "subreddit": "technology",
        "controversiality": 0,
    }

    clean = preprocess_comment(raw)

    assert "not" in clean["tokens"]
    assert "think" in clean["tokens"]
    assert "good" in clean["tokens"]
    assert "don’t" not in clean["tokens"]
    assert "it’s" not in clean["tokens"]
    return raw, clean

# ! and ? are preserved 
def test_question_and_exclamation_kept():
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

    assert "Apple" in clean["tokens"]
    assert "terrible" in clean["tokens"]
    assert "?!" in clean["tokens"] or "?" in clean["tokens"] or "!" in clean["tokens"]
    return raw, clean

# useful word tokens keep casing, while stopword removal stays case-insensitive
def test_token_casing_preserved():
    raw = {
        "id": "case1",
        "author": "user",
        "created_utc": 1554076804,
        "body": "ANDROID Phones Are GREAT!",
        "score": 5,
        "subreddit": "technology",
        "controversiality": 0,
    }

    clean = preprocess_comment(raw)

    assert "ANDROID" in clean["tokens"]
    assert "Phones" in clean["tokens"]
    assert "GREAT" in clean["tokens"]
    assert "Are" not in clean["tokens"]
    assert "android" not in clean["tokens"]
    return raw, clean

# emojis preserved in tokenization as tokens
def test_emoji_preserved():
    raw = {
        "id": "emoji1",
        "author": "user",
        "created_utc": 1554076805,
        "body": "I love Android 😍!",
        "score": 10,
        "subreddit": "technology",
        "controversiality": 0,
    }

    clean = preprocess_comment(raw)

    assert "love" in clean["tokens"]
    assert "Android" in clean["tokens"]
    assert "😍" in clean["tokens"]
    assert "!" in clean["tokens"]
    return raw, clean

# text emoticons such as :) and :( are preserved as sentiment tokens
def test_text_emoticons_preserved():
    raw = {
        "id": "emoticon1",
        "author": "user",
        "created_utc": 1554076814,
        "body": "Nice work :) but poor grandma :(",
        "score": 3,
        "subreddit": "technology",
        "controversiality": 0,
    }

    clean = preprocess_comment(raw)

    assert "Nice" in clean["tokens"]
    assert ":)" in clean["tokens"]
    assert "poor" in clean["tokens"]
    assert ":(" in clean["tokens"]
    return raw, clean

# Reddit placeholder comments - [removed] and [deleted] kept for traceability but not used as sentiment tokens
def test_placeholder_comment_has_empty_tokens():
    raw = {
        "id": "removed1",
        "author": "user",
        "created_utc": 1554076806,
        "body": "[removed]",
        "score": 0,
        "subreddit": "AskReddit",
        "controversiality": 0,
    }

    clean = preprocess_comment(raw)

    assert clean["language"] == "unknown"
    assert clean["tokens"] == []
    assert clean["original_body"] == "[removed]"
    return raw, clean

# bot/moderation templates are kept for traceability but not used as sentiment tokens
def test_bot_moderation_comment_has_empty_tokens():
    raw = {
        "id": "bot1",
        "author": "AutoModerator",
        "created_utc": 1554076813,
        "body": "Your post has been automatically removed. I am a bot, and this action was performed automatically. Please contact the moderators.",
        "score": 1,
        "subreddit": "AskReddit",
        "controversiality": 0,
    }

    clean = preprocess_comment(raw)

    assert clean["language"] == "unknown"
    assert clean["tokens"] == []
    assert clean["original_body"] == raw["body"]
    return raw, clean

# single-word comments do not contain enough text for reliable language detection
def test_single_word_language_is_unknown():
    raw = {
        "id": "short1",
        "author": "user",
        "created_utc": 1554076800,
        "body": "H",
        "score": 0,
        "subreddit": "AskOuija",
        "controversiality": 0,
    }

    clean = preprocess_comment(raw)

    assert clean["language"] == "unknown"
    assert clean["tokens"] == []
    return raw, clean


# two-word comments do not contain enough text for reliable language detection
def test_two_word_language_is_unknown():
    raw = {
        "id": "short2",
        "author": "user",
        "created_utc": 1554076800,
        "body": "SBEVE LIVES",
        "score": 0,
        "subreddit": "dankmemes",
        "controversiality": 0,
    }

    clean = preprocess_comment(raw)

    assert clean["language"] == "unknown"
    assert clean["tokens"] == ["SBEVE", "LIVES"]
    return raw, clean


# short sentiment comments keep useful tokens even when their language is unknown
def test_short_sentiment_tokens_preserved():
    raw = {
        "id": "short3",
        "author": "user",
        "created_utc": 1554076800,
        "body": "Not good",
        "score": 0,
        "subreddit": "technology",
        "controversiality": 0,
    }

    clean = preprocess_comment(raw)

    assert clean["language"] == "unknown"
    assert clean["tokens"] == ["Not", "good"]
    return raw, clean

# URLs removed so that link fragments https, www, com do not become tokens
def test_replacing_urls():
    raw = {
        "id": "url1",
        "author": "user",
        "created_utc": 1554076807,
        "body": "Template: https://imgur.com/YvQkKSg This is useful!",
        "score": 1,
        "subreddit": "AskReddit",
        "controversiality": 0,
    }

    clean = preprocess_comment(raw)

    assert "Template" in clean["tokens"]
    assert "URL" not in clean["tokens"]
    assert "https" not in clean["tokens"]
    assert "imgur" not in clean["tokens"]
    assert "com" not in clean["tokens"]
    assert clean["original_body"] == raw["body"]
    return raw, clean

# cleaning HTML entities and Reddit quote markers before tokenization 
def test_html_and_reddit_markdown_cleaning():
    raw = {
        "id": "markup1",
        "author": "user",
        "created_utc": 1554076808,
        "body": "&gt; We don't do that here\n\nWilly Wonka &amp; The Chocolate Factory",
        "score": 1,
        "subreddit": "AskReddit",
        "controversiality": 0,
    }

    clean = preprocess_comment(raw)

    assert "gt" not in clean["tokens"]
    assert "amp" not in clean["tokens"]
    assert "Willy" in clean["tokens"]
    assert "Wonka" in clean["tokens"]
    assert "Chocolate" in clean["tokens"]
    assert "Factory" in clean["tokens"]
    assert clean["original_body"] == raw["body"]
    return raw, clean

# double-encoded zero-width HTML markers should not become x200b tokens
def test_zero_width_marker_removed():
    raw = {
        "id": "x200b1",
        "author": "user",
        "created_utc": 1554076809,
        "body": "This is useful &amp;#x200B; information",
        "score": 1,
        "subreddit": "AskReddit",
        "controversiality": 0,
    }

    clean = preprocess_comment(raw)

    assert "useful" in clean["tokens"]
    assert "information" in clean["tokens"]
    assert "x200b" not in clean["tokens"]
    assert "amp" not in clean["tokens"]
    assert clean["original_body"] == raw["body"]
    return raw, clean

# schema B should contain cleaned fields only, not raw-only fields like author or score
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
    return raw, clean

# running all test cases and printing Schema A and Schema B for each 
if __name__ == "__main__":
    demo_cases = [
        ("Basic comment: stopwords removed, sentiment words kept", test_basic_comment),
        ("Negation case: 'not' must be preserved", test_negation_kept),
        ("Contraction case: negation is preserved", test_contractions_preserve_negation),
        ("Uppercase contraction case: intensity casing is preserved", test_uppercase_contractions_preserve_casing),
        ("Curly contraction case: Reddit apostrophes are expanded", test_contraction_expanded),
        ("Punctuation case: ! and ? are sentiment signals", test_question_and_exclamation_kept),
        ("Casing case: useful tokens preserve original casing", test_token_casing_preserved),
        ("Emoji case: emojis are preserved as sentiment tokens", test_emoji_preserved),
        ("Text emoticon case: :) and :( are preserved as sentiment tokens", test_text_emoticons_preserved),
        ("Placeholder case: removed comments produce empty tokens", test_placeholder_comment_has_empty_tokens),
        ("Bot/moderation case: template comments produce empty tokens", test_bot_moderation_comment_has_empty_tokens),
        ("Single-word language case: language is unknown", test_single_word_language_is_unknown),
        ("Two-word language case: language is unknown", test_two_word_language_is_unknown),
        ("Short sentiment case: useful tokens are preserved", test_short_sentiment_tokens_preserved),
        ("URL case: link fragments are removed", test_replacing_urls),
        ("Schema case: output contains only Schema B fields", test_schema_b_fields_only),
        ("Markup case: HTML entities and Reddit quotes are cleaned", test_html_and_reddit_markdown_cleaning),
        ("Zero-width case: x200b marker is removed", test_zero_width_marker_removed),
    ]

    for name, test_func in demo_cases:
        raw_comment, clean_comment = test_func()
        print_case(name, raw_comment, clean_comment)
