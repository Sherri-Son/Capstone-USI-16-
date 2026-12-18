"""Extract the FY2023 NYC Aging OAC transportation directory from the original RFP.

Only pdfplumber and the Python standard library are needed. The original PDF is
read-only. Geometry is checked against the reviewed 18-page table layout.
"""
import argparse
import collections
import csv
import hashlib
import json
from pathlib import Path
import re

import pdfplumber

PAGES = {
    "Bronx": [68, 69, 70], "Brooklyn": [74, 75, 76, 77, 78],
    "Manhattan": [82, 83, 84, 85], "Queens": [89, 90, 91, 92, 93],
    "Staten Island": [96],
}
EXPECTED_COUNTS = {68:5,69:5,70:3,74:5,75:5,76:5,77:5,78:1,
                   82:4,83:5,84:5,85:5,89:5,90:5,91:5,92:5,93:4,96:3}
FIELDS = ["entry_id", "fiscal_year", "borough", "community_district_raw",
          "program_name", "street_address", "city", "state", "zip_code",
          "directory_average_one_way_rides_per_week", "rides_status",
          "days_hours_raw", "service_purpose_raw", "website", "source_file",
          "pdf_page", "source_row"]

def write_csv(path, rows, fields):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

def remove_phone_lines(text):
    # The source places each phone on its own line. Do not match across line
    # boundaries; that could accidentally absorb a ZIP code.
    result = []
    for line in text.splitlines():
        line = line.strip()
        if re.fullmatch(r"\(?\d{3}\)?[\s.\-]*\d{3}[\s.\-]*\d{4}", line):
            continue
        if line:
            result.append(line)
    return result

def parse_address(text):
    lines = remove_phone_lines(text)
    address_start = next(i for i, line in enumerate(lines) if re.match(r"^\d", line))
    locality = re.fullmatch(r"(.+?)[,\s]+NY(?:\s+(\d{5}))?[;.,\s]*", lines[-1])
    if not locality:
        raise ValueError(f"Unrecognized locality: {lines[-1]!r}")
    program = " ".join(lines[:address_start])
    street = " ".join(lines[address_start:-1])
    return program, street, locality[1].rstrip(", "), "NY", locality[2] or "", lines

def extract(source):
    records, evidence = [], []
    with pdfplumber.open(source) as doc:
        for borough, page_numbers in PAGES.items():
            for page_number in page_numbers:
                page = doc.pages[page_number - 1]
                table = max(page.find_tables(), key=lambda t: (t.bbox[2]-t.bbox[0])*(t.bbox[3]-t.bbox[1]))
                rows = []
                for cell in table.cells:
                    if cell[0] < 100 and cell[2] < 150:
                        cd = (page.crop(cell).extract_text() or "").strip()
                        if re.fullmatch(r"\d+", cd):
                            rows.append((cell, cd))
                rows.sort(key=lambda x: x[0][1])
                assert len(rows) == EXPECTED_COUNTS[page_number], (page_number, len(rows))
                if page_number == 68:
                    edges = [148.3, 299.33, 387.41, 511.57, 626.62, 737.92]
                else:
                    edges = [144.22 if page_number == 78 else 140.98, 312.71,
                             394.46 if page_number == 93 else 398.21, 497.23, 634.84, 744.72]
                for source_row, (cell, cd) in enumerate(rows, 1):
                    cells = [(page.crop((a+.3, cell[1]+.2, b-.3, cell[3]-.2))
                              .extract_text(x_tolerance=2, y_tolerance=3) or "").strip()
                             for a,b in zip(edges,edges[1:])]
                    program, street, city, state, zipcode, safe_lines = parse_address(cells[0])
                    rides_raw = cells[1].strip()
                    if re.fullmatch(r"[\d,]+", rides_raw):
                        rides, status = int(rides_raw.replace(",", "")), "reported_in_directory"
                    elif rides_raw.upper() in ("", "N/A", "NA", "-"):
                        rides, status = "", "not_reported_in_directory"
                    else:
                        raise ValueError((page_number, source_row, rides_raw))
                    website = "" if cells[3].upper() in ("", "N/A", "NA") else "".join(cells[3].split())
                    record = dict(zip(FIELDS, [
                        f"OAC-FY2023-P{page_number:03d}-R{source_row:02d}", 2023,
                        borough, cd, program, street, city, state, zipcode, rides,
                        status, cells[2], cells[4], website, source.name, page_number, source_row]))
                    records.append(record)
                    evidence.append({"entry_id":record["entry_id"], "pdf_page":page_number,
                                     "source_row":source_row, "bbox":[edges[0],cell[1],edges[-1],cell[3]],
                                     "program_address_raw_without_phone":"\n".join(safe_lines),
                                     "rides_raw":rides_raw,"website_raw":cells[3]})
    return records, evidence

