"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import React, { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useAppContext } from "@/lib/context";
import { isSupabaseConfigured } from "@/lib/supabase";
import { DisclaimerBanner } from "./DisclaimerBanner";
import {
  CalendarIcon,
  ChevronRightIcon,
  CloseIcon,
  DocumentIcon,
  FileDraftIcon,
  GlobeIcon,
  MenuIcon,
  NyayaSealIcon,
  QuoteIcon,
  SearchIcon,
  ShieldIcon,
  UploadIcon,
} from "./Icons";
import { LANG_OPTIONS, Navbar } from "./Navbar";

function getBreadcrumbs(pathname: string, activeDocId: string | null) {
  const crumbs: { label: string; href: string }[] = [{ label: "Home", href: "/" }];
  if (pathname.startsWith("/upload")) crumbs.push({ label: "Document Library", href: "/upload" });
  else if (pathname.includes("/summary")) crumbs.push({ label: "Structured Summary", href: pathname });
  else if (pathname.includes("/evidence")) crumbs.push({ label: "Source Evidence", href: pathname });
  else if (pathname.startsWith("/qa")) crumbs.push({ label: "Grounded Q&A", href: "/qa" });
  else if (pathname.startsWith("/deadlines")) crumbs.push({ label: "Deadlines & Reminders", href: "/deadlines" });
  else if (pathname.startsWith("/legal-aid")) crumbs.push({ label: "Legal-Aid Eligibility", href: "/legal-aid" });
  else if (pathname.startsWith("/complaints")) crumbs.push({ label: "Complaint Studio", href: "/complaints" });

  if (activeDocId && (pathname.includes("/summary") || pathname.includes("/evidence"))) {
    crumbs.splice(1, 0, { label: "Documents", href: "/upload" });
  }
  return crumbs;
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { language, setLanguage, activeDocId, setActiveDocId, documents, sessionReady } = useAppContext();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [backendStatus, setBackendStatus] = useState<"checking" | "online" | "neural" | "offline">("checking");

  useEffect(() => {
    api
      .getHealth()
      .then((h) => setBackendStatus(h.readiness === "ready" || h.readiness === "ready_local_neural" ? "neural" : "online"))
      .catch(() => setBackendStatus("offline"));
  }, []);

  useEffect(() => {
    setDrawerOpen(false);
  }, [pathname]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setDrawerOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Public Editorial Landing Page layout
  if (pathname === "/") {
    return (
      <div className="flex min-h-screen flex-col">
        <Navbar />
        <main id="main-content" className="flex-1">
          {children}
        </main>
        <DisclaimerBanner />
      </div>
    );
  }

  const readyDocs = documents.filter((d) => d.status === "ready");
  const summaryHref = activeDocId ? `/summary?id=${encodeURIComponent(activeDocId)}` : "/summary?id=sample_consumer_judgment";
  const evidenceHref = activeDocId ? `/evidence?id=${encodeURIComponent(activeDocId)}` : "/evidence?id=sample_consumer_judgment";

  const navGroups = [
    {
      title: "Document Workspace",
      items: [
        { href: "/upload", label: "Upload & Library", icon: UploadIcon, match: "/upload" },
        { href: summaryHref, label: "Judgment Summary", icon: DocumentIcon, match: "/summary" },
        { href: evidenceHref, label: "Source Evidence", icon: QuoteIcon, match: "/evidence" },
        { href: "/qa", label: "Multilingual Q&A", icon: SearchIcon, match: "/qa" },
      ],
    },
    {
      title: "Citizen Action Tools",
      items: [
        { href: "/deadlines", label: "Deadlines & Reminders", icon: CalendarIcon, match: "/deadlines" },
        { href: "/legal-aid", label: "NALSA Legal-Aid Check", icon: ShieldIcon, match: "/legal-aid" },
        { href: "/complaints", label: "Complaint Draft Studio", icon: FileDraftIcon, match: "/complaints" },
      ],
    },
  ];

  const breadcrumbs = getBreadcrumbs(pathname, activeDocId);

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between bg-[var(--bg-surface)] px-4 py-5">
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <Link href="/" className="flex items-center gap-2.5 text-[var(--ink-primary)]">
            <span className="flex h-8 w-8 items-center justify-center rounded-md bg-[var(--accent-navy)] text-white">
              <NyayaSealIcon className="h-4.5 w-4.5" />
            </span>
            <span className="leading-tight">
              <span className="block font-editorial text-lg font-semibold">NyayaSetu</span>
              <span className="block text-[10px] font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
                Citizen Workspace
              </span>
            </span>
          </Link>
          <button
            type="button"
            onClick={() => setDrawerOpen(false)}
            aria-label="Close navigation menu"
            className="rounded p-1 text-[var(--ink-muted)] hover:bg-[var(--bg-muted)] lg:hidden"
          >
            <CloseIcon className="h-4 w-4" />
          </button>
        </div>

        {/* Active Document Switcher */}
        <div className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5">
          <label
            htmlFor="sidebar-active-doc"
            className="block text-[10px] font-bold uppercase tracking-wider text-[var(--ink-muted)]"
          >
            Active Case Document
          </label>
          <select
            id="sidebar-active-doc"
            value={activeDocId || "sample_consumer_judgment"}
            onChange={(e) => {
              const id = e.target.value || null;
              setActiveDocId(id);
              if (id && (pathname.includes("/summary") || pathname.includes("/evidence"))) {
                const view = pathname.includes("/evidence") ? "/evidence" : "/summary";
                router.push(`${view}?id=${encodeURIComponent(id)}`);
              }
            }}
            className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-xs font-medium text-[var(--ink-primary)]"
          >
            <option value="sample_consumer_judgment">
              Sample Judgment (Pune Consumer Order)
            </option>
            {readyDocs.map((d) => (
              <option key={d.document_id} value={d.document_id}>
                {d.filename} ({d.page_count}p)
              </option>
            ))}
          </select>
        </div>

        {/* Navigation Groups */}
        <nav aria-label="Workspace navigation" className="space-y-5">
          {navGroups.map((grp) => (
            <div key={grp.title}>
              <p className="mb-1.5 px-2 text-[11px] font-bold uppercase tracking-wider text-[var(--ink-muted)]">
                {grp.title}
              </p>
              <ul className="space-y-0.5">
                {grp.items.map((item) => {
                  const Icon = item.icon;
                  const active = pathname.includes(item.match);
                  return (
                    <li key={item.label}>
                      <Link
                        href={item.href}
                        className={`flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm font-medium transition ${
                          active
                            ? "bg-[var(--accent-navy)] text-white"
                            : "text-[var(--ink-secondary)] hover:bg-[var(--bg-muted)] hover:text-[var(--ink-primary)]"
                        }`}
                      >
                        <Icon className="h-4 w-4 shrink-0" />
                        <span className="truncate">{item.label}</span>
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </nav>
      </div>

      <div className="space-y-2 border-t border-[var(--border-subtle)] pt-4 text-[11px] text-[var(--ink-muted)]">
        <div className="flex items-center justify-between">
          <span>Session Isolation</span>
          <span
            className={`font-semibold ${
              sessionReady ? "text-[var(--status-verified)]" : "text-[var(--ink-muted)]"
            }`}
          >
            {sessionReady ? "Active" : "Connecting"}
          </span>
        </div>
        <div className="flex items-center justify-between">
          <span>Supabase Cloud</span>
          <span
            className={`font-semibold ${
              isSupabaseConfigured ? "text-[var(--status-verified)]" : "text-[var(--ink-muted)]"
            }`}
          >
            {isSupabaseConfigured ? "Connected" : "Local"}
          </span>
        </div>
        <div className="flex items-center justify-between">
          <span>Analysis API</span>
          <span
            className={`font-semibold ${
              backendStatus === "checking" ? "text-[var(--ink-muted)]" : "text-[var(--status-verified)]"
            }`}
          >
            {backendStatus === "neural"
              ? "Local Neural Ready"
              : backendStatus === "online"
              ? "Backend Connected"
              : backendStatus === "offline"
              ? "Browser PDF Active"
              : "Checking"}
          </span>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-[var(--bg-canvas)]">
      {/* Desktop Fixed Sidebar */}
      <aside className="hidden w-64 shrink-0 border-r border-[var(--border-subtle)] lg:block">
        <div className="sticky top-0 h-screen overflow-y-auto">{sidebarContent}</div>
      </aside>

      {/* Mobile Drawer Sidebar */}
      {drawerOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden" role="dialog" aria-modal="true">
          <div
            className="fixed inset-0 bg-black/40"
            onClick={() => setDrawerOpen(false)}
            aria-hidden="true"
          />
          <div className="relative z-10 w-72 max-w-[85vw] border-r border-[var(--border-subtle)] bg-[var(--bg-surface)] shadow-xl">
            {sidebarContent}
          </div>
        </div>
      )}

      {/* Workspace Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 border-b border-[var(--border-subtle)] bg-[var(--bg-surface)]/95 backdrop-blur-xs">
          <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 py-3 sm:px-6">
            <div className="flex min-w-0 items-center gap-2.5">
              <button
                type="button"
                onClick={() => setDrawerOpen(true)}
                aria-label="Open workspace navigation"
                className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--ink-primary)] lg:hidden"
              >
                <MenuIcon className="h-4 w-4" />
              </button>

              <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1 text-xs sm:text-sm">
                {breadcrumbs.map((crumb, idx) => (
                  <React.Fragment key={crumb.href + crumb.label}>
                    {idx > 0 && <ChevronRightIcon className="h-3.5 w-3.5 shrink-0 text-[var(--ink-muted)]" />}
                    {idx === breadcrumbs.length - 1 ? (
                      <span className="truncate font-semibold text-[var(--ink-primary)]">
                        {crumb.label}
                      </span>
                    ) : (
                      <Link
                        href={crumb.href}
                        className="truncate text-[var(--ink-muted)] hover:text-[var(--accent-navy)] hover:underline"
                      >
                        {crumb.label}
                      </Link>
                    )}
                  </React.Fragment>
                ))}
              </nav>
            </div>

            <div className="flex shrink-0 items-center gap-2">
              <div className="flex items-center gap-1.5 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5">
                <GlobeIcon className="h-3.5 w-3.5 text-[var(--ink-muted)]" />
                <label htmlFor="workspace-lang-select" className="sr-only">
                  Output language
                </label>
                <select
                  id="workspace-lang-select"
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
            </div>
          </div>
        </header>

        <main id="main-content" className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6 sm:py-8">
          {children}
        </main>

        <DisclaimerBanner compact />
      </div>
    </div>
  );
}
