"""Gold data-quality checks, run on the fact table before it is loaded into PostgreSQL.

Each rule counts the rows that break it. The Gold job stops (and nothing is loaded)
when any rule has violations, so PostgreSQL and Grafana never show bad Gold data.

Rules
- event_id_not_null, event_id_unique      one fact row per event
- date_key_not_null, date_key_matches_ts  every row has a day, and it is the event's day
- has_error_not_null
- category_when_error                     a failed query always has an error category
- no_category_without_error               a successful query has none
- fixed_only_if_error                     only failed queries can be "fixed"
- seconds_to_fix_non_negative             a fix never comes before its error
- fix_details_only_if_fixed               fix_method/seconds_to_fix only on fixed rows
- category_in_dimension                   category_code exists in dim_error_category
- no_feedback_rows                        feedback events are joined, not counted as queries
- user_hash_not_raw                       user_hash is a 16-char hex digest, never a raw id
"""
from __future__ import annotations

# Must match the rows inserted into dim_error_category in sql/gold/star_schema.sql.
KNOWN_CATEGORIES = (
    "SYNTAX_ERROR", "INVALID_TABLE", "INVALID_COLUMN", "JOIN_ERROR", "GROUP_BY_ERROR",
    "DATA_TYPE_ERROR", "CONSTRAINT_VIOLATION", "LOGICAL_SUSPECTED", "EXECUTION_ERROR",
)


def rule_expressions():
    """{rule name: Spark boolean Column that is True for a violating row}."""
    from pyspark.sql import functions as F

    cat = F.col("category_code")
    return {
        "event_id_not_null": F.col("event_id").isNull(),
        "date_key_not_null": F.col("date_key").isNull(),
        "date_key_matches_ts": F.col("date_key")
        != F.date_format("event_ts", "yyyyMMdd").cast("int"),
        "has_error_not_null": F.col("has_error").isNull(),
        "category_when_error": F.col("has_error") & cat.isNull(),
        "no_category_without_error": ~F.col("has_error") & cat.isNotNull(),
        "fixed_only_if_error": F.col("fixed_in_session") & ~F.col("has_error"),
        "seconds_to_fix_non_negative": F.col("seconds_to_fix") < 0,
        "fix_details_only_if_fixed": ~F.col("fixed_in_session")
        & (F.col("fix_method").isNotNull() | F.col("seconds_to_fix").isNotNull()),
        "category_in_dimension": cat.isNotNull() & ~cat.isin(*KNOWN_CATEGORIES),
        "no_feedback_rows": F.coalesce(F.col("event_type"), F.lit("")) == "feedback",
        "user_hash_not_raw": F.col("user_hash").isNotNull()
        & ~F.col("user_hash").rlike("^[0-9a-f]{16}$"),
    }


def check_fact(fact) -> dict:
    """Return {"ok": bool, "rows": n, "violations": {rule: count}} for a fact DataFrame."""
    from pyspark.sql import functions as F

    rules = rule_expressions()
    aggs = [F.sum(F.coalesce(expr, F.lit(False)).cast("int")).alias(name) for name, expr in rules.items()]
    aggs.append(F.count("*").alias("_rows"))
    aggs.append((F.count("*") - F.countDistinct("event_id")).alias("event_id_unique"))
    row = fact.agg(*aggs).first().asDict()
    rows = int(row.pop("_rows") or 0)
    violations = {k: int(v or 0) for k, v in row.items()}
    return {"ok": all(v == 0 for v in violations.values()), "rows": rows, "violations": violations}
