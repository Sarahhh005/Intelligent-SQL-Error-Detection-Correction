import { CheckCircle2, CircleAlert, CircleHelp, CircleX, ShieldCheck, TriangleAlert } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { type BadgeTone, SEVERITY_META, statusMeta } from "@/lib/format";
import type { Severity } from "@/lib/types";
import { cn } from "@/lib/utils";

export const TONE_CLASSES: Record<BadgeTone, string> = {
  success: "border-transparent bg-emerald-600 text-white dark:bg-emerald-500 dark:text-emerald-950",
  "success-outline": "border-emerald-600/60 bg-emerald-50 text-emerald-700 dark:border-emerald-400/50 dark:bg-emerald-950/40 dark:text-emerald-300",
  warning: "border-transparent bg-amber-500 text-amber-950 dark:bg-amber-400 dark:text-amber-950",
  caution: "border-transparent bg-orange-500 text-white dark:bg-orange-500 dark:text-orange-950",
  danger: "border-transparent bg-red-600 text-white dark:bg-red-500 dark:text-red-950",
  neutral: "border-border bg-muted text-muted-foreground",
};

const STATUS_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  fixed_verified: ShieldCheck,
  fixed_unverified: TriangleAlert,
  unresolved: CircleAlert,
  needs_clarification: CircleHelp,
  rejected: CircleX,
  no_errors_detected: CheckCircle2,
};

export function StatusBadge({ status, className, showIcon = true }: { status: string; className?: string; showIcon?: boolean }) {
  const meta = statusMeta(status);
  const Icon = STATUS_ICONS[status];
  return (
    <Badge className={cn("gap-1 whitespace-nowrap", TONE_CLASSES[meta.tone], className)} title={meta.description}>
      {showIcon && Icon && <Icon className="size-3.5" />}
      {meta.label}
    </Badge>
  );
}

export function SeverityBadge({ severity, className }: { severity: Severity; className?: string }) {
  const meta = SEVERITY_META[severity] ?? { label: severity, tone: "neutral" as BadgeTone };
  return <Badge className={cn("uppercase tracking-wide text-[10px]", TONE_CLASSES[meta.tone], className)}>{meta.label}</Badge>;
}
