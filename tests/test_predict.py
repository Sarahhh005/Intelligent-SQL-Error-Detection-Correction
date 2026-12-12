"""sql_agent.ml.predict: the trained TF-IDF + Logistic Regression models.

The real-model tests use the joblib files in models/error_classifier and skip only when
those files are absent (a fresh clone before training).
"""
import json

import pytest

pytest.importorskip("sklearn")

from sql_agent.ml import predict as ml_predict  # noqa: E402
from sql_agent.ml.predict import KNOWN_CATEGORIES, ModelUnavailableError  # noqa: E402

MODEL_DIR = ml_predict.MODEL_DIR
HAVE_MODELS = all((MODEL_DIR / f).is_file() for f in ml_predict.MODEL_FILES.values())
needs_models = pytest.mark.skipif(not HAVE_MODELS, reason="trained models are not in models/error_classifier")


def test_known_categories_are_the_six_training_classes():
    assert KNOWN_CATEGORIES == {"SYNTAX_ERROR", "INVALID_TABLE", "INVALID_COLUMN",
                                "JOIN_ERROR", "GROUP_BY_ERROR", "DATA_TYPE_ERROR"}


def test_missing_model_raises_instead_of_returning_none(tmp_path):
    with pytest.raises(ModelUnavailableError, match="model file not found"):
        ml_predict.predict("SELECT 1", model_dir=tmp_path)


def test_broken_model_file_raises(tmp_path):
    (tmp_path / "sql_only.joblib").write_bytes(b"not a joblib file")
    with pytest.raises(ModelUnavailableError, match="could not load"):
        ml_predict.predict("SELECT 1", model_dir=tmp_path)


def test_status_reports_the_reason(tmp_path):
    out = ml_predict.status(model_dir=tmp_path)
    assert set(out) == {"sql_only", "sql_and_message"}
    assert all("not found" in v for v in out.values())


def test_empty_sql_is_rejected():
    with pytest.raises(ValueError, match="non-empty"):
        ml_predict.predict("   ")


@needs_models
def test_metadata_lists_the_six_classes():
    meta = json.loads((MODEL_DIR / "metadata.json").read_text(encoding="utf-8"))
    assert set(meta["labels"]) == KNOWN_CATEGORIES


@needs_models
def test_sql_and_message_model_is_used_when_a_message_is_given():
    out = ml_predict.predict("SELECT * FROM unknown_table", 'relation "unknown_table" does not exist')
    assert out["model"] == "sql_and_message"
    assert out["category"] == "INVALID_TABLE"


@needs_models
def test_sql_only_model_is_used_without_a_message():
    out = ml_predict.predict("SELECT name, COUNT(*) FROM employees")
    assert out["model"] == "sql_only"
    assert out["category"] in KNOWN_CATEGORIES


@needs_models
def test_type_mismatch_message_predicts_data_type_error():
    out = ml_predict.predict(
        "SELECT * FROM trip t1 JOIN weather t2 ON t1.zip_code = t2.mean_temperature_f",
        "operator does not exist: character varying = double precision",
    )
    assert out["category"] == "DATA_TYPE_ERROR"


@needs_models
def test_probabilities_are_valid():
    out = ml_predict.predict("SELEC name FROM employees", 'syntax error at or near "SELEC"')
    probs = out["probabilities"]
    assert set(probs) == KNOWN_CATEGORIES
    assert sum(probs.values()) == pytest.approx(1.0, abs=1e-6)
    assert out["confidence"] == pytest.approx(max(probs.values()))
