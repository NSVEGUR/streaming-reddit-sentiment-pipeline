# CONTRACTS.md — Shared Interface Contracts
## Project Topic A: Sentiment Analysis | Team M4
> **Everyone reads this first. Nobody invents their own names.**
> If you need to change anything in this file, call a team meeting first.
> Last updated: May 2026

---

## 1. Git & Repo Rules

```
repo root/
├── CONTRACTS.md          ← this file, lives at root
├── docker-compose.yml    ← master compose, owned by P2
├── .env.example          ← shared environment variable reference
├── .gitignore            ← excludes datasets, model artifacts, logs, local env
├── data-provider/        ← P1's code
├── infra/                ← P2's Docker configs
├── preprocessing/        ← P3's Flink job
├── ml/
│   ├── training/         ← P4's training scripts
│   └── inference/        ← P5's Flink inference operator
├── dashboard/
│   ├── frontend/         ← P6's UI
│   └── backend/          ← P6's API
├── scripts/              ← setup, teardown, health and smoke tests
└── docs/                 ← all schema docs, samples, decisions live here
```

- Branch naming: `p1/feature-name`, `p2/feature-name`, etc.
- Never push directly to `main`. Open a merge request.
- Every MR needs at least one other person to approve.
- Commit messages: `[P1] Add timestamp replay logic`
- Keep `docs/architecture_decisions.md` updated when changing contracts, ports,
  model flow, keyword flow, or deployment assumptions.
- Commit small sample files only (`docs/sample_raw_1000.jsonl`,
  `docs/sample_clean_1000.jsonl`). Do **not** commit the Reddit `.zst` dataset,
  generated model files, Docker volumes, logs, or `.env`.

---

## 2. Kafka Topics — Canonical Names

| Topic Name | Produced by | Consumed by | Purpose |
|---|---|---|---|
| `reddit.comments.raw` | P1 (data provider) | P3 (preprocessing) | Raw filtered Reddit comments |
| `reddit.comments.filtered` | P3 (preprocessing, Stage 1) | P3 (preprocessing, Stage 2) | Internal handoff between P3's fast-cleanup stage and heavy-NLP stage — not consumed outside P3 |
| `reddit.comments.clean` | P3 (preprocessing) | P5 (inference) | English-only tokenized, cleaned comments |
| `sentiment.keyword.requests` | P6 (backend API) | P5 (inference) | Current dashboard keywords to track |
| `sentiment.results` | P5 (inference) | P6 (backend API) | Per-keyword sentiment aggregates |
| `sentiment.backfill.requests` | P6 (backend API) | P5 (inference, backfill listener) | Triggers a bounded one-time historical scan of `reddit.comments.clean` for a newly-tracked keyword. Single partition. |

**Note on backfill status:** completion of a backfill run is **not** reported over Kafka. P5 makes a direct HTTP `POST /api/backfill-status` call to P6's backend when a job finishes — this is a point-to-point signal to the one component that needs it, not a broadcast, so no `sentiment.backfill.status`-style topic exists. See Section 8 for the endpoint contract.

**Kafka broker address (local host):** `localhost:9094`
**Kafka broker address (inside Docker network):** `kafka:9092`
**Consumer group IDs:**
- P3 Stage 1 reads raw: `group.preprocessing.stage1`
- P3 Stage 2 reads filtered: `group.preprocessing.stage2`
- P5 reads clean (live scoring path): `group.inference`
- P5 reads keyword requests: `group.inference.keywords`
- P5 backfill trigger listener reads backfill requests: `ml-inference-backfill-trigger`
- P5 backfill job reads clean, one group per run: `group.backfill.{keyword}` (dynamic, e.g. `group.backfill.android`)
- P6 reads results: `group.dashboard`

---

## 3. Message Schema A — `reddit.comments.raw`

Produced by **P1**, consumed by **P3**.

```json
{
  "id": "abc123",
  "author": "some_user",
  "created_utc": 1554076800,
  "body": "I love my Android phone! 😍 It's way better than Apple 🍎",
  "score": 42,
  "subreddit": "technology",
  "controversiality": 0
}
```

