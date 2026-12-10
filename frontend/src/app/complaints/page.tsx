"use client";

import { useEffect, useState } from "react";
import { api, ComplaintDraft } from "@/lib/api";
import { useAppContext } from "@/lib/context";

const FIELD_LABELS: { key: string; label: string; required?: boolean }[] = [
  { key: "commission_level", label: "Commission Level (district / state / national)", required: true },
  { key: "district_or_state_name", label: "District or State Name", required: true },
  { key: "complainant_name", label: "Complainant Full Name", required: true },
  { key: "complainant_address", label: "Complainant Address & PIN", required: true },
  { key: "opposite_party_name", label: "Opposite Party Name (Company / Seller)", required: true },
  { key: "opposite_party_address", label: "Opposite Party Registered Address", required: true },
  { key: "product_or_service", label: "Product or Service Purchased", required: true },
  { key: "purchase_date", label: "Purchase Date", required: true },
  { key: "amount_paid_inr", label: "Amount Paid (INR)", required: true },
  { key: "cause_of_action_date", label: "Cause of Action Date", required: true },
  { key: "grievance_summary", label: "Defect / Deficiency Summary", required: true },
  { key: "requested_remedy", label: "Requested Relief (Refund / Repair / Replacement)", required: true },
  { key: "invoice_or_receipt_no", label: "Invoice / Receipt No. (optional)" },
  { key: "compensation_claimed_inr", label: "Compensation Claimed in INR (optional)" },
  { key: "supporting_documents_list", label: "Supporting Annexures List (optional)" },
];

export default function ComplaintsPage() {
  const { activeDocId, documents } = useAppContext();
  const [selectedDoc, setSelectedDoc] = useState(activeDocId || "");
  const [fields, setFields] = useState<Record<string, string>>({ commission_level: "district" });
  const [confirmed, setConfirmed] = useState(false);
  const [draft, setDraft] = useState<ComplaintDraft | null>(null);
  const [editableText, setEditableText] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (activeDocId && !selectedDoc) setSelectedDoc(activeDocId);
  }, [activeDocId, selectedDoc]);

  const handleExtractFacts = async () => {
    if (!selectedDoc) {
      setError("Select an uploaded document to extract suggested facts.");
      return;
    }
    setError(null);
    try {
      const res = await api.extractComplaintFacts(selectedDoc);
      setFields((prev) => ({ ...prev, ...res.suggested_fields }));
      setStatusMsg(
        `Extracted ${Object.keys(res.suggested_fields).length} suggested field(s). Please verify every field and fill missing details before confirming.`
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
      setError("Please confirm that all entered facts are accurate before generating the preliminary draft.");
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
    try {
      const updated = await api.updateComplaintDraft(draft.draft_id, editableText);
      setDraft(updated);
      setStatusMsg("Draft edits saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save edits.");
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">
          Preliminary Consumer Complaint Draft Generator
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Uses the verified Section 35 Consumer Protection Act, 2019 (e-Jagriti) format. Generates a
          preliminary editable draft strictly from facts you confirm — never filed or submitted
          automatically.
        </p>
      </div>

      <div className="flex flex-wrap items-end gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="min-w-[260px] flex-1">
          <label htmlFor="cmp-doc" className="block text-xs font-semibold text-slate-700">
            Optional Source Document (to prefill candidate facts)
          </label>
          <select
            id="cmp-doc"
            value={selectedDoc}
            onChange={(e) => setSelectedDoc(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="">-- Fill manually without document --</option>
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
          className="rounded-lg border border-indigo-300 bg-indigo-50 px-4 py-2 text-sm font-semibold text-indigo-900 hover:bg-indigo-100"
        >
          Suggest Facts from Document
        </button>
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          {error}
        </div>
      )}
      {statusMsg && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">
          {statusMsg}
        </div>
      )}

      <form
        onSubmit={handleGenerate}
        className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs space-y-4"
      >
        <h2 className="text-lg font-bold text-slate-900">Step 1: Confirm Facts &amp; Details</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          {FIELD_LABELS.map((f) => (
            <div key={f.key} className={f.key === "grievance_summary" ? "sm:col-span-2" : ""}>
              <label className="block text-xs font-semibold text-slate-700">
                {f.label} {f.required && <span className="text-red-600">*</span>}
              </label>
              <input
                type="text"
                value={fields[f.key] || ""}
                onChange={(e) => setFields((prev) => ({ ...prev, [f.key]: e.target.value }))}
                placeholder={f.required ? "Required (leave blank to mark as [MISSING])" : "Optional"}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          ))}
        </div>

        <label className="flex items-center gap-2 pt-2 text-sm font-medium text-slate-800">
          <input
            type="checkbox"
            checked={confirmed}
            onChange={(e) => setConfirmed(e.target.checked)}
            className="h-4 w-4"
          />
          I confirm that the entered facts are accurate to the best of my knowledge and understand
          this generates an unreviewed preliminary draft only.
        </label>

        <button
          type="submit"
          className="rounded-lg bg-indigo-700 px-5 py-2.5 text-sm font-semibold text-white hover:bg-indigo-800"
        >
          Generate Preliminary Draft
        </button>
      </form>

      {draft && (
        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-bold text-slate-900">Step 2: Review, Edit &amp; Export Draft</h2>
              <p className="text-xs text-amber-800 font-semibold">
                PRELIMINARY DRAFT — Not legally reviewed or filed. Official filing portal:{" "}
                <a href={draft.official_portal} target="_blank" rel="noreferrer" className="underline">
                  {draft.official_portal}
                </a>
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={handleSaveEdit}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-100"
              >
                Save Edits
              </button>
              <button
                type="button"
                onClick={() =>
                  api.downloadBlob(`/api/v1/complaints/${draft.draft_id}/export?format=docx`, `${draft.draft_id}.docx`)
                }
                className="rounded-lg bg-indigo-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-800"
              >
                Download DOCX
              </button>
              <button
                type="button"
                onClick={() =>
                  api.downloadBlob(`/api/v1/complaints/${draft.draft_id}/export?format=pdf`, `${draft.draft_id}.pdf`)
                }
                className="rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-900"
              >
                Download PDF
              </button>
            </div>
          </div>

          {draft.missing_fields.length > 0 && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
              <strong>Missing fields marked as placeholders:</strong> {draft.missing_fields.join(", ")}
            </div>
          )}

          <textarea
            rows={18}
            value={editableText}
            onChange={(e) => setEditableText(e.target.value)}
            className="w-full rounded-lg border border-slate-300 p-4 font-mono text-xs leading-relaxed text-slate-900"
          />

          {draft.ejagriti_bundle_checklist.length > 0 && (
            <div className="rounded-lg bg-slate-50 p-4 text-xs text-slate-700">
              <h3 className="font-bold text-slate-900">Mandatory e-Jagriti Submission Bundle Checklist</h3>
              <ul className="mt-1 list-disc pl-5">
                {draft.ejagriti_bundle_checklist.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
