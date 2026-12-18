"""Generate the field dictionary for the normalized Aging tables."""
import csv
import json
from pathlib import Path


TABLES = {
    "aging_contracts": ("One source contract PDF", "contract_id"),
    "aging_providers": ("One exactly normalized provider name group", "provider_id"),
    "aging_service_area_bridge": ("One contract and listed community district, or an unallocated citywide record", "contract_id|borough|community_district"),
    "aging_annual_budgets": ("One contract and NYC fiscal year", "contract_id|fiscal_year"),
    "aging_transportation_plans": ("One contract, fiscal year and transportation service category", "contract_id|fiscal_year|service_code"),
    "aging_evidence": ("One extracted field or field group and source-page excerpt", "evidence_id"),
    "aging_quality_issues": ("One documented inconsistency per contract and issue code", "issue_id"),
}

DEFINITIONS = {
    "contract_id": "Stable document ID AGING_C_ plus first 16 source SHA256 characters. Distinct PDFs with the same program ID remain distinct contracts.",
    "provider_id": "Stable name-group ID AGING_P_ plus first 16 SHA256 characters of normalized name. A name group may need further legal entity resolution.",
    "program_id": "DFTA/NYC Aging program identifier. Repeated identifiers can span contract versions and are not a unique contract key.",
    "document_family": "OAC, OACN, TRANSPORTATION, or TRANSPORTATION_RENEWAL based on the original document scope.",
    "provider_name_raw": "Provider organization name retained from Appendix C or the contract party clause.",
    "provider_name_normalized": "Uppercase provider name with punctuation removed and whitespace collapsed. No fuzzy merges.",
    "provider_names_raw": "Distinct source names grouped under this exact normalization rule, separated by |.",
    "contract_document_count": "Number of source contract PDFs assigned to this normalized name group.",
    "entity_resolution_basis": "Algorithm used for provider name grouping.",
    "legal_entity_verification": "Indicates that normalized name grouping has not independently verified legal identity.",
    "government_party": "Purchasing government party specified in the agreement.",
    "contract_start": "ISO date of stated term start. OAC uses body Article II, dedicated originals use Appendix C, renewals use Article 2.",
    "contract_end": "ISO date of stated term end using the same source basis as contract_start.",
    "term_source_page": "One-based physical PDF page supporting contract_start and contract_end.",
    "appendix_start": "ISO start date printed in Appendix C, retained alongside body date. Null for short renewals without Appendix C.",
    "appendix_end": "ISO end date printed in Appendix C, retained alongside body date. Null for short renewals without Appendix C.",
    "term_conflict_flag": "True when body term dates and Appendix C dates disagree. See aging_quality_issues.",
    "listed_renewal_start": "ISO start date of possible renewal printed in the original contract.",
    "listed_renewal_end": "ISO end date of possible renewal printed in the original contract.",
    "renewal_execution_status": "Execution of a later renewal is unverified from the supplied original contract.",
    "current_service_status": "Historical stated contract terms do not establish current operating status as of dataset date.",
    "payment_ceiling_usd": "Maximum whole-agreement payment stated in the body. USD. Blank when not separately extracted from the short renewal.",
    "budget_table_total_usd": "Printed whole-agreement total in the annual budget table. USD.",
    "budget_annual_sum_usd": "Calculated sum of annual budget columns. USD. Kept separately from printed total and body ceiling.",
    "lower_labeled_budget_total_usd": "Value printed as Contract Total Amount below the upper budget table in short renewals. USD.",
    "budget_conflict_flag": "True when the printed budget representations disagree. No silent replacement of a source value.",
    "budget_scope": "Whole agreement across all covered services. OAC/OACN amounts cover multiple senior-service categories.",
    "currency": "ISO currency code USD.",
    "service_area_raw": "Contract's printed service-area language, preserving named boroughs, districts and ranges.",
    "service_area_page": "One-based physical PDF page of the service-area clause or Appendix C list.",
    "transportation_plan_status": "OAC status positive_plan, explicit_zero, blank_cells, dash_cells, or no_transportation_row; dedicated contracts use dedicated_transportation_plan.",
    "service_scope": "Older adult center/network bundle or dedicated older-adult transportation program.",
    "observed_actual_trips": "Reserved nullable field. No actual completed-trip measure is supplied by this contract extraction.",
    "observed_wav_fleet_count": "Reserved nullable field. No measured wheelchair-accessible fleet count is supplied by this extraction.",
    "actual_operating_data_status": "Availability status for actual operational trip or fleet measures.",
    "dollaride_named_contract_party": "Whether Dollaride is the named party in the reviewed agreement. False across these source contracts.",
    "source_file": "Original PDF basename, retained for exact source lookup.",
    "source_relative_path": "Path from project root to the original source PDF. Source files are kept untouched.",
    "source_sha256": "SHA256 of the complete original PDF, compared with prior extraction inventory before reuse.",
    "pdf_page_count": "Number of physical pages in source PDF.",
    "verification_scope": "Scope of source verification. Key-field checks do not imply a full legal review.",
    "dataset_as_of": "ISO date of this extraction package and validation, not the original contract date.",
    "borough": "Standard NYC borough name. Citywide is kept separately with blank district and BoroCD.",
    "borough_code": "NYC code 1 Manhattan, 2 Bronx, 3 Brooklyn, 4 Queens, 5 Staten Island.",
    "community_district": "Numeric community district within its borough, within the 59 ordinary NYC districts.",
    "borocd": "NYC BoroCD join code, borough_code * 100 + community_district. Blank for unallocated citywide coverage.",
    "geography_basis": "Whether district was explicitly listed, expanded from an all-borough clause, or retained as unallocated citywide.",
    "measure_allocation": "Contract measures stay at contract grain. They are not allocated to each linked district.",
    "pdf_page": "One-based physical page of source PDF, not the footer's internal numbering.",
    "fiscal_year": "Ending year of NYC fiscal year, July 1 of prior calendar year through June 30. Numeric YYYY.",
    "budget_usd": "Planned whole-agreement budget for this fiscal-year column. USD.",
    "measurement_basis": "contract_budget or contract_plan. Both represent contractual planning quantities.",
    "period_start": "Intersection of stated body contract term with NYC fiscal year start; ISO date.",
    "period_end": "Intersection of stated body contract term with NYC fiscal year end; ISO date.",
    "period_coverage": "full_fiscal_year or partial_fiscal_year. OAC FY2022 and FY2025 are partial contract-year columns.",
    "period_basis": "How fiscal-year overlap dates were derived.",
    "service_code": "INDIVIDUAL_RIDES, GROUP_RIDES, TRAN_RENEWAL_UNDEFINED, or OAC_TRANSPORTATION_COMBINED. Keep their units separate.",
    "service_label_raw": "Transportation category label from the source plan. Footnote superscripts are removed from the readable label.",
    "planned_units": "Numeric plan value for the category and fiscal year. Blank when unavailable. Unit interpretation depends on service_code.",
    "raw_cell": "Original cell representation retained where available. Blank, dash and numeric zero are distinguished through value_status.",
    "value_status": "reported_positive, reported_zero, blank_cells, dash_cells, no_transportation_row, or service_row_not_listed.",
    "unit_definition": "Source-supported counting meaning. Older TRAN renewals refer to the original contract and leave the exact definition unresolved here.",
    "service_components": "Components included in the service category. OAC combines escort/assisted, individual and group transportation.",
    "comparable_unit_group": "Code for the counting definition. Aggregate only within a compatible group and comparable reporting period.",
    "evidence_id": "Unique evidence-row ID. Rebuilt in deterministic source order.",
    "field_name": "Master or fact field, or tightly related field group, supported by the excerpt.",
    "extracted_value": "Value(s) supported by the excerpt. Multiple annual values use a | separator.",
    "source_excerpt": "Targeted original PDF text excerpt or explicit row-absence description. Personal contact fields are excluded.",
    "verification_method": "How original PDF key-page or geometric cell checks were carried out.",
    "issue_id": "Stable combination of contract_id and issue code.",
    "issue_code": "term_conflict, budget_conflict, or budget_ceiling_conflict.",
    "severity": "Data-quality review severity for the extracted fields.",
    "affected_fields": "Fields affected by the inconsistency, separated by |.",
    "description": "Concrete source discrepancy and treatment.",
}

