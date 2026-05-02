# P3 Guide — Flink Preprocessing Pipeline
## Module M3 | Weight: 15% | Owner: P3
> Read `CONTRACTS.md` first. This guide only covers your piece.
> You are the bridge between raw data (P1) and the ML model (P4/P5).
> What you output directly determines what the model can learn.

---

## Your Job in One Sentence

Read raw Reddit comments from Kafka, clean and tokenize them in a Flink streaming
job, and write the cleaned result to a second Kafka topic.

---

## What You Consume (Inputs)

| Input | Where | Schema |
|---|---|---|
| Kafka topic `reddit.comments.raw` | `kafka:9092` (run by P2) | **Schema A** in CONTRACTS.md |
| `docs/sample_raw_1000.jsonl` | Git repo (provided by P1, Week 1) | Same as Schema A, but as a file |

You can develop against the sample file **without needing Kafka running**.
Only switch to live Kafka for integration testing.

---

## What You Produce (Outputs)

| Output | Where | Schema |
|---|---|---|
| Kafka topic `reddit.comments.clean` | `kafka:9092` | **Schema B** in CONTRACTS.md |
| `docs/sample_clean_1000.jsonl` | Git repo | Same as Schema B — commit this for P5 |

---

## Step-by-Step: What to Build

### Step 1 — Develop and test your preprocessing logic first, without Flink

Write and test your cleaning functions as plain Python first.
Only add Flink once the logic is correct. This saves hours of debugging.

```python
# preprocessing/cleaner.py
import re
import json
from langdetect import detect, LangDetectException, DetectorFactory

# Make language detection reproducible across runs.
DetectorFactory.seed = 0

# Load stop words from file — one word per line
def load_stopwords(path: str = "preprocessing/stopwords_en.txt") -> set[str]:
    with open(path, "r", encoding="utf-8") as f:
        return {line.strip().lower() for line in f if line.strip()}

STOPWORDS = load_stopwords()

# Regex: match emoji ranges as a single token
EMOJI_PATTERN = re.compile(
    "[\U00010000-\U0010ffff"    # emoji
    "\U0001F600-\U0001F64F"
    "\U0001F300-\U0001F5FF"
    "\U0001F680-\U0001F9FF"
    "\u2600-\u26FF\u2700-\u27BF]",
    flags=re.UNICODE
)

def tokenize(text: str) -> list[str]:
    """
    Tokenizes Reddit comment text.
    - Preserves emojis as standalone tokens.
    - Preserves ! and ? as standalone tokens (sentiment signals).
    - Lowercases alphabetic tokens.
    - Removes pure punctuation except ! and ?.
    - Removes stop words from alphabetic tokens only.
    """
    tokens = []

    # First: extract emojis and replace with placeholder to protect them
    emoji_tokens = []
    def extract_emoji(m):
        placeholder = f"__EMOJI_{len(emoji_tokens)}__"
        emoji_tokens.append(m.group(0))
        return f" {placeholder} "

    text_with_placeholders = EMOJI_PATTERN.sub(extract_emoji, text)
    text_with_placeholders = re.sub(r"([!?]+)", r" \1 ", text_with_placeholders)

    # Tokenize the remaining text
    # Split on whitespace and common punctuation, but keep ! and ?
    raw_tokens = re.split(r"[\s,;:\"'()\[\]{}<>|\\/@#$%^&*+=~`]+", text_with_placeholders)

    for token in raw_tokens:
        token = token.strip()
        if not token:
            continue

        # Restore emoji placeholder
        if token.startswith("__EMOJI_") and token.endswith("__"):
            idx = int(token[8:-2])
            tokens.append(emoji_tokens[idx])
            continue

        # Preserve ! and ? (can appear concatenated like "!!!!")
        if re.fullmatch(r"[!?]+", token):
            tokens.append(token)
            continue

        # Remove purely numeric tokens (optional — keep if you want them)
        if re.fullmatch(r"\d+", token):
            continue

        # Lowercase alphabetic tokens
        lower = token.lower()

        # Remove stop words
        if lower in STOPWORDS:
            continue

        # Remove very short tokens (1 char, not emoji, not ! ?)
        if len(lower) <= 1:
            continue

        tokens.append(lower)

    return tokens


