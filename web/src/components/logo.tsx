import { cn } from "@/lib/utils";

export function Logo({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        "bg-primary text-primary-foreground inline-flex items-center justify-center rounded-lg shadow-sm",
        className,
      )}
      aria-hidden
    >
      <svg viewBox="0 0 24 24" className="size-[60%]" fill="none" stroke="currentColor" strokeWidth={2}>
        <ellipse cx="12" cy="5.5" rx="7" ry="2.5" />
        <path d="M5 5.5v6c0 1.4 3.1 2.5 7 2.5" />
        <path d="M19 5.5v4" />
        <path d="M5 11.5v6c0 1.4 3.1 2.5 7 2.5" />
        <path d="m14.5 16.5 2 2 4-4.5" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </span>
  );
}
