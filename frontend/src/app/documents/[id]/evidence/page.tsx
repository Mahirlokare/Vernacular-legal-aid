"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ExtractedParagraph } from "@/lib/api";
import { useAppContext } from "@/lib/context";

export default function EvidenceViewerPage() {
  const params = useParams<{ id: string }>();
  const docId = params?.id || "";
  const { setActiveDocId } = useAppContext();

  const [paragraphs, setParagraphs] = useState<ExtractedParagraph[]>([]);
  const [highlightPara, setHighlightPara] = useState<string>("");
  const [pageFilter, setPageFilter] = useState<string>("all");
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const sp = new URLSearchParams(window.location.search);
      const p = sp.get("para") || "";
      setHighlightPara(p);
    }
  }, []);

  useEffect(() => {
    if (!docId) return;
    setActiveDocId(docId);
    setLoading(true);
    api
      .getParagraphs(docId)
      .then((list) => setParagraphs(list))
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load paragraphs."))
      .finally(() => setLoading(false));
  }, [docId, setActiveDocId]);

  const pages = Array.from(new Set(paragraphs.map((p) => p.page_number))).sort((a, b) => a - b);
  const visible =
    pageFilter === "all"
      ? paragraphs
      : paragraphs.filter((p) => String(p.page_number) === pageFilter);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Original Source Evidence</h1>
          <p className="text-xs text-slate-600">
            Exact extracted paragraphs, page numbers, and OCR metadata for Document {docId}.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <select
            aria-label="Filter by page"
            value={pageFilter}
            onChange={(e) => setPageFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
          >
            <option value="all">All Pages ({paragraphs.length} paragraphs)</option>
            {pages.map((pg) => (
              <option key={pg} value={String(pg)}>
                Page {pg}
              </option>
            ))}
          </select>
          <Link
            href={`/documents/${docId}/summary`}
            className="rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-900"
          >
            Back to Summary
          </Link>
        </div>
      </div>

      {loading && <p className="text-sm text-slate-600">Loading extracted source paragraphs...</p>}
      {error && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          {error}
        </div>
      )}

      <div className="space-y-3">
        {visible.map((p) => {
          const isHighlighted = highlightPara && p.paragraph_id === highlightPara;
          return (
            <article
              key={p.paragraph_id}
              id={p.paragraph_id}
              className={`rounded-xl border p-4 shadow-xs ${
                isHighlighted
                  ? "border-indigo-600 bg-indigo-50/70 ring-2 ring-indigo-200"
                  : "border-slate-200 bg-white"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded bg-slate-100 px-2 py-0.5 font-semibold text-slate-800">
                    Page {p.page_number} · {p.paragraph_id}
                  </span>
                  <span className="rounded bg-indigo-50 px-2 py-0.5 font-medium text-indigo-800">
                    {p.section_type}
                  </span>
                </div>
                <span>
                  Method: {p.extraction_method}
                  {p.ocr_confidence !== null && p.ocr_confidence !== undefined
                    ? ` (OCR conf: ${p.ocr_confidence}%)`
                    : ""}
                </span>
              </div>
              <p className="mt-2 text-sm leading-relaxed text-slate-900">{p.original_text}</p>
            </article>
          );
        })}
      </div>
    </div>
  );
}
