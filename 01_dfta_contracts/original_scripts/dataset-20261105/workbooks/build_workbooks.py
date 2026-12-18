"""Extract supplementary source tables without altering the supplied archive.

Uses raw worksheet records, preserves absent observations as nulls, and records
the exact archive member, SHA-256 and worksheet cells or PDF page for provenance.
Run with the bundled Python, or Python with openpyxl and pypdf installed.
"""

import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import openpyxl
from pypdf import PdfReader


DEFAULT_ROOT = Path(r"C:/Users/wmdgod/Documents/ChatGPT/capstone")
DEFAULT_ARCHIVE = Path(r"C:/Users/wmdgod/Desktop/2026fall/capstone/FOIL Request-20261105T022416Z-1-001.zip")


def stable_id(prefix, *values):
    canonical = json.dumps(values, ensure_ascii=False, separators=(",", ":"))
    return prefix + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def write_csv(path, rows):
    assert rows, f"No records for {path.name}"
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--output", type=Path, default=DEFAULT_ROOT / "output/Capstone_Dataset_2026-11-05/tables")
    parser.add_argument("--audit", type=Path, default=DEFAULT_ROOT / "tmp/dataset-20261105/workbooks")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    args.audit.mkdir(parents=True, exist_ok=True)
    archive_hash = hashlib.sha256(args.archive.read_bytes()).hexdigest()
    source_index = []
    sources = {}

    with ZipFile(args.archive) as archive:
        for suffix in ["Annual_rides_by_volume.xlsx", "DFTA_Contracts_Summary.xlsx", "CTP.xlsx", "R002997-061026_Message_History.pdf"]:
            matches = [name for name in archive.namelist() if name.endswith("/" + suffix)]
            assert len(matches) == 1, (suffix, matches)
            member = matches[0]
            payload = archive.read(member)
            digest = hashlib.sha256(payload).hexdigest()
            source_id = "src_" + digest[:16]
            sources[suffix] = {
                "payload": payload,
                "source_id": source_id,
                "source_file": suffix,
                "source_sha256": digest,
                "source_archive_member": member,
            }
            source_index.append({
                "source_id": source_id,
                "source_file": suffix,
                "source_sha256": digest,
                "source_archive": str(args.archive),
                "archive_sha256": archive_hash,
                "archive_member": member,
                "file_bytes": len(payload),
            })
        all_contract_names = {
            Path(name).name for name in archive.namelist()
            if "/Department of Aging/" in name and name.endswith(".pdf") and "RFP" not in name
        }

    def provenance(source):
        return {key: value for key, value in source.items() if key != "payload"}

    annual_source = sources["Annual_rides_by_volume.xlsx"]
    annual_book = openpyxl.load_workbook(BytesIO(annual_source["payload"]), data_only=True)
    raw = annual_book["OAC and Transportation Service"]
    headers = [raw.cell(5, column).value for column in range(12, 16)]
    assert headers == ["NYC_Fiscal_Year", "sf_program_type_name", "sf_name", "Adjusted_Service_Units"]
    annual_records = []
    program_values = {}
    raw_keys = set()
    for row in range(6, raw.max_row + 1):
        fy_raw, program_type, label, units = [raw.cell(row, column).value for column in range(12, 16)]
        if all(value is None for value in [fy_raw, program_type, label, units]):
            continue
        assert re.fullmatch(r"FY\d{4}", fy_raw), (row, fy_raw)
        assert isinstance(units, (float, int)) and units >= 0, (row, units)
        fiscal_year = int(fy_raw[2:])
        key = (fiscal_year, program_type, label)
        assert key not in raw_keys, f"Duplicate annual key at row {row}"
        raw_keys.add(key)
        program_id = stable_id("prg_", program_type, label)
        program_values[program_id] = (program_type, label)
        annual_records.append({
            "annual_record_id": stable_id("ann_", *key),
            "program_id": program_id,
            "fiscal_year": fiscal_year,
            "fiscal_year_raw": fy_raw,
            "program_type": program_type,
            "program_label_raw": label,
            "adjusted_service_units": units,
            "measure_definition_status": "adjustment_and_ride_passenger_basis_requires_provider_confirmation",
            "reporting_scope_status": "hidden_FY2026_completeness_unconfirmed" if fiscal_year == 2026 else "included_in_visible_summary",
            "observation_status": "reported_raw_record",
            **provenance(annual_source),
            "source_sheet": raw.title,
            "source_sheet_state": raw.sheet_state,
            "source_row": row,
            "source_range": f"L{row}:O{row}",
            "source_value_cell": f"O{row}",
        })

    program_rows = []
    for program_id, (program_type, label) in sorted(program_values.items(), key=lambda item: item[1]):
        facts = [record for record in annual_records if record["program_id"] == program_id]
        program_rows.append({
            "program_id": program_id,
            "program_type": program_type,
            "program_label_raw": label,
            "observed_fiscal_years": "|".join(str(record["fiscal_year"]) for record in sorted(facts, key=lambda value: value["fiscal_year"])),
            "geographic_join_status": "program_to_contract_and_service_area_mapping_pending",
            "legal_provider_id": "",
            **provenance(annual_source),
            "source_sheet": raw.title,
            "source_label_cells": "|".join(f"N{record['source_row']}" for record in facts),
        })

    visible = annual_book["Contracted Provider"]
    visible_cells = {}
    for row in range(3, visible.max_row):
        label = visible.cell(row, 1).value
        for column, year in [(2, 2023), (3, 2024), (4, 2025)]:
            cell = visible.cell(row, column)
            visible_cells[(label, year)] = (cell.value, cell.coordinate)
    facts_index = {(record["program_id"], record["fiscal_year"]): record for record in annual_records}
    panel = []
    missing_zero_cells = []
    for program_id, (program_type, label) in sorted(program_values.items(), key=lambda item: item[1]):
        for year in range(2023, 2027):
            fact = facts_index.get((program_id, year))
            display_value, display_cell = visible_cells.get((label, year), (None, ""))
            status = "reported_raw_record" if fact else "raw_record_absent"
            if fact and display_cell:
                assert display_value == fact["adjusted_service_units"], (label, year)
            if not fact and display_value == 0:
                status = "raw_record_absent_displayed_zero"
                missing_zero_cells.append(display_cell)
            panel.append({
                "program_year_id": stable_id("panel_", program_id, year),
                "program_id": program_id,
                "fiscal_year": year,
                "program_type": program_type,
                "program_label_raw": label,
                "adjusted_service_units": fact["adjusted_service_units"] if fact else "",
                "observation_status": status,
                "reporting_scope_status": "hidden_FY2026_completeness_unconfirmed" if year == 2026 else "included_in_visible_summary",
                "visible_summary_value_raw": display_value if display_value is not None else "",
                "visible_summary_sheet": visible.title if display_cell else "",
                "visible_summary_cell": display_cell,
                **provenance(annual_source),
                "source_sheet": raw.title,
                "source_range": fact["source_range"] if fact else "L6:O478 (searched; no program-year record)",
                "source_value_cell": fact["source_value_cell"] if fact else "",
            })

    annual_summary = []
    year_totals = {}
    for year in range(2023, 2027):
        year_totals[year] = sum(record["adjusted_service_units"] for record in annual_records if record["fiscal_year"] == year)
        for kind in ["Older Adult Center", "Transportation"]:
            facts = [record for record in annual_records if record["fiscal_year"] == year and record["program_type"] == kind]
            units_sum = sum(record["adjusted_service_units"] for record in facts)
            control_cell = ""
            if year <= 2025:
                control_row = 3 if kind == "Older Adult Center" else 4
                control_cell = f"{openpyxl.utils.get_column_letter(year - 2021)}{control_row}"
                assert annual_book["OAC and Transportation"][control_cell].value == units_sum
            annual_summary.append({
                "fiscal_year": year,
                "program_type": kind,
                "reported_programs": len(facts),
                "adjusted_service_units": units_sum,
                "reporting_scope_status": "hidden_FY2026_completeness_unconfirmed" if year == 2026 else "included_in_visible_summary",
                "comparison_caveat": "reporting_program_coverage_changes_across_years; unit_definition_pending",
                **provenance(annual_source),
                "source_sheet": raw.title,
                "source_range": "L6:O478",
                "source_filter": f"NYC_Fiscal_Year=FY{year}; sf_program_type_name={kind}",
                "visible_control_sheet": "OAC and Transportation" if control_cell else "",
                "visible_control_cell": control_cell,
            })

    ctp_source = sources["CTP.xlsx"]
    ctp_book = openpyxl.load_workbook(BytesIO(ctp_source["payload"]), data_only=True)
    ctp_sheet = ctp_book["sheet1"]
    expected_ctp_headers = ["Unit", "Account Descr", "Dept Descr", "Invoice", "Invoice Date", "Supplier", "Supplier Name", "Merchandise Amt", "Pay Ref (Check #)", "Payment Action", "Paid Amount", "Payment Date"]
    assert [cell.value for cell in ctp_sheet[2]] == expected_ctp_headers
    payment_rows = []
    invoice_keys = []
    payment_references = []
    amount_total = Decimal("0")
    account_totals = defaultdict(Decimal)
    for row in range(3, ctp_sheet.max_row + 1):
        values = [ctp_sheet.cell(row, column).value for column in range(1, 13)]
        assert all(value is not None for value in values), row
        invoice_keys.append(values[3])
        payment_references.append(values[8])
        merchandise_amount = Decimal(str(values[7]))
        paid_amount = Decimal(str(values[10]))
        assert merchandise_amount == paid_amount and paid_amount >= 0
        assert isinstance(values[4], datetime) and isinstance(values[11], datetime)
        amount_total += paid_amount
        account_totals[values[1]] += paid_amount
        payment_rows.append({
            "payment_line_id": f"ctp_row_{row:04d}",
            "business_unit": values[0],
            "account_description": values[1],
            "department_description": values[2],
            "supplier_name": values[6],
            "invoice_date": values[4].date().isoformat(),
            "payment_date": values[11].date().isoformat(),
            "payment_calendar_year": values[11].year,
            "merchandise_amount": format(merchandise_amount, ".2f"),
            "paid_amount": format(paid_amount, ".2f"),
            "currency": "",
            "currency_status": "source_has_no_explicit_currency_field",
            "payment_action_raw": values[9],
            "record_grain": "invoice_payment_accounting_line",
            "service_period": "",
            "geography_status": "origin_destination_and_service_area_not_supplied",
            **provenance(ctp_source),
            "source_sheet": ctp_sheet.title,
            "source_row": row,
            "source_range": f"A{row}:L{row}",
            "source_paid_amount_cell": f"K{row}",
        })
    assert len(invoice_keys) == len(set(invoice_keys)), "Duplicate invoice keys in source"

    # Historical request milestones are extracted from the supplied message PDF.
    # Dates are response targets, not delivery guarantees or proof of received data.
    doh_source = sources["R002997-061026_Message_History.pdf"]
    doh_pdf = PdfReader(BytesIO(doh_source["payload"]))
    doh_pages = [page.extract_text() or "" for page in doh_pdf.pages]
    event_definitions = [
        ("2026-06-10T13:22:51", "requester", "request_created", "", 11, "Request Created on Public Portal", "Original request created for CY2023-2025 NEMT records."),
        ("2026-06-10T13:22:53", "NYS DOH", "acknowledged", "2026-07-09", 11, "on July 09, 2026", "Initial determination target, subject to further review."),
        ("2026-07-09T15:04:58", "NYS DOH", "extension", "2026-08-20", 9, "August 20, 2026", "Expected completion of request processing extended."),
        ("2026-08-11T09:08:00", "NYS DOH", "clarification_requested", "", 7, "broker performance metrics data", "Requested clarification of broker performance metrics within 10 business days from August 10."),
        ("2026-08-13T13:12:24", "requester", "clarification_provided", "", 6, "Trip request and fulfillment", "Clarified existing reservation, fulfillment, cancellation, punctuality, complaints and contract reporting metrics."),
        ("2026-08-20T15:06:22", "NYS DOH", "extension", "2026-10-26", 5, "October 26, 2026", "Expected completion of request processing extended."),
        ("2026-10-26T19:34:41", "NYS DOH", "extension", "2027-01-01", 3, "January 01, 2027", "Latest supplied agency target for completion of processing; release or further extension remains conditional."),
        ("2026-11-02T17:12:25", "requester", "narrower_scope_proposed", "", 1, "January 1, 2024 through December 31, 2025", "Asked if CY2024-2025 trip/payment fields only would accelerate delivery; original request retained pending confirmation."),
    ]
    header_pages = [11, 9, 7, 6, 6, 3, 1, 1]
    event_rows = []
    for item, header_page in zip(event_definitions, header_pages):
        timestamp, actor, event_type, target, page_number, anchor, summary = item
        normalized_page = re.sub(r"\s+", " ", doh_pages[page_number - 1])
        assert anchor in normalized_page, (page_number, anchor)
        dt = datetime.fromisoformat(timestamp)
        header_date = f"{dt.month}/{dt.day}/{dt.year}"
        assert header_date in doh_pages[header_page - 1], (header_page, header_date)
        event_rows.append({
            "request_id": "R002997-061026",
            "event_id": stable_id("foil_", "R002997-061026", timestamp, event_type),
            "event_datetime_as_printed": timestamp,
            "event_timezone": "not_stated_in_document",
            "actor_role": actor,
            "event_type": event_type,
            "target_processing_date": target,
            "event_summary": summary,
            "data_received_status_in_supplied_package": "request_correspondence_only",
            **provenance(doh_source),
            "source_page": page_number,
            "event_header_page": header_page,
            "evidence_excerpt": anchor,
        })

    dfta_source = sources["DFTA_Contracts_Summary.xlsx"]
    dfta_book = openpyxl.load_workbook(BytesIO(dfta_source["payload"]), data_only=True)
    detail = dfta_book["DFTA Contracts"]
    detail_rows = list(range(4, 125))
    listed_files = {detail.cell(row, 21).value for row in detail_rows}
    assert None not in listed_files
    absent_files = sorted(all_contract_names - listed_files)
    detail_amount = sum(Decimal(str(detail.cell(row, 12).value)) for row in detail_rows)
    summary_amount = Decimal(str(dfta_book["Summary"]["C7"].value))
    issues = [{
        "issue_id": "dfta_detail_row_count",
        "issue_type": "summary_detail_mismatch",
        "source_file": dfta_source["source_file"],
        "source_sha256": dfta_source["source_sha256"],
        "source_archive_member": dfta_source["source_archive_member"],
        "source_location": "DFTA Contracts!A4:U124; Summary!B7",
        "observed_value": len(detail_rows),
        "comparison_value": dfta_book["Summary"]["B7"].value,
        "affected_pdf": "",
        "description": "Detail has 121 contract rows; summary claims 125; use original PDFs to complete missing records.",
    }, {
        "issue_id": "dfta_amount_totals",
        "issue_type": "summary_detail_mismatch",
        "source_file": dfta_source["source_file"],
        "source_sha256": dfta_source["source_sha256"],
        "source_archive_member": dfta_source["source_archive_member"],
        "source_location": "DFTA Contracts!L4:L124; Summary!C7",
        "observed_value": str(detail_amount),
        "comparison_value": str(summary_amount),
        "affected_pdf": "",
        "description": f"Summary exceeds detail by {summary_amount - detail_amount}; source amounts are contract maximums across terms and services.",
    }]
    for name in absent_files:
        issues.append({
            "issue_id": stable_id("dfta_missing_", name),
            "issue_type": "pdf_omitted_from_workbook_detail",
            "source_file": dfta_source["source_file"],
            "source_sha256": dfta_source["source_sha256"],
            "source_archive_member": dfta_source["source_archive_member"],
            "source_location": "DFTA Contracts!U4:U124 (searched; PDF absent)",
            "observed_value": "",
            "comparison_value": "PDF exists in supplied archive",
            "affected_pdf": name,
            "description": "Earlier transportation renewal omitted from workbook details. Recover terms and fields from original PDF.",
        })

    tables = {
        "annual_service_records.csv": annual_records,
        "annual_programs.csv": program_rows,
        "annual_program_year_panel.csv": panel,
        "annual_service_summary.csv": annual_summary,
        "ctp_payment_records.csv": payment_rows,
        "foil_request_events.csv": event_rows,
        "foil_workbook_issues.csv": issues,
        "foil_source_files.csv": source_index,
    }
    for name, rows in tables.items():
        write_csv(args.output / name, rows)

    definitions = {
        "annual_record_id": "Stable hash of fiscal year, source program type and exact program label.",
        "program_id": "Stable hash of exact source type and program label. A program label is not a verified legal provider or facility.",
        "fiscal_year": "Four-digit NYC fiscal-year label parsed from the source. FY2026 completeness requires confirmation.",
        "fiscal_year_raw": "Unchanged source NYC_Fiscal_Year label, such as FY2023.",
        "program_type": "Source sf_program_type_name. Older Adult Center and Transportation are kept distinct.",
        "program_label_raw": "Unchanged source sf_name label. No automatic link to a legal contractor, ZIP code or community district.",
        "adjusted_service_units": "Source Adjusted_Service_Units, or sum within the explicitly specified group. Adjustment and passenger/ride basis are unconfirmed. Blank means absent raw observation, not zero.",
        "measure_definition_status": "Explicit flag that source unit adjustment and ride-versus-passenger basis need provider confirmation.",
        "reporting_scope_status": "Whether the fiscal-year value appears in visible FY2023-FY2025 summaries or only the hidden FY2026 source records.",
        "observation_status": "reported_raw_record, raw_record_absent, or raw_record_absent_displayed_zero. The latter two retain blank analytic units.",
        "source_id": "File content identifier derived from the first 16 hexadecimal characters of its SHA-256 hash.",
        "source_file": "Exact source file basename within the supplied archive.",
        "source_sha256": "SHA-256 digest of original source file bytes in the archive.",
        "source_archive_member": "Exact ZIP member path used to read the original file.",
        "source_sheet": "Exact worksheet name holding the original records or searched range.",
        "source_sheet_state": "Original visible or hidden worksheet state. Source files are never altered.",
        "source_row": "One-based Excel row of the source record.",
        "source_range": "Exact source cell range, or explicitly labelled searched range when the record is absent.",
        "source_value_cell": "Exact cell holding the raw measure. Blank for an absent observation.",
        "observed_fiscal_years": "Pipe-separated source fiscal years with an observed record for this program.",
        "geographic_join_status": "Program-to-provider-to-service-area mapping is pending verification. No inferred geography is assigned.",
        "legal_provider_id": "Reserved for a manually verified provider mapping. All values currently blank.",
        "source_label_cells": "Pipe-separated source cells supporting the original program label.",
        "program_year_id": "Stable hash of program ID and fiscal year, including absent combinations.",
        "visible_summary_value_raw": "Original value shown in Contracted Provider. Display zeros are retained here separately from analytic values.",
        "visible_summary_sheet": "Presentation worksheet supplying the displayed value, when available.",
        "visible_summary_cell": "Exact cell containing the original displayed value, when available.",
        "reported_programs": "Count of distinct source program labels with records in the specified fiscal year and category.",
        "comparison_caveat": "Warning about changing reporting-program coverage across years and unconfirmed unit definitions.",
        "source_filter": "Explicit predicates selecting the source fiscal-year and program-category group.",
        "visible_control_sheet": "Visible source worksheet used to independently reconcile the extracted group total.",
        "visible_control_cell": "Exact visible control total cell. Blank for hidden-only FY2026.",
        "payment_line_id": "Source-row key for the accounting snapshot. Invoice/check identifiers are omitted from analytic exports.",
        "business_unit": "Unchanged accounting Unit value. Meaning requires provider documentation.",
        "account_description": "Unchanged Account Descr. FREIGHT/SHIPPING and PURCHD SUPPORT SERVICES are separate accounting categories.",
        "department_description": "Unchanged Dept Descr.",
        "supplier_name": "Unchanged named supplier from the accounting workbook.",
        "invoice_date": "Source invoice date in ISO YYYY-MM-DD format. Does not establish trip or service date.",
        "payment_date": "Source payment date in ISO YYYY-MM-DD format. Does not establish trip or service date.",
        "payment_calendar_year": "Calendar year derived from payment_date for accounting summaries.",
        "merchandise_amount": "Original Merchandise Amt as a two-decimal numeric value. Equals Paid Amount for this snapshot and must not be added to it.",
        "paid_amount": "Original Paid Amount as a two-decimal numeric value. Source has no explicit currency field or cost-per-trip denominator.",
        "currency": "Unspecified in the source, therefore blank.",
        "currency_status": "Documents why currency is left blank.",
        "payment_action_raw": "Original Payment Action code, S in supplied rows. Definition not supplied.",
        "record_grain": "Explicit unit of observation: invoice_payment_accounting_line.",
        "service_period": "Not supplied by the accounting workbook, therefore blank.",
        "geography_status": "Documents absent OD and service-area fields.",
        "source_paid_amount_cell": "Exact original Paid Amount cell.",
        "request_id": "Government request reference printed on the supplied correspondence.",
        "event_id": "Stable hash of request reference, printed message timestamp and event type.",
        "event_datetime_as_printed": "ISO-normalized printed message timestamp. Source time zone is unconfirmed.",
        "event_timezone": "Explicitly not stated in the supplied document.",
        "actor_role": "Requesting party or NYS DOH. Personal names and contact details are excluded.",
        "event_type": "Historical request workflow event category.",
        "target_processing_date": "Agency processing/determination target as stated in that historical message, not a guaranteed data-delivery date.",
        "event_summary": "Evidence-grounded description of the historical request event.",
        "data_received_status_in_supplied_package": "The provided DOH file contains request correspondence only.",
        "source_page": "One-based PDF page containing the supporting event statement.",
        "event_header_page": "One-based PDF page containing the associated dated message header.",
        "evidence_excerpt": "Short exact source phrase after whitespace normalization, verified against the PDF text.",
        "issue_id": "Stable issue key.",
        "issue_type": "Specific workbook discrepancy category.",
        "source_location": "Source worksheet cells or searched range supporting the issue.",
        "observed_value": "Value observed in detail records or blank for absent entry.",
        "comparison_value": "Source summary/control value or description of the comparison evidence.",
        "affected_pdf": "Original PDF omitted from the supplied contract summary detail, where relevant.",
        "description": "Explanation of the discrepancy and its consequence for downstream analysis.",
        "source_archive": "Absolute path to the unmodified user-supplied ZIP archive used for extraction.",
        "archive_sha256": "SHA-256 digest of the complete supplied ZIP archive.",
        "archive_member": "Exact file path inside that ZIP archive.",
        "file_bytes": "Uncompressed source member size in bytes.",
    }
    table_schemas = {
        "annual_service_records.csv": ("One observed program × source category × fiscal year", ["annual_record_id"]),
        "annual_programs.csv": ("One exact source program label × source category", ["program_id"]),
        "annual_program_year_panel.csv": ("One program × each FY2023-FY2026, including explicit missing combinations", ["program_year_id"]),
        "annual_service_summary.csv": ("One fiscal year × source program category", ["fiscal_year", "program_type"]),
        "ctp_payment_records.csv": ("One original invoice-payment accounting line", ["payment_line_id"]),
        "foil_request_events.csv": ("One dated message event in the supplied DOH request history", ["event_id"]),
        "foil_workbook_issues.csv": ("One explicitly verified contract-workbook discrepancy", ["issue_id"]),
        "foil_source_files.csv": ("One unique supplementary source file in the archive", ["source_id"]),
    }
    numeric_integers = {"fiscal_year", "source_row", "reported_programs", "payment_calendar_year", "source_page", "event_header_page", "file_bytes"}
    numeric_measures = {"adjusted_service_units", "visible_summary_value_raw", "merchandise_amount", "paid_amount"}
    dictionary_rows = []
    for table, rows in tables.items():
        grain, key = table_schemas[table]
        keys = [tuple(row[field] for field in key) for row in rows]
        assert len(keys) == len(set(keys)), (table, "duplicate primary key")
        for field in rows[0]:
            assert field in definitions, (table, "missing field definition", field)
            values = [row[field] for row in rows]
            dtype = "integer" if field in numeric_integers else "decimal" if field in numeric_measures else "text"
            dictionary_rows.append({
                "table": table,
                "grain": grain,
                "primary_key": "|".join(key),
                "field": field,
                "storage_type": dtype,
                "blank_count": sum(value is None or value == "" for value in values),
                "definition": definitions[field],
            })
    write_csv(args.audit / "data_dictionary.csv", dictionary_rows)

    checks = {
        "source_archive_sha256": archive_hash,
        "source_workbooks_unchanged": True,
        "table_rows": {name: len(rows) for name, rows in tables.items()},
        "annual_unique_natural_keys": len(raw_keys),
        "annual_reported_program_labels": len(program_rows),
        "annual_null_panel_observations": sum(row["adjusted_service_units"] == "" for row in panel),
        "annual_visible_zero_without_raw_observation": len(missing_zero_cells),
        "annual_visible_zero_cells": missing_zero_cells,
        "annual_sums_by_year": year_totals,
        "annual_program_counts_by_year": dict(Counter(row["fiscal_year"] for row in annual_records)),
        "annual_visible_summary_reconciliation": "All six FY2023-FY2025 category totals match visible control cells",
        "annual_sheet_states": {sheet.title: sheet.sheet_state for sheet in annual_book},
        "ctp_unique_invoice_values_in_source": len(set(invoice_keys)),
        "ctp_distinct_payment_references_in_source": len(set(payment_references)),
        "ctp_paid_amount_sum_currency_unspecified": str(amount_total),
        "ctp_account_record_counts": dict(Counter(row["account_description"] for row in payment_rows)),
        "ctp_account_paid_amounts_currency_unspecified": {key: str(value) for key, value in account_totals.items()},
        "ctp_merchandise_paid_agreement": "All rows agree; measures must not be added together",
        "dfta_missing_pdf_count": len(absent_files),
        "dfta_missing_pdfs": absent_files,
        "dfta_detail_amount": str(detail_amount),
        "dfta_summary_amount": str(summary_amount),
        "doh_event_count": len(event_rows),
        "doh_latest_supplied_processing_target": "2027-01-01",
        "scope_notes": [
            "Program labels identify programs, not unique legal providers or physical facilities.",
            "Annual values retain the source Adjusted_Service_Units metric; passenger versus vehicle/ride basis is unconfirmed.",
            "FY2026 is present only in hidden source sheets; completeness is unconfirmed.",
            "Absent annual records remain null even where the presentation worksheet shows zero.",
            "CTP line count and amounts are accounting evidence; trip count, service dates, OD, wheelchair use and currency are not supplied.",
            "Invoice numbers, supplier codes, check references and personal contacts are omitted from the analytic exports.",
            "DOH milestone dates are historical processing targets; the correspondence does not establish receipt of trip data.",
        ],
    }
    (args.audit / "validation.json").write_text(json.dumps(checks, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({key: value for key, value in checks.items() if key not in ["annual_visible_zero_cells", "scope_notes"]}, indent=2))


if __name__ == "__main__":
    main()
