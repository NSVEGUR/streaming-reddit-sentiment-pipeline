# Model API Contract

## TokenEmbedder

File: `ml/inference/embeddings.py`

- Implemented by: P5
- Used by: P4 (training), P5 (inference)

### Methods

- `fit(token_lists: list[list[str]]) -> None`
  - Trains the embedding model
- `transform(token_lists: list[list[str]]) -> np.ndarray` shape: (n, dim)
  - Transforms a list of tokenized comments into a list of vectors
- `transform_one(tokens: list[str]) -> np.ndarray` shape: (dim,)
  - Transforms one tokenized comment into one vector

### Properties

- `name: str` — embedding algorithm name (e.g. "tfidf", "word2vec")
- `version: str` - version of implementation of the embedding algorithm

### Version agreed: Week 2, 2026-05-19

### Signed off: P4 ✓, P5 ✓

### Notes

- This file was copied from `origin/p5/model-api-contract` into the P4 branch
  without merging that branch, because the P5 branch was based on an older main.
- P4 can build labeling and training scaffolding against this interface now.
  Full training still waits for P5 to implement `ml/inference/embeddings.py`.
