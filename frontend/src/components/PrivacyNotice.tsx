"use client";

import { useEffect, useState } from "react";
import { api, isBackendReachable } from "@/lib/api";
import { isSupabaseConfigured, SUPABASE_URL } from "@/lib/supabase";
import { ShieldIcon } from "./Icons";

export function PrivacyNotice() {
  const [disclosure, setDisclosure] = useState<{
    retention_hours?: number;
    disclosure_message?: string;
  } | null>(null);
  const [browserOnly, setBrowserOnly] = useState(false);

  useEffect(() => {
    let active = true;
    isBackendReachable().then(async (reachable) => {
      if (!active) return;
      if (!reachable) {
        setBrowserOnly(true);
        return;
      }
      try {
        const result = await api.getPrivacyDisclosure();
        if (active) setDisclosure(result);
      } catch {
        if (active) setDisclosure(null);
      }
    });
    return () => {
      active = false;
    };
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
            {browserOnly
              ? "Browser-only mode is active because the processing backend is unavailable. Extracted document text and browser-only drafts are stored in this browser, not in a signed server session. They expire after 24 hours and are purged when their corresponding browser workspace data is next opened; you can also delete them from the document library. This mode has simpler extraction and does not provide the backend's full citation and legal-fact verification."
              : disclosure?.disclosure_message ||
                "Connect the processing backend to view its session, retention and external-provider privacy details before uploading a document."}
          </p>
          {isSupabaseConfigured && (
            <p className="text-xs leading-relaxed">
              Supabase is configured for external legal-reference lookup, not FastAPI document storage.
              Search queries may be sent to its reference-search function. If the FastAPI backend is
              unreachable, legal-aid form fields (including state, category and stated annual income)
              may be sent to its eligibility function. Service URL:{" "}
              <span className="font-mono">{SUPABASE_URL}</span>
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
