import type { Metadata } from "next";
import "./globals.css";
import { AppProvider } from "@/lib/context";
import { Navbar } from "@/components/Navbar";
import { DisclaimerBanner } from "@/components/DisclaimerBanner";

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
      <body className="flex min-h-screen flex-col bg-slate-50 text-slate-900 antialiased">
        <AppProvider>
          <Navbar />
          <div className="mx-auto w-full max-w-7xl flex-1 px-4 py-8 sm:px-6">
            {children}
          </div>
          <DisclaimerBanner />
        </AppProvider>
      </body>
    </html>
  );
}
