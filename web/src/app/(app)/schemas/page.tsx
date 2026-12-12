"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { AlertCircle, Database, Eye, Loader2, Trash2, Upload } from "lucide-react";

import { SqlEditor } from "@/components/monaco";
import { PageHeader } from "@/components/page-header";
import { SchemaTables } from "@/components/schema-tables";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, ApiError, errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/format";
import type { SchemaDetail, SchemaOut } from "@/lib/types";

const DDL_PLACEHOLDER = `CREATE TABLE students (
  id INT PRIMARY KEY,
  name VARCHAR(100) NOT NULL,
  major VARCHAR(50)
);

CREATE TABLE enrollments (
  student_id INT REFERENCES students(id),
  course_code VARCHAR(10),
  grade NUMERIC(4, 2)
);
`;

function columnCount(tables: Record<string, string[]>): number {
  return Object.values(tables).reduce((n, cols) => n + cols.length, 0);
}

export default function SchemasPage() {
  const [schemas, setSchemas] = useState<SchemaOut[] | null>(null);

  // upload form
  const [name, setName] = useState("");
  const [ddl, setDdl] = useState(DDL_PLACEHOLDER);
  const [nameError, setNameError] = useState<string | null>(null);
  const [ddlError, setDdlError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  // view
  const [viewing, setViewing] = useState<SchemaOut | null>(null);
  const [detail, setDetail] = useState<SchemaDetail | null>(null);

  // delete
  const [toDelete, setToDelete] = useState<SchemaOut | null>(null);
  const [deleting, setDeleting] = useState(false);

  const load = useCallback(() => {
    api
      .listSchemas()
      .then(setSchemas)
      .catch((err) => {
        setSchemas([]);
        toast.error("Could not load schemas", { description: errorMessage(err) });
      });
  }, []);

  useEffect(load, [load]);

  useEffect(() => {
    if (!viewing) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    api
      .getSchema(viewing.id)
      .then((d) => !cancelled && setDetail(d))
      .catch((err) => !cancelled && toast.error("Could not load the schema", { description: errorMessage(err) }));
    return () => {
      cancelled = true;
    };
  }, [viewing]);

  async function onCreate(e: React.FormEvent) {
    e.preventDefault();
    const n = name.trim();
    setNameError(n ? (n.length > 100 ? "Use at most 100 characters." : null) : "Give the schema a name.");
    setDdlError(ddl.trim() ? null : "Paste at least one CREATE TABLE statement.");
    if (!n || n.length > 100 || !ddl.trim()) return;

    setCreating(true);
    try {
      const created = await api.createSchema({ name: n, ddl });
      toast.success(`Schema “${created.name}” uploaded`, {
        description: `${Object.keys(created.tables).length} tables parsed.`,
      });
      setName("");
      setDdl("");
      setSchemas((list) => [created, ...(list ?? [])]);
    } catch (err) {
      if (err instanceof ApiError && err.status === 422) {
        setDdlError(err.message);
      } else {
        toast.error("Upload failed", { description: errorMessage(err) });
      }
    } finally {
      setCreating(false);
    }
  }

  async function onDelete() {
    if (!toDelete) return;
    setDeleting(true);
    try {
      await api.deleteSchema(toDelete.id);
      setSchemas((list) => (list ?? []).filter((s) => s.id !== toDelete.id));
      toast.success(`Schema “${toDelete.name}” deleted`);
      setToDelete(null);
    } catch (err) {
      toast.error("Could not delete the schema", { description: errorMessage(err) });
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Schemas"
        description="Upload your own CREATE TABLE statements and analyze queries against them."
      />

      <div className="grid gap-6 xl:grid-cols-5">
        {/* list */}
        <Card className="gap-0 py-0 xl:col-span-3">
          <CardHeader className="border-b py-4">
            <CardTitle>Your schemas</CardTitle>
            <CardDescription>Pick one in the Workspace schema selector.</CardDescription>
          </CardHeader>
          <CardContent className="px-0">
            {schemas === null ? (
              <div className="space-y-3 p-4">
                <Skeleton className="h-6 w-full" />
                <Skeleton className="h-6 w-full" />
                <Skeleton className="h-6 w-2/3" />
              </div>
            ) : schemas.length === 0 ? (
              <div className="flex flex-col items-center gap-2 px-4 py-14 text-center">
                <Database className="text-muted-foreground size-8" />
                <p className="font-medium">No schemas yet</p>
                <p className="text-muted-foreground max-w-sm text-sm">
                  Until you upload one, the Workspace uses the built-in demo schema (customers, orders, employees).
                </p>
              </div>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead className="pl-4">Name</TableHead>
                    <TableHead className="text-right">Tables</TableHead>
                    <TableHead className="hidden text-right sm:table-cell">Columns</TableHead>
                    <TableHead className="hidden md:table-cell">Created</TableHead>
                    <TableHead className="pr-4 text-right">
                      <span className="sr-only">Actions</span>
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {schemas.map((s) => (
                    <TableRow key={s.id}>
                      <TableCell className="pl-4 font-medium">
                        <button type="button" className="hover:underline" onClick={() => setViewing(s)}>
                          {s.name}
                        </button>
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{Object.keys(s.tables).length}</TableCell>
                      <TableCell className="hidden text-right tabular-nums sm:table-cell">{columnCount(s.tables)}</TableCell>
                      <TableCell className="text-muted-foreground hidden md:table-cell">{formatDate(s.created_at)}</TableCell>
                      <TableCell className="pr-4 text-right">
                        <div className="flex justify-end gap-1">
                          <Button variant="ghost" size="sm" onClick={() => setViewing(s)}>
                            <Eye className="size-4" /> <span className="hidden sm:inline">View</span>
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            className="text-destructive hover:text-destructive"
                            onClick={() => setToDelete(s)}
                            aria-label={`Delete ${s.name}`}
                          >
                            <Trash2 className="size-4" />
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>

        {/* upload */}
        <Card className="xl:col-span-2">
          <CardHeader>
            <CardTitle>Upload a schema</CardTitle>
            <CardDescription>
              Only <code className="font-mono text-xs">CREATE TABLE</code> statements. They are parsed, never executed.
            </CardDescription>
          </CardHeader>
          <form onSubmit={onCreate} noValidate>
            <CardContent className="space-y-4">
              <div className="space-y-2">
                <Label htmlFor="schema-name">Name</Label>
                <Input
                  id="schema-name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. University database"
                  maxLength={100}
                  aria-invalid={!!nameError}
                />
                {nameError && <p className="text-destructive text-xs">{nameError}</p>}
              </div>
              <div className="space-y-2">
                <Label>DDL</Label>
                <div
                  className={
                    ddlError
                      ? "border-destructive overflow-hidden rounded-md border"
                      : "overflow-hidden rounded-md border"
                  }
                >
                  <SqlEditor
                    value={ddl}
                    onChange={(v) => {
                      setDdl(v);
                      setDdlError(null);
                    }}
                    height={280}
                    ariaLabel="Schema DDL"
                  />
                </div>
                {ddlError && (
                  <div
                    role="alert"
                    className="border-destructive/40 bg-destructive/10 text-destructive flex items-start gap-2 rounded-md border px-3 py-2 text-sm"
                  >
                    <AlertCircle className="mt-0.5 size-4 shrink-0" />
                    <span className="break-words">{ddlError}</span>
                  </div>
                )}
              </div>
            </CardContent>
            <CardFooter className="mt-6">
              <Button type="submit" disabled={creating}>
                {creating ? <Loader2 className="size-4 animate-spin" /> : <Upload className="size-4" />}
                Upload schema
              </Button>
            </CardFooter>
          </form>
        </Card>
      </div>

      {/* view dialog */}
      <Dialog open={!!viewing} onOpenChange={(open) => !open && setViewing(null)}>
        <DialogContent className="sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>{viewing?.name}</DialogTitle>
            <DialogDescription>
              {viewing &&
                `${Object.keys(viewing.tables).length} tables · ${columnCount(viewing.tables)} columns · uploaded ${formatDate(viewing.created_at)}`}
            </DialogDescription>
          </DialogHeader>
          <Tabs defaultValue="tables">
            <TabsList>
              <TabsTrigger value="tables">Tables</TabsTrigger>
              <TabsTrigger value="ddl">DDL</TabsTrigger>
            </TabsList>
            <TabsContent value="tables" className="max-h-[60vh] overflow-y-auto">
              {viewing && <SchemaTables tables={viewing.tables} />}
            </TabsContent>
            <TabsContent value="ddl">
              {detail ? (
                <pre className="bg-muted max-h-[60vh] overflow-auto rounded-md p-3 font-mono text-xs">{detail.ddl}</pre>
              ) : (
                <Skeleton className="h-48 w-full" />
              )}
            </TabsContent>
          </Tabs>
          <DialogFooter>
            <Button variant="outline" asChild>
              <Link href="/">Open Workspace</Link>
            </Button>
            <DialogClose asChild>
              <Button>Close</Button>
            </DialogClose>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* delete confirm */}
      <Dialog open={!!toDelete} onOpenChange={(open) => !open && !deleting && setToDelete(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Delete this schema?</DialogTitle>
            <DialogDescription>
              “{toDelete?.name}” will be removed permanently. Past reports stay in your history.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose asChild>
              <Button variant="outline" disabled={deleting}>
                Cancel
              </Button>
            </DialogClose>
            <Button variant="destructive" onClick={() => void onDelete()} disabled={deleting}>
              {deleting ? <Loader2 className="size-4 animate-spin" /> : <Trash2 className="size-4" />}
              Delete
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
