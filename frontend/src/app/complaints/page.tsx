"use client";

import { useEffect, useState } from "react";
import { InlineAlert } from "@/components/Feedback";
import { DownloadIcon, ExternalLinkIcon, FileDraftIcon } from "@/components/Icons";
import { api, ComplaintDraft } from "@/lib/api";
import { useAppContext } from "@/lib/context";
import { SAMPLE_DOC_ID } from "@/lib/sampleFixture";

interface FieldDef {
  key: string;
  label: string;
  group: "forum" | "parties" | "facts";
  required?: boolean;
  fullWidth?: boolean;
}

const FIELD_DEFS: FieldDef[] = [
  { key: "commission_level", label: "Commission Level (district / state / national)", group: "forum", required: true },
  { key: "district_or_state_name", label: "District or State Name", group: "forum", required: true },
  { key: "complainant_name", label: "Complainant Full Name", group: "parties", required: true },
  { key: "complainant_address", label: "Complainant Address & PIN", group: "parties", required: true },
  { key: "opposite_party_name", label: "Opposite Party Name (Seller / Company)", group: "parties", required: true },
  { key: "opposite_party_address", label: "Opposite Party Registered Address", group: "parties", required: true },
  { key: "product_or_service", label: "Product or Service Purchased", group: "facts", required: true },
  { key: "purchase_date", label: "Purchase Date", group: "facts", required: true },
  { key: "amount_paid_inr", label: "Amount Paid (INR)", group: "facts", required: true },
  { key: "cause_of_action_date", label: "Cause of Action Date", group: "facts", required: true },
  { key: "grievance_summary", label: "Defect / Deficiency Summary", group: "facts", required: true, fullWidth: true },
  { key: "requested_remedy", label: "Requested Relief (Refund / Replacement / Repair)", group: "facts", required: true, fullWidth: true },
  { key: "invoice_or_receipt_no", label: "Invoice / Receipt No. (optional)", group: "facts" },
  { key: "compensation_claimed_inr", label: "Compensation Claimed in INR (optional)", group: "facts" },
  { key: "supporting_documents_list", label: "Supporting Annexures List (optional)", group: "facts", fullWidth: true },
];

