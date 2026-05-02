# P5 Guide — Embeddings + Flink Inference Operator
## Module M5 | Weight: 18% | Owner: P5
> Read `CONTRACTS.md` first. This guide only covers your piece.
> You pair closely with **P4** throughout. You also hand off to **P6**.
> You are the piece that makes the ML model "live" inside the stream.

---

## Your Job in One Sentence

Build the `TokenEmbedder` class (P4 will use it to train), then wrap a Flink operator
around the trained model that scores each incoming comment and emits real per-keyword,
per-window sentiment aggregate updates to a Kafka topic.

---

## What You Consume (Inputs)

| Input | Where | Schema / Format |
|---|---|---|
| `docs/sample_clean_1000.jsonl` | Git repo (P3, Week 2) | Schema B |
| Kafka topic `reddit.comments.clean` | `kafka:9092` | Schema B |
| Kafka topic `sentiment.keyword.requests` | `kafka:9092` | Current dashboard keywords from P6 |
| Trained model + vectorizer | `/models/latest/` (Docker volume, P4) | `.pkl` files |
| `docs/model_api.md` | Git repo (P4 + P5 co-write Week 1) | Interface spec |

---

## What You Produce (Outputs)

| Output | Where | Schema |
|---|---|---|
| `TokenEmbedder` class | `ml/inference/embeddings.py` | Used by P4's training loop |
| Kafka topic `sentiment.results` | `kafka:9092` | **Schema C aggregate updates** in CONTRACTS.md |

---

## Step-by-Step: What to Build

### Step 1 — Implement `TokenEmbedder`

This is the most important thing you build. P4 imports it to train. You use it to infer.
The interface is agreed in `docs/model_api.md` — implement it exactly.

**Option A: TF-IDF vectorizer (simplest, good baseline)**

```python
# ml/inference/embeddings.py
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

def identity(doc):
    """Pickle-safe identity function for pre-tokenized sklearn input."""
    return doc

class TokenEmbedder:
    """
    TF-IDF based embedder. Turns a list of tokens into a fixed-size vector.
    Tokens are joined back into a string for sklearn compatibility.
    """
    name = "tfidf"

    def __init__(self, max_features: int = 10000):
        self.max_features = max_features
        self.vectorizer = TfidfVectorizer(
            max_features=max_features,
            analyzer="word",    # input is already tokenized
            tokenizer=identity,  # tokens are already a list
            preprocessor=identity,
            token_pattern=None,
        )
        self._fitted = False

    def fit(self, token_lists: list[list[str]]) -> None:
        """Train TF-IDF on the training corpus."""
        self.vectorizer.fit(token_lists)
        self._fitted = True

    def transform(self, token_lists: list[list[str]]) -> np.ndarray:
        """Returns dense matrix (n_samples, max_features)."""
        return self.vectorizer.transform(token_lists).toarray()

    def transform_one(self, tokens: list[str]) -> np.ndarray:
        """Single comment inference. Returns 1D array (max_features,)."""
        return self.vectorizer.transform([tokens]).toarray()[0]
```

**Option B: Word2Vec (stronger, worth attempting in Week 3–4)**

```python
# ml/inference/embeddings.py (Word2Vec version)
import numpy as np
from gensim.models import Word2Vec

class TokenEmbedder:
    name = "word2vec"

    def __init__(self, vector_size: int = 100, window: int = 5, min_count: int = 2):
        self.vector_size = vector_size
        self.window = window
        self.min_count = min_count
        self.model = None

    def fit(self, token_lists: list[list[str]]) -> None:
        """Train Word2Vec on the corpus."""
        self.model = Word2Vec(
            sentences=token_lists,
            vector_size=self.vector_size,
            window=self.window,
            min_count=self.min_count,
            workers=4,
            seed=42,
        )

    def _comment_vector(self, tokens: list[str]) -> np.ndarray:
        """Average of all token vectors in a comment (mean pooling)."""
        vecs = [
            self.model.wv[t]
            for t in tokens
            if t in self.model.wv
        ]
        if not vecs:
            return np.zeros(self.vector_size)
        return np.mean(vecs, axis=0)

    def transform(self, token_lists: list[list[str]]) -> np.ndarray:
        return np.array([self._comment_vector(t) for t in token_lists])

    def transform_one(self, tokens: list[str]) -> np.ndarray:
        return self._comment_vector(tokens)
```

