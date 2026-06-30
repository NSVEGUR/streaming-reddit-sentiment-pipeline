"""
preprocessing/cleaner.py

This file converts one raw Reddit comment into the clean Schema B format used
by the next project stages.

The logic is split into two parts for the streaming pipeline:
- stage_1_fast_clean(): quick checks and text cleanup
- stage_2_heavy_nlp(): slower NLP work such as language detection and tokenization

Flink can call the two stages separately, but preprocess_comment() is kept at
the bottom so we can still test the cleaner locally without running Kafka/Flink.
"""

import json
import re
import html
from pathlib import Path

from langdetect import DetectorFactory, LangDetectException, detect


# Keep langdetect results stable between runs.
DetectorFactory.seed = 0

# langdetect loads its language profiles on first use. 
# In Flink workers, doing this once when the file is imported avoids issues when real messages arrive.
try:
    detect("warmup text to force langdetect profile loading")
except LangDetectException as warmup_error:
    print(f"WARNING: langdetect warmup failed: {warmup_error}")


# These files sit in the same folder as cleaner.py.
STOPWORDS_FILE = Path(__file__).with_name("stopwords_en.txt")
CONTRACTIONS_FILE = Path(__file__).with_name("contractions_en.txt")
BOT_PATTERNS_FILE = Path(__file__).with_name("bot_patterns.txt")


# Regex patterns are compiled once so every Kafka message does not have to compile them again.
EMOJI_PATTERN = re.compile(
    "[\U0001F300-\U0001F5FF\U0001F600-\U0001F64F\U0001F680-\U0001F9FF"
    "\U00002600-\U000026FF\U00002700-\U000027BF]",
    flags=re.UNICODE,
)

# Common text emoticons that can carry sentiment, for example :), :D, and <3.
EMOTICON_PATTERN = re.compile(r"(?<![\w/])(?:[:;=8xX][-o*]?[)(DPp/\\]|<3)(?!\w)")
URL_PATTERN = re.compile(r"https?://\S+|www\.\S+")
MD_LINK_PATTERN = re.compile(r"\[([^\]]+)\]\([^)]+\)")
MD_QUOTE_PATTERN = re.compile(r"(?m)^\s*>\s?")
PUNCTUATION_SPLIT_PATTERN = re.compile(r"([!?]+)")
TOKEN_SPLIT_PATTERN = re.compile(r"[\s,;:\"'()\[\]{}<>|\\/@#$%^&*+=~`.-]+")
NUMBERS_ONLY_PATTERN = re.compile(r"\d+")
ALPHA_WORDS_PATTERN = re.compile(r"[^\W\d_]+", flags=re.UNICODE)


# Load stopwords that should be removed from final tokens.
def load_stopwords(path: Path = STOPWORDS_FILE) -> set[str]:
    with open(path, "r", encoding="utf-8") as file:
        return {line.strip().lower() for line in file if line.strip()}


# Load contraction mappings such as don't -> do not.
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


# Load repeated bot/moderation phrases that should skip NLP.
def load_bot_patterns(path: Path = BOT_PATTERNS_FILE) -> list[str]:
    with open(path, "r", encoding="utf-8") as file:
        return [
            line.strip().lower()
            for line in file
            if line.strip() and not line.startswith("#")
        ]

# Load lookup data once so it can be reused for every Kafka message.
STOPWORDS = load_stopwords()
CONTRACTIONS = load_contractions()
BOT_PATTERNS = load_bot_patterns()


# Detect comment language after basic cleanup.
def detect_language(text: str) -> str:
    # Return the detected language, or 'unknown' when the text is too short.
    words = ALPHA_WORDS_PATTERN.findall(text)

    # Very short comments often get wrong language labels, so returning 'unkonwn' in this case 
    if not words or len(words) < 3:
        return "unknown"

    try:
        return detect(text)
    except LangDetectException:
        return "unknown"


# Check whether the comment looks like a bot/moderation template.
def is_bot_or_moderation_comment(text: str) -> bool:
    text_for_check = text.lower()
    return any(pattern in text_for_check for pattern in BOT_PATTERNS)


# Check whether Reddit replaced the comment with placeholders [removed] [deleted]  
def is_placeholder_comment(text: str) -> bool:
    return text.strip().lower() in {"[removed]", "[deleted]"}


