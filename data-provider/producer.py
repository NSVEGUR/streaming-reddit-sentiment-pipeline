import zstandard as zstd
import json
import time
import os
import argparse
from confluent_kafka import Producer

# ── Config ──────────────────────────────────────────────────
KAFKA_BROKER = os.getenv("KAFKA_BROKER", "localhost:9094")
DATASET_PATH = os.getenv("DATASET_PATH", "/data/RC_2019-04.zst")
REPLAY_SPEED = float(os.getenv("REPLAY_SPEED", "1000.0"))
UTC_START = int(os.getenv("UTC_START", "1554076800"))
UTC_END = int(os.getenv("UTC_END", "1555472130"))
TOPIC = "reddit.comments.raw"

# ── Kafka Producer ───────────────────────────────────────────
producer = Producer({
    "bootstrap.servers": KAFKA_BROKER,
    "message.max.bytes": 1048576,
    "linger.ms": 20,
    "batch.num.messages": 10000,
    "batch.size": 1048576,
    "queue.buffering.max.messages": 500000,
    "queue.buffering.max.kbytes": 1048576,
    "compression.type": "lz4",
    "acks": "1",
})


def delivery_report(err, msg):
    if err:
        print(f"Delivery failed: {err}")


# ── Stream dataset without loading into memory ───────────────
def stream_comments(filepath):
    dctx = zstd.ZstdDecompressor()
    with open(filepath, "rb") as fh:
        with dctx.stream_reader(fh) as reader:
            buffer = b""
            while True:
                chunk = reader.read(65536)
                if not chunk:
                    break
                buffer += chunk
                lines = buffer.split(b"\n")
                buffer = lines[-1]
                for line in lines[:-1]:
                    line = line.strip()
                    if line:
                        try:
                            yield json.loads(line)
                        except json.JSONDecodeError:
                            continue


# ── Filter to required fields + UTC range ────────────────────
def filter_comment(raw):
    try:
        utc = int(raw.get("created_utc", 0))
    except:
        return None
    if not (UTC_START <= utc <= UTC_END):
        return None
    return {
        "id": str(raw.get("id") or ""),
        "author": str(raw.get("author") or ""),
        "created_utc": utc,
        "body": str(raw.get("body") or ""),
        "score": int(raw.get("score") or 0),
        "subreddit": str(raw.get("subreddit") or ""),
        "controversiality": int(raw.get("controversiality") or 0),
    }


# ── Replay by timestamp into Kafka ───────────────────────────
def replay(limit):
    print(f"Starting producer...")
    print(f"  Broker:  {KAFKA_BROKER}")
    print(f"  Dataset: {DATASET_PATH}")
    print(f"  Speed:   {REPLAY_SPEED}x")
    print(f"  UTC:     {UTC_START} → {UTC_END}")
    if limit > 0:
        print(f"  Limit:   {limit} comments (Testing Mode)")
    print()

    current_ts = None
    current_batch = []
    total_sent = 0
    last_logged = 0

    for raw in stream_comments(DATASET_PATH):
        comment = filter_comment(raw)
        if comment is None:
            continue

        ts = comment["created_utc"]

        if ts != current_ts:
            # Send previous batch
            if current_batch:
                for c in current_batch:
                    producer.produce(
                        topic=TOPIC,
                        key=c["id"].encode("utf-8"),
                        value=json.dumps(c, ensure_ascii=False).encode("utf-8"),
                        callback=delivery_report
                    )
                producer.poll(0)
                total_sent += len(current_batch)

                # Reliable logging threshold
                if total_sent - last_logged >= 10000:
                    print(f"Sent {total_sent} comments to Kafka...")
                    last_logged = total_sent

                # Sleep between timestamp groups
                if current_ts is not None:
                    gap = ts - current_ts
                    sleep_time = min(gap / REPLAY_SPEED, 2.0)
                    if sleep_time > 0:
                        time.sleep(sleep_time)

            current_ts = ts
            current_batch = []

            # Stop if limit is reached
            if limit > 0 and total_sent >= limit:
                break

        current_batch.append(comment)

    # Send last batch only if we haven't hit the limit
    if current_batch and (limit == 0 or total_sent < limit):
        for c in current_batch:
            producer.produce(
                topic=TOPIC,
                key=c["id"].encode("utf-8"),
                value=json.dumps(c, ensure_ascii=False).encode("utf-8"),
                callback=delivery_report
            )

    producer.flush()
    print(f"Total sent: {total_sent} comments")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Kafka Reddit Producer")
    parser.add_argument("--limit", type=int, default=0, help="Max number of comments to send. Default is 0 (no limit).")
    args = parser.parse_args()

    replay(limit=args.limit)