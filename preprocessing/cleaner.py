"""
preprocessing/cleaner.py

Transforms raw Reddit comments (Schema A) into cleaned, tokenised comments
(Schema B) as defined in CONTRACTS.md.

Pipeline:
    Stage 1 (stage_1_fast_clean)  - filters bot/placeholder comments,
                                     strips HTML markup and URLs
    Stage 2 (stage_2_heavy_nlp)   - expands contractions, detects language,
                                     tokenises while preserving emojis,
                                     emoticons, and sentiment punctuation

Key optimisation: all contraction regex patterns are pre-compiled once at
module load time rather than inside the per-comment processing loop.
"""

import json
import re
import html
from pathlib import Path

from langdetect import DetectorFactory, LangDetectException, detect

# ── Language detection setup ─────────────────────────────────────────────
DetectorFactory.seed = 0  # deterministic detection, set once at import

# PyFlink's Beam SDK harness runs this module inside a sandboxed worker
# subprocess. langdetect lazily loads its language profile data on first
# use, and that lazy load silently fails in that sandboxed context.
# Calling detect() once here at import time forces eager profile loading
# before any real Kafka messages are processed.
try:
    detect("warmup text to force langdetect profile loading")
except LangDetectException as _warmup_err:
    print(f"WARNING: langdetect warmup failed: {_warmup_err}")


# ── File paths ────────────────────────────────────────────────────────────
STOPWORDS_FILE    = Path(__file__).with_name("stopwords_en.txt")
CONTRACTIONS_FILE = Path(__file__).with_name("contractions_en.txt")
BOT_PATTERNS_FILE = Path(__file__).with_name("bot_patterns.txt")


# ── Compiled regex patterns (compiled once at import for performance) ─────
EMOJI_PATTERN = re.compile(
    "[\U0001F300-\U0001F5FF\U0001F600-\U0001F64F\U0001F680-\U0001F9FF"
    "\U00002600-\U000026FF\U00002700-\U000027BF]",
    flags=re.UNICODE,
)
EMOTICON_PATTERN        = re.compile(r"(?<![\w/])(?:[:;=8xX][-o*]?[)(DPp/\\]|<3)(?!\w)")
URL_PATTERN             = re.compile(r"https?://\S+|www\.\S+")
MD_LINK_PATTERN         = re.compile(r"\[([^\]]+)\]\([^)]+\)")
MD_QUOTE_PATTERN        = re.compile(r"(?m)^\s*>\s?")
PUNCTUATION_SPLIT_PATTERN = re.compile(r"([!?]+)")
TOKEN_SPLIT_PATTERN     = re.compile(r"[\s,;:\"'()\[\]{}<>|\\/@#$%^&*+=~`.-]+")
NUMBERS_ONLY_PATTERN    = re.compile(r"\d+")
ALPHA_WORDS_PATTERN     = re.compile(r"[^\W\d_]+", flags=re.UNICODE)


# ── Resource loaders ──────────────────────────────────────────────────────
def load_stopwords(path: Path = STOPWORDS_FILE) -> set[str]:
    with open(path, "r", encoding="utf-8") as f:
        return {line.strip().lower() for line in f if line.strip()}


def load_contractions(path: Path = CONTRACTIONS_FILE) -> dict[str, str]:
    contractions: dict[str, str] = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            contraction, expanded = line.split("=", 1)
            contractions[contraction.lower()] = expanded.lower()
    return contractions


def load_bot_patterns(path: Path = BOT_PATTERNS_FILE) -> list[str]:
    with open(path, "r", encoding="utf-8") as f:
        return [
            line.strip().lower()
            for line in f
            if line.strip() and not line.startswith("#")
        ]


STOPWORDS   = load_stopwords()
CONTRACTIONS = load_contractions()
BOT_PATTERNS = load_bot_patterns()

# ── Pre-compiled contraction patterns (KEY OPTIMISATION) ─────────────────
# Compiling all 68 contraction regex patterns ONCE at module load instead
# of re-compiling them inside the per-comment loop saves ~68 re.compile()
# calls per comment — significant at millions of comments.
CONTRACTION_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\b{}\b".format(re.escape(k)), re.IGNORECASE), v)
    for k, v in CONTRACTIONS.items()
]


# ── Helpers ───────────────────────────────────────────────────────────────
def detect_language(text: str) -> str:
    """Returns an ISO 639-1 language code, or 'unknown' if detection fails
    or the text is too short to reliably classify (fewer than 5 words)."""
    words = ALPHA_WORDS_PATTERN.findall(text)
    if not words or len(words) < 5:
        return "unknown"
    try:
        return detect(text)
    except LangDetectException:
        return "unknown"


def is_bot_or_moderation_comment(text: str) -> bool:
    text_lower = text.lower()
    return any(pattern in text_lower for pattern in BOT_PATTERNS)


def is_placeholder_comment(text: str) -> bool:
    return text.strip().lower() in {"[removed]", "[deleted]"}


def _match_contraction_case(expanded: str, original: str) -> str:
    """Preserves the capitalisation style of the original contraction."""
    if original.isupper():
        return expanded.upper()
    if original[:1].isupper():
        return expanded.capitalize()
    return expanded


