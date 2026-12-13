"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { CitationCard } from "@/components/CitationCard";
import { EmptyState, InlineAlert, LoadingSkeleton } from "@/components/Feedback";
import { DocumentIcon, DownloadIcon, QuoteIcon } from "@/components/Icons";
import { api, StructuredSummary } from "@/lib/api";
import { useAppContext } from "@/lib/context";
import { SAMPLE_DOC_ID } from "@/lib/sampleFixture";

function SummaryContent() {
  const searchParams = useSearchParams();
  const { language, activeDocId, setActiveDocId } = useAppContext();
  const qId = searchParams.get("id");
  const docId = qId || activeDocId || SAMPLE_DOC_ID;
  const [summary, setSummary] = useState<StructuredSummary | null>(null);
  const [showOriginal, setShowOriginal] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (qId && qId !== SAMPLE_DOC_ID && qId !== activeDocId) {
      setActiveDocId(qId);
    }
  }, [qId, activeDocId, setActiveDocId]);

  useEffect(() => {
    if (!docId) return;
    setSummary(null);
    setLoading(true);
    setError(null);
    api
      .getSummary(docId, language)
      .then((res) => setSummary(res))
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load summary."))
      .finally(() => setLoading(false));
  }, [docId, language]);

  const handleDownload = async () => {
    if (!docId) return;
    if ((docId === SAMPLE_DOC_ID || docId.startsWith("doc_browser_")) && summary) {
      const lines = summary.sections.map(
        (s) => `${s.title}\n${s.translated_content || s.content}\n`
      );
      const blob = new Blob([lines.join("\n")], { type: "text/plain;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${docId}_summary_${language}.txt`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      return;
    }
    await api.downloadBlob(
      `/api/v1/documents/${docId}/export-summary?language=${encodeURIComponent(language)}`,
      `${docId}_summary_${language}.txt`
    );
  };

  return (
    <div className="space-y-6">
      {/* Reading Room Header */}
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[var(--border-subtle)] pb-5">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="font-editorial text-3xl font-medium text-[var(--ink-primary)]">
              Structured Judgment Summary
            </h1>
            {docId === SAMPLE_DOC_ID && (
              <span className="rounded bg-[var(--status-caution-soft)] px-2 py-0.5 text-[11px] font-semibold text-[var(--status-caution)]">
                Sample Fixture
              </span>
            )}
          </div>
          <p className="mt-1 font-mono text-xs text-[var(--ink-muted)]">
            Document: {docId || "—"} · Language: {language.toUpperCase()}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setShowOriginal(false)}
              className={`rounded px-3 py-1.5 font-semibold transition ${
                !showOriginal
                  ? "bg-[var(--accent-navy)] text-white"
                  : "text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]"
              }`}
            >
              Plain / Translated
            </button>
            <button
              type="button"
              onClick={() => setShowOriginal(true)}
              className={`rounded px-3 py-1.5 font-semibold transition ${
                showOriginal
                  ? "bg-[var(--accent-navy)] text-white"
                  : "text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]"
              }`}
            >
              Original English
            </button>
          </div>

          <button
            type="button"
            onClick={handleDownload}
            disabled={!summary}
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 py-2 text-xs font-semibold text-[var(--ink-primary)] hover:bg-[var(--bg-muted)] disabled:opacity-50"
          >
            <DownloadIcon />
            Download (.txt)
          </button>

          <Link
            href={`/evidence?id=${encodeURIComponent(docId || SAMPLE_DOC_ID)}`}
            className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent-navy)] px-3 py-2 text-xs font-semibold text-white hover:bg-[var(--accent-navy-hover)]"
          >
            <QuoteIcon className="h-3.5 w-3.5" />
            All Source Paragraphs
          </Link>
        </div>
      </div>

      {loading && <LoadingSkeleton rows={4} />}
      {error && <InlineAlert variant="error">{error}</InlineAlert>}

      {!loading && !error && summary && summary.sections.length === 0 && (
        <EmptyState
          icon={<DocumentIcon className="h-5 w-5" />}
          title="No structured sections found"
          description="Upload a readable legal PDF or inspect the raw paragraphs in Source Evidence."
          actionLabel="Upload PDF"
          actionHref="/upload"
        />
      )}

      {!loading && summary && summary.sections.length > 0 && (
        <div className="grid gap-8 lg:grid-cols-12">
          {/* Left Sticky Section Index */}
          <aside className="hidden lg:col-span-3 lg:block">
            <div className="sticky top-20 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
              <p className="mb-2.5 text-[11px] font-bold uppercase tracking-wider text-[var(--ink-muted)]">
                Detected Sections
              </p>
              <ul className="space-y-1.5 text-xs">
                {summary.sections.map((sec) => (
                  <li key={sec.key}>
                    <a
                      href={`#sec-${sec.key}`}
                      className="block rounded px-2 py-1 text-[var(--ink-secondary)] transition hover:bg-[var(--bg-muted)] hover:text-[var(--accent-navy)]"
                    >
                      {sec.title}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          </aside>

          {/* Right Wide-Measure Reading Column */}
          <div className="space-y-5 lg:col-span-9">
            {summary.sections.map((sec) => (
              <section
                key={sec.key}
                id={`sec-${sec.key}`}
                className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 space-y-3"
              >
                <h2 className="font-editorial text-xl font-medium text-[var(--ink-primary)]">
                  {sec.title}
                </h2>
                <p className="whitespace-pre-line text-[15px] leading-relaxed text-[var(--ink-primary)]">
                  {showOriginal ? sec.content : sec.translated_content || sec.content}
                </p>

                {!showOriginal && sec.translated_content && sec.translated_content !== sec.content && (
                  <div className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 py-2.5 text-xs text-[var(--ink-secondary)]">
                    <strong className="font-semibold text-[var(--ink-primary)]">
                      Original English Reference:
                    </strong>{" "}
                    {sec.content}
                  </div>
                )}

                {sec.citations.length > 0 && (
                  <div className="space-y-2 pt-2">
                    {sec.citations.map((cit) => (
                      <CitationCard key={cit.citation_id} citation={cit} documentId={docId} />
                    ))}
                  </div>
                )}
              </section>
            ))}

            {summary.uncertainties_and_missing_info.length > 0 && (
              <InlineAlert variant="info" title="Notes & Uncertainties">
                <ul className="list-disc pl-4 text-xs space-y-1">
                  {summary.uncertainties_and_missing_info.map((note, idx) => (
                    <li key={idx}>{note}</li>
                  ))}
                </ul>
              </InlineAlert>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export default function SummaryPage() {
  return (
    <Suspense fallback={<LoadingSkeleton rows={4} />}>
      <SummaryContent />
    </Suspense>
  );
}
