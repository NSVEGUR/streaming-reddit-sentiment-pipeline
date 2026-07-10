"""
preprocessing/cleaner.py

Transforms raw Reddit comments (Schema A) into cleaned, tokenised comments
(Schema B) for the Kafka/Flink pipeline. 

Stage 1 does quick cleanup and filtering.
Stage 2 does heavier NLP work such as language detection, contraction expansion,
emoji/emoticon preservation, and tokenization.

Performance-critical design decisions:

  1. Language detection uses fastText lid.176 (microsecond inference)
     instead of langdetect (millisecond inference) — ~100x faster.
  2. An English fast-path heuristic (ASCII + stopword hits) skips model
     inference entirely for the ~80% of comments that are obviously English.
  3. All contractions are expanded in ONE combined regex pass instead of
     68 separate passes per comment.
  4. Language is detected BEFORE contraction expansion, so non-English
     comments skip the contraction pass and tokenisation entirely.
"""

import json
import re
import html
from pathlib import Path
from typing import Optional

# fastText language identification (primary, fast)
FASTTEXT_MODEL_PATH = "/models-lid/lid.176.ftz"
FT_MODEL = None
try:
    import fasttext
    fasttext.FastText.eprint = lambda *a, **k: None  # silence load warning
    FT_MODEL = fasttext.load_model(FASTTEXT_MODEL_PATH)
    print("cleaner: fastText lid.176 model loaded")
except Exception as ft_err:
    print(f"cleaner: fastText unavailable ({ft_err}), falling back to langdetect")

# ── langdetect (fallback only) ────────────────────────────────────────────
from langdetect import DetectorFactory, LangDetectException, detect

# Keep langdetect fallback results stable between runs
DetectorFactory.seed = 0
# Warm up langdetect once so profile loading does not happen on the first real message
try:
    detect("warmup text to force langdetect profile loading")
except LangDetectException as warmup_err:
    print(f"WARNING: langdetect warmup failed: {warmup_err}")


# ── File paths ────────────────────────────────────────────────────────────
# Helper files stored in the same directory as cleaner.py
STOPWORDS_FILE    = Path(__file__).with_name("stopwords_en.txt")
CONTRACTIONS_FILE = Path(__file__).with_name("contractions_en.txt")
BOT_PATTERNS_FILE = Path(__file__).with_name("bot_patterns.txt")


# ── Compiled regex patterns ───────────────────────────────────────────────
# Compile regex patterns once so they can be reused for every comment
EMOJI_PATTERN = re.compile(
    "[\U0001F300-\U0001F5FF\U0001F600-\U0001F64F\U0001F680-\U0001F9FF"
    "\U00002600-\U000026FF\U00002700-\U000027BF]",
    flags=re.UNICODE,
)
EMOTICON_PATTERN          = re.compile(r"(?<![\w/])(?:[:;=8xX][-o*]?[)(DPp/\\]|<3)(?!\w)")
URL_PATTERN               = re.compile(r"https?://\S+|www\.\S+")
MD_LINK_PATTERN           = re.compile(r"\[([^\]]+)\]\([^)]+\)")
MD_QUOTE_PATTERN          = re.compile(r"(?m)^\s*>\s?")
PUNCTUATION_SPLIT_PATTERN = re.compile(r"([!?]+)")
TOKEN_SPLIT_PATTERN       = re.compile(r"[\s,;:\"'()\[\]{}<>|\\/@#$%^&*+=~`.-]+")
NUMBERS_ONLY_PATTERN      = re.compile(r"\d+")
ALPHA_WORDS_PATTERN       = re.compile(r"[^\W\d_]+", flags=re.UNICODE)
SENTIMENT_PUNCT_PATTERN   = re.compile(r"[!?]+")


# ── Resource loaders ──────────────────────────────────────────────────────
# Load words that should be removed from final tokens
def load_stopwords(path: Path = STOPWORDS_FILE) -> set:
    with open(path, "r", encoding="utf-8") as f:
        return {line.strip().lower() for line in f if line.strip()}

# Load contraction mappings such as don't -> do not
def load_contractions(path: Path = CONTRACTIONS_FILE) -> dict:
    contractions = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            contraction, expanded = line.split("=", 1)
            contractions[contraction.lower()] = expanded.lower()
    return contractions

# Load repeated bot/moderation phrases that should be skipped
def load_bot_patterns(path: Path = BOT_PATTERNS_FILE) -> list:
    with open(path, "r", encoding="utf-8") as f:
        return [
            line.strip().lower()
            for line in f
            if line.strip() and not line.startswith("#")
        ]