def detect_language(text: str) -> str:
    try:
        return detect(text)
    except LangDetectException:
        return "unknown"


def preprocess_comment(raw: dict) -> dict:
    """Takes a Schema A dict, returns a Schema B dict."""
    body = raw.get("body", "")
    return {
        "id":            raw["id"],
        "created_utc":   raw["created_utc"],
        "subreddit":     raw["subreddit"],
        "language":      detect_language(body),
        "tokens":        tokenize(body),
        "original_body": body,
    }
```

**Test your cleaner before adding Flink:**

```python
# preprocessing/test_cleaner.py
import json
from cleaner import preprocess_comment

with open("../docs/sample_raw_1000.jsonl", "r", encoding="utf-8") as f:
    for i, line in enumerate(f):
        raw = json.loads(line)
        clean = preprocess_comment(raw)

        # Basic assertions
        assert "tokens" in clean
        assert isinstance(clean["tokens"], list)
        assert "original_body" in clean
        assert clean["original_body"] == raw["body"]

        # Check emojis are preserved
        # (crude check: if emoji in original, at least one non-ascii token should exist)

        if i < 5:  # print first 5
            print(f"Original: {raw['body'][:80]}")
            print(f"Tokens:   {clean['tokens'][:15]}")
            print()

print(f"Processed {i+1} comments. All assertions passed.")
```

### Step 2 — Wrap in a Flink streaming job

```python
# preprocessing/flink_job.py
import os
import json
from pyflink.datastream import StreamExecutionEnvironment
from pyflink.datastream.connectors.kafka import (
    KafkaSource, KafkaSink, KafkaRecordSerializationSchema,
    KafkaOffsetsInitializer
)
from pyflink.common.serialization import SimpleStringSchema
from pyflink.common import WatermarkStrategy
from cleaner import preprocess_comment

def main():
    broker = os.getenv("KAFKA_BROKER", "localhost:9094")
    env = StreamExecutionEnvironment.get_execution_environment()
    env.set_parallelism(2)

    # Add Kafka connector JAR (download once, place in /jars/)
    env.add_jars("file:///jars/flink-sql-connector-kafka-1.18.0.jar")

    # --- Source ---
    source = (
        KafkaSource.builder()
        .set_bootstrap_servers(broker)
        .set_topics("reddit.comments.raw")
        .set_group_id("group.preprocessing")
        .set_starting_offsets(KafkaOffsetsInitializer.earliest())
        .set_value_only_deserializer(SimpleStringSchema())
        .build()
    )

    raw_stream = env.from_source(
        source,
        WatermarkStrategy.no_watermarks(),
        "kafka-raw-source"
    )

    # --- Transform ---
    def process(json_str: str) -> str | None:
        try:
            raw = json.loads(json_str)
            clean = preprocess_comment(raw)
            return json.dumps(clean, ensure_ascii=False)
        except Exception as e:
            print(f"Error processing message: {e}")
            return None  # skip bad messages

    clean_stream = raw_stream.map(process).filter(lambda x: x is not None)

    # --- Sink ---
    sink = (
        KafkaSink.builder()
        .set_bootstrap_servers(broker)
        .set_record_serializer(
            KafkaRecordSerializationSchema.builder()
            .set_topic("reddit.comments.clean")
            .set_value_serialization_schema(SimpleStringSchema())
            .build()
        )
        .build()
    )

    clean_stream.sink_to(sink)
    env.execute("reddit-preprocessing")

if __name__ == "__main__":
    main()
