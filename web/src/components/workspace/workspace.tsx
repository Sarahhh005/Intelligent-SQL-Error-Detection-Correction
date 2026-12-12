"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { Monaco } from "@monaco-editor/react";
import type { editor as MonacoEditor } from "monaco-editor";
import { toast } from "sonner";
import {
  ChevronDown,
  Database,
  Eraser,
  FileSearch,
  Loader2,
  PanelRightClose,
  PanelRightOpen,
  Play,
  Plus,
  SlidersHorizontal,
} from "lucide-react";

import { SqlEditor } from "@/components/monaco";
import { SchemaTables } from "@/components/schema-tables";
import { ReportView } from "@/components/workspace/report-view";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectSeparator,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { api, ApiError, errorMessage } from "@/lib/api";
import { DEMO_QUERY, DEMO_SCHEMA_TABLES } from "@/lib/demo-schema";
import { locateError, markerLevel, markerMessage } from "@/lib/markers";
import type { AnalyzeRequest, FinalReport, SchemaOut } from "@/lib/types";
import { cn } from "@/lib/utils";

const DEMO_KEY = "demo";
const MARKER_OWNER = "sql-agent";
const DRAFT_KEY = "sqlagent.draft";

function isMac(): boolean {
  return typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);
}

function parseExpectedRows(text: string): { rows?: unknown[][]; error?: string } {
  const t = text.trim();
  if (!t) return {};
  try {
    const data: unknown = JSON.parse(t);
    if (Array.isArray(data) && data.every((r) => Array.isArray(r))) return { rows: data as unknown[][] };
    return { error: "Expected rows must be a JSON array of arrays, e.g. [[1, \"Alice\"], [2, \"Bob\"]]." };
  } catch {
    return { error: "Expected rows is not valid JSON." };
  }
}

