"""The agent's use of the trained ML classifier (agent.classify_postgres_error).

Order: SQLSTATE / message rules -> trained model (only without a SQLSTATE, only when
confident) -> regex fallback. A missing model is reported in ml_status, never hidden.
"""
from unittest.mock import patch

import pytest

from sql_agent import agent
from sql_agent.agent import MLPrediction, classify, classify_postgres_error, report
from sql_agent.ml.predict import ModelUnavailableError


def _pred(category, confidence, model="sql_and_message"):
    return {"category": category, "confidence": confidence, "model": model,
            "probabilities": {category: confidence}}


def test_known_sqlstate_uses_rule_engine_and_model_agrees():
    with patch("sql_agent.ml.predict.predict", return_value=_pred("INVALID_COLUMN", 0.97)):
        error, ml = classify_postgres_error(
            sql="SELECT salaryy FROM employees;",
            message='column "salaryy" does not exist',
            sqlstate="42703", with_ml=True,
        )
    assert error.category == "INVALID_COLUMN"
    assert error.detection_method == "rule_engine"
    assert error.model_confidence is None
    assert ml.status == "agreed" and ml.category == "INVALID_COLUMN"


def test_rule_engine_wins_when_the_model_disagrees():
    with patch("sql_agent.ml.predict.predict", return_value=_pred("JOIN_ERROR", 0.99)):
        error, ml = classify_postgres_error(
            sql="SELECT * FROM nope", message='relation "nope" does not exist',
            sqlstate="42P01", with_ml=True,
        )
    assert error.category == "INVALID_TABLE"
    assert ml.status == "disagreed" and ml.category == "JOIN_ERROR"


def test_model_decides_when_rules_have_no_label_and_no_sqlstate():
    with patch("sql_agent.ml.predict.predict", return_value=_pred("JOIN_ERROR", 0.91)) as p:
        error, ml = classify_postgres_error(
            sql="SELECT orders.id FROM customers;",
            message='missing FROM-clause entry for table "orders"',
            sqlstate=None, with_ml=True,
        )
    p.assert_called_once_with("SELECT orders.id FROM customers;",
                              'missing FROM-clause entry for table "orders"')
    assert error.category == "JOIN_ERROR"
    assert error.detection_method == "ml_classifier"
    assert error.model_confidence == 0.91
    assert ml.status == "used"


def test_low_confidence_prediction_falls_back_to_regex():
    with patch("sql_agent.ml.predict.predict", return_value=_pred("JOIN_ERROR", 0.30)):
        error, ml = classify_postgres_error(
            sql="SELECT 1;", message="something unexpected happened",
            sqlstate=None, with_ml=True,
        )
    assert error.detection_method != "ml_classifier"
    assert error.category == "EXECUTION_ERROR"
    assert ml.status == "below_threshold" and ml.confidence == 0.30


def test_category_outside_the_model_comes_from_regex_even_without_sqlstate():
    with patch("sql_agent.ml.predict.predict", return_value=_pred("INVALID_TABLE", 0.99)):
        error, ml = classify_postgres_error(
            sql="INSERT INTO employees (id) VALUES (1);",
            message='duplicate key value violates unique constraint "employees_pkey"',
            sqlstate=None, with_ml=True,
        )
    assert error.category == "CONSTRAINT_VIOLATION"
    assert ml.status == "not_applicable"


def test_unknown_sqlstate_is_not_decided_by_the_model():
    with patch("sql_agent.ml.predict.predict", return_value=_pred("SYNTAX_ERROR", 0.99)):
        error, ml = classify_postgres_error(
            sql="INSERT INTO employees (id) VALUES (1);",
            message='duplicate key value violates unique constraint "employees_pkey"',
            sqlstate="23505", with_ml=True,
        )
    assert error.category == "CONSTRAINT_VIOLATION"
    assert ml.status == "not_applicable"


def test_missing_model_is_reported_not_hidden():
    with patch("sql_agent.ml.predict.predict",
               side_effect=ModelUnavailableError("model file not found: x/sql_and_message.joblib")):
        error, ml = classify_postgres_error(
            sql="SELECT 1;", message="something unexpected happened",
            sqlstate=None, with_ml=True,
        )
    assert error.category == "EXECUTION_ERROR"
    assert ml.status == "unavailable"
    assert "not found" in ml.detail