```

When you turn this sketch into production code, preserve the Kafka key from
Schema A (`id`) when writing Schema B. If the Python connector version makes key
serialization awkward, document the limitation in `docs/architecture_decisions.md`
and keep the value schema exact.

### Step 3 — Stop words file

Create `preprocessing/stopwords_en.txt`. One word per line. A good starting list:

```
a
an
the
is
it
in
on
at
to
for
of
and
or
but
i
my
you
your
we
they
was
are
be
been
have
has
had
do
did
this
that
with
as
by
from
```

**Reddit-specific rules:**
- Keep `no`, `not`, `never` — they flip sentiment completely.
- Keep `good`, `bad`, `great`, `terrible` — obviously sentiment words.
- Keep short slang: `lol`, `wtf`, `omg` — they carry sentiment on Reddit.
- Keep `!` and `?` — they amplify sentiment.
- Remove purely structural words like `the`, `a`, `is`.

### Step 4 — Generate the sample file for P5

```python
# Run once after your cleaner works
import json
from cleaner import preprocess_comment

with open("../docs/sample_raw_1000.jsonl", "r", encoding="utf-8") as fin, \
     open("../docs/sample_clean_1000.jsonl", "w", encoding="utf-8") as fout:
    for line in fin:
        raw = json.loads(line)
        clean = preprocess_comment(raw)
        fout.write(json.dumps(clean, ensure_ascii=False) + "\n")

print("sample_clean_1000.jsonl written for P5.")
```

Commit this file by end of **Week 2**.

---

## Integration Points — Read This Carefully

### Week 1: Agree on Schema B with P5

Before writing any code, sit with **P5** and confirm the `tokens` format:
- Are emojis included? **Yes.**
- Is `!` kept? **Yes.**
- Is the list ordered? **Yes, left to right.**
- Is `original_body` included? **Yes — P5 may need it for keyword matching.**

If you change anything about how tokens are generated, tell P5 immediately.

### Week 2: Your sample file unblocks P5

P5 cannot train embeddings without cleaned tokens. Commit `sample_clean_1000.jsonl`
by end of Week 2. This is your most important early deadline.

### Integration Checkpoint 1 (end of Week 3)

With P1 and P2:
1. P1 produces 100 messages to `reddit.comments.raw`.
2. Your Flink job consumes them and writes to `reddit.comments.clean`.
3. Validate with: `python docs/validate_schemas.py --schema clean --file docs/sample_clean_1000.jsonl`
   and spot-check live Kafka messages with `--message`.

Run this consumer to spot-check your output:
```bash
docker exec kafka kafka-console-consumer \
  --bootstrap-server localhost:9092 \
  --topic reddit.comments.clean \
  --from-beginning \
  --max-messages 5
```

---

## Your Weekly Deliverables

| Week | What to have working |
|---|---|
| 1 | Schema B agreed with P5. `stopwords_en.txt` created. |
| 2 | `cleaner.py` passing all assertions on sample file. `sample_clean_1000.jsonl` committed. |
| 3 | Flink job consuming from Kafka, producing to `reddit.comments.clean`. Checkpoint 1 passed. |
| 4 | Language detection working. Edge cases handled (empty body, all-emoji, non-English). |
| 5 | Fully Dockerized. Runs with `docker-compose up`. |
| 6–7 | Support P5 with feature pipeline integration if needed. |

---

## Common Pitfalls

- **PyFlink version must match Flink Docker image version exactly.** If P2 uses
  `flink:1.18`, you need `pip install apache-flink==1.18.0`. Mismatches cause cryptic errors.
- **`langdetect` is non-deterministic by default.** Call `DetectorFactory.seed = 0`
  at startup if you need reproducible results.
- **Empty `body` field:** some Reddit comments have `[deleted]` or `[removed]` as body.
  These will tokenize to just `["deleted"]` or `["removed"]`. That's fine — don't crash.
- **Don't do preprocessing in the data provider (P1's code).** The project spec
  explicitly says preprocessing must happen in Flink. If P1 starts cleaning data,
  flag it to the team.
