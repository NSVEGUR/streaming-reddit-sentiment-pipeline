from ml.inference.embedders.base import BaseEmbedder
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer


def identity(doc):
    """Pickle-safe identity function for pre-tokenized sklearn input."""
    return doc


class TFIDFEmbedder(BaseEmbedder):
    """
    TF-IDF based embedder. Turns a list of tokens into a fixed-size vector.
    Tokens are joined back into a string for sklearn compatibility.
    """

    @property
    def name(self) -> str:
        return "TF-IDF"

    @property
    def version(self) -> str:
        return "v1"

    def __init__(self, max_features: int = 10000):
        super().__init__()
        self.max_features = max_features
        self.vectorizer = TfidfVectorizer(
            max_features=max_features,
            analyzer="word",  # input is already tokenized
            tokenizer=identity,  # tokens are already a list
            preprocessor=identity,
            token_pattern=None,
        )
        self._fitted = False

    def fit(self, token_lists: list[list[str]]) -> None:
        self.vectorizer.fit(token_lists)
        self._fitted = True

    def transform(self, token_lists: list[list[str]]) -> np.ndarray:
        return self.vectorizer.transform(token_lists).toarray()

    def transform_one(self, tokens: list[str]) -> np.ndarray:
        return self.vectorizer.transform([tokens]).toarray()[0]
