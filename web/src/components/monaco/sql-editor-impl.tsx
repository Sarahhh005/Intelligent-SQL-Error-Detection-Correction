"use client";

import Editor, { type Monaco, type OnMount } from "@monaco-editor/react";
import { useTheme } from "next-themes";
import { useEffect, useRef } from "react";
import type { editor as MonacoEditor } from "monaco-editor";

import { Skeleton } from "@/components/ui/skeleton";
import { configureMonaco, EDITOR_FONT } from "./setup";

configureMonaco();

export interface SqlEditorProps {
  value: string;
  onChange?: (value: string) => void;
  /** Called once Monaco is ready, so the parent can set markers etc. */
  onReady?: (editor: MonacoEditor.IStandaloneCodeEditor, monaco: Monaco) => void;
  /** Ctrl/Cmd+Enter inside the editor. */
  onRun?: () => void;
  height?: number | string;
  readOnly?: boolean;
  ariaLabel?: string;
}

export default function SqlEditorImpl({
  value,
  onChange,
  onReady,
  onRun,
  height = 320,
  readOnly = false,
  ariaLabel = "SQL editor",
}: SqlEditorProps) {
  const { resolvedTheme } = useTheme();
  const runRef = useRef(onRun);
  useEffect(() => {
    runRef.current = onRun;
  }, [onRun]);

  const handleMount: OnMount = (editor, monaco) => {
    editor.addAction({
      id: "sql-agent.run",
      label: "Analyze query",
      keybindings: [monaco.KeyMod.CtrlCmd | monaco.KeyCode.Enter],
      run: () => runRef.current?.(),
    });
    onReady?.(editor, monaco);
  };

  return (
    <Editor
      height={height}
      language="sql"
      value={value}
      theme={resolvedTheme === "dark" ? "vs-dark" : "vs"}
      onChange={(v) => onChange?.(v ?? "")}
      onMount={handleMount}
      loading={<Skeleton className="h-full w-full rounded-none" />}
      options={{
        ariaLabel,
        readOnly,
        minimap: { enabled: false },
        fontFamily: EDITOR_FONT,
        fontSize: 14,
        lineHeight: 22,
        scrollBeyondLastLine: false,
        wordWrap: "on",
        automaticLayout: true,
        renderLineHighlight: "line",
        tabSize: 2,
        padding: { top: 12, bottom: 12 },
        fixedOverflowWidgets: true,
        scrollbar: { alwaysConsumeMouseWheel: false },
      }}
    />
  );
}
