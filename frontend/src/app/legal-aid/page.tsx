"use client";

import { useState } from "react";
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
      setError(err instanceof Error ? err.message : "Failed to check eligibility.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">
          Preliminary Free Legal-Aid Eligibility Checker
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Evaluated deterministically against Section 12 &amp; Section 13(1) of the Legal Services
          Authorities Act, 1987 and verified NALSA/SLSA rules. Does not store unnecessary personal data.
        </p>
      </div>

      <form
        onSubmit={handleSubmit}
        className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs space-y-4"
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="aid-state" className="block text-xs font-semibold text-slate-700">
              State or Union Territory
            </label>
            <input
              id="aid-state"
              type="text"
              required
              value={stateOrUt}
              onChange={(e) => setStateOrUt(e.target.value)}
              placeholder="e.g., Delhi, Maharashtra, Tamil Nadu, Karnataka"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          <div>
            <label htmlFor="aid-forum" className="block text-xs font-semibold text-slate-700">
              Court Forum
            </label>
            <select
              id="aid-forum"
              value={courtForum}
              onChange={(e) => setCourtForum(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="high_court_or_district">District / High Court (SLSA / DLSA)</option>
              <option value="supreme_court">Supreme Court of India (SCLSC)</option>
            </select>
          </div>

          <div>
            <label htmlFor="aid-cat" className="block text-xs font-semibold text-slate-700">
              Section 12 Eligibility Category
            </label>
            <select
              id="aid-cat"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              {CATEGORIES.map((c) => (
                <option key={c.code} value={c.code}>
                  {c.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="aid-income" className="block text-xs font-semibold text-slate-700">
              Approximate Annual Income (INR, if applicable)
            </label>
            <input
              id="aid-income"
              type="number"
              min={0}
              value={income}
              onChange={(e) => setIncome(e.target.value)}
              placeholder="e.g., 250000"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          <div>
            <label htmlFor="aid-special" className="block text-xs font-semibold text-slate-700">
              State Special Status (optional)
            </label>
            <select
              id="aid-special"
              value={specialStatus}
              onChange={(e) => setSpecialStatus(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">None</option>
              <option value="senior_citizen">Senior Citizen (Delhi ceiling Rs. 4,00,000)</option>
              <option value="transgender">Transgender (Delhi ceiling Rs. 4,00,000)</option>
            </select>
          </div>
        </div>

        <button
          type="submit"
          disabled={loading}
          className="rounded-lg bg-indigo-700 px-5 py-2.5 text-sm font-semibold text-white hover:bg-indigo-800 disabled:opacity-60"
        >
          {loading ? "Evaluating Rules..." : "Check Preliminary Eligibility"}
        </button>
      </form>

      {error && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          {error}
        </div>
      )}

      {result && (
        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span
              className={`rounded-full px-3 py-1 text-xs font-bold uppercase ${
                result.outcome === "appears_to_meet_criteria"
                  ? "bg-emerald-100 text-emerald-900"
                  : result.outcome === "more_information_required"
                  ? "bg-amber-100 text-amber-900"
                  : "bg-slate-200 text-slate-800"
              }`}
            >
              {result.outcome.replaceAll("_", " ")}
            </span>
            <span className="text-xs font-semibold text-slate-600">{result.applicable_rule}</span>
          </div>

          <h2 className="text-lg font-bold text-slate-900">{result.authority_name}</h2>
          <p className="text-sm leading-relaxed text-slate-800">
            {result.translated_explanation || result.plain_language_explanation}
          </p>

          {result.satisfied_criteria.length > 0 && (
            <div>
              <h3 className="text-xs font-bold uppercase text-emerald-800">Satisfied Criteria</h3>
              <ul className="mt-1 list-disc pl-5 text-sm text-slate-700">
                {result.satisfied_criteria.map((c, i) => (
                  <li key={i}>{c}</li>
                ))}
              </ul>
            </div>
          )}

          {result.missing_or_uncertain_criteria.length > 0 && (
            <div>
              <h3 className="text-xs font-bold uppercase text-amber-800">
                Missing / Needs Official Verification
              </h3>
              <ul className="mt-1 list-disc pl-5 text-sm text-slate-700">
                {result.missing_or_uncertain_criteria.map((c, i) => (
                  <li key={i}>{c}</li>
                ))}
              </ul>
            </div>
          )}

          <div>
            <h3 className="text-xs font-bold uppercase text-slate-700">Typical Required Documents</h3>
            <ul className="mt-1 list-disc pl-5 text-sm text-slate-700">
              {result.required_documents.map((doc, i) => (
                <li key={i}>{doc}</li>
              ))}
            </ul>
          </div>

          <div className="border-t border-slate-200 pt-3 text-xs text-slate-600 space-y-1">
            <p>
              <strong>Official Referral:</strong> NALSA Toll-Free Helpline <strong>{result.helpline}</strong> ·{" "}
              {result.official_sources.map((url, idx) => (
                <a key={url} href={url} target="_blank" rel="noreferrer" className="mr-3 text-indigo-700 underline">
                  Source {idx + 1}
                </a>
              ))}
            </p>
            <p>{result.disclaimer}</p>
          </div>
        </section>
      )}
    </div>
  );
}