**Rules:**
- All 7 fields are always present. Never drop a field.
- `body` is the raw original string — no cleaning, no modification.
- `created_utc` is always an integer (Unix timestamp in seconds).
- `score` and `controversiality` are always integers.
- Emojis in `body` must be preserved as-is (UTF-8).
- If a string field is missing in the source dataset, use `""`.
- If an integer field is missing or malformed, use `0`.
- Serialization: **JSON string**, UTF-8 encoded, sent as Kafka message value.
- Kafka message key: the `id` field (string), so messages with same key go to same partition.

**Python dataclass:**
```python
from dataclasses import dataclass
from typing import Optional
import json

@dataclass
class RawComment:
    id: str
    author: str
    created_utc: int
    body: str
    score: int
    subreddit: str
    controversiality: int

    def to_kafka_bytes(self) -> bytes:
        return json.dumps(self.__dict__, ensure_ascii=False).encode("utf-8")

    @classmethod
    def from_kafka_bytes(cls, data: bytes) -> "RawComment":
        d = json.loads(data.decode("utf-8"))
        return cls(**d)
```

---

## 4. Message Schema B — `reddit.comments.clean`

Produced by **P3**, consumed by **P5**.

Only records that pass P3 preprocessing are written to this topic. Placeholder,
bot/moderation, empty-body, unknown-language, and confirmed non-English records
are dropped before `reddit.comments.clean`.

```json
{
  "id": "abc123",
  "created_utc": 1554076800,
  "subreddit": "technology",
  "language": "en",
  "tokens": ["love", "Android", "phone", "!", ":)"],
  "original_body": "I love my Android phone! :)"
}
```

**Rules:**
- `id` and `created_utc` are carried through unchanged from Schema A.
- `tokens` is a list of strings. Order must be preserved (left to right).
- `tokens` preserves useful original casing; stopword filtering is case-insensitive.
- `tokens` keeps emojis and text emoticons as individual token strings.
- `tokens` keeps `!` and `?` as separate tokens — do not discard them.
- URLs are removed during preprocessing; do not emit a `URL` placeholder token.
- Markdown link visible text is preserved, while the link target is removed.
- `original_body` is copied verbatim from Schema A's `body` field.
- `language` is `"en"` for records emitted to this topic. P3 detects language using
  an English fast-path, fastText `lid.176` when available, and `langdetect` as fallback.
- `score` and `author` are intentionally dropped here (not needed downstream).
- Serialization: same as Schema A — JSON string, UTF-8, Kafka message value.
- Kafka message key: same `id` as Schema A.

**Python dataclass:**
```python
@dataclass
class CleanComment:
    id: str
    created_utc: int
    subreddit: str
    language: str
    tokens: list[str]
    original_body: str

    def to_kafka_bytes(self) -> bytes:
        d = self.__dict__.copy()
        return json.dumps(d, ensure_ascii=False).encode("utf-8")

    @classmethod
    def from_kafka_bytes(cls, data: bytes) -> "CleanComment":
        d = json.loads(data.decode("utf-8"))
        return cls(**d)
```

---

## 5. Message Schema C — `sentiment.results`

Produced by **P5**, consumed by **P6**.

```json
{
  "keyword": "Android",
  "window_start_utc": 1554076800,
  "window_end_utc": 1554163200,
  "positive_count": 312,
  "negative_count": 88,
  "total_count": 400,
  "positive_pct": 78.0,
  "negative_pct": 22.0,
  "model_version": "v1",
  "subreddit": "technology",
  "original_body": "I love my Android phone!",
  "created_utc": 1554076800,
  "language": "en"
}
```

**Rules:**
- One message = one keyword + one time window aggregate.
- P5 must aggregate in Flink before writing this topic. Do not write one
  Schema C message per individual comment with `total_count = 1` unless it is
  part of a local debug stream that is not consumed by P6.
- `window_start_utc` and `window_end_utc` are Unix timestamps (integers).
- `positive_pct` + `negative_pct` = 100.0 (floats, one decimal place).
- `total_count` = `positive_count` + `negative_count`.
- `model_version` is a string matching the model registry version (see Section 7).
- `keyword` is the exact tracked keyword string supplied by P6.
- `subreddit`, `original_body`, `created_utc`, and `language` are optional context fields
  copied from Schema B when P5 emits a latest-comment aggregate update.
- `language` is passed through from Schema B unchanged. Since P3's clean topic is
  English-only, this is normally `"en"` for live inference records.
- Kafka message key: `<keyword>|<window_start_utc>` string, so later aggregate
  updates for the same keyword/window can replace older dashboard values.
