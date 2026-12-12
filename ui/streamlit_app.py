
"""Streamlit interface for the SQL error agent.

Run from the project root:
    streamlit run ui/streamlit_app.py
"""

import json
import os
import sys
import uuid
from pathlib import Path

import streamlit as st

# Hosted runs (Streamlit Community Cloud) install requirements.txt but not this
# package: find it in src/ next to ui/.
SRC = Path(__file__).resolve().parents[1] / "src"
if SRC.is_dir() and str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from sql_agent import agent  # noqa: E402


# ==========================================================
# PAGE CONFIGURATION
# ==========================================================

st.set_page_config(
    page_title="SQL Error Detection & Correction",
    layout="wide",
)


# ==========================================================
# EXAMPLES
# ==========================================================

EXAMPLES = {
    "PDF example: GROUP BY error": (
        "SELECT name, salary FROM employees WHERE department_id = 10 GROUP BY name",
        'column "salary" must appear in the GROUP BY clause or be used in an aggregate function',
    ),
    "PDF example: column typo": (
        "SELECT salaryy FROM employees",
        'column "salaryy" does not exist',
    ),
    "Typo in column": (
        "SELECT nme FROM customers WHERE city = 'Cairo'",
        "",
    ),
    "Typo in table": (
        "SELECT name FROM custumers",
        "",
    ),
    "Wrong FK column": (
        "SELECT cust_id FROM orders",
        "",
    ),
    "Syntax error": (
        "SELECT name FROM customers WHERE",
        "",
    ),
    "JOIN without ON": (
        "SELECT c.name, o.total_amount FROM customers c JOIN orders o",
        "",
    ),
    "Empty result": (
        "SELECT name FROM customers WHERE city = 'Luxor'",
        "",
    ),
    "Valid query": (
        "SELECT id, name FROM customers WHERE city = 'Cairo'",
        "",
    ),
    "Destructive statement": (
        "DROP TABLE customers",
        "",
    ),
}


# ==========================================================
# STATUS STYLES
# ==========================================================

STATUS_STYLE = {
    "fixed_verified": ("Fixed and verified", "success"),
    "no_errors_detected": ("No errors detected", "success"),
    "fixed_unverified": ("Fixed, not verified", "warning"),
    "needs_clarification": ("Needs clarification", "info"),
    "unresolved": ("Unresolved", "error"),
    "rejected": ("Rejected", "error"),
}


# ==========================================================
# SESSION STATE
# ==========================================================

PLACEHOLDER_QUERY = next(iter(EXAMPLES.values()))[0]

st.session_state.setdefault("example_choice", "Choose an example")
st.session_state.setdefault("sql", PLACEHOLDER_QUERY)
st.session_state.setdefault("dbmsg", "")
st.session_state.setdefault("behavior", "")
st.session_state.setdefault("expected", "")
st.session_state.setdefault("ddl", agent.SCHEMA_DDL)
st.session_state.setdefault("report", None)
# Identifies this browser session in the events sent to Kafka (AGENT_PUBLISH_EVENTS=1).
st.session_state.setdefault("session_id", f"ui-{uuid.uuid4()}")
USER_ID = os.getenv("AGENT_USER_ID", "streamlit_user")

# ML classifier playground state
st.session_state.setdefault("ml_prediction", None)
st.session_state.setdefault("ml_error_message", None)


# ==========================================================
# HELPER FUNCTIONS
# ==========================================================

def load_example():
    """Load the selected SQL example."""
    choice = st.session_state.example_choice

    if choice in EXAMPLES:
        st.session_state.sql, st.session_state.dbmsg = EXAMPLES[choice]


def parse_expected(text):
    """Parse expected rows from JSON."""
    if not text.strip():
        return None

    data = json.loads(text)

    if not isinstance(data, list) or not all(
        isinstance(row, list) for row in data
    ):
        raise ValueError(
            'expected a JSON list of lists, for example [["Ahmed"], ["Sara"]]'
        )

    return [tuple(row) for row in data]


# ==========================================================
# REPORT RENDERING
# ==========================================================

