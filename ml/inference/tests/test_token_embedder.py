import json
from pathlib import Path

import numpy as np

from ml.inference.embeddings import TokenEmbedder


FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_clean_random_1000.jsonl"


def load_token_lists(limit: int = 25) -> list[list[str]]:
    token_lists = []
    with FIXTURE_PATH.open(encoding="utf-8") as fixture:
        for line in fixture:
            token_lists.append(json.loads(line)["tokens"])
            if len(token_lists) == limit:
                break

    return token_lists


def test_token_embedder_fits_and_transforms_fixture_tokens():
    token_lists = load_token_lists()
    embedder = TokenEmbedder(max_features=20)

    embedder.fit(token_lists)
    embeddings = embedder.transform(token_lists)

    assert embedder._fitted is True
    assert isinstance(embeddings, np.ndarray)
    assert embeddings.shape == (len(token_lists), len(embedder.vectorizer.vocabulary_))
    assert embeddings.shape[1] <= embedder.max_features
    assert np.count_nonzero(embeddings) > 0


def test_transform_one_matches_single_row_transform():
    token_lists = load_token_lists()
    embedder = TokenEmbedder(max_features=20)
    embedder.fit(token_lists)

    single_embedding = embedder.transform_one(token_lists[0])
    batch_embedding = embedder.transform([token_lists[0]])[0]

    assert single_embedding.ndim == 1
    np.testing.assert_allclose(single_embedding, batch_embedding)


def test_transform_unknown_tokens_returns_zero_vector():
    token_lists = load_token_lists()
    embedder = TokenEmbedder(max_features=20)
    embedder.fit(token_lists)

    embedding = embedder.transform_one(["definitely_not_in_fixture_vocabulary"])

    assert embedding.shape == (len(embedder.vectorizer.vocabulary_),)
    np.testing.assert_array_equal(embedding, np.zeros_like(embedding))
