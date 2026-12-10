import { createClient } from "https://esm.sh/@supabase/supabase-js@2.49.1";

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, GET, OPTIONS",
};

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") {
    return new Response("ok", { headers: corsHeaders });
  }

  try {
    let query = "";
    if (req.method === "GET") {
      const url = new URL(req.url);
      query = (url.searchParams.get("q") || "").trim();
    } else {
      const body = await req.json();
      query = String(body.query || "").trim();
    }

    const supabaseUrl = Deno.env.get("SUPABASE_URL")!;
    const supabaseAnonKey = Deno.env.get("SUPABASE_ANON_KEY")!;
    const sb = createClient(supabaseUrl, supabaseAnonKey);

    let builder = sb
      .from("external_legal_sources")
      .select("provision_id, act_name, section_number, section_title, section_text, amendment_info, effective_date, source_url, verification_status, last_verified_date");

    if (query) {
      builder = builder.textSearch("tsv", query, { type: "websearch", config: "english" });
    }

    const { data, error } = await builder.limit(10);
    if (error) {
      return new Response(JSON.stringify({ detail: error.message }), {
        status: 500,
        headers: { ...corsHeaders, "Content-Type": "application/json" },
      });
    }

    return new Response(JSON.stringify({ query, results: data || [] }), {
      status: 200,
      headers: { ...corsHeaders, "Content-Type": "application/json" },
    });
  } catch (err) {
    return new Response(JSON.stringify({ detail: String(err) }), {
      status: 400,
      headers: { ...corsHeaders, "Content-Type": "application/json" },
    });
  }
});
