"use client";

import Link from "next/link";
import { useState } from "react";
import { PrivacyNotice } from "@/components/PrivacyNotice";
import { api } from "@/lib/api";
import { useAppContext } from "@/lib/context";

export default function UploadPage() {
  const { documents, refreshDocuments, activeDocId, setActiveDocId } = useAppContext();
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setStatusMsg(null);
    if (!file) {
      setError("Please select a PDF file first.");
      return;
    }
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setError("Only PDF (.pdf) documents are supported.");
      return;
    }

    setBusy(true);
    try {
      const res = await api.uploadDocument(file);
      setActiveDocId(res.document_id);
      setStatusMsg(
        `Uploaded "${res.filename}" (${res.page_count} page(s)) — Status: ${res.status}. ${res.message}`
      );
      setFile(null);
      await refreshDocuments();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (docId: string) => {
    setError(null);
    try {
      await api.deleteDocument(docId);
      if (activeDocId === docId) setActiveDocId(null);
      await refreshDocuments();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete document.");
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Upload Legal Document (PDF)</h1>
        <p className="mt-1 text-sm text-slate-600">
          Digital PDFs and scanned PDFs (OCR-assisted) up to 15 MB are accepted. Original text and
          page numbers are preserved for verification.
        </p>
      </div>

      <form
        onSubmit={handleUpload}
        className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs space-y-4"
      >
        <div>
          <label htmlFor="pdf-upload-input" className="block text-sm font-semibold text-slate-800">
            Select PDF File
          </label>
          <input
            id="pdf-upload-input"
            type="file"
            accept=".pdf,application/pdf"
            onChange={(e) => setFile(e.target.files?.[0] || null)}
            className="mt-2 block w-full text-sm text-slate-700 file:mr-4 file:rounded-md file:border-0 file:bg-indigo-50 file:px-4 file:py-2 file:text-sm file:font-semibold file:text-indigo-800 hover:file:bg-indigo-100"
          />
        </div>

        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">
            {error}
          </div>
        )}
        {statusMsg && (
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-900">
            {statusMsg}
          </div>
        )}

        <button
          type="submit"
          disabled={busy}
          className="rounded-lg bg-indigo-700 px-5 py-2.5 text-sm font-semibold text-white hover:bg-indigo-800 disabled:opacity-60"
        >
          {busy ? "Processing & Indexing PDF..." : "Upload & Process PDF"}
        </button>
      </form>

      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
        <h2 className="text-lg font-bold text-slate-900">Your Session Documents</h2>
        {documents.length === 0 ? (
          <p className="mt-2 text-sm text-slate-600">
            No documents uploaded in this session yet.
          </p>
        ) : (
          <div className="mt-4 space-y-3">
            {documents.map((doc) => (
              <div
                key={doc.document_id}
                className={`flex flex-wrap items-center justify-between gap-3 rounded-lg border p-4 ${
                  activeDocId === doc.document_id ? "border-indigo-400 bg-indigo-50/30" : "border-slate-200"
                }`}
              >
                <div>
                  <div className="font-semibold text-slate-900">{doc.filename}</div>
                  <div className="text-xs text-slate-600">
                    ID: {doc.document_id} · Pages: {doc.page_count} · Status:{" "}
                    <span className="font-semibold uppercase">{doc.status}</span>
                    {doc.ocr_pages.length > 0 && ` · OCR pages: ${doc.ocr_pages.join(", ")}`}
                  </div>
                  {doc.error_message && (
                    <p className="mt-1 text-xs text-red-700">{doc.error_message}</p>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setActiveDocId(doc.document_id)}
                    className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                  >
                    {activeDocId === doc.document_id ? "Active" : "Set Active"}
                  </button>
                  {doc.status === "ready" && (
                    <>
                      <Link
                        href={`/documents/${doc.document_id}/summary`}
                        className="rounded bg-indigo-700 px-2.5 py-1 text-xs font-semibold text-white hover:bg-indigo-800"
                      >
                        Summary
                      </Link>
                      <Link
                        href={`/documents/${doc.document_id}/evidence`}
                        className="rounded bg-slate-800 px-2.5 py-1 text-xs font-semibold text-white hover:bg-slate-900"
                      >
                        Evidence
                      </Link>
                    </>
                  )}
                  <button
                    type="button"
                    onClick={() => handleDelete(doc.document_id)}
                    className="rounded border border-red-300 px-2.5 py-1 text-xs font-semibold text-red-700 hover:bg-red-50"
                  >
                    Delete
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <PrivacyNotice />
    </div>
  );
}
