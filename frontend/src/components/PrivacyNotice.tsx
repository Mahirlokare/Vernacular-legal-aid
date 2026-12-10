"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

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
    <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm text-slate-700">
      <h3 className="font-semibold text-slate-900">Privacy &amp; Document Security</h3>
      <p className="mt-1">
        {disclosure?.disclosure_message ||
          "Uploaded PDFs are isolated to your private session, never logged in plain text, and can be permanently deleted at any time from the Upload screen."}
      </p>
    </div>
  );
}
