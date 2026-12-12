import { createClient } from "https://esm.sh/@supabase/supabase-js@2.49.1";

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};

interface LegalAidRequest {
  state_or_ut?: string;
  court_forum?: string;
  eligibility_category?: string;
  annual_income_inr?: number | null;
  special_status?: string | null;
  language?: string;
}

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") {
    return new Response("ok", { headers: corsHeaders });
  }

  try {
    const body: LegalAidRequest = await req.json();
    const stateInput = (body.state_or_ut || "").trim();
    if (stateInput.length < 2) {
      return new Response(JSON.stringify({ detail: "state_or_ut is required." }), {
        status: 400,
        headers: { ...corsHeaders, "Content-Type": "application/json" },
      });
    }

    const supabaseUrl = Deno.env.get("SUPABASE_URL")!;
    const supabaseAnonKey = Deno.env.get("SUPABASE_ANON_KEY")!;
    const sb = createClient(supabaseUrl, supabaseAnonKey);

    const { data, error } = await sb
      .from("nalsa_rules")
      .select("rules_json")
      .eq("rule_key", "nalsa_default")
      .single();

    if (error || !data?.rules_json) {
      return new Response(JSON.stringify({ detail: "NALSA ruleset unavailable." }), {
        status: 500,
        headers: { ...corsHeaders, "Content-Type": "application/json" },
      });
    }

    const rules = data.rules_json as Record<string, unknown>;
    const exemptions = (rules.categorical_exemptions || []) as Array<Record<string, unknown>>;
    const categoriesMap = new Map(exemptions.map((c) => [String(c.code), c]));
    const stateCeilings = (rules.state_income_ceilings_inr || {}) as Record<string, Record<string, unknown>>;

    const matchedStateKey = Object.keys(stateCeilings).find(
      (k) => k.toLowerCase() === stateInput.toLowerCase()
    );

    const courtForum = body.court_forum || "high_court_or_district";
    const catCode = (body.eligibility_category || "none").trim().toLowerCase();
    const sources = [...((rules.official_sources || []) as string[])];

    let authority = `${stateInput} State Legal Services Authority (SLSA) / District Legal Services Authority (DLSA)`;
    if (courtForum === "supreme_court") {
      authority = String(rules.supreme_court_authority || "Supreme Court Legal Services Committee (SCLSC)");
    } else if (matchedStateKey) {
      const st = stateCeilings[matchedStateKey];
      authority = String(st.authority);
      if (st.source_url && !sources.includes(String(st.source_url))) {
        sources.unshift(String(st.source_url));
      }
    }

    const disclaimer =
      body.language && body.language !== "en"
        ? "Preliminary informational check only under Section 12 & 13(1) of the Legal Services Authorities Act, 1987. Cloud Edge Function output is in English; connect the FastAPI backend for regional translations. Official eligibility is decided solely by the concerned DLSA / SLSA / SCLSC."
        : "Preliminary informational check only under Section 12 & 13(1) of the Legal Services Authorities Act, 1987. Official eligibility is decided solely by the concerned DLSA / SLSA / SCLSC.";

    if (catCode !== "none") {
      const cat = categoriesMap.get(catCode);
      if (!cat) {
        return new Response(
          JSON.stringify({
            outcome: "more_information_required",
            authority_name: authority,
            applicable_rule: "Legal Services Authorities Act, 1987 — Section 12",
            satisfied_criteria: [],
            missing_or_uncertain_criteria: [`Unrecognized eligibility category '${body.eligibility_category}'.`],
            plain_language_explanation: "Please choose a verified Section 12 category or call NALSA Helpline 15100.",
            required_documents: rules.general_income_required_documents || [],
            official_sources: sources,
            helpline: "15100",
            disclaimer,
          }),
          { status: 200, headers: { ...corsHeaders, "Content-Type": "application/json" } }
        );
      }

      return new Response(
        JSON.stringify({
          outcome: "appears_to_meet_criteria",
          authority_name: authority,
          applicable_rule: `Legal Services Authorities Act, 1987 — ${cat.section}`,
          satisfied_criteria: [`${cat.section}: ${cat.label} (income-exempt category)`],
          missing_or_uncertain_criteria: [
            "Prima facie case assessment by the concerned Legal Services Authority (Section 13(1)).",
          ],
          plain_language_explanation:
            `Based on the entered category (${cat.label}), the applicant appears to meet the categorical ` +
            `eligibility criteria under ${cat.section} of the Legal Services Authorities Act, 1987, without an income ceiling. ` +
            `Note: ${rules.prima_facie_requirement}`,
          required_documents: cat.required_documents || [],
          official_sources: sources,
          helpline: "15100",
          disclaimer,
        }),
        { status: 200, headers: { ...corsHeaders, "Content-Type": "application/json" } }
      );
    }

    if (body.annual_income_inr === null || body.annual_income_inr === undefined) {
      return new Response(
        JSON.stringify({
          outcome: "more_information_required",
          authority_name: authority,
          applicable_rule: "Legal Services Authorities Act, 1987 — Section 12(h)",
          satisfied_criteria: [],
          missing_or_uncertain_criteria: ["Annual income (in INR) is required for general Section 12(h) assessment."],
          plain_language_explanation:
            "No income-exempt Section 12 category was selected, and annual income was not provided.",
          required_documents: rules.general_income_required_documents || [],
          official_sources: sources,
          helpline: "15100",
          disclaimer,
        }),
        { status: 200, headers: { ...corsHeaders, "Content-Type": "application/json" } }
      );
    }

    let threshold: number | null = null;
    let ruleName = "Legal Services Authorities Act, 1987 — Section 12(h)";

    if (courtForum === "supreme_court") {
      threshold = Number(rules.supreme_court_ceiling_inr);
      ruleName = "Section 12(h) — Supreme Court (SCLSC Central Ceiling)";
    } else if (matchedStateKey) {
      const stateCfg = stateCeilings[matchedStateKey];
      const specialMap = (stateCfg.special_categories || {}) as Record<string, number>;
      const specialKey = (body.special_status || "").trim().toLowerCase();
      if (specialKey && specialMap[specialKey] !== undefined) {
        threshold = Number(specialMap[specialKey]);
        ruleName = `Section 12(h) — ${matchedStateKey} (${specialKey} threshold)`;
      } else {
        threshold = Number(stateCfg.general_ceiling_inr);
        ruleName = `Section 12(h) — ${matchedStateKey} SLSA Ceiling`;
      }
    } else {
      return new Response(
        JSON.stringify({
          outcome: "more_information_required",
          authority_name: authority,
          applicable_rule: "Legal Services Authorities Act, 1987 — Section 12(h) (State threshold unverified)",
          satisfied_criteria: [],
          missing_or_uncertain_criteria: [
            `Verified Section 12(h) annual income ceiling for ${stateInput} is required before making a preliminary determination.`,
          ],
          plain_language_explanation:
            `Verified state-specific Section 12(h) income ceiling data for '${stateInput}' is not loaded in this ruleset. Please verify with your SLSA or NALSA Helpline 15100.`,
          required_documents: rules.general_income_required_documents || [],
          official_sources: sources,
          helpline: "15100",
          disclaimer,
        }),
        { status: 200, headers: { ...corsHeaders, "Content-Type": "application/json" } }
      );
    }

    const income = Number(body.annual_income_inr);
    if (income <= threshold) {
      return new Response(
        JSON.stringify({
          outcome: "appears_to_meet_criteria",
          authority_name: authority,
          applicable_rule: ruleName,
          satisfied_criteria: [`Annual income Rs. ${income.toLocaleString("en-IN")} <= Rs. ${threshold.toLocaleString("en-IN")} ceiling`],
          missing_or_uncertain_criteria: [
            "Income affidavit / certificate verification and Section 13(1) prima facie case review.",
          ],
          plain_language_explanation:
            `Your stated annual income (Rs. ${income.toLocaleString("en-IN")}) is within the verified ceiling of Rs. ${threshold.toLocaleString("en-IN")} for ${authority}.`,
          required_documents: rules.general_income_required_documents || [],
          official_sources: sources,
          helpline: "15100",
          disclaimer,
        }),
        { status: 200, headers: { ...corsHeaders, "Content-Type": "application/json" } }
      );
    }

    return new Response(
      JSON.stringify({
        outcome: "does_not_appear_to_meet_criteria",
        authority_name: authority,
        applicable_rule: ruleName,
        satisfied_criteria: [],
        missing_or_uncertain_criteria: [
          `Stated income Rs. ${income.toLocaleString("en-IN")} exceeds the Rs. ${threshold.toLocaleString("en-IN")} ceiling.`,
        ],
        plain_language_explanation:
          `Your stated annual income (Rs. ${income.toLocaleString("en-IN")}) exceeds the verified general ceiling of Rs. ${threshold.toLocaleString("en-IN")} for ${authority}.`,
        required_documents: rules.general_income_required_documents || [],
        official_sources: sources,
        helpline: "15100",
        disclaimer,
      }),
      { status: 200, headers: { ...corsHeaders, "Content-Type": "application/json" } }
    );
  } catch (err) {
    return new Response(JSON.stringify({ detail: String(err) }), {
      status: 400,
      headers: { ...corsHeaders, "Content-Type": "application/json" },
    });
  }
});
