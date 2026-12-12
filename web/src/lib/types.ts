/**
 * Friendly aliases over the generated OpenAPI types (src/lib/api-types.ts).
 * Regenerate with `npm run gen:api` after the backend's openapi.json changes.
 */
import type { components } from "@/lib/api-types";

type Schemas = components["schemas"];

/** Make the listed keys required (and non-undefined). */
type WithRequired<T, K extends keyof T> = Omit<T, K> & { [P in K]-?: Exclude<T[P], undefined> };

// ---------------------------------------------------------------- agent
export type DetectedError = Schemas["DetectedError"];
export type ErrorCategory = DetectedError["category"];
export type Severity = DetectedError["severity"];
export type DetectionMethod = DetectedError["detection_method"];
export type Correction = Schemas["Correction"];
export type ValidationResult = Schemas["ValidationResult"];
export type MLPrediction = Schemas["MLPrediction"];

/**
 * FinalReport exactly as the OpenAPI schema describes it. Pydantic `default_factory`
 * fields (errors, corrections, ...) come out optional there, although the API always sends them.
 */
export type ApiFinalReport = Schemas["FinalReport"];

/** FinalReport after `normalizeReport()` (src/lib/api.ts): list/dict fields always present. */
export type FinalReport = WithRequired<
  ApiFinalReport,
  "errors" | "corrections" | "validation" | "ml_predictions" | "confidence_breakdown"
>;
export type ReportStatus = FinalReport["status"];

/** `database` has a server default, so it is optional for callers. */
export type AnalyzeRequest = Omit<Schemas["AnalyzeRequest"], "database"> & { database?: string };
export type HealthResponse = Schemas["HealthResponse"];

// ---------------------------------------------------------------- auth
export type RegisterRequest = Schemas["RegisterRequest"];
export type LoginRequest = Schemas["LoginRequest"];
export type UserOut = Schemas["UserOut"];
export type TokenResponse = Schemas["TokenResponse"];

// ---------------------------------------------------------------- reports / history
export type ReportSummary = Schemas["ReportSummary"];
export type ReportPage = Schemas["ReportPage"];
export type ApiReportDetail = Schemas["ReportDetail"];
export type ReportDetail = Omit<ApiReportDetail, "report"> & { report: FinalReport };

// ---------------------------------------------------------------- schemas
export type SchemaCreate = Schemas["SchemaCreate"];
export type SchemaOut = Schemas["SchemaOut"];
export type SchemaDetail = Schemas["SchemaDetail"];

// ---------------------------------------------------------------- stats
export type CategoryCount = Schemas["CategoryCount"];
export type DailyPoint = Schemas["DailyPoint"];
export type Stats = Schemas["Stats"];
export type OverviewStats = Schemas["OverviewStats"];