# Load helper data once when the worker starts
STOPWORDS    = load_stopwords()
CONTRACTIONS = load_contractions()
BOT_PATTERNS = load_bot_patterns()

# ── Single-pass contraction expansion (KEY OPTIMISATION) ─────────────────
# Build one regex for all contractions to avoid looping over every mapping
# One combined alternation pattern replaces 68 separate regex passes.
# Longest-first ordering prevents "can't" matching inside "can't've".
CONTRACTION_KEYS = sorted(CONTRACTIONS.keys(), key=len, reverse=True)
CONTRACTION_COMBINED_PATTERN = re.compile(
    r"\b(?:" + "|".join(re.escape(k) for k in CONTRACTION_KEYS) + r")\b",
    re.IGNORECASE,
)

# Expand one matched contraction while keeping simple casing
def expand_contraction_match(match: re.Match) -> str:
    original = match.group(0)
    expanded = CONTRACTIONS.get(original.lower())
    if expanded is None:
        return original
    if original.isupper():
        return expanded.upper()
    if original[:1].isupper():
        return expanded.capitalize()
    return expanded


# ── English fast-path heuristic ───────────────────────────────────────────
# The vast majority of Reddit comments are English and pure ASCII. If the
# text is ASCII and contains enough common English function words, we can
# classify it as English without invoking any model at all.

# Common English words used for a quick English-language shortcut
ENGLISH_HINT_WORDS = {
    "the", "and", "you", "that", "for", "this", "with", "have", "not",
    "are", "was", "but", "they", "his", "her", "she", "him", "what",
    "there", "just", "your", "about", "would", "like", "them", "when",
    "out", "get", "who", "will", "can", "all", "has", "had", "one",
}

# Detect the comment language using the fastest reliable method available
def detect_language(text: str) -> str:
    """
    Returns an ISO 639-1 language code, or 'unknown'.

    Three-tier strategy, fastest first:
      1. English fast-path heuristic  (near-zero cost, catches ~80%)
      2. fastText lid.176             (microseconds)
      3. langdetect                   (milliseconds, only if fastText missing)
    """
    words = ALPHA_WORDS_PATTERN.findall(text)
    # Very short comments are too unreliable for language detection
    if not words or len(words) < 5:
        return "unknown"

    # tier 1: obvious-English shortcut
    # If the text clearly looks English, skip model-based detection
    if text.isascii():
        hits = sum(1 for w in words if w.lower() in ENGLISH_HINT_WORDS)
        if hits >= 2:
            return "en"

    # tier 2: fastText
    # Use fastText when the model is available
    if FT_MODEL is not None:
        try:
            labels, confidences = FT_MODEL.predict(text.replace("\n", " "), k=1)
            if confidences[0] >= 0.5:
                return labels[0].replace("__label__", "")
            return "unknown"
        except Exception:
            return "unknown"

    # tier 3: langdetect fallback
    # Fall back to langdetect if fastText is unavailable
    try:
        return detect(text)
    except LangDetectException:
        return "unknown"

# Check whether the comment is a repeated bot/moderation template
def is_bot_or_moderation_comment(text: str) -> bool:
    text_lower = text.lower()
    return any(pattern in text_lower for pattern in BOT_PATTERNS)

# Check whether Reddit replaced the comment with a placeholder
def is_placeholder_comment(text: str) -> bool:
    return text.strip().lower() in {"[removed]", "[deleted]"}


# ── Pipeline stages ───────────────────────────────────────────────────────

# Stage 1 does cheap cleanup before heavy NLP work
def stage_1_fast_clean(raw: dict) -> dict:
    """
    Stage 1: fast pass.
    Flags bot/placeholder comments to skip NLP, strips HTML markup and URLs.
    """
    body     = raw.get("body", "")
    # Mark comments that should not go through NLP
    skip_nlp = is_placeholder_comment(body) or is_bot_or_moderation_comment(body)

    if skip_nlp:
        processed_body = ""
    else:
        # Clean only the processing copy; keep original_body unchanged
        processed_body = html.unescape(html.unescape(body))
        processed_body = processed_body.replace("\u200b", " ")
        processed_body = MD_LINK_PATTERN.sub(r"\1", processed_body)
        processed_body = MD_QUOTE_PATTERN.sub(" ", processed_body)
        processed_body = URL_PATTERN.sub(" ", processed_body)

    # Return an intermediate record for the second Flink stage
    return {
        "id":             raw["id"],
        "created_utc":    raw.get("created_utc"),
        "subreddit":      raw.get("subreddit"),
        "original_body":  body,
        "processed_body": processed_body,
        "skip_nlp":       skip_nlp,
    }

