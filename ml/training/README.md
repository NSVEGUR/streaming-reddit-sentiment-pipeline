# P4 Training Scaffold

This module owns sentiment labeling, model training, evaluation, retraining
triggers, and the model registry convention described in `CONTRACTS.md`.

Current scope:

- implement Schema B validation checks needed for labeling;
- label clean comments with a lexicon only for training labels;
- skip neutral, non-English, empty, deleted, and removed comments;
- build future training code against `docs/model_api.md`.

Available inputs:

- `docs/sample_clean_1000.jsonl`;
- `docs/sample_clean_random_1000.jsonl`;
- `ml/inference/embeddings.py`.

Next training outputs:

- producing `/models/v1/model.pkl`, `/models/v1/vectorizer.pkl`, and schema-aware metadata.

Build labeled training data from the repo root:

```bash
python -m ml.training.build_training_data \
  --input docs/sample_clean_1000.jsonl \
  --output ml/training/data/labeled.jsonl
```

Train and save a model registry version:

```bash
python -m ml.training.train \
  --input ml/training/data/labeled.jsonl \
  --registry ./models \
  --version v1
```

Run live retraining from Kafka clean comments:

```bash
python -m ml.training.retrain \
  --broker localhost:9094 \
  --labeled-path ml/training/data/labeled_cumulative.jsonl \
  --registry ./models \
  --retrain-every 10000
```

Expected registry files:

```text
models/v1/model.pkl
models/v1/vectorizer.pkl
models/v1/metadata.json
models/latest
```

The metadata records the model version, metrics, embedding version, Schema B
input compatibility, and Schema C output compatibility for P5/P6.

Run the current P4 checks from the repo root:

```bash
python -m pytest ml/training/tests
```

Install runtime dependencies when working outside a managed environment:

```bash
python -m pip install -r ml/training/requirements.txt
```
