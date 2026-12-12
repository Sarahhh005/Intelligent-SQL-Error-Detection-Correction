"use client";

import { loader } from "@monaco-editor/react";

/**
 * Serve Monaco from our own origin (copied to public/monaco by scripts/copy-monaco.mjs)
 * instead of the default CDN, so the editor works offline and behind strict CSPs.
 */
let configured = false;
export function configureMonaco(): void {
  if (configured) return;
  configured = true;
  loader.config({ paths: { vs: "/monaco/vs" } });
}

export const EDITOR_FONT =
  'ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, "Liberation Mono", monospace';