INTEGER_FIELDS = {"contract_document_count", "payment_ceiling_usd", "budget_table_total_usd", "budget_annual_sum_usd", "lower_labeled_budget_total_usd", "observed_actual_trips", "observed_wav_fleet_count", "pdf_page_count", "term_source_page", "service_area_page", "borough_code", "community_district", "borocd", "pdf_page", "fiscal_year", "budget_usd", "planned_units"}
BOOLEAN_FIELDS = {"term_conflict_flag", "budget_conflict_flag", "dollaride_named_contract_party"}
DATE_FIELDS = {"contract_start", "contract_end", "appendix_start", "appendix_end", "listed_renewal_start", "listed_renewal_end", "dataset_as_of", "period_start", "period_end"}


def make_schema(tables_path, schema_path):
    rows = []
    table_summary = []
    for table, (grain, key) in TABLES.items():
        with (tables_path / (table + ".csv")).open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            records = list(reader)
            fields = reader.fieldnames
        for field in fields:
            assert field in DEFINITIONS, field
            field_type = "integer" if field in INTEGER_FIELDS else "boolean" if field in BOOLEAN_FIELDS else "date ISO-8601" if field in DATE_FIELDS else "text"
            rows.append({"table": table, "grain": grain, "primary_key": key, "field": field,
                         "storage_type": field_type, "blank_count": sum(not record[field] for record in records),
                         "definition": DEFINITIONS[field]})
        table_summary.append({"table": table, "grain": grain, "primary_key": key, "row_count": len(records)})
    with (tables_path / "aging_data_dictionary.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    schema = {"tables": table_summary, "fields": rows,
              "relations": ["aging_contracts.provider_id -> aging_providers.provider_id",
                            "All other aging tables' contract_id -> aging_contracts.contract_id",
                            "aging_service_area_bridge.borocd -> standard NYC community district boundary BoroCD",
                            "Aggregate measures before the one-to-many service-area bridge. Do not sum duplicated joined amounts."],
              "fiscal_year_convention": "NYC July-June fiscal year named by end year",
              "csv_encoding": "UTF-8 with BOM", "null_convention": "Empty numeric/date cells are null; status columns distinguish absence from explicit zero."}
    schema_path.write_text(json.dumps(schema, ensure_ascii=False, indent=2), encoding="utf-8")
    return schema


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[3]
    make_schema(root / "output/Capstone_Dataset_2026-11-05/tables", Path(__file__).with_name("schema.json"))
