import type { Metadata, Viewport } from "next";
// Self-hosted fonts (bundled in the `geist` package): no network access needed at build time.
import { GeistMono } from "geist/font/mono";
import { GeistSans } from "geist/font/sans";

import { Providers } from "@/components/providers";
import { cn } from "@/lib/utils";
import "./globals.css";

export const metadata: Metadata = {
  title: {
    default: "SQL Agent: SQL error detection",
    template: "%s · SQL Agent",
  },
  description: "Detect, explain and fix SQL errors with an AI agent. Every fix is verified and approved by you.",
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#ffffff" },
    { media: "(prefers-color-scheme: dark)", color: "#0a0a0a" },
  ],
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" suppressHydrationWarning className={cn("font-sans", GeistSans.variable, GeistMono.variable)}>
      <body className="bg-background text-foreground min-h-screen antialiased">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