DEFINITIONS = {
    "entry_id": ("string", "record", "Stable primary key made from fiscal year, physical PDF page, and 1-based data-row number. Identifies a directory entry, not a legal provider or contract."),
    "fiscal_year": ("integer", "fiscal year", "2023, from the directory's FY2023 title. It does not imply current service availability."),
    "borough": ("string", "borough", "Borough section of the directory; Bronx, Brooklyn, Manhattan, Queens, or Staten Island."),
    "community_district_raw": ("string", "district code", "Community district printed in the row, interpreted with borough. The directory introduction says entries are organized by the CD in which the program serves (PDF p65). This is reported service association, not a precise service boundary, origin-destination record, or proof that every resident can access service."),
    "program_name": ("string", "program/site", "Printed program name with wrapped lines joined by spaces. Source spelling and acronyms retained; not standardized to legal-provider identities."),
    "street_address": ("string", "address", "Printed street-address lines joined by spaces. Ambiguous formatting and duplicated locality text retained. No external validation or geocoding performed."),
    "city": ("string", "locality", "Locality from the final printed address line. Source capitalization retained; may differ from borough name."),
    "state": ("string", "state abbreviation", "State abbreviation explicitly printed in the address (NY)."),
    "zip_code": ("string", "ZIP code", "Five-digit ZIP explicitly printed in the final locality line. Blank means source omitted ZIP; do not infer or treat as zero. Import as text."),
    "directory_average_one_way_rides_per_week": ("integer or null", "one-way rides per week", "Historical directory-reported AVERAGE # OF ONE-WAY RIDES/WEEK. The directory does not provide calculation dates or methodology. This is not independently verified completed-trip microdata, unmet demand, current capacity, or a count of vehicles."),
    "rides_status": ("string", "status", "reported_in_directory when numeric; not_reported_in_directory if blank or N/A. Describes data availability, not current service status."),
    "days_hours_raw": ("string", "printed schedule", "DAYS/HOURS OF OPERATION column, preserving wrapped lines. It is not verified that every listed operating hour has transport service; no daily capacity inferred."),
    "service_purpose_raw": ("string", "service category", "Printed SERVICES OFFERED (MED./SOC.SERV) text, preserving line breaks. Does not establish Medicaid eligibility, wheelchair-accessible service, or AAR participation."),
    "website": ("string", "URL/domain", "Website as printed with line-wrap whitespace removed. Source N/A converted to blank. No URL correction, reachability test, or scheme inference."),
    "source_file": ("string", "filename", "Original source PDF filename. All entries originate in Transportation_RFP_2023.pdf."),
    "pdf_page": ("integer", "physical PDF page", "1-based physical PDF page number for direct source review, not an assumed printed page label."),
    "source_row": ("integer", "data row", "1-based data-row number within that page's directory table, excluding header. Together with source_file and pdf_page uniquely locates source evidence."),
}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("sources/aging-20261020/Department of Aging/Transportation_RFP_2023.pdf"))
    parser.add_argument("--output", type=Path, default=Path("output/Capstone_Dataset_v2_2026-11-05/csv"))
    parser.add_argument("--evidence-dir", type=Path, default=Path("tmp/dataset-v2-20261105/directory"))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    args.evidence_dir.mkdir(parents=True, exist_ok=True)
    records, evidence = extract(args.source)
    assert len(records) == 80
    assert len({r['entry_id'] for r in records}) == 80
    assert len({(r['source_file'],r['pdf_page'],r['source_row']) for r in records}) == 80
    write_csv(args.output / "oac_transport_directory.csv", records, FIELDS)
    dictionary = [{"table":"oac_transport_directory", "grain":"One printed FY2023 OAC transport directory entry",
                   "primary_key":"entry_id", "field":field,"storage_type":DEFINITIONS[field][0],
                   "blank_count":sum(r[field]=="" for r in records),"unit":DEFINITIONS[field][1],
                   "definition":DEFINITIONS[field][2]} for field in FIELDS]
    write_csv(args.evidence_dir / "oac_transport_directory_dictionary.csv", dictionary, list(dictionary[0]))
    issues = [
        ("ALL","historical_directory","FY2023 directory; current operation, trips and capacity are unverified.",65),
        ("ALL","excluded_service_type","Intro explicitly excludes NYC Aging-funded stand-alone transportation programs; this is not a complete NYC transportation-provider census.",65),
        ("ALL","rides_method_unknown","No calculation period or method is provided for row-level average weekly one-way rides; no reconstruction of realized trips or seasonal demand.",65),
        ("ALL","reported_cd_not_complete_coverage","Intro says programs are listed by the CD in which they serve. This is documented service association, not a precise service boundary, full population coverage, or proof of unmet need in absent districts.",65),
        ("ALL","no_wav_flag","No vehicle, wheelchair-accessibility, EV, passenger eligibility or real-time capacity fields appear in directory rows.",68),
        ("ALL","hours_not_transport_availability","Header says days/hours of operation; continuous transport availability across those hours is not established.",68),
        ("OAC-FY2023-P083-R02","zip_missing_in_source","Goddard Riverside LSNC row has New York, NY with no ZIP. CSV remains blank.",83),
        ("OAC-FY2023-P089-R01","ambiguous_street_format","Street printed as 23-1131 Road; preserved, needs address verification before geocoding.",89),
        ("OAC-FY2023-P091-R03","ambiguous_street_format","Street printed as 21200 23rd Avenue; preserved without inserting a hyphen.",91),
        ("OAC-FY2023-P092-R04","repeated_locality_in_street","Street line already includes Jamaica NY 11433 and final locality repeats Jamaica, NY 11433; full street text retained, no deduced address correction.",92),
        ("OAC-FY2023-P076-R04","name_spelling_preserved","Source uses JCCGSI, while adjacent program uses JCCGCI; retained as printed, not unified.",76),
        ("OAC-FY2023-P090-R04","name_spelling_preserved","Source uses QHC Forest Hills, while another program uses QCH; retained as printed, not unified.",90),
        ("ALL","website_normalization","N/A converted to blank and wrapped URL whitespace removed. Links are unverified; source URL spelling retained.",68),
    ]
    issues = [dict(zip(["entry_id","issue_code","details","pdf_page"],i)) for i in issues]
    write_csv(args.evidence_dir / "oac_transport_directory_quality_issues.csv", issues, list(issues[0]))
    validation = {
        "table":"oac_transport_directory", "source_file":args.source.name,
        "source_sha256":hashlib.sha256(args.source.read_bytes()).hexdigest(),
        "row_count":len(records),"expected_row_count":80,"unique_entry_ids":80,
        "rows_by_borough":dict(collections.Counter(r["borough"] for r in records)),
        "rows_by_pdf_page":dict(collections.Counter(r["pdf_page"] for r in records)),
        "source_pages":[p for pages in PAGES.values() for p in pages],
        "blank_counts":{f:sum(r[f]=="" for r in records) for f in FIELDS},
        "reported_rides_all_numeric":all(isinstance(r["directory_average_one_way_rides_per_week"],int) for r in records),
        "no_contact_fields":not any('phone' in f or 'email' in f for f in FIELDS),
        "visual_review":"Page renders and extraction-grid overlays are reviewed separately; see visual_review.json when present.",
        "checks_passed":True,
    }
    for name,obj in [("oac_transport_directory_evidence.json",evidence),("oac_transport_directory_validation.json",validation)]:
        (args.evidence_dir/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(validation,ensure_ascii=False,indent=2))

if __name__ == "__main__":
    main()
