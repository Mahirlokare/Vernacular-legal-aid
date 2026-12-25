"use client";

import Link from "next/link";
import { Fragment, useEffect, useState } from "react";
import { EmptyState, InlineAlert, LoadingSkeleton } from "@/components/Feedback";
import { CalendarIcon, CheckCircleIcon } from "@/components/Icons";
import { api, ExtractedDateItem, ReminderItem } from "@/lib/api";
import { useAppContext } from "@/lib/context";
import { SAMPLE_DOC_ID } from "@/lib/sampleFixture";

export default function DeadlinesPage() {
  const { activeDocId, documents, setActiveDocId } = useAppContext();
  const [selectedDoc, setSelectedDoc] = useState(activeDocId || SAMPLE_DOC_ID);
  const [items, setItems] = useState<ExtractedDateItem[]>([]);
  const [reminders, setReminders] = useState<ReminderItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saveSuccess, setSaveSuccess] = useState<string | null>(null);

  const [confirmTarget, setConfirmTarget] = useState<ExtractedDateItem | null>(null);
  const [remTitle, setRemTitle] = useState("");
  const [remDate, setRemDate] = useState("");
  const [remNotes, setRemNotes] = useState("");
  const [confirmedBox, setConfirmedBox] = useState(false);

  useEffect(() => {
    if (activeDocId && activeDocId !== selectedDoc) {
      setSelectedDoc(activeDocId);
    }
  }, [activeDocId]);

  useEffect(() => {
    setItems([]);
    setConfirmTarget(null);
    setError(null);
    setSaveSuccess(null);
    if (selectedDoc && selectedDoc !== SAMPLE_DOC_ID) {
      api
        .listReminders(selectedDoc)
        .then(setReminders)
        .catch(() => setReminders([]));
    } else {
      setReminders([]);
    }
  }, [selectedDoc]);

  const handleExtract = async () => {
    if (!selectedDoc) {
      setError("Please select a document first.");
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
    setSaveSuccess(null);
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
    if (selectedDoc === SAMPLE_DOC_ID) {
      setReminders((prev) => [
        ...prev,
        {
          reminder_id: `local_${Date.now()}`,
          owner_id: "sample_session",
          document_id: selectedDoc,
          date_id: confirmTarget.date_id,
          title: remTitle,
          reminder_date: remDate,
          notes: remNotes,
          confirmed_at: new Date().toISOString(),
        },
      ]);
      setConfirmTarget(null);
      setSaveSuccess("Confirmed reminder added to your local session list.");
      return;
    }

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
      setSaveSuccess("Confirmed reminder saved.");
      const updated = await api.listReminders(selectedDoc);
      setReminders(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save reminder.");
    }
  };

  const counts = {
    explicit: items.filter((i) => i.category === "explicit_deadline").length,
    hearing: items.filter((i) => i.category === "future_hearing_date").length,
    eventDep: items.filter((i) => i.category === "event_dependent_deadline").length,
    interest: items.filter((i) => i.category === "interest_calculation_date").length,
    past: items.filter((i) => i.category === "past_date").length,
  };
  const groups: Array<[string, string]> = [
    ["explicit_deadline", "Explicit deadlines"], ["relative_deadline", "Relative deadlines"],
    ["event_dependent_deadline", "Event-dependent obligations"], ["future_hearing_date", "Scheduled proceedings"],
    ["interest_calculation_date", "Interest calculation dates"], ["past_date", "Historical dates"],
    ["uncertain_date", "Uncertain dates"], ["rule_inferred_deadline", "Rule-dependent periods"],
  ];
  const orderedItems = groups.flatMap(([category]) => items.filter((item) => item.category === category));

  return (
    <div className="space-y-6">
      <div className="border-b border-[var(--border-subtle)] pb-5">
        <h1 className="font-editorial text-3xl font-medium text-[var(--ink-primary)]">
          Deadlines &amp; Compliance Timeline
        </h1>
        <p className="mt-1 text-sm text-[var(--ink-secondary)]">
          Separates explicit deadlines and upcoming hearings from historical dates and
          event-dependent periods. Reminders are never auto-created without your confirmation.
        </p>
      </div>

      {/* Document Selector Toolbar */}
      <div className="flex flex-wrap items-end gap-4 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
        <div className="min-w-[260px] flex-1">
          <label htmlFor="dl-doc-select" className="block text-xs font-bold uppercase tracking-wider text-[var(--ink-muted)]">
            Source Document
          </label>
          <select
            id="dl-doc-select"
            value={selectedDoc}
            onChange={(e) => {
              setSelectedDoc(e.target.value);
              if (e.target.value && e.target.value !== SAMPLE_DOC_ID) setActiveDocId(e.target.value);
            }}
            className="mt-1.5 w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--ink-primary)]"
          >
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
          onClick={handleExtract}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-md bg-[var(--accent-navy)] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[var(--accent-navy-hover)] disabled:opacity-60"
        >
          <CalendarIcon className="h-4 w-4" />
          {loading ? "Extracting Dates..." : "Extract Dates & Deadlines"}
        </button>
      </div>

      {/* Category Summary Strip */}
      {items.length > 0 && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
          <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3">
            <div className="text-[10px] font-bold uppercase text-[var(--accent-terracotta)]">
              Explicit Deadlines
            </div>
            <div className="mt-0.5 font-mono text-xl font-semibold text-[var(--ink-primary)]">
              {counts.explicit}
            </div>
          </div>
          <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3">
            <div className="text-[10px] font-bold uppercase text-[var(--accent-navy)]">
              Future Hearings
            </div>
            <div className="mt-0.5 font-mono text-xl font-semibold text-[var(--ink-primary)]">
              {counts.hearing}
            </div>
          </div>
          <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3">
            <div className="text-[10px] font-bold uppercase text-[var(--status-caution)]">
              Event-Dependent
            </div>
            <div className="mt-0.5 font-mono text-xl font-semibold text-[var(--ink-primary)]">
              {counts.eventDep}
            </div>
          </div>
          <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3">
            <div className="text-[10px] font-bold uppercase text-[var(--ink-secondary)]">
              Interest Start Date
            </div>
            <div className="mt-0.5 font-mono text-xl font-semibold text-[var(--ink-primary)]">
              {counts.interest}
            </div>
          </div>
          <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3">
            <div className="text-[10px] font-bold uppercase text-[var(--ink-muted)]">
              Historical / Past
            </div>
            <div className="mt-0.5 font-mono text-xl font-semibold text-[var(--ink-primary)]">
              {counts.past}
            </div>
          </div>
        </div>
      )}

      {error && <InlineAlert variant="error">{error}</InlineAlert>}
      {saveSuccess && <InlineAlert variant="success">{saveSuccess}</InlineAlert>}
      {loading && <LoadingSkeleton rows={3} />}

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left 7 Cols: Chronological Compliance Timeline */}
        <div className="space-y-3 lg:col-span-7">
          {!loading && items.length === 0 ? (
            <EmptyState
              icon={<CalendarIcon className="h-5 w-5" />}
              title="No dates extracted yet"
              description="Click 'Extract Dates & Deadlines' above to inspect compliance dates, hearing schedules, and conditional timelines."
              actionLabel="Extract Dates Now"
              onAction={handleExtract}
            />
          ) : (
            orderedItems.map((item, index) => {
              const borderAccent =
                item.category === "explicit_deadline"
                  ? "border-l-[var(--accent-terracotta)]"
                  : item.category === "future_hearing_date"
                  ? "border-l-[var(--accent-navy)]"
                  : item.category === "event_dependent_deadline"
                  ? "border-l-[var(--status-caution)]"
                  : "border-l-[var(--border-strong)]";

              return (
                <Fragment key={item.date_id}>
                  {(index === 0 || orderedItems[index - 1].category !== item.category) && (
                    <h2 className="pt-3 font-editorial text-xl text-[var(--ink-primary)]">
                      {groups.find(([category]) => category === item.category)?.[1]}
                    </h2>
                  )}
                <article
                  className={`rounded-lg border border-[var(--border-subtle)] border-l-4 ${borderAccent} bg-[var(--bg-surface)] p-4 space-y-2.5`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded bg-[var(--bg-muted)] px-2 py-0.5 font-mono text-[10px] font-bold uppercase text-[var(--ink-primary)]">
                        {item.category.replaceAll("_", " ")}
                      </span>
                      <span className="font-semibold text-[var(--ink-primary)]">
                        {item.original_expression}
                      </span>
                      {item.normalized_date && (
                        <span className="font-mono text-xs text-[var(--ink-muted)]">
                          ({item.normalized_date})
                        </span>
                      )}
                    </div>
                    {["explicit_deadline", "relative_deadline", "event_dependent_deadline", "future_hearing_date"].includes(item.category) && <button
                      type="button"
                      onClick={() => openConfirm(item)}
                      className="rounded border border-[var(--accent-navy)] px-2.5 py-1 text-xs font-semibold text-[var(--accent-navy)] hover:bg-[var(--accent-navy-soft)]"
                    >
                      Review &amp; Set Reminder
                    </button>}
                  </div>

                  <p className="text-sm font-medium text-[var(--ink-primary)]">{item.associated_event}</p>
                  {item.related_expressions?.map((expression) => (
                    <p key={expression} className="text-xs text-[var(--ink-secondary)]">Related period · {expression}</p>
                  ))}
                  {item.responsible_party && <p className="text-xs">Responsible party · {item.responsible_party}</p>}
                  {item.action && <p className="text-xs">Action · {item.action}</p>}
                  {item.reference_date && <p className="text-xs">Reference date · {item.reference_date}</p>}
                  {item.interest_rate && <p className="text-xs">Interest rate · {item.interest_rate}</p>}
                  {item.principal && <p className="text-xs">Principal · {item.principal}</p>}
                  {item.interest_end && <p className="text-xs">{item.interest_end}</p>}
                  <p className="text-xs text-[var(--ink-secondary)]">{item.surrounding_sentence}</p>
                  {item.trigger_event && (
                    <p className="text-xs font-medium text-[var(--status-caution)]">
                      Trigger event: {item.trigger_event}
                    </p>
                  )}

                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--ink-secondary)]">
                    <span>{item.reason}</span>
                    <Link
                      href={`/evidence?id=${encodeURIComponent(item.document_id)}&para=${encodeURIComponent(
                        item.paragraph_id
                      )}`}
                      className="font-mono text-[11px] font-semibold text-[var(--accent-navy)] underline"
                    >
                      Page {item.page_number} · {item.paragraph_id}
                    </Link>
                  </div>
                  {item.evidence?.filter((e) => e.paragraph_id !== item.paragraph_id).map((e) => (
                    <Link key={e.paragraph_id} href={`/evidence?id=${encodeURIComponent(item.document_id)}&para=${encodeURIComponent(e.paragraph_id)}`}
                      className="block text-xs text-[var(--accent-navy)] underline">
                      Related source · Page {e.page_number} · {e.paragraph_id}
                    </Link>
                  ))}

                  {item.requires_external_verification && (
                    <p className="rounded bg-[var(--status-caution-soft)] px-2.5 py-1.5 text-xs text-[var(--status-caution)]">
                      Verification needed:{" "}
                      {item.external_rule_reference || "Confirm trigger date or statutory rule."}
                    </p>
                  )}
                </article>
                </Fragment>
              );
            })
          )}
        </div>

        {/* Right 5 Cols: Reminder Confirmation Drawer & Saved Reminders */}
        <div className="space-y-5 lg:col-span-5">
          {confirmTarget && (
            <form
              onSubmit={handleSaveReminder}
              className="space-y-3.5 rounded-lg border-2 border-[var(--accent-navy)] bg-[var(--bg-surface)] p-5"
            >
              <h2 className="font-editorial text-xl font-medium text-[var(--ink-primary)]">
                Confirm Reminder
              </h2>
              <p className="text-xs text-[var(--ink-secondary)]">
                Reviewing: <strong>{confirmTarget.original_expression}</strong>
              </p>

              <div>
                <label className="block text-xs font-semibold text-[var(--ink-primary)]">
                  Reminder Title
                </label>
                <input
                  type="text"
                  required
                  value={remTitle}
                  onChange={(e) => setRemTitle(e.target.value)}
                  className="mt-1 w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-[var(--ink-primary)]">
                  Confirmed Calendar Date
                </label>
                <input
                  type="date"
                  required
                  value={remDate}
                  onChange={(e) => setRemDate(e.target.value)}
                  className="mt-1 w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-[var(--ink-primary)]">
                  Source Reference Notes
                </label>
                <input
                  type="text"
                  value={remNotes}
                  onChange={(e) => setRemNotes(e.target.value)}
                  className="mt-1 w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
                />
              </div>

              <label className="flex cursor-pointer items-start gap-2 text-xs font-medium text-[var(--ink-primary)]">
                <input
                  type="checkbox"
                  checked={confirmedBox}
                  onChange={(e) => setConfirmedBox(e.target.checked)}
                  className="mt-0.5 h-4 w-4 accent-[var(--accent-navy)]"
                />
                I verified this date against the original paragraph and confirm saving this
                reminder.
              </label>

              <div className="flex gap-2.5 pt-1">
                <button
                  type="submit"
                  className="rounded-md bg-[var(--accent-navy)] px-4 py-2 text-xs font-semibold text-white hover:bg-[var(--accent-navy-hover)]"
                >
                  Save Confirmed Reminder
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmTarget(null)}
                  className="rounded-md border border-[var(--border-strong)] px-4 py-2 text-xs font-semibold text-[var(--ink-secondary)]"
                >
                  Cancel
                </button>
              </div>
            </form>
          )}

          <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
            <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-2.5">
              <h2 className="font-editorial text-lg font-medium text-[var(--ink-primary)]">
                Confirmed Reminders
              </h2>
              <span className="font-mono text-xs text-[var(--ink-muted)]">{reminders.length}</span>
            </div>

            {reminders.length === 0 ? (
              <p className="text-xs text-[var(--ink-secondary)]">
                No confirmed reminders saved yet. Select any extracted date to verify and add it.
              </p>
            ) : (
              <ul className="divide-y divide-[var(--border-subtle)]">
                {reminders.map((r) => (
                  <li key={r.reminder_id} className="py-2.5 first:pt-0 last:pb-0">
                    <div className="flex items-center gap-1.5 text-sm font-semibold text-[var(--ink-primary)]">
                      <CheckCircleIcon className="h-4 w-4 text-[var(--status-verified)]" />
                      <span className="font-mono text-xs text-[var(--accent-terracotta)]">
                        {r.reminder_date}
                      </span>
                      <span>— {r.title}</span>
                    </div>
                    {r.notes && (
                      <p className="mt-0.5 pl-5 text-xs text-[var(--ink-muted)]">{r.notes}</p>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
