"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Info, RefreshCw } from "lucide-react";

import { StatsView } from "@/components/dashboard/stats-view";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { OverviewStats, Stats } from "@/lib/types";

const DAY_OPTIONS = [7, 30, 90] as const;
type Source = "auto" | "gold" | "app";

function StatsSkeleton() {
  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <Skeleton key={i} className="h-28" />
        ))}
      </div>
      <div className="grid gap-4 xl:grid-cols-5">
        <Skeleton className="h-80 xl:col-span-3" />
        <Skeleton className="h-80 xl:col-span-2" />
      </div>
    </div>
  );
}

function ErrorState({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <Card className="border-dashed">
      <CardContent className="flex flex-col items-center gap-3 py-10 text-center">
        <p className="font-medium">Could not load statistics</p>
        <p className="text-muted-foreground text-sm">{message}</p>
        <Button variant="outline" size="sm" onClick={onRetry}>
          <RefreshCw className="size-4" /> Try again
        </Button>
      </CardContent>
    </Card>
  );
}

function useStats<T>(load: () => Promise<T>, deps: unknown[], enabled = true) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    load()
      .then((d) => !cancelled && setData(d))
      .catch((err) => {
        if (cancelled) return;
        const msg = errorMessage(err);
        setError(msg);
        toast.error("Could not load statistics", { description: msg });
      })
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, enabled, nonce]);

  return { data, error, loading, retry: () => setNonce((n) => n + 1) };
}

export default function DashboardPage() {
  const { isAdmin } = useAuth();
  const [days, setDays] = useState<number>(30);
  const [tab, setTab] = useState<"me" | "platform">("me");
  const [source, setSource] = useState<Source>("auto");

  const mine = useStats<Stats>(() => api.myStats(days), [days]);
  const platform = useStats<OverviewStats>(() => api.overviewStats(days, source), [days, source], isAdmin && tab === "platform");

  const daySelect = (
    <Select value={String(days)} onValueChange={(v) => setDays(Number(v))}>
      <SelectTrigger className="w-36" aria-label="Time range">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {DAY_OPTIONS.map((d) => (
          <SelectItem key={d} value={String(d)}>
            Last {d} days
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );

  const myContent =
    mine.loading && !mine.data ? (
      <StatsSkeleton />
    ) : mine.error && !mine.data ? (
      <ErrorState message={mine.error} onRetry={mine.retry} />
    ) : mine.data ? (
      <div className={mine.loading ? "opacity-60 transition-opacity" : "transition-opacity"}>
        <StatsView stats={mine.data} days={days} scope="me" />
      </div>
    ) : null;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Dashboard"
        description="Your progress: how often your queries have errors, and how many get fixed."
        actions={daySelect}
      />

      {isAdmin ? (
        <Tabs value={tab} onValueChange={(v) => setTab(v as "me" | "platform")} className="gap-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <TabsList>
              <TabsTrigger value="me">My stats</TabsTrigger>
              <TabsTrigger value="platform">Platform</TabsTrigger>
            </TabsList>
            {tab === "platform" && (
              <div className="flex items-center gap-2">
                {platform.data && (
                  <span className="text-muted-foreground inline-flex items-center gap-1 text-xs">
                    <Info className="size-3.5" />
                    Source:{" "}
                    <span className="text-foreground font-medium">
                      {platform.data.source === "gold" ? "Gold warehouse views" : "App database"}
                    </span>
                  </span>
                )}
                <Select value={source} onValueChange={(v) => setSource(v as Source)}>
                  <SelectTrigger size="sm" className="w-36" aria-label="Data source">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="auto">Auto source</SelectItem>
                    <SelectItem value="gold">Gold (warehouse)</SelectItem>
                    <SelectItem value="app">App database</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            )}
          </div>
          <TabsContent value="me">{myContent}</TabsContent>
          <TabsContent value="platform">
            {platform.loading && !platform.data ? (
              <StatsSkeleton />
            ) : platform.error && !platform.data ? (
              <ErrorState message={platform.error} onRetry={platform.retry} />
            ) : platform.data ? (
              <div className={platform.loading ? "opacity-60 transition-opacity" : "transition-opacity"}>
                <StatsView stats={platform.data} days={days} scope="platform" />
              </div>
            ) : null}
          </TabsContent>
        </Tabs>
      ) : (
        myContent
      )}
    </div>
  );
}
