import abc
import numpy as np

try:
    import git
except ImportError:
    git = None


class BaseEmbedder(abc.ABC):
    def __init__(self):
        try:
            if git is None:
                raise RuntimeError("gitpython not installed")
            repo = git.Repo(search_parent_directories=True)
            self._version = repo.head.object.hexsha[:7]
        except Exception:
            self._version = "unknown"

    @property
    @abc.abstractmethod
    def name(self) -> str:
        """Returns the name of the embedding method."""
        raise NotImplementedError

    @property
    def version(self) -> str:
        """Returns the git commit hash version of the code execution."""
        return self._version

    @abc.abstractmethod
    def fit(self, token_lists: list[list[str]]) -> None:
        """Train the token embedder on the training corpus."""
        raise NotImplementedError

    @abc.abstractmethod
    def transform(self, token_lists: list[list[str]]) -> np.ndarray:
        """Returns dense matrix (n_samples, max_features)."""
        raise NotImplementedError

    @abc.abstractmethod
    def transform_one(self, tokens: list[str]) -> np.ndarray:
        """Single comment inference. Returns 1D array (max_features,)."""
        raise NotImplementedError