# Run cheap cleanup before heavier NLP work.
def stage_1_fast_clean(raw: dict) -> dict:
    """
    Do the cheap part of preprocessing first.

    This stage decides whether a comment should skip NLP, and cleans markup/URLs
    for the comments that still need normal processing.
    """
    body = raw.get("body", "")

    # These records stay traceable in the output, but there is no useful text to tokenize or detect language from.
    skip_nlp = is_placeholder_comment(body) or is_bot_or_moderation_comment(body)

    if skip_nlp:
        processed_body = ""
    else:
        # Clean a processing copy only. original_body is kept unchanged.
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


# Run language detection and tokenization for comments that need NLP.
def stage_2_heavy_nlp(intermediate_data: dict) -> dict:
    """
    Do the heavier NLP work and return the final Schema B record.

    This stage expands contractions, detects language, creates tokens, and keeps
    sentiment-related symbols such as emojis, emoticons, !, and ?.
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

    # Make curly apostrophes match the contractions file.
    body = body.replace("’", "'")

    # Keep simple capitalization when replacing contractions.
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

    # Detect language before tokenization, while the text is still in sentence form.
    language = detect_language(body)

    # Protect emojis/emoticons before splitting punctuation, otherwise symbols like :) and <3 would be broken apart.
    emoji_tokens: list[str] = []
    emoticon_tokens: list[str] = []

    # Temporarily replace each emoji so token splitting does not remove it.
    def protect_emoji(match: re.Match) -> str:
        emoji_tokens.append(match.group(0))
        return f" __EMOJI_{len(emoji_tokens) - 1}__ "

    # Temporarily replace each text emoticon so punctuation splitting keeps it.
    def protect_emoticon(match: re.Match) -> str:
        emoticon_tokens.append(match.group(0))
        return f" __EMOTICON_{len(emoticon_tokens) - 1}__ "

    # Replace emojis and emoticons with temporary placeholders before splitting text.
    body = EMOJI_PATTERN.sub(protect_emoji, body)
    body = EMOTICON_PATTERN.sub(protect_emoticon, body)

    # Add spaces around ! and ? so they can be kept as separate sentiment tokens.
    body = PUNCTUATION_SPLIT_PATTERN.sub(r" \1 ", body)

    # Split the cleaned text into rough tokens.
    raw_tokens = TOKEN_SPLIT_PATTERN.split(body)
    tokens: list[str] = []

    for token in raw_tokens:
        token = token.strip()

        # Skip empty tokens and tokens that are only numbers.
        if not token or NUMBERS_ONLY_PATTERN.fullmatch(token):
            continue

        # Restore protected emojis back into the final token list.
        if token.startswith("__EMOJI_"):
            tokens.append(emoji_tokens[int(token[8:-2])])
            continue

        # Restore protected text emoticons like :) or <3.
        if token.startswith("__EMOTICON_"):
            tokens.append(emoticon_tokens[int(token[11:-2])])
            continue

        # Keep ! and ? because they can be useful for sentiment.
        if re.fullmatch(r"[!?]+", token):
            tokens.append(token)
            continue

        token_lower = token.lower()

        # Remove stopwords and one-character tokens.
        if token_lower in STOPWORDS or len(token_lower) <= 1:
            continue

        # Keep the remaining useful token.
        tokens.append(token)

    # Return the final cleaned comment in Schema B format.
    return {
        "id": intermediate_data["id"],
        "created_utc": intermediate_data["created_utc"],
        "subreddit": intermediate_data["subreddit"],
        "language": language,
        "tokens": tokens,
        "original_body": intermediate_data["original_body"],
    }


# Run both stages together for local testing and sample generation.
def preprocess_comment(raw: dict) -> dict:
    """
    Run both stages for local tests and sample generation.

    The Flink job can still call stage_1_fast_clean() and stage_2_heavy_nlp() directly 
    when it wants to manage the two steps separately.
    """
    intermediate = stage_1_fast_clean(raw)
    return stage_2_heavy_nlp(intermediate)


# Convert one raw JSONL line into one clean JSONL line.
def preprocess_json_line(line: str) -> str:
    # Clean one raw JSONL line and return one Schema B JSON string.
    raw = json.loads(line)
    clean = preprocess_comment(raw)
    return json.dumps(clean, ensure_ascii=False)

