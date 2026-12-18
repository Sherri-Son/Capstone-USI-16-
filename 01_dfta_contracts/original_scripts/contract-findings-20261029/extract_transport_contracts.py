from pathlib import Path
import json,csv,re
from collections import defaultdict

ROOT=Path('C:/Users/wmdgod/Documents/ChatGPT/capstone')
SRC=ROOT/'sources/aging-20261020/Department of Aging'
TXT=ROOT/'tmp/data-review-20261028/contract-text'
OUT=ROOT/'tmp/contract-findings-20261029'
inventory=json.loads((ROOT/'tmp/data-review-20261028/contract_inventory.json').read_text(encoding='utf-8'))
items=[x for x in inventory if x['family'].startswith('Transportation')]
assert len(items)==17
def clean(x):return re.sub(r'\s+',' ',x).strip()
def number(x):return int(x.replace(',','').split('.')[0])
def page_for(ps,needle):return next(i+1 for i,p in enumerate(ps) if needle in clean(p))
old_units={'106':(28500,28500,57000),'196':(21500,21500,43000),'246':(40000,50000,None),'309':(31000,31000,62000),'367':(40500,40500,81000),'446':(32000,32000,64000),'44Z':(23500,23500,47000),'538':(52560,52560,105120)}
old_subtotals={'106':1058256,'196':813358,'246':1801896,'309':1155054,'367':769649,'446':1154890,'44Z':577098,'538':1747074}
old_areas={'106':('Bronx',list(range(1,9))),'196':('Bronx',list(range(9,13))),'246':('Brooklyn',[]),'309':('Manhattan',[9,10,11,12]),'367':('Manhattan',[1,2,3,4,5,7,8]),'446':('Queens',list(range(1,8))),'44Z':('Queens',list(range(8,15))),'538':('Staten Island',[1,2,3])}
rows=[];fyrows=[]
for item in items:
 filename=item['relative_filename'];id=filename.split('_')[0]
 ps=(TXT/(Path(filename).stem+'.txt')).read_text(encoding='utf-8').split('\f')
 renewal='renewal' in item['family']
 assert not re.search(r'dollar\s*ride',' '.join(ps),re.I)
 p2=clean(ps[1])
 r={'source_file':filename,'source_path':str(SRC/filename),'program_id':id,'document_family':item['family'],
    'city_contracting_party':'City of New York, acting through its Department for the Aging','party_source_page':2,
    'dollaride_named_as_contracting_party':False,'dollaride_evidence':'Named counterparty is the provider in the agreement/cover; no Dollaride match in extracted text of this file.',
    'service_period_status':'Historical stated term; renewal execution/current status not established',
    'review_scope':'All requested key fields extracted; every budget/service plan page visually verified; not a full legal compliance review'}
 if renewal:
  r['provider']=re.search(r'“Department” and (.+?) a New York',p2).group(1)
  r['original_contract_number']=re.search(r'Original Contract',p2) and re.search(r'Contract #\s*([0-9]+)',p2).group(1)
  r['service_area_raw']=re.search(r'eligible elderly residents of(.+?), and WHEREAS',p2).group(1).strip()
  r['borough'],r['community_district_numbers']=old_areas[id]
  r['area_source_page']=2
  r.update(contract_start='2021-07-01',contract_end='2023-06-30',renewal_period_start_listed=None,renewal_period_end_listed=None,term_source_page=2)
  s=clean(ps[2]);dollars=re.search(r'Contract Amount\s+\$([\d,]+)\s+\$([\d,]+)\s+\$([\d,]+)',s)
  budgets=[number(v) for v in dollars.groups()];assert budgets[0]+budgets[1]==budgets[2]
  r['fiscal_years']=['FY2022','FY2023'];r['budget_by_fy_usd']=dict(zip(r['fiscal_years'],budgets[:2]));r['budget_total_table_usd']=budgets[2]
  r['payment_ceiling_usd']=None;r['payment_ceiling_source_page']=None
  r['budget_lower_labeled_total_usd']=old_subtotals[id]
  r['budget_conflict_note']='' if old_subtotals[id]==budgets[2] else ('Upper fiscal-year table total '+str(budgets[2])+' differs from lower Contract Total Amount '+str(old_subtotals[id])+'. Both values retained; lower value is '+('annual amount' if id in ['367','44Z'] else '18000 less')+'.')
  a,b,total=old_units[id]
  r['planned_services_raw']={'TRAN - TRANSPORTATION':{'FY2022':a,'FY2023':b,'total_printed':total}}
  r['service_labels_in_plan']='TRAN - TRANSPORTATION'
  r['plan_source_page']=3;r['unit_definition_source_page']=3
  r['unit_definition']='Article 3.01 incorporates service/unit definitions in Original Contract; this renewal does not reproduce the counting definition.'
  r['eligibility']='Eligible elderly residents in stated area; exact age and clinical criteria not restated in this short renewal.';r['eligibility_source_page']=2
  r['service_days_min_per_year']=None;r['hours_source_page']=None;r['daily_service_hours']='Not stated in this short renewal.'
  r['trip_purpose_examples']='Transportation; specific purposes not enumerated in the short renewal.'
  r['wav_provision']='No fleet count or all-WAV requirement established from this short renewal.';r['wav_source_page']=None
  r['group_passenger_units_raw']=None
  for fy,budget,unit in zip(r['fiscal_years'],budgets[:2],[a,b]):fyrows.append({'source_file':filename,'program_id':id,'provider':r['provider'],'fiscal_year':fy,'budget_usd':budget,'individual_rides_raw':None,'group_rides_raw':None,'TRAN_units_raw':unit,'source_page':3})
 else:
  n=next(i+1 for i,p in enumerate(ps) if 'Budget & Scope of Work' in p and 'Sponsor Name' in p);s=clean(ps[n-1])
  r['provider']=re.search(r'Sponsor Name:\s*(.+?) NYC Aging ID',s).group(1)
  cover_provider=clean(ps[0]).split('AGREEMENT WITH:')[-1].strip();assert r['provider']==cover_provider
  r['original_contract_number']=None
  r['service_area_raw']=re.search(r'Community Districts:\s*(.+?) Contract Period',s).group(1)
  r['area_source_page']=n
  area=r['service_area_raw'];r['borough']='Citywide' if area=='Citywide' else ('Brooklyn' if area=='All Brooklyn' else area.split(' CDs')[0])
  r['community_district_numbers']=list(range(int(re.search(r'(\d+)-(\d+)',area).group(1)),int(re.search(r'(\d+)-(\d+)',area).group(2))+1)) if 'CDs' in area else []
  r.update(contract_start='2023-07-01',contract_end='2026-06-30',renewal_period_start_listed='2026-07-01',renewal_period_end_listed='2029-06-30',term_source_page=n)
  assert '7/1/2023' in s and '6/30/2026' in s and '7/1/2026' in s and '6/30/2029' in s
  nums=[number(x) for x in re.search(r'Contract Funds (.+?) Service Summary',s).group(1).replace('$','').split()]
  assert len(nums)==4 and sum(nums[:3])==nums[3]
  r['fiscal_years']=['FY2024','FY2025','FY2026'];r['budget_by_fy_usd']=dict(zip(r['fiscal_years'],nums[:3]));r['budget_total_table_usd']=nums[3]
  ceiling=number(re.search(r'not to exceed \$([\d,.]+)',clean(ps[4])).group(1));assert ceiling==nums[3]
  r['payment_ceiling_usd']=ceiling;r['payment_ceiling_source_page']=5;r['budget_lower_labeled_total_usd']=None;r['budget_conflict_note']=''
  r['planned_services_raw']={}
  for label in ['Individual Rides','Group Rides']:
   m=re.search(re.escape(label)+r'\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)',s)
   if m:
    vals=[int(x) for x in m.groups()];assert sum(vals[:3])==vals[3]
    r['planned_services_raw'][label]=dict(zip(r['fiscal_years']+['total_printed'],vals))
  r['service_labels_in_plan']='; '.join(r['planned_services_raw'])
  r['plan_source_page']=n
  r['unit_definition_source_page']=page_for(ps,'A unit of transportation service is a one-way trip for each client.')
  r['unit_definition']='Generic service unit: one-way trip for each client. Plan separately lists Individual Rides and, where funded, Group Rides; RFP distinguishes group rides from passenger group units. Keep labels separate.'
  r['eligibility_source_page']=page_for(ps,'Eligibility: All older adults, 60 years or older')
  r['eligibility']='Residents aged 60+ in contracted catchment; individual service targets mobility/public-transit difficulties; program not restricted to provider-own clients. See incorporated program standards for assessed need and Medicaid exceptions.'
  r['hours_source_page']=page_for(ps,'minimum of 249 days');r['service_days_min_per_year']=249
  r['daily_service_hours']='No universal daily trip-operating clock schedule fixed here. Normal business hours 9am-5pm are mentioned for after-hours message-taking; clients must be contacted within 24h. Provider must publish days/hours and holiday changes.'
  r['trip_purpose_examples']='Individual: doctors appointments and other errands; not primarily recurring OAC trips. Group: common-origin trips such as OAC to museum or shopping center; at least five clients.'
  r['trip_purpose_source_pages']=[r['unit_definition_source_page'],r['eligibility_source_page']]
  r['cross_boundary_rule']='At least pickup or destination in catchment; round trips originate in catchment; up to 40 miles beyond NYC unless prior approval. Trips outside catchment accommodated when capacity permits.'
  r['group_min_clients']=5;r['group_min_clients_source_page']=r['eligibility_source_page']
  r['wav_source_page']=page_for(ps,'Any new vehicle purchased or leased')
  r['wav_provision']='New purchases/leases must meet ADA provisions; non-ADA acquisition permitted if a working ADA-compliant vehicle is already owned/leased. Programs without ADA-compliant vehicles require referral arrangements. Not a measured WAV fleet count.'
  r['group_passenger_units_raw']=None
  for fy,budget in r['budget_by_fy_usd'].items():fyrows.append({'source_file':filename,'program_id':id,'provider':r['provider'],'fiscal_year':fy,'budget_usd':budget,'individual_rides_raw':r['planned_services_raw'].get('Individual Rides',{}).get(fy),'group_rides_raw':r['planned_services_raw'].get('Group Rides',{}).get(fy),'TRAN_units_raw':None,'source_page':n})
 rows.append(r)