- Serialization: JSON string, UTF-8.

*Editorial note:* `subreddit`/`original_body`/`created_utc`/`language` were briefly dropped from
the running code by an unrelated refactor of P5's aggregation internals, then restored to match
this section — this doc's field list was correct throughout and did not need to change.

**Python dataclass:**
```python
@dataclass
class SentimentResult:
    keyword: str
    window_start_utc: int
    window_end_utc: int
    positive_count: int
    negative_count: int
    total_count: int
    positive_pct: float
    negative_pct: float
    model_version: str
    subreddit: str | None = None
    original_body: str | None = None
    created_utc: int | None = None
    language: str | None = None

    def to_kafka_bytes(self) -> bytes:
        return json.dumps(self.__dict__, ensure_ascii=False).encode("utf-8")

    @classmethod
    def from_kafka_bytes(cls, data: bytes) -> "SentimentResult":
        d = json.loads(data.decode("utf-8"))
        return cls(**d)
```

---

## 5b. Message Schema D — `sentiment.keyword.requests`

Produced by **P6**, consumed by **P5**.

```json
{
  "keywords": ["Android", "Apple"],
  "requested_at_utc": 1554076800
}
```

**Rules:**
- P6 publishes this message whenever the dashboard keyword pair changes.
- `keywords` is an ordered list of 1–10 non-empty strings.
- P5 keeps the latest keyword set in memory and uses it for future windows.
- Matching is case-insensitive, but output keeps the original keyword spelling
  from `keywords`.
- Kafka message key: `"active-keywords"`.
- Topic should be compacted if the chosen Kafka setup supports compaction.

---

## 6. Docker Service Names

All services are defined in the root `docker-compose.yml` (owned by P2).
Everyone must use these exact service names when referencing other containers.

| Service name | Owner | Port (host) | Port (internal) |
|---|---|---|---|
| `kafka` | P2 | 9094 | 9092 |
| `zookeeper` | P2 | 2181 | 2181 |
| `flink-jobmanager` | P2 | 8081 | 8081 |
| `flink-taskmanager` | P2 | — | — |
| `data-provider` | P1 | — | — |
| `preprocessing` | P3 | 8090 | 8090 |
| `ml-trainer` | P4 | — | — |
| `ml-inference` | P5 | 8091 | 8091 |
| `dashboard-backend` | P6 | 8000 | 8000 |
| `dashboard-frontend` | P6 | 3000 | 3000 |
| `redis` | P6 | 6379 | 6379 |
| `redis-insight` | P6 | 5540 | 5540 |
| `kafka-ui` | P2 | 8080 | 8080 |

**Environment variables:**
```
KAFKA_BROKER=kafka:9092
MODEL_REGISTRY_PATH=/models
WINDOW_SECONDS=3600
REDIS_URL=redis://redis:6379                        # dashboard-backend: keyword groups, backfill status
DASHBOARD_BACKEND_URL=http://dashboard-backend:8000  # ml-inference: backfill status HTTP callback target
KEYWORDS=Android,Apple,Samsung,Google,iPhone,Linux   # ml-inference: static keyword seed / STATIC-mode fallback
KEYWORD_MODE=DYNAMIC                                 # ml-inference: DYNAMIC reads sentiment.keyword.requests, STATIC ignores it
HOT_RELOAD_SECONDS=60                                # ml-inference: model registry poll interval
KAFKA_BROKER_ID=1001                                 # kafka — pinned, see note below
KAFKA_RESERVED_BROKER_MAX_ID=10000                   # kafka — required because 1001 exceeds the default reserved ceiling of 1000
KAFKA_LOG_DIRS=/kafka/kafka-logs                     # kafka — pinned, see note below
```

**Do not remove the three pinned Kafka vars above** — they fix real data-loss bugs, not stylistic defaults:
- `KAFKA_BROKER_ID`: without it, `wurstmeister/kafka` auto-generates a new broker ID on every container
  recreate, which orphans Zookeeper's stored partition assignments (every partition shows up with `Leader: none`
  after a recreate).
- `KAFKA_LOG_DIRS`: without it, Kafka defaults to `/kafka/kafka-logs-<container-hostname>`. Since the hostname
  changes on every recreate, each new container silently starts a fresh empty log directory next to the old
  (orphaned) ones — even with a volume mounted. Both the `kafka-data` and `zookeeper-data` named volumes
  (declared at the bottom of `docker-compose.yml`) are required for this fix to actually persist across restarts.