export default function ComplaintsPage() {
  const { activeDocId, documents } = useAppContext();
  const [selectedDoc, setSelectedDoc] = useState(activeDocId || SAMPLE_DOC_ID);
  const [fields, setFields] = useState<Record<string, string>>({ commission_level: "district" });
  const [confirmed, setConfirmed] = useState(false);
  const [draft, setDraft] = useState<ComplaintDraft | null>(null);
  const [editableText, setEditableText] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (activeDocId && activeDocId !== selectedDoc) {
      setSelectedDoc(activeDocId);
    }
  }, [activeDocId]);

  useEffect(() => {
    setDraft(null);
    setEditableText("");
    setStatusMsg(null);
    setError(null);
    setConfirmed(false);
  }, [selectedDoc]);

  const requiredFields = FIELD_DEFS.filter((f) => f.required);
  const filledRequiredCount = requiredFields.filter((f) => (fields[f.key] || "").trim().length > 0).length;

  const handleExtractFacts = async () => {
    if (!selectedDoc) {
      setError("Select a document to extract suggested facts.");
      return;
    }
    setError(null);
    try {
      const res = await api.extractComplaintFacts(selectedDoc);
      setFields((prev) => ({ ...prev, ...res.suggested_fields }));
      setStatusMsg(
        `Extracted ${Object.keys(res.suggested_fields).length} candidate field(s). Review, fill remaining blanks, and check the confirmation box before generating.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to extract facts.");
    }
  };

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setStatusMsg(null);
    if (!confirmed) {
      setError("Explicit user confirmation is required before generating a preliminary draft.");
      return;
    }
    try {
      const created = await api.generateComplaintDraft({
        document_id: selectedDoc || null,
        confirmed_by_user: true,
        confirmed_fields: fields,
      });
      setDraft(created);
      setEditableText(created.draft_text);
      setStatusMsg("Preliminary draft generated. Review, edit, and export below.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate draft.");
    }
  };

  const handleSaveEdit = async () => {
    if (!draft) return;
    setError(null);
    if (draft.draft_id.startsWith("local_")) {
      setDraft({ ...draft, draft_text: editableText });
      setStatusMsg("Local draft edits updated.");
      return;
    }
    try {
      const updated = await api.updateComplaintDraft(draft.draft_id, editableText);
      setDraft(updated);
      setStatusMsg("Draft edits saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save edits.");
    }
  };

  const downloadTextFallback = () => {
    if (!draft) return;
    const blob = new Blob([editableText], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${draft.draft_id}.txt`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  const renderGroup = (title: string, groupKey: FieldDef["group"]) => (
    <div className="space-y-3 border-t border-[var(--border-subtle)] pt-4 first:border-t-0 first:pt-0">
      <h3 className="font-sans text-xs font-bold uppercase tracking-wider text-[var(--accent-navy)]">
        {title}
      </h3>
      <div className="grid gap-3.5 sm:grid-cols-2">
        {FIELD_DEFS.filter((f) => f.group === groupKey).map((f) => (
          <div key={f.key} className={f.fullWidth ? "sm:col-span-2" : ""}>
            <label className="block text-xs font-semibold text-[var(--ink-primary)]">
              {f.label} {f.required && <span className="text-[var(--accent-terracotta)]">*</span>}
            </label>
            <input
              type="text"
              value={fields[f.key] || ""}
              onChange={(e) => setFields((prev) => ({ ...prev, [f.key]: e.target.value }))}
              placeholder={f.required ? "Required (blank becomes [MISSING] placeholder)" : "Optional"}
              className="mt-1 w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--ink-primary)]"
            />
          </div>
        ))}
      </div>
    </div>
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[var(--border-subtle)] pb-5">
        <div>
          <h1 className="font-editorial text-3xl font-medium text-[var(--ink-primary)]">
            Consumer Complaint Drafting Studio
          </h1>
          <p className="mt-1 text-sm text-[var(--ink-secondary)]">
            Section 35 Consumer Protection Act, 2019 (e-Jagriti format). Generates an unreviewed
            preliminary draft strictly from facts you verify—never auto-filed.
          </p>
        </div>

        <div className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 py-2 font-mono text-xs">
          Confirmed Required Fields:{" "}
          <strong className="text-[var(--accent-navy)]">
            {filledRequiredCount} / {requiredFields.length}
          </strong>
        </div>
      </div>

      {/* Step 1 Toolbar */}
      <div className="flex flex-wrap items-end gap-4 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
        <div className="min-w-[260px] flex-1">
          <label htmlFor="cmp-doc" className="block text-xs font-bold uppercase tracking-wider text-[var(--ink-muted)]">
            1. Optional Source Document (Prefill Candidate Facts)
          </label>
          <select
            id="cmp-doc"
            value={selectedDoc}
            onChange={(e) => setSelectedDoc(e.target.value)}
            className="mt-1.5 w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--ink-primary)]"
          >
            <option value="">-- Enter manually without document --</option>
            <option value={SAMPLE_DOC_ID}>Sample Judgment (Pune Consumer Order)</option>
            {documents
              .filter((d) => d.status === "ready")
              .map((d) => (
                <option key={d.document_id} value={d.document_id}>
                  {d.filename}
                </option>
              ))}
          </select>
        </div>
        <button
          type="button"
          onClick={handleExtractFacts}
          className="rounded-md border border-[var(--accent-navy)] bg-[var(--accent-navy-soft)] px-4 py-2 text-xs font-semibold text-[var(--accent-navy)] hover:bg-[var(--accent-navy)] hover:text-white transition"
        >
          Suggest Facts from Document
        </button>
      </div>

      {error && <InlineAlert variant="error">{error}</InlineAlert>}
      {statusMsg && <InlineAlert variant="success">{statusMsg}</InlineAlert>}

      {/* Step 2 Form */}
      <form
        onSubmit={handleGenerate}
        className="space-y-5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6"
      >
        <div className="flex items-center justify-between">
          <h2 className="font-editorial text-xl font-medium text-[var(--ink-primary)]">
            2. Review &amp; Confirm Complaint Details
          </h2>
        </div>

        {renderGroup("Commission & Jurisdiction", "forum")}
        {renderGroup("Parties (Memo of Parties)", "parties")}
        {renderGroup("Transaction, Grievance & Relief", "facts")}

        <label className="flex cursor-pointer items-start gap-2.5 border-t border-[var(--border-subtle)] pt-4 text-sm font-medium text-[var(--ink-primary)]">
          <input
            type="checkbox"
            checked={confirmed}
            onChange={(e) => setConfirmed(e.target.checked)}
            className="mt-1 h-4 w-4 accent-[var(--accent-navy)]"
          />
          <span>
            I confirm that the entered facts are accurate to the best of my knowledge and understand
            this generates an unreviewed preliminary draft only.
          </span>
        </label>

        <button
          type="submit"
          className="inline-flex items-center gap-2 rounded-md bg-[var(--accent-navy)] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[var(--accent-navy-hover)]"
        >
          <FileDraftIcon className="h-4 w-4" />
          Generate Preliminary Draft
        </button>
      </form>

      {/* Step 3 Editor & Export */}
      {draft && (
        <section className="space-y-4 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-surface)] p-6">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-3">
            <div>
              <h2 className="font-editorial text-xl font-medium text-[var(--ink-primary)]">
                3. Review, Edit &amp; Export Draft
              </h2>
              <p className="mt-0.5 text-xs font-semibold text-[var(--accent-terracotta)]">
                PRELIMINARY DRAFT — Not legally reviewed or filed. Official portal:{" "}
                <a
                  href={draft.official_portal}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 underline"
                >
                  {draft.official_portal} <ExternalLinkIcon className="h-3 w-3" />
                </a>
              </p>
            </div>

            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={handleSaveEdit}
                className="rounded-md border border-[var(--border-strong)] px-3 py-1.5 text-xs font-semibold text-[var(--ink-primary)] hover:bg-[var(--bg-muted)]"
              >
                Save Edits
              </button>
              {!draft.draft_id.startsWith("local_") ? (
                <>
                  <button
                    type="button"
                    onClick={() =>
                      api.downloadBlob(
                        `/api/v1/complaints/${draft.draft_id}/export?format=docx`,
                        `${draft.draft_id}.docx`
                      )
                    }
                    className="inline-flex items-center gap-1 rounded-md bg-[var(--accent-navy)] px-3 py-1.5 text-xs font-semibold text-white"
                  >
                    <DownloadIcon /> DOCX
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      api.downloadBlob(
                        `/api/v1/complaints/${draft.draft_id}/export?format=pdf`,
                        `${draft.draft_id}.pdf`
                      )
                    }
                    className="inline-flex items-center gap-1 rounded-md bg-[var(--ink-primary)] px-3 py-1.5 text-xs font-semibold text-white"
                  >
                    <DownloadIcon /> PDF
                  </button>
                </>
              ) : (
                <button
                  type="button"
                  onClick={downloadTextFallback}
                  className="inline-flex items-center gap-1 rounded-md bg-[var(--accent-navy)] px-3 py-1.5 text-xs font-semibold text-white"
                >
                  <DownloadIcon /> Download Draft (.txt)
                </button>
              )}
            </div>
          </div>

          {draft.missing_fields.length > 0 && (
            <InlineAlert variant="warning" title="Missing Fields Marked with Placeholders">
              {draft.missing_fields.join(", ")}
            </InlineAlert>
          )}

          <textarea
            rows={18}
            value={editableText}
            onChange={(e) => setEditableText(e.target.value)}
            aria-label="Editable preliminary complaint draft"
            className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-canvas)] p-4 font-mono text-xs leading-relaxed text-[var(--ink-primary)]"
          />

          {draft.ejagriti_bundle_checklist.length > 0 && (
            <div className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 text-xs text-[var(--ink-secondary)]">
              <h3 className="font-sans font-bold uppercase tracking-wider text-[var(--ink-primary)]">
                Mandatory e-Jagriti Submission Bundle Checklist
              </h3>
              <ul className="mt-2 grid gap-1 sm:grid-cols-2">
                {draft.ejagriti_bundle_checklist.map((item) => (
                  <li key={item}>• {item}</li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
