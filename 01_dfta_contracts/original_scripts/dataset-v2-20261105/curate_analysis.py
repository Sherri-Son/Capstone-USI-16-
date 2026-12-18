"""Select project-relevant analysis records; preserve full extraction separately."""
from pathlib import Path
import argparse,csv,json,hashlib,re

ap=argparse.ArgumentParser();ap.add_argument('--package',type=Path,required=True);a=ap.parse_args();p=a.package.resolve()
out=p/'analysis_csv';out.mkdir(exist_ok=True)
def read(name):
    with (p/'csv'/name).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write(name,rows,fields):
    with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(rows)
contracts=read('aging_contracts.csv');lookup={r['contract_id']:r for r in contracts}
specs={
'aging_contracts.csv':'program_id provider_name_raw document_family service_scope service_area_raw contract_start contract_end term_conflict_flag current_service_status contract_id provider_id government_party principal_address address_verification_status listed_renewal_start listed_renewal_end renewal_execution_status transportation_plan_status source_file term_source_page source_summary_file',
'aging_transportation_plans.csv':'contract_id fiscal_year service_code planned_units value_status unit_type comparable_unit_group measurement_basis period_coverage source_file pdf_page',
'aging_service_areas.csv':'contract_id borough community_district borocd geography_basis measure_allocation service_area_id source_file pdf_page',
'annual_service_by_program.csv':'program_label_raw program_type fy2023_units fy2024_units fy2025_units fy2026_units program_id fy2023_status fy2024_status fy2025_status fy2026_status fy2026_scope unit_type provider_geography_link source_file source_sheet',
'oac_transport_directory.csv':'program_name borough community_district_raw borocd street_address city state zip_code directory_average_one_way_rides_per_week fiscal_year days_hours_raw service_purpose_raw website rides_status entry_id source_file pdf_page source_row',
'zip_cd_crosswalk.csv':'zip_code borocd borough community_district source_document_year source_asterisk postal_validation_status full_zip_containment_verified districts_per_zip_in_this_source relationship_basis crosswalk_id source_document source_pdf_page',
}
records=[]
for name,fieldstr in specs.items():
    rows=read(name)
    if name=='oac_transport_directory.csv':
        b={'Manhattan':'1','Bronx':'2','Brooklyn':'3','Queens':'4','Staten Island':'5'}
        for r in rows:
            assert re.fullmatch(r'\d{1,2}',r['community_district_raw'])
            r['borocd']=b[r['borough']]+r['community_district_raw'].zfill(2)
    fields=fieldstr.split();assert all(all(k in r for k in fields) for r in rows)
    write(name,rows,fields);records.append({'file':name,'records':len(rows),'fields':len(fields),'source_file':name})
budgets=[]
for r in read('aging_annual_budgets.csv'):
    c=lookup[r['contract_id']]
    if c['document_family'] not in ['TRANSPORTATION','TRANSPORTATION_RENEWAL']:continue
    budgets.append({**r,'provider_name_raw':c['provider_name_raw'],'document_family':c['document_family']})
assert len(budgets)==43 and len({r['contract_id'] for r in budgets})==17
fields='provider_name_raw document_family fiscal_year budget_usd period_start period_end period_coverage contract_id currency measurement_basis term_conflict_flag source_file pdf_page'.split()
write('transportation_budgets.csv',budgets,fields);records.append({'file':'transportation_budgets.csv','records':len(budgets),'fields':len(fields),'source_file':'aging_annual_budgets.csv','filter':'Contract document_family in TRANSPORTATION or TRANSPORTATION_RENEWAL'})
decisions={
 'core_tables':records,
 'selection_rule':'Keep variables that identify historical service providers, documented coverage, transportation service targets, reported annual service volumes, historical program locations or transport-specific funding.',
 'excluded_from_main':{
   'CTP payments':'Accounting lines lack trip counts and origins/destinations; no defensible spatial or per-trip denominator.',
   'CTG fares and maps':'Historical car-service pricing, largely sedan service; not current AAR/NEMT/WAV operating prices or verified service geography.',
   'DOH events and general contract terms':'Workflow/background rather than analysis observations.',
   'Historical RFP priority/statistics/procurement':'Context only; no current neighborhood demand or supply measurement.',
   'OAC/OACN budgets':'432 rows fund multiple services and cannot isolate transportation spending.',
 },
 'derived_fields':{'oac_transport_directory.borocd':'Borough code (Manhattan 1, Bronx 2, Brooklyn 3, Queens 4, Staten Island 5) plus the two-digit reported service Community District. Service association, not geocoded address location.'},
 'source_integrity':'Full CSV extraction and source lineage retained in csv and metadata; analysis selection does not alter original files.'
}
(p/'metadata/analysis_selection.json').write_text(json.dumps(decisions,indent=2),encoding='utf-8')
print(json.dumps(records))
