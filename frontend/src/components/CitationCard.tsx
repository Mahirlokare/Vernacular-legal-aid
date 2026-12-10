"use client";

import Link from "next/link";
import { useState } from "react";
import { CitationItem } from "@/lib/api";
import { ExternalLinkIcon, QuoteIcon } from "./Icons";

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
    <div className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)]/70 p-3 text-xs transition hover:border-[var(--border-strong)]">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-semibold ${
              isExternal
                ? "bg-[var(--status-verified-soft)] text-[var(--status-verified)]"
                : "bg-[var(--accent-navy-soft)] text-[var(--accent-navy)]"
            }`}
          >
            <QuoteIcon className="h-3 w-3" />
            {isExternal ? "Verified Statute" : "Uploaded PDF"}
          </span>
          <span className="font-mono text-[11px] font-semibold text-[var(--ink-primary)]">
            Page {citation.page_number} · {citation.paragraph_id}
          </span>
          {citation.section_reference && (
            <span className="text-[11px] text-[var(--ink-muted)]">
              ({citation.section_reference.replaceAll("_", " ")})
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={() => setExpanded((prev) => !prev)}
            aria-expanded={expanded}
            className="font-semibold text-[var(--accent-navy)] underline underline-offset-2 hover:text-[var(--accent-navy-hover)]"
          >
            {expanded ? "Hide verbatim text" : "View verbatim text"}
          </button>
          {!isExternal && (documentId || citation.source_document) && (
            <Link
              href={`/evidence?id=${encodeURIComponent(
                documentId || citation.source_document
              )}&para=${encodeURIComponent(citation.paragraph_id)}`}
              className="font-medium text-[var(--ink-secondary)] underline underline-offset-2 hover:text-[var(--ink-primary)]"
            >
              Inspect in Evidence
            </Link>
          )}
          {citation.source_url && (
            <a
              href={citation.source_url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 font-semibold text-[var(--status-verified)] underline underline-offset-2"
            >
              Official Portal <ExternalLinkIcon className="h-3 w-3" />
            </a>
          )}
        </div>
      </div>

      {expanded && (
        <blockquote className="mt-2.5 border-l-2 border-[var(--accent-navy)] bg-[var(--bg-surface)] px-3 py-2 text-xs leading-relaxed text-[var(--ink-primary)]">
          {citation.original_source_text}
        </blockquote>
      )}
    </div>
  );
}
