"use client";

import { useState } from "react";
import { EmptyState, InlineAlert, LoadingSkeleton } from "@/components/Feedback";
import { ExternalLinkIcon, ShieldIcon } from "@/components/Icons";
import { api, LegalAidResult } from "@/lib/api";
import { useAppContext } from "@/lib/context";

const CATEGORIES = [
  { code: "none", label: "None / General Income-Based Check (Section 12(h))" },
  { code: "woman", label: "Woman (Section 12(c) — Income Exempt)" },
  { code: "child", label: "Child under 18 (Section 12(c) — Income Exempt)" },
  { code: "sc_st", label: "Scheduled Caste / Scheduled Tribe (Section 12(a))" },
  { code: "person_with_disability", label: "Person with Disability (Section 12(d))" },
  { code: "industrial_workman", label: "Industrial Workman (Section 12(f))" },
  { code: "in_custody", label: "Person in Custody (Section 12(g))" },
  { code: "trafficking_or_begar_victim", label: "Victim of Trafficking / Begar (Section 12(b))" },
  { code: "undeserved_want", label: "Victim of Disaster / Atrocity (Section 12(e))" },
];

export default function LegalAidPage() {
  const { language } = useAppContext();
  const [stateOrUt, setStateOrUt] = useState("Delhi");
  const [courtForum, setCourtForum] = useState("high_court_or_district");
  const [category, setCategory] = useState("none");
  const [income, setIncome] = useState("");
  const [specialStatus, setSpecialStatus] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<LegalAidResult | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const res = await api.checkLegalAid({
        state_or_ut: stateOrUt.trim(),
        court_forum: courtForum,
        eligibility_category: category,
        annual_income_inr: income.trim() ? Number(income) : null,
        special_status: specialStatus || null,
        language,
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to evaluate eligibility.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="border-b border-[var(--border-subtle)] pb-5">
        <h1 className="font-editorial text-3xl font-medium text-[var(--ink-primary)]">
          Preliminary Free Legal-Aid Eligibility Checker
        </h1>
        <p className="mt-1 text-sm text-[var(--ink-secondary)]">
          Evaluated deterministically from verified NALSA / SLSA rules under Section 12 &amp;
          Section 13(1) of the Legal Services Authorities Act, 1987. Unlisted state ceilings prompt
          official verification rather than assuming one national threshold.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left 6 Cols: Guided Form */}
        <form
          onSubmit={handleSubmit}
          className="space-y-4 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 lg:col-span-6"
        >
          <h2 className="font-editorial text-xl font-medium text-[var(--ink-primary)]">
            Applicant Criteria
          </h2>

          <div>
            <label htmlFor="aid-state" className="block text-xs font-bold uppercase tracking-wider text-[var(--ink-muted)]">
              State or Union Territory
            </label>
            <input
              id="aid-state"
              type="text"
              required
              value={stateOrUt}
              onChange={(e) => setStateOrUt(e.target.value)}
              placeholder="e.g., Maharashtra, Delhi, Assam"
              className="mt-1.5 w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--ink-primary)]"
            />
            <p className="mt-1 text-[11px] text-[var(--ink-muted)]">
              Official NALSA income ceilings are loaded for all 37 listed States and Union Territories. Special local rules may still require authority confirmation.
            </p>
          </div>

          <div>
            <label htmlFor="aid-forum" className="block text-xs font-bold uppercase tracking-wider text-[var(--ink-muted)]">
              Court Forum
            </label>
            <select
              id="aid-forum"
              value={courtForum}
              onChange={(e) => setCourtForum(e.target.value)}
              className="mt-1.5 w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--ink-primary)]"
            >
              <option value="high_court_or_district">District / High Court (SLSA / DLSA)</option>
              <option value="supreme_court">Supreme Court of India (SCLSC — Rs. 5,00,000)</option>
            </select>
          </div>

          <div>
            <label htmlFor="aid-cat" className="block text-xs font-bold uppercase tracking-wider text-[var(--ink-muted)]">
              Section 12 Category
            </label>
            <select
              id="aid-cat"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="mt-1.5 w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--ink-primary)]"
            >
              {CATEGORIES.map((c) => (
                <option key={c.code} value={c.code}>
                  {c.label}
                </option>
              ))}
            </select>
          </div>

          {category === "none" && (
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="aid-income" className="block text-xs font-bold uppercase tracking-wider text-[var(--ink-muted)]">
                  Annual Income (INR)
                </label>
                <input
                  id="aid-income"
                  type="number"
                  min={0}
                  value={income}
                  onChange={(e) => setIncome(e.target.value)}
                  placeholder="e.g., 250000"
                  className="mt-1.5 w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--ink-primary)]"
                />
              </div>

              <div>
                <label htmlFor="aid-special" className="block text-xs font-bold uppercase tracking-wider text-[var(--ink-muted)]">
                  State Special Status
                </label>
                <select
                  id="aid-special"
                  value={specialStatus}
                  onChange={(e) => setSpecialStatus(e.target.value)}
                  className="mt-1.5 w-full rounded-md border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--ink-primary)]"
                >
                  <option value="">None</option>
                  <option value="senior_citizen">Senior Citizen (Delhi Rs. 4L)</option>
                  <option value="transgender">Transgender (Delhi Rs. 4L)</option>
                </select>
              </div>
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="inline-flex w-full items-center justify-center gap-2 rounded-md bg-[var(--accent-navy)] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[var(--accent-navy-hover)] disabled:opacity-60"
          >
            <ShieldIcon className="h-4 w-4" />
            {loading ? "Evaluating Verified Rules..." : "Check Preliminary Eligibility"}
          </button>
        </form>

        {/* Right 6 Cols: Official-Style Preliminary Dossier */}
        <div className="lg:col-span-6">
          {error && <InlineAlert variant="error">{error}</InlineAlert>}
          {loading && <LoadingSkeleton rows={3} />}

          {!loading && !result && !error && (
            <EmptyState
              icon={<ShieldIcon className="h-5 w-5" />}
              title="Preliminary Assessment Dossier"
              description="Submit your State/UT, forum, and Section 12 category on the left. Powered by verified NALSA rules stored in Supabase Postgres."
            />
          )}

          {!loading && result && (
            <section className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-surface)] p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] pb-3">
                <span
                  className={`rounded px-2.5 py-1 font-mono text-[11px] font-bold uppercase ${
                    result.outcome === "appears_to_meet_criteria"
                      ? "bg-[var(--status-verified-soft)] text-[var(--status-verified)]"
                      : result.outcome === "more_information_required"
                      ? "bg-[var(--status-caution-soft)] text-[var(--status-caution)]"
                      : "bg-[var(--bg-muted)] text-[var(--ink-primary)]"
                  }`}
                >
                  {result.outcome.replaceAll("_", " ")}
                </span>
                <span className="font-mono text-[11px] text-[var(--ink-muted)]">
                  {result.applicable_rule}
                </span>
              </div>

              <h2 className="font-editorial text-xl font-medium text-[var(--ink-primary)]">
                {result.authority_name}
              </h2>

              <p className="text-sm leading-relaxed text-[var(--ink-primary)]">
                {result.translated_explanation || result.plain_language_explanation}
              </p>

              {result.satisfied_criteria.length > 0 && (
                <div>
                  <h3 className="font-sans text-xs font-bold uppercase tracking-wider text-[var(--status-verified)]">
                    Satisfied Criteria
                  </h3>
                  <ul className="mt-1.5 list-disc space-y-1 pl-5 text-xs text-[var(--ink-secondary)]">
                    {result.satisfied_criteria.map((c, i) => (
                      <li key={i}>{c}</li>
                    ))}
                  </ul>
                </div>
              )}

              {result.missing_or_uncertain_criteria.length > 0 && (
                <div>
                  <h3 className="font-sans text-xs font-bold uppercase tracking-wider text-[var(--status-caution)]">
                    Verification / Missing Information
                  </h3>
                  <ul className="mt-1.5 list-disc space-y-1 pl-5 text-xs text-[var(--ink-secondary)]">
                    {result.missing_or_uncertain_criteria.map((c, i) => (
                      <li key={i}>{c}</li>
                    ))}
                  </ul>
                </div>
              )}

              <div>
                <h3 className="font-sans text-xs font-bold uppercase tracking-wider text-[var(--ink-muted)]">
                  Typical Required Documents
                </h3>
                <ul className="mt-1.5 list-disc space-y-1 pl-5 text-xs text-[var(--ink-secondary)]">
                  {result.required_documents.map((doc, i) => (
                    <li key={i}>{doc}</li>
                  ))}
                </ul>
              </div>

              <div className="space-y-1.5 border-t border-[var(--border-subtle)] pt-3 text-xs text-[var(--ink-secondary)]">
                <div className="flex flex-wrap items-center gap-3">
                  <span>
                    <strong>NALSA Toll-Free Helpline:</strong>{" "}
                    <span className="font-mono font-semibold text-[var(--accent-terracotta)]">
                      {result.helpline}
                    </span>
                  </span>
                  {result.official_sources.map((url, idx) => (
                    <a
                      key={url}
                      href={url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 font-medium text-[var(--accent-navy)] underline"
                    >
                      Official Source {idx + 1} <ExternalLinkIcon className="h-3 w-3" />
                    </a>
                  ))}
                </div>
                <p className="text-[11px] text-[var(--ink-muted)]">{result.disclaimer}</p>
              </div>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
