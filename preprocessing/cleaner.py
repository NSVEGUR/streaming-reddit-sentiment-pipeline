# importing required libraries 
import json 
import re
import html 
from pathlib import Path

try:
    from langdetect import DetectorFactory, LangDetectException, detect

    DetectorFactory.seed = 0
except ImportError:
    detect = None
    LangDetectException = Exception

# path to stopword list 
STOPWORDS_FILE = Path(__file__).with_name("stopwords_en.txt")

# path to contractions list 
CONTRACTIONS_FILE = Path(__file__).with_name("contractions_en.txt")

# path to bot/moderation template patterns
BOT_PATTERNS_FILE = Path(__file__).with_name("bot_patterns.txt")

# defining unicode ranges for common emojis 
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

# common text emoticons used as sentiment signals in Reddit comments
EMOTICON_PATTERN = re.compile(r"(?<![\w/])(?:[:;=8xX][-o*]?[)(DPp/\\]|<3)(?!\w)")

def load_stopwords(path=STOPWORDS_FILE):
    # loads english stopwords from text file 
    with open(path, "r", encoding="utf-8") as file:
        # returning lowercased stopwords 
        return {line.strip().lower() for line in file if line.strip()}

# loads contraction mappings from text file
def load_contractions(path=CONTRACTIONS_FILE):
    contractions = {}

    with open(path, "r", encoding="utf-8") as file:
        for line in file:
            line = line.strip()

            # skip empty lines and section comments in contractions_en.txt
            if not line or line.startswith("#"):
                continue

            contraction, expanded = line.split("=", 1)
            contractions[contraction.lower()] = expanded.lower()

    return contractions

def load_bot_patterns(path=BOT_PATTERNS_FILE):
    # loads repeated bot/moderation phrases that should not become tokens for sentiment analysis
    with open(path, "r", encoding="utf-8") as file:
        return [
            line.strip().lower()
            for line in file
            if line.strip() and not line.startswith("#")
        ]

STOPWORDS = load_stopwords()
CONTRACTIONS = load_contractions()
BOT_PATTERNS = load_bot_patterns()

# function to detect language of Reddit comment 
def detect_language(text):
    # extracting alphabetic words from the cleaned text
    words = re.findall(r"[^\W\d_]+", text, flags=re.UNICODE)

    # langdetect is unreliable for short text, so use "unknown" when fewer than three words are available
    if detect is None or len(words) < 3:
        return "unknown"

    try:
        return detect(text)
    except LangDetectException:
        return "unknown"
    
# checking whether Reddit comment body is a placeholder instead of real text
def is_placeholder_comment(text):
    # [removed] and [deleted] are Reddit placeholders and should not become sentiment tokens
    return text.strip().lower() in {"[removed]", "[deleted]"}

# checking whether a comment is a repeated bot/moderation template
def is_bot_or_moderation_comment(text):
    text_for_check = text.lower()
    return any(pattern in text_for_check for pattern in BOT_PATTERNS)

# function to replace full URLs with one "url" token
def replace_urls(text):
    return re.sub(r"https?://\S+|www\.\S+", " URL ", text)

# function to clean common Reddit/HTML markdown before tokenization
def clean_reddit_markup(text):
    # decode HTML entities like &amp; &gt; &#x200B;
    text = html.unescape(html.unescape(text))
    # remove zero-width spaces after decoding &#x200B;
    text = text.replace("\u200b", " ")
    # keep visible Markdown link text and remove URL part [text](url) -> text
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    # remove Reddit quote marker at start of quoted lines
    text = re.sub(r"(?m)^\s*>\s?", " ", text)
    return text

# expanding contractions so negation words like "not" are preserved
def expand_contractions(text):
    # comments have both types of apostrophies - ' and ’, hence changing curly apostrophes to straight apostrophes before expansion
    text = text.replace("’", "'")

    def match_contraction_case(expanded, original):
        if original.isupper():
            return expanded.upper()
        if original[:1].isupper():
            return expanded.capitalize()
        return expanded

    for contraction, expanded in CONTRACTIONS.items():
        pattern = r"\b{}\b".format(re.escape(contraction))
        text = re.sub(
            pattern,
            lambda match: match_contraction_case(expanded, match.group(0)),
            text,
            flags=re.IGNORECASE,
        )

    return text

