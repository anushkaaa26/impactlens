import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ImpactLens — Change-Impact Test Intelligence",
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
      <body className="min-h-screen bg-[#FDF1EC] text-neutral-900 antialiased">
        {children}
      </body>
    </html>
  );
}
