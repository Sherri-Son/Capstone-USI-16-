"""Build English source-backed RFP geography, historical statistics and bid targets.

Source PDFs remain unchanged. Requires pdfplumber and pypdf. Physical PDF page numbers
are one-based. All values are historical source statements, not current demand estimates.
"""
from pathlib import Path
import argparse
import csv
import hashlib
import json
import re
from collections import Counter
import pdfplumber
from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEFAULT_SOURCE_DIR = ROOT / 'sources/aging-20261020/Department of Aging'
DEFAULT_OUTPUT = ROOT / 'output/Capstone_Dataset_v2_2026-11-05'
FILES = {
    'transport': ('Transportation_RFP_2023.pdf', '4cf937e14842f041212806fcf71cf87008b2afaa6d04a7a92dd8e224353f60fd', 2023),
    'oac': ('OAC-NORC_RFP_4.14.21_Final_Version.pdf', '409eaa2f0b6e146a589cce5cf17fb3dbf1135fb213a166c09d1f42002bd6cbee', 2021),
}
BOROUGH_CODE = {'Manhattan': 1, 'Bronx': 2, 'Brooklyn': 3, 'Queens': 4, 'Staten Island': 5}
PAGE_BOROUGH = {67:'Bronx',72:'Brooklyn',73:'Brooklyn',80:'Manhattan',81:'Manhattan',87:'Queens',88:'Queens',95:'Staten Island'}

def clean(value):
    return re.sub(r'\s+', ' ', value or '').strip()

def number(value):
    if value is None or value.strip() in ['', 'N/A']:
        return None
    return int(re.sub(r'[^0-9]', '', value))

def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8-sig') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

def provenance(key, page, row):
    filename, digest, year = FILES[key]
    return dict(source_document=filename, source_document_year=year, source_pdf_page=page,
                source_row=row, source_sha256=digest)

def borocd(borough, district):
    return f'{BOROUGH_CODE[borough]}{district:02d}'

def extract_geography(tables):
    crosswalk, districts = [], []
    for page, borough in PAGE_BOROUGH.items():
        raw_rows = tables[page][0]
        for row_position, row in enumerate(raw_rows, 1):
            if not row[0] or not row[0].strip().isdigit():
                continue
            district = int(row[0]); key = borocd(borough, district)
            labels = re.findall(r'\b\d{5}\*?', row[1])
            assert labels, (page, row)
            base = dict(borocd=key, borough=borough, community_district=district,
                communities_as_printed=clean(row[2]), **provenance('transport',page,f'Community District {district}'))
            districts.append(dict(**base, zip_labels_as_printed=clean(row[1]), listed_zip_count=len(labels)))
            for position, label in enumerate(labels, 1):
                zipcode = label.rstrip('*')
                crosswalk.append(dict(crosswalk_id=f'ZIPCD2023_{key}_{zipcode}', **base,
                    zip_code=zipcode, zip_label_as_printed=label, source_asterisk=label.endswith('*'),
                    zip_position_in_source_row=position, relationship_basis='listed_in_2023_directory',
                    postal_validation_status='suspect_source_value_unverified' if zipcode=='11389' else 'not_independently_validated',
                    source_note='Printed value 11389 preserved without correction; verify before postal or spatial matching.' if zipcode=='11389' else '',
                    full_zip_containment_verified=False))
    occurrences = Counter(row['zip_code'] for row in crosswalk)
    for row in crosswalk:
        row['districts_per_zip_in_this_source'] = occurrences[row['zip_code']]
    assert len(districts)==59 and len(crosswalk)==274
    assert len({r['crosswalk_id'] for r in crosswalk})==274
    assert len({r['borocd'] for r in districts})==59
    assert len([r for r in crosswalk if r['zip_code']=='11389'])==1
    return sorted(crosswalk,key=lambda r:(r['borocd'],r['zip_position_in_source_row'])), sorted(districts,key=lambda r:r['borocd'])