export function Workspace() {
  const router = useRouter();
  const params = useSearchParams();
  const reportParam = params.get("report");

  const [sql, setSql] = useState<string>(DEMO_QUERY);
  const [schemas, setSchemas] = useState<SchemaOut[] | null>(null);
  const [schemaKey, setSchemaKey] = useState<string>(DEMO_KEY);
  const [panelOpen, setPanelOpen] = useState(true);
  const [optionsOpen, setOptionsOpen] = useState(false);
  const [expectedBehavior, setExpectedBehavior] = useState("");
  const [dbErrorMessage, setDbErrorMessage] = useState("");
  const [expectedRowsText, setExpectedRowsText] = useState("");

  const [report, setReport] = useState<FinalReport | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [approving, setApproving] = useState(false);
  const [loadingReport, setLoadingReport] = useState(false);

  const editorRef = useRef<MonacoEditor.IStandaloneCodeEditor | null>(null);
  const monacoRef = useRef<Monaco | null>(null);
  const [editorReady, setEditorReady] = useState(false);

  // ---------------------------------------------------------------- draft persistence
  useEffect(() => {
    if (reportParam) return;
    try {
      const draft = window.localStorage.getItem(DRAFT_KEY);
      if (draft) setSql(draft);
    } catch {
      /* ignore */
    }
    // only on first mount
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const t = window.setTimeout(() => {
      try {
        window.localStorage.setItem(DRAFT_KEY, sql);
      } catch {
        /* ignore */
      }
    }, 400);
    return () => window.clearTimeout(t);
  }, [sql]);

  // ---------------------------------------------------------------- schemas
  useEffect(() => {
    let cancelled = false;
    api
      .listSchemas()
      .then((list) => !cancelled && setSchemas(list))
      .catch((err) => {
        if (!cancelled) {
          setSchemas([]);
          toast.error("Could not load your schemas", { description: errorMessage(err) });
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const selectedSchema = useMemo(
    () => (schemaKey === DEMO_KEY ? null : (schemas ?? []).find((s) => String(s.id) === schemaKey) ?? null),
    [schemaKey, schemas],
  );
  const selectedTables = schemaKey === DEMO_KEY ? DEMO_SCHEMA_TABLES : selectedSchema?.tables ?? null;
  const schemaMissing = schemaKey !== DEMO_KEY && schemas !== null && !selectedSchema;

  // ---------------------------------------------------------------- open an existing report
  useEffect(() => {
    if (!reportParam || report?.request_id === reportParam) return;
    let cancelled = false;
    setLoadingReport(true);
    api
      .getReport(reportParam)
      .then((detail) => {
        if (cancelled) return;
        setSql(detail.report.original_sql || detail.sql);
        setReport(detail.report);
        setSchemaKey(detail.schema_id ? String(detail.schema_id) : DEMO_KEY);
      })
      .catch((err) => {
        if (cancelled) return;
        toast.error("Could not open that report", { description: errorMessage(err) });
        router.replace("/");
      })
      .finally(() => !cancelled && setLoadingReport(false));
    return () => {
      cancelled = true;
    };
    // report is intentionally not a dependency: we only react to the URL changing
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reportParam, router]);

  // ---------------------------------------------------------------- editor markers
  // The agent trims the query it stores, so compare without surrounding whitespace.
  const editorInSync = !!report && report.original_sql.trim() === sql.trim();

  useEffect(() => {
    const editor = editorRef.current;
    const monaco = monacoRef.current;
    const model = editor?.getModel();
    if (!editorReady || !editor || !monaco || !model) return;

    if (!report || model.getValue() !== report.original_sql || report.errors.length === 0) {
      monaco.editor.setModelMarkers(model, MARKER_OWNER, []);
      return;
    }
    const text = model.getValue();
    const severityMap = {
      error: monaco.MarkerSeverity.Error,
      warning: monaco.MarkerSeverity.Warning,
      info: monaco.MarkerSeverity.Info,
    } as const;
    const markers = report.errors.map((err) => {
      const range = locateError(text, err.location);
      const start = model.getPositionAt(range.start);
      const end = model.getPositionAt(Math.max(range.end, range.start + 1));
      return {
        startLineNumber: start.lineNumber,
        startColumn: start.column,
        endLineNumber: end.lineNumber,
        endColumn: end.column,
        severity: severityMap[markerLevel(err.severity)],
        message: markerMessage(err),
        source: "SQL Agent",
      };
    });
    monaco.editor.setModelMarkers(model, MARKER_OWNER, markers);
  }, [report, sql, editorReady]);

  const handleEditorReady = useCallback((editor: MonacoEditor.IStandaloneCodeEditor, monaco: Monaco) => {
    editorRef.current = editor;
    monacoRef.current = monaco;
    setEditorReady(true);
  }, []);

  const focusError = useCallback(
    (index: number) => {
      const editor = editorRef.current;
      const model = editor?.getModel();
      const err = report?.errors[index];
      if (!editor || !model || !err) return;
      const range = locateError(model.getValue(), err.location);
      const s = model.getPositionAt(range.start);
      const e = model.getPositionAt(range.end);
      const sel = { startLineNumber: s.lineNumber, startColumn: s.column, endLineNumber: e.lineNumber, endColumn: e.column };
      editor.setSelection(sel);
      editor.revealRangeInCenter(sel);
      editor.focus();
      editor.getDomNode()?.scrollIntoView({ behavior: "smooth", block: "center" });
    },
    [report],
  );

  // ---------------------------------------------------------------- analyze
  const analyzingRef = useRef(false);
  const analyze = useCallback(async () => {
    if (analyzingRef.current) return;
    const text = sql.trim();
    if (!text) {
      toast.error("Write a query first.");
      return;
    }
    if (sql.length > 10000) {
      toast.error("The query is too long (10,000 characters max).");
      return;
    }
    const rows = parseExpectedRows(expectedRowsText);
    if (rows.error) {
      setOptionsOpen(true);
      toast.error(rows.error);
      return;
    }
    if (schemaMissing) {
      toast.error("The selected schema no longer exists. Pick another one.");
      return;
    }

    const body: AnalyzeRequest = { sql };
    if (schemaKey !== DEMO_KEY) body.schema_id = Number(schemaKey);
    if (expectedBehavior.trim()) body.expected_behavior = expectedBehavior.trim();
    if (dbErrorMessage.trim()) body.db_error_message = dbErrorMessage.trim();
    if (rows.rows) body.expected_rows = rows.rows;

    analyzingRef.current = true;
    setAnalyzing(true);
    try {
      const result = await api.analyze(body);
      setReport(result);
      router.replace(`/?report=${encodeURIComponent(result.request_id)}`, { scroll: false });
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) {
        toast.warning("Slow down a little", { description: err.message });
      } else {
        toast.error("Analysis failed", { description: errorMessage(err) });
      }
    } finally {
      analyzingRef.current = false;
      setAnalyzing(false);
    }
  }, [sql, schemaKey, expectedBehavior, dbErrorMessage, expectedRowsText, schemaMissing, router]);

  // Ctrl/Cmd+Enter anywhere on the page (inside the editor a Monaco action handles it)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Enter" || !(e.ctrlKey || e.metaKey)) return;
      const target = e.target as HTMLElement | null;
      if (target?.closest(".monaco-editor")) return;
      e.preventDefault();
      void analyze();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [analyze]);

  // ---------------------------------------------------------------- approve / use fix
  const approve = useCallback(async () => {
    if (!report) return;
    setApproving(true);
    try {
      const updated = await api.approveReport(report.request_id);
      setReport(updated);
      toast.success("Fix approved", { description: "The correction was recorded as accepted." });
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        toast.info("Nothing to approve", { description: err.message });
      } else {
        toast.error("Could not approve the fix", { description: errorMessage(err) });
      }
    } finally {
      setApproving(false);
    }
  }, [report]);

  const applyFix = useCallback((fixed: string) => {
    setSql(fixed);
    editorRef.current?.focus();
    editorRef.current?.getDomNode()?.scrollIntoView({ behavior: "smooth", block: "center" });
    toast.success("Fixed SQL copied into the editor", { description: "Run Analyze again to double-check it." });
  }, []);

  const reset = useCallback(() => {
    setReport(null);
    setSql("");
    router.replace("/", { scroll: false });
    editorRef.current?.focus();
  }, [router]);

  const shortcut = isMac() ? "⌘ Enter" : "Ctrl Enter";

  // ---------------------------------------------------------------- render
  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Workspace</h1>
          <p className="text-muted-foreground text-sm">
            Write a query, analyze it, review the explanation and approve the fix.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Select value={schemaKey} onValueChange={setSchemaKey}>
            <SelectTrigger className="w-64" aria-label="Schema">
              <Database className="text-muted-foreground size-4" />
              <SelectValue placeholder="Choose a schema" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={DEMO_KEY}>Built-in demo schema</SelectItem>
              {schemas && schemas.length > 0 && (
                <>
                  <SelectSeparator />
                  <SelectGroup>
                    <SelectLabel>Your schemas</SelectLabel>
                    {schemas.map((s) => (
                      <SelectItem key={s.id} value={String(s.id)}>
                        {s.name}
                      </SelectItem>
                    ))}
                  </SelectGroup>
                </>
              )}
              {schemaMissing && <SelectItem value={schemaKey}>Schema #{schemaKey} (deleted)</SelectItem>}
            </SelectContent>
          </Select>
          <Button variant="outline" size="icon" asChild title="Upload a schema">
            <Link href="/schemas" aria-label="Upload a schema">
              <Plus className="size-4" />
            </Link>
          </Button>
        </div>
      </div>

      <div className="flex flex-col gap-4 lg:flex-row">
        {/* editor */}
        <Card className="min-w-0 flex-1 gap-0 overflow-hidden py-0">
          <div className="bg-muted/40 flex items-center gap-2 border-b px-3 py-2">
            <span className="text-muted-foreground text-xs font-medium tracking-wide uppercase">Query</span>
            <span className="text-muted-foreground hidden text-xs sm:inline">· PostgreSQL dialect</span>
            <div className="ml-auto flex items-center gap-1">
              <Button variant="ghost" size="sm" onClick={reset} disabled={analyzing} title="Clear the editor and results">
                <Eraser className="size-4" />
                <span className="hidden sm:inline">Clear</span>
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setPanelOpen((v) => !v)}
                title={panelOpen ? "Hide schema" : "Show schema"}
                aria-pressed={panelOpen}
              >
                {panelOpen ? <PanelRightClose className="size-4" /> : <PanelRightOpen className="size-4" />}
                <span className="hidden sm:inline">Schema</span>
              </Button>
            </div>
          </div>
          <div className="relative">
            <SqlEditor value={sql} onChange={setSql} onReady={handleEditorReady} onRun={analyze} height={340} />
            {loadingReport && (
              <div className="bg-background/70 absolute inset-0 flex items-center justify-center gap-2 text-sm backdrop-blur-sm">
                <Loader2 className="size-4 animate-spin" /> Opening report…
              </div>
            )}
          </div>

          {/* optional context */}
          <div className="border-t">
            <button
              type="button"
              className="text-muted-foreground hover:text-foreground flex w-full items-center gap-2 px-3 py-2 text-left text-xs font-medium"
              onClick={() => setOptionsOpen((v) => !v)}
              aria-expanded={optionsOpen}
            >
              <SlidersHorizontal className="size-3.5" />
              Extra context (optional): expected behavior, database error, expected rows
              <ChevronDown className={cn("ml-auto size-4 transition-transform", optionsOpen && "rotate-180")} />
            </button>
            {optionsOpen && (
              <div className="grid gap-3 px-3 pb-3 md:grid-cols-3">
                <div className="space-y-1.5">
                  <Label htmlFor="expected_behavior" className="text-xs">
                    What should the query do?
                  </Label>
                  <Textarea
                    id="expected_behavior"
                    rows={3}
                    maxLength={2000}
                    placeholder="e.g. Total salary per department for department 10"
                    value={expectedBehavior}
                    onChange={(e) => setExpectedBehavior(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="db_error" className="text-xs">
                    Error the database returned
                  </Label>
                  <Textarea
                    id="db_error"
                    rows={3}
                    maxLength={5000}
                    className="font-mono text-xs"
                    placeholder='e.g. column "salary" must appear in the GROUP BY clause'
                    value={dbErrorMessage}
                    onChange={(e) => setDbErrorMessage(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="expected_rows" className="text-xs">
                    Expected rows (JSON)
                  </Label>
                  <Textarea
                    id="expected_rows"
                    rows={3}
                    className="font-mono text-xs"
                    placeholder='[[10, 52000.00]]'
                    value={expectedRowsText}
                    onChange={(e) => setExpectedRowsText(e.target.value)}
                  />
                </div>
              </div>
            )}
          </div>

          <div className="bg-muted/30 flex flex-wrap items-center gap-3 border-t px-3 py-3">
            <Button onClick={() => void analyze()} disabled={analyzing || loadingReport} className="min-w-32">
              {analyzing ? <Loader2 className="size-4 animate-spin" /> : <Play className="size-4" />}
              {analyzing ? "Analyzing…" : "Analyze"}
            </Button>
            <kbd className="text-muted-foreground bg-background hidden rounded border px-1.5 py-0.5 font-mono text-[11px] sm:inline">
              {shortcut}
            </kbd>
            <span className="text-muted-foreground ml-auto text-xs tabular-nums">{sql.length.toLocaleString()} / 10,000</span>
          </div>
        </Card>

        {/* schema side panel */}
        {panelOpen && (
          <Card className="gap-3 py-4 lg:w-72 lg:shrink-0">
            <CardHeader className="px-4">
              <CardTitle className="flex items-center gap-2 text-sm">
                <Database className="size-4" />
                {schemaKey === DEMO_KEY ? "Built-in demo schema" : selectedSchema?.name ?? "Schema"}
              </CardTitle>
              <CardDescription className="text-xs">
                {selectedTables
                  ? `${Object.keys(selectedTables).length} tables · click a table to collapse`
                  : schemaMissing
                    ? "This schema was deleted."
                    : "Loading…"}
              </CardDescription>
            </CardHeader>
            <CardContent className="max-h-[420px] overflow-y-auto px-3">
              {selectedTables ? (
                <SchemaTables key={schemaKey} tables={selectedTables} />
              ) : schemaMissing ? null : (
                <div className="space-y-2">
                  <Skeleton className="h-4 w-3/4" />
                  <Skeleton className="h-4 w-1/2" />
                  <Skeleton className="h-4 w-2/3" />
                </div>
              )}
            </CardContent>
          </Card>
        )}
      </div>

      {/* results */}
      {analyzing && !report ? (
        <ResultsSkeleton />
      ) : report ? (
        <div className={cn("transition-opacity", analyzing && "pointer-events-none opacity-60")}>
          <ReportView
            report={report}
            approving={approving}
            onApprove={() => void approve()}
            onUseFix={applyFix}
            onFocusError={focusError}
            editorInSync={editorInSync}
          />
        </div>
      ) : (
        <EmptyResults shortcut={shortcut} />
      )}
    </div>
  );
}

function ResultsSkeleton() {
  return (
    <div className="space-y-4" aria-busy>
      <Skeleton className="h-24 w-full" />
      <div className="grid gap-4 lg:grid-cols-2">
        <Skeleton className="h-56 w-full" />
        <Skeleton className="h-56 w-full" />
      </div>
      <Skeleton className="h-64 w-full" />
    </div>
  );
}

function EmptyResults({ shortcut }: { shortcut: string }) {
  return (
    <Card className="border-dashed">
      <CardContent className="flex flex-col items-center gap-3 py-10 text-center">
        <span className="bg-primary/10 text-primary flex size-12 items-center justify-center rounded-full">
          <FileSearch className="size-6" />
        </span>
        <div>
          <p className="font-medium">No analysis yet</p>
          <p className="text-muted-foreground text-sm">
            Press <span className="font-medium">Analyze</span> ({shortcut}) to detect errors, get an explanation and a
            verified fix.
          </p>
        </div>
      </CardContent>
    </Card>
  );
}
