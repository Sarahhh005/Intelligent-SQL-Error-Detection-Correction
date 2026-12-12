import type { DetectedError } from "@/lib/types";
import { categoryLabel } from "@/lib/format";

export interface TextRange {
  start: number;
  end: number;
}

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function findWord(sql: string, needle: string): TextRange | null {
  const trimmed = needle.trim().replace(/^["'`[]|["'`\]]$/g, "");
  if (!trimmed) return null;
  const body = trimmed.split(/\s+/).map(escapeRegExp).join("\\s+");
  const re = new RegExp(`(?<![A-Za-z0-9_])${body}(?![A-Za-z0-9_])`, "i");
  const m = re.exec(sql);
  return m ? { start: m.index, end: m.index + m[0].length } : null;
}

/** Candidate search strings for a location like "e.salary", "GROUP BY clause" or "orders". */
function candidates(location: string): string[] {
  const out = [location];
  const noClause = location.replace(/\b(clause|column|table|keyword|expression)\b/gi, "").trim();
  if (noClause && noClause !== location) out.push(noClause);
  for (const part of [location, noClause]) {
    if (part.includes(".")) {
      const pieces = part.split(".").filter(Boolean);
      out.push(...pieces.reverse());
    }
  }
  // quoted fragments, e.g. "column 'salary' must appear…"
  for (const m of location.matchAll(/['"`]([^'"`]+)['"`]/g)) out.push(m[1]);
  return [...new Set(out.filter((c) => c.trim().length > 0))];
}

function firstLineRange(sql: string): TextRange {
  // first non-blank line, ignoring leading "--" comment lines
  let offset = 0;
  for (const line of sql.split("\n")) {
    const t = line.trim();
    if (t && !t.startsWith("--")) {
      const lead = line.length - line.trimStart().length;
      return { start: offset + lead, end: offset + line.replace(/\s+$/, "").length };
    }
    offset += line.length + 1;
  }
  const end = sql.indexOf("\n");
  return { start: 0, end: end === -1 ? sql.length : end };
}

/** Where in the SQL text an error should be underlined. */
export function locateError(sql: string, location: string | null | undefined): TextRange {
  if (location) {
    for (const c of candidates(location)) {
      const r = findWord(sql, c);
      if (r) return r;
    }
  }
  return firstLineRange(sql);
}

export type MarkerLevel = "error" | "warning" | "info";

export function markerLevel(severity: DetectedError["severity"]): MarkerLevel {
  return severity === "high" ? "error" : severity === "medium" ? "warning" : "info";
}

export function markerMessage(error: DetectedError): string {
  const head = `${categoryLabel(error.category)}: ${error.description}`;
  return error.suggestion ? `${head}\nSuggestion: ${error.suggestion}` : head;
}
