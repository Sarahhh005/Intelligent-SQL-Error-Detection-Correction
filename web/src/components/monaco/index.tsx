"use client";

import dynamic from "next/dynamic";

import { Skeleton } from "@/components/ui/skeleton";

export type { SqlEditorProps } from "./sql-editor-impl";
export type { SqlDiffProps } from "./sql-diff-impl";

/** Monaco touches `window`, so both editors are loaded on the client only. */
export const SqlEditor = dynamic(() => import("./sql-editor-impl"), {
  ssr: false,
  loading: () => <Skeleton className="h-[320px] w-full rounded-none" />,
});

export const SqlDiffEditor = dynamic(() => import("./sql-diff-impl"), {
  ssr: false,
  loading: () => <Skeleton className="h-[260px] w-full rounded-none" />,
});
