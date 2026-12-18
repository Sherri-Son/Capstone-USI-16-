from pathlib import Path
import json,csv,re,collections

ROOT=Path(r'C:/Users/wmdgod/Documents/ChatGPT/capstone')
OUT=ROOT/'tmp/contract-findings-20261029'
A=json.loads((OUT/'oac_transportation.json').read_text(encoding='utf-8'))
boroughs=['Bronx','Brooklyn','Manhattan','Queens','Staten Island']
cd_max={'Bronx':12,'Brooklyn':18,'Manhattan':12,'Queens':14,'Staten Island':3}
aliases={'BX':'Bronx','BK':'Brooklyn','MN':'Manhattan'}
def parse_cd(raw):
    raw=re.sub(r'\s+',' ',raw)
    found=[];current=None
    for m in re.finditer(r'(Manhattan|Brooklyn|Bronx|Queens|Staten Island|BK|BX|MN)?\s*CD\s*(\d+)',raw):
        if m[1]:current=aliases.get(m[1],m[1])
        assert current,(raw,m.group())
        cd=int(m[2]);assert 1<=cd<=cd_max[current],(raw,current,cd)
        found.append((current,cd))
    assert len(found)==len(re.findall(r'CD\s*\d+',raw)),raw
    assert found,raw
    return sorted(set(found),key=lambda p:(boroughs.index(p[0]),p[1]))

bridge=[];allbyborough={b:[] for b in boroughs}
for x in A:
    cds=parse_cd(x['community_districts_appendix_raw'])
    x['community_districts_parsed']=[{'borough':b,'community_district':cd} for b,cd in cds]
    x['boroughs_from_appendix']=list(dict.fromkeys(b for b,cd in cds))
    x['is_multi_borough']=len(x['boroughs_from_appendix'])>1
    x['is_multi_community_district']=len(cds)>1
    for b in x['boroughs_from_appendix']:allbyborough[b].append(x)
    for b,cd in cds:
        bridge.append({'dfta_id':x['dfta_id'],'borough':b,'community_district':cd,'transportation_status':x['status'],'source_file':x['source_file'],'appendix_metadata_page':x['appendix_metadata_page'],'transportation_table_page':x['transportation_table_page'],'note':'A contract appearance in its listed CD. No units allocated to this CD.'})

positive=[x for x in A if x['status']=='positive_plan']
statuses=['positive_plan','explicit_zero','blank_cells','dash_cells','no_transportation_row','unparsed']
borough_table=[]
for b,rows in allbyborough.items():
    counts=collections.Counter(x['status'] for x in rows)
    borough_table.append({'borough':b,'all_oac_oacn_contract_appearances':len(rows),'positive_plan_contract_appearances':counts['positive_plan'],'explicit_zero_contract_appearances':counts['explicit_zero'],'unknown_contract_appearances':sum(counts[s] for s in ['blank_cells','dash_cells','no_transportation_row','unparsed']),'positive_dfta_ids':sorted(x['dfta_id'] for x in rows if x['status']=='positive_plan'),'all_dfta_ids':sorted(x['dfta_id'] for x in rows)})

cd_table=[]
for b in boroughs:
    for cd in range(1,cd_max[b]+1):
        records=[x for x in bridge if x['borough']==b and x['community_district']==cd]
        counts=collections.Counter(x['transportation_status'] for x in records)
        cd_table.append({'borough':b,'community_district':cd,'all_oac_oacn_contract_appearances':len(records),'positive_plan_contract_appearances':counts['positive_plan'],'explicit_zero_contract_appearances':counts['explicit_zero'],'unknown_contract_appearances':sum(counts[s] for s in ['blank_cells','dash_cells','no_transportation_row','unparsed']),'positive_dfta_ids':','.join(sorted(x['dfta_id'] for x in records if x['transportation_status']=='positive_plan')),'note':'No allocation of contract-wide service units across listed CDs.'})

