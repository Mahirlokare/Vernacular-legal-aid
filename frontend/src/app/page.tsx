"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import {
  CalendarIcon,
  ChevronRightIcon,
  ExternalLinkIcon,
  FileDraftIcon,
  QuoteIcon,
  SearchIcon,
  ShieldIcon,
  UploadIcon,
} from "@/components/Icons";
import { PrivacyNotice } from "@/components/PrivacyNotice";
import { useAppContext } from "@/lib/context";

const QUICK_PROMPTS = [
  "What is the limitation period under Section 69 CPA 2019?",
  "Who is eligible for free legal aid under Section 12?",
  "What are the remedies under Section 35 Consumer Protection Act?",
];

const PIPELINE_STEPS = [
  {
    num: "01",
    title: "Parse & Scanned OCR",
    desc: "Validates PDF structure via PyMuPDF and applies Tesseract OCR to image-based pages while keeping page numbers intact.",
  },
  {
    num: "02",
    title: "Legal-Structure Chunker",
    desc: "Groups paragraphs by section role—facts, issues, reasoning, final order—instead of slicing mid-sentence.",
  },
  {
    num: "03",
    title: "Hybrid Retrieval & Rerank",
    desc: "Separates your PDF from India Code & NALSA references, combining semantic search, BM25, and statutory regex.",
  },
  {
    num: "04",
    title: "7-Step Citation Verification",
    desc: "Checks every claim against retrieved paragraphs, removes unsupported claims, and refuses when evidence is missing.",
  },
];

const OFFICIAL_PORTALS = [
  { name: "Supreme Court of India", url: "https://www.sci.gov.in", scope: "Judgments & daily orders" },
  { name: "eCourts Judgments", url: "https://judgments.ecourts.gov.in", scope: "High Court & District orders" },
  { name: "India Code", url: "https://www.indiacode.nic.in", scope: "Central Acts & sections" },
  { name: "NALSA Portal", url: "https://nalsa.gov.in", scope: "Legal-aid guidelines · Helpline 15100" },
  { name: "e-Jagriti Consumer Portal", url: "https://e-jagriti.gov.in", scope: "Official consumer complaint filing" },
];