---

## 7. Model Registry Convention

Owned by **P4**, read by **P5**.

```
/models/
├── v1/
│   ├── model.pkl          ← trained sklearn/torch model
│   ├── vectorizer.pkl     ← fitted embedding/vectorizer
│   └── metadata.json      ← see below
├── v2/
│   └── ...
└── latest -> v2/          ← symlink, always points to current best
```

`metadata.json` format:
```json
{
  "version": "v1",
  "trained_at_utc": 1554076800,
  "input_schema": "reddit.comments.clean/v1",
  "output_schema": "sentiment.results/v1",
  "result_required_fields": [
    "keyword",
    "window_start_utc",
    "window_end_utc",
    "positive_count",
    "negative_count",
    "total_count",
    "positive_pct",
    "negative_pct",
    "model_version"
  ],
  "result_context_fields": [
    "subreddit",
    "original_body",
    "created_utc"
  ],
  "training_samples": 50000,
  "test_samples": 10000,
  "accuracy": 0.84,
  "precision": 0.83,
  "recall": 0.84,
  "f1": 0.83,
  "positive_samples": 26000,
  "negative_samples": 24000,
  "embedding": "tfidf",
  "embedding_version": "v1",
  "max_features": 10000,
  "notes": "First baseline model"
}
```

**Rules:**
- P4 never deletes old versions — only adds new ones and updates the `latest` symlink.
- P5 always loads from `latest/` unless explicitly testing a specific version.
- `/models` is a shared Docker volume mounted by both `ml-trainer` and `ml-inference`.

---

## 8. Dashboard API Contract

Owned by **P6 (backend)**, consumed by **P6 (frontend)** — but P5 must ensure
the `sentiment.results` topic feeds this correctly.

**GET** `/api/sentiment?keyword=Android&limit=50`

Response:
```json
{
  "keyword": "Android",
  "data_points": [
    {
      "window_start_utc": 1554076800,
      "window_end_utc": 1554163200,
      "positive_pct": 78.0,
      "negative_pct": 22.0,
      "total_count": 400
    }
  ]
}
```

**GET** `/api/health`
Response: `{"status": "ok"}`

**POST** `/api/keywords`
Request:
```json
{"keywords": ["Android", "Apple"]}
```
Response:
```json
{"keywords": ["Android", "Apple"], "published": true}
```

P6 publishes the same keyword list to `sentiment.keyword.requests` so P5 can
start producing aggregates for newly requested terms. If a keyword has no existing
data, P6 also publishes to `sentiment.backfill.requests` and the response's `backfill_status`
field (see below) tracks the resulting one-time historical scan.

**POST** `/api/backfill-status` (internal — called by P5, not the frontend)
Request:
```json
{"keyword": "Android", "status": "done"}
```
`status` is `"done"` or `"failed"`. Called by P5's backfill listener the moment a bounded
backfill job finishes; P6 persists it to Redis. Response: `{"ok": true}`.

`GET /api/keywords` responses include a `backfill_status` field per keyword
(`"running" | "done" | "failed" | null`), computed from Redis plus a request-timestamp
timeout fallback (treated as `"failed"` if no status arrives within 600s of the request).

---

## 9. Integration Checkpoints

These are the three moments the whole team syncs and tests end-to-end.
Do not skip these — they are the safety net for incompatible deliverables.

### Checkpoint 1 — End of Week 3 (May 29)
**Who:** P1 + P2 + P3
**Test:** Run `docker-compose up`. P1 produces 100 messages to `reddit.comments.raw`.
P3 consumes them, writes Stage 1 intermediates to `reddit.comments.filtered`, and
writes only valid English clean records to `reddit.comments.clean`.
**Pass criteria:** P3's clean output messages match Schema B exactly; the clean
message count may be lower than the raw input count because skipped,
unknown-language, and non-English records are intentionally dropped. Validate
with the shared validator script at `docs/validate_schemas.py`.

### Checkpoint 2 — End of Week 5 (June 12)
**Who:** P3 + P4 + P5
**Test:** Feed 1000 clean comments through the inference operator. Check that
`sentiment.results` messages are produced for at least one keyword.
**Pass criteria:** Schema C aggregate messages appear in Kafka. `total_count > 1`
for at least one non-empty window and `positive_pct + negative_pct == 100.0`.

