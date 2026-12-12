"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { BadgeCheck, ChevronLeft, ChevronRight, Clock, History, Search, Users, X } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { StatusBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { CATEGORY_LABELS, categoryLabel, formatDateTime, REPORT_STATUSES, statusMeta, truncate } from "@/lib/format";
import { useDebouncedValue } from "@/lib/hooks";
import type { ReportPage } from "@/lib/types";
import { cn } from "@/lib/utils";

const ALL = "all";
const PAGE_SIZE = 20;

export default function HistoryPage() {
  const router = useRouter();
  const { isAdmin } = useAuth();

  const [status, setStatus] = useState(ALL);
  const [category, setCategory] = useState(ALL);
  const [search, setSearch] = useState("");
  const [allUsers, setAllUsers] = useState(false);
  const q = useDebouncedValue(search.trim(), 350);

  // the page number belongs to one set of filters; changing a filter goes back to page 1
  const filterKey = JSON.stringify([status, category, q, allUsers]);
  const [pageState, setPageState] = useState({ key: filterKey, page: 1 });
  const page = pageState.key === filterKey ? pageState.page : 1;
  const setPage = (update: (p: number) => number) => setPageState({ key: filterKey, page: update(page) });

  const [data, setData] = useState<ReportPage | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api
      .listReports({
        page,
        page_size: PAGE_SIZE,
        status: status === ALL ? undefined : status,
        category: category === ALL ? undefined : category,
        q: q || undefined,
        all_users: isAdmin && allUsers,
      })
      .then((res) => !cancelled && setData(res))
      .catch((err) => !cancelled && toast.error("Could not load history", { description: errorMessage(err) }))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [page, status, category, q, allUsers, isAdmin]);

  const total = data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const from = total === 0 ? 0 : (page - 1) * PAGE_SIZE + 1;
  const to = Math.min(page * PAGE_SIZE, total);
  const filtered = status !== ALL || category !== ALL || q !== "";

  const clearFilters = () => {
    setStatus(ALL);
    setCategory(ALL);
    setSearch("");
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="History"
        description="Every query you analyzed, with its outcome. Click a row to open the full report."
      />

      <Card className="gap-0 py-0">
        <div className="flex flex-col gap-2 border-b p-3 lg:flex-row lg:items-center">
          <div className="relative flex-1">
            <Search className="text-muted-foreground absolute top-1/2 left-2.5 size-4 -translate-y-1/2" />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search in SQL…"
              className="pl-8"
              aria-label="Search in SQL"
              maxLength={200}
            />
          </div>
          <div className="flex flex-wrap gap-2">
            <Select value={status} onValueChange={setStatus}>
              <SelectTrigger className="w-48" aria-label="Status">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>All statuses</SelectItem>
                {REPORT_STATUSES.map((s) => (
                  <SelectItem key={s} value={s}>
                    {statusMeta(s).label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Select value={category} onValueChange={setCategory}>
              <SelectTrigger className="w-44" aria-label="Category">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>All categories</SelectItem>
                {Object.entries(CATEGORY_LABELS).map(([code, label]) => (
                  <SelectItem key={code} value={code}>
                    {label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            {isAdmin && (
              <Button
                variant={allUsers ? "default" : "outline"}
                onClick={() => setAllUsers((v) => !v)}
                aria-pressed={allUsers}
                title="Admins only: show every user's reports"
              >
                <Users className="size-4" />
                All users
              </Button>
            )}
            {filtered && (
              <Button variant="ghost" onClick={clearFilters}>
                <X className="size-4" /> Clear
              </Button>
            )}
          </div>
        </div>

        <CardContent className="px-0">
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead className="pl-4">Query</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="hidden md:table-cell">Category</TableHead>
                <TableHead className="hidden sm:table-cell">Approved</TableHead>
                <TableHead className="pr-4 text-right">Date</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {loading && !data ? (
                Array.from({ length: 6 }).map((_, i) => (
                  <TableRow key={i}>
                    <TableCell className="pl-4" colSpan={5}>
                      <Skeleton className="h-5 w-full" />
                    </TableCell>
                  </TableRow>
                ))
              ) : data && data.items.length > 0 ? (
                data.items.map((r) => (
                  <TableRow
                    key={r.id}
                    className={cn("cursor-pointer", loading && "opacity-60")}
                    onClick={() => router.push(`/?report=${encodeURIComponent(r.id)}`)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") router.push(`/?report=${encodeURIComponent(r.id)}`);
                    }}
                    tabIndex={0}
                    role="link"
                    aria-label={`Open report for ${truncate(r.sql, 40)}`}
                  >
                    <TableCell className="w-full max-w-0 pl-4">
                      <code className="block truncate font-mono text-xs" title={r.sql}>
                        {truncate(r.sql, 120)}
                      </code>
                    </TableCell>
                    <TableCell>
                      <StatusBadge status={r.status} />
                    </TableCell>
                    <TableCell className="hidden md:table-cell">
                      {r.category ? (
                        <Badge variant="outline">{categoryLabel(r.category)}</Badge>
                      ) : (
                        <span className="text-muted-foreground">-</span>
                      )}
                    </TableCell>
                    <TableCell className="hidden sm:table-cell">
                      {r.approved ? (
                        <span className="inline-flex items-center gap-1 text-sm text-emerald-700 dark:text-emerald-400">
                          <BadgeCheck className="size-4" /> Yes
                        </span>
                      ) : r.approval_required ? (
                        <span className="text-muted-foreground inline-flex items-center gap-1 text-sm">
                          <Clock className="size-4" /> Pending
                        </span>
                      ) : (
                        <span className="text-muted-foreground">-</span>
                      )}
                    </TableCell>
                    <TableCell className="text-muted-foreground pr-4 text-right text-xs whitespace-nowrap">
                      {formatDateTime(r.created_at)}
                    </TableCell>
                  </TableRow>
                ))
              ) : (
                <TableRow className="hover:bg-transparent">
                  <TableCell colSpan={5} className="py-14 text-center">
                    <div className="flex flex-col items-center gap-2">
                      <History className="text-muted-foreground size-8" />
                      <p className="font-medium">{filtered ? "No queries match these filters" : "No queries yet"}</p>
                      <p className="text-muted-foreground text-sm">
                        {filtered ? "Try a different filter or clear them." : "Analyze a query in the Workspace and it will show up here."}
                      </p>
                      {!filtered && (
                        <Button size="sm" className="mt-2" onClick={() => router.push("/")}>
                          Go to Workspace
                        </Button>
                      )}
                    </div>
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </CardContent>

        <div className="flex items-center justify-between gap-2 border-t px-4 py-3 text-sm">
          <span className="text-muted-foreground">
            {total > 0 ? `${from}–${to} of ${total.toLocaleString()}` : "0 results"}
          </span>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={page <= 1 || loading}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
            >
              <ChevronLeft className="size-4" /> Prev
            </Button>
            <span className="text-muted-foreground tabular-nums">
              Page {page} of {pages}
            </span>
            <Button
              variant="outline"
              size="sm"
              disabled={page >= pages || loading}
              onClick={() => setPage((p) => Math.min(pages, p + 1))}
            >
              Next <ChevronRight className="size-4" />
            </Button>
          </div>
        </div>
      </Card>
    </div>
  );
}