export default function HomePage() {
  const router = useRouter();
  const { language, setLanguage, activeDocId } = useAppContext();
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
    <div className="divide-y divide-[var(--border-subtle)]">
      {/* 1. Asymmetric 12-Column Editorial Hero */}
      <section className="mx-auto max-w-7xl px-4 py-12 sm:px-6 lg:py-16">
        <div className="grid items-start gap-10 lg:grid-cols-12 lg:gap-12">
          <div className="space-y-6 lg:col-span-7">
            <div className="inline-flex items-center gap-2 rounded-sm border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3 py-1 text-xs font-semibold uppercase tracking-wider text-[var(--accent-navy)]">
              <span>Document-Grounded Civic Legal Aid</span>
              <span className="text-[var(--ink-muted)]">·</span>
              <span>EN / हिन्दी / मराठी / தமிழ்</span>
            </div>

            <h1 className="font-editorial text-4xl font-medium leading-[1.12] text-[var(--ink-primary)] sm:text-5xl">
              Read Indian legal orders clearly—with every sentence tied to its source paragraph.
            </h1>

            <p className="max-w-2xl text-base leading-relaxed text-[var(--ink-secondary)] sm:text-lg">
              Upload a court judgment, legal notice, rental paper, or consumer order. NyayaSetu
              extracts structured sections, answers questions in plain regional language, flags
              compliance deadlines, and checks NALSA free legal-aid rules without inventing facts.
            </p>

            {/* Primary & Secondary Actions */}
            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Link
                href="/upload"
                className="inline-flex items-center gap-2 rounded-md bg-[var(--accent-navy)] px-5 py-3 text-sm font-semibold text-white transition hover:bg-[var(--accent-navy-hover)]"
              >
                <UploadIcon className="h-4 w-4" />
                Upload a Legal PDF
              </Link>
              <Link
                href={activeDocId ? `/summary?id=${encodeURIComponent(activeDocId)}` : "/summary?id=sample_consumer_judgment"}
                className="inline-flex items-center gap-2 rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] px-5 py-3 text-sm font-semibold text-[var(--ink-primary)] transition hover:bg-[var(--bg-muted)]"
              >
                Inspect Sample Judgment
                <ChevronRightIcon className="h-4 w-4" />
              </Link>
            </div>

            {/* Preferred Output Language Switcher */}
            <div className="flex flex-wrap items-center gap-2 pt-1 text-xs">
              <span className="font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
                Output Language:
              </span>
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
                  className={`rounded-sm border px-2.5 py-1 font-medium transition ${
                    language === l.code
                      ? "border-[var(--accent-navy)] bg-[var(--accent-navy)] text-white"
                      : "border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--ink-secondary)] hover:border-[var(--border-strong)]"
                  }`}
                >
                  {l.label}
                </button>
              ))}
            </div>

            {/* Inline Question-First Entry */}
            <div className="border-t border-[var(--border-subtle)] pt-6">
              <p className="text-xs font-bold uppercase tracking-wider text-[var(--ink-muted)]">
                Question-First Lookup (Document or India Code Statute)
              </p>
              <form onSubmit={handleQuestionFirst} className="mt-2.5 flex flex-col gap-2.5 sm:flex-row">
                <label htmlFor="hero-question-input" className="sr-only">
                  Ask a legal question
                </label>
                <input
                  id="hero-question-input"
                  type="text"
                  value={quickQuestion}
                  onChange={(e) => setQuickQuestion(e.target.value)}
                  placeholder="Ask about an order, Consumer Protection Act section, or deadline..."
                  className="flex-1 rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 py-2.5 text-sm text-[var(--ink-primary)] placeholder:text-[var(--ink-muted)]"
                />
                <button
                  type="submit"
                  className="inline-flex items-center justify-center gap-2 rounded-md border border-[var(--ink-primary)] bg-[var(--ink-primary)] px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-black"
                >
                  <SearchIcon className="h-4 w-4" />
                  Ask Question
                </button>
              </form>
              <div className="mt-2.5 flex flex-wrap gap-2">
                {QUICK_PROMPTS.map((q) => (
                  <button
                    key={q}
                    type="button"
                    onClick={() => setQuickQuestion(q)}
                    className="rounded-sm border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1 text-left text-[11px] text-[var(--ink-secondary)] transition hover:border-[var(--border-strong)] hover:text-[var(--ink-primary)]"
                  >
                    {q}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Right Column: Authentic Document-to-Citation Specimen */}
          <div className="lg:col-span-5">
            <div className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-surface)] shadow-xs">
              <div className="flex items-center justify-between border-b border-[var(--border-subtle)] bg-[var(--bg-muted)]/70 px-4 py-3">
                <span className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-primary)]">
                  Specimen · CC/2025/412 (Pune)
                </span>
                <span className="inline-flex items-center gap-1 rounded bg-[var(--status-verified-soft)] px-2 py-0.5 text-[11px] font-semibold text-[var(--status-verified)]">
                  Citation Verified
                </span>
              </div>

              <div className="divide-y divide-[var(--border-subtle)] p-5 text-sm">
                <div className="pb-4 space-y-2">
                  <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
                    <span className="inline-flex items-center gap-1">
                      <QuoteIcon className="h-3.5 w-3.5 text-[var(--accent-navy)]" />
                      Original Source Paragraph
                    </span>
                    <span className="font-mono text-[var(--accent-navy)]">Page 2 · p_2_003</span>
                  </div>
                  <blockquote className="border-l-2 border-[var(--accent-navy)] bg-[var(--bg-canvas)] px-3 py-2.5 text-xs leading-relaxed text-[var(--ink-primary)]">
                    &ldquo;2. The Opposite Party is directed to refund Rs. 42,500/- with 9% per
                    annum interest from 02 April 2026 and pay Rs. 10,000/- as compensation for mental
                    agony plus Rs. 5,000/- toward litigation costs.&rdquo;
                  </blockquote>
                </div>

                <div className="py-4 space-y-1.5">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-muted)]">
                    Plain-Language Output (Preserving Exact Terms)
                  </p>
                  <p className="text-sm leading-relaxed text-[var(--ink-primary)]">
                    The Commission ordered Zenith Electronics to refund{" "}
                    <span className="font-mono text-xs font-semibold text-[var(--accent-navy)]">
                      Rs. 42,500/-
                    </span>{" "}
                    (plus 9% annual interest from 02 April 2026), pay Rs. 10,000/- compensation,
                    and Rs. 5,000/- litigation costs.
                  </p>
                </div>

                <div className="pt-4 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div>
                    <span className="font-semibold text-[var(--accent-terracotta)]">
                      Explicit Deadline:
                    </span>{" "}
                    <span className="font-mono text-[var(--ink-primary)]">15 Dec 2026</span>
                  </div>
                  <Link
                    href="/summary?id=sample_consumer_judgment"
                    className="font-semibold text-[var(--accent-navy)] underline underline-offset-2"
                  >
                    Open Full Specimen →
                  </Link>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 2. 4-Stage Grounding Pipeline Strip */}
      <section className="bg-[var(--bg-surface)]">
        <div className="mx-auto max-w-7xl px-4 py-12 sm:px-6">
          <div className="mb-8 max-w-2xl">
            <p className="text-xs font-bold uppercase tracking-wider text-[var(--accent-terracotta)]">
              Anti-Hallucination Architecture
            </p>
            <h2 className="mt-1 font-editorial text-2xl font-medium text-[var(--ink-primary)] sm:text-3xl">
              How every answer stays bound to evidence
            </h2>
          </div>

          <div className="grid gap-6 border-t border-[var(--border-subtle)] pt-8 sm:grid-cols-2 lg:grid-cols-4">
            {PIPELINE_STEPS.map((step) => (
              <div key={step.num} className="space-y-2 border-l border-[var(--border-subtle)] pl-4">
                <span className="font-mono text-xs font-semibold text-[var(--accent-terracotta)]">
                  {step.num}
                </span>
                <h3 className="font-sans text-base font-bold text-[var(--ink-primary)]">
                  {step.title}
                </h3>
                <p className="text-xs leading-relaxed text-[var(--ink-secondary)]">{step.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* 3. Dedicated Citizen Action Tools (Asymmetric Editorial Columns) */}
      <section className="mx-auto max-w-7xl px-4 py-12 sm:px-6">
        <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-xs font-bold uppercase tracking-wider text-[var(--ink-muted)]">
              Modular Citizen Utilities
            </p>
            <h2 className="mt-1 font-editorial text-2xl font-medium text-[var(--ink-primary)] sm:text-3xl">
              Three focused tools—never buried inside a single chat box
            </h2>
          </div>
          <Link
            href="/upload"
            className="text-sm font-semibold text-[var(--accent-navy)] underline underline-offset-4"
          >
            Go to Document Workspace →
          </Link>
        </div>

        <div className="grid gap-8 border-y border-[var(--border-subtle)] py-8 md:grid-cols-3">
          <div className="flex flex-col justify-between space-y-4">
            <div className="space-y-2">
              <div className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--accent-terracotta)]">
                <CalendarIcon className="h-4.5 w-4.5" />
              </div>
              <h3 className="font-editorial text-xl font-medium text-[var(--ink-primary)]">
                Deadline &amp; Hearing Extractor
              </h3>
              <p className="text-sm leading-relaxed text-[var(--ink-secondary)]">
                Separates historical dates from explicit compliance deadlines and event-dependent
                timelines (&ldquo;within 15 days from receipt&rdquo;). Reminders are saved only
                after your explicit confirmation.
              </p>
            </div>
            <Link
              href="/deadlines"
              className="inline-flex items-center gap-1 text-sm font-semibold text-[var(--accent-navy)] hover:underline"
            >
              Extract Dates &amp; Deadlines <ChevronRightIcon />
            </Link>
          </div>

          <div className="flex flex-col justify-between space-y-4 md:border-l md:border-[var(--border-subtle)] md:pl-8">
            <div className="space-y-2">
              <div className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--status-verified)]">
                <ShieldIcon className="h-4.5 w-4.5" />
              </div>
              <h3 className="font-editorial text-xl font-medium text-[var(--ink-primary)]">
                NALSA / SLSA Eligibility Rules
              </h3>
              <p className="text-sm leading-relaxed text-[var(--ink-secondary)]">
                Deterministic preliminary check under Section 12 &amp; 13(1) of the Legal Services
                Authorities Act, 1987—distinguishing income-exempt categories from verified State
                and Supreme Court ceilings.
              </p>
            </div>
            <Link
              href="/legal-aid"
              className="inline-flex items-center gap-1 text-sm font-semibold text-[var(--accent-navy)] hover:underline"
            >
              Check Legal-Aid Criteria <ChevronRightIcon />
            </Link>
          </div>

          <div className="flex flex-col justify-between space-y-4 md:border-l md:border-[var(--border-subtle)] md:pl-8">
            <div className="space-y-2">
              <div className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--accent-navy)]">
                <FileDraftIcon className="h-4.5 w-4.5" />
              </div>
              <h3 className="font-editorial text-xl font-medium text-[var(--ink-primary)]">
                Consumer Complaint Draft Studio
              </h3>
              <p className="text-sm leading-relaxed text-[var(--ink-secondary)]">
                Builds an editable Section 35 Consumer Protection Act, 2019 draft strictly from
                facts you review and confirm—highlighting missing fields and exporting DOCX/PDF for
                review before e-Jagriti filing.
              </p>
            </div>
            <Link
              href="/complaints"
              className="inline-flex items-center gap-1 text-sm font-semibold text-[var(--accent-navy)] hover:underline"
            >
              Prepare Preliminary Draft <ChevronRightIcon />
            </Link>
          </div>
        </div>
      </section>

      {/* 4. Verified Official Sources & Privacy Notice */}
      <section className="mx-auto max-w-7xl px-4 py-12 sm:px-6">
        <div className="grid gap-8 lg:grid-cols-12">
          <div className="space-y-4 lg:col-span-6">
            <h2 className="font-editorial text-2xl font-medium text-[var(--ink-primary)]">
              Verified Public Legal Knowledge Sources
            </h2>
            <p className="text-sm text-[var(--ink-secondary)]">
              External statutory lookups and procedural references are kept strictly separate from
              your private documents and linked back to official Government of India portals.
            </p>
            <ul className="divide-y divide-[var(--border-subtle)] rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
              {OFFICIAL_PORTALS.map((p) => (
                <li key={p.url} className="flex items-center justify-between gap-4 px-4 py-2.5 text-xs">
                  <div>
                    <span className="font-semibold text-[var(--ink-primary)]">{p.name}</span>
                    <span className="ml-2 text-[var(--ink-muted)]">— {p.scope}</span>
                  </div>
                  <a
                    href={p.url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex shrink-0 items-center gap-1 font-mono text-[11px] font-medium text-[var(--accent-navy)] hover:underline"
                  >
                    Visit <ExternalLinkIcon className="h-3 w-3" />
                  </a>
                </li>
              ))}
            </ul>
          </div>

          <div className="flex flex-col justify-center lg:col-span-6">
            <PrivacyNotice />
          </div>
        </div>
      </section>
    </div>
  );
}