**Recommendation:** Start with TF-IDF (simpler, no extra dependencies, faster to train).
Switch to Word2Vec if accuracy is below 75% after week 4.

### Step 2 — Build the Flink inference operator

```python
# ml/inference/flink_inference.py
import os
import json
import pickle
import numpy as np
from collections import defaultdict
from datetime import datetime, timezone
from pyflink.datastream import StreamExecutionEnvironment
from pyflink.datastream.connectors.kafka import (
    KafkaSource, KafkaSink, KafkaRecordSerializationSchema,
    KafkaOffsetsInitializer
)
from pyflink.common.serialization import SimpleStringSchema
from pyflink.common import WatermarkStrategy

MODEL_REGISTRY = os.getenv("MODEL_REGISTRY_PATH", "/models")
BROKER = os.getenv("KAFKA_BROKER", "localhost:9094")
WINDOW_SECONDS = int(os.getenv("WINDOW_SECONDS", "3600"))  # 1 hour default

# Fallback keywords for local testing. Final integration should update this from
# `sentiment.keyword.requests` using Flink broadcast state or an equivalent
# documented control path.
TRACKED_KEYWORDS = [k.strip() for k in os.getenv("KEYWORDS", "Android,Apple").split(",") if k.strip()]


def load_model(registry: str):
    """Load model and vectorizer from the latest version."""
    latest = os.path.join(registry, "latest")
    with open(os.path.join(latest, "model.pkl"), "rb") as f:
        clf = pickle.load(f)
    with open(os.path.join(latest, "vectorizer.pkl"), "rb") as f:
        embedder = pickle.load(f)
    with open(os.path.join(latest, "metadata.json")) as f:
        meta = json.load(f)
    print(f"Loaded model {meta['version']} (accuracy={meta['accuracy']})")
    return clf, embedder, meta["version"]


# Global model state (loaded once, hot-reloaded periodically)
_clf, _embedder, _model_version = None, None, "unknown"

# Prototype aggregate state. Keep Flink parallelism at 1 while using this
# in-memory version. The production-quality version should use keyed Flink
# window state, but this still emits valid Schema C aggregate updates.
_window_counts = defaultdict(lambda: {"positive": 0, "negative": 0})

def _ensure_model_loaded():
    global _clf, _embedder, _model_version
    if _clf is None:
        _clf, _embedder, _model_version = load_model(MODEL_REGISTRY)

def score_comment(clean_json: str) -> list[str]:
    """
    Returns Schema C aggregate-update JSON strings.
    A single comment can update multiple keyword/window aggregates.
    """
    _ensure_model_loaded()
    try:
        clean = json.loads(clean_json)
        tokens = clean.get("tokens", [])
        if not tokens:
            return []

        # Score the comment
        vec = _embedder.transform_one(tokens)
        pred = _clf.predict([vec])[0]      # 0 = negative, 1 = positive
        body_lower = clean.get("original_body", "").lower()

        results = []
        ts = clean["created_utc"]
        window_start = (ts // WINDOW_SECONDS) * WINDOW_SECONDS
        window_end = window_start + WINDOW_SECONDS

        for keyword in TRACKED_KEYWORDS:
            if keyword.lower() in body_lower:
                state_key = (keyword, window_start)
                if pred == 1:
                    _window_counts[state_key]["positive"] += 1
                else:
                    _window_counts[state_key]["negative"] += 1

                positive = _window_counts[state_key]["positive"]
                negative = _window_counts[state_key]["negative"]
                total = positive + negative
                positive_pct = round(positive / total * 100, 1)

                result = {
                    "keyword":          keyword,
                    "window_start_utc": window_start,
                    "window_end_utc":   window_end,
                    "positive_count":   positive,
                    "negative_count":   negative,
                    "total_count":      total,
                    "positive_pct":     positive_pct,
                    "negative_pct":     round(100.0 - positive_pct, 1),
                    "model_version":    _model_version,
                }
                results.append(json.dumps(result, ensure_ascii=False))
        return results

    except Exception as e:
        print(f"Inference error: {e}")
        return []


def main():
    env = StreamExecutionEnvironment.get_execution_environment()
    env.set_parallelism(1)  # keep at 1 for now; increase after testing
    env.add_jars("file:///jars/flink-sql-connector-kafka-1.18.0.jar")

    source = (
        KafkaSource.builder()
        .set_bootstrap_servers(BROKER)
        .set_topics("reddit.comments.clean")
        .set_group_id("group.inference")
        .set_starting_offsets(KafkaOffsetsInitializer.earliest())
        .set_value_only_deserializer(SimpleStringSchema())
        .build()
    )

    stream = env.from_source(source, WatermarkStrategy.no_watermarks(), "clean-source")

    # FlatMap: one clean comment → 0 or more aggregate updates.
    # Keep parallelism at 1 for this prototype. If you increase parallelism,
    # replace `_window_counts` with keyed Flink window state.
    result_stream = stream.flat_map(score_comment)

    sink = (
        KafkaSink.builder()
        .set_bootstrap_servers(BROKER)
        .set_record_serializer(
            KafkaRecordSerializationSchema.builder()
            .set_topic("sentiment.results")
            .set_value_serialization_schema(SimpleStringSchema())
            .build()
        )
        .build()
    )

    result_stream.sink_to(sink)
    env.execute("sentiment-inference")


if __name__ == "__main__":
    main()
```

