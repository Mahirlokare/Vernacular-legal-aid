"use client";

import { useEffect, useState } from "react";
import { InlineAlert } from "@/components/Feedback";
import { DownloadIcon, ExternalLinkIcon, FileDraftIcon } from "@/components/Icons";
import {
  api,
  ComplaintDraft,
  FieldProvenance,
  OppositePartyEntry,
} from "@/lib/api";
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
  const [oppositeParties, setOppositeParties] = useState<OppositePartyEntry[]>([
    { name: "", role: "Opposite Party 1", address: "" },
  ]);
  const [provenance, setProvenance] = useState<Record<string, FieldProvenance>>({});
  const [financialBreakdown, setFinancialBreakdown] = useState<Record<string, string>>({});
  const [savedDrafts, setSavedDrafts] = useState<ComplaintDraft[]>([]);
  const [extracting, setExtracting] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [draft, setDraft] = useState<ComplaintDraft | null>(null);
  const [editableText, setEditableText] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refreshSavedDrafts = async () => {
    try {
      const list = await api.listComplaintDrafts();
      setSavedDrafts(list);
    } catch {
      // ignore initial list failure when offline
    }
  };

  useEffect(() => {
    refreshSavedDrafts();
  }, []);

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
    setProvenance({});
    setFinancialBreakdown({});
  }, [selectedDoc]);

  const requiredFields = FIELD_DEFS.filter((f) => f.required);
  const filledRequiredCount = requiredFields.filter((f) => (fields[f.key] || "").trim().length > 0).length;

  const syncOppositePartiesToFields = (ops: OppositePartyEntry[]) => {
    setOppositeParties(ops);
    const names = ops.map((o) => o.name.trim()).filter(Boolean).join("; ");
    const addrs = ops.map((o) => o.address.trim()).filter(Boolean).join("; ");
    setFields((prev) => ({
      ...prev,
      opposite_party_name: names,
      opposite_party_address: addrs || prev.opposite_party_address || "",
    }));
  };

  const handleExtractFacts = async () => {
    if (!selectedDoc) {
      setError("Select a document to extract suggested facts.");
      return;
    }
    setError(null);
    setStatusMsg(null);
    setExtracting(true);
    try {
      const res = await api.extractComplaintFacts(selectedDoc);
      setFields((prev) => ({ ...prev, ...res.suggested_fields }));
      setProvenance(res.field_provenance || {});
      setFinancialBreakdown(res.financial_breakdown || {});
      if (res.opposite_parties && res.opposite_parties.length > 0) {
        setOppositeParties(res.opposite_parties);
      } else if (res.suggested_fields.opposite_party_name) {
        setOppositeParties([
          {
            name: res.suggested_fields.opposite_party_name,
            role: "Opposite Party",
            address: res.suggested_fields.opposite_party_address || "",
          },
        ]);
      }
      setStatusMsg(
        `Extracted ${Object.keys(res.suggested_fields).length} candidate field(s). Review, fill remaining blanks, and check the confirmation box before generating.`
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to retrieve suggested facts from this document. Please try again. If the problem continues, check the document processing service."
      );
    } finally {
      setExtracting(false);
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
      const cleanedOps = oppositeParties.filter((op) => op.name.trim());
      const created = await api.generateComplaintDraft({
        document_id: selectedDoc || null,
        confirmed_by_user: true,
        confirmed_fields: fields,
        opposite_parties: cleanedOps,
      });
      setDraft(created);
      setEditableText(created.draft_text);
      setStatusMsg("Preliminary draft generated and saved. Review, edit, and export below.");
      refreshSavedDrafts();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate draft.");
    }
  };

  const handleSaveEdit = async () => {
    if (!draft) return;
    setError(null);
    try {
      const updated = await api.updateComplaintDraft(draft.draft_id, editableText, fields);
      setDraft(updated);
      setStatusMsg("Draft edits saved. You can reopen this draft anytime from Saved Drafts.");
      refreshSavedDrafts();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save edits.");
    }
  };

  const handleReopenDraft = async (draftId: string) => {
    setError(null);
    try {
      const loaded = await api.getComplaintDraft(draftId);
      setDraft(loaded);
      setEditableText(loaded.draft_text);
      if (loaded.confirmed_fields && Object.keys(loaded.confirmed_fields).length > 0) {
        setFields((prev) => ({ ...prev, ...loaded.confirmed_fields }));
      }
      if (loaded.opposite_parties && loaded.opposite_parties.length > 0) {
        setOppositeParties(loaded.opposite_parties);
      }
      setStatusMsg(`Reopened saved draft "${loaded.draft_id}".`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to reopen saved draft.");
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
            <label className="flex items-center justify-between gap-2 text-xs font-semibold text-[var(--ink-primary)]">
              <span>
                {f.label} {f.required && <span className="text-[var(--accent-terracotta)]">*</span>}
              </span>
              {provenance[f.key] && (
                <span className="rounded bg-[var(--bg-muted)] px-1.5 py-0.5 font-mono text-[10px] font-normal text-[var(--ink-secondary)]">
                  p.{provenance[f.key].page_number} · {provenance[f.key].paragraph_id}
                </span>
              )}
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
          disabled={extracting}
          className="rounded-md border border-[var(--accent-navy)] bg-[var(--accent-navy-soft)] px-4 py-2 text-xs font-semibold text-[var(--accent-navy)] hover:bg-[var(--accent-navy)] hover:text-white transition disabled:opacity-60"
        >
          {extracting ? "Extracting Facts..." : "Suggest Facts from Document"}
        </button>
      </div>

      {Object.keys(financialBreakdown).length > 0 && (
        <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 text-xs">
          <p className="font-bold uppercase tracking-wider text-[var(--accent-navy)]">
            Detected Financial Breakdown (Distinguishing Paid vs. Claimed vs. Ordered)
          </p>
          <div className="mt-2 grid gap-2 sm:grid-cols-3">
            {Object.entries(financialBreakdown).map(([k, v]) => (
              <div key={k} className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5">
                <span className="text-[var(--ink-muted)]">{k.replaceAll("_", " ")}: </span>
                <strong className="font-mono text-[var(--ink-primary)]">₹{v}</strong>
              </div>
            ))}
          </div>
        </div>
      )}

      {savedDrafts.length > 0 && (
        <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 text-xs space-y-2">
          <div className="flex items-center justify-between">
            <span className="font-bold uppercase tracking-wider text-[var(--ink-muted)]">
              Saved Drafts ({savedDrafts.length})
            </span>
          </div>
          <div className="flex flex-wrap gap-2">
            {savedDrafts.slice(0, 6).map((sd) => (
              <button
                key={sd.draft_id}
                type="button"
                onClick={() => handleReopenDraft(sd.draft_id)}
                className="rounded border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 py-1.5 text-left hover:border-[var(--accent-navy)]"
              >
                <span className="font-semibold text-[var(--ink-primary)]">
                  {sd.confirmed_fields?.complainant_name || sd.draft_id}
                </span>
                <span className="ml-2 font-mono text-[10px] text-[var(--ink-muted)]">
                  {new Date(sd.updated_at).toLocaleString()}
                </span>
              </button>
            ))}
          </div>
        </div>
      )}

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

        {/* Multi-Opposite-Party Structured Editor */}
        <div className="space-y-3 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-sans text-xs font-bold uppercase tracking-wider text-[var(--accent-navy)]">
              Opposite Parties Roster ({oppositeParties.length})
            </h3>
            <button
              type="button"
              onClick={() =>
                syncOppositePartiesToFields([
                  ...oppositeParties,
                  { name: "", role: `Opposite Party ${oppositeParties.length + 1}`, address: "" },
                ])
              }
              className="rounded border border-[var(--accent-navy)] px-2.5 py-1 text-xs font-semibold text-[var(--accent-navy)] hover:bg-[var(--accent-navy-soft)]"
            >
              + Add Opposite Party
            </button>
          </div>
          <div className="space-y-2.5">
            {oppositeParties.map((op, idx) => (
              <div key={idx} className="grid gap-2.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 sm:grid-cols-12">
                <input
                  type="text"
                  placeholder={`Opposite Party ${idx + 1} Name`}
                  value={op.name}
                  onChange={(e) => {
                    const next = oppositeParties.map((item, i) => (i === idx ? { ...item, name: e.target.value } : item));
                    syncOppositePartiesToFields(next);
                  }}
                  className="rounded border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs sm:col-span-5"
                />
                <input
                  type="text"
                  placeholder="Role (e.g. Manufacturer / Retailer)"
                  value={op.role}
                  onChange={(e) => {
                    const next = oppositeParties.map((item, i) => (i === idx ? { ...item, role: e.target.value } : item));
                    syncOppositePartiesToFields(next);
                  }}
                  className="rounded border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs sm:col-span-3"
                />
                <input
                  type="text"
                  placeholder="Registered Address & PIN"
                  value={op.address}
                  onChange={(e) => {
                    const next = oppositeParties.map((item, i) => (i === idx ? { ...item, address: e.target.value } : item));
                    syncOppositePartiesToFields(next);
                  }}
                  className="rounded border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs sm:col-span-3"
                />
                {oppositeParties.length > 1 && (
                  <button
                    type="button"
                    onClick={() => syncOppositePartiesToFields(oppositeParties.filter((_, i) => i !== idx))}
                    className="rounded border border-[var(--border-strong)] px-2 py-1 text-[11px] text-[var(--accent-terracotta)] sm:col-span-1"
                  >
                    Remove
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>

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
