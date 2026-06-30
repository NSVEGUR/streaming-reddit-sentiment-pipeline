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
"""

import json
import re
import html
from pathlib import Path

from langdetect import DetectorFactory, LangDetectException, detect

# ── Language detection setup ─────────────────────────────────────────────
DetectorFactory.seed = 0  # makes detection deterministic, set once at import

# PyFlink's Beam SDK harness runs this module inside a sandboxed worker
# subprocess. langdetect lazily loads its language profile data on first
# use, and that lazy load can silently fail in that sandboxed context.
# Calling detect() once here, at import time, forces profile loading to
# happen eagerly and reliably before any real Kafka messages are processed.
try:
    detect("warmup text to force langdetect profile loading")
except LangDetectException as warmup_error:
    print(f"WARNING: langdetect warmup failed: {warmup_error}")


# ── File paths ────────────────────────────────────────────────────────────
STOPWORDS_FILE = Path(__file__).with_name("stopwords_en.txt")
CONTRACTIONS_FILE = Path(__file__).with_name("contractions_en.txt")
BOT_PATTERNS_FILE = Path(__file__).with_name("bot_patterns.txt")


# ── Compiled regex patterns (compiled once for performance) ─────────────
# We compile these at the module level so they are cached in memory on the Flink 
# TaskManagers. Compiling regex inside the map functions would cause massive CPU overhead.
# Matches standard Unicode emoji blocks
EMOJI_PATTERN = re.compile(
    "[\U0001F300-\U0001F5FF\U0001F600-\U0001F64F\U0001F680-\U0001F9FF"
    "\U00002600-\U000026FF\U00002700-\U000027BF]",
    flags=re.UNICODE,
)
# Matches common text-based emoticons (e.g., :D, <3, 8-)) using lookbehinds/lookaheads
# to avoid accidental matches inside URLs or code snippets.
EMOTICON_PATTERN = re.compile(r"(?<![\w/])(?:[:;=8xX][-o*]?[)(DPp/\\]|<3)(?!\w)")
URL_PATTERN = re.compile(r"https?://\S+|www\.\S+")
MD_LINK_PATTERN = re.compile(r"\[([^\]]+)\]\([^)]+\)")
MD_QUOTE_PATTERN = re.compile(r"(?m)^\s*>\s?")
PUNCTUATION_SPLIT_PATTERN = re.compile(r"([!?]+)")
TOKEN_SPLIT_PATTERN = re.compile(r"[\s,;:\"'()\[\]{}<>|\\/@#$%^&*+=~`.-]+")
NUMBERS_ONLY_PATTERN = re.compile(r"\d+")
ALPHA_WORDS_PATTERN = re.compile(r"[^\W\d_]+", flags=re.UNICODE)

# ── Resource loaders ─────────────────────────────────────────────────────
# Loading files at the module level ensures the I/O happens exactly once during 
# worker initialization, rather than reading from disk for every single Kafka record.
def load_stopwords(path: Path = STOPWORDS_FILE) -> set[str]:
    with open(path, "r", encoding="utf-8") as file:
        return {line.strip().lower() for line in file if line.strip()}


def load_contractions(path: Path = CONTRACTIONS_FILE) -> dict[str, str]:
    contractions = {}
    with open(path, "r", encoding="utf-8") as file:
        for line in file:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            contraction, expanded = line.split("=", 1)
            contractions[contraction.lower()] = expanded.lower()
    return contractions


def load_bot_patterns(path: Path = BOT_PATTERNS_FILE) -> list[str]:
    with open(path, "r", encoding="utf-8") as file:
        return [
            line.strip().lower()
            for line in file
            if line.strip() and not line.startswith("#")
        ]


STOPWORDS = load_stopwords()
CONTRACTIONS = load_contractions()
BOT_PATTERNS = load_bot_patterns()


# ── Detection helpers ─────────────────────────────────────────────────────
def detect_language(text: str) -> str:
    """Returns an ISO 639-1 language code, or 'unknown' if detection fails
    or the text is too short to reliably classify."""
    words = ALPHA_WORDS_PATTERN.findall(text)
    # langdetect becomes highly inaccurate with very short texts. 
    # Bypassing it for <3 words saves compute and reduces false positives.
    if not words or len(words) < 3:
        return "unknown"
    try:
        return detect(text)
    except LangDetectException:
        return "unknown"


def is_bot_or_moderation_comment(text: str) -> bool:
    text_for_check = text.lower()
    return any(pattern in text_for_check for pattern in BOT_PATTERNS)


def is_placeholder_comment(text: str) -> bool:
    return text.strip().lower() in {"[removed]", "[deleted]"}


# ── Pipeline stages ───────────────────────────────────────────────────────
def stage_1_fast_clean(raw: dict) -> dict:
    """
    Stage 1: fast pass.
    Flags bot/placeholder comments to skip NLP, and strips HTML markup
    and URLs from everything else.
    """
    body = raw.get("body", "")
    # Early evaluation. If it's a bot or deleted comment, we flag it.
    # This prevents the pipeline from wasting heavy CPU cycles on garbage data later.
    skip_nlp = is_placeholder_comment(body) or is_bot_or_moderation_comment(body)

    if skip_nlp:
        processed_body = ""
    else:
        # standardizing text layout before downstream parsing
        processed_body = html.unescape(html.unescape(body))
        processed_body = processed_body.replace("\u200b", " ")
        processed_body = MD_LINK_PATTERN.sub(r"\1", processed_body)
        processed_body = MD_QUOTE_PATTERN.sub(" ", processed_body)
        processed_body = URL_PATTERN.sub(" URL ", processed_body)

    return {
        "id": raw["id"],
        "created_utc": raw.get("created_utc"),
        "subreddit": raw.get("subreddit"),
        "original_body": body,
        "processed_body": processed_body,
        "skip_nlp": skip_nlp,
    }


def stage_2_heavy_nlp(intermediate_data: dict) -> dict:
    """
    Stage 2: heavy NLP.
    Expands contractions, detects language, and tokenises - preserving
    emojis, text emoticons, and sentiment-bearing punctuation (! and ?).
    """
    if intermediate_data.get("skip_nlp"):
        return {
            "id": intermediate_data["id"],
            "created_utc": intermediate_data["created_utc"],
            "subreddit": intermediate_data["subreddit"],
            "language": "unknown",
            "tokens": [],
            "original_body": intermediate_data["original_body"],
        }

    body = intermediate_data.get("processed_body", "")

    # normalise curly apostrophes to straight before contraction expansion
    body = body.replace("’", "'")

    def match_contraction_case(expanded: str, original: str) -> str:
        if original.isupper():
            return expanded.upper()
        if original[:1].isupper():
            return expanded.capitalize()
        return expanded

    for contraction, expanded in CONTRACTIONS.items():
        pattern = r"\b{}\b".format(re.escape(contraction))
        body = re.sub(
            pattern,
            lambda match: match_contraction_case(expanded, match.group(0)),
            body,
            flags=re.IGNORECASE,
        )

    # detect language once on the full expanded text, before tokenisation
    # breaks it apart into fragments
    language = detect_language(body)

    # protect emojis and emoticons with placeholders so punctuation
    # splitting doesn't destroy them
    emoji_tokens: list[str] = []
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
        "id": intermediate_data["id"],
        "created_utc": intermediate_data["created_utc"],
        "subreddit": intermediate_data["subreddit"],
        "language": language,
        "tokens": tokens,
        "original_body": intermediate_data["original_body"],
    }


# # ── Convenience wrappers (used outside Flink: tests, sample generation) ──
# def preprocess_comment(raw: dict) -> dict:
#     """Runs both pipeline stages in sequence and returns the final
#     Schema B dict. Used by non-Flink contexts (tests, sample scripts)."""
#     intermediate = stage_1_fast_clean(raw)
#     return stage_2_heavy_nlp(intermediate)


# def preprocess_json_line(line: str) -> str:
#     """Processes a single JSONL record and returns the cleaned comment
#     as a JSON string."""
#     raw = json.loads(line)
#     clean = preprocess_comment(raw)
#     return json.dumps(clean, ensure_ascii=False)