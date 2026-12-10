"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { PrivacyNotice } from "@/components/PrivacyNotice";
import { useAppContext } from "@/lib/context";

export default function HomePage() {
  const router = useRouter();
  const { language, setLanguage, activeDocId, documents } = useAppContext();
  const [quickQuestion, setQuickQuestion] = useState("");

  const handleQuestionFirst = (e: React.FormEvent) => {
    e.preventDefault();
    if (!quickQuestion.trim()) return;
    if (typeof window !== "undefined") {
      window.sessionStorage.setItem("nyayasetu_prefill_q", quickQuestion.trim());
    }
    router.push("/qa");
  };

  return (
    <div className="space-y-8">
      <section className="rounded-2xl border border-indigo-100 bg-white p-6 shadow-xs sm:p-8">
        <span className="inline-block rounded-full bg-indigo-50 px-3 py-1 text-xs font-semibold text-indigo-800">
          Document-Grounded · Citation-Verified · Multilingual
        </span>
        <h1 className="mt-3 text-3xl font-bold tracking-tight text-slate-900 sm:text-4xl">
          Understand Legal Documents in Plain Language
        </h1>
        <p className="mt-3 max-w-3xl text-base text-slate-700">
          Upload a court judgment, order, legal notice, rental paper, or consumer dispute PDF to get a
          structured summary, ask questions in English or Indian regional languages, verify every
          answer against original source paragraphs, extract deadlines, check preliminary free
          legal-aid eligibility (NALSA), and prepare a preliminary consumer complaint draft.
        </p>

        <div className="mt-6 flex flex-wrap items-center gap-3">
          <Link
            href="/upload"
            className="rounded-lg bg-indigo-700 px-5 py-2.5 text-sm font-semibold text-white hover:bg-indigo-800"
          >
            Upload a Legal Document (PDF)
          </Link>
          {activeDocId && (
            <Link
              href={`/documents/${activeDocId}/summary`}
              className="rounded-lg border border-indigo-200 bg-indigo-50 px-5 py-2.5 text-sm font-semibold text-indigo-900 hover:bg-indigo-100"
            >
              Open Active Document Summary
            </Link>
          )}
          <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
            <span className="text-xs font-semibold text-slate-600">Preferred Language:</span>
            {[
              { code: "en", label: "English" },
              { code: "hi", label: "हिन्दी" },
              { code: "mr", label: "मराठी" },
              { code: "ta", label: "தமிழ்" },
            ].map((l) => (
              <button
                key={l.code}
                type="button"
                onClick={() => setLanguage(l.code)}
                className={`rounded px-2 py-1 text-xs font-medium ${
                  language === l.code
                    ? "bg-indigo-700 text-white"
                    : "bg-white text-slate-700 hover:bg-slate-100"
                }`}
              >
                {l.label}
              </button>
            ))}
          </div>
        </div>
      </section>

      <section className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
          <h2 className="text-lg font-bold text-slate-900">Question-First Entry</h2>
          <p className="mt-1 text-sm text-slate-600">
            Have a legal question right now? Ask in your preferred language. If your question needs
            specific facts from a case document, the system will prompt you to upload it.
          </p>
          <form onSubmit={handleQuestionFirst} className="mt-4 flex flex-col gap-3 sm:flex-row">
            <input
              type="text"
              value={quickQuestion}
              onChange={(e) => setQuickQuestion(e.target.value)}
              placeholder="e.g., What is the limitation period under Section 69 CPA 2019?"
              className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-indigo-600 focus:outline-none"
            />
            <button
              type="submit"
              className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-semibold text-white hover:bg-slate-800"
            >
              Ask Question
            </button>
          </form>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
          <h2 className="text-lg font-bold text-slate-900">Dedicated Citizen Action Tools</h2>
          <p className="mt-1 text-sm text-slate-600">
            Each tool runs independently on demand rather than forcing everything into one chat box.
          </p>
          <div className="mt-4 grid gap-2 sm:grid-cols-3">
            <Link
              href="/deadlines"
              className="rounded-lg border border-slate-200 p-3 text-sm hover:border-indigo-300 hover:bg-indigo-50/40"
            >
              <div className="font-semibold text-slate-900">Deadlines</div>
              <div className="mt-0.5 text-xs text-slate-600">Dates &amp; confirmed reminders</div>
            </Link>
            <Link
              href="/legal-aid"
              className="rounded-lg border border-slate-200 p-3 text-sm hover:border-indigo-300 hover:bg-indigo-50/40"
            >
              <div className="font-semibold text-slate-900">Legal-Aid Check</div>
              <div className="mt-0.5 text-xs text-slate-600">NALSA / SLSA Section 12 rules</div>
            </Link>
            <Link
              href="/complaints"
              className="rounded-lg border border-slate-200 p-3 text-sm hover:border-indigo-300 hover:bg-indigo-50/40"
            >
              <div className="font-semibold text-slate-900">Complaint Draft</div>
              <div className="mt-0.5 text-xs text-slate-600">Confirmed e-Jagriti template</div>
            </Link>
          </div>
          {documents.length > 0 && (
            <p className="mt-3 text-xs text-slate-500">
              Active session documents: <strong>{documents.length}</strong>
            </p>
          )}
        </div>
      </section>

      <PrivacyNotice />
    </div>
  );
}
