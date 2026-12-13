"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { EmptyState, InlineAlert, LoadingSkeleton } from "@/components/Feedback";
import { QuoteIcon, SearchIcon } from "@/components/Icons";
import { api, ExtractedParagraph } from "@/lib/api";
import { useAppContext } from "@/lib/context";
import { SAMPLE_DOC_ID } from "@/lib/sampleFixture";

function EvidenceContent() {
  const searchParams = useSearchParams();
  const { activeDocId, setActiveDocId } = useAppContext();
  const qId = searchParams.get("id");
  const highlightPara = searchParams.get("para") || "";
  const docId = qId || activeDocId || SAMPLE_DOC_ID;
  const [paragraphs, setParagraphs] = useState<ExtractedParagraph[]>([]);
  const [pageFilter, setPageFilter] = useState<string>("all");
  const [sectionFilter, setSectionFilter] = useState<string>("all");
  const [searchText, setSearchText] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (qId && qId !== SAMPLE_DOC_ID && qId !== activeDocId) {
      setActiveDocId(qId);
    }
  }, [qId, activeDocId, setActiveDocId]);

  useEffect(() => {
    if (!docId) return;
    setParagraphs([]);
    setPageFilter("all");
    setSectionFilter("all");
    setSearchText("");
    setLoading(true);
    setError(null);
    api
      .getParagraphs(docId)
      .then((list) => setParagraphs(list))
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load paragraphs."))
      .finally(() => setLoading(false));
  }, [docId]);

  useEffect(() => {
    if (highlightPara && paragraphs.length > 0) {
      const el = document.getElementById(highlightPara);
      if (el) el.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [highlightPara, paragraphs]);

  const pages = Array.from(new Set(paragraphs.map((p) => p.page_number))).sort((a, b) => a - b);
  const sectionTypes = Array.from(new Set(paragraphs.map((p) => p.section_type)));

  const visible = paragraphs.filter((p) => {
    if (pageFilter !== "all" && String(p.page_number) !== pageFilter) return false;
    if (sectionFilter !== "all" && p.section_type !== sectionFilter) return false;
    const queryTokens = searchText.trim().toLowerCase().split(/\s+/).filter(Boolean);
    if (queryTokens.length > 0) {
      const haystack = `${p.original_text} ${p.paragraph_id} ${p.section_type.replaceAll("_", " ")} ${
        p.section_heading || ""
      } page ${p.page_number}`.toLowerCase();
      if (!queryTokens.every((tok) => haystack.includes(tok))) {
        return false;
      }
    }
    return true;
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[var(--border-subtle)] pb-5">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="font-editorial text-3xl font-medium text-[var(--ink-primary)]">
              Original Source Evidence Ledger
            </h1>
            {docId === SAMPLE_DOC_ID && (
              <span className="rounded bg-[var(--status-caution-soft)] px-2 py-0.5 text-[11px] font-semibold text-[var(--status-caution)]">
                Sample Fixture
              </span>
            )}
          </div>
          <p className="mt-1 font-mono text-xs text-[var(--ink-muted)]">
            Verbatim extracted text with page boundaries &amp; paragraph IDs · Document {docId || "—"}
          </p>
        </div>

        <Link
          href={`/summary?id=${encodeURIComponent(docId || SAMPLE_DOC_ID)}`}
          className="rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 py-2 text-xs font-semibold text-[var(--ink-primary)] hover:bg-[var(--bg-muted)]"
        >
          Back to Summary
        </Link>
      </div>

      {/* Sticky Filter Toolbar */}
      <div className="sticky top-14 z-10 space-y-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 shadow-xs">
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="relative sm:col-span-2">
            <SearchIcon className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[var(--ink-muted)]" />
            <input
              type="text"
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              placeholder="Search verbatim text or paragraph ID (e.g. p_2_003)..."
              aria-label="Search extracted paragraphs"
              className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-canvas)] py-2 pl-9 pr-3 text-sm text-[var(--ink-primary)]"
            />
          </div>

          <select
            aria-label="Filter by page"
            value={pageFilter}
            onChange={(e) => setPageFilter(e.target.value)}
            className="rounded-md border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--ink-primary)]"
          >
            <option value="all">All Pages ({paragraphs.length} paragraphs)</option>
            {pages.map((pg) => (
              <option key={pg} value={String(pg)}>
                Page {pg}
              </option>
            ))}
          </select>
        </div>

        {sectionTypes.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setSectionFilter("all")}
              className={`rounded-sm px-2.5 py-1 text-[11px] font-semibold transition ${
                sectionFilter === "all"
                  ? "bg-[var(--accent-navy)] text-white"
                  : "bg-[var(--bg-muted)] text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]"
              }`}
            >
              All Sections
            </button>
            {sectionTypes.map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => setSectionFilter(st)}
                className={`rounded-sm px-2.5 py-1 text-[11px] font-semibold capitalize transition ${
                  sectionFilter === st
                    ? "bg-[var(--accent-navy)] text-white"
                    : "bg-[var(--bg-muted)] text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]"
                }`}
              >
                {st.replaceAll("_", " ")}
              </button>
            ))}
          </div>
        )}
      </div>

      {loading && <LoadingSkeleton rows={4} />}
      {error && <InlineAlert variant="error">{error}</InlineAlert>}

      {!loading && !error && visible.length === 0 && (
        <EmptyState
          icon={<QuoteIcon className="h-5 w-5" />}
          title="No matching paragraphs"
          description="Try clearing the search query or selecting All Pages."
          actionLabel="Reset Filters"
          onAction={() => {
            setPageFilter("all");
            setSectionFilter("all");
            setSearchText("");
          }}
        />
      )}

      <div className="space-y-3">
        {visible.map((p) => {
          const isHighlighted = highlightPara && p.paragraph_id === highlightPara;
          return (
            <article
              key={p.paragraph_id}
              id={p.paragraph_id}
              className={`rounded-lg border p-4 transition ${
                isHighlighted
                  ? "border-[var(--accent-navy)] bg-[var(--accent-navy-soft)]/50 ring-2 ring-[var(--accent-navy)]/30"
                  : "border-[var(--border-subtle)] bg-[var(--bg-surface)]"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] pb-2 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded bg-[var(--bg-muted)] px-2 py-0.5 font-mono text-[11px] font-semibold text-[var(--ink-primary)]">
                    Page {p.page_number} · {p.paragraph_id}
                  </span>
                  <span className="rounded bg-[var(--accent-navy-soft)] px-2 py-0.5 text-[11px] font-semibold capitalize text-[var(--accent-navy)]">
                    {p.section_type.replaceAll("_", " ")}
                  </span>
                </div>
                <span className="font-mono text-[11px] text-[var(--ink-muted)]">
                  {p.extraction_method}
                  {p.ocr_confidence !== null && p.ocr_confidence !== undefined
                    ? ` · OCR ${p.ocr_confidence}%`
                    : ""}
                </span>
              </div>
              <p className="mt-2.5 text-sm leading-relaxed text-[var(--ink-primary)]">
                {p.original_text}
              </p>
            </article>
          );
        })}
      </div>
    </div>
  );
}

export default function EvidencePage() {
  return (
    <Suspense fallback={<LoadingSkeleton rows={4} />}>
      <EvidenceContent />
    </Suspense>
  );
}