# ── Pipeline stages ───────────────────────────────────────────────────────
def stage_1_fast_clean(raw: dict) -> dict:
    """
    Stage 1: fast pass.

    Flags bot/placeholder comments to skip NLP, and strips HTML markup
    and URLs from everything else. Designed to be cheap so it can run
    at high throughput with low parallelism.
    """
    body     = raw.get("body", "")
    skip_nlp = is_placeholder_comment(body) or is_bot_or_moderation_comment(body)

    if skip_nlp:
        processed_body = ""
    else:
        processed_body = html.unescape(html.unescape(body))
        processed_body = processed_body.replace("\u200b", " ")
        processed_body = MD_LINK_PATTERN.sub(r"\1", processed_body)
        processed_body = MD_QUOTE_PATTERN.sub(" ", processed_body)
        processed_body = URL_PATTERN.sub(" URL ", processed_body)

    return {
        "id":            raw["id"],
        "created_utc":   raw.get("created_utc"),
        "subreddit":     raw.get("subreddit"),
        "original_body": body,
        "processed_body": processed_body,
        "skip_nlp":      skip_nlp,
    }


def stage_2_heavy_nlp(intermediate_data: dict) -> dict:
    """
    Stage 2: heavy NLP.

    Expands contractions using pre-compiled patterns, detects language,
    and tokenises — preserving emojis, text emoticons, and sentiment-bearing
    punctuation (! and ?).

    Non-English comments detected with confidence skip tokenisation entirely
    since the ML model (P4/P5) trains and infers on English only — this is
    a meaningful throughput optimisation at scale.
    """
    _empty_result = {
        "id":            intermediate_data["id"],
        "created_utc":   intermediate_data["created_utc"],
        "subreddit":     intermediate_data["subreddit"],
        "language":      "unknown",
        "tokens":        [],
        "original_body": intermediate_data["original_body"],
    }

    if intermediate_data.get("skip_nlp"):
        return _empty_result

    body = intermediate_data.get("processed_body", "")
    if not body.strip():
        return _empty_result

    # normalise curly apostrophes before contraction expansion
    body = body.replace("\u2019", "'").replace("\u2018", "'")

    # expand contractions using pre-compiled patterns (no per-comment compile)
    for pattern, expanded in CONTRACTION_PATTERNS:
        body = pattern.sub(
            lambda match: _match_contraction_case(expanded, match.group(0)),
            body,
        )

    # detect language once on the full expanded text, before tokenisation
    # breaks it into fragments
    language = detect_language(body)

    # skip heavy tokenisation for confidently non-English comments
    # P4 and P5 only process English — this saves significant CPU at scale
    if language not in ("en", "unknown"):
        return {
            "id":            intermediate_data["id"],
            "created_utc":   intermediate_data["created_utc"],
            "subreddit":     intermediate_data["subreddit"],
            "language":      language,
            "tokens":        [],
            "original_body": intermediate_data["original_body"],
        }

    # protect emojis and emoticons with placeholders so punctuation
    # splitting does not destroy them
    emoji_tokens:    list[str] = []
    emoticon_tokens: list[str] = []

    def protect_emoji(match: re.Match) -> str:
        emoji_tokens.append(match.group(0))
        return f" __EMOJI_{len(emoji_tokens) - 1}__ "

    def protect_emoticon(match: re.Match) -> str:
        emoticon_tokens.append(match.group(0))
        return f" __EMOTICON_{len(emoticon_tokens) - 1}__ "

    body = EMOJI_PATTERN.sub(protect_emoji, body)
    body = EMOTICON_PATTERN.sub(protect_emoticon, body)
    body = PUNCTUATION_SPLIT_PATTERN.sub(r" \1 ", body)

    raw_tokens = TOKEN_SPLIT_PATTERN.split(body)
    tokens: list[str] = []

    for token in raw_tokens:
        token = token.strip()
        if not token or NUMBERS_ONLY_PATTERN.fullmatch(token):
            continue

        if token.startswith("__EMOJI_"):
            tokens.append(emoji_tokens[int(token[8:-2])])
            continue
        if token.startswith("__EMOTICON_"):
            tokens.append(emoticon_tokens[int(token[11:-2])])
            continue
        if re.fullmatch(r"[!?]+", token):
            tokens.append(token)
            continue

        token_lower = token.lower()
        if token_lower in STOPWORDS or len(token_lower) <= 1:
            continue
        tokens.append(token)

    return {
        "id":            intermediate_data["id"],
        "created_utc":   intermediate_data["created_utc"],
        "subreddit":     intermediate_data["subreddit"],
        "language":      language,
        "tokens":        tokens,
        "original_body": intermediate_data["original_body"],
    }


# ── Convenience wrappers (used outside Flink: tests, sample scripts) ──────
def preprocess_comment(raw: dict) -> dict:
    """Runs both pipeline stages in sequence. Used by non-Flink contexts
    such as test scripts and sample generators."""
    return stage_2_heavy_nlp(stage_1_fast_clean(raw))


def preprocess_json_line(line: str) -> str:
    """Processes a single JSONL record and returns the cleaned comment
    as a JSON string."""
    return json.dumps(
        preprocess_comment(json.loads(line)),
        ensure_ascii=False,
    )