def historical_priority():
    areas={'Bronx':[4,5,8,10], 'Brooklyn':[5,13,15,16,17], 'Queens':[6,7,10,12,14]}
    rows=[]
    for borough, cds in areas.items():
        for district in cds:
            key=borocd(borough,district)
            rows.append(dict(priority_area_id=f'NYCAGING2023_PRIORITY_{key}',borocd=key,borough=borough,
                community_district=district,priority_label='Low-income transportation desert',
                designation_basis='Previously identified by NYC Aging; reproduced in 2023 RFP Table 2',
                identification_year=None,listing_status='listed_historical_priority_area',
                current_need_assessed=False,**provenance('transport',11,f'Table 2; {borough}')))
    assert len(rows)==14
    return rows

def historical_statistics(tables):
    rows=[]
    # Printed values checked visually on PDF pages10-12. Table1 does not define its denominator.
    rides=[('Individual Rides',[44.8,43.7,46.2,98.1,67.0],10),
           ('Group Rides',[50.8,52.3,50.2,1.7,25.1],10),
           ('Both',[4.4,4.0,3.5,0.3,7.9],11)]
    ages=[('60-64',[6,6,6,4,4],11),('65-69',[15,15,14,13,13],11),
          ('70-74',[18,21,21,20,21],12),('75-79',[20,20,19,19,19],12),
          ('80-84',[18,17,18,19,19],12),('85 and over',[22,20,21,25,23],12)]
    totals=[12148,13072,11854,4335,6102]
    for group,data,table in [('ride_type_utilization',rides,'Table 1'),('age_distribution_of_clients',ages,'Table 3')]:
        for category,values,page in data:
            for year,value in zip(range(2018,2023),values):
                rows.append(dict(statistic_id=f'NYCAGING_{group.upper()}_{category.upper().replace(" ","_")}_{year}',
                    statistic_group=group,category=category,fiscal_year=year,value=value,value_unit='percent',
                    population_scope='NYC Aging Transportation Program',geographic_scope='New York City',
                    denominator_basis='Not explicitly defined in source Table 1' if table=='Table 1' else 'Older adult clients served; regardless of ride type',
                    observation_basis='historical_published_summary',source_table=table,
                    source_validation_status='preserved_published_percentage',
                    source_caveat='Percentages can sum to 99.9 or 100.1; denominator is unclear.' if table=='Table 1' else 'Source notes data inconsistencies and rare under-60 cases; percentages may not sum to 100.',
                    **provenance('transport',page,f'{table}; {category}; FY {year}')))
    for year,value in zip(range(2018,2023),totals):
        conflicting = year in [2019,2022]
        rows.append(dict(statistic_id=f'NYCAGING_TABLE3_CLIENT_TOTAL_{year}',statistic_group='clients_served_total',
            category='Total',fiscal_year=year,value=value,value_unit='clients',
            population_scope='NYC Aging Transportation Program',geographic_scope='New York City',
            denominator_basis='Total printed in age-distribution Table 3',observation_basis='historical_published_summary',source_table='Table 3',
            source_validation_status='table_value_conflicts_with_narrative' if conflicting else 'preserved_published_total',
            source_caveat=('Page 9 narrative reports 42,431 for FY2019, while Table 3 reports 13,072; definitions not reconciled.' if year==2019 else
                           'Page 9 narrative reports 20,502 for FY2022, while Table 3 reports 6,102; definitions not reconciled.' if year==2022 else
                           'Total as printed; do not convert rounded age percentages into exact counts.'),
            **provenance('transport',12,f'Table 3; Total; FY {year}')))
    assert len(rows)==50 and len({r['statistic_id'] for r in rows})==50
    return rows

