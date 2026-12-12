"use client";

import { Suspense } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import { Workspace } from "@/components/workspace/workspace";

export default function WorkspacePage() {
  return (
    <Suspense fallback={<Skeleton className="h-[480px] w-full" />}>
      <Workspace />
    </Suspense>
  );
}