**Important:** The in-memory aggregate state above is acceptable as a first
working prototype only while `env.set_parallelism(1)`. For the final version,
replace `_window_counts` with Flink keyed window state:

1. score each comment into internal events `(keyword, window_start, pred)`;
2. `key_by(keyword, window_start)`;
3. aggregate counts in the Flink window/state operator;
4. sink only Schema C aggregate messages to `sentiment.results`.

Also set the Kafka message key to `<keyword>|<window_start_utc>` if your connector
version supports key serialization. P6 uses this identity to upsert dashboard
points when aggregate updates arrive.

### Step 3 — Consume dashboard keyword requests

The final dashboard cannot be limited to hardcoded `Android,Apple`. P6 publishes
current dashboard keywords to `sentiment.keyword.requests` whenever the user
changes the two inputs.

Use `KEYWORDS=Android,Apple` only as a local fallback. For the integrated version,
consume `sentiment.keyword.requests` and update the tracked keyword set. The most
robust Flink approach is broadcast state:

```python
# Conceptual flow; exact API varies slightly by PyFlink version.
keyword_source = (
    KafkaSource.builder()
    .set_bootstrap_servers(BROKER)
    .set_topics("sentiment.keyword.requests")
    .set_group_id("group.inference.keywords")
    .set_starting_offsets(KafkaOffsetsInitializer.latest())
    .set_value_only_deserializer(SimpleStringSchema())
    .build()
)

# Broadcast the latest keyword list, then connect it to the clean-comment stream.
# The scoring function should use the latest broadcast keywords. Keep the exact
# implementation in `ml/inference/flink_inference.py` and document it in
# `docs/architecture_decisions.md`.
```

### Step 4 — Hot-reload when P4 publishes a new model

```python
# ml/inference/model_watcher.py
import os
import time
import json

def get_current_version(registry: str) -> str:
    try:
        meta_path = os.path.join(registry, "latest", "metadata.json")
        with open(meta_path) as f:
            return json.load(f)["version"]
    except Exception:
        return "none"

def watch_for_new_model(registry: str, reload_callback):
    """
    Polls the registry every 60 seconds.
    Calls reload_callback() when a new version appears.
    Run this in a background thread.
    """
    current = get_current_version(registry)
    print(f"Model watcher started. Current version: {current}")
    while True:
        time.sleep(60)
        latest = get_current_version(registry)
        if latest != current:
            print(f"New model detected: {current} → {latest}. Reloading...")
            reload_callback()
            current = latest
```

Wire it into `flink_inference.py`:

```python
def reload_model():
    global _clf, _embedder, _model_version
    _clf, _embedder, _model_version = load_model(MODEL_REGISTRY)

# Start this before env.execute(...), or implement the same logic in Flink state.
```

---

