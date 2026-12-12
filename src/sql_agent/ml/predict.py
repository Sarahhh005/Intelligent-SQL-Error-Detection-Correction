"""Error-type prediction with the trained TF-IDF + Logistic Regression models.

Models (trained by sql_agent.ml.train_classifier, split by database):
- models/error_classifier/sql_only.joblib         features: masked SQL + keyword profile
- models/error_classifier/sql_and_message.joblib  features: the same + masked error message

``predict(sql, error_message=None)`` uses sql_and_message when a message is given,
otherwise sql_only. Inputs are masked exactly like the training data
(sql_agent.ml.features), so the model never sees raw values.

Failures are never hidden: a missing or broken model raises ModelUnavailableError, and
the agent reports it in FinalReport.ml_status / ml_predictions (see agent.classify_with_model).
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
MODEL_DIR = Path(os.getenv("ML_MODEL_DIR", PROJECT_ROOT / "models" / "error_classifier"))
MODEL_FILES = {"sql_only": "sql_only.joblib", "sql_and_message": "sql_and_message.joblib"}

# Training labels are already the agent's categories (see features.LABEL_TO_CATEGORY).
KNOWN_CATEGORIES = {"SYNTAX_ERROR", "INVALID_TABLE", "INVALID_COLUMN", "JOIN_ERROR",
                    "GROUP_BY_ERROR", "DATA_TYPE_ERROR"}


class ModelUnavailableError(RuntimeError):
    """The model file is missing, cannot be loaded, or cannot predict."""


_models: dict = {}
_lock = threading.Lock()


def _load(name: str, model_dir: Path | None = None):
    model_dir = Path(model_dir or MODEL_DIR)
    key = (str(model_dir), name)
    with _lock:
        if key in _models:
            return _models[key]
        path = model_dir / MODEL_FILES[name]
        if not path.is_file():
            raise ModelUnavailableError(
                f"model file not found: {path}. Train it with: python -m sql_agent.ml.train_classifier"
            )
        try:
            import joblib

            model = joblib.load(path)
        except Exception as exc:
            raise ModelUnavailableError(f"could not load {path.name}: {type(exc).__name__}: {exc}") from exc
        _models[key] = model
        return model


def make_features(sql: str, error_message: str | None = None):
    """One-row DataFrame with the same columns the models were trained on."""
    import pandas as pd

    from sql_agent.ml.features import keyword_profile, mask_message, mask_sql

    return pd.DataFrame([{
        "sql_masked": mask_sql(sql or ""),
        "keyword_profile": keyword_profile(sql or ""),
        "error_message_masked": mask_message(error_message or ""),
    }])


def predict(sql: str, error_message: str | None = None, model_dir: Path | None = None) -> dict:
    """Return {"category", "confidence", "model", "probabilities"}."""
    if not isinstance(sql, str) or not sql.strip():
        raise ValueError("sql must be a non-empty string")
    name = "sql_and_message" if error_message and error_message.strip() else "sql_only"
    model = _load(name, model_dir)
    try:
        x = make_features(sql, error_message)
        proba = model.predict_proba(x)[0]
        classes = [str(c) for c in model.classes_]
    except Exception as exc:
        raise ModelUnavailableError(f"{name} prediction failed: {type(exc).__name__}: {exc}") from exc
    best = int(proba.argmax())
    category = classes[best]
    if category not in KNOWN_CATEGORIES:
        raise ModelUnavailableError(f"{name} returned an unknown label: {category!r}")
    return {
        "category": category,
        "confidence": float(proba[best]),
        "model": name,
        "probabilities": {c: float(p) for c, p in zip(classes, proba)},
    }


def status(model_dir: Path | None = None) -> dict:
    """{model name: "ok" or the reason it cannot be used}. Used by /health."""
    out = {}
    for name in MODEL_FILES:
        try:
            _load(name, model_dir)
            out[name] = "ok"
        except ModelUnavailableError as exc:
            out[name] = str(exc)
    return out