def procurement(tables):
    rows=[];controls=[];suggestions=[]
    main=tables[4][1]
    for source_index,row in enumerate(main[5:],1):
        catchment=clean(row[0]); total=catchment.startswith('TOTAL'); citywide=catchment=='Citywide*'
        values=[number(row[i]) for i in [1,3,5,8,9]]
        if total:
            controls.extend([
                dict(control_id='GEOGRAPHIC_INDIVIDUAL_TOTAL',service_type='Individual',source_rides=values[0],source_group_units=None,source_budget_usd=values[1],source_raw_group_value='',**provenance('transport',4,'TOTAL Geographic catchments; Individual')),
                dict(control_id='GEOGRAPHIC_GROUP_TOTAL',service_type='Group',source_rides=values[2],source_group_units=values[3],source_budget_usd=values[4],source_raw_group_value='',**provenance('transport',4,'TOTAL Geographic catchments; Group'))])
            continue
        name=catchment.split(' (')[0].rstrip('*')
        cds=re.search(r'\((CDs.*?)\)',catchment)
        cdtext=cds.group(1) if cds else ''
        boro=next((b for b in BOROUGH_CODE if name.startswith(b)),'Citywide')
        for service in ['Individual','Group']:
            if citywide and service=='Group':continue
            individual=service=='Individual'
            ident=name.upper().replace(' ','_')
            rows.append(dict(target_id=f'RFP2023_{ident}_{service.upper()}',catchment=name,borough=boro,
                community_districts_as_printed=cdtext,service_type=service,
                anticipated_annual_rides=values[0] if individual else values[2],
                ride_count_unit='one_way_individual_ride' if individual else 'one_way_group_ride',
                anticipated_annual_group_person_units=None if individual else values[3],
                minimum_group_passengers=None if individual else 5,
                maximum_annual_budget_usd=values[1] if individual else values[4],
                maximum_reimbursement_per_ride_usd=46.28 if individual else 80.0,
                reimbursement_rate_source_pdf_page=3,
                anticipated_contract_start='2023-07-01',anticipated_contract_end='2026-06-30',
                time_basis='annual',record_basis='RFP procurement target; not executed contract or observed rides',
                source_target_row=source_index,**provenance('transport',4,catchment+'; '+service)))
        if citywide:
            controls.append(dict(control_id='CITYWIDE_INDIVIDUAL_TOTAL',service_type='Individual',source_rides=values[0],source_group_units=None,
                source_budget_usd=values[1],source_raw_group_value='N/A',**provenance('transport',4,'Citywide*; Individual; group fields N/A')))
    for row in tables[4][-1][2:-1]:
        boro=clean(row[0]);suggestions.append(dict(suggestion_id='RFP2023_CITYWIDE_'+boro.upper().replace(' ','_'),borough=boro,
            suggested_individual_rides=number(row[1]),suggested_percent=number(row[4]),
            basis='Suggested allocation of the citywide individual target; not an additional award',
            **provenance('transport',4,'Suggested Units and Percent by Borough for Citywide; '+boro)))
    assert len(rows)==19 and len(suggestions)==5 and len(controls)==3
    for service in ['Individual','Group']:
        records=[r for r in rows if r['service_type']==service and r['borough']!='Citywide']
        control=next(c for c in controls if c['control_id']=='GEOGRAPHIC_'+service.upper()+'_TOTAL')
        assert sum(r['anticipated_annual_rides'] for r in records)==control['source_rides']
        assert sum(r['maximum_annual_budget_usd'] for r in records)==control['source_budget_usd']
    assert all(r['anticipated_annual_group_person_units']==r['anticipated_annual_rides']*5 for r in rows if r['service_type']=='Group')
    assert sum(r['suggested_individual_rides'] for r in suggestions)==11282
    assert sum(r['suggested_percent'] for r in suggestions)==100
    # Printed components reconcile to the p4 subtotals but differ from the p3 headline.
    assert sum(r['maximum_annual_budget_usd'] for r in rows)==5220982
    return rows,controls,suggestions

