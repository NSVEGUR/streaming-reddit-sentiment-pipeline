# P3 Flink Preprocessing

This module implements the preprocessing stage for the Reddit sentiment analysis
pipeline.

## Role

P3 consumes raw Reddit comments from Kafka, transforms them into the agreed clean
schema, and publishes the cleaned comments back to Kafka.

## Input

Kafka topic:

```text
reddit.comments.raw
```

Schema A fields:

```text
id
author
created_utc
body
score
subreddit
controversiality
```

## Output

Kafka topic:

```text
reddit.comments.clean
```

Schema B fields:

```text
id
created_utc
subreddit
language
tokens
original_body
```

## Processing Steps

The preprocessing logic is implemented in `cleaner.py`. It performs:

```text
JSON parsing
Schema A to Schema B conversion
language detection
tokenization
lowercasing
stopword removal
emoji preservation
! and ? preservation
dropping unused fields
```

## Flink Job

The Flink job is implemented in `flink_job.py`.

It follows this structure:

```text
Kafka Source -> preprocessing transformation -> Kafka Sink
```

Kafka source:

```text
reddit.comments.raw
```

Kafka sink:

```text
reddit.comments.clean
```

## Dependencies

Install dependencies with:

```powershell
pip install -r preprocessing/requirements.txt
```

The current PyFlink version is pinned to match the project Docker image:

```text
apache-flink==1.17.0
```

## Local Test

Run the cleaner tests with:

```powershell
python preprocessing/test_cleaner.py
```

The preprocessing logic is kept separate from the Flink job so it can be tested
without Kafka or Flink.
