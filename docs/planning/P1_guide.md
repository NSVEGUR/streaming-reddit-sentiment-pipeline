# P1 Guide — Data Provider (Kafka Producer)
## Module M1 | Weight: 12% | Owner: P1
> Read `CONTRACTS.md` first. This guide only covers your piece.
> Your integration partner is **P2** (who runs Kafka) and **P3** (who consumes your output).

---

## Your Job in One Sentence

Read the filtered Reddit comments dataset from disk, and replay them into Kafka topic
`reddit.comments.raw` in timestamp order, at a configurable speed.

---

## What You Consume (Inputs)

| Input | Where it comes from | Format |
|---|---|---|
| `RC_2019-04.zst` dataset | Downloaded manually, stored locally | Newline-delimited JSON, zst-compressed |
| UTC range filter | Hardcoded config: `1554076800` – `1555472130` | Integer constants |
| Kafka broker address | Environment variable `KAFKA_BROKER` | String, default `localhost:9094` locally, `kafka:9092` in Docker |
| Replay speed multiplier | Environment variable `REPLAY_SPEED` | Float, default `1.0` |

Do not commit the full `.zst` dataset. Keep it outside Git and mount it into the
container through `DATASET_PATH` / a Docker volume.

---

## What You Produce (Outputs)

| Output | Where it goes | Schema |
|---|---|---|
| Messages on Kafka topic `reddit.comments.raw` | Kafka (run by P2) | **Schema A** in CONTRACTS.md |

You are responsible for Schema A. If P3 reports a parsing error, it is your bug to fix.

---

## Step-by-Step: What to Build

### Step 1 — Read the compressed dataset without loading it all into memory

```python
import zstandard as zstd
import json

def stream_reddit_comments(filepath: str):
    """Yields one dict per line, decompresses on the fly."""
    dctx = zstd.ZstdDecompressor()
    with open(filepath, "rb") as fh:
        with dctx.stream_reader(fh) as reader:
            buffer = b""
            while True:
                chunk = reader.read(65536)  # 64 KB at a time
                if not chunk:
                    break
                buffer += chunk
                lines = buffer.split(b"\n")
                buffer = lines[-1]  # keep incomplete last line
                for line in lines[:-1]:
                    line = line.strip()
                    if line:
                        try:
                            yield json.loads(line)
                        except json.JSONDecodeError:
                            continue  # skip malformed lines
```

### Step 2 — Filter to required fields and UTC range

```python
REQUIRED_KEYS = {"id", "author", "created_utc", "body", "score",
                 "subreddit", "controversiality"}
UTC_START = 1554076800
UTC_END   = 1555472130

def filter_comment(raw: dict) -> dict | None:
    """Returns a cleaned dict or None if comment should be skipped."""
    utc = raw.get("created_utc")
    if utc is None or not (UTC_START <= int(utc) <= UTC_END):
        return None
    return {
        "id":               str(raw.get("id") or ""),
        "author":           str(raw.get("author") or ""),
        "created_utc":      int(raw.get("created_utc")),
        "body":             str(raw.get("body") or ""),
        "score":            int(raw.get("score") or 0),
        "subreddit":        str(raw.get("subreddit") or ""),
        "controversiality": int(raw.get("controversiality") or 0),
    }
```

This matches `CONTRACTS.md`: missing string fields become `""`, missing integer
fields become `0`, and all seven fields are always present.

### Step 3 — Group by timestamp and replay with configurable speed

The requirement says **all comments with the same timestamp must be sent at the same time**.
This means you group messages by `created_utc`, then introduce delays between groups.

