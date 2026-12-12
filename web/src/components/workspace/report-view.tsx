"use client";

import { useState } from "react";
import {
  ArrowDownToLine,
  BadgeCheck,
  Bot,
  Check,
  ChevronDown,
  CircleDashed,
  Loader2,
  MessageCircleQuestion,
  Sparkles,
  Wrench,
  X,
} from "lucide-react";

import { MarkdownLite } from "@/components/markdown-lite";
import { SqlDiffEditor } from "@/components/monaco";
import { SeverityBadge, StatusBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { categoryLabel, detectionMethodLabel, formatPercent, statusMeta } from "@/lib/format";
import type { DetectedError, FinalReport, ValidationResult } from "@/lib/types";
import { cn } from "@/lib/utils";

const CHECK_LABELS: Record<string, string> = {
  parse: "Parses",
  schema: "Matches schema",
  execution: "Executes",
  expected_result: "Expected result",
};

function ConfidenceMeter({ value }: { value: number | null | undefined }) {
  if (value === null || value === undefined) return null;
  const pct = Math.max(0, Math.min(100, value > 1 ? value : value * 100));
  const color = pct >= 75 ? "bg-emerald-500" : pct >= 50 ? "bg-amber-500" : "bg-orange-500";
  return (
    <div className="min-w-40">
      <div className="text-muted-foreground mb-1 flex items-center justify-between text-xs">
        <span>Confidence</span>
        <span className="text-foreground font-medium tabular-nums">{formatPercent(value, 0)}</span>
      </div>
      <div className="bg-muted h-2 overflow-hidden rounded-full" role="meter" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
        <div className={cn("h-full rounded-full transition-all", color)} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

function ErrorCard({ error, index, onFocus }: { error: DetectedError; index: number; onFocus?: () => void }) {
  return (
    <div className="bg-card rounded-lg border p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="bg-muted text-muted-foreground flex size-6 items-center justify-center rounded-full text-xs font-semibold">
          {index + 1}
        </span>
        <span className="font-medium">{categoryLabel(error.category)}</span>
        <SeverityBadge severity={error.severity} />
        {error.location && (
          <button
            type="button"
            onClick={onFocus}
            className="bg-muted hover:bg-accent rounded px-1.5 py-0.5 font-mono text-xs"
            title="Show in editor"
          >
            {error.location}
          </button>
        )}
      </div>
      <p className="mt-2 text-sm">{error.description}</p>
      {error.suggestion && (
        <div className="bg-primary/5 border-primary/20 mt-3 flex gap-2 rounded-md border px-3 py-2 text-sm">
          <Sparkles className="text-primary mt-0.5 size-4 shrink-0" />
          <span>{error.suggestion}</span>
        </div>
      )}
      <div className="text-muted-foreground mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
        <span>
          Detected by <span className="text-foreground">{detectionMethodLabel(error.detection_method)}</span>
        </span>
        {error.model_confidence !== null && error.model_confidence !== undefined && (
          <span>Model confidence {formatPercent(error.model_confidence, 0)}</span>
        )}
      </div>
    </div>
  );
}

function ValidationRow({ check }: { check: ValidationResult }) {
  const icon =
    check.passed === true ? (
      <Check className="size-4 text-emerald-600 dark:text-emerald-400" />
    ) : check.passed === false ? (
      <X className="size-4 text-red-600 dark:text-red-400" />
    ) : (
      <CircleDashed className="text-muted-foreground size-4" />
    );
  return (
    <li className="flex items-start gap-3 py-2">
      <span className="mt-0.5">{icon}</span>
      <div className="min-w-0">
        <p className="text-sm font-medium">{CHECK_LABELS[check.check] ?? check.check}</p>
        <p className="text-muted-foreground text-xs break-words">{check.detail}</p>
      </div>
      <span className="text-muted-foreground ml-auto text-xs whitespace-nowrap">
        {check.passed === true ? "Passed" : check.passed === false ? "Failed" : "Skipped"}
      </span>
    </li>
  );
}

/** Fit the diff to its content (20px per line), within sensible bounds. */
function diffHeight(a: string, b: string): number {
  const lines = Math.max(a.split("\n").length, b.split("\n").length);
  return Math.min(480, Math.max(140, lines * 20 + 40));
}

export interface ReportViewProps {
  report: FinalReport;
  approving: boolean;
  onApprove: () => void;
  onUseFix: (sql: string) => void;
  onFocusError: (index: number) => void;
  /** False when the analyzed text no longer matches the editor (markers were cleared). */
  editorInSync: boolean;
}

export function ReportView({ report, approving, onApprove, onUseFix, onFocusError, editorInSync }: ReportViewProps) {
  const [detailsOpen, setDetailsOpen] = useState(false);
  const correction = report.corrections[0];
  const meta = statusMeta(report.status);
  const canApprove = report.approval_required && !report.approved;
  const breakdown = Object.entries(report.confidence_breakdown ?? {});

  return (
    <div className="space-y-4">
      {/* status header */}
      <Card className="gap-0 py-5">
        <CardContent className="flex flex-col gap-4 md:flex-row md:items-center">
          <div className="min-w-0 flex-1 space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge status={report.status} className="text-sm" />
              {report.approved && (
                <Badge variant="outline" className="gap-1 border-emerald-600/50 text-emerald-700 dark:text-emerald-300">
                  <BadgeCheck className="size-3.5" /> Fix approved
                </Badge>
              )}
              {report.errors.length > 0 && (
                <span className="text-muted-foreground text-sm">
                  {report.errors.length} issue{report.errors.length === 1 ? "" : "s"} found
                </span>
              )}
            </div>
            <p className="text-base font-medium">{report.summary || meta.description}</p>
            {!editorInSync && (
              <p className="text-muted-foreground text-xs">
                The query was edited after this analysis. Run Analyze again to refresh the highlights.
              </p>
            )}
          </div>
          <ConfidenceMeter value={report.confidence} />
        </CardContent>
      </Card>

      {report.clarification_question && (
        <Card className="border-orange-500/40 bg-orange-50/60 py-4 dark:bg-orange-950/20">
          <CardContent className="flex gap-3">
            <MessageCircleQuestion className="mt-0.5 size-5 shrink-0 text-orange-600" />
            <div>
              <p className="text-sm font-medium">The agent needs more information</p>
              <p className="text-sm">{report.clarification_question}</p>
            </div>
          </CardContent>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        {/* errors */}
        <Card>
          <CardHeader>
            <CardTitle>Detected errors</CardTitle>
            <CardDescription>
              {report.errors.length ? "Underlined in the editor. Hover the underline for details." : "Nothing to report."}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {report.errors.length === 0 ? (
              <div className="text-muted-foreground flex items-center gap-2 rounded-lg border border-dashed p-6 text-sm">
                <Check className="size-4 text-emerald-600" />
                No errors were detected in this query.
              </div>
            ) : (
              report.errors.map((err, i) => (
                <ErrorCard key={i} error={err} index={i} onFocus={() => onFocusError(i)} />
              ))
            )}
          </CardContent>
        </Card>

        {/* explanation */}
        <Card>
          <CardHeader>
            <CardTitle>Explanation</CardTitle>
            <CardDescription>
              {report.explanation_source ? (
                <span className="inline-flex items-center gap-1">
                  <Bot className="size-3.5" /> Source: {report.explanation_source}
                </span>
              ) : (
                "Why the query fails and how to think about it."
              )}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {report.explanation ? (
              <MarkdownLite text={report.explanation} />
            ) : (
              <p className="text-muted-foreground text-sm">No explanation was produced for this query.</p>
            )}
            {report.db_error_message && (
              <div className="mt-4">
                <p className="text-muted-foreground mb-1 text-xs font-medium tracking-wide uppercase">Database said</p>
                <pre className="bg-muted overflow-x-auto rounded-md p-3 font-mono text-xs whitespace-pre-wrap">
                  {report.db_error_message}
                </pre>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* correction */}
      {correction && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Wrench className="size-4" /> Proposed fix
            </CardTitle>
            <CardDescription>
              Original on the left, correction on the right.{" "}
              {correction.source === "llm" ? "Written by the language model." : "Produced by deterministic rules."}
            </CardDescription>
            <CardAction className="flex flex-wrap gap-2">
              <Button variant="outline" size="sm" onClick={() => onUseFix(correction.sql)}>
                <ArrowDownToLine className="size-4" /> Use fixed SQL
              </Button>
              {canApprove && (
                <Button size="sm" onClick={onApprove} disabled={approving}>
                  {approving ? <Loader2 className="size-4 animate-spin" /> : <BadgeCheck className="size-4" />}
                  Approve fix
                </Button>
              )}
              {report.approved && (
                <Badge className="h-8 gap-1 bg-emerald-600 px-3 text-white">
                  <BadgeCheck className="size-4" /> Approved
                </Badge>
              )}
            </CardAction>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="overflow-hidden rounded-md border">
              <SqlDiffEditor
                original={report.original_sql}
                modified={correction.sql}
                height={diffHeight(report.original_sql, correction.sql)}
              />
            </div>
            {correction.rationale && (
              <div className="bg-muted/50 rounded-md p-3 text-sm">
                <span className="font-medium">Why this fix: </span>
                {correction.rationale}
              </div>
            )}
            {report.approval_required && !report.approved && (
              <p className="text-muted-foreground text-xs">
                This fix needs your approval before it is recorded as accepted.
              </p>
            )}
          </CardContent>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        {/* validation */}
        <Card>
          <CardHeader>
            <CardTitle>Validation</CardTitle>
            <CardDescription>
              Checks run against the proposed fix
              {report.validation_status !== "not_run" && (
                <>
                  {" · "}
                  <span className="text-foreground">{report.validation_status.replace(/_/g, " ")}</span>
                </>
              )}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {report.validation.length ? (
              <ul className="divide-y">
                {report.validation.map((v, i) => (
                  <ValidationRow key={i} check={v} />
                ))}
              </ul>
            ) : (
              <p className="text-muted-foreground text-sm">No validation checks were run.</p>
            )}
          </CardContent>
        </Card>

        {/* details */}
        <Card>
          <CardHeader>
            <CardTitle>Details</CardTitle>
            <CardDescription>Machine-learning predictions and scoring.</CardDescription>
            <CardAction>
              <Button variant="ghost" size="sm" onClick={() => setDetailsOpen((v) => !v)} aria-expanded={detailsOpen}>
                {detailsOpen ? "Hide" : "Show"}
                <ChevronDown className={cn("size-4 transition-transform", detailsOpen && "rotate-180")} />
              </Button>
            </CardAction>
          </CardHeader>
          <CardContent>
            {!detailsOpen ? (
              <dl className="grid grid-cols-2 gap-3 text-sm">
                <div>
                  <dt className="text-muted-foreground text-xs">ML status</dt>
                  <dd className="font-medium">{report.ml_status.replace(/_/g, " ")}</dd>
                </div>
                <div>
                  <dt className="text-muted-foreground text-xs">Retries used</dt>
                  <dd className="font-medium tabular-nums">{report.retries_used}</dd>
                </div>
              </dl>
            ) : (
              <div className="space-y-4 text-sm">
                <dl className="grid grid-cols-2 gap-3">
                  <div>
                    <dt className="text-muted-foreground text-xs">ML status</dt>
                    <dd className="font-medium">{report.ml_status.replace(/_/g, " ")}</dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground text-xs">Retries used</dt>
                    <dd className="font-medium tabular-nums">{report.retries_used}</dd>
                  </div>
                  <div className="col-span-2">
                    <dt className="text-muted-foreground text-xs">Request ID</dt>
                    <dd className="font-mono text-xs break-all">{report.request_id}</dd>
                  </div>
                </dl>
                {report.ml_predictions.length > 0 ? (
                  <div>
                    <p className="text-muted-foreground mb-2 text-xs font-medium tracking-wide uppercase">ML predictions</p>
                    <ul className="space-y-2">
                      {report.ml_predictions.map((p, i) => (
                        <li key={i} className="rounded-md border p-2.5">
                          <div className="flex flex-wrap items-center gap-2">
                            <Badge variant="secondary">{p.status.replace(/_/g, " ")}</Badge>
                            {p.category && <span className="font-medium">{categoryLabel(p.category)}</span>}
                            {p.confidence !== null && p.confidence !== undefined && (
                              <span className="text-muted-foreground text-xs">{formatPercent(p.confidence, 0)}</span>
                            )}
                            {p.model && <span className="text-muted-foreground ml-auto font-mono text-xs">{p.model}</span>}
                          </div>
                          {p.detail && <p className="text-muted-foreground mt-1 text-xs">{p.detail}</p>}
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : (
                  <p className="text-muted-foreground text-xs">No ML predictions for this query.</p>
                )}
                {breakdown.length > 0 && (
                  <div>
                    <p className="text-muted-foreground mb-2 text-xs font-medium tracking-wide uppercase">
                      Confidence breakdown
                    </p>
                    <ul className="space-y-1">
                      {breakdown.map(([k, v]) => (
                        <li key={k} className="flex justify-between text-xs">
                          <span>{k.replace(/_/g, " ")}</span>
                          <span className="font-medium tabular-nums">{typeof v === "number" ? v.toFixed(2) : String(v)}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
