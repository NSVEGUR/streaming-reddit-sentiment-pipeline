# P4 Guide — ML Model Training
## Module M4 | Weight: 20% | Owner: P4
> Read `CONTRACTS.md` first. This guide only covers your piece.
> You pair closely with **P5** throughout the project. Sync with them weekly.
> The project spec is strict: you must train your own model. Read the footnote in the spec carefully.

---

## Your Job in One Sentence

Build a labeled training dataset from Reddit comments, train a sentiment classifier,
and maintain a model registry so P5 can always load the latest working model.

---

## What You Consume (Inputs)

| Input | Where | Format |
|---|---|---|
| `docs/sample_clean_1000.jsonl` | Git repo (P3, Week 2) | Schema B — tokenized comments |
| Full `reddit.comments.clean` stream | Kafka (P3's output) | Schema B |
| Embedding vectors | From P5's embedding module | NumPy arrays |

You and P5 work as a pair. The split is:
- **P4 owns:** labels, training loop, model evaluation, retraining trigger, model registry.
- **P5 owns:** the embedding pipeline that turns tokens into vectors.

---

## What You Produce (Outputs)

| Output | Where | Who uses it |
|---|---|---|
| Labeled dataset | `ml/training/data/labeled.jsonl` (gitignored, on shared volume) | P5 (for training) |
| Trained model artifact | `/models/vN/model.pkl` (Docker volume) | P5 (for inference) |
| Fitted vectorizer | `/models/vN/vectorizer.pkl` (Docker volume) | P5 (must load same vectorizer) |
| `metadata.json` | `/models/vN/metadata.json` | P5, P6 (for display) |
| Updated `latest` symlink | `/models/latest -> vN/` | P5 (always loads from `latest`) |

---

## Step-by-Step: What to Build

### Step 1 — Understand what you're allowed to do (critical!)

The project spec says:
- ✅ Allowed: Word2Vec, BERT, or other embeddings for vectorizing tokens.
- ✅ Allowed: Using a lexicon (VADER, SentiWordNet, etc.) **only for labeling** the training data.
- ❌ Not allowed: Using a pre-existing sentiment tool as your final method.
- ❌ Not allowed: Using a lexicon as the final scoring method.

**Your strategy:**
1. Use VADER lexicon → to assign +1/−1 labels to comments.
2. Use those labels → to train your own sklearn/torch classifier.
3. That classifier is what gets deployed — not VADER.

### Step 2 — Build the labeled dataset using VADER

```python
# ml/training/label_data.py
import json
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

analyzer = SentimentIntensityAnalyzer()

def label_comment(clean: dict) -> dict | None:
    """
    Assigns a binary label to a clean comment.
    Returns None if the comment is too neutral to be useful for training.
    """
    text = clean["original_body"]
    scores = analyzer.polarity_scores(text)
    compound = scores["compound"]  # ranges from -1 to +1

    # Only use clearly positive or negative comments for training.
    # Neutral comments (compound near 0) add noise — skip them.
    if compound >= 0.05:
        label = 1   # positive
    elif compound <= -0.05:
        label = 0   # negative
    else:
        return None  # too neutral — skip

    return {
        "id":        clean["id"],
        "tokens":    clean["tokens"],
        "label":     label,
        "compound":  compound,   # keep for debugging
        "language":  clean["language"],
    }


def build_labeled_dataset(input_path: str, output_path: str):
    positive, negative, skipped = 0, 0, 0

    with open(input_path, "r", encoding="utf-8") as fin, \
         open(output_path, "w", encoding="utf-8") as fout:

        for line in fin:
            clean = json.loads(line)

            # Only use English comments for training
            if clean.get("language") != "en":
                skipped += 1
                continue

            # Skip empty token lists
            if not clean.get("tokens"):
                skipped += 1
                continue

            labeled = label_comment(clean)
            if labeled is None:
                skipped += 1
                continue

            fout.write(json.dumps(labeled) + "\n")
            if labeled["label"] == 1:
                positive += 1
            else:
                negative += 1

    total = positive + negative
    print(f"Labeled: {total} ({positive} pos, {negative} neg). Skipped: {skipped}.")
    if total:
        print(f"Class balance: {positive/total*100:.1f}% positive.")
    else:
        print("No usable positive/negative labels found. Check language filtering and thresholds.")
```

### Step 3 — Training script (calls P5's embedding module)

```python
# ml/training/train.py
import json
import pickle
import os
import numpy as np
from datetime import datetime, timezone
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report
from sklearn.model_selection import train_test_split

# Import P5's embedding module
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../ml/inference"))
from embeddings import TokenEmbedder  # P5 owns this file

def load_labeled(path: str):
    X_tokens, y = [], []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            item = json.loads(line)
            X_tokens.append(item["tokens"])
            y.append(item["label"])
    return X_tokens, y


def train_and_save(labeled_path: str, model_registry: str, version: str):
    print(f"Training model {version}...")

    # Load data
    X_tokens, y = load_labeled(labeled_path)
    y = np.array(y)

    # Embed tokens using P5's embedder
    embedder = TokenEmbedder()
    embedder.fit(X_tokens)  # trains the embedding on this data
    X = embedder.transform(X_tokens)  # shape: (n_samples, embedding_dim)

    # Train/test split
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y
    )

    # Train classifier
    clf = LogisticRegression(max_iter=1000, C=1.0, class_weight="balanced")
    clf.fit(X_train, y_train)

    # Evaluate
    y_pred = clf.predict(X_test)
    acc = accuracy_score(y_test, y_pred)
    print(f"Accuracy: {acc:.3f}")
    print(classification_report(y_test, y_pred, target_names=["negative", "positive"]))

    # Save
    version_dir = os.path.join(model_registry, version)
    os.makedirs(version_dir, exist_ok=True)

    with open(os.path.join(version_dir, "model.pkl"), "wb") as f:
        pickle.dump(clf, f)

    with open(os.path.join(version_dir, "vectorizer.pkl"), "wb") as f:
        pickle.dump(embedder, f)

    metadata = {
        "version":          version,
        "trained_at_utc":   int(datetime.now(timezone.utc).timestamp()),
        "training_samples": len(X_train),
        "test_samples":     len(X_test),
        "accuracy":         round(acc, 4),
        "embedding":        embedder.name,  # e.g. "word2vec" or "tfidf"
        "notes":            f"Trained on {len(X_tokens)} labeled English comments.",
    }
    with open(os.path.join(version_dir, "metadata.json"), "w") as f:
        json.dump(metadata, f, indent=2)

    # Update `latest` symlink
    latest_link = os.path.join(model_registry, "latest")
    tmp_link = os.path.join(model_registry, f".latest-{version}")
    if os.path.lexists(tmp_link):
        os.remove(tmp_link)
    os.symlink(version_dir, tmp_link)
    os.replace(tmp_link, latest_link)

    print(f"Model saved to {version_dir}. `latest` updated.")
    return acc


if __name__ == "__main__":
    registry = os.getenv("MODEL_REGISTRY_PATH", "/models")
    labeled  = os.getenv("LABELED_DATA_PATH", "ml/training/data/labeled.jsonl")
    version  = os.getenv("MODEL_VERSION", "v1")
    train_and_save(labeled, registry, version)
```

### Step 4 — Retraining trigger

Retraining should happen automatically when enough new data arrives.
The simplest approach: count messages consumed, retrain every N.

```python
# ml/training/retrain_trigger.py
import os
import json
from confluent_kafka import Consumer
from label_data import label_comment
from train import train_and_save

RETRAIN_EVERY_N = int(os.getenv("RETRAIN_EVERY_N", "10000"))
REGISTRY = os.getenv("MODEL_REGISTRY_PATH", "/models")
LABELED_STORE = os.getenv("LABELED_DATA_PATH", "/models/training/labeled_cumulative.jsonl")

def get_next_version(registry: str) -> str:
    existing = [d for d in os.listdir(registry)
                if d.startswith("v") and os.path.isdir(os.path.join(registry, d))]
    nums = [int(v[1:]) for v in existing if v[1:].isdigit()]
    return f"v{max(nums, default=0) + 1}"

def run():
    consumer = Consumer({
        "bootstrap.servers": os.getenv("KAFKA_BROKER", "localhost:9094"),
        "group.id":          "group.retrainer",
        "auto.offset.reset": "earliest",
    })
    consumer.subscribe(["reddit.comments.clean"])

    buffer = []
    total_seen = 0

    print(f"Listening for clean comments. Will retrain every {RETRAIN_EVERY_N} comments.")

    while True:
        msg = consumer.poll(timeout=1.0)
        if msg is None or msg.error():
            continue

        clean = json.loads(msg.value().decode("utf-8"))
        labeled = label_comment(clean)
        if labeled:
            buffer.append(labeled)

        total_seen += 1

        if total_seen % RETRAIN_EVERY_N == 0 and buffer:
            print(f"Retraining trigger: {total_seen} messages seen, {len(buffer)} labeled.")

            # Append new labels to a cumulative training file. Retraining on only
            # the newest buffer makes v2/v3 forget what v1 learned.
            os.makedirs(os.path.dirname(LABELED_STORE), exist_ok=True)
            with open(LABELED_STORE, "a", encoding="utf-8") as f:
                for item in buffer:
                    f.write(json.dumps(item) + "\n")

            version = get_next_version(REGISTRY)
            train_and_save(LABELED_STORE, REGISTRY, version)
            buffer = []  # clear after training

if __name__ == "__main__":
    run()
```

---

## Integration Points — Read This Carefully

### Week 1–2: Sync with P5 on the embedding interface

The most critical integration in the whole project is between P4 and P5.
You must agree on the `TokenEmbedder` class interface **before either of you writes the training loop.**

Agree on this contract:

```python
# Agreed interface — P5 implements, P4 calls
class TokenEmbedder:
    name: str            # e.g. "word2vec" or "tfidf"

    def fit(self, token_lists: list[list[str]]) -> None:
        """Train the embedding on the training corpus."""
        ...

    def transform(self, token_lists: list[list[str]]) -> np.ndarray:
        """Convert token lists to fixed-size vectors. Shape: (n, embedding_dim)."""
        ...

    def transform_one(self, tokens: list[str]) -> np.ndarray:
        """Used by P5's Flink inference operator. Shape: (embedding_dim,)"""
        ...
```

Write this interface down in `docs/model_api.md` and both sign off on it.
P5 implements `TokenEmbedder`. P4 imports and calls it.

### Your handoff to P5

After each training run, the model files are in `/models/latest/`.
Tell P5 when a new version is ready. P5 will hot-reload it in the inference operator.
You don't need to tell P6 — P5 handles that downstream.

### Integration Checkpoint 2 (end of Week 5)

With P5: run the full pipeline. Feed 1000 clean comments through the inference operator.
Verify that `sentiment.results` messages appear in Kafka with valid Schema C.
Check your model's accuracy is above 70% on the test set.

---

## Your Weekly Deliverables

| Week | What to have working |
|---|---|
| 2 | `TokenEmbedder` interface agreed and written to `docs/model_api.md`. |
| 3 | `label_data.py` working on the sample file. Class balance checked. |
| 4 | `train.py` producing a v1 model. Accuracy > 70% on test set. |
| 5 | `retrain_trigger.py` running and consuming from Kafka. Checkpoint 2 passed. |
| 7–8 | v2/v3 models trained with more data. Metrics tracked and documented. |

---

## Common Pitfalls

- **Class imbalance:** Reddit comments tend to be more negative than positive.
  Check your class balance — if it's 80/20, pass `class_weight="balanced"` to LogisticRegression.
- **The vectorizer must be saved alongside the model.** If P5 loads the model but
  uses a different vectorizer (even re-fitted on different data), predictions will be garbage.
  Always save both together in the same version directory.
- **`[deleted]` and `[removed]` comments:** VADER gives these a neutral score.
  The label function will skip them. That's correct behaviour.
- **Don't commit model files to Git.** They can be hundreds of MB.
  Add `/models/` to `.gitignore`. Use the Docker volume instead.
