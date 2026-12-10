"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { isSupabaseConfigured, SUPABASE_URL } from "@/lib/supabase";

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
    <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm text-slate-700 space-y-1.5">
      <h3 className="font-semibold text-slate-900">Privacy &amp; Document Security</h3>
      <p>
        {disclosure?.disclosure_message ||
          "Uploaded PDFs are isolated to your private session, never logged in plain text, and can be permanently deleted at any time from the Upload screen."}
      </p>
      {isSupabaseConfigured && (
        <p className="text-xs text-emerald-800">
          Cloud Reference &amp; RLS Backend Connected:{" "}
          <span className="font-mono">{SUPABASE_URL}</span> (Row-Level Security enabled).
        </p>
      )}
    </div>
  );
}
