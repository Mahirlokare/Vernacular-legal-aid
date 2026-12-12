"use client";

import Link from "next/link";
import { useState } from "react";
import { EmptyState, InlineAlert } from "@/components/Feedback";
import { DocumentIcon, TrashIcon, UploadIcon } from "@/components/Icons";
import { PrivacyNotice } from "@/components/PrivacyNotice";
import { api } from "@/lib/api";
import { useAppContext } from "@/lib/context";
import { SAMPLE_DOC_ID } from "@/lib/sampleFixture";

export default function UploadPage() {
  const { documents, refreshDocuments, activeDocId, setActiveDocId } = useAppContext();
  const [file, setFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const readyCount = documents.filter((d) => d.status === "ready").length;
  const ocrCount = documents.filter((d) => d.ocr_pages.length > 0).length;

  const pickFile = (candidate: File | null) => {
    setError(null);
    if (!candidate) {
      setFile(null);
      return;
    }
    if (!candidate.name.toLowerCase().endsWith(".pdf")) {
      setError("Unsupported file type. Only PDF (.pdf) documents are accepted.");
      return;
    }
    if (candidate.size > 15 * 1024 * 1024) {
      setError("File exceeds the 15 MB upload limit.");
      return;
    }
    setFile(candidate);
  };

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setStatusMsg(null);
    if (!file) {
      setError("Please select or drop a PDF file first.");
      return;
    }

    setBusy(true);
    try {
      const res = await api.uploadDocument(file);
      if (res.status === "failed") {
        setError(`Processed "${res.filename}" but extraction failed: ${res.message}`);
      } else {
        setActiveDocId(res.document_id);
        const warnNote =
          res.warnings && res.warnings.length > 0 ? ` Warning: ${res.warnings.join(" ")}` : "";
        setStatusMsg(
          `Processed "${res.filename}" (${res.page_count} page${res.page_count === 1 ? "" : "s"}) — Status: ${res.status}. ${res.message}${warnNote}`
        );
      }
      setFile(null);
      await refreshDocuments();
    } catch (err) {
      setError(
        err instanceof Error
          ? `${err.message}. Note: Private PDF parsing runs on the FastAPI backend (localhost:8000), or you can explore the Sample Judgment right now.`
          : "Upload failed."
      );
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (docId: string) => {
    setError(null);
    try {
      await api.deleteDocument(docId);
      if (activeDocId === docId) setActiveDocId(null);
      setConfirmDeleteId(null);
      await refreshDocuments();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete document.");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[var(--border-subtle)] pb-5">
        <div>
          <h1 className="font-editorial text-3xl font-medium text-[var(--ink-primary)]">
            Upload &amp; Document Library
          </h1>
          <p className="mt-1 text-sm text-[var(--ink-secondary)]">
            Upload digital or scanned court PDFs (up to 15 MB). Text blocks, bounding boxes, and
            page numbers are preserved separately from the original PDF.
          </p>
        </div>

        <Link
          href={`/summary?id=${SAMPLE_DOC_ID}`}
          className="rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 py-2 text-xs font-semibold text-[var(--ink-primary)] transition hover:bg-[var(--bg-muted)]"
        >
          Open Sample Judgment Fixture
        </Link>
      </div>

      {/* Session KPI Strip */}
      <div className="grid grid-cols-3 gap-4">
        <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-3">
          <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--ink-muted)]">
            Session PDFs
          </div>
          <div className="mt-1 font-mono text-2xl font-semibold text-[var(--ink-primary)]">
            {documents.length}
          </div>
        </div>
        <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-3">
          <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--ink-muted)]">
            Indexed &amp; Ready
          </div>
          <div className="mt-1 font-mono text-2xl font-semibold text-[var(--status-verified)]">
            {readyCount}
          </div>
        </div>
        <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-3">
          <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--ink-muted)]">
            OCR-Processed
          </div>
          <div className="mt-1 font-mono text-2xl font-semibold text-[var(--accent-navy)]">
            {ocrCount}
          </div>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left: Interactive Dropzone */}
        <form
          onSubmit={handleUpload}
          className="space-y-4 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 lg:col-span-5"
        >
          <h2 className="font-editorial text-xl font-medium text-[var(--ink-primary)]">
            Ingest New Document
          </h2>

          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragActive(true);
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragActive(false);
              pickFile(e.dataTransfer.files?.[0] || null);
            }}
            className={`rounded-lg border-2 border-dashed p-6 text-center transition ${
              dragActive
                ? "border-[var(--accent-navy)] bg-[var(--accent-navy-soft)]/50"
                : "border-[var(--border-strong)] bg-[var(--bg-canvas)]/60"
            }`}
          >
            <div className="mx-auto mb-3 flex h-10 w-10 items-center justify-center rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--accent-navy)]">
              <UploadIcon className="h-5 w-5" />
            </div>
            <label
              htmlFor="pdf-upload-input"
              className="cursor-pointer text-sm font-semibold text-[var(--accent-navy)] underline underline-offset-2"
            >
              Choose a PDF file
            </label>{" "}
            <span className="text-sm text-[var(--ink-secondary)]">or drag and drop here</span>
            <input
              id="pdf-upload-input"
              type="file"
              accept=".pdf,application/pdf"
              onChange={(e) => pickFile(e.target.files?.[0] || null)}
              className="sr-only"
            />
            <p className="mt-1.5 text-xs text-[var(--ink-muted)]">
              Accepted: .pdf up to 15 MB · Non-encrypted
            </p>
            {file && (
              <div className="mt-3 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2 text-xs text-[var(--ink-primary)]">
                <strong>Selected:</strong> {file.name} ({(file.size / 1024).toFixed(1)} KB)
              </div>
            )}
          </div>

          {error && <InlineAlert variant="error">{error}</InlineAlert>}
          {statusMsg && <InlineAlert variant="success">{statusMsg}</InlineAlert>}

          <button
            type="submit"
            disabled={busy}
            className="w-full rounded-md bg-[var(--accent-navy)] px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-[var(--accent-navy-hover)] disabled:opacity-60"
          >
            {busy ? "Parsing, Chunking & Indexing..." : "Upload & Process Document"}
          </button>
        </form>

        {/* Right: Document Ledger */}
        <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 lg:col-span-7">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="font-editorial text-xl font-medium text-[var(--ink-primary)]">
              Session Document Ledger
            </h2>
            <span className="font-mono text-xs text-[var(--ink-muted)]">
              {documents.length} item{documents.length === 1 ? "" : "s"}
            </span>
          </div>

          {documents.length === 0 ? (
            <EmptyState
              icon={<DocumentIcon className="h-5 w-5" />}
              title="No uploaded PDFs in this session yet"
              description="Upload a court judgment, order, or notice on the left, or explore the preloaded Pune Consumer Commission sample judgment."
              actionLabel="Explore Sample Judgment"
              actionHref={`/summary?id=${SAMPLE_DOC_ID}`}
            />
          ) : (
            <div className="divide-y divide-[var(--border-subtle)]">
              {documents.map((doc) => {
                const isActive = activeDocId === doc.document_id;
                return (
                  <div key={doc.document_id} className="py-3.5 first:pt-0 last:pb-0">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="truncate font-semibold text-[var(--ink-primary)]">
                            {doc.filename}
                          </span>
                          <span
                            className={`rounded px-2 py-0.5 font-mono text-[10px] font-bold uppercase ${
                              doc.status === "ready"
                                ? "bg-[var(--status-verified-soft)] text-[var(--status-verified)]"
                                : doc.status === "failed"
                                ? "bg-[var(--status-danger-soft)] text-[var(--status-danger)]"
                                : "bg-[var(--status-caution-soft)] text-[var(--status-caution)]"
                            }`}
                          >
                            {doc.status}
                          </span>
                        </div>
                        <p className="font-mono text-[11px] text-[var(--ink-muted)]">
                          {doc.document_id} · {doc.page_count} page(s)
                          {doc.ocr_pages.length > 0 && ` · OCR p.${doc.ocr_pages.join(",")}`}
                        </p>
                        {doc.error_message && (
                          <p className="text-xs text-[var(--status-danger)]">{doc.error_message}</p>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center gap-1.5">
                        <button
                          type="button"
                          disabled={doc.status !== "ready"}
                          onClick={() => setActiveDocId(doc.document_id)}
                          className={`rounded border px-2.5 py-1 text-xs font-semibold transition disabled:opacity-40 ${
                            isActive
                              ? "border-[var(--accent-navy)] bg-[var(--accent-navy-soft)] text-[var(--accent-navy)]"
                              : "border-[var(--border-subtle)] text-[var(--ink-secondary)] hover:bg-[var(--bg-muted)]"
                          }`}
                        >
                          {isActive ? "Active" : "Select"}
                        </button>
                        {doc.status === "ready" && (
                          <>
                            <Link
                              href={`/summary?id=${encodeURIComponent(doc.document_id)}`}
                              className="rounded bg-[var(--accent-navy)] px-2.5 py-1 text-xs font-semibold text-white hover:bg-[var(--accent-navy-hover)]"
                            >
                              Summary
                            </Link>
                            <Link
                              href={`/evidence?id=${encodeURIComponent(doc.document_id)}`}
                              className="rounded border border-[var(--border-strong)] px-2.5 py-1 text-xs font-semibold text-[var(--ink-primary)] hover:bg-[var(--bg-muted)]"
                            >
                              Evidence
                            </Link>
                          </>
                        )}

                        {confirmDeleteId === doc.document_id ? (
                          <div className="flex items-center gap-1">
                            <button
                              type="button"
                              onClick={() => handleDelete(doc.document_id)}
                              className="rounded bg-[var(--status-danger)] px-2 py-1 text-xs font-semibold text-white"
                            >
                              Confirm Delete
                            </button>
                            <button
                              type="button"
                              onClick={() => setConfirmDeleteId(null)}
                              className="rounded border border-[var(--border-subtle)] px-2 py-1 text-xs text-[var(--ink-secondary)]"
                            >
                              Cancel
                            </button>
                          </div>
                        ) : (
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteId(doc.document_id)}
                            aria-label={`Delete ${doc.filename}`}
                            className="inline-flex items-center gap-1 rounded border border-[#ebc2c4] px-2 py-1 text-xs font-semibold text-[var(--status-danger)] hover:bg-[var(--status-danger-soft)]"
                          >
                            <TrashIcon className="h-3.5 w-3.5" />
                            Delete
                          </button>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      </div>

      <PrivacyNotice />
    </div>
  );
}
