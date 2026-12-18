"""Portable, Aging-only reproduction adapter prepared on 2026-11-18.

The recovered original scripts are in ../original_scripts. This adapter is new:
it removes machine-specific paths and unrelated CTG/DOH processing. The source
archive, not the reference workbook, supplies the data. No LLM/API/OCR call is
made by this program. Some historical renewal interpretations remain explicit
rules in regenerate_inputs.py; see README.md before applying to other files.
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import hashlib
import importlib.util
import io
import json
import re
import subprocess
import sys
from datetime import datetime
from itertools import zip_longest
from pathlib import Path
from zipfile import ZipFile

import openpyxl
import pdfplumber
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter

PACKAGE = Path(__file__).resolve().parents[1]
LEGACY = PACKAGE / 'src' / 'legacy'
if str(LEGACY) not in sys.path:
    sys.path.insert(0, str(LEGACY))


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def read_csv(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def write_csv(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        raise ValueError(f'No records: {path.name}')
    with path.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def save_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding='utf-8')


def select(row, fields):
    return {key: row[key] for key in fields.split()}


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, LEGACY / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def prepare_sources(archive, output):
    """Extract only verified Aging inputs. Reject different source revisions."""
    archive, output = Path(archive).resolve(), Path(output).resolve()
    if not archive.is_file():
        raise FileNotFoundError(f'Place the original FOIL ZIP in inputs, or set ARCHIVE: {archive}')
    manifest = json.loads((PACKAGE / 'reviewed_inputs/source_manifest.json').read_text(encoding='utf-8'))
    source_dir = output / 'work' / 'sources' / 'aging-20261020' / 'Department of Aging'
    source_dir.mkdir(parents=True, exist_ok=True)
    verified = []
    with ZipFile(archive) as zipped:
        for record in manifest:
            name = record['filename']
            if Path(name).name != name:
                raise ValueError(f'Unexpected source filename: {name}')
            matches = [m for m in zipped.namelist()
                       if '/Department of Aging/' in '/' + m.replace('\\', '/')
                       and m.replace('\\', '/').endswith('/' + name)]
            if len(matches) != 1:
                raise ValueError(f'Expected exactly one Aging member {name}; found {len(matches)}')
            data = zipped.read(matches[0])
            digest = hashlib.sha256(data).hexdigest()
            if digest != record['sha256']:
                raise ValueError(f'Source revision is not supported without review: {name}')
            target = source_dir / name
            if not target.exists() or sha256(target) != digest:
                target.write_bytes(data)
            verified.append({'filename': name, 'archive_member': matches[0], 'sha256': digest})
    save_json(output / 'audit/source_validation.json', {
        'archive_sha256': sha256(archive), 'verified_files': verified,
        'scope': '127 Aging PDFs and 2 Aging source workbooks; no DOH, MTA, TLC or NYC H+H observations.'})
    return source_dir


def build_contract_tables(source_dir, output):
    """Re-extract key pages, then apply the recovered normalization rules."""
    from regenerate_inputs import regenerate
    output = Path(output)
    cache = output / 'work' / 'regenerated_inputs'
    cache.mkdir(parents=True, exist_ok=True)
    # Page locations are metadata only; measured values are reread from PDFs.
    regenerate(Path(source_dir), cache, page_manifest=PACKAGE / 'reviewed_inputs/page_manifest.json')
    aging = load_module('recovered_build_aging', 'build_aging.py')
    root = output / 'work'
    with contextlib.redirect_stdout(io.StringIO()) as log:
        tables, validation = aging.build(root, output / 'raw_csv', cache, output / 'audit/aging')
    (output / 'audit/aging_build_log.txt').write_text(log.getvalue(), encoding='utf-8')
    return {key: len(value) for key, value in tables.items()}


def refine_contract_tables(source_dir, output):
    """Retain the original v2 field definitions and exact source-filename join."""
    source_dir, output = Path(source_dir), Path(output)
    raw, dest = output / 'raw_csv', output / 'csv'
    source_book = source_dir / 'DFTA_Contracts_Summary.xlsx'
    book = openpyxl.load_workbook(source_book, read_only=True, data_only=True)
    sheet = book['DFTA Contracts']
    summary = {}
    for rn in range(4, 125):
        key = str(sheet.cell(rn, 21).value)
        if key in summary:
            raise ValueError(f'Duplicate summary filename: {key}')
        summary[key] = {'principal_address': sheet.cell(rn, 17).value or '',
                        'dfta_pin': sheet.cell(rn, 18).value or '',
                        'epin': sheet.cell(rn, 19).value or '',
                        'agency_contract_number': sheet.cell(rn, 20).value or '',
                        'source_summary_row': rn}
    book.close()
    master, missing = [], []
    contract_fields = ('contract_id provider_id program_id document_family provider_name_raw government_party '
        'service_scope contract_start contract_end appendix_start appendix_end term_conflict_flag '
        'listed_renewal_start listed_renewal_end renewal_execution_status current_service_status '
        'payment_ceiling_usd budget_table_total_usd budget_annual_sum_usd lower_labeled_budget_total_usd '
        'budget_conflict_flag budget_scope currency service_area_raw service_area_page '
        'transportation_plan_status term_source_page source_file source_sha256')
    for row in read_csv(raw / 'aging_contracts.csv'):
        record = select(row, contract_fields)
        joined = summary.get(row['source_file'])
        if not joined:
            missing.append(row['source_file'])
        record.update(joined or {k: '' for k in ['principal_address', 'dfta_pin', 'epin', 'agency_contract_number', 'source_summary_row']})
        record.update(summary_join_status='exact_pdf_filename_match' if joined else 'not_in_summary_detail',
            address_verification_status='summary_only_not_site_verified' if joined else 'not_supplied_by_summary',
            source_summary_file=source_book.name if joined else '',
            source_summary_sha256=sha256(source_book) if joined else '')
        master.append(record)
    assert len(master) == 125 and len(missing) == 4
    index = {r['contract_id']: r for r in master}
    write_csv(dest / 'aging_contracts.csv', master)
    budgets = read_csv(raw / 'aging_annual_budgets.csv')
    for row in budgets:
        row['source_sha256'] = index[row['contract_id']]['source_sha256']
    write_csv(dest / 'aging_annual_budgets.csv', budgets)
    # These are interpretation rules from the cited RFPs, not discovered units.
    definitions = {
        'OAC_TRANSPORTATION_COMBINED': ('person_one_way_service_unit', 'OAC-NORC_RFP_4.14.21_Final_Version.pdf', '57-58'),
        'INDIVIDUAL_RIDES': ('person_one_way_ride', 'Transportation_RFP_2023.pdf', '4;33;41'),
        'GROUP_RIDES': ('group_one_way_ride_min_5_people', 'Transportation_RFP_2023.pdf', '4;14;33;41'),
        'TRAN_RENEWAL_UNDEFINED': ('undefined_original_contract_reference', '', '')}
    plans = []
    for row in read_csv(raw / 'aging_transportation_plans.csv'):
        record = select(row, 'contract_id fiscal_year service_code service_label_raw planned_units value_status service_components measurement_basis period_coverage source_file pdf_page')
        unit, source, pages = definitions[record['service_code']]
        record.update(unit_type=unit, comparable_unit_group=record['service_code'],
                      unit_definition_source=source, unit_definition_pdf_pages=pages,
                      source_sha256=index[record['contract_id']]['source_sha256'])
        plans.append(record)
    write_csv(dest / 'aging_transportation_plans.csv', plans)
    areas = read_csv(raw / 'aging_service_area_bridge.csv')
    for row in areas:
        row['service_area_id'] = 'AGING_AREA_' + hashlib.sha256((row['contract_id'] + '|' + row['borough'] + '|' + row['community_district']).encode()).hexdigest()[:16]
        row['source_sha256'] = index[row['contract_id']]['source_sha256']
    write_csv(dest / 'aging_service_areas.csv', areas)
    save_json(output / 'audit/summary_join.json', {'matched': 121, 'missing_summary_files': missing,
        'office_addresses_are_not_verified_sites': True})
    return {'contracts': len(master), 'service_plans': len(plans), 'service_area_links': len(areas)}


def extract_annual_workbook(source_dir, output):
    """Read the sponsor's hidden raw sheet, not infer trips from contracts."""
    source = Path(source_dir) / 'Annual_rides_by_volume.xlsx'
    book = openpyxl.load_workbook(source, data_only=True)
    raw, visible = book['OAC and Transportation Service'], book['Contracted Provider']
    assert [raw.cell(5, c).value for c in range(12, 16)] == ['NYC_Fiscal_Year', 'sf_program_type_name', 'sf_name', 'Adjusted_Service_Units']
    facts, programs, lineage = {}, {}, []
    for rn in range(6, raw.max_row + 1):
        fy, kind, label, units = [raw.cell(rn, c).value for c in range(12, 16)]
        if all(v is None for v in [fy, kind, label, units]):
            continue
        assert re.fullmatch(r'FY\d{4}', fy) and isinstance(units, (int, float)) and units >= 0
        year = int(fy[2:])
        pid = 'prg_' + hashlib.sha256(json.dumps((kind, label), ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()[:16]
        assert (pid, year) not in facts
        programs[pid] = (kind, label)
        facts[pid, year] = (units, f'O{rn}')
        lineage.append({'program_id': pid, 'fiscal_year': year, 'value': units,
                        'source_sheet': raw.title, 'source_cell': f'O{rn}', 'source_sha256': sha256(source)})
    displayed = {}
    for rn in range(3, visible.max_row):
        for col, year in [(2, 2023), (3, 2024), (4, 2025)]:
            displayed[visible.cell(rn, 1).value, year] = visible.cell(rn, col).value
    rows = []
    for pid, (kind, label) in sorted(programs.items(), key=lambda item: item[1]):
        record = {'program_id': pid, 'program_type': kind, 'program_label_raw': label}
        for year in range(2023, 2027):
            record[f'fy{year}_units'] = facts.get((pid, year), ('', ''))[0]
        for year in range(2023, 2027):
            fact = facts.get((pid, year))
            value = displayed.get((label, year))
            if fact and value is not None:
                assert value == fact[0]
            record[f'fy{year}_status'] = 'reported_raw_record' if fact else 'raw_record_absent_displayed_zero' if value == 0 else 'raw_record_absent'
            record[f'fy{year}_source_cell'] = fact[1] if fact else ''
        record.update(fy2026_scope='hidden_sheet_completeness_unconfirmed',
            unit_type='adjusted_service_units_definition_unconfirmed', provider_geography_link='not_verified',
            source_file=source.name, source_sheet=raw.title, source_sha256=sha256(source))
        rows.append(record)
    assert len(rows) == 134
    assert sum(r[f'fy{y}_units'] == '' for r in rows for y in range(2023, 2027)) == 63
    write_csv(Path(output) / 'csv/annual_service_by_program.csv', rows)
    write_csv(Path(output) / 'audit/annual_source_cells.csv', lineage)
    book.close()
    return {'programs': len(rows), 'missing_program_years_preserved': 63}


def extract_rfp_tables(source_dir, output):
    """Use recovered fixed-page, fixed-layout extractors for this RFP only."""
    source_dir, output = Path(source_dir), Path(output)
    directory = load_module('recovered_directory', 'build_directory.py')
    rows, evidence = directory.extract(source_dir / 'Transportation_RFP_2023.pdf')
    assert len(rows) == 80
    write_csv(output / 'csv/oac_transport_directory.csv', rows)
    save_json(output / 'audit/directory_extraction_evidence.json', evidence)
    geography = load_module('recovered_geography', 'extract_rfp_geography.py')
    with pdfplumber.open(source_dir / 'Transportation_RFP_2023.pdf') as pdf:
        tables = {page: pdf.pages[page - 1].extract_tables() for page in geography.PAGE_BOROUGH}
    crosswalk, districts = geography.extract_geography(tables)
    write_csv(output / 'csv/zip_cd_crosswalk.csv', crosswalk)
    write_csv(output / 'audit/community_district_reference.csv', districts)
    return {'directory_entries': len(rows), 'zip_cd_associations': len(crosswalk)}


def run_legacy(script, output):
    result = subprocess.run([sys.executable, str(LEGACY / script), '--package', str(Path(output).resolve())],
                            text=True, encoding='utf-8', errors='replace', capture_output=True)
    log = result.stdout + result.stderr
    (Path(output) / 'audit' / (script + '.log')).write_text(log, encoding='utf-8')
    if result.returncode:
        raise RuntimeError(f'{script} failed:\n{log[-5000:]}')
    return result.stdout.strip()


def export_workbook(output):
    """New portable Python exporter; original exporter was artifact-tool JS.

    Preserve cell values/types, table order and English headers. Formatting is
    intentionally not claimed to be byte-identical to the original workbook.
    """
    output = Path(output)
    payload = json.loads((output / 'metadata/workbook_payload.json').read_text(encoding='utf-8'))
    book = openpyxl.Workbook()
    book.remove(book.active)
    for index, data in enumerate(payload, 1):
        sheet = book.create_sheet(data['sheet_name'])
        sheet.append(data['headers'])
        for row in data['rows']:
            values = [datetime.strptime(value, '%Y-%m-%d') if value and typ == 'date' else value
                      for value, typ in zip(row, data['types'])]
            sheet.append(values)
        sheet.freeze_panes = 'A2'
        sheet.sheet_view.showGridLines = False
        for cell in sheet[1]:
            cell.font = Font(name='Arial', size=10, bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='243E55')
            cell.alignment = Alignment(wrap_text=True, vertical='center')
        sheet.row_dimensions[1].height = 45
        for j, (field, typ) in enumerate(zip(data['fields'], data['types']), 1):
            width = 46 if re.search(r'name|address|scope|status|source_file|basis|purpose', field) else 25
            sheet.column_dimensions[get_column_letter(j)].width = width
            for row in sheet.iter_rows(min_row=2, min_col=j, max_col=j):
                cell = row[0]
                cell.font = Font(name='Arial', size=10)
                cell.alignment = Alignment(wrap_text=True, vertical='top')
                cell.number_format = 'yyyy-mm-dd' if typ == 'date' else '#,##0' if typ == 'integer' else '#,##0.00' if typ == 'number' else '@'
        for rn in range(2, sheet.max_row + 1):
            sheet.row_dimensions[rn].height = 48
        table = Table(displayName=f'Dataset{index}', ref=sheet.dimensions)
        table.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
        sheet.add_table(table)
    path = output / 'Dollaride_Capstone_Dataset_Reproduced.xlsx'
    book.save(path)
    return path


def compare_workbooks(actual, reference):
    """Independent regression check; neither workbook supplies extraction input."""
    actual, reference = Path(actual), Path(reference)
    a = openpyxl.load_workbook(actual, read_only=True, data_only=True)
    b = openpyxl.load_workbook(reference, read_only=True, data_only=True)
    mismatches, profiles, compared = [], [], 0
    if a.sheetnames != b.sheetnames:
        mismatches.append({'issue': 'worksheet names/order differ'})
    for name in b.sheetnames:
        if name not in a.sheetnames:
            continue
        rows_a, rows_b = list(a[name].values), list(b[name].values)
        sheet_diff = 0
        for rn, (left, right) in enumerate(zip_longest(rows_a, rows_b, fillvalue=()), 1):
            for col, (u, v) in enumerate(zip_longest(left, right, fillvalue=None), 1):
                compared += 1
                if u != v:
                    sheet_diff += 1
                    mismatches.append({'sheet': name, 'cell': f'{get_column_letter(col)}{rn}', 'actual': str(u), 'reference': str(v)})
        profiles.append({'sheet': name, 'data_rows': len(rows_a)-1, 'columns': len(rows_a[0]), 'different_cells': sheet_diff})
    a.close(); b.close()
    return {'comparison_passed': not mismatches, 'cells_compared_including_headers': compared,
            'sheets': profiles, 'mismatches': mismatches, 'actual_sha256': sha256(actual),
            'reference_sha256': sha256(reference),
            'meaning': 'Reproduction equivalence, not independent proof that every original source interpretation is correct.'}


def run_all(archive, output, reference=None):
    output = Path(output).resolve()
    for name in ['csv', 'raw_csv', 'audit', 'metadata']:
        (output / name).mkdir(parents=True, exist_ok=True)
    print('1/7 Verify and stage original Aging sources.', flush=True)
    source = prepare_sources(archive, output)
    print('2/7 Re-extract contract key pages and normalize records.', flush=True)
    build_contract_tables(source, output)
    print('3/7 Join the sponsor summary and preserve service definitions.', flush=True)
    refine_contract_tables(source, output)
    print('4/7 Read the sponsor annual-service workbook.', flush=True)
    extract_annual_workbook(source, output)
    print('5/7 Extract the RFP directory and ZIP/CD associations.', flush=True)
    extract_rfp_tables(source, output)
    print('6/7 Select project fields and export the English workbook.', flush=True)
    run_legacy('curate_analysis.py', output)
    run_legacy('assemble_dataset.py', output)
    workbook = export_workbook(output)
    print('7/7 Compare reconstructed cells with the supplied workbook.', flush=True)
    reference = Path(reference) if reference else PACKAGE / 'reference/Dollaride_Capstone_Dataset_EN.xlsx'
    report = compare_workbooks(workbook, reference)
    save_json(output / 'audit/reproduction_check.json', report)
    if not report['comparison_passed']:
        raise AssertionError(f"Reproduction differs: {len(report['mismatches'])} cells; see audit/reproduction_check.json")
    print(f"PASS: {report['cells_compared_including_headers']} cells compared; {workbook}", flush=True)
    return workbook, report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=PACKAGE / 'outputs')
    parser.add_argument('--reference', type=Path)
    args = parser.parse_args()
    run_all(args.archive, args.output, args.reference)
