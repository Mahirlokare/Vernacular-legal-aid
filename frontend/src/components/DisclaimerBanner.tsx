import Link from "next/link";
import { ExternalLinkIcon, NyayaSealIcon } from "./Icons";

const DISCLAIMERS = [
  "Provides general informational assistance grounded in the uploaded document.",
  "AI simplifications and regional translations may contain errors.",
  "Not a substitute for a qualified advocate or formal legal representation.",
  "All deadlines, limitation periods, and court procedures must be independently verified.",
  "Seek qualified legal counsel immediately for urgent or high-stakes matters.",
];

export function DisclaimerBanner({ compact = false }: { compact?: boolean }) {
  if (compact) {
    return (
      <footer
        aria-label="Legal Assistance Disclaimer"
        className="mt-auto border-t border-[var(--border-subtle)] bg-[var(--bg-muted)]/60 px-4 py-4 text-xs text-[var(--ink-secondary)] sm:px-6"
      >
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3">
          <p className="max-w-3xl">
            <strong className="font-semibold text-[var(--ink-primary)]">Informational Aid Only:</strong>{" "}
            Not a substitute for a qualified lawyer. Verify all deadlines and translations against the original text.
          </p>
          <p className="font-medium text-[var(--ink-primary)]">
            NALSA Free Legal Aid Helpline:{" "}
            <a
              href="https://nalsa.gov.in"
              target="_blank"
              rel="noreferrer"
              className="font-mono font-semibold text-[var(--accent-navy)] underline"
            >
              15100
            </a>
          </p>
        </div>
      </footer>
    );
  }

  return (
    <footer
      aria-label="Legal Assistance Disclaimer and Official Portals"
      className="border-t border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--ink-secondary)]"
    >
      <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6">
        <div className="grid gap-8 lg:grid-cols-12">
          <div className="lg:col-span-4 space-y-3">
            <div className="flex items-center gap-2.5 text-[var(--ink-primary)]">
              <NyayaSealIcon className="h-5 w-5 text-[var(--accent-navy)]" />
              <span className="font-editorial text-lg font-semibold">NyayaSetu</span>
            </div>
            <p className="text-xs leading-relaxed text-[var(--ink-secondary)]">
              Vernacular Legal Aid &amp; Judgment Simplifier. Built to help Indian citizens read
              orders, verify deadlines, check NALSA eligibility, and prepare preliminary drafts.
            </p>
            <div className="inline-flex items-center gap-2 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs">
              <span className="font-semibold text-[var(--ink-primary)]">NALSA Helpline:</span>
              <span className="font-mono font-semibold text-[var(--accent-terracotta)]">15100</span>
              <a
                href="https://nalsa.gov.in"
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 font-medium text-[var(--accent-navy)] underline"
              >
                nalsa.gov.in <ExternalLinkIcon />
              </a>
            </div>
          </div>

          <div className="lg:col-span-5 space-y-2">
            <h2 className="font-sans text-xs font-bold uppercase tracking-wider text-[var(--ink-primary)]">
              Mandatory Safeguards &amp; Limitations
            </h2>
            <ol className="space-y-1 text-xs leading-relaxed">
              {DISCLAIMERS.map((line, i) => (
                <li key={i} className="flex gap-2">
                  <span className="font-mono text-[11px] font-semibold text-[var(--ink-muted)]">
                    0{i + 1}
                  </span>
                  <span>{line}</span>
                </li>
              ))}
            </ol>
          </div>

          <div className="lg:col-span-3 space-y-2">
            <h2 className="font-sans text-xs font-bold uppercase tracking-wider text-[var(--ink-primary)]">
              Workspace &amp; Official Links
            </h2>
            <ul className="space-y-1.5 text-xs">
              <li>
                <Link href="/upload" className="text-[var(--accent-navy)] hover:underline">
                  Upload &amp; Document Library
                </Link>
              </li>
              <li>
                <Link href="/legal-aid" className="text-[var(--accent-navy)] hover:underline">
                  NALSA / SLSA Eligibility Rules
                </Link>
              </li>
              <li>
                <a
                  href="https://www.indiacode.nic.in"
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-[var(--ink-secondary)] hover:text-[var(--accent-navy)] hover:underline"
                >
                  India Code <ExternalLinkIcon />
                </a>
              </li>
              <li>
                <a
                  href="https://e-jagriti.gov.in"
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-[var(--ink-secondary)] hover:text-[var(--accent-navy)] hover:underline"
                >
                  e-Jagriti Consumer Portal <ExternalLinkIcon />
                </a>
              </li>
            </ul>
          </div>
        </div>
      </div>
    </footer>
  );
}
