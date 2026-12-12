"use client";

import { useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipContentProps,
  type TooltipValueType,
} from "recharts";
import { Activity, BadgeCheck, BarChart3, Bug, Sparkles, Table2, Users, Wrench } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { categoryLabel, formatNumber, formatPercent, formatShortDate } from "@/lib/format";
import type { OverviewStats, Stats } from "@/lib/types";

function Kpi({
  label,
  value,
  hint,
  icon: Icon,
}: {
  label: string;
  value: string;
  hint?: string;
  icon: React.ComponentType<{ className?: string }>;
}) {
  return (
    <Card className="gap-2 py-4">
      <CardContent className="px-4">
        <div className="text-muted-foreground flex items-center justify-between text-sm">
          <span>{label}</span>
          <Icon className="size-4" />
        </div>
        <p className="mt-2 text-3xl font-semibold tracking-tight tabular-nums">{value}</p>
        {hint && <p className="text-muted-foreground mt-1 text-xs">{hint}</p>}
      </CardContent>
    </Card>
  );
}

function ChartTooltip({ active, payload, label }: TooltipContentProps<TooltipValueType, string | number>) {
  if (!active || !payload?.length) return null;
  return (
    <div className="bg-popover text-popover-foreground rounded-md border px-3 py-2 text-xs shadow-md">
      <p className="mb-1 font-medium">{typeof label === "string" ? formatShortDate(label) : label}</p>
      {payload.map((p) => (
        <div key={String(p.dataKey)} className="flex items-center gap-2">
          <span className="size-2.5 rounded-sm" style={{ background: p.color }} />
          <span className="text-muted-foreground">{p.name}</span>
          <span className="ml-auto pl-3 font-medium tabular-nums">{formatNumber(Number(p.value ?? 0))}</span>
        </div>
      ))}
    </div>
  );
}

function BarTooltip({ active, payload }: TooltipContentProps<TooltipValueType, string | number>) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload as { label: string; count: number; share: number };
  return (
    <div className="bg-popover text-popover-foreground rounded-md border px-3 py-2 text-xs shadow-md">
      <p className="font-medium">{row.label}</p>
      <p className="text-muted-foreground">
        <span className="text-foreground font-medium tabular-nums">{formatNumber(row.count)}</span> queries ·{" "}
        {formatPercent(row.share)} of errors
      </p>
    </div>
  );
}

function EmptyChart({ title, text }: { title: string; text: string }) {
  return (
    <div className="flex h-64 flex-col items-center justify-center gap-2 rounded-lg border border-dashed text-center">
      <BarChart3 className="text-muted-foreground size-8" />
      <p className="text-sm font-medium">{title}</p>
      <p className="text-muted-foreground max-w-xs text-xs">{text}</p>
    </div>
  );
}

function LegendItem({ color, label }: { color: string; label: string }) {
  return (
    <span className="text-muted-foreground inline-flex items-center gap-1.5 text-xs">
      <span className="h-0.5 w-3 rounded-full" style={{ background: color }} />
      {label}
    </span>
  );
}

const AXIS_TICK = { fill: "var(--muted-foreground)", fontSize: 12 };