## Integration Points — Read This Carefully

### Week 1–2: Co-write `docs/model_api.md` with P4

This document is the contract between you and P4.
It specifies `TokenEmbedder` — the class you implement and P4 calls.
Until this is written and agreed, neither of you should write your main code.

Template for `docs/model_api.md`:
```markdown
# Model API Contract

## TokenEmbedder

File: `ml/inference/embeddings.py`
Implemented by: P5
Used by: P4 (training), P5 (inference)

### Methods
- `fit(token_lists: list[list[str]]) -> None`
- `transform(token_lists: list[list[str]]) -> np.ndarray`  shape: (n, dim)
- `transform_one(tokens: list[str]) -> np.ndarray`         shape: (dim,)

### Properties
- `name: str` — embedding algorithm name (e.g. "tfidf", "word2vec")

### Version agreed: Week 1, [date]
### Signed off: P4 ✓, P5 ✓
```

### Your handoff to P6

P6 needs to consume `sentiment.results`. Give P6 a **mock producer** so they can
build the dashboard before your Flink job is ready:

```python
# docs/mock_results_producer.py (commit this for P6)
import json
import time
import random
from confluent_kafka import Producer

p = Producer({"bootstrap.servers": "localhost:9094"})

keywords = ["Android", "Apple"]
base_ts = 1554076800

p.produce(
    "sentiment.keyword.requests",
    key=b"active-keywords",
    value=json.dumps({"keywords": keywords, "requested_at_utc": int(time.time())}).encode(),
)

for i in range(100):
    for kw in keywords:
        msg = {
            "keyword":          kw,
            "window_start_utc": base_ts + i * 3600,
            "window_end_utc":   base_ts + (i + 1) * 3600,
            "positive_count":   random.randint(50, 300),
            "negative_count":   random.randint(20, 150),
            "total_count":      0,
            "positive_pct":     0.0,
            "negative_pct":     0.0,
            "model_version":    "mock-v1",
        }
        msg["total_count"] = msg["positive_count"] + msg["negative_count"]
        msg["positive_pct"] = round(msg["positive_count"] / msg["total_count"] * 100, 1)
        msg["negative_pct"] = round(100 - msg["positive_pct"], 1)
        p.produce("sentiment.results", value=json.dumps(msg).encode())
    time.sleep(0.1)

p.flush()
print("Mock results produced.")
```

Commit this by **end of Week 4** so P6 isn't blocked.

### Integration Checkpoint 2 (end of Week 5)

With P4: feed the inference operator 1000 comments from `reddit.comments.clean`.
Verify `sentiment.results` aggregate messages appear and pass schema validation.

```python
python docs/validate_schemas.py --schema results --message '<msg>'
```

---

## Your Weekly Deliverables

| Week | What to have working |
|---|---|
| 1–2 | `TokenEmbedder` interface agreed in `docs/model_api.md`. TF-IDF version implemented. |
| 3 | P4 can import and call your `TokenEmbedder` for training. |
| 4 | Flink inference operator scoring individual comments. `mock_results_producer.py` committed. |
| 5 | Dynamic keyword requests + per-window aggregates. Checkpoint 2 passed. |
| 7 | Hot-reload watcher running. Picks up P4's v2 model automatically. |
| 8 | Dockerized. Runs in `docker-compose up`. |

---

## Common Pitfalls

- **The vectorizer and model must match.** If P4 re-trains with a new TF-IDF vectorizer,
  P5 must reload both `model.pkl` AND `vectorizer.pkl`. Loading only the model will silently
  produce wrong predictions.
- **Parallelism and model state:** Flink tasks run in parallel. Each task worker will
  load its own copy of the model. This is fine for inference — just make sure each
  worker loads from the same path.
- **Keyword matching is case-insensitive but output preserves spelling:** `"apple"` in
  `original_body.lower()` matches "Apple", "APPLE", "apple", but Schema C should emit the
  keyword spelling from the latest P6 request. Use `original_body`, not `tokens`, for keyword
  detection — tokens are lowercased and may miss the keyword if tokenization changes it.
- **Empty results are normal:** Most comments don't mention "Android" or "Apple".
  Your Flink job should produce zero output messages for those — that's correct.
