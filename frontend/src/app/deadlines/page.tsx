"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, ExtractedDateItem, ReminderItem } from "@/lib/api";
import { useAppContext } from "@/lib/context";

export default function DeadlinesPage() {
  const { activeDocId, documents, setActiveDocId } = useAppContext();
  const [selectedDoc, setSelectedDoc] = useState(activeDocId || "");
  const [items, setItems] = useState<ExtractedDateItem[]>([]);
  const [reminders, setReminders] = useState<ReminderItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Reminder confirmation modal/panel state
  const [confirmTarget, setConfirmTarget] = useState<ExtractedDateItem | null>(null);
  const [remTitle, setRemTitle] = useState("");
  const [remDate, setRemDate] = useState("");
  const [remNotes, setRemNotes] = useState("");
  const [confirmedBox, setConfirmedBox] = useState(false);

  useEffect(() => {
    if (activeDocId && !selectedDoc) setSelectedDoc(activeDocId);
  }, [activeDocId, selectedDoc]);

  useEffect(() => {
    api
      .listReminders(selectedDoc || undefined)
      .then(setReminders)
      .catch(() => setReminders([]));
  }, [selectedDoc]);

  const handleExtract = async () => {
    if (!selectedDoc) {
      setError("Please select or upload a document first.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await api.extractDeadlines(selectedDoc);
      setItems(res.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to extract dates.");
    } finally {
      setLoading(false);
    }
  };

  const openConfirm = (item: ExtractedDateItem) => {
    setConfirmTarget(item);
    setRemTitle(item.associated_event.slice(0, 80));
    setRemDate(item.normalized_date || "");
    setRemNotes(`Source: Page ${item.page_number} (${item.paragraph_id})`);
    setConfirmedBox(false);
  };

  const handleSaveReminder = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!confirmTarget || !selectedDoc) return;
    if (!confirmedBox) {
      setError("You must explicitly confirm the deadline date before saving a reminder.");
      return;
    }
    setError(null);
    try {
      await api.confirmReminder({
        document_id: selectedDoc,
        date_id: confirmTarget.date_id,
        title: remTitle,
        reminder_date: remDate,
        notes: remNotes,
        confirmed: true,
      });
      setConfirmTarget(null);
      const updated = await api.listReminders(selectedDoc);
      setReminders(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save reminder.");
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Deadlines &amp; Important Dates</h1>
        <p className="mt-1 text-sm text-slate-600">
          Distinguishes past dates, future hearings, explicit deadlines, and event-dependent
          timelines. Reminders are never created automatically — you must verify and confirm first.
        </p>
      </div>

      <div className="flex flex-wrap items-end gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="min-w-[260px] flex-1">
          <label htmlFor="dl-doc-select" className="block text-xs font-semibold text-slate-700">
            Select Ready Document
          </label>
          <select
            id="dl-doc-select"
            value={selectedDoc}
            onChange={(e) => {
              setSelectedDoc(e.target.value);
              if (e.target.value) setActiveDocId(e.target.value);
            }}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="">-- Choose a document --</option>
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
          onClick={handleExtract}
          disabled={loading}
          className="rounded-lg bg-indigo-700 px-5 py-2.5 text-sm font-semibold text-white hover:bg-indigo-800 disabled:opacity-60"
        >
          {loading ? "Extracting Dates..." : "Extract Dates & Deadlines"}
        </button>
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          {error}
        </div>
      )}

      {items.length > 0 && (
        <div className="space-y-3">
          <h2 className="text-lg font-bold text-slate-900">Extracted Dates ({items.length})</h2>
          {items.map((item) => (
            <div key={item.date_id} className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded bg-indigo-100 px-2 py-0.5 text-xs font-bold uppercase text-indigo-900">
                    {item.category.replaceAll("_", " ")}
                  </span>
                  <span className="font-semibold text-slate-900">{item.original_expression}</span>
                  {item.normalized_date && (
                    <span className="text-xs text-slate-600">({item.normalized_date})</span>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => openConfirm(item)}
                  className="rounded border border-indigo-300 bg-indigo-50 px-3 py-1 text-xs font-semibold text-indigo-800 hover:bg-indigo-100"
                >
                  Review &amp; Set Reminder
                </button>
              </div>
              <p className="text-sm text-slate-800">{item.surrounding_sentence}</p>
              <p className="text-xs text-slate-600">
                <strong>Reason:</strong> {item.reason} ·{" "}
                <Link
                  href={`/documents/${item.document_id}/evidence?para=${item.paragraph_id}`}
                  className="underline text-indigo-700"
                >
                  Page {item.page_number} ({item.paragraph_id})
                </Link>
              </p>
              {item.requires_external_verification && (
                <p className="text-xs font-medium text-amber-800">
                  Requires verification: {item.external_rule_reference || "Confirm trigger date or statutory rule."}
                </p>
              )}
            </div>
          ))}
        </div>
      )}

      {confirmTarget && (
        <form
          onSubmit={handleSaveReminder}
          className="rounded-xl border-2 border-indigo-400 bg-indigo-50/40 p-5 space-y-4"
        >
          <h3 className="text-base font-bold text-slate-900">
            Confirm Reminder for &ldquo;{confirmTarget.original_expression}&rdquo;
          </h3>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-semibold text-slate-700">Reminder Title</label>
              <input
                type="text"
                required
                value={remTitle}
                onChange={(e) => setRemTitle(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700">Confirmed Calendar Date</label>
              <input
                type="date"
                required
                value={remDate}
                onChange={(e) => setRemDate(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              />
            </div>
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700">Notes</label>
            <input
              type="text"
              value={remNotes}
              onChange={(e) => setRemNotes(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            />
          </div>
          <label className="flex items-center gap-2 text-sm font-medium text-slate-800">
            <input
              type="checkbox"
              checked={confirmedBox}
              onChange={(e) => setConfirmedBox(e.target.checked)}
              className="h-4 w-4"
            />
            I have verified this date against the original document and confirm saving this reminder.
          </label>
          <div className="flex gap-3">
            <button
              type="submit"
              className="rounded-lg bg-indigo-700 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-800"
            >
              Save Confirmed Reminder
            </button>
            <button
              type="button"
              onClick={() => setConfirmTarget(null)}
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <h2 className="text-lg font-bold text-slate-900">Your Confirmed Reminders ({reminders.length})</h2>
        {reminders.length === 0 ? (
          <p className="mt-2 text-sm text-slate-600">No confirmed reminders saved yet.</p>
        ) : (
          <ul className="mt-3 space-y-2">
            {reminders.map((r) => (
              <li key={r.reminder_id} className="rounded-lg border border-slate-200 p-3 text-sm">
                <div className="font-semibold text-slate-900">
                  {r.reminder_date} — {r.title}
                </div>
                {r.notes && <div className="text-xs text-slate-600">{r.notes}</div>}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
