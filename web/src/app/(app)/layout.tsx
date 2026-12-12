"use client";

import { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";

import { AppNav } from "@/components/app-nav";
import { useAuth } from "@/lib/auth";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const { status } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (status === "anonymous") {
      const next = typeof window !== "undefined" ? window.location.pathname + window.location.search : pathname;
      router.replace(next && next !== "/" ? `/login?next=${encodeURIComponent(next)}` : "/login");
    }
  }, [status, router, pathname]);

  if (status !== "authenticated") {
    return (
      <div className="text-muted-foreground flex min-h-screen items-center justify-center gap-2 text-sm">
        <Loader2 className="size-4 animate-spin" />
        {status === "loading" ? "Loading your workspace…" : "Redirecting to sign in…"}
      </div>
    );
  }

  return (
    <div className="flex min-h-screen flex-col">
      <AppNav />
      <main className="mx-auto w-full max-w-screen-2xl flex-1 px-4 py-6 sm:px-6">{children}</main>
      <footer className="text-muted-foreground border-t py-4 text-center text-xs">
        SQL Agent: AI-assisted SQL error detection and correction
      </footer>
    </div>
  );
}
