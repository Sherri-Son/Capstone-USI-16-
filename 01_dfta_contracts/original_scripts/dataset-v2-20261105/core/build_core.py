"""Build English-only analytical tables for Capstone v2; never modifies v1 or sources."""
import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import openpyxl

ROOT = Path(r"C:/Users/wmdgod/Documents/ChatGPT/capstone")
ARCHIVE = Path(r"C:/Users/wmdgod/Desktop/2026fall/capstone/FOIL Request-20261105T022416Z-1-001.zip")


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def select(row, fields):
    return {f: row[f] for f in fields.split()}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--workspace", type=Path, default=ROOT)
    p.add_argument("--archive", type=Path, default=ARCHIVE)
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    out = args.output or args.workspace / "output/Capstone_Dataset_v2_2026-11-05"
    old = args.workspace / "output/Capstone_Dataset_2026-11-05/tables"
    tables = {}
    schemas = {}
    checks = []

    def add(name, rows, grain, keys, meaning):
        tables[name] = rows
        schemas[name] = {"file": name + ".csv", "grain": grain, "primary_key": "|".join(keys), "row_count": len(rows), "description": meaning}
        ks = [tuple(r[k] for k in keys) for r in rows]
        assert len(ks) == len(set(ks)), (name, "duplicate key")
        assert all(all(v != "" for v in k) for k in ks), (name, "blank key")
        checks.append({"check": name + "_key", "passed": True})

    with ZipFile(args.archive) as z:
        member = next(n for n in z.namelist() if n.endswith("/DFTA_Contracts_Summary.xlsx"))
        payload = z.read(member)
    summary_hash = hashlib.sha256(payload).hexdigest()
    ws = openpyxl.load_workbook(BytesIO(payload), data_only=True)["DFTA Contracts"]
    summary = {}
    for rn in range(4, 125):
        key = str(ws.cell(rn, 21).value)
        assert key not in summary
        summary[key] = {"principal_address": ws.cell(rn, 17).value or "", "dfta_pin": ws.cell(rn, 18).value or "", "epin": ws.cell(rn, 19).value or "", "agency_contract_number": ws.cell(rn, 20).value or "", "source_summary_row": rn}

    master = []
    missing_summary = []
    for row in read_csv(old / "aging_contracts.csv"):
        base = select(row, "contract_id provider_id program_id document_family provider_name_raw government_party service_scope contract_start contract_end appendix_start appendix_end term_conflict_flag listed_renewal_start listed_renewal_end renewal_execution_status current_service_status payment_ceiling_usd budget_table_total_usd budget_annual_sum_usd lower_labeled_budget_total_usd budget_conflict_flag budget_scope currency service_area_raw service_area_page transportation_plan_status term_source_page source_file source_sha256")
        joined = summary.get(row["source_file"])
        if joined:
            base.update(joined)
        else:
            missing_summary.append(row["source_file"])
            base.update({k: "" for k in ["principal_address", "dfta_pin", "epin", "agency_contract_number", "source_summary_row"]})
        base["summary_join_status"] = "exact_pdf_filename_match" if joined else "not_in_summary_detail"
        base["address_verification_status"] = "summary_only_not_site_verified" if joined else "not_supplied_by_summary"
        base["source_summary_file"] = "DFTA_Contracts_Summary.xlsx" if joined else ""
        base["source_summary_sha256"] = summary_hash if joined else ""
        master.append(base)
    assert len(master) == 125 and len(missing_summary) == 4
    contract_index = {r["contract_id"]: r for r in master}
    add("aging_contracts", master, "One source contract PDF", ["contract_id"], "Historical contracts; supplemental office address and procurement IDs join by exact source PDF filename.")

    budgets = read_csv(old / "aging_annual_budgets.csv")
    for r in budgets:
        r["source_sha256"] = contract_index[r["contract_id"]]["source_sha256"]
    add("aging_annual_budgets", budgets, "One contract and fiscal year", ["contract_id", "fiscal_year"], "Planned agreement budgets, including non-transportation services; not observed spending.")

    unit_defs = {
        "OAC_TRANSPORTATION_COMBINED": ("person_one_way_service_unit", "OAC-NORC_RFP_4.14.21_Final_Version.pdf", "57-58", "OAC_TRANSPORTATION_COMBINED"),
        "INDIVIDUAL_RIDES": ("person_one_way_ride", "Transportation_RFP_2023.pdf", "4;33;41", "INDIVIDUAL_RIDES"),
        "GROUP_RIDES": ("group_one_way_ride_min_5_people", "Transportation_RFP_2023.pdf", "4;14;33;41", "GROUP_RIDES"),
        "TRAN_RENEWAL_UNDEFINED": ("undefined_original_contract_reference", "", "", "TRAN_RENEWAL_UNDEFINED"),
    }
    plans = []
    for row in read_csv(old / "aging_transportation_plans.csv"):
        r = select(row, "contract_id fiscal_year service_code service_label_raw planned_units value_status service_components measurement_basis period_coverage source_file pdf_page")
        measure, unit_source, pages, group = unit_defs[r["service_code"]]
        r.update(unit_type=measure, comparable_unit_group=group, unit_definition_source=unit_source, unit_definition_pdf_pages=pages, source_sha256=contract_index[r["contract_id"]]["source_sha256"])
        plans.append(r)
    add("aging_transportation_plans", plans, "One contract, fiscal year and transportation service category", ["contract_id", "fiscal_year", "service_code"], "Planned quantities. OAC combined person units, individual rides and group rides remain separate; blanks retain source status.")

    areas = read_csv(old / "aging_service_area_bridge.csv")
    for r in areas:
        r["service_area_id"] = "AGING_AREA_" + hashlib.sha256((r["contract_id"] + "|" + r["borough"] + "|" + r["community_district"]).encode()).hexdigest()[:16]
        r["source_sha256"] = contract_index[r["contract_id"]]["source_sha256"]
    add("aging_service_areas", areas, "One contract and documented community district or citywide coverage", ["service_area_id"], "Coverage relationship only; joining creates repeated contract amounts and does not allocate them by geography.")

    schedules = {r["schedule_id"]: r for r in read_csv(old / "ctg_rate_schedules.csv")}
    rates = []
    for row in read_csv(old / "ctg_rates.csv"):
        r = select(row, "rate_id schedule_id class_id zone_a_id zone_b_id zone_a_number zone_b_number borough_a borough_b pair_direction fare_usd fare_unit rate_status estimated_3year_bid_quantity estimated_extended_cost_usd estimate_use previous_schedule_fare_usd expected_fare_from_prior_schedule arithmetic_difference_usd arithmetic_check source_quality_flag source_pdf source_page source_sha256")
        s = schedules[row["schedule_id"]]
        r.update(schedule_name=s["schedule_name"], cpi_percent=s["cpi_percent"], effective_date=s["effective_date"], effective_date_status=s["effective_date_status"], modification_number=s["modification_number"], schedule_letter_date=s["letter_date"], schedule_letter_page=s["source_page"], current_applicability=s["current_applicability"])
        rates.append(r)
    add("ctg_rates", rates, "One historical rate schedule, service class and unordered zone pair", ["rate_id"], "Historical quoted vehicle fares; bid quantities are not actual trips. Missing source prices and arithmetic errors are retained.")

    zones = [select(r, "zone_id zone_number borough map_page geography_type candidate_zip_count geometry_available source_pdf source_page source_sha256") for r in read_csv(old / "ctg_zones.csv")]
    add("ctg_zones", zones, "One historical CTG pricing zone", ["zone_id"], "Twenty contract zones, not TLC taxi zones or validated GIS geometries.")
    zips = [select(r, "candidate_id zone_id zone_number zip_code borough mapping_status full_polygon_membership join_permission source_pdf source_page source_sha256") for r in read_csv(old / "ctg_zone_zip_candidates.csv")]
    add("ctg_zip_candidates", zips, "One provisional ZIP label on a historical CTG map", ["candidate_id"], "Visual label assignment only; not a validated full-polygon ZIP-to-zone crosswalk.")
    unassigned = [select(r, "map_label_id label_raw zone_id mapping_status reason source_pdf source_page source_sha256") for r in read_csv(old / "ctg_map_unassigned_labels.csv")]
    add("ctg_unassigned_labels", unassigned, "One unassigned or excluded map label occurrence", ["map_label_id"], "Preserved ambiguous, invalid or neighboring-borough map labels; no inferred assignments.")

    programs = read_csv(old / "annual_programs.csv")
    panel = {(r["program_id"], r["fiscal_year"]): r for r in read_csv(old / "annual_program_year_panel.csv")}
    wide = []
    for p in programs:
        r = select(p, "program_id program_type program_label_raw")
        for fy in range(2023, 2027):
            rec = panel[(p["program_id"], str(fy))]
            r[f"fy{fy}_units"] = rec["adjusted_service_units"]
        for fy in range(2023, 2027):
            rec = panel[(p["program_id"], str(fy))]
            r[f"fy{fy}_status"] = rec["observation_status"]
            r[f"fy{fy}_source_cell"] = rec["source_value_cell"]
        r.update(fy2026_scope="hidden_sheet_completeness_unconfirmed", unit_type="adjusted_service_units_definition_unconfirmed", provider_geography_link="not_verified", source_file=p["source_file"], source_sheet=p["source_sheet"], source_sha256=p["source_sha256"])
        wide.append(r)
    add("annual_service_by_program", wide, "One exact program label and source program category", ["program_id"], "Original provider-oriented layout with FY2023-FY2026 columns; absent raw observations remain blank even where visible source shows zero.")

    ctp = [select(r, "payment_line_id business_unit account_description department_description supplier_name invoice_date payment_date payment_calendar_year merchandise_amount paid_amount currency currency_status payment_action_raw record_grain service_period source_file source_sheet source_row source_sha256") for r in read_csv(old / "ctp_payment_records.csv")]
    add("ctp_payments", ctp, "One source invoice-payment accounting line", ["payment_line_id"], "All 155 accounting rows. No invoice/check IDs; payment dates are not trip dates; merchandise and paid amounts must not be added together.")
    doh = [select(r, "request_id event_id event_datetime_as_printed event_timezone actor_role event_type target_processing_date event_summary data_received_status_in_supplied_package source_file source_page event_header_page source_sha256") for r in read_csv(old / "foil_request_events.csv")]
    add("doh_request_events", doh, "One dated DOH request-correspondence event", ["event_id"], "Eight historical workflow events. Processing targets do not guarantee data delivery.")

    ctg_source = rates[0]
    terms = []
    def term(key, value, unit, page, condition="", version="general", status="historical_contract_term"):
        numeric = str(value) if isinstance(value, (int, float, Decimal)) else ""
        dateval = str(value) if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) else ""
        textval = "" if numeric != "" or dateval else str(value)
        terms.append({"term_id": "CTG_TERM_" + str(len(terms) + 1).zfill(3), "version_id": version, "term_name": key, "numeric_value": numeric, "date_value": dateval, "text_value": textval, "unit": unit, "condition": condition, "record_status": status, "source_pdf": ctg_source["source_pdf"], "source_page": page, "source_sha256": ctg_source["source_sha256"]})
    for row in read_csv(old / "ctg_contract_facts.csv"):
        value = row["value"]
        if row["unit"] in {"USD", "zones", "four-door TLC sedans", "minutes", "USD/hour", "USD/minute"}:
            value = Decimal(value)
        version = "renewal_2016_2017" if row["fact_name"] in {"award_registration", "award_period_start", "award_period_end", "award_amount"} else "general"
        state = "source_wording_ambiguous" if row["fact_name"] == "additional_wait_per_minute" else "historical_contract_term"
        term(row["fact_name"], value, row["unit"], row["source_page"], row["interpretation_limit"], version, state)
    extra = [
        ("ordinary_customer_no_show_payment", 0, "USD", 88, "Except qualified interborough trips to Staten Island"),
        ("qualified_staten_island_no_show_fare_fraction", Decimal("0.5"), "fraction_of_applicable_fare", 88, "Interborough destination zones14-16; Verrazano toll/date/time proof"),
        ("fare_inclusions", "labor; materials; overhead; tolls; profit; storage/facility costs; taxes", "included_cost_categories", 86, "Historical quoted fare; not an observed cost breakdown"),
        ("outside_designated_zone_pricing", "negotiated_before_travel", "pricing_rule", 83, "Outside five boroughs/designated zones"),
        ("expected_reservation_notice", 24, "hours", 81, "Same-day requests must also be honored unless authorized otherwise"),
        ("multiple_agency_trip_pooling", "prohibited", "pooling_rule", 82, "Trips from different using agencies"),
        ("authorized_trip_types", "one_way; round_trip; three_point", "trip_type", 82, "Unauthorized stops prohibited"),
        ("late_pickup_threshold", 15, "minutes_after_scheduled_pickup", 79, "Historical performance definition; not measured reliability"),
        ("breakdown_relief_vehicle_target", 15, "minutes", 83, "Contract service requirement"),
        ("customer_no_show_minimum_wait", 15, "minutes", 82, "Telephone contact also required before no-show classification"),
        ("temporary_service_suspension_maximum", 4, "hours", 82, "Agency authorization for weather or similar impediments"),
        ("temporary_service_suspension_notice", 3, "hours", 82, "At least this much prior notice"),
        ("invoice_maximum_frequency", 1, "submission_per_month", 86, "Proper invoice and supporting records required"),
        ("payment_terms", 30, "calendar_days", 87, "After complete proper invoice resubmission; disputed amounts may be withheld"),
        ("minimum_trip_volume_guaranteed", "no", "volume_guarantee", 6, "Estimated quantities do not require the City to order a specified volume"),
        ("depleted_purchase_order_action", "withhold_service_until_new_order", "authorization_rule", 6, "Blanket purchase-order funding exhausted; notify agency"),
    ]
    for values in extra:
        term(*values)
    for key, value, unit, page in [
        ("award_registration", "20121202566", "identifier", 67),
        ("award_period_start", "2012-04-01", "date", 67),
        ("award_period_end", "2015-03-31", "date", 67),
        ("award_amount", Decimal("5953936.35"), "USD", 67),
    ]:
        term(key, value, unit, page, "Source explicitly marked DRAFT FOR OFFICE USE ONLY", "original_2012_2015", "draft_historical_award")
    for key, value, unit, page in [
        ("award_registration", "20151201876", "identifier", 34),
        ("award_period_start", "2015-04-01", "date", 34),
        ("award_period_end", "2016-03-31", "date", 34),
        ("award_amount", Decimal("1755102.95"), "USD", 34),
        ("class_1_allocation", Decimal("1552109.15"), "USD", 42),
        ("class_3_allocation", Decimal("110723.89"), "USD", 42),
        ("class_6_allocation", Decimal("92269.91"), "USD", 42),
    ]:
        term(key, value, unit, page, "Historical award; not observed expenditure", "renewal_2015_2016")
    for klass, value in [(1, "32333.33"), (3, "32333.33"), (6, "32333.34")]:
        term(f"class_{klass}_allocation", Decimal(value), "USD", 9, "Historical award; not observed expenditure", "renewal_2016_2017")
    add("ctg_contract_terms", terms, "One historical contract fact, operating term or award-version value", ["term_id"], "Source-grounded historical terms; no observed trips, current legal guidance or assumed current rates.")

    # All checks use extracted source facts rather than filling absent values.
    for table in ["aging_annual_budgets", "aging_transportation_plans", "aging_service_areas"]:
        assert all(r["contract_id"] in contract_index for r in tables[table])
        checks.append({"check": table + "_contract_fk", "passed": True})
    zone_ids = {r["zone_id"] for r in zones}
    assert all(r["zone_a_id"] in zone_ids and r["zone_b_id"] in zone_ids for r in rates)
    assert all(r["zone_id"] in zone_ids for r in zips)
    checks.append({"check": "ctg_zone_foreign_keys", "passed": True})
    assert len(rates) == 690 and sum(bool(r["fare_usd"]) for r in rates) == 668
    assert len(wide) == 134 and sum(r[f"fy{fy}_units"] == "" for r in wide for fy in range(2023, 2027)) == 63
    assert sum(Decimal(r["paid_amount"]) for r in ctp) == Decimal("23729.20")
    assert all(r["merchandise_amount"] == r["paid_amount"] for r in ctp)
    checks.extend({"check": x, "passed": True} for x in ["ctg_counts_preserved", "annual_63_missing_preserved", "ctp_total_and_double_measure"])
    invalid_language = []
    for name, rows in tables.items():
        for i, row in enumerate(rows, 2):
            if row.get("source_pdf") == "Corporate Transportation Group 20161202176 TCs.pdf":
                row["source_pdf"] = "Corporate Transportation Group 20161202176 TC_s (1).pdf"
            for k, val in row.items():
                if re.search(r"[\u3400-\u9fff]", str(val)):
                    invalid_language.append((name, i, k))
    assert not invalid_language, invalid_language[:10]
    checks.append({"check": "english_only_no_cjk_glyphs", "passed": True})

    # Reuse source dictionaries where semantics have not changed; define new fields explicitly.
    definitions = {}
    for path in (args.workspace / "output/Capstone_Dataset_2026-11-05/metadata/module_dictionaries").glob("*.csv"):
        for r in read_csv(path):
            if r.get("field") and r.get("definition"):
                definitions.setdefault(r["field"], r["definition"])
    definitions.update({
        "principal_address": "Contractor principal/office address in summary workbook. Not verified against PDF or as a service, staging or charging site.",
        "dfta_pin": "DFTA procurement identifier copied from summary after exact PDF-filename join; not inferred.",
        "epin": "EPIN procurement identifier copied from summary after exact PDF-filename join; preserve as text.",
        "agency_contract_number": "Sparse source Contract # field; preserve as text. Blank does not mean no contract.",
        "source_summary_row": "One-based row in DFTA Contracts worksheet; source address Q, PIN R, EPIN S and contract number T.",
        "summary_join_status": "exact_pdf_filename_match or not_in_summary_detail. Four renewals absent from workbook remain in master.",
        "address_verification_status": "Explicitly summary-only and not a confirmed service-site location.",
        "source_summary_file": "Supplemental workbook filename for procurement identifiers and office address.",
        "source_summary_sha256": "SHA-256 of original supplemental summary workbook.",
        "service_area_id": "Stable hash of contract ID, borough and community-district value; citywide retains a blank district.",
        "unit_type": "Unit category; OAC combined=each one-way service trip per person across bundled individual/group/escort services; individual=person one-way ride; group=one group one-way ride with at least five people, not five observed person units; renewal counting basis unresolved. Annual adjusted units remain unconfirmed.",
        "unit_definition_source": "RFP providing the unit definition; blank when renewal only refers to an original contract not reproduced.",
        "unit_definition_pdf_pages": "Physical one-based PDF pages supporting the unit definition; semicolon/range syntax.",
        "fy2026_scope": "FY2026 appears only in hidden source sheets; completeness and publication status require confirmation.",
        "provider_geography_link": "No automatic program-to-legal-provider or geographic crosswalk has been asserted.",
        "schedule_letter_date": "Printed date of explicit historical modification letter; blank for base schedule with unverified date.",
        "schedule_letter_page": "Physical PDF page containing modification letter; base uses original attachment page, not an inferred letter.",
        "term_id": "Stable row identifier for a curated historical contract fact or term.",
        "version_id": "Historical award version or general contract context; versions are not separate observed service records.",
        "term_name": "English name of the historical fact or operating/payment condition.",
        "numeric_value": "Numeric source value; unit and condition control meaning. Blank for dates and text.",
        "date_value": "Explicit source date in ISO format; blank when no exact source date is supplied.",
        "text_value": "Short English source value, category or identifier; not a current operating observation.",
        "condition": "Short scope or prerequisite limiting interpretation of the historical term.",
        "record_status": "historical_contract_term, draft_historical_award or source_wording_ambiguous; not proof of current execution. The per-minute wait quote has ambiguous cents wording; its0.70 numeric value is the prior extraction's interpretation consistent with42USD/hour.",
    })
    date_fields = {"contract_start", "contract_end", "appendix_start", "appendix_end", "listed_renewal_start", "listed_renewal_end", "period_start", "period_end", "effective_date", "schedule_letter_date", "invoice_date", "payment_date", "target_processing_date", "date_value"}
    integer_fields = {"fiscal_year", "source_page", "pdf_page", "map_page", "source_row", "event_header_page", "source_summary_row", "service_area_page", "term_source_page", "schedule_letter_page", "zone_number", "zone_a_number", "zone_b_number", "candidate_zip_count", "payment_calendar_year", "planned_units", "estimated_3year_bid_quantity"}
    decimal_fields = {"fare_usd", "estimated_extended_cost_usd", "previous_schedule_fare_usd", "expected_fare_from_prior_schedule", "arithmetic_difference_usd", "cpi_percent", "paid_amount", "merchandise_amount", "numeric_value"}
    dictionary = []
    for name, rows in tables.items():
        for field in rows[0]:
            storage = "date" if field in date_fields else "datetime" if field == "event_datetime_as_printed" else "integer" if field in integer_fields or re.fullmatch(r"fy\d{4}_units", field) else "decimal" if field in decimal_fields or field.endswith("_usd") else "text"
            definition = definitions.get(field, field.replace("_", " ").capitalize() + "; source value retained without inferred allocation.")
            if re.fullmatch(r"fy\d{4}_units", field):
                definition = "Source Adjusted_Service_Units for " + field[0:6].upper() + "; blank means no raw program-year record, not zero. Adjustment and counting basis unconfirmed."
            if re.fullmatch(r"fy\d{4}_status", field):
                definition = "Raw observation status; raw_record_absent_displayed_zero means visible source showed zero but no underlying record exists."
            if re.fullmatch(r"fy\d{4}_source_cell", field):
                definition = "Exact value cell on hidden OAC and Transportation Service worksheet; blank when no raw observation exists."
            dictionary.append({"table": name, "field": field, "storage_type": storage, "blank_count": sum(r[field] == "" for r in rows), "definition": definition})
        write_csv(out / "csv" / (name + ".csv"), rows)
    metadata = out / "metadata"
    write_csv(metadata / "core_data_dictionary.csv", dictionary)
    write_csv(metadata / "core_table_catalog.csv", list(schemas.values()))
    validation = {"status": "PASS", "checks": checks, "table_counts": {n: len(r) for n,r in tables.items()}, "summary_exact_matches":125-len(missing_summary), "summary_missing_files": missing_summary, "principal_address_nonblank":sum(bool(r["principal_address"]) for r in master), "identifier_counts":{f:sum(r[f] != "" for r in master) for f in ["dfta_pin","epin","agency_contract_number"]}, "annual_year_totals":{fy:str(sum(Decimal(r[f"fy{fy}_units"]) for r in wide if r[f"fy{fy}_units"] != "")) for fy in range(2023,2027)}, "source_archive":str(args.archive), "source_archive_sha256":hashlib.sha256(args.archive.read_bytes()).hexdigest(), "summary_source_member": member, "summary_source_sha256":summary_hash}
    (metadata / "core_validation.json").write_text(json.dumps(validation, indent=2), encoding="utf-8")
    print(json.dumps({"status":"PASS", "tables":validation["table_counts"], "dictionary_fields":len(dictionary), "checks":len(checks)},indent=2))


if __name__ == "__main__":
    main()