def test_prediction_failure_is_reported():
    with patch("sql_agent.ml.predict.predict",
               side_effect=ModelUnavailableError("sql_only prediction failed: KeyError: 'x'")):
        _, ml = classify_postgres_error(sql="SELECT 1;", message="boom", with_ml=True)
    assert ml.status == "failed"


def test_unexpected_exception_is_reported_as_failed():
    with patch("sql_agent.ml.predict.predict", side_effect=RuntimeError("bad")):
        _, ml = classify_postgres_error(sql="SELECT 1;", message="boom", with_ml=True)
    assert ml.status == "failed" and "RuntimeError" in ml.detail


def test_ml_can_be_disabled(monkeypatch):
    monkeypatch.setattr(agent, "ML_ENABLED", False)
    with patch("sql_agent.ml.predict.predict") as p:
        _, ml = classify_postgres_error(sql="SELECT 1;", message="boom", with_ml=True)
    p.assert_not_called()
    assert ml.status == "disabled"


def test_type_mismatch_is_a_data_type_error_not_a_join_error():
    with patch("sql_agent.ml.predict.predict", return_value=_pred("JOIN_ERROR", 0.8)):
        error = classify_postgres_error(
            sql="SELECT * FROM trip t1 JOIN weather t2 ON t1.zip_code = t2.mean_temperature_f",
            message="operator does not exist: character varying = double precision",
            sqlstate="42883",
        )
    assert error.category == "DATA_TYPE_ERROR"
    assert error.detection_method == "rule_engine"


def test_invalid_input_for_type_is_a_data_type_error():
    error = classify_postgres_error(
        sql="SELECT * FROM employees WHERE salary > 'high'",
        message='invalid input syntax for type numeric: "high"',
        sqlstate="22P02",
    )
    assert error.category == "DATA_TYPE_ERROR"


def test_sqlite_error_does_not_use_the_model():
    state = {
        "original_sql": "SELECT * FROM unknown_table;",
        "errors": [], "db_error_message": None, "db_engine": None, "schema": {},
        "db_result": {"ok": False, "error": "no such table: unknown_table",
                      "sqlstate": None, "database": "sqlite"},
    }
    with patch("sql_agent.ml.predict.predict") as p:
        result = classify(state)
    p.assert_not_called()
    assert result["errors"][0].category == "INVALID_TABLE"
    assert result["errors"][0].detection_method == "db_execution"
    assert result["ml_predictions"] == []


def test_postgres_error_carries_the_ml_status_into_the_report():
    state = {
        "request_id": "r1",
        "original_sql": "SELECT orders.id FROM customers;",
        "errors": [], "db_error_message": None, "db_engine": None, "schema": {},
        "db_result": {"ok": False, "error": 'missing FROM-clause entry for table "orders"',
                      "sqlstate": None, "database": "postgresql"},
    }
    with patch("sql_agent.ml.predict.predict", return_value=_pred("JOIN_ERROR", 0.9)):
        state.update(classify(state))
    with patch("sql_agent.agent.write_audit"):
        final = report(state)["final_report"]
    assert final.ml_status == "used"
    assert final.ml_predictions[0].category == "JOIN_ERROR"
    assert final.errors[0].detection_method == "ml_classifier"


def test_report_without_database_error_says_not_run():
    with patch("sql_agent.agent.write_audit"):
        final = report({"request_id": "r2", "original_sql": "SELECT 1"})["final_report"]
    assert final.ml_status == "not_run" and final.ml_predictions == []


@pytest.mark.skipif(not all((agent.PROJECT_ROOT / "models" / "error_classifier" / f).is_file()
                            for f in ("sql_only.joblib", "sql_and_message.joblib")),
                    reason="trained models are not present")
def test_real_model_end_to_end_without_mocks():
    error, ml = classify_postgres_error(
        sql="SELECT name FROM employes",
        message='relation "employes" does not exist',
        sqlstate="42P01", with_ml=True,
    )
    assert error.category == "INVALID_TABLE"
    assert isinstance(ml, MLPrediction)
    assert ml.status in ("agreed", "disagreed")
    assert ml.model == "sql_and_message"