def render_report(rep):
    """Display the SQL agent analysis report."""

    label, kind = STATUS_STYLE.get(
        rep.status,
        (rep.status, "info"),
    )

    getattr(st, kind)(label)

    st.write(rep.summary)

    if (
        rep.errors
        and rep.explanation_source == "template"
        and os.getenv("GROQ_API_KEY")
    ):
        st.warning(
            "The LLM was not used for this explanation. Reason: "
            f"{agent.LAST_LLM_ERROR or 'no valid response'}"
        )

    if rep.errors:
        first = rep.errors[0]

        st.markdown(
            f"Category: **{agent.CATEGORY_LABELS.get(first.category, first.category)}**"
            f"  |  Severity: **{first.severity.capitalize()}**"
        )

    # ---------- Main Metrics ----------

    c1, c2, c3 = st.columns(3)

    c1.metric("Validation", rep.validation_status)

    c2.metric(
        "Confidence",
        "n/a" if rep.confidence is None else f"{rep.confidence:.2f}",
    )

    c3.metric("Retries used", rep.retries_used)

    if rep.confidence is not None:
        st.progress(
            min(max(rep.confidence, 0.0), 1.0),
            text="Confidence, computed from evidence",
        )

    if rep.clarification_question:
        st.info(rep.clarification_question)

    # ---------- Detected Errors ----------

    if rep.errors:
        st.subheader("Detected errors")

        st.dataframe(
            [
                {
                    "Category": agent.CATEGORY_LABELS.get(
                        error.category,
                        error.category,
                    ),
                    "Location": error.location,
                    "Severity": error.severity,
                    "Method": error.detection_method,
                    "Model Confidence": (
                        f"{error.model_confidence:.2%}"
                        if error.model_confidence is not None
                        else "N/A"
                    ),
                    "Description": error.description,
                    "Suggestion": error.suggestion,
                }
                for error in rep.errors
            ],
            hide_index=True,
            use_container_width=True,
        )

    # ---------- ML classifier status ----------

    if rep.ml_predictions:
        ml = rep.ml_predictions[-1]
        detail = (
            f"{ml.category} ({ml.confidence:.0%}, {ml.model})"
            if ml.category else (ml.detail or "")
        )
        st.caption(f"ML classifier: {ml.status} - {detail}")

    # ---------- Explanation ----------

    if rep.explanation:
        st.subheader("Explanation")

        st.markdown(rep.explanation)

        if rep.explanation_source == "llm":
            st.caption(
                f"Written by the LLM ({agent.MODEL_BY_TASK['explainer']})."
            )
        else:
            st.caption(
                "Built-in template. No LLM response was used."
            )

    # ---------- Suggested Corrections ----------

    if rep.corrections:
        st.subheader("Suggested correction")

        for correction in rep.corrections:
            st.code(
                correction.sql,
                language="sql",
            )

            st.caption(
                f"Source: {correction.source}. "
                f"{correction.rationale}"
            )

    # ---------- Validation Checks ----------

    if rep.validation:
        st.subheader("Validation checks")

        st.dataframe(
            [
                {
                    "Check": validation.check,
                    "Passed": (
                        "not run"
                        if validation.passed is None
                        else validation.passed
                    ),
                    "Detail": validation.detail,
                }
                for validation in rep.validation
            ],
            hide_index=True,
            use_container_width=True,
        )

    # ---------- Approval ----------

    if rep.corrections and not rep.approval_required:
        st.info(
            "This correction did not pass validation, so it cannot be approved."
        )

    if rep.corrections and rep.approval_required:

        if rep.approved:
            st.success(
                "Correction approved and recorded in the audit log."
            )

        else:
            st.warning(
                "Corrections are never applied automatically. "
                "Review them, then approve."
            )

            if st.button("Approve correction", key="approve"):
                st.session_state.report = agent.approve_correction(
                    rep,
                    user_id=USER_ID,
                    session_id=st.session_state.session_id,
                )
                st.rerun()

    # ---------- Additional Information ----------

    with st.expander("Confidence breakdown"):
        st.json(rep.confidence_breakdown or {})

    with st.expander("Raw report (JSON)"):
        st.code(
            rep.model_dump_json(indent=2),
            language="json",
        )


# ==========================================================
# SIDEBAR
# ==========================================================

with st.sidebar:

    st.header("Settings")

    llm_on = bool(os.getenv("GROQ_API_KEY"))

    st.write(
        "LLM:",
        "enabled" if llm_on else "off (rules only)",
    )

    st.write(
        "Explainer:",
        f"`{agent.MODEL_BY_TASK['explainer']}`",
    )

    st.write(
        "Fixer:",
        f"`{agent.MODEL_BY_TASK['fixer']}`",
    )

    st.write(
        "Database:",
        f"`{agent.DEMO_ENGINE.dialect.name}`",
    )

    st.caption(
        "Execution uses the demo database: customers, orders, employees."
    )

    if st.button("Test LLM connection"):
        ok, message = agent.test_llm_connection()

        (st.success if ok else st.error)(message)

    st.caption(
        "After changing .env, stop Streamlit and start it again."
    )


# ==========================================================
# MAIN PAGE TITLE
# ==========================================================

st.title("SQL Error Detection & Correction")


