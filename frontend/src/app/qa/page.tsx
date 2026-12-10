"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { CitationCard } from "@/components/CitationCard";
import { api, QAResponse } from "@/lib/api";
import { useAppContext } from "@/lib/context";

export default function QAPage() {
  const { language, activeDocId, setActiveDocId, documents } = useAppContext();
  const [selectedDoc, setSelectedDoc] = useState<string>(activeDocId || "");
  const [question, setQuestion] = useState("");
  const [includeExternal, setIncludeExternal] = useState(true);
  const [showEnglishOriginal, setShowEnglishOriginal] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<QAResponse | null>(null);

  useEffect(() => {
    if (activeDocId && !selectedDoc) setSelectedDoc(activeDocId);
  }, [activeDocId, selectedDoc]);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const prefill = window.sessionStorage.getItem("nyayasetu_prefill_q");
      if (prefill) {
        setQuestion(prefill);
        window.sessionStorage.removeItem("nyayasetu_prefill_q");
      }
    }
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!question.trim()) return;
    setLoading(true);
    setError(null);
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
      <div>
        <h1 className="text-2xl font-bold text-slate-900">
          Document-Grounded Multilingual Q&amp;A
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Ask in your selected language ({language.toUpperCase()}). Every factual claim is verified
          against retrieved paragraphs. If evidence is missing, the system tells you honestly.
        </p>
      </div>

      <form
        onSubmit={handleSubmit}
        className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs space-y-4"
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="qa-doc-select" className="block text-xs font-semibold text-slate-700">
              Target Document (optional for general statutory questions)
            </label>
            <select
              id="qa-doc-select"
              value={selectedDoc}
              onChange={(e) => {
                setSelectedDoc(e.target.value);
                if (e.target.value) setActiveDocId(e.target.value);
              }}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">No document selected (Question-first mode)</option>
              {documents
                .filter((d) => d.status === "ready")
                .map((d) => (
                  <option key={d.document_id} value={d.document_id}>
                    {d.filename} ({d.page_count}p)
                  </option>
                ))}
            </select>
          </div>

          <div className="flex items-end">
            <label className="flex items-center gap-2 text-sm text-slate-700">
              <input
                type="checkbox"
                checked={includeExternal}
                onChange={(e) => setIncludeExternal(e.target.checked)}
                className="h-4 w-4 rounded border-slate-300"
              />
              Cross-reference verified India Code / NALSA sources
            </label>
          </div>
        </div>

        <div>
          <label htmlFor="qa-question-input" className="block text-xs font-semibold text-slate-700">
            Your Question
          </label>
          <textarea
            id="qa-question-input"
            rows={3}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="e.g., What did the court order the opposite party to pay? or इस आदेश में क्या निर्णय हुआ?"
            className="mt-1 w-full rounded-lg border border-slate-300 p-3 text-sm focus:border-indigo-600 focus:outline-none"
          />
        </div>

        <button
          type="submit"
          disabled={loading}
          className="rounded-lg bg-indigo-700 px-5 py-2.5 text-sm font-semibold text-white hover:bg-indigo-800 disabled:opacity-60"
        >
          {loading ? "Retrieving & Verifying Citations..." : "Get Grounded Answer"}
        </button>
      </form>

      {error && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          {error}
        </div>
      )}

      {result && (
        <div className="space-y-4">
          <section
            className={`rounded-xl border p-6 shadow-xs ${
              result.insufficient_evidence
                ? "border-amber-300 bg-amber-50/70"
                : "border-slate-200 bg-white"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-lg font-bold text-slate-900">Answer</h2>
              {result.language !== "en" && (
                <button
                  type="button"
                  onClick={() => setShowEnglishOriginal((p) => !p)}
                  className="text-xs font-semibold text-indigo-700 underline"
                >
                  {showEnglishOriginal ? "Show Translated Answer" : "View Original English Answer"}
                </button>
              )}
            </div>

            <p className="mt-3 text-base leading-relaxed text-slate-900">
              {showEnglishOriginal ? result.original_english_answer : result.answer}
            </p>

            {result.needs_document_upload && (
              <div className="mt-4">
                <Link
                  href="/upload"
                  className="inline-block rounded-lg bg-indigo-700 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-800"
                >
                  Upload Your Legal PDF Now
                </Link>
              </div>
            )}

            {result.grounding && (
              <div className="mt-4 flex flex-wrap gap-3 text-xs text-slate-600">
                <span>Citation completeness: {(result.grounding.citation_completeness * 100).toFixed(0)}%</span>
                <span>Citation correctness: {(result.grounding.citation_correctness * 100).toFixed(0)}%</span>
                <span>Citation precision: {(result.grounding.citation_precision * 100).toFixed(0)}%</span>
                <span>Engine: {result.translation_engine}</span>
              </div>
            )}

            {result.possible_next_steps.length > 0 && (
              <div className="mt-4 border-t border-slate-200 pt-3">
                <h3 className="text-xs font-bold uppercase text-slate-700">Possible Next Steps</h3>
                <ul className="mt-1 list-disc pl-5 text-xs text-slate-700">
                  {result.possible_next_steps.map((step, i) => (
                    <li key={i}>{step}</li>
                  ))}
                </ul>
              </div>
            )}
          </section>

          {result.citations.length > 0 && (
            <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs space-y-3">
              <h2 className="text-lg font-bold text-slate-900">
                Supporting Source Paragraphs ({result.citations.length})
              </h2>
              {result.citations.map((cit) => (
                <CitationCard key={cit.citation_id} citation={cit} documentId={result.document_id} />
              ))}
            </section>
          )}
        </div>
      )}
    </div>
  );
}
