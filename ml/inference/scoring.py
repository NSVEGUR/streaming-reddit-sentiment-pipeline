"""Shared model scoring helpers."""

from __future__ import annotations

import json
import os
import pickle
from collections import defaultdict
from pathlib import Path
from typing import Iterable
from ml.inference.embedders.base import BaseEmbedder


def latest_model_dir(registry: str | os.PathLike) -> Path:
    registry_path = Path(registry)
    latest = registry_path / "latest"
    if latest.is_dir():
        return latest
    if latest.is_file():
        return registry_path / latest.read_text(encoding="utf-8").strip()
    raise FileNotFoundError(f"No latest model found in {registry_path}")


def load_model(registry: str | os.PathLike):
    try:
        latest = Path(latest_model_dir(registry))
        
        model_path = latest / "model.pkl"
        with model_path.open("rb") as source:
            model = pickle.load(source)
            
        vectorizer_path = latest / "vectorizer.pkl"
        with vectorizer_path.open("rb") as source:
            embedder = pickle.load(source)
            
        metadata_path = latest / "metadata.json"
        with metadata_path.open(encoding="utf-8") as source:
            metadata = json.load(source)
            
        return model, embedder, metadata["version"], metadata
        
    except FileNotFoundError as e:
        print(f"Failed to load model: A required file was missing. Details: {e}")
        raise
        
    except (pickle.UnpicklingError, json.JSONDecodeError) as e:
        print(f"Failed to load model: Artifact corruption detected. Details: {e}")
        raise
        
    except Exception as e:
        print(f"Unexpected error while loading model from '{registry}': {e}")
        raise


def new_window_counts():
    return defaultdict(lambda: {"positive": 0, "negative": 0})


def score_clean_comment(
    clean: dict,
    model,
    embedder: BaseEmbedder,
    model_version: str,
    keywords: Iterable[str],
    window_seconds: int,
    window_counts,
) -> list[tuple[str, dict]]:
    tokens = clean.get("tokens", [])
    if not tokens:
        return []


    body_lower = clean.get("original_body", "").lower()
    matched_keywords = [kw for kw in keywords if kw.lower() in body_lower]
    if not matched_keywords:
        return []

    vector = embedder.transform_one(tokens)
    prediction = model.predict([vector])[0]
    timestamp = clean["created_utc"]
    window_start = (timestamp // window_seconds) * window_seconds
    window_end = window_start + window_seconds

    results = []
    for keyword in matched_keywords:
        state_key = (keyword, window_start)
        if prediction == 1:
            window_counts[state_key]["positive"] += 1
        else:
            window_counts[state_key]["negative"] += 1

        positive = window_counts[state_key]["positive"]
        negative = window_counts[state_key]["negative"]
        total = positive + negative
        positive_pct = round(positive / total * 100, 1)

        result = {
            "keyword": keyword,
            "window_start_utc": window_start,
            "window_end_utc": window_end,
            "positive_count": positive,
            "negative_count": negative,
            "total_count": total,
            "positive_pct": positive_pct,
            "negative_pct": round(100.0 - positive_pct, 1),
            "model_version": model_version,
            "subreddit": clean.get("subreddit", None),
            "original_body": clean.get("original_body", None),
            "created_utc": clean.get("created_utc", None),
            "language": clean.get("language", "unknown"),
        }
        key = f"{keyword}|{window_start}"
        results.append((key, result))

    return results

