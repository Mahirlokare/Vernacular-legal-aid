"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { CitationCard } from "@/components/CitationCard";
import { EmptyState, InlineAlert, LoadingSkeleton } from "@/components/Feedback";
import { QuoteIcon, SearchIcon } from "@/components/Icons";
import { api, QAResponse } from "@/lib/api";
import { useAppContext } from "@/lib/context";
import { SAMPLE_DOC_ID } from "@/lib/sampleFixture";

const SAMPLE_DOC_QUESTIONS = [
  "What did the court order Zenith Electronics to pay?",
  "What is the limitation period under Section 69 Consumer Protection Act?",
  "What was the serial number of the refrigerator compressor motor?",
];

const GENERAL_DOC_QUESTIONS = [
  "What did the court or authority finally order?",
  "Who are the parties and what are the main facts?",
  "What compliance deadlines or hearing dates are mentioned?",
  "Which statutory sections or Acts are cited in this document?",
];

const STATUTORY_QUESTIONS = [
  "What is the limitation period under Section 69 Consumer Protection Act?",
  "Who is eligible for free legal aid under Section 12?",
];

export default function QAPage() {
  const { language, activeDocId, setActiveDocId, documents } = useAppContext();
  const [selectedDoc, setSelectedDoc] = useState<string>(activeDocId || SAMPLE_DOC_ID);
  const [question, setQuestion] = useState("");
  const [includeExternal, setIncludeExternal] = useState(true);
  const [showEnglishOriginal, setShowEnglishOriginal] = useState(false);
  const [evidenceTab, setEvidenceTab] = useState<"doc" | "ext" | "uncertain">("doc");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<QAResponse | null>(null);

  useEffect(() => {
    if (activeDocId && activeDocId !== selectedDoc) {
      setSelectedDoc(activeDocId);
      setResult(null);
      setError(null);
      setShowEnglishOriginal(false);
    }
  }, [activeDocId]);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const prefill = window.sessionStorage.getItem("nyayasetu_prefill_q");
      if (prefill) {
        setQuestion(prefill);
        window.sessionStorage.removeItem("nyayasetu_prefill_q");
      }
    }
  }, []);

  const suggestedQuestions = !selectedDoc
    ? STATUTORY_QUESTIONS
    : selectedDoc === SAMPLE_DOC_ID
    ? SAMPLE_DOC_QUESTIONS
    : GENERAL_DOC_QUESTIONS;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!question.trim()) return;
    setLoading(true);
    setError(null);
    setResult(null);
    setShowEnglishOriginal(false);
    try {
      const res = await api.askQuestion({
        question: question.trim(),
        document_id: selectedDoc || null,
        language,
        include_external_sources: includeExternal,
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to answer question.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="border-b border-[var(--border-subtle)] pb-5">
        <h1 className="font-editorial text-3xl font-medium text-[var(--ink-primary)]">
          Document-Grounded Multilingual Q&amp;A
        </h1>
        <p className="mt-1 text-sm text-[var(--ink-secondary)]">
          Output Language: <strong className="font-mono">{language.toUpperCase()}</strong>. Claims
          without supporting retrieved passages are stripped automatically; missing evidence triggers
          an explicit refusal rather than guesswork.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left 8 Cols: Inquiry Composer & Verified Response */}
        <div className="space-y-5 lg:col-span-8">
          <form
            onSubmit={handleSubmit}
            className="space-y-4 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5"
          >
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="qa-doc-select" className="block text-xs font-bold uppercase tracking-wider text-[var(--ink-muted)]">
                  Target Document
                </label>
                <select
                  id="qa-doc-select"
                  value={selectedDoc}
                  onChange={(e) => {
                    const next = e.target.value;
                    setSelectedDoc(next);
                    setResult(null);
                    setError(null);
                    setShowEnglishOriginal(false);
                    if (next && next !== SAMPLE_DOC_ID) {
                      setActiveDocId(next);
                    }
                  }}
                  className="mt-1.5 w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--ink-primary)]"
                >
                  <option value="">No document (Question-first / Statutory lookup)</option>
                  <option value={SAMPLE_DOC_ID}>Sample Judgment (Pune Consumer Order)</option>
                  {documents
                    .filter((d) => d.status === "ready")
                    .map((d) => (
                      <option key={d.document_id} value={d.document_id}>
                        {d.filename} ({d.page_count}p)
                      </option>
                    ))}
                </select>
              </div>

              <div className="flex items-end pb-1">
                <label className="flex cursor-pointer items-center gap-2 text-xs font-medium text-[var(--ink-secondary)]">
                  <input
                    type="checkbox"
                    checked={includeExternal}
                    onChange={(e) => setIncludeExternal(e.target.checked)}
                    className="h-4 w-4 rounded border-[var(--border-strong)] accent-[var(--accent-navy)]"
                  />
                  Cross-reference verified India Code &amp; NALSA statutes
                </label>
              </div>
            </div>

            <div>
              <label htmlFor="qa-question-input" className="block text-xs font-bold uppercase tracking-wider text-[var(--ink-muted)]">
                Your Question
              </label>
              <textarea
                id="qa-question-input"
                rows={3}
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="Ask in English, Hindi, Marathi, or Tamil..."
                className="mt-1.5 w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-canvas)] p-3 text-sm text-[var(--ink-primary)]"
              />
              <div className="mt-2 flex flex-wrap gap-1.5">
                {suggestedQuestions.map((sq) => (
                  <button
                    key={sq}
                    type="button"
                    onClick={() => setQuestion(sq)}
                    className="rounded-sm border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-[11px] text-[var(--ink-secondary)] hover:border-[var(--border-strong)] hover:text-[var(--ink-primary)]"
                  >
                    {sq}
                  </button>
                ))}
              </div>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="inline-flex items-center gap-2 rounded-md bg-[var(--accent-navy)] px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-[var(--accent-navy-hover)] disabled:opacity-60"
            >
              <SearchIcon className="h-4 w-4" />
              {loading ? "Retrieving & Verifying Citations..." : "Run Grounded Q&A"}
            </button>
          </form>

          {error && <InlineAlert variant="error">{error}</InlineAlert>}
          {loading && <LoadingSkeleton rows={2} />}

          {!loading && result && (
            <section
              className={`rounded-lg border p-6 space-y-4 ${
                result.insufficient_evidence
                  ? "border-[#e7cf9e] bg-[var(--status-caution-soft)]/70"
                  : "border-[var(--border-subtle)] bg-[var(--bg-surface)]"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] pb-3">
                <div className="flex items-center gap-2">
                  <span
                    className={`rounded px-2 py-0.5 font-mono text-[11px] font-bold uppercase ${
                      result.grounding?.answer_status === "explicit_absence"
                        ? "bg-[var(--status-caution-soft)] text-[var(--status-caution)]"
                        : result.insufficient_evidence
                        ? "bg-[var(--status-caution-soft)] text-[var(--status-caution)]"
                        : result.grounding?.answer_status === "partial" || result.grounding?.answer_status === "degraded_translation"
                        ? "bg-[var(--status-caution-soft)] text-[var(--status-caution)]"
                        : "bg-[var(--status-verified-soft)] text-[var(--status-verified)]"
                    }`}
                  >
                    {result.grounding?.answer_status === "explicit_absence"
                      ? "Explicitly Not Stated in Document"
                      : result.insufficient_evidence
                      ? "Insufficient Evidence"
                      : result.grounding?.answer_status === "partial"
                      ? "Partial Answer (Review Gaps)"
                      : result.grounding?.answer_status === "degraded_translation"
                      ? "English Preserved (Translation Unavailable)"
                      : "Citation Grounded"}
                  </span>
                  <span className="font-mono text-[11px] text-[var(--ink-muted)]">
                    {result.translation_engine}
                  </span>
                </div>

                {result.language !== "en" && (
                  <button
                    type="button"
                    onClick={() => setShowEnglishOriginal((p) => !p)}
                    className="text-xs font-semibold text-[var(--accent-navy)] underline"
                  >
                    {showEnglishOriginal ? "Show Translated Answer" : "View Original English"}
                  </button>
                )}
              </div>

              <p className="whitespace-pre-line text-[15px] leading-relaxed text-[var(--ink-primary)]">
                {showEnglishOriginal ? result.original_english_answer : result.answer}
              </p>

              {(result.translation_engine.includes("translation_unavailable") ||
                result.translation_engine.includes("glossary_fallback") ||
                result.translation_engine.includes("degraded") ||
                result.translation_engine === "sample_fixture_preview" ||
                result.translation_engine === "supabase_statute_lookup") && (
                <InlineAlert variant="warning">
                  Translation / mode notice ({result.translation_engine}): Complete neural or LLM translation is not active for this response, so verified English text is preserved without mixed-language substitution. Inspect exact wording against the English source citations below.
                </InlineAlert>
              )}

              {result.grounding?.missing_question_aspects && result.grounding.missing_question_aspects.length > 0 && (
                <InlineAlert variant="warning" title="Partial Answer Notice">
                  <ul className="list-disc pl-4 text-xs space-y-1">
                    {result.grounding.missing_question_aspects.map((gap, idx) => (
                      <li key={idx}>{gap}</li>
                    ))}
                  </ul>
                </InlineAlert>
              )}

              {result.needs_document_upload && (
                <div>
                  <Link
                    href="/upload"
                    className="inline-flex rounded-md bg-[var(--accent-navy)] px-4 py-2 text-xs font-semibold text-white"
                  >
                    Upload Your Legal PDF
                  </Link>
                </div>
              )}

              {result.grounding && !result.insufficient_evidence && result.grounding.metrics_reliable !== false && result.grounding.answer_status === "complete" ? (
                <div className="grid grid-cols-3 gap-3 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-center">
                  <div>
                    <div className="text-[10px] font-bold uppercase text-[var(--ink-muted)]">
                      Citation Coverage
                    </div>
                    <div className="font-mono text-sm font-semibold text-[var(--ink-primary)]">
                      {(result.grounding.citation_completeness * 100).toFixed(0)}%
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] font-bold uppercase text-[var(--ink-muted)]">
                      Claim Support
                    </div>
                    <div className="font-mono text-sm font-semibold text-[var(--status-verified)]">
                      {(result.grounding.citation_correctness * 100).toFixed(0)}%
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] font-bold uppercase text-[var(--ink-muted)]">
                      Citation Precision
                    </div>
                    <div className="font-mono text-sm font-semibold text-[var(--accent-navy)]">
                      {(result.grounding.citation_precision * 100).toFixed(0)}%
                    </div>
                  </div>
                </div>
              ) : result.grounding && !result.insufficient_evidence && (
                <div className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 py-2.5 text-xs text-[var(--ink-secondary)]">
                  Estimated question coverage:{" "}
                  <strong className="font-mono text-[var(--ink-primary)]">
                    {((result.grounding.question_coverage ?? result.grounding.citation_completeness) * 100).toFixed(0)}%
                  </strong>
                  {" · "}
                  Unverified or degraded responses suppress full 100% quality badges.
                </div>
              )}

              {/* Evidence Breakdown Tabs */}
              <div className="border-t border-[var(--border-subtle)] pt-3">
                <div className="flex flex-wrap gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() => setEvidenceTab("doc")}
                    className={`rounded px-2.5 py-1 font-semibold ${
                      evidenceTab === "doc"
                        ? "bg-[var(--accent-navy)] text-white"
                        : "bg-[var(--bg-muted)] text-[var(--ink-secondary)]"
                    }`}
                  >
                    Document Facts ({result.evidence_breakdown.explicit_document_facts.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => setEvidenceTab("ext")}
                    className={`rounded px-2.5 py-1 font-semibold ${
                      evidenceTab === "ext"
                        ? "bg-[var(--accent-navy)] text-white"
                        : "bg-[var(--bg-muted)] text-[var(--ink-secondary)]"
                    }`}
                  >
                    Verified Statutes ({result.evidence_breakdown.verified_external_sources.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => setEvidenceTab("uncertain")}
                    className={`rounded px-2.5 py-1 font-semibold ${
                      evidenceTab === "uncertain"
                        ? "bg-[var(--accent-navy)] text-white"
                        : "bg-[var(--bg-muted)] text-[var(--ink-secondary)]"
                    }`}
                  >
                    Gaps / Unverified ({result.evidence_breakdown.cannot_be_determined.length})
                  </button>
                </div>

                <div className="mt-2.5 text-xs text-[var(--ink-secondary)]">
                  {evidenceTab === "doc" && (
                    <ul className="list-disc space-y-1 pl-4">
                      {result.evidence_breakdown.explicit_document_facts.length === 0 ? (
                        <li>No explicit document passages cited for this query.</li>
                      ) : (
                        result.evidence_breakdown.explicit_document_facts.map((t, i) => (
                          <li key={i}>{t}</li>
                        ))
                      )}
                    </ul>
                  )}
                  {evidenceTab === "ext" && (
                    <ul className="list-disc space-y-1 pl-4">
                      {result.evidence_breakdown.verified_external_sources.length === 0 ? (
                        <li>No external India Code or NALSA provision required.</li>
                      ) : (
                        result.evidence_breakdown.verified_external_sources.map((t, i) => (
                          <li key={i}>{t}</li>
                        ))
                      )}
                    </ul>
                  )}
                  {evidenceTab === "uncertain" && (
                    <ul className="list-disc space-y-1 pl-4">
                      {result.evidence_breakdown.cannot_be_determined.length === 0 ? (
                        <li>No unsupported claims were detected or removed.</li>
                      ) : (
                        result.evidence_breakdown.cannot_be_determined.map((t, i) => (
                          <li key={i}>{t}</li>
                        ))
                      )}
                    </ul>
                  )}
                </div>
              </div>
            </section>
          )}
        </div>

        {/* Right 4 Cols: Dedicated Supporting Evidence Rail */}
        <aside className="lg:col-span-4">
          <div className="sticky top-20 space-y-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
            <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-2.5">
              <h2 className="font-editorial text-lg font-medium text-[var(--ink-primary)]">
                Supporting Citations
              </h2>
              <span className="font-mono text-xs text-[var(--ink-muted)]">
                {result?.citations.length || 0}
              </span>
            </div>

            {!result || result.citations.length === 0 ? (
              <EmptyState
                icon={<QuoteIcon className="h-4 w-4" />}
                title="Evidence Rail"
                description="Ask a question on the left to inspect verbatim source paragraphs and official statutory links here."
              />
            ) : (
              <div className="space-y-2.5">
                {result.citations.map((cit) => (
                  <CitationCard
                    key={cit.citation_id}
                    citation={cit}
                    documentId={result.document_id}
                  />
                ))}
              </div>
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}
