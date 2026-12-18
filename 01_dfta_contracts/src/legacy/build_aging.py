"""Build normalized NYC Aging tables from the supplied PDFs and reviewed extraction.

Run with Python 3 and pypdf. Inputs stay in place. Every source hash and key PDF
field is rechecked. Reviewed geometric OAC cell extraction is reused because
plain PDF text does not reliably distinguish a blank cell from a zero.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from pypdf import PdfReader
import pdfplumber
from schema_aging import make_schema


DEFAULT_ROOT = next((parent for parent in Path(__file__).resolve().parents
                     if (parent / "sources/aging-20261020/Department of Aging").is_dir()), Path.cwd())
BOROUGHS = {"Manhattan": (1, 12), "Bronx": (2, 12), "Brooklyn": (3, 18), "Queens": (4, 14), "Staten Island": (5, 3)}
BOROUGH_ALIASES = {"BK": "Brooklyn", "BX": "Bronx", "MN": "Manhattan"}
AS_OF = "2026-11-05"


def clean(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def fold(value):
    return re.sub(r"[^A-Z0-9]", "", clean(value).upper())


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def integer(value):
    return int(str(value).replace(",", "").replace("$", "").split(".")[0])


def numeric_date(value):
    return datetime.strptime(value, "%m/%d/%Y").date().isoformat()


def word_date(value):
    return datetime.strptime(value, "%B %d, %Y").date().isoformat()


def save_csv(path, records):
    fields = list(dict.fromkeys(key for record in records for key in record))
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)
    return {"row_count": len(records), "fields": fields}


def oac_districts(raw):
    current = None
    result = set()
    for match in re.finditer(r"(Manhattan|Brooklyn|Bronx|Queens|Staten Island|BK|BX|MN)?\s*CD\s*(\d+)", clean(raw)):
        if match[1]:
            current = BOROUGH_ALIASES.get(match[1], match[1])
        assert current is not None, raw
        district = int(match[2])
        assert 1 <= district <= BOROUGHS[current][1], raw
        result.add((current, district))
    assert result, raw
    return sorted(result, key=lambda value: (BOROUGHS[value[0]][0], value[1]))


def build(root, output, cache_dir=None, audit_dir=None):
    source_dir = root / "sources/aging-20261020/Department of Aging"
    reviewed = root / "tmp/contract-findings-20261029"
    inventory_file = cache_dir / "contract_inventory.json" if cache_dir else root / "tmp/data-review-20261028/contract_inventory.json"
    oac_file = cache_dir / "oac_transportation.json" if cache_dir else reviewed / "oac_transportation.json"
    transport_file = cache_dir / "transport_contracts.json" if cache_dir else reviewed / "transport_contracts.json"
    inventory = json.loads(inventory_file.read_text(encoding="utf-8"))
    oacs = {record["source_file"]: record for record in json.loads(oac_file.read_text(encoding="utf-8"))}
    transports = {record["source_file"]: record for record in json.loads(transport_file.read_text(encoding="utf-8"))}
    selected = [record for record in inventory if not record["family"].startswith("RFP")]
    assert len(selected) == 125 and len(oacs) == 108 and len(transports) == 17

    master, budgets, plans, areas, evidence, issues = [], [], [], [], [], []
    provider_groups = defaultdict(list)
    source_checks = []

    for entry in selected:
        filename = entry["relative_filename"]
        pdf_path = source_dir / filename
        digest = sha256(pdf_path)
        assert digest == entry["sha256"], f"Source has changed: {filename}"
        contract_id = "AGING_C_" + digest[:16]
        reader = PdfReader(pdf_path)
        pages = {}

        def page(number):
            if number not in pages:
                pages[number] = clean(reader.pages[number - 1].extract_text())
            return pages[number]

        def record_evidence(field, value, number, excerpt, method="original_pdf_key_page_checked"):
            evidence.append({"evidence_id": f"{contract_id}_E{len(evidence) + 1:04d}", "contract_id": contract_id,
                             "field_name": field, "extracted_value": value, "source_file": filename,
                             "source_sha256": digest, "pdf_page": number, "source_excerpt": clean(excerpt),
                             "verification_method": method})

        def issue(code, severity, detail, fields, number):
            issues.append({"issue_id": f"{contract_id}_{code}", "contract_id": contract_id, "issue_code": code,
                           "severity": severity, "affected_fields": fields, "description": detail,
                           "source_file": filename, "pdf_page": number})

        is_oac = filename in oacs
        reviewed_record = oacs[filename] if is_oac else transports[filename]
        program_id = reviewed_record["dfta_id"] if is_oac else reviewed_record["program_id"]
        meta_page = reviewed_record["appendix_metadata_page"] if is_oac else reviewed_record["area_source_page"]
        plan_page = reviewed_record["transportation_table_page"] if is_oac else reviewed_record["plan_source_page"]
        if is_oac:
            with pdfplumber.open(pdf_path) as geometric_pdf:
                for key_page in set([meta_page, plan_page]):
                    pages[key_page] = clean(geometric_pdf.pages[key_page - 1].extract_text(layout=True))
        provider_raw = reviewed_record["provider_appendix"] if is_oac else reviewed_record["provider"]
        provider_normalized = re.sub(r"[^A-Z0-9 ]", "", clean(provider_raw).upper())
        provider_normalized = clean(provider_normalized)
        # Punctuation removal alone can leave MID- BRONX and MID BRONX alike.
        provider_id = "AGING_P_" + hashlib.sha256(provider_normalized.encode()).hexdigest()[:16]
        provider_groups[provider_id].append((provider_raw, provider_normalized, contract_id))
        area_raw = reviewed_record["community_districts_appendix_raw"] if is_oac else reviewed_record["service_area_raw"]
        party_page = 2
        assert "CITYOFNEWYORK" in fold(page(party_page)), filename
        assert fold(provider_raw) in fold(page(meta_page)) or fold(provider_raw) in fold(page(party_page)), (filename, provider_raw)
        assert fold(area_raw) in fold(page(meta_page)), (filename, area_raw)
        record_evidence("provider_name_raw", provider_raw, meta_page if fold(provider_raw) in fold(page(meta_page)) else 2, provider_raw)
        record_evidence("service_area_raw", area_raw, meta_page, area_raw)

        body_start = body_end = appendix_start = appendix_end = None
        renewal_start = renewal_end = None
        budget_lower = None
        budget_conflict = False
        term_conflict = False
        plan_status = "dedicated_transportation_plan"

        if is_oac:
            family = reviewed_record["program_family"]
            term_match = re.search(r"term of this Agreement begins on (\w+ \d+, \d{4}).+?through (\w+ \d+, \d{4})", page(4), re.I)
            assert term_match, filename
            body_start, body_end = [word_date(value) for value in term_match.groups()]
            appendix_dates = re.findall(r"\d{1,2}/\d{1,2}/\d{4}", reviewed_record["contract_period_raw"])
            assert len(appendix_dates) == 2, filename
            appendix_start, appendix_end = map(numeric_date, appendix_dates)
            term_conflict = (body_start, body_end) != (appendix_start, appendix_end)
            renewal_match = re.search(r"Renewal Period:\s*(\d{1,2}/\d{1,2}/\d{4}).{0,8}?(\d{1,2}/\d{1,2}/\d{4})", page(meta_page))
            if renewal_match:
                renewal_start, renewal_end = map(numeric_date, renewal_match.groups())
            cap_match = re.search(r"not to exceed \$([\d,.]+)", page(5), re.I)
            assert cap_match, filename
            ceiling = integer(cap_match[1])
            fiscal_years = [2022, 2023, 2024, 2025]
            raw_budget = re.search(r"FY22 FY23 FY24 FY25 TOTAL(.+?)(?:Service Summary|$)", page(meta_page))
            assert raw_budget, filename
            budget_numbers = [integer(value) for value in re.findall(r"\$([\d,.]+)", raw_budget[1])]
            assert len(budget_numbers) == 5, (filename, raw_budget[1])
            total = budget_numbers[-1]
            budget_values = budget_numbers[:-1]
            budget_conflict = sum(budget_values) != total or total != ceiling
            if budget_conflict:
                issue("budget_ceiling_conflict", "medium", f"Body payment ceiling {ceiling}; Appendix C printed total {total}; annual amount sum {sum(budget_values)}. All source values retained.", "payment_ceiling_usd|budget_table_total_usd|budget_annual_sum_usd", meta_page)
            term_page = 4
            budget_page = meta_page
            record_evidence("contract_term_body", f"{body_start}/{body_end}", 4, term_match[0])
            record_evidence("contract_term_appendix", f"{appendix_start}/{appendix_end}", meta_page, reviewed_record["contract_period_raw"])
            record_evidence("payment_ceiling_usd", ceiling, 5, cap_match[0])
            record_evidence("annual_budget_usd", "|".join(map(str, budget_values)), meta_page, raw_budget[0])
            if term_conflict:
                issue("term_conflict", "medium", f"Body term {body_start} to {body_end}; Appendix C {appendix_start} to {appendix_end}. Body dates retained with the conflict flag; verify with sponsor.", "contract_start|contract_end|appendix_start|appendix_end", meta_page)
            plan_status = reviewed_record["status"]
            raw_line = reviewed_record["transportation_row_raw"]
            compact_source = fold(page(plan_page))
            compact_line = fold(raw_line)
            assert not compact_line or compact_line in compact_source, (filename, raw_line)
            if plan_status == "no_transportation_row":
                assert not re.search(r"Transportation\d*\s", page(plan_page)), filename
            for fy in fiscal_years:
                raw_value = reviewed_record[f"fy{str(fy)[-2:]}_raw"]
                value = reviewed_record[f"fy{str(fy)[-2:]}_units"]
                cell_status = "reported_positive" if value is not None and value > 0 else "reported_zero" if value == 0 else plan_status
                plans.append({"contract_id": contract_id, "fiscal_year": fy, "service_code": "OAC_TRANSPORTATION_COMBINED",
                              "service_label_raw": "Transportation", "planned_units": value, "raw_cell": raw_value,
                              "value_status": cell_status, "unit_definition": reviewed_record["unit_label"],
                              "service_components": "Escort/Assisted Transportation; Individual Transportation; Group Transportation",
                              "measurement_basis": "contract_plan", "comparable_unit_group": "OAC_TRANSPORTATION_COMBINED",
                              "period_coverage": "partial_fiscal_year" if fy in [2022, 2025] else "full_fiscal_year",
                              "source_file": filename, "pdf_page": plan_page})
            record_evidence("transportation_plan_cells_FY2022_FY2025", "|".join(str(reviewed_record[f"fy{str(fy)[-2:]}_units"]) for fy in fiscal_years), plan_page,
                            raw_line or "No Transportation row in the Appendix C service summary.",
                            "reviewed_geometric_cell_extraction_rechecked_against_original_pdf")
            district_pairs = [(borough, cd, "explicit_appendix_cd") for borough, cd in oac_districts(area_raw)]
        else:
            renewal = "renewal" in reviewed_record["document_family"]
            family = "TRANSPORTATION_RENEWAL" if renewal else "TRANSPORTATION"
            body_start, body_end = reviewed_record["contract_start"], reviewed_record["contract_end"]
            term_page = reviewed_record["term_source_page"]
            if renewal:
                # Some short renewal PDFs store amount cells before their labels.
                # Geometric extraction restores the displayed reading order.
                with pdfplumber.open(pdf_path) as geometric_pdf:
                    pages[plan_page] = clean(geometric_pdf.pages[plan_page - 1].extract_text(layout=True))
                term_match = re.search(r"term of this renewal contract shall be\s*(\d{1,2}/\d{1,2}/\d{4})\s*through\s*(\d{1,2}/\d{1,2}/\d{4})", page(term_page), re.I)
                assert term_match, filename
                original_dates = tuple(numeric_date(value) for value in term_match.groups())
                assert original_dates == (body_start, body_end), filename
                fiscal_years = [2022, 2023]
                budget_match = re.search(r"Contract Amount\s+\$([\d,.]+)\s+\$([\d,.]+)\s+\$([\d,.]+)", page(plan_page))
                assert budget_match, filename
                budget_numbers = [integer(value) for value in budget_match.groups()]
                budget_values, total = budget_numbers[:2], budget_numbers[2]
                lower_match = re.search(r"Contract Total Amount:\s*\$([\d,.]+)", page(plan_page))
                assert lower_match, filename
                budget_lower = integer(lower_match[1])
                budget_conflict = budget_lower != total
                ceiling = None
                unit_match = re.search(r"TRAN\s*-\s*TRANSPORTATION\s+([\d,]+)\s+([\d,]+)", page(plan_page))
                assert unit_match, filename
                old_units = [integer(value) for value in unit_match.groups()]
                labels = [("TRAN_RENEWAL_UNDEFINED", "TRAN - TRANSPORTATION", old_units, reviewed_record["unit_definition"], "reported")]
                record_evidence("annual_TRAN_units_FY2022_FY2023", "|".join(map(str, old_units)), plan_page, unit_match[0])
                record_evidence("lower_labeled_budget_total_usd", budget_lower, plan_page, lower_match[0])
                if budget_conflict:
                    issue("budget_conflict", "medium", f"Upper annual-table total {total} differs from lower Contract Total Amount {budget_lower}. Both source values retained.", "budget_table_total_usd|lower_labeled_budget_total_usd", plan_page)
            else:
                appendix_start, appendix_end = body_start, body_end
                renewal_start, renewal_end = reviewed_record["renewal_period_start_listed"], reviewed_record["renewal_period_end_listed"]
                for value in ["7/1/2023", "6/30/2026", "7/1/2026", "6/30/2029"]:
                    assert value in page(plan_page), filename
                term_match = re.search(r"Contract Period:\s*(\d{1,2}/\d{1,2}/\d{4}).{0,8}?(\d{1,2}/\d{1,2}/\d{4})", page(plan_page))
                assert term_match, filename
                fiscal_years = [2024, 2025, 2026]
                budget_match = re.search(r"Contract Funds(.+?)Service Summary", page(plan_page))
                assert budget_match, filename
                budget_numbers = [integer(value) for value in re.findall(r"\$([\d,.]+)", budget_match[1])]
                assert len(budget_numbers) == 4, filename
                budget_values, total = budget_numbers[:3], budget_numbers[3]
                cap_match = re.search(r"not to exceed \$([\d,.]+)", page(5), re.I)
                assert cap_match, filename
                ceiling = integer(cap_match[1])
                assert ceiling == total, filename
                record_evidence("payment_ceiling_usd", ceiling, 5, cap_match[0])
                labels = []
                for service_code, label, definition in [
                    ("INDIVIDUAL_RIDES", "Individual Rides", "Planned individual one-way trips per client"),
                    ("GROUP_RIDES", "Group Rides", "Planned group rides; at least five clients per group; preserve ride counts separately from passenger counts")]:
                    unit_match = re.search(label + r"\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)", page(plan_page))
                    values = [integer(value) for value in unit_match.groups()] if unit_match else [None] * 4
                    if unit_match:
                        assert sum(values[:3]) == values[3], filename
                        record_evidence(service_code + "_FY2024_FY2026", "|".join(map(str, values[:3])), plan_page, unit_match[0])
                    labels.append((service_code, label, values[:3], definition, "reported" if unit_match else "service_row_not_listed"))
            assert sum(budget_values) == total, filename
            budget_page = plan_page
            record_evidence("annual_budget_usd", "|".join(map(str, budget_values)), budget_page, budget_match[0])
            record_evidence("contract_term", f"{body_start}/{body_end}", term_page,
                            term_match[0], "original_pdf_key_page_checked")
            for code, label, values, definition, status in labels:
                for fy, value in zip(fiscal_years, values):
                    plans.append({"contract_id": contract_id, "fiscal_year": fy, "service_code": code,
                                  "service_label_raw": label, "planned_units": value, "raw_cell": value,
                                  "value_status": "reported_positive" if status == "reported" and value > 0 else status,
                                  "unit_definition": definition, "service_components": label,
                                  "measurement_basis": "contract_plan", "comparable_unit_group": code,
                                  "period_coverage": "full_fiscal_year", "source_file": filename, "pdf_page": plan_page})
            borough = reviewed_record["borough"]
            cds = reviewed_record["community_district_numbers"]
            if cds:
                district_pairs = [(borough, cd, "explicit_contract_cd") for cd in cds]
            elif borough == "Brooklyn":
                district_pairs = [(borough, cd, "boroughwide_clause_expanded_to_cd_membership") for cd in range(1, 19)]
            else:
                assert borough == "Citywide", (filename, borough)
                district_pairs = [("Citywide", None, "citywide_clause_kept_unallocated")]

        for fy, amount in zip(fiscal_years, budget_values):
            fy_start, fy_end = f"{fy - 1}-07-01", f"{fy}-06-30"
            overlap_start, overlap_end = max(body_start, fy_start), min(body_end, fy_end)
            budgets.append({"contract_id": contract_id, "fiscal_year": fy, "budget_usd": amount,
                            "currency": "USD", "measurement_basis": "contract_budget",
                            "period_start": overlap_start, "period_end": overlap_end,
                            "period_coverage": "full_fiscal_year" if (overlap_start, overlap_end) == (fy_start, fy_end) else "partial_fiscal_year",
                            "period_basis": "stated_body_contract_term_and_NYC_July_June_fiscal_year",
                            "term_conflict_flag": term_conflict, "source_file": filename, "pdf_page": budget_page})
        for borough, district, geography_basis in district_pairs:
            areas.append({"contract_id": contract_id, "borough": borough, "borough_code": BOROUGHS[borough][0] if borough in BOROUGHS else None,
                          "community_district": district, "borocd": BOROUGHS[borough][0] * 100 + district if district else None,
                          "geography_basis": geography_basis, "service_area_raw": area_raw,
                          "measure_allocation": "contract_wide_values_not_allocated_to_district",
                          "source_file": filename, "pdf_page": meta_page})
        master.append({"contract_id": contract_id, "provider_id": provider_id, "program_id": program_id,
                       "document_family": family, "provider_name_raw": provider_raw,
                       "provider_name_normalized": provider_normalized,
                       "government_party": "City of New York, acting through its Department for the Aging",
                       "contract_start": body_start, "contract_end": body_end, "term_source_page": term_page,
                       "appendix_start": appendix_start, "appendix_end": appendix_end, "term_conflict_flag": term_conflict,
                       "listed_renewal_start": renewal_start, "listed_renewal_end": renewal_end,
                       "renewal_execution_status": "not_established_from_supplied_original_contract",
                       "current_service_status": "historical_term_current_operations_unverified",
                       "payment_ceiling_usd": ceiling, "budget_table_total_usd": total,
                       "budget_annual_sum_usd": sum(budget_values),
                       "lower_labeled_budget_total_usd": budget_lower, "budget_conflict_flag": budget_conflict,
                       "budget_scope": "whole_agreement_all_services", "currency": "USD",
                       "service_area_raw": area_raw, "service_area_page": meta_page,
                       "transportation_plan_status": plan_status,
                       "service_scope": "older_adult_center_or_network_services" if is_oac else "dedicated_older_adult_transportation",
                       "observed_actual_trips": None, "observed_wav_fleet_count": None,
                       "actual_operating_data_status": "not_available_in_extracted_contract_fields",
                       "dollaride_named_contract_party": False,
                       "source_file": filename, "source_relative_path": str(pdf_path.relative_to(root)).replace("\\", "/"),
                       "source_sha256": digest, "pdf_page_count": len(reader.pages),
                       "verification_scope": "source_hash_and_key_pages_checked_supported_fields_only",
                       "dataset_as_of": AS_OF})
        source_checks.append({"contract_id": contract_id, "source_file": filename, "sha256_matched": True,
                              "original_pdf_pages_checked": sorted(pages), "page_count": len(reader.pages)})

    providers = []
    for provider_id, records in sorted(provider_groups.items()):
        providers.append({"provider_id": provider_id, "provider_name_normalized": records[0][1],
                          "provider_names_raw": " | ".join(sorted(set(record[0] for record in records))),
                          "contract_document_count": len(records),
                          "entity_resolution_basis": "exact_name_after_case_punctuation_whitespace_normalization_only",
                          "legal_entity_verification": "not_independently_verified_name_variants_may_remain"})

    contract_ids = {row["contract_id"] for row in master}
    assert len(contract_ids) == len(master) == 125
    assert len({row["source_sha256"] for row in master}) == 125
    for records, keys in [(budgets, ["contract_id", "fiscal_year"]), (plans, ["contract_id", "fiscal_year", "service_code"]),
                          (areas, ["contract_id", "borough", "community_district"])]:
        assert len(records) == len({tuple(row[key] for key in keys) for row in records})
        assert all(row["contract_id"] in contract_ids for row in records)
    assert all(row["budget_usd"] >= 0 for row in budgets)
    assert all(row["planned_units"] is None or row["planned_units"] >= 0 for row in plans)
    expected_cds = {code * 100 + cd for code, maximum in BOROUGHS.values() for cd in range(1, maximum + 1)}
    assert {row["borocd"] for row in areas if row["borocd"]} == expected_cds
    assert len(expected_cds) == 59
    assert sum(row["planned_units"] or 0 for row in plans if row["service_code"] == "INDIVIDUAL_RIDES" and row["fiscal_year"] == 2024) == 72201
    assert sum(row["planned_units"] or 0 for row in plans if row["service_code"] == "GROUP_RIDES" and row["fiscal_year"] == 2024) == 17546
    assert sum(row["budget_usd"] for row in budgets if row["fiscal_year"] == 2026) == 4745143

    output.mkdir(parents=True, exist_ok=True)
    tables = {"aging_contracts": master, "aging_providers": providers, "aging_service_area_bridge": areas,
              "aging_annual_budgets": budgets, "aging_transportation_plans": plans,
              "aging_evidence": evidence, "aging_quality_issues": issues}
    summaries = {name: save_csv(output / (name + ".csv"), records) for name, records in tables.items()}
    validation = {"dataset_as_of": AS_OF, "source_pdf_count": 125, "source_hashes_matched": 125,
                  "table_profiles": summaries, "document_family_counts": dict(Counter(row["document_family"] for row in master)),
                  "oac_transportation_status_counts": dict(Counter(row["transportation_plan_status"] for row in master if row["document_family"] in ["OAC", "OACN"])),
                  "checks": {"unique_contract_ids": True, "unique_source_hashes": True, "foreign_keys_valid": True,
                             "annual_fact_grains_unique": True, "nonnegative_numeric_measures": True,
                             "all_59_valid_BoroCD_codes_covered": True, "dedicated_FY2024_individual_plan_total": 72201,
                             "dedicated_FY2024_listed_group_plan_total": 17546, "dedicated_FY2026_annual_budget_total_usd": 4745143},
                  "issues": issues, "source_checks": source_checks,
                  "extraction_dependencies": [{"path": str(path.relative_to(root) if path.is_relative_to(root) else path).replace("\\", "/"), "sha256": sha256(path)} for path in [inventory_file, oac_file, transport_file]],
                  "limitations": ["The 125 rows count contract documents. Repeated DFTA IDs across years stay distinct.",
                                  "Budgets are whole-agreement planned amounts. OAC budgets include multiple service categories.",
                                  "OAC transportation units combine escort, individual and group services. Dedicated group rides and older TRAN units have separate counting definitions.",
                                  "A missing/dash/absent plan value remains null. An explicit zero remains zero.",
                                  "Service-area links describe contract catchments. Contract totals must be aggregated before joins to multiple districts.",
                                  "Boroughwide Brooklyn is expanded only as area membership. Citywide FEJOST remains unallocated.",
                                  "Renewal periods printed on original contracts do not establish executed renewals. Current service, actual trips and WAV counts need operating data.",
                                  "Provider IDs normalize names only. Similar legal entities and spelling variants may still need manual entity resolution.",
                                  "Current extraction covers contract parties, terms, geography, budgets and transportation plans. Full legal clauses and every OAC nontransportation service have not been converted into data."]}
    work = audit_dir or root / "tmp/dataset-20261105/aging"
    work.mkdir(parents=True, exist_ok=True)
    (work / "validation.json").write_text(json.dumps(validation, indent=2, ensure_ascii=False), encoding="utf-8")
    make_schema(output, work / "schema.json")
    print(json.dumps({"table_profiles": summaries, "family_counts": validation["document_family_counts"],
                      "issue_count": len(issues), "provider_count": len(providers)}, ensure_ascii=False, indent=2))
    return tables, validation


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", "--project-root", dest="root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--cache-dir", type=Path, help="Directory containing contract_inventory.json, oac_transportation.json, and transport_contracts.json")
    parser.add_argument("--audit-dir", type=Path, help="Destination for validation.json and schema.json")
    args = parser.parse_args()
    build(args.root, args.output or args.root / "output/Capstone_Dataset_2026-11-05/tables", args.cache_dir, args.audit_dir)
