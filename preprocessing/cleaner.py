import json
import re
from pathlib import Path

try:
    from langdetect import DetectorFactory, LangDetectException, detect

    DetectorFactory.seed = 0
except ImportError:
    detect = None
    LangDetectException = Exception


STOPWORDS_FILE = Path(__file__).with_name("stopwords_en.txt")

EMOJI_PATTERN = re.compile(
    "["
    "\U0001F300-\U0001F5FF"
    "\U0001F600-\U0001F64F"
    "\U0001F680-\U0001F9FF"
    "\U00002600-\U000026FF"
    "\U00002700-\U000027BF"
    "]",
    flags=re.UNICODE,
)


def load_stopwords(path=STOPWORDS_FILE):
    with open(path, "r", encoding="utf-8") as file:
        return {line.strip().lower() for line in file if line.strip()}


STOPWORDS = load_stopwords()


def detect_language(text):
    if not text.strip() or detect is None:
        return "unknown"

    try:
        return detect(text)
    except LangDetectException:
        return "unknown"


def tokenize(text):
    emoji_tokens = []

    def protect_emoji(match):
        placeholder = "__EMOJI_{}__".format(len(emoji_tokens))
        emoji_tokens.append(match.group(0))
        return " {} ".format(placeholder)

    text = EMOJI_PATTERN.sub(protect_emoji, text)
    text = re.sub(r"([!?]+)", r" \1 ", text)

    raw_tokens = re.split(r"[\s,;:\"'()\[\]{}<>|\\/@#$%^&*+=~`.-]+", text)

    tokens = []

    for token in raw_tokens:
        token = token.strip()

        if not token:
            continue

        if token.startswith("__EMOJI_") and token.endswith("__"):
            index = int(token[8:-2])
            tokens.append(emoji_tokens[index])
            continue

        if re.fullmatch(r"[!?]+", token):
            tokens.append(token)
            continue

        if re.fullmatch(r"\d+", token):
            continue

        token = token.lower()

        if token in STOPWORDS:
            continue

        if len(token) <= 1:
            continue

        tokens.append(token)

    return tokens


def preprocess_comment(raw):
    body = raw.get("body", "")

    return {
        "id": raw["id"],
        "created_utc": raw["created_utc"],
        "subreddit": raw["subreddit"],
        "language": detect_language(body),
        "tokens": tokenize(body),
        "original_body": body,
    }


def preprocess_json_line(line):
    raw = json.loads(line)
    clean = preprocess_comment(raw)
    return json.dumps(clean, ensure_ascii=False)