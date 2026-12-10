"use client";

import Link from "next/link";
import { useState } from "react";
import { useAppContext } from "@/lib/context";
import { CloseIcon, GlobeIcon, MenuIcon, NyayaSealIcon } from "./Icons";

export const LANG_OPTIONS = [
  { code: "en", label: "English" },
  { code: "hi", label: "हिन्दी (Hindi)" },
  { code: "mr", label: "मराठी (Marathi)" },
  { code: "ta", label: "தமிழ் (Tamil)" },
];

export function Navbar() {
  const { language, setLanguage, activeDocId } = useAppContext();
  const [mobileOpen, setMobileOpen] = useState(false);

  const links = [
    { href: "/upload", label: "Upload PDF" },
    { href: activeDocId ? `/summary?id=${encodeURIComponent(activeDocId)}` : "/upload", label: "Summary" },
    { href: "/qa", label: "Ask Q&A" },
    { href: "/deadlines", label: "Deadlines" },
    { href: "/legal-aid", label: "Legal Aid" },
    { href: "/complaints", label: "Complaint Draft" },
  ];

  return (
    <header className="sticky top-0 z-30 border-b border-[var(--border-subtle)] bg-[var(--bg-surface)]/95 backdrop-blur-xs">
      <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3.5 sm:px-6">
        <Link href="/" className="flex items-center gap-3 text-[var(--ink-primary)]">
          <span className="flex h-9 w-9 items-center justify-center rounded-md border border-[var(--border-strong)] bg-[var(--accent-navy)] text-white">
            <NyayaSealIcon className="h-5 w-5" />
          </span>
          <span className="leading-tight">
            <span className="block font-editorial text-xl font-semibold tracking-tight text-[var(--ink-primary)]">
              NyayaSetu
            </span>
            <span className="block text-[11px] font-medium uppercase tracking-wider text-[var(--ink-muted)]">
              Civic Legal Aid
            </span>
          </span>
        </Link>

        <nav aria-label="Primary navigation" className="hidden items-center gap-1 lg:flex">
          {links.map((item) => (
            <Link
              key={item.label}
              href={item.href}
              className="rounded-md px-3 py-1.5 text-sm font-medium text-[var(--ink-secondary)] transition hover:bg-[var(--bg-muted)] hover:text-[var(--ink-primary)]"
            >
              {item.label}
            </Link>
          ))}
        </nav>

        <div className="flex items-center gap-2.5">
          <div className="flex items-center gap-1.5 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5">
            <GlobeIcon className="h-3.5 w-3.5 text-[var(--ink-muted)]" />
            <label htmlFor="public-lang-select" className="sr-only">
              Preferred language
            </label>
            <select
              id="public-lang-select"
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
              className="bg-transparent text-xs font-semibold text-[var(--ink-primary)] focus:outline-none"
            >
              {LANG_OPTIONS.map((opt) => (
                <option key={opt.code} value={opt.code}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <Link
            href="/upload"
            className="hidden rounded-md bg-[var(--accent-navy)] px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-[var(--accent-navy-hover)] sm:inline-flex"
          >
            Open Workspace
          </Link>

          <button
            type="button"
            onClick={() => setMobileOpen((p) => !p)}
            aria-expanded={mobileOpen}
            aria-label={mobileOpen ? "Close menu" : "Open menu"}
            className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--ink-primary)] lg:hidden"
          >
            {mobileOpen ? <CloseIcon className="h-4 w-4" /> : <MenuIcon className="h-4 w-4" />}
          </button>
        </div>
      </div>

      {mobileOpen && (
        <nav
          aria-label="Mobile navigation"
          className="border-t border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-3 lg:hidden"
        >
          <div className="grid grid-cols-2 gap-1.5">
            {links.map((item) => (
              <Link
                key={item.label}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                className="rounded-md px-3 py-2 text-sm font-medium text-[var(--ink-secondary)] hover:bg-[var(--bg-muted)] hover:text-[var(--ink-primary)]"
              >
                {item.label}
              </Link>
            ))}
          </div>
        </nav>
      )}
    </header>
  );
}
