"""Generate supabase/seed.sql from verified India Code & NALSA JSON files."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def esc(val: str) -> str:
    return str(val).replace("'", "''")


def main() -> None:
    ic = json.loads((ROOT / "data" / "external_sources" / "india_code_provisions.json").read_text(encoding="utf-8"))
    nalsa = json.loads((ROOT / "data" / "external_sources" / "nalsa_eligibility_rules.json").read_text(encoding="utf-8"))

    lines = ["-- Idempotent seed for verified India Code provisions and NALSA/SLSA rules", ""]
    for item in ic:
        lines.append(
            "insert into public.external_legal_sources "
            "(provision_id, act_name, section_number, section_title, section_text, amendment_info, effective_date, source_url, verification_status) "
            f"values ('{esc(item['provision_id'])}', '{esc(item['act_name'])}', '{esc(item['section_number'])}', "
            f"'{esc(item['section_title'])}', '{esc(item['section_text'])}', '{esc(item.get('amendment_info', ''))}', "
            f"'{esc(item.get('effective_date', ''))}', '{esc(item['source_url'])}', "
            f"'{esc(item.get('verification_status', 'verified_official_reference'))}') "
            "on conflict (provision_id) do update set "
            "act_name = excluded.act_name, section_number = excluded.section_number, "
            "section_title = excluded.section_title, section_text = excluded.section_text, "
            "amendment_info = excluded.amendment_info, effective_date = excluded.effective_date, "
            "source_url = excluded.source_url, verification_status = excluded.verification_status;"
        )

    nalsa_json = esc(json.dumps(nalsa, ensure_ascii=False))
    lines.append("")
    lines.append(
        "insert into public.nalsa_rules (rule_key, rules_json) "
        f"values ('nalsa_default', '{nalsa_json}'::jsonb) "
        "on conflict (rule_key) do update set "
        "rules_json = excluded.rules_json, updated_at = now();"
    )

    out_path = ROOT / "supabase" / "seed.sql"
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Generated {out_path}")


if __name__ == "__main__":
    main()