### Checkpoint 3 — End of Week 7 (June 26)
**Who:** All 6
**Test:** Full pipeline running in the cloud. Open the dashboard, type "Android" and
"Apple", see two time-series charts update.
**Pass criteria:** Public URL is reachable. Charts show data. No hardcoded mock data.

---

## 10. Shared Validator Script

Save this as `docs/validate_schemas.py` and run it after each integration checkpoint.

```python
"""
Run:
  python docs/validate_schemas.py --schema raw --message '{"id":"x",...}'
  python docs/validate_schemas.py --schema clean --file docs/sample_clean_1000.jsonl
"""
import json
import argparse

REQUIRED_FIELDS = {
    "raw": {
        "id": str, "author": str, "created_utc": int,
        "body": str, "score": int, "subreddit": str, "controversiality": int
    },
    "clean": {
        "id": str, "created_utc": int, "subreddit": str,
        "language": str, "tokens": list, "original_body": str
    },
    "results": {
        "keyword": str, "window_start_utc": int, "window_end_utc": int,
        "positive_count": int, "negative_count": int, "total_count": int,
        "positive_pct": float, "negative_pct": float, "model_version": str
    },
    "keywords": {
        "keywords": list, "requested_at_utc": int
    }
}

OPTIONAL_FIELDS = {
    "raw": {},
    "clean": {},
    "results": {
        "subreddit": (str, type(None)),
        "original_body": (str, type(None)),
        "created_utc": (int, type(None)),
        "language": (str, type(None))
    },
    "keywords": {}
}

def validate(schema_name: str, message: dict) -> list[str]:
    errors = []
    fields = REQUIRED_FIELDS[schema_name]
    for field, expected_type in fields.items():
        if field not in message:
            errors.append(f"MISSING field: {field}")
        elif not isinstance(message[field], expected_type):
            errors.append(
                f"WRONG TYPE: {field} should be {expected_type.__name__}, "
                f"got {type(message[field]).__name__}"
            )
    optional = OPTIONAL_FIELDS[schema_name]
    for field, expected_type in optional.items():
        if field in message and not isinstance(message[field], expected_type):
            errors.append(f"WRONG TYPE: {field}")
    allowed = set(fields) | set(optional)
    extra = set(message) - allowed
    if extra:
        errors.append(f"EXTRA fields not in schema: {sorted(extra)}")
    if schema_name == "clean":
        if not all(isinstance(t, str) for t in message.get("tokens", [])):
            errors.append("tokens must contain only strings")
    if schema_name == "results":
        if message.get("total_count") != message.get("positive_count", 0) + message.get("negative_count", 0):
            errors.append("total_count must equal positive_count + negative_count")
        total = message.get("positive_pct", 0) + message.get("negative_pct", 0)
        if abs(total - 100.0) > 0.1:
            errors.append(f"positive_pct + negative_pct = {total}, expected 100.0")
        if message.get("window_end_utc", 0) <= message.get("window_start_utc", 0):
            errors.append("window_end_utc must be greater than window_start_utc")
    if schema_name == "keywords":
        kws = message.get("keywords", [])
        if not (1 <= len(kws) <= 10):
            errors.append("keywords must contain 1 to 10 values")
        if not all(isinstance(k, str) and k.strip() for k in kws):
            errors.append("keywords must be non-empty strings")
    return errors

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--schema", choices=["raw", "clean", "results", "keywords"], required=True)
    parser.add_argument("--message", type=str)
    parser.add_argument("--file", type=str, help="JSONL file to validate")
    args = parser.parse_args()
    if not args.message and not args.file:
        parser.error("provide --message or --file")

    messages = []
    if args.message:
        messages.append((1, json.loads(args.message)))
    if args.file:
        with open(args.file, encoding="utf-8") as f:
            for line_no, line in enumerate(f, 1):
                if line.strip():
                    messages.append((line_no, json.loads(line)))

    failed = False
    for line_no, msg in messages:
        errs = validate(args.schema, msg)
        if errs:
            failed = True
            print(f"VALIDATION FAILED line {line_no}:")
            for e in errs: print(f"  - {e}")
    if not failed:
        print(f"OK — {len(messages)} message(s) valid.")
```
