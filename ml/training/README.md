# P4 Training Scaffold

This module owns sentiment labeling, model training, evaluation, retraining
triggers, and the model registry convention described in `CONTRACTS.md`.

Current Week 2 scope:

- implement Schema B validation checks needed for labeling;
- label clean comments with a lexicon only for training labels;
- skip neutral, non-English, empty, deleted, and removed comments;
- keep a tiny fixture for tests until P3 provides `docs/sample_clean_1000.jsonl`;
- build future training code against `docs/model_api.md`.

Blocked until P3/P5 handoffs arrive:

- real training on `docs/sample_clean_1000.jsonl`;
- importing `TokenEmbedder` from `ml/inference/embeddings.py`;
- producing `/models/v1/model.pkl`, `/models/v1/vectorizer.pkl`, and metadata.

Run the current P4 checks from the repo root:

```bash
python -m pytest ml/training/tests
```

Install runtime dependencies when working outside a managed environment:

```bash
python -m pip install -r ml/training/requirements.txt
```
