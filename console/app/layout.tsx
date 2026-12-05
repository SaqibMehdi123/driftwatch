import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "DriftWatch Console",
  description:
    "Skill drift maintenance layer - continuous re-verification for agent skills across model updates.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full bg-page text-ink">{children}</body>
    </html>
  );
}
