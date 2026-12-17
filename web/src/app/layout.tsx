import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ImpactLens — Deterministic Change-Impact Test Selection",
  description:
    "Deterministic AST + dynamic coverage change-impact test selection engine with mutation-gated test generation.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-[#f6f6f5] text-neutral-950 antialiased">
        {children}
      </body>
    </html>
  );
}
