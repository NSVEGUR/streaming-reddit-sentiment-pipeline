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
    version = "v1"

    def __init__(self, max_features: int = 10000):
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
        """Train TF-IDF on the training corpus."""
        self.vectorizer.fit(token_lists)
        self._fitted = True

    def transform(self, token_lists: list[list[str]]) -> np.ndarray:
        """Returns dense matrix (n_samples, max_features)."""
        return self.vectorizer.transform(token_lists).toarray()

    def transform_one(self, tokens: list[str]) -> np.ndarray:
        """Single comment inference. Returns 1D array (max_features,)."""
        return self.vectorizer.transform([tokens]).toarray()[0]
