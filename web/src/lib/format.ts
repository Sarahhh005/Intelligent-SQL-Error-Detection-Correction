import type { ReportStatus, Severity } from "@/lib/types";

/** Mirrors CATEGORY_LABELS in src/sql_agent/agent.py. */
export const CATEGORY_LABELS: Record<string, string> = {
  SYNTAX_ERROR: "Syntax",
  INVALID_TABLE: "Table",
  INVALID_COLUMN: "Column",
  JOIN_ERROR: "JOIN",
  GROUP_BY_ERROR: "Aggregation",
  DATA_TYPE_ERROR: "Data Type",
  CONSTRAINT_VIOLATION: "Constraint",
  LOGICAL_SUSPECTED: "Logical",
  EXECUTION_ERROR: "Runtime",
};

export function categoryLabel(category: string | null | undefined): string {
  if (!category) return "None";
  return CATEGORY_LABELS[category] ?? category.replace(/_/g, " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase());
}

export type BadgeTone = "success" | "success-outline" | "warning" | "caution" | "danger" | "neutral";

export const STATUS_META: Record<ReportStatus, { label: string; tone: BadgeTone; description: string }> = {
  fixed_verified: {
    label: "Fixed & verified",
    tone: "success",
    description: "A correction was found and passed validation.",
  },
  fixed_unverified: {
    label: "Fixed (unverified)",
    tone: "warning",
    description: "A correction was proposed but could not be fully verified.",
  },
  unresolved: {
    label: "Unresolved",
    tone: "caution",
    description: "Errors were found but no reliable correction was produced.",
  },
  needs_clarification: {
    label: "Needs clarification",
    tone: "caution",
    description: "The agent needs more information to decide.",
  },
  rejected: {
    label: "Rejected",
    tone: "danger",
    description: "The query was refused (for example, it modifies data).",
  },
  no_errors_detected: {
    label: "No errors",
    tone: "success-outline",
    description: "No problems were found in this query.",
  },
};

export const REPORT_STATUSES = Object.keys(STATUS_META) as ReportStatus[];

export function statusMeta(status: string) {
  return (
    STATUS_META[status as ReportStatus] ?? {
      label: status.replace(/_/g, " "),
      tone: "neutral" as BadgeTone,
      description: "",
    }
  );
}

export const SEVERITY_META: Record<Severity, { label: string; tone: BadgeTone }> = {
  high: { label: "High", tone: "danger" },
  medium: { label: "Medium", tone: "warning" },
  low: { label: "Low", tone: "neutral" },
};

export const DETECTION_METHOD_LABELS: Record<string, string> = {
  sqlglot_parser: "SQL parser",
  schema_inspector: "Schema inspector",
  ast_rules: "AST rules",
  db_execution: "Database execution",
  db_error_message: "Database error message",
  expected_result: "Expected result check",
  rule_engine: "Rule engine",
  ml_classifier: "ML classifier",
};

export function detectionMethodLabel(method: string): string {
  return DETECTION_METHOD_LABELS[method] ?? method.replace(/_/g, " ");
}

/** Rates from the API are fractions (0..1). Values above 1 are treated as already-percentages. */
export function formatPercent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "-";
  const pct = value > 1 ? value : value * 100;
  return `${pct.toFixed(digits)}%`;
}

export function formatNumber(value: number): string {
  return new Intl.NumberFormat().format(value);
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "-";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "-";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleDateString(undefined, { dateStyle: "medium" });
}

export function formatShortDate(value: string): string {
  // trend dates are plain YYYY-MM-DD; parse as local date to avoid a timezone shift
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  const d = m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export function truncate(text: string, max: number): string {
  const oneLine = text.replace(/\s+/g, " ").trim();
  return oneLine.length > max ? `${oneLine.slice(0, max - 1)}…` : oneLine;
}