def service_units():
    records=[
        ('OAC_INDIVIDUAL_GROUP','OAC and NORC supplemental transportation','Individual and/or Group Transportation','one_way_trip_per_person',
         'Each one-way trip per person.',None,None,
         'Both individual and group transport use a passenger-trip unit; multiple passengers may share a vehicle. Group participants need not have mobility limitations.',
         'Do not equate a passenger unit with one vehicle movement.','oac',57,'Individual and/or Group Transportation'),
        ('OAC_ESCORT','OAC and NORC supplemental transportation','Escort/Assisted Transportation','one_way_trip_per_person',
         'Each one-way trip per person.',None,None,
         'Personal accompaniment throughout an outing for physical or cognitive difficulties; screening, case record and service entry required.',
         'Not an hourly unit. Door-to-vehicle help alone is explicitly excluded.','oac',58,'Escort/Assisted Transportation'),
        ('TRANSPORT_STANDARD_UNIT','NYC Aging Transportation Program','Transportation unit','one_way_trip_per_older_adult',
         'Each one-way trip per older adult.',None,None,
         'Five people making a round trip count as ten units; forty-three people on a group round trip count as eighty-six units.',
         'Under-60 accompanying persons and trips purchased by another agency are not counted as program transportation units.','transport',33,'Standard 7; Compliance 7.1-7.2'),
        ('TRANSPORT_INDIVIDUAL_RIDE','NYC Aging Transportation Program','Individual ride','one_way_individual_ride',
         'A one-way point-to-point trip requested by an individual client.',None,46.28,
         'More than one passenger may share the vehicle; the footnote describes three home pickups as three individual trips.',
         'Main paragraph says trips do not involve NYC Aging funded programs, while the footnote and standards include OAC examples. Preserve the wording difference and confirm operational eligibility.','transport',14,'Program Service Delivery B.1.b.i; footnote16; rate also pp3,41'),
        ('TRANSPORT_GROUP_RIDE','NYC Aging Transportation Program','Group ride','one_way_group_ride',
         'A group travels from one pickup location to another location; minimum five clients.',5,80.0,
         'The 2023 procurement cap is 80 USD per one-way group ride, not per passenger.',
         'A group ride and group passenger service units are separate measures.','transport',14,'Program Service Delivery B.1.b.ii; rate also pp3,41'),
        ('TRANSPORT_GROUP_PLAN_UNIT','NYC Aging Transportation Program','Group procurement units','one_way_trip_per_older_adult',
         'Anticipated group units equal anticipated group rides multiplied by five in the source planning table.',5,None,
         'This is the minimum-passenger planning conversion used in the procurement table.',
         'Actual delivered passenger units require actual eligible passenger counts, not an automatic five-passenger assumption.','transport',4,'Group rides and anticipated group units columns'),
        ('TRANSPORT_BUDGET_RATE','NYC Aging Transportation Program','Reimbursement unit','rate_per_ride_subject_to_budget',
         'Contracts reimburse reported rides and service units through monthly invoices, within the approved budget.',None,None,
         'Maximum rates are 46.28 USD per one-way individual ride and 80 USD per one-way group ride with at least five passengers.',
         'Infrastructure purchases such as fleet and apps are not anticipated to be reimbursed. RFP caps are not observed costs or profit.','transport',41,'Transportation Specific Detail')]
    out=[]
    for ident,program,service,unit,definition,minimum,rate,rule,caveat,key,page,row in records:
        out.append(dict(definition_id=ident,program=program,service_type=service,unit_code=unit,unit_definition=definition,
            minimum_group_passengers=minimum,maximum_reimbursement_usd=rate,interpretation=rule,caveat=caveat,**provenance(key,page,row)))
    return out