# function to tokenize comment 
def tokenize(text):
    emoji_tokens = []
    emoticon_tokens = []

    # replacing emojis with temporary placeholders so that they are not removed during tokenization
    def protect_emoji(match):
        placeholder = "__EMOJI_{}__".format(len(emoji_tokens))
        emoji_tokens.append(match.group(0))
        return " {} ".format(placeholder)

    # replacing text emoticons with temporary placeholders so punctuation splitting does not remove them
    def protect_emoticon(match):
        placeholder = "__EMOTICON_{}__".format(len(emoticon_tokens))
        emoticon_tokens.append(match.group(0))
        return " {} ".format(placeholder)
    
    # protect emojis and text emoticons before splitting text into tokens 
    text = EMOJI_PATTERN.sub(protect_emoji, text)
    text = EMOTICON_PATTERN.sub(protect_emoticon, text)

    # separate punctuation marks so that they become individual tokens 
    text = re.sub(r"([!?]+)", r" \1 ", text)

    # split text on white space and common punctuation characters 
    raw_tokens = re.split(r"[\s,;:\"'()\[\]{}<>|\\/@#$%^&*+=~`.-]+", text)

    tokens = []

    for token in raw_tokens:
        token = token.strip()

        if not token:
            continue

        # restore original emoji token     
        if token.startswith("__EMOJI_") and token.endswith("__"):
            index = int(token[8:-2])
            tokens.append(emoji_tokens[index])
            continue

        # restore original text emoticon token
        if token.startswith("__EMOTICON_") and token.endswith("__"):
            index = int(token[11:-2])
            tokens.append(emoticon_tokens[index])
            continue

        # keep "!?" exact match for sentiment preservation 
        if re.fullmatch(r"[!?]+", token):
            tokens.append(token)
            continue

        # remove tokens that contain only numbers 
        if re.fullmatch(r"\d+", token):
            continue

        token_for_check = token.lower()

        # remove stopwords case-insensitively, but keep original casing for useful tokens
        if token_for_check in STOPWORDS:
            continue

        # removing short tokens which are unlikely to be useful 
        if len(token_for_check) <= 1:
            continue

        tokens.append(token)

    return tokens

# convert raw Reddit comment (Schema A) to clean comment (Schema B)
def preprocess_comment(raw):
    """
    Transforms raw Reddit comment into a cleaned comment. Processing includes:
    - Handling [removed] and [deleted] comments as traceable records with empty tokens
    - Handling bot/moderation templates as traceable records with empty tokens
    - Cleaning Reddit/HTML markup
    - Replacing URLs with a URL token
    - Expanding contractions before tokenization
    - Detecting language from processed text
    - Tokenizing the processed text
    - Preserving emojis and sentiment punctuations ! and ?
    - Dropping unused Schema A fields such as author, score, and controversiality
    - Keeping original_body unchanged from raw input  

    Args:
        raw (dict): Input comment following Schema A.
    Returns:
        dict: Cleaned comment following Schema B.
    """
    body = raw.get("body", "")

    # keeping placeholder comments traceable, but not sending fake words to sentiment analysis
    if is_placeholder_comment(body):
        return {
            "id": raw["id"],
            "created_utc": raw["created_utc"],
            "subreddit": raw["subreddit"],
            "language": "unknown",
            "tokens": [],
            "original_body": body,
        }

    # keeping bot/moderation templates traceable, but not using them as sentiment text
    if is_bot_or_moderation_comment(body):
        return {
            "id": raw["id"],
            "created_utc": raw["created_utc"],
            "subreddit": raw["subreddit"],
            "language": "unknown",
            "tokens": [],
            "original_body": body,
        }
    
    # clean markup, URLs and contractions only on processing copy, keep original_body unchanged
    processed_body = clean_reddit_markup(body)
    processed_body = replace_urls(processed_body)
    processed_body = expand_contractions(processed_body)

    return {
        "id": raw["id"],
        "created_utc": raw["created_utc"],
        "subreddit": raw["subreddit"],
        "language": detect_language(processed_body),
        "tokens": tokenize(processed_body),
        "original_body": body,
    }

def preprocess_json_line(line):
    """
    Processes single JSONL record and returns the cleaned comment as JSON string
    Args:
        line (str): Raw JSON line
    Returns:
        str: Cleaned JSON line
    """
    raw = json.loads(line)
    clean = preprocess_comment(raw)
    return json.dumps(clean, ensure_ascii=False)
