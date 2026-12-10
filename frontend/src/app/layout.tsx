import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "NyayaSetu | Vernacular Legal Aid & Judgment Simplifier",
  description:
    "Explainable, document-grounded legal assistance, judgment simplification, deadline extraction, and preliminary legal-aid checking for Indian citizens.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