# Stage 2 performs language filtering, contraction expansion, and tokenization
def stage_2_heavy_nlp(intermediate_data: dict) -> Optional[dict]:
    """
    Stage 2: heavy NLP.

    Order of operations is chosen for throughput:
      1. detect language FIRST (cheap now, thanks to heuristic + fastText)
      2. non-English / unknown -> drop before the clean topic
      3. English               -> single-pass contraction expansion, then tokenise
    """
    # Start with the final Schema B structure
    base = {
        "id":            intermediate_data["id"],
        "created_utc":   intermediate_data["created_utc"],
        "subreddit":     intermediate_data["subreddit"],
        "language":      "unknown",
        "tokens":        [],
        "original_body": intermediate_data["original_body"],
    }

    # Drop placeholder and bot/moderation comments before the clean topic
    if intermediate_data.get("skip_nlp"):
        return None

    body = intermediate_data.get("processed_body", "")
    if not body.strip():
        return None

    # Normalize curly apostrophes so contraction matching works
    body = body.replace("\u2019", "'").replace("\u2018", "'")

    # 1. detect language on raw (pre-contraction) text — contractions do
    #    not affect detection accuracy, and this lets non-English skip
    #    the contraction pass entirely
    # Detect language before tokenization while the text is still readable
    language = detect_language(body)
    base["language"] = language

    # Only English comments are sent to the clean topic for embedding/model inference
    if language != "en":
        return None

    # 2. single-pass contraction expansion
    body = CONTRACTION_COMBINED_PATTERN.sub(expand_contraction_match, body)

    # protect emojis / emoticons with placeholders
    # Store emojis and emoticons temporarily so token splitting does not remove them
    emoji_tokens    = []
    emoticon_tokens = []

    # Replace each emoji with a temporary placeholder
    def protect_emoji(match: re.Match) -> str:
        emoji_tokens.append(match.group(0))
        return f" __EMOJI_{len(emoji_tokens) - 1}__ "

    # Replace each text emoticon with a temporary placeholder
    def protect_emoticon(match: re.Match) -> str:
        emoticon_tokens.append(match.group(0))
        return f" __EMOTICON_{len(emoticon_tokens) - 1}__ "

    # Protect sentiment symbols before splitting the text
    body = EMOJI_PATTERN.sub(protect_emoji, body)
    body = EMOTICON_PATTERN.sub(protect_emoticon, body)
    # Add spaces around ! and ? so they stay as separate tokens
    body = PUNCTUATION_SPLIT_PATTERN.sub(r" \1 ", body)

    # Split the cleaned text into raw token candidates
    raw_tokens = TOKEN_SPLIT_PATTERN.split(body)
    tokens = []

    for token in raw_tokens:
        # Skip empty values and pure numbers
        token = token.strip()
        if not token or NUMBERS_ONLY_PATTERN.fullmatch(token):
            continue

        # Restore protected emojis
        if token.startswith("__EMOJI_"):
            tokens.append(emoji_tokens[int(token[8:-2])])
            continue
        # Restore protected emoticons
        if token.startswith("__EMOTICON_"):
            tokens.append(emoticon_tokens[int(token[11:-2])])
            continue
        # Keep ! and ? as sentiment signals
        if SENTIMENT_PUNCT_PATTERN.fullmatch(token):
            tokens.append(token)
            continue

        token_lower = token.lower()
        # Remove stopwords and one-character tokens
        if token_lower in STOPWORDS or len(token_lower) <= 1:
            continue
        # Keep the remaining useful tokens
        tokens.append(token)

    # Add final tokens to the Schema B output
    base["tokens"] = tokens
    return base


# ── Convenience wrappers ──────────────────────────────────────────────────
# Local helper for tests and sample generation
def preprocess_comment(raw: dict) -> Optional[dict]:
    # Runs both pipeline stages in sequence (tests / sample scripts).
    return stage_2_heavy_nlp(stage_1_fast_clean(raw))

# Local helper for processing one JSONL line
def preprocess_json_line(line: str) -> Optional[str]:
    # Processes a single JSONL record, or returns None when the record is dropped.
    clean = preprocess_comment(json.loads(line))
    if clean is None:
        return None
    return json.dumps(clean, ensure_ascii=False)
