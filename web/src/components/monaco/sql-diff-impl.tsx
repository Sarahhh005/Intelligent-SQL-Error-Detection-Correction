"use client";

import { DiffEditor } from "@monaco-editor/react";
import { useTheme } from "next-themes";

import { Skeleton } from "@/components/ui/skeleton";
import { configureMonaco, EDITOR_FONT } from "./setup";

configureMonaco();

export interface SqlDiffProps {
  original: string;
  modified: string;
  height?: number | string;
}

export default function SqlDiffImpl({ original, modified, height = 260 }: SqlDiffProps) {
  const { resolvedTheme } = useTheme();
  return (
    <DiffEditor
      height={height}
      language="sql"
      original={original}
      modified={modified}
      theme={resolvedTheme === "dark" ? "vs-dark" : "vs"}
      loading={<Skeleton className="h-full w-full rounded-none" />}
      options={{
        readOnly: true,
        originalEditable: false,
        renderSideBySide: true,
        useInlineViewWhenSpaceIsLimited: true,
        renderSideBySideInlineBreakpoint: 700,
        minimap: { enabled: false },
        fontFamily: EDITOR_FONT,
        fontSize: 13,
        lineHeight: 20,
        wordWrap: "on",
        diffWordWrap: "on",
        scrollBeyondLastLine: false,
        automaticLayout: true,
        renderOverviewRuler: false,
        enableSplitViewResizing: false,
        padding: { top: 8, bottom: 8 },
        scrollbar: { alwaysConsumeMouseWheel: false },
      }}
    />
  );
}
