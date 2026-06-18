class PassthroughEmbedder:
    name = "dummy-passthrough"

    def transform_one(self, tokens):
        return tokens


class AlternatingClassifier:
    def __init__(self):
        self._next = 1

    def predict(self, rows):
        predictions = []
        for _ in rows:
            predictions.append(self._next)
            self._next = 1 - self._next
        return predictions


class AlwaysPositiveClassifier:
    def predict(self, rows):
        return [1 for _ in rows]

