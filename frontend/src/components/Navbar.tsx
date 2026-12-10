"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAppContext } from "@/lib/context";

const LANG_OPTIONS = [
  { code: "en", label: "English" },
  { code: "hi", label: "हिन्दी (Hindi)" },
  { code: "mr", label: "मराठी (Marathi)" },
  { code: "ta", label: "தமிழ் (Tamil)" },
];

export function Navbar() {
  const pathname = usePathname();
  const { language, setLanguage, activeDocId } = useAppContext();

  const summaryHref = activeDocId ? `/documents/${activeDocId}/summary` : "/upload";
  const evidenceHref = activeDocId ? `/documents/${activeDocId}/evidence` : "/upload";

  const navItems = [
    { href: "/", label: "Home" },
    { href: "/upload", label: "Upload PDF" },
    { href: summaryHref, label: "Summary" },
    { href: "/qa", label: "Ask Q&A" },
    { href: evidenceHref, label: "Source Evidence" },
    { href: "/deadlines", label: "Deadlines" },
    { href: "/legal-aid", label: "Legal Aid" },
    { href: "/complaints", label: "Complaint Draft" },
  ];

  return (
    <header className="border-b border-slate-200 bg-white shadow-xs">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-3 sm:px-6">
        <div className="flex items-center gap-3">
          <Link href="/" className="text-lg font-bold tracking-tight text-indigo-900">
            NyayaSetu
          </Link>
          <span className="hidden rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-medium text-indigo-800 sm:inline-block">
            Vernacular Legal Aid
          </span>
        </div>

        <nav aria-label="Primary navigation" className="flex flex-wrap items-center gap-1.5">
          {navItems.map((item) => {
            const active =
              item.href === "/"
                ? pathname === "/"
                : pathname.startsWith(item.href.split("/").slice(0, 2).join("/")) && item.href !== "/";
            return (
              <Link
                key={item.label}
                href={item.href}
                className={`rounded-md px-2.5 py-1.5 text-sm font-medium transition ${
                  active
                    ? "bg-indigo-700 text-white"
                    : "text-slate-700 hover:bg-slate-100 hover:text-slate-900"
                }`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div className="flex items-center gap-2">
          <label htmlFor="global-lang-select" className="text-xs font-semibold text-slate-600">
            Language:
          </label>
          <select
            id="global-lang-select"
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
            className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900 focus:border-indigo-600 focus:outline-none"
          >
            {LANG_OPTIONS.map((opt) => (
              <option key={opt.code} value={opt.code}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      </div>
    </header>
  );
}
