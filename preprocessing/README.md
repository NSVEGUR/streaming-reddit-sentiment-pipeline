# Preprocessing

This folder contains the Flink preprocessing service for the Reddit sentiment
analysis pipeline. It converts raw Reddit comments from Schema A into cleaned
Schema B records that can be consumed by the embedding, model, and dashboard
parts of the project.

The current implementation uses a two-stage Kafka/Flink flow:

```text
reddit.comments.raw
    -> Flink Stage 1: fast cleanup
    -> reddit.comments.filtered
    -> Flink Stage 2: language-aware NLP and tokenization
    -> reddit.comments.clean
```

The preprocessing logic is kept in `cleaner.py` so it can be tested and reused
outside Flink, but it is executed by `flink_job.py` inside the Flink streaming
pipeline.

## Kafka Topics

Input topic:

```text
reddit.comments.raw
```

Intermediate topic:

```text
reddit.comments.filtered
```

Output topic:

```text
reddit.comments.clean
```

## Schema

Input Schema A fields used by preprocessing:

```text
id
created_utc
body
subreddit
```

Other raw fields such as `author`, `score`, and `controversiality` are not kept
in the final clean output.

Output Schema B:

```text
id
created_utc
subreddit
language
tokens
original_body
```

`original_body` is preserved for traceability. Cleaning and tokenization are
performed on a separate processing copy.

## Processing Flow

### Stage 1: Fast Cleanup

Implemented by:

```text
stage_1_fast_clean(raw)
```

This stage performs cheap checks and text cleanup:

```text
1. Read the raw Reddit comment body.
2. Detect placeholder comments: [removed] and [deleted].
3. Detect bot/moderation template comments using bot_patterns.txt.
4. Mark those comments with skip_nlp = True.
5. For normal comments, clean HTML, zero-width spaces, Markdown links, quote
   markers, and URLs.
6. Write the intermediate record to reddit.comments.filtered.
```

Records marked with `skip_nlp = True` are still forwarded to the filtered topic
so they remain traceable, but they skip expensive NLP in Stage 2.

### Stage 2: Heavy NLP

Implemented by:

```text
stage_2_heavy_nlp(intermediate_data)
```

This stage performs language-aware NLP and final Schema B creation:

```text
1. If skip_nlp = True, drop the record before the clean topic.
2. Normalize apostrophes.
3. Detect language before tokenization.
4. If the comment is not English, drop it before the clean topic.
5. For English comments, expand contractions in a single regex pass.
6. Protect emojis and text emoticons before token splitting.
7. Tokenize the comment.
8. Remove stopwords, numeric tokens, and very short tokens.
9. Preserve casing, emojis, emoticons, !, and ? where useful for sentiment.
10. Write only English Schema B records to reddit.comments.clean.
```

## Language Detection

Language detection is optimized to avoid calling slow language detection for
every comment.

Current strategy:

```text
1. English fast-path heuristic for obvious English comments.
2. fastText lid.176 model when available.
3. langdetect fallback if fastText is unavailable.
```

The Docker image downloads the compact fastText language identification model:

```text
/models-lid/lid.176.ftz
```

If the model cannot be loaded, the service falls back to `langdetect`.

## Tokenization Rules

The tokenizer currently:

```text
preserves casing
preserves emojis
preserves text emoticons such as :) and <3
preserves ! and ?
expands contractions such as don't -> do not
removes stopwords case-insensitively
removes numeric-only tokens
removes one-character tokens unless they are protected sentiment symbols
```

URLs are removed during Stage 1. This avoids sending link placeholder noise into
the token stream when the link itself does not add useful sentiment information.

## Files

```text
cleaner.py
    Core preprocessing logic. Contains Stage 1, Stage 2, language detection,
    contraction expansion, tokenization, and Schema B conversion.

flink_job.py
    PyFlink streaming job. Reads from Kafka, calls cleaner.py functions, and
    writes Stage 1 and Stage 2 outputs back to Kafka.

Dockerfile
    Builds the preprocessing container with PyFlink dependencies, the Kafka
    connector JAR, and the fastText language model.

requirements.txt
    Python dependencies used inside the preprocessing container.

stopwords_en.txt
    English stopword list used during token filtering.

contractions_en.txt
    Contraction mapping used for single-pass contraction expansion.

bot_patterns.txt
    Conservative bot/moderation phrases that should skip NLP.

__init__.py
    Marks the folder as a Python package.
```

## Flink Job

The Flink job is implemented in:

```text
preprocessing/flink_job.py
```

Important environment variables:

```text
KAFKA_BROKER
KAFKA_CONNECTOR_JAR
PARALLELISM_STAGE_1
PARALLELISM_STAGE_2
```

Defaults:

```text
KAFKA_BROKER=kafka:9092
PARALLELISM_STAGE_1=5
PARALLELISM_STAGE_2=15
```

Stage 2 uses higher parallelism because language detection and tokenization are
more expensive than Stage 1 cleanup.

**Consumer group IDs:** Stage 1 reads `reddit.comments.raw` as `group.preprocessing.stage1`;
Stage 2 reads `reddit.comments.filtered` as `group.preprocessing.stage2`.

**Checkpointing & restart behavior:** checkpointing is enabled at a 10-second interval, and both
stages' Kafka sources (via the shared `build_source()` helper) use
`KafkaOffsetsInitializer.committed_offsets(KafkaOffsetResetStrategy.EARLIEST)` rather than plain
`earliest()` — `earliest()` only governs where a brand-new job starts and never consults Kafka's
committed offset, and checkpoint storage here is `'jobmanager'` (in-process heap, wiped on every
container restart/recreate), so the committed Kafka offset is the only durable resume point this
embedded job has. A container restart resumes from where it left off instead of replaying the
whole topic.

## Running With Docker Compose

From the repository root:

```powershell
docker compose up --build preprocessing
```

To run the full pipeline, start the full compose stack from the repository root:

```powershell
docker compose up --build
```

The preprocessing container exposes a health endpoint:

```text
http://localhost:8090
```

Expected response:

```json
{"status": "ok", "service": "preprocessing"}
```

## Local Dependency Install

For local experimentation, create and activate a virtual environment from the
repository root, then install:

```powershell
pip install -r preprocessing\requirements.txt
```

Docker is the preferred runtime for the full Flink/Kafka pipeline because it
also provides the Kafka connector JAR and the fastText language model.

## Notes For Downstream Teams

P4/P5 should consume cleaned comments from:

```text
reddit.comments.clean
```

For model training or inference, English comments can be selected with:

```text
language == "en"
```

The clean topic is intentionally English-only. Placeholder, bot/moderation,
empty-body, unknown-language, and confirmed non-English records are dropped
before `reddit.comments.clean` so embedding/model inference does not spend work
on unusable records.