```python
import time
from collections import defaultdict
from confluent_kafka import Producer

def replay_to_kafka(filepath: str, broker: str, replay_speed: float = 1.0):
    producer = Producer({"bootstrap.servers": broker,
                          "message.max.bytes": 1048576})  # 1MB max

    # Group by timestamp (holds one timestamp group in memory at a time)
    current_ts = None
    current_batch = []

    for raw in stream_reddit_comments(filepath):
        comment = filter_comment(raw)
        if comment is None:
            continue

        ts = comment["created_utc"]

        if ts != current_ts:
            # Flush previous timestamp group. Because the dataset is chronological,
            # seeing a new timestamp means the previous timestamp is complete.
            if current_batch:
                _send_batch(producer, current_batch)

                # Sleep before starting the next group, preserving timestamp gaps.
                real_gap = ts - current_ts
                sleep_s = real_gap / replay_speed
                if sleep_s > 0:
                    time.sleep(min(sleep_s, 5.0))   # cap at 5s per step

            current_ts = ts
            current_batch = []

        current_batch.append(comment)

    # Flush last batch
    if current_batch:
        _send_batch(producer, current_batch)

    producer.flush()
    print("Done. All messages sent.")

def _send_batch(producer, batch: list):
    for comment in batch:
        key = comment["id"].encode("utf-8")
        value = json.dumps(comment, ensure_ascii=False).encode("utf-8")
        producer.produce(
            topic="reddit.comments.raw",
            key=key,
            value=value,
            callback=_delivery_report
        )
    producer.poll(0)  # trigger callbacks without blocking

def _delivery_report(err, msg):
    if err:
        print(f"Delivery failed: {err}")
```

### Step 4 — Entry point with environment variables

```python
import os

if __name__ == "__main__":
    broker       = os.getenv("KAFKA_BROKER", "localhost:9094")
    speed        = float(os.getenv("REPLAY_SPEED", "1.0"))
    dataset_path = os.getenv("DATASET_PATH", "/data/RC_2019-04.zst")

    print(f"Starting replay: broker={broker}, speed={speed}x, file={dataset_path}")
    replay_to_kafka(dataset_path, broker, speed)
```

### Step 5 — Dockerfile

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["python", "producer.py"]
```

`requirements.txt`:
```
zstandard==0.22.0
confluent-kafka==2.3.0
```

---

## Integration Points — Read This Carefully

### Before you write a single line of code (Week 1)
- [ ] Meet with **P2**: confirm Kafka is reachable at `kafka:9092` inside Docker network.
  From your laptop, test with: `kafka-console-consumer --bootstrap-server localhost:9094 --topic reddit.comments.raw`
- [ ] Meet with **P3**: agree on the Schema A fields. The dataclass in CONTRACTS.md is the contract. Do not add or remove fields without telling P3.

### Your handoff to P3
P3 cannot start real testing until you can produce messages. Provide P3 with a
**sample file** of 1000 pre-filtered comments as JSON (one per line) so they can
develop without waiting for your Kafka producer to be ready:

```python
# Run this script once to generate the sample file for P3
with open("docs/sample_raw_1000.jsonl", "w", encoding="utf-8") as out:
    count = 0
    for raw in stream_reddit_comments("/data/RC_2019-04.zst"):
        comment = filter_comment(raw)
        if comment:
            out.write(json.dumps(comment, ensure_ascii=False) + "\n")
            count += 1
            if count >= 1000:
                break
print("Sample file written.")
```

Commit `docs/sample_raw_1000.jsonl` to the repo by end of **Week 1**.

### Integration Checkpoint 1 (end of Week 3)
Run `docs/validate_schemas.py --schema raw --file docs/sample_raw_1000.jsonl`
and spot-check 10 Kafka messages with `--message`.
Every message must pass before you call Checkpoint 1 done.

---

## Your Weekly Deliverables

| Week | What to have working |
|---|---|
| 1 | `sample_raw_1000.jsonl` committed. Schema A agreed with P3. |
| 2 | `stream_reddit_comments()` working. Filter logic tested on sample. |
| 3 | Full producer running locally, sending to Kafka. Checkpoint 1 passed. |
| 4 | Configurable replay speed tested (1×, 10×, 100×). Dockerized. |
| 5 | Producer runs inside `docker-compose up`. README written. |
| 7–8 | Support P6/P2 with cloud deployment of this container. |

---

## Common Pitfalls

- **Don't load the whole .zst file into memory.** It's ~50 GB uncompressed. Always stream.
- **Don't send messages one-by-one with `flush()` per message.** Use `poll(0)` in the loop and one `flush()` at the very end.
- **Emojis:** `json.dumps(..., ensure_ascii=False)` is required. Without it, emojis become `\ud83d\ude0d` which P3 will struggle with.
- **Missing fields:** Some Reddit comments in the dataset are missing fields. Always use `.get()` with a default, never direct key access.
