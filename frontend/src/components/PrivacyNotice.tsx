"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { isSupabaseConfigured, SUPABASE_URL } from "@/lib/supabase";
import { ShieldIcon } from "./Icons";

export function PrivacyNotice() {
  const [disclosure, setDisclosure] = useState<{
    retention_hours?: number;
    disclosure_message?: string;
  } | null>(null);

  useEffect(() => {
    api
      .getPrivacyDisclosure()
      .then((d) => setDisclosure(d))
      .catch(() => setDisclosure(null));
  }, []);

  return (
    <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 text-sm text-[var(--ink-secondary)]">
      <div className="flex items-start gap-3">
        <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-[var(--border-subtle)] bg-[var(--bg-muted)] text-[var(--accent-navy)]">
          <ShieldIcon className="h-4 w-4" />
        </div>
        <div className="space-y-1.5">
          <h3 className="font-sans text-sm font-semibold text-[var(--ink-primary)]">
            Privacy, Session Isolation &amp; Data Deletion
          </h3>
          <p className="text-xs leading-relaxed">
            {disclosure?.disclosure_message ||
              "Uploaded PDFs are isolated to your signed private session, excluded from plaintext server logs, and can be permanently purged at any time from your document library."}
          </p>
          {isSupabaseConfigured && (
            <p className="inline-flex flex-wrap items-center gap-1.5 rounded bg-[var(--status-verified-soft)] px-2 py-0.5 text-[11px] font-medium text-[var(--status-verified)]">
              <span>Supabase Cloud RLS &amp; Verified Reference Store Active:</span>
              <span className="font-mono">{SUPABASE_URL}</span>
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