export function StatsView({ stats, days, scope }: { stats: Stats | OverviewStats; days: number; scope: "me" | "platform" }) {
  const [trendAsTable, setTrendAsTable] = useState(false);
  const isOverview = "active_users" in stats;
  const hasData = stats.total_queries > 0;
  const trend = stats.trend;
  const topErrors = stats.top_errors.map((c) => ({
    ...c,
    label: c.label || categoryLabel(c.category),
  }));

  return (
    <div className="space-y-4">
      <div className={isOverview ? "grid gap-4 sm:grid-cols-2 lg:grid-cols-5" : "grid gap-4 sm:grid-cols-2 lg:grid-cols-4"}>
        <Kpi
          label="Queries analyzed"
          value={formatNumber(stats.total_queries)}
          hint={`${formatNumber(stats.with_errors)} with errors · last ${days} days`}
          icon={Activity}
        />
        <Kpi
          label="Error rate"
          value={formatPercent(stats.error_rate)}
          hint={`${formatNumber(stats.rejected)} rejected`}
          icon={Bug}
        />
        <Kpi
          label="Fix rate"
          value={formatPercent(stats.fix_rate)}
          hint={`${formatNumber(stats.fixed)} of ${formatNumber(stats.with_errors)} erroneous queries fixed`}
          icon={Wrench}
        />
        <Kpi
          label="Approval rate"
          value={formatPercent(stats.approval_rate)}
          hint={`${formatNumber(stats.approved)} of ${formatNumber(stats.approval_required)} proposed fixes approved`}
          icon={BadgeCheck}
        />
        {isOverview && (
          <Kpi
            label="Active users"
            value={formatNumber((stats as OverviewStats).active_users)}
            hint={scope === "platform" ? `in the last ${days} days` : undefined}
            icon={Users}
          />
        )}
      </div>

      <div className="grid gap-4 xl:grid-cols-5">
        <Card className="xl:col-span-3">
          <CardHeader>
            <CardTitle>Activity over time</CardTitle>
            <CardDescription>Queries analyzed per day, and how many had errors.</CardDescription>
            <CardAction>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setTrendAsTable((v) => !v)}
                disabled={!trend.length}
                aria-pressed={trendAsTable}
              >
                {trendAsTable ? <BarChart3 className="size-4" /> : <Table2 className="size-4" />}
                {trendAsTable ? "Chart" : "Table"}
              </Button>
            </CardAction>
          </CardHeader>
          <CardContent>
            {!trend.length ? (
              <EmptyChart title="No activity yet" text="Analyze some queries and your daily activity will appear here." />
            ) : trendAsTable ? (
              <div className="max-h-72 overflow-y-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Date</TableHead>
                      <TableHead className="text-right">Total</TableHead>
                      <TableHead className="text-right">With errors</TableHead>
                      <TableHead className="text-right">Error rate</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {trend.map((d) => (
                      <TableRow key={d.date}>
                        <TableCell>{formatShortDate(d.date)}</TableCell>
                        <TableCell className="text-right tabular-nums">{d.total}</TableCell>
                        <TableCell className="text-right tabular-nums">{d.with_errors}</TableCell>
                        <TableCell className="text-right tabular-nums">{formatPercent(d.error_rate)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            ) : (
              <>
                <div className="mb-2 flex gap-4">
                  <LegendItem color="var(--series-1)" label="Total queries" />
                  <LegendItem color="var(--series-2)" label="With errors" />
                </div>
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={trend} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                      <defs>
                        <linearGradient id={`fill-total-${scope}`} x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor="var(--series-1)" stopOpacity={0.25} />
                          <stop offset="100%" stopColor="var(--series-1)" stopOpacity={0.02} />
                        </linearGradient>
                        <linearGradient id={`fill-err-${scope}`} x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor="var(--series-2)" stopOpacity={0.25} />
                          <stop offset="100%" stopColor="var(--series-2)" stopOpacity={0.02} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid vertical={false} stroke="var(--border)" />
                      <XAxis
                        dataKey="date"
                        tickFormatter={formatShortDate}
                        tick={AXIS_TICK}
                        tickLine={false}
                        axisLine={false}
                        minTickGap={24}
                      />
                      <YAxis allowDecimals={false} tick={AXIS_TICK} tickLine={false} axisLine={false} width={48} />
                      <Tooltip content={ChartTooltip} cursor={{ stroke: "var(--muted-foreground)", strokeDasharray: "3 3" }} />
                      <Area
                        type="monotone"
                        dataKey="total"
                        name="Total queries"
                        stroke="var(--series-1)"
                        strokeWidth={2}
                        fill={`url(#fill-total-${scope})`}
                        activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--card)" }}
                      />
                      <Area
                        type="monotone"
                        dataKey="with_errors"
                        name="With errors"
                        stroke="var(--series-2)"
                        strokeWidth={2}
                        fill={`url(#fill-err-${scope})`}
                        activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--card)" }}
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </>
            )}
          </CardContent>
        </Card>

        <Card className="xl:col-span-2">
          <CardHeader>
            <CardTitle>Most common errors</CardTitle>
            <CardDescription>Queries per error category.</CardDescription>
          </CardHeader>
          <CardContent>
            {!topErrors.length ? (
              <EmptyChart
                title={hasData ? "No errors found" : "Nothing to show yet"}
                text={hasData ? "None of the analyzed queries had errors. Nice work!" : "Error categories will appear once you analyze queries."}
              />
            ) : (
              <>
                <div style={{ height: Math.max(160, topErrors.length * 40) }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={topErrors} layout="vertical" margin={{ top: 0, right: 16, left: 0, bottom: 0 }} barCategoryGap={8}>
                      <CartesianGrid horizontal={false} stroke="var(--border)" />
                      <XAxis type="number" allowDecimals={false} tick={AXIS_TICK} tickLine={false} axisLine={false} />
                      <YAxis
                        type="category"
                        dataKey="label"
                        tick={AXIS_TICK}
                        tickLine={false}
                        axisLine={false}
                        width={92}
                      />
                      <Tooltip content={BarTooltip} cursor={{ fill: "var(--muted)", opacity: 0.6 }} />
                      <Bar dataKey="count" name="Queries" fill="var(--series-1)" radius={[0, 4, 4, 0]} maxBarSize={22} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <ul className="mt-3 space-y-1 border-t pt-3 text-xs">
                  {topErrors.map((c) => (
                    <li key={c.category} className="flex items-center justify-between">
                      <span className="text-muted-foreground">{c.label}</span>
                      <span className="tabular-nums">
                        <span className="font-medium">{formatNumber(c.count)}</span>
                        <span className="text-muted-foreground"> · {formatPercent(c.share)}</span>
                      </span>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </CardContent>
        </Card>
      </div>

      {!hasData && (
        <Card className="border-dashed py-6">
          <CardContent className="flex items-center gap-3 text-sm">
            <Sparkles className="text-primary size-5" />
            <span className="text-muted-foreground">
              {scope === "me"
                ? "You have not analyzed any queries in this period. Head to the Workspace to get started."
                : "No platform activity in this period."}
            </span>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