def build_dictionary(tables,grains,keys):
    definitions={
      'crosswalk_id':'Stable source-year, community-district and ZIP relationship identifier.',
      'borocd':'Three-character NYC borough/community-district key: borough code 1-5 followed by two-digit district. Join to other borocd fields as text.',
      'borough':'Borough name as identified in the source table; Citywide only for the citywide procurement competition.',
      'community_district':'District number within its borough; not globally unique without borough.',
      'communities_as_printed':'Neighborhood/community names from source; printed spelling preserved. These are labels, not boundary polygons.',
      'zip_code':'Five-character ZIP code from source, excluding footnote asterisk. The suspect 11389 is deliberately unchanged.',
      'zip_label_as_printed':'Source ZIP token including any asterisk; no postal correction applied.',
      'source_asterisk':'True when source prints an asterisk; source footnote says ZIP codes cross community-district boundaries.',
      'zip_position_in_source_row':'One-based position of ZIP token in its source district row.',
      'relationship_basis':'Published association in the 2023 directory; not exact spatial allocation or exclusive containment.',
      'postal_validation_status':'All codes lack independent current postal validation; 11389 explicitly marked suspect_source_value_unverified.',
      'source_note':'Specific preserved source-value caution; blank when no additional row-specific note.',
      'full_zip_containment_verified':'Always false: published listing does not prove an entire ZIP polygon lies within the district.',
      'districts_per_zip_in_this_source':'Number of distinct district associations for this ZIP in these source tables. A naive join can duplicate records.',
      'priority_area_id':'Stable identifier for a source-listed historical priority community district.',
      'priority_label':'Source Table 2 classification; historical low-income transportation desert, not a current model result.',
      'designation_basis':'NYC Aging previously identified these areas; source does not state the original identification year.',
      'identification_year':'Empty because the source does not state the designation year; document year is 2023.',
      'listing_status':'Only positively listed historical priority areas are rows. Absence or source N/A is not evidence of no unmet need.',
      'current_need_assessed':'False; no current unmet-demand assessment is derived from the historical list.',
      'statistic_id':'Stable source statistic group/category/fiscal-year identifier.',
      'statistic_group':'ride_type_utilization, age_distribution_of_clients, or clients_served_total; do not combine their units.',
      'category':'Printed ride category, age cohort or Total label.',
      'fiscal_year':'Fiscal-year label as printed; not a calendar year and not an inferred date range.',
      'value':'Published value. Percentages use a 0-100 scale; total-client records are counts.',
      'value_unit':'percent or clients. Check this field before aggregating or charting.',
      'population_scope':'NYC Aging Transportation Program population; distinct from all NYC older adults and MTA AAR riders.',
      'geographic_scope':'New York City overall; these statistics are not district-level observations.',
      'denominator_basis':'Source basis. Table 1 denominator is not explicitly defined; do not silently label it vehicle-trip share.',
      'observation_basis':'Historical published summary, not row-level trip records.',
      'source_table':'Table 1 ride utilization or Table 3 age distribution and totals.',
      'source_validation_status':'Source percentages/totals preserved; two total values flag conflicts with the narrative.',
      'source_caveat':'Rounding/data-consistency/denominator limitation or exact conflicting source claim.',
      'target_id':'Stable procurement year/catchment/service identifier; 19 competitions, not awarded-contract IDs.',
      'catchment':'RFP competition area; catchment is a procurement geography, not observed demand.',
      'community_districts_as_printed':'Source CD range/list for the catchment. Empty for citywide, which spans boroughs.',
      'service_type':'Individual or Group for procurement; program-specific labels for unit metadata.',
      'anticipated_annual_rides':'Printed annual ride target; unit differs between individual and group rides.',
      'ride_count_unit':'one_way_individual_ride or one_way_group_ride; do not combine with passenger units blindly.',
      'anticipated_annual_group_person_units':'Printed planned group passenger-trip units; empty for individual competition because source has no separate units column.',
      'minimum_group_passengers':'Five for group rides; empty where not applicable.',
      'maximum_annual_budget_usd':'Printed maximum annual procurement budget, not spending, revenue or awarded amount.',
      'maximum_reimbursement_per_ride_usd':'RFP maximum 46.28 USD individual or 80 USD group, subject to approved budget; source p3.',
      'reimbursement_rate_source_pdf_page':'Physical source page for the reimbursement cap, separate from the p4 target table.',
      'anticipated_contract_start':'Planned contract start in RFP; not confirmation of an executed provider contract.',
      'anticipated_contract_end':'Planned contract end in RFP, excluding possible renewal terms.',
      'time_basis':'annual; annual targets must not be interpreted as three-year totals.',
      'record_basis':'Explicit procurement plan, not actual services or contract-award data.',
      'source_target_row':'One-based data-row position in the p4 target table, excluding header rows.',
      'source_document':'Original PDF filename.',
      'source_document_year':'Year of source RFP/directory, not confirmation of current postal/service validity.',
      'source_pdf_page':'One-based physical PDF page; may differ from printed appendix page numbers.',
      'source_row':'Human-readable row/section locator within the physical source page.',
      'source_sha256':'SHA256 of the exact source PDF, checked before extraction.'
    }
    units={'value':'See value_unit','maximum_annual_budget_usd':'USD/year','maximum_reimbursement_per_ride_usd':'USD/ride',
           'anticipated_annual_rides':'rides/year; see ride_count_unit','anticipated_annual_group_person_units':'one-way person-trips/year',
           'minimum_group_passengers':'eligible people per group ride','source_pdf_page':'physical PDF page',
           'districts_per_zip_in_this_source':'community-district associations'}
    definitions['listing_status']+=' Manhattan and Staten Island are N/A in Table 2; they are not classified as no need.'
    out=[]
    for name,rows in tables.items():
        for field in rows[0]:
            nonempty=[r[field] for r in rows if r[field] is not None and r[field]!='']
            value=nonempty[0] if nonempty else None
            dtype='boolean' if isinstance(value,bool) else 'integer' if isinstance(value,int) else 'decimal' if isinstance(value,float) else 'text'
            out.append(dict(table=name+'.csv',grain=grains[name],primary_key=keys[name],field=field,storage_type=dtype,
                unit=units.get(field,''),blank_count=sum(r[field] is None or r[field]=='' for r in rows),
                definition=definitions.get(field,field.replace('_',' ').capitalize()+'.'),
                caveat='Source-backed historical information; no inference of current demand or current service supply.'))
    return out

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--source-dir',type=Path,default=DEFAULT_SOURCE_DIR)
    parser.add_argument('--out-dir',type=Path,default=DEFAULT_OUTPUT)
    args=parser.parse_args()
    for key,(filename,digest,year) in FILES.items():
        actual=hashlib.sha256((args.source_dir/filename).read_bytes()).hexdigest()
        assert actual==digest,(filename,'Unreviewed source revision')
    selected=[4,10,11,12]+list(PAGE_BOROUGH)
    with pdfplumber.open(args.source_dir/FILES['transport'][0]) as pdf:
        tables={p:pdf.pages[p-1].extract_tables() for p in selected}
    crosswalk,districts=extract_geography(tables)
    priority=historical_priority();statistics=historical_statistics(tables)
    targets,controls,suggestions=procurement(tables)
    units=service_units()
    main_tables={'zip_cd_crosswalk':crosswalk,'historical_priority_areas':priority,'historical_service_statistics':statistics,'rfp_procurement_targets':targets}
    for name,rows in main_tables.items():write_csv(args.out_dir/'csv'/(name+'.csv'),rows)
    metadata=args.out_dir/'metadata'
    for name,rows in {'community_district_reference':districts,'rfp_procurement_summary_controls':controls,
                      'rfp_citywide_allocation_suggestions':suggestions,'service_unit_definitions':units}.items():
        write_csv(metadata/(name+'.csv'),rows)
    grains={'zip_cd_crosswalk':'One published ZIP/community-district association',
        'historical_priority_areas':'One source-listed historical priority community district',
        'historical_service_statistics':'One published statistic category and fiscal year',
        'rfp_procurement_targets':'One geographic catchment and service-type competition'}
    keys={'zip_cd_crosswalk':'crosswalk_id','historical_priority_areas':'priority_area_id','historical_service_statistics':'statistic_id','rfp_procurement_targets':'target_id'}
    dictionary=build_dictionary(main_tables,grains,keys)
    write_csv(metadata/'module_dictionaries'/'geography.csv',dictionary)
    catalog=[dict(table=name+'.csv',row_count=len(rows),grain=grains[name],primary_key=keys[name],
                  suggested_sheet_name={'zip_cd_crosswalk':'ZIP_CD_Crosswalk','historical_priority_areas':'Historical_Priority_Areas',
                  'historical_service_statistics':'Historical_Service_Stats','rfp_procurement_targets':'RFP_Procurement_Targets'}[name]) for name,rows in main_tables.items()]
    write_csv(metadata/'geography_table_catalog.csv',catalog)
    audit={
      'sources':{k:{'filename':v[0],'sha256':v[1],'document_year':v[2]} for k,v in FILES.items()},
      'main_table_counts':{name:len(rows) for name,rows in main_tables.items()},
      'supporting_counts':{'community_district_reference':len(districts),'unit_definitions':len(units),'citywide_suggestions':len(suggestions),'procurement_controls':len(controls)},
      'unique_zip_labels':len({r['zip_code'] for r in crosswalk}),
      'asterisk_relationship_count':sum(r['source_asterisk'] for r in crosswalk),
      'source_11389_preserved':True,
      'source_priority_na_boroughs':['Manhattan','Staten Island'],
      'priority_absence_interpretation':'Source N/A and absence from the 14-area list do not mean no unmet need.',
      'source_citywide_group_value':'N/A; no citywide group competition defined in this table, not a finding of no need.',
      'ride_percentage_sums':{year:round(sum(r['value'] for r in statistics if r['fiscal_year']==year and r['statistic_group']=='ride_type_utilization'),1) for year in range(2018,2023)},
      'age_percentage_sums':{year:sum(r['value'] for r in statistics if r['fiscal_year']==year and r['statistic_group']=='age_distribution_of_clients') for year in range(2018,2023)},
      'conflicting_source_client_counts':[{'fiscal_year':2019,'table3_total':13072,'narrative_page9':42431},{'fiscal_year':2022,'table3_total':6102,'narrative_page9':20502}],
      'procurement_annual_budget_total_usd':sum(r['maximum_annual_budget_usd'] for r in targets),
      'procurement_page3_headline_annual_budget_usd':5221011,
      'procurement_headline_minus_component_budget_usd':29,
      'procurement_budget_discrepancy_note':'Source p4 component budgets total 5,220,982 USD; p3 headline states 5,221,011 USD. Difference 29 USD retained without adjustment.',
      'validation':['Source hashes matched','59 districts and 274 unique ZIP-CD associations','14 listed priority districts','50 historical statistic rows',
          '19 procurement competitions','Geographic targets reconcile printed totals','5 citywide suggestions total 11,282 rides and 100 percent',
          'Group planned units equal five times group rides','Source 11389 retained and flagged','Percentages not normalized to 100'],
      'visual_review_pages':{'Transportation_RFP_2023.pdf':[4,10,11,12,67,72,73,80,81,87,88,95],'OAC-NORC_RFP_4.14.21_Final_Version.pdf':[57,58]},
      'method':'Native PDF table extraction for geography and procurement; visually verified fixed historical summary values and unit-definition transcription.',
      'limitations':['No postal validity check or spatial allocation weights','No current demand inference','No linkage of historical RFP targets to executed contracts',
          'Ride-utilization denominator not explicitly stated','Table3 totals and page9 narrative not reconciled','No exact counts inferred from rounded percentages']}
    (metadata/'geography_extraction_audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(audit['main_table_counts'],indent=2))
    print('Annual procurement budget:',audit['procurement_annual_budget_total_usd'])

if __name__=='__main__':main()
