"""Regenerate the three Aging extraction caches from the original source files.

This is an adapter around the unmodified historical extraction scripts shipped
in ``original_scripts``. PDF values are extracted again. The optional reviewed
page manifest contains only SHA-256 hashes and page locations, never measured
values. With that manifest, OAC extraction reads key pages rather than every
page of each long agreement. Transportation contracts are read in full.

The source-specific manual renewal values and the W19 page rule in the original
algorithms are preserved and disclosed in ``regeneration_audit.json``. This is
a reproduction pipeline for this supplied collection, not a generic parser for
arbitrary future NYC Aging contracts. No OCR is performed.
"""
from __future__ import annotations

import argparse
import ast
import contextlib
import csv
import hashlib
import io
import json
import re
from collections import Counter
from pathlib import Path

import openpyxl
import pypdfium2 as pdfium


PACKAGE = Path(__file__).resolve().parents[1]
SUMMARY_NAME = "DFTA_Contracts_Summary.xlsx"
PATTERNS = [
    ("OACN network contract", r"Older Adult Center Network\s*\(OACN\)\s*Scope of Services"),
    ("OAC contract", r"Older Adult Centers?\s*\(OAC\)\s*(?:Program\s*)?Scope of Services"),
    ("Transportation contract", r"(?:NYC Aging\s+)?Transportation Program\s+Scope of Services"),
    ("Transportation renewal contract", r"SENIOR TRANSPORTATION PROGRAM"),
]


def _write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _run_original(path, overrides):
    """Execute an exact shipped script, replacing only its path/input globals.

    The source file is not modified. Removing these top-level assignments from
    the in-memory AST prevents its absolute historical paths from being used.
    """
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    tree.body = [node for node in tree.body if not (
        isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id in overrides for t in node.targets)
    )]
    namespace = {"__name__": "__regeneration_adapter__", "__file__": str(path), **overrides}
    log = io.StringIO()
    with contextlib.redirect_stdout(log):
        exec(compile(ast.fix_missing_locations(tree), str(path), "exec"), namespace)
    return namespace, log.getvalue()


def _summary_rows(path):
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = book["DFTA Contracts"]
        headers = [cell.value for cell in sheet[3]][:21]
        required = {"DFTA ID", "Program", "Contractor", "Source File", "Community Districts"}
        if not required.issubset(headers):
            raise ValueError("Unexpected DFTA summary headers; expected row 3, columns A:U.")
        rows = []
        for number, values in enumerate(sheet.iter_rows(min_row=4, max_col=21, values_only=True), 4):
            row = dict(zip(headers, values))
            if not row.get("Source File"):
                continue  # excludes the printed total and empty rows
            row["excel_row"] = number
            rows.append(row)
        if len(rows) != 121:
            raise ValueError(f"Expected the supplied 121 detail rows, found {len(rows)}.")
        return rows
    finally:
        book.close()


def _extract_pdf(path, location, text_dir):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if location and digest != location["sha256"]:
        raise ValueError(f"Page manifest hash mismatch: {path.name}. Do not use stale page positions.")
    doc = pdfium.PdfDocument(str(path))
    try:
        count = len(doc)
        if location:
            metadata = int(location["appendix_metadata_page"])
            plan = int(location["transportation_table_page"])
            selected = sorted({1, 2, 3, 4, 5, metadata, plan, metadata + 1, metadata + 2})
            selected = [p for p in selected if p <= count]
        elif "RFP" in path.name.upper():
            selected = [1]  # reference-only inventory entry; not a contract
        else:
            selected = list(range(1, count + 1))
        pages = [""] * count
        for number in selected:
            pg = doc[number - 1]
            tp = pg.get_textpage()
            try:
                pages[number - 1] = tp.get_text_range()
            finally:
                tp.close()
                pg.close()
    finally:
        doc.close()

    evidence = []
    for number in selected:
        plain = re.sub(r"\s+", " ", pages[number - 1])
        for rank, (family, pattern) in enumerate(PATTERNS):
            match = re.search(pattern, plain, re.I)
            if match:
                evidence.append((rank, family, number, match.group(0)))
    if "RFP" in path.name.upper():
        family, page, excerpt = "RFP reference (not an awarded contract)", 1, path.stem
    elif evidence:
        _, family, page, excerpt = min(evidence)
    else:
        first = " ".join(pages[:4])
        if re.search(r"\d{5}TRAN\w+", first, re.I) and re.search(r"TRAN\s*-?\s*TRANSPORTATION", first, re.I):
            family, page, excerpt = "Transportation renewal contract", 1, "Agency PIN contains TRAN and service table lists TRAN - TRANSPORTATION"
        else:
            raise ValueError(f"Could not verify the document family in freshly extracted text: {path.name}")
    if location and family != ("OACN network contract" if location["family"] == "OACN" else "OAC contract"):
        raise ValueError(f"Manifest family disagrees with the PDF scope title: {path.name}")
    text_path = text_dir / (path.stem + ".txt")
    text_path.write_text("\f".join(pages), encoding="utf-8")
    return {
        "relative_filename": path.name, "pages": count, "file_bytes": path.stat().st_size,
        "sha256": digest, "duplicate_of": "", "filename_program_id": path.name.split("_")[0],
        "family": family, "family_status": "verified_from_freshly_extracted_scope_title",
        "family_evidence_page": page, "family_evidence": excerpt,
        "review_status": "automated_regeneration_no_new_visual_review",
        "extraction_status": "ok_pdfium", "extraction_scope": "all_pages" if len(selected) == count else "selected_pages_only",
        "extracted_physical_pages": selected, "text_file": "contract-text/" + text_path.name,
    }, pages


