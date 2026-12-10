"use client";

import Link from "next/link";
import { useState } from "react";
import { CitationItem } from "@/lib/api";

export function CitationCard({
  citation,
  documentId,
}: {
  citation: CitationItem;
  documentId?: string | null;
}) {
  const [expanded, setExpanded] = useState(false);
  const isExternal = citation.source_type === "external_legal_source";

  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`rounded px-2 py-0.5 text-xs font-semibold ${
              isExternal
                ? "bg-emerald-100 text-emerald-900"
                : "bg-indigo-100 text-indigo-900"
            }`}
          >
            {isExternal ? "Verified External Statute" : "Uploaded Document"}
          </span>
          <span className="font-medium text-slate-800">
            Page {citation.page_number} · {citation.paragraph_id}
          </span>
          {citation.section_reference && (
            <span className="text-xs text-slate-600">({citation.section_reference})</span>
          )}
        </div>
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() => setExpanded((prev) => !prev)}
            className="text-xs font-semibold text-indigo-700 underline"
          >
            {expanded ? "Hide original paragraph" : "View original paragraph"}
          </button>
          {!isExternal && (documentId || citation.source_document) && (
            <Link
              href={`/documents/${documentId || citation.source_document}/evidence?para=${encodeURIComponent(
                citation.paragraph_id
              )}`}
              className="text-xs font-semibold text-slate-700 underline"
            >
              Open in Evidence View
            </Link>
          )}
          {citation.source_url && (
            <a
              href={citation.source_url}
              target="_blank"
              rel="noreferrer"
              className="text-xs font-semibold text-emerald-700 underline"
            >
              Official Source
            </a>
          )}
        </div>
      </div>

      {expanded && (
        <blockquote className="mt-2 border-l-4 border-indigo-400 bg-white p-2.5 text-xs leading-relaxed text-slate-800">
          {citation.original_source_text}
        </blockquote>
      )}
    </div>
  );
}