OUT.mkdir(exist_ok=True,parents=True)
(OUT/'transport_contracts.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
allkeys=list(dict.fromkeys(k for r in rows for k in r))
def savecsv(path,rows,keys):
 with path.open('w',newline='',encoding='utf-8-sig') as f:
  w=csv.DictWriter(f,fieldnames=keys);w.writeheader()
  for row in rows:w.writerow({k:json.dumps(row.get(k),ensure_ascii=False) if isinstance(row.get(k),(list,dict)) else row.get(k) for k in keys})
savecsv(OUT/'transport_contracts.csv',rows,allkeys)
savecsv(OUT/'transport_contract_fiscal_years.csv',fyrows,list(fyrows[0]))
new=[r for r in rows if r['contract_start']=='2023-07-01']
comparable=[]
for r in new:
 assert len(set(r['budget_by_fy_usd'].values()))==1
 services=r['planned_services_raw'];ind=services['Individual Rides']['FY2024'];group=services.get('Group Rides',{}).get('FY2024')
 comparable.append({'program_id':r['program_id'],'provider':r['provider'],'city_contracting_party':r['city_contracting_party'],'service_area':r['service_area_raw'],'term_start':r['contract_start'],'term_end':r['contract_end'],'annual_budget_each_FY24_FY25_FY26_usd':r['budget_by_fy_usd']['FY2024'],'three_year_budget_usd':r['budget_total_table_usd'],'annual_individual_rides_each_FY':ind,'annual_group_rides_each_FY':group,'group_plan_status':'listed' if group is not None else 'no Group Rides row in supplied contract plan; not proof of zero group service in area','derived_min_group_passenger_units_at_five_per_ride':group*5 if group is not None else None,'derived_group_units_basis':'Derived planning minimum only; group rides x 5; not printed contract field or actual passengers','plan_source_page':r['plan_source_page'],'source_file':r['source_file'],'dollaride_named_party':False})
savecsv(OUT/'transport_fy24_26_comparable.csv',comparable,list(comparable[0]))
totals={'cohort':'Nine supplied original Transportation contracts, FY2024-FY2026','contract_count':9,'annual_budget_usd':sum(x['annual_budget_each_FY24_FY25_FY26_usd'] for x in comparable),'three_year_budget_usd':sum(x['three_year_budget_usd'] for x in comparable),'annual_individual_rides':sum(x['annual_individual_rides_each_FY'] for x in comparable),'annual_group_rides_listed':sum(x['annual_group_rides_each_FY'] or 0 for x in comparable),'contracts_with_group_row':sum(x['annual_group_rides_each_FY'] is not None for x in comparable),'contracts_without_group_row':[x['program_id'] for x in comparable if x['annual_group_rides_each_FY'] is None],'raw_group_passenger_units_available':False,'no_dollaride_named_counterparty_files':17,'not_actual_volume':True,'no_mixing_with_FY22_23':True,'old_budget_conflicts':[{'source_file':r['source_file'],'page':3,'note':r['budget_conflict_note']} for r in rows if r['budget_conflict_note']]}
(OUT/'transport_contracts_summary.json').write_text(json.dumps(totals,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(totals,ensure_ascii=False,indent=2))
assert len(rows)==17 and len(new)==9 and len(fyrows)==43
