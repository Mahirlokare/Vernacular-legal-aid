export function DisclaimerBanner() {
  return (
    <aside
      aria-label="Legal Assistance Disclaimer"
      className="mt-10 border-t border-amber-200 bg-amber-50/90 px-4 py-5 text-xs text-amber-950 sm:px-6"
    >
      <div className="mx-auto max-w-7xl space-y-2">
        <p className="font-bold uppercase tracking-wide text-amber-900">
          Important Legal &amp; AI Assistance Notice
        </p>
        <ul className="grid gap-1 sm:grid-cols-2 lg:grid-cols-3">
          <li>1. Provides general informational assistance only.</li>
          <li>2. AI simplifications &amp; translations may contain errors.</li>
          <li>3. Not a substitute for a qualified lawyer or legal advice.</li>
          <li>4. Deadlines and procedural rules must be independently verified.</li>
          <li>5. Seek qualified professional help for urgent or high-stakes matters.</li>
        </ul>
        <p className="pt-1 text-amber-900">
          Free Legal Aid Referral:{" "}
          <a
            href="https://nalsa.gov.in"
            target="_blank"
            rel="noreferrer"
            className="font-semibold underline"
          >
            National Legal Services Authority (NALSA)
          </a>{" "}
          — Toll-Free Helpline: <strong>15100</strong>.
        </p>
      </div>
    </aside>
  );
}
