"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { CitationCard } from "@/components/CitationCard";
import { api, StructuredSummary } from "@/lib/api";
import { useAppContext } from "@/lib/context";

export default function DocumentSummaryPage() {
  const params = useParams<{ id: string }>();
  const docId = params?.id || "";
  const { language, setActiveDocId } = useAppContext();

  const [summary, setSummary] = useState<StructuredSummary | null>(null);
  const [showOriginal, setShowOriginal] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!docId) return;
    setActiveDocId(docId);
    setLoading(true);
    setError(null);
    api
      .getSummary(docId, language)
      .then((res) => setSummary(res))
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load summary."))
      .finally(() => setLoading(false));
  }, [docId, language, setActiveDocId]);

  const handleDownload = async () => {
    if (!docId) return;
    await api.downloadBlob(
      `/api/v1/documents/${docId}/export-summary?language=${encodeURIComponent(language)}`,
      `${docId}_summary_${language}.txt`
    );
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Structured Judgment Summary</h1>
          <p className="text-xs text-slate-600">Document ID: {docId} · Language: {language.toUpperCase()}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setShowOriginal((prev) => !prev)}
            className="rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-100"
          >
            {showOriginal ? "Show Simple / Translated View" : "Toggle Original English Text"}
          </button>
          <button
            type="button"
            onClick={handleDownload}
            className="rounded-lg bg-indigo-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-800"
          >
            Download Summary (.txt)
          </button>
          <Link
            href={`/documents/${docId}/evidence`}
            className="rounded-lg border border-indigo-200 bg-indigo-50 px-3.5 py-2 text-xs font-semibold text-indigo-900 hover:bg-indigo-100"
          >
            Full Source Paragraphs
          </Link>
        </div>
      </div>

      {loading && <p className="text-sm text-slate-600">Generating structured summary...</p>}
      {error && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          {error}
        </div>
      )}

      {summary && (
        <div className="space-y-4">
          {summary.sections.map((sec) => (
            <section
              key={sec.key}
              className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs space-y-3"
            >
              <h2 className="text-lg font-bold text-slate-900">{sec.title}</h2>
              <p className="text-sm leading-relaxed text-slate-800">
                {showOriginal ? sec.content : sec.translated_content || sec.content}
              </p>
              {!showOriginal && sec.translated_content && sec.translated_content !== sec.content && (
                <div className="rounded bg-slate-50 p-2.5 text-xs text-slate-600">
                  <strong>Original English Text:</strong> {sec.content}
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
        </div>
      )}
    </div>
  );
}
