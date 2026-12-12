import { Logo } from "@/components/logo";
import { ThemeToggle } from "@/components/theme-toggle";

export function AuthShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="relative flex min-h-screen flex-col">
      <div className="from-primary/10 pointer-events-none absolute inset-0 bg-gradient-to-b via-transparent to-transparent" />
      <header className="relative flex h-14 items-center justify-between px-4 sm:px-6">
        <div className="flex items-center gap-2 font-semibold tracking-tight">
          <Logo className="size-7" />
          SQL Agent
        </div>
        <ThemeToggle />
      </header>
      <main className="relative flex flex-1 items-center justify-center px-4 py-10">
        <div className="w-full max-w-md">
          <div className="mb-6 text-center">
            <h1 className="text-2xl font-semibold tracking-tight">Find and fix SQL errors</h1>
            <p className="text-muted-foreground mt-1 text-sm">
              Paste a query, get an explanation and a verified correction you approve.
            </p>
          </div>
          {children}
        </div>
      </main>
    </div>
  );
}
