import { createClient } from "https://esm.sh/@supabase/supabase-js@2.49.1";

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};

const REQUIRED_FIELDS = [
  "commission_level",
  "district_or_state_name",
  "complainant_name",
  "complainant_address",
  "opposite_party_name",
  "opposite_party_address",
  "product_or_service",
  "purchase_date",
  "amount_paid_inr",
  "grievance_summary",
  "cause_of_action_date",
  "requested_remedy",
];

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") {
    return new Response("ok", { headers: corsHeaders });
  }

  try {
    const authHeader = req.headers.get("Authorization");
    if (!authHeader) {
      return new Response(JSON.stringify({ detail: "Authorization header required." }), {
        status: 401,
        headers: { ...corsHeaders, "Content-Type": "application/json" },
      });
    }

    const supabaseUrl = Deno.env.get("SUPABASE_URL")!;
    const supabaseAnonKey = Deno.env.get("SUPABASE_ANON_KEY")!;
    const sb = createClient(supabaseUrl, supabaseAnonKey, {
      global: { headers: { Authorization: authHeader } },
    });

    const { data: userData, error: userErr } = await sb.auth.getUser();
    if (userErr || !userData?.user) {
      return new Response(JSON.stringify({ detail: "Invalid or expired user token." }), {
        status: 401,
        headers: { ...corsHeaders, "Content-Type": "application/json" },
      });
    }

    const body = await req.json();
    if (body.confirmed_by_user !== true) {
      return new Response(
        JSON.stringify({ detail: "User confirmation (confirmed_by_user=true) is required." }),
        { status: 400, headers: { ...corsHeaders, "Content-Type": "application/json" } }
      );
    }

    const confirmed: Record<string, string> = {};
    for (const [k, v] of Object.entries(body.confirmed_fields || {})) {
      if (String(v || "").trim()) confirmed[k] = String(v).trim();
    }

    const missing = REQUIRED_FIELDS.filter((f) => !confirmed[f]);
    const val = (k: string, label: string) => confirmed[k] || `[MISSING: ${label}]`;
    const draftId = `draft_${crypto.randomUUID().replaceAll("-", "").slice(0, 12)}`;
    const title = "Consumer Complaint Draft (Section 35, Consumer Protection Act, 2019)";

    const draftText = [
      "PRELIMINARY DRAFT — FOR INFORMATIONAL USE ONLY. NOT LEGALLY REVIEWED OR FILED.",
      "",
      `BEFORE THE ${(confirmed.commission_level || "DISTRICT").toUpperCase()} CONSUMER DISPUTES REDRESSAL COMMISSION, ${val("district_or_state_name", "District/State Name")}`,
      `Complainant: ${val("complainant_name", "Complainant Name")} (${val("complainant_address", "Address")})`,
      `Opposite Party: ${val("opposite_party_name", "Opposite Party")} (${val("opposite_party_address", "Address")})`,
      "",
      `1. Product/Service: ${val("product_or_service", "Product/Service")} purchased on ${val("purchase_date", "Purchase Date")} for Rs. ${val("amount_paid_inr", "Amount")}/-.`,
      `2. Grievance: ${val("grievance_summary", "Defect/Deficiency Summary")}`,
      `3. Cause of Action Date: ${val("cause_of_action_date", "Cause of Action Date")}`,
      `4. Relief Claimed: ${val("requested_remedy", "Requested Remedy")}`,
      "",
      "Review with a qualified advocate or DLSA (NALSA Helpline: 15100) before filing on https://e-jagriti.gov.in.",
    ].join("\n");

    const { error: insertErr } = await sb.from("complaint_drafts").insert({
      draft_id: draftId,
      owner_id: userData.user.id,
      document_id: body.document_id || null,
      template_id: "consumer_dispute_cpa2019_s35",
      title,
      draft_text: draftText,
      confirmed_fields: confirmed,
      missing_fields: missing,
      is_preliminary: true,
    });

    if (insertErr) {
      return new Response(JSON.stringify({ detail: insertErr.message }), {
        status: 500,
        headers: { ...corsHeaders, "Content-Type": "application/json" },
      });
    }

    return new Response(
      JSON.stringify({
        draft_id: draftId,
        owner_id: userData.user.id,
        title,
        draft_text: draftText,
        confirmed_fields: confirmed,
        missing_fields: missing,
        is_preliminary: true,
        legally_reviewed: false,
        filed: false,
        official_portal: "https://e-jagriti.gov.in",
      }),
      { status: 201, headers: { ...corsHeaders, "Content-Type": "application/json" } }
    );
  } catch (err) {
    return new Response(JSON.stringify({ detail: String(err) }), {
      status: 400,
      headers: { ...corsHeaders, "Content-Type": "application/json" },
    });
  }
});