summary={
 'source_scope':'All 108 OAC/OACN contract PDFs linked to the 121-row DFTA Contracts detail sheet; 94 OAC + 14 OACN. These are not the separate transportation-only contracts.',
 'extract_date':'2026-10-29',
 'unit_of_count':'Distinct contract PDF/DFTA ID within this OAC/OACN subset, not provider, site, vehicle, passenger, actual trip, or unmet demand.',
 'contract_count':len(A),
 'status_counts':{s:sum(x['status']==s for x in A) for s in statuses},
 'unknown_total':sum(x['status'] not in ['positive_plan','explicit_zero'] for x in A),
 'status_ids':{s:sorted(x['dfta_id'] for x in A if x['status']==s) for s in statuses},
 'positive_by_family':dict(collections.Counter(x['program_family'] for x in positive)),
 'borough_counts':borough_table,
 'community_district_counts':cd_table,
 'distinct_community_districts_with_positive_contract_mentions':sum(x['positive_plan_contract_appearances']>0 for x in cd_table),
 'community_districts_without_positive_contract_mentions':[{'borough':x['borough'],'community_district':x['community_district']} for x in cd_table if not x['positive_plan_contract_appearances']],
 'all_contract_cd_appearances':len(bridge),
 'positive_contract_cd_appearances':sum(x['transportation_status']=='positive_plan' for x in bridge),
 'multi_borough_contract_counts':{'all':sum(x['is_multi_borough'] for x in A),'positive':sum(x['is_multi_borough'] for x in positive)},
 'multi_cd_contract_counts':{'all':sum(x['is_multi_community_district'] for x in A),'positive':sum(x['is_multi_community_district'] for x in positive)},
 'whole_contract_positive_plan_units_sum_by_FY':{fy:sum(x[fy+'_units'] for x in positive) for fy in ['fy22','fy23','fy24','fy25']},
 'global_sum_caveat':'Only sums explicit positive planned service units once per contract. It is not a full market total, trips, passenger demand, or service actually delivered. FY22 and FY25 cover partial contract years; FY23/FY24 are full fiscal-year columns within these contracts.',
 'definition':'Every one of the 53 positive rows has a source footnote: Transportation includes Escort/Assisted Transportation, Individual Transportation and Group Transportation. The combined row does not split these components and does not establish one unit = one vehicle trip or one passenger.',
 'examples':[{k:next(x for x in A if x['dfta_id']==ident)[k] for k in ['dfta_id','provider_appendix','community_districts_appendix_raw','sites_raw','status','fy22_units','fy23_units','fy24_units','fy25_units','source_file','appendix_metadata_page','transportation_table_page','transportation_definition']} for ident in ['C61','C70','C20']],
 'method':'All 108 PDF Appendix C tables were extracted using geometric page text order (pdfplumber), with raw PDF text and physical page numbers retained. Four numeric positive values, four explicit zeros, four blank cells, four dash cells, and absence of the row are kept separate. W19 table continues to physical page 98 from metadata page 97. Extraction failure count is zero; all status classes have representative visual checks recorded separately.',
 'geography_method':'Parse the explicit community-district listing in Appendix C, preserving multi-borough and multi-CD contract links. Count each contract at most once in each borough/CD. Do not divide or allocate the contract-wide units to CDs. Geography indicates contract-listed coverage, not rider origins or confirmed delivery of transportation in every listed CD.',
 'date_issue_C75':'C75 body physical p4 gives 2021-12-16 through 2024-12-15 (registry matches); Appendix C p97 gives 2021-12-01 through 2024-11-30. Both are preserved, not silently resolved. Its transportation row is blank; positive-plan count is unaffected.',
 'renewal_caveat':'A future renewal period printed in the original Appendix C is not evidence that the renewal was executed or the service is currently active.',
}
(OUT/'oac_transportation_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
(OUT/'oac_transportation.json').write_text(json.dumps(A,ensure_ascii=False,indent=2),encoding='utf-8')
for name,records in [('oac_transportation_borough_counts',borough_table),('oac_transportation_cd_counts',cd_table),('oac_transportation_cd_bridge',bridge)]:
    with (OUT/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(records[0]));w.writeheader();w.writerows([{k:','.join(v) if isinstance(v,list) else v for k,v in x.items()} for x in records])
print(json.dumps({k:summary[k] for k in ['contract_count','status_counts','unknown_total','positive_by_family','borough_counts','distinct_community_districts_with_positive_contract_mentions','community_districts_without_positive_contract_mentions','all_contract_cd_appearances','positive_contract_cd_appearances','multi_borough_contract_counts','multi_cd_contract_counts','whole_contract_positive_plan_units_sum_by_FY','examples']},ensure_ascii=False,indent=2))