def regenerate(source_dir, cache_dir, page_manifest=None, original_scripts_dir=None, progress=True):
    """Return paths to regenerated caches; keep every original input unchanged.

    ``source_dir`` is the Department of Aging folder extracted from the supplied
    FOIL ZIP. ``cache_dir`` is a separate generated-output directory. Pass
    ``page_manifest=False`` to scan every OAC page instead of using the shipped
    hash-checked page locator. The annual volume XLSX is not needed by this step.
    """
    source_dir, cache_dir = Path(source_dir).resolve(), Path(cache_dir).resolve()
    if cache_dir == source_dir or source_dir in cache_dir.parents:
        raise ValueError("Use a cache directory outside the original source directory.")
    original_scripts_dir = Path(original_scripts_dir) if original_scripts_dir else PACKAGE / "original_scripts"
    originals = {
        "oac": original_scripts_dir / "contract-findings-20261029/extract_oac_transportation.py",
        "transport": original_scripts_dir / "contract-findings-20261029/extract_transport_contracts.py",
    }
    for path in [source_dir / SUMMARY_NAME, *originals.values()]:
        if not path.is_file():
            raise FileNotFoundError(path)
    if page_manifest is False:
        locations = {}
        locator_path = None
    else:
        locator_path = Path(page_manifest) if page_manifest else PACKAGE / "reviewed_inputs/page_manifest.json"
        locations = json.loads(locator_path.read_text(encoding="utf-8")) if locator_path.is_file() else {}

    pdfs = sorted(source_dir.glob("*.pdf"))
    if len(pdfs) != 127:
        raise ValueError(f"Expected the supplied 127 Aging PDFs, found {len(pdfs)}. Select the Aging subfolder only.")
    cache_dir.mkdir(parents=True, exist_ok=True)
    text_dir = cache_dir / "contract-text"
    text_dir.mkdir(exist_ok=True)
    registry = _summary_rows(source_dir / SUMMARY_NAME)
    with (cache_dir / "contract_rows.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(registry[0]))
        writer.writeheader()
        writer.writerows(registry)
    inventory, candidates = [], []
    oac_registry = {r["Source File"]: r for r in registry if r["Program"] == "Older Adult Center"}
    if len(oac_registry) != 108:
        raise ValueError("Expected 108 OAC/OACN summary rows.")
    for index, path in enumerate(pdfs, 1):
        entry, pages = _extract_pdf(path, locations.get(path.name), text_dir)
        inventory.append(entry)
        if path.name in oac_registry:
            row = oac_registry[path.name]
            candidate_pages = [{"page": number + 1} for number, text in enumerate(pages)
                               if "Service Summary" in text and "Transportation" in text]
            candidates.append({"id": str(row["DFTA ID"]), "source_file": path.name, "candidates": candidate_pages})
        if progress and (index % 20 == 0 or index == len(pdfs)):
            print(f"Fresh PDF extraction: {index}/{len(pdfs)}", flush=True)
    counts = Counter(r["family"] for r in inventory)
    if counts["OAC contract"] + counts["OACN network contract"] != 108 or counts["Transportation contract"] != 9 or counts["Transportation renewal contract"] != 8:
        raise ValueError(f"Unexpected document families: {dict(counts)}")
    _write_json(cache_dir / "contract_inventory.json", inventory)
    _write_json(cache_dir / "oac_candidates.json", candidates)
    _, oac_log = _run_original(originals["oac"], {"ROOT": cache_dir, "BASE": cache_dir, "OUT": cache_dir, "PDFDIR": source_dir})
    transport_namespace, transport_log = _run_original(originals["transport"], {
        "ROOT": cache_dir, "SRC": source_dir, "TXT": text_dir, "OUT": cache_dir, "inventory": inventory,
    })
    # Historical script contained a past visual-review claim. A rerun is not a
    # new visual review; accurately describe this execution in regenerated data.
    transport_path = cache_dir / "transport_contracts.json"
    transport = json.loads(transport_path.read_text(encoding="utf-8"))
    for row in transport:
        row["review_scope"] = "Fresh PDF text extraction using documented historical rules; no new visual review performed by this execution."
    _write_json(transport_path, transport)
    # The auxiliary CSV is not an input to build_aging, but correct its review
    # claim as well so every regenerated artifact states the same scope.
    csv_path = cache_dir / "transport_contracts.csv"
    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields, csv_rows = reader.fieldnames, list(reader)
    for row in csv_rows:
        row["review_scope"] = "Fresh PDF text extraction using documented historical rules; no new visual review performed by this execution."
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(csv_rows)
    oac = json.loads((cache_dir / "oac_transportation.json").read_text(encoding="utf-8"))
    audit = {
        "purpose": "Regenerate measured inputs from original Aging PDFs and the supplied summary workbook",
        "source_dir": str(source_dir), "cache_dir": str(cache_dir),
        "page_manifest": str(locator_path) if locations else None,
        "page_manifest_use": "SHA-256-checked page locations only; no old measured values loaded",
        "document_families": dict(counts), "oac_transportation_statuses": dict(Counter(r["status"] for r in oac)),
        "manual_rules": {
            "renewal_units_FY22_FY23_printed_total": transport_namespace["old_units"],
            "renewal_lower_labeled_budget_totals": transport_namespace["old_subtotals"],
            "renewal_borough_and_district_lists": transport_namespace["old_areas"],
            "renewal_rules_source_pages": "Physical page 2 (service area/term) and page 3 (FY table); historical reviewed transcriptions, not newly inferred values",
            "W19_transportation_table_page": 98,
            "fixed_source_collection": "127 PDFs: 108 OAC/OACN, 9 FY2024-2026 transportation agreements, 8 FY2022-2023 renewals, 2 RFP references; 121 summary detail rows",
            "source_specific_term_constants": {
                "older_renewal_term": ["2021-07-01", "2023-06-30"],
                "new_transportation_term": ["2023-07-01", "2026-06-30"],
                "new_transportation_listed_renewal": ["2026-07-01", "2029-06-30"],
                "OAC_plan_fiscal_year_columns": [2022, 2023, 2024, 2025],
                "verification": "Original new-agreement dates are asserted in PDF text; build_aging independently verifies printed renewal dates and units. Listed renewal dates do not prove execution.",
            },
            "curated_interpretations": "Original script embeds reviewed English summaries of service/eligibility/WAV provisions and constants age 60+, 249 minimum service days, group minimum 5. These are collection-specific interpretations with source-page references, not model-generated conclusions on this rerun. Group rides times 5 is a derived planning minimum, not observed passengers.",
            "rules_scope": "Only the supplied fixed collection; preserve unresolved unit definitions and source conflicts",
        },
        "summary_provenance": "DFTA Contracts sheet: row 3 A:U headers; 121 source-file-bearing detail rows; source row retained. Four earlier renewal PDFs are absent from this summary.",
        "limitations": ["No OCR", "OAC blank/dash/missing rows are not zeros", "Contract plans are historical planned service, not observed rides or current fleet supply", "No new visual review is claimed", "Renewal manual values remain explicit; downstream build_aging independently rechecks their printed plan values"],
        "original_script_sha256": {key: hashlib.sha256(path.read_bytes()).hexdigest() for key, path in originals.items()},
    }
    _write_json(cache_dir / "regeneration_audit.json", audit)
    (cache_dir / "regeneration_log.txt").write_text(oac_log + "\n" + transport_log, encoding="utf-8")
    result = {name: str(cache_dir / name) for name in ["contract_inventory.json", "oac_transportation.json", "transport_contracts.json", "regeneration_audit.json"]}
    if progress:
        print(f"Regenerated 127 inventory entries, {len(oac)} OAC/OACN records and {len(transport)} transportation records.", flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_dir", type=Path)
    parser.add_argument("cache_dir", type=Path)
    parser.add_argument("--page-manifest", type=Path)
    parser.add_argument("--full-scan", action="store_true")
    parser.add_argument("--original-scripts-dir", type=Path)
    args = parser.parse_args()
    regenerate(args.source_dir, args.cache_dir, page_manifest=False if args.full_scan else args.page_manifest,
               original_scripts_dir=args.original_scripts_dir)