# ==========================================================
# ML CLASSIFIER PLAYGROUND
# ==========================================================

st.divider()

st.header("ML Classifier Playground")

st.caption(
    "Test the trained 6-class error classifier (TF-IDF + Logistic Regression) directly. "
    "With an error message the sql_and_message model is used; without one, sql_only."
)

with st.container(border=True):

    ml_sql = st.text_area(
        "SQL Query",
        value="SELECT name FROM custumers",
        height=100,
        key="ml_sql",
    )

    ml_error = st.text_area(
        "PostgreSQL Error Message (optional)",
        value='relation "custumers" does not exist',
        height=80,
        key="ml_error_input",
    )

    if st.button("Run ML Prediction", type="primary", key="run_ml"):
        if not ml_sql.strip():
            st.session_state["ml_error_message"] = "Enter a SQL query."
            st.session_state["ml_prediction"] = None
        else:
            try:
                from sql_agent.ml.predict import predict as ml_predict

                with st.spinner("Predicting..."):
                    st.session_state["ml_prediction"] = ml_predict(ml_sql, ml_error or None)
                st.session_state["ml_error_message"] = None
            except Exception as exc:  # ModelUnavailableError: show it, never hide it
                st.session_state["ml_error_message"] = f"{type(exc).__name__}: {exc}"
                st.session_state["ml_prediction"] = None

    prediction = st.session_state.get("ml_prediction")
    prediction_error = st.session_state.get("ml_error_message")

    if prediction_error:
        st.error(f"ML classifier unavailable: {prediction_error}")

    if prediction:
        c1, c2, c3 = st.columns(3)
        c1.metric("Error Category", prediction["category"])
        c2.metric("Model Confidence", f'{prediction["confidence"]:.2%}')
        c3.metric("Model", prediction["model"])

        st.subheader("Class Probabilities")
        probability_rows = [
            {"Class": label, "Probability": probability}
            for label, probability in sorted(
                prediction["probabilities"].items(), key=lambda item: item[1], reverse=True,
            )
        ]
        st.dataframe(probability_rows, hide_index=True, use_container_width=True)
        st.bar_chart({row["Class"]: row["Probability"] for row in probability_rows})


# ==========================================================
# MAIN SQL AGENT INPUT
# ==========================================================

with st.container(border=True):

    st.selectbox(
        "Load an example",
        ["Choose an example"] + list(EXAMPLES),
        key="example_choice",
        on_change=load_example,
    )

    left, right = st.columns([3, 2])

    with left:

        st.text_area(
            "SQL query",
            key="sql",
            height=110,
        )

        st.text_input(
            "Database error message (optional)",
            key="dbmsg",
            placeholder=(
                'for example: column "salary" must appear '
                "in the GROUP BY clause"
            ),
        )

    with right:

        st.text_input(
            "Expected behavior (optional)",
            key="behavior",
            placeholder=(
                "for example: customers living in Cairo"
            ),
        )

        st.text_area(
            "Expected rows (optional, JSON)",
            key="expected",
            height=110,
            placeholder='[["Ahmed"], ["Sara"]]',
        )

    with st.expander("Schema (DDL)"):

        st.text_area(
            "Schema",
            key="ddl",
            height=220,
            label_visibility="collapsed",
        )

    analyze_clicked = st.button(
        "Analyze",
        type="primary",
    )


# ==========================================================
# RUN SQL AGENT
# ==========================================================

if analyze_clicked:

    try:

        expected = parse_expected(
            st.session_state.expected
        )

    except (ValueError, json.JSONDecodeError) as exc:

        st.error(
            f"Expected rows are not valid: {exc}"
        )

        st.stop()

    with st.spinner("Running the agent..."):

        st.session_state.report = agent.analyze(
            st.session_state.sql,
            schema_ddl=st.session_state.ddl,
            expected_rows=expected,
            expected_behavior=(
                st.session_state.behavior or None
            ),
            db_error_message=(
                st.session_state.dbmsg or None
            ),
            user_id=USER_ID,
            session_id=st.session_state.session_id,
        )


# ==========================================================
# RESULTS
# ==========================================================

st.divider()

if st.session_state.report is None:

    st.info(
        "Pick an example or write a query, then press Analyze."
    )

else:

    render_report(
        st.session_state.report
    )


# ==========================================================
# AUDIT LOG
# ==========================================================

with st.expander("Audit log (latest entries)"):

    if os.path.exists(agent.AUDIT_LOG):

        with open(
            agent.AUDIT_LOG,
            encoding="utf-8",
        ) as audit_file:

            lines = audit_file.read().splitlines()[-10:]

        st.code(
            "\n".join(lines),
            language="json",
        )

    else:

        st.write("No entries yet.")
