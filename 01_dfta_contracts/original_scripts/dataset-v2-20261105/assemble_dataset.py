"""Combine English data tables without placing documentation inside the workbook."""
from pathlib import Path
from collections import Counter
import csv,json,re,argparse,hashlib

def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f);return reader.fieldnames,list(reader)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--package',type=Path,required=True);args=ap.parse_args()
    p=args.package.resolve();metadata=p/'metadata';metadata.mkdir(exist_ok=True)
    specs=[
      ('aging_contracts','Aging Contracts'),('transportation_budgets','Transport Budgets'),
      ('aging_transportation_plans','Aging Service Plans'),('aging_service_area_bridge','Aging Service Areas'),
      ('annual_service_volumes','Annual Service Volumes'),('oac_transport_directory','OAC Transport Directory'),
      ('zip_cd_crosswalk','ZIP CD Crosswalk')]
    aliases={'annual_service_volumes':['annual_service_volumes','annual_service_volumes_wide','annual_program_volumes','annual_service_by_program'],
        'aging_service_area_bridge':['aging_service_area_bridge','aging_service_areas'],
        'ctg_zone_zip_candidates':['ctg_zone_zip_candidates','ctg_zip_candidates'],
        'ctg_map_unassigned_labels':['ctg_map_unassigned_labels','ctg_unassigned_labels'],
        'ctp_payment_records':['ctp_payment_records','ctp_payments'],
        'foil_request_events':['foil_request_events','doh_request_events'],
        'ctg_contract_terms':['ctg_contract_terms','ctg_contract_facts']}
    labels={'program_id':'Program ID','provider_name_raw':'Contractor','provider_name':'Contractor',
       'provider_name_normalized':'Contractor Normalized','document_family':'Contract Type',
       'payment_ceiling_usd':'Not to Exceed Amount USD','principal_address':'Principal Address',
       'service_area_raw':'Community Districts Served','contract_start':'Term Begin','contract_end':'Term End',
       'borocd':'BoroCD','pdf_page':'Source PDF Page','source_page':'Source PDF Page','source_file':'Source File',
       'directory_average_one_way_rides_per_week':'Directory Average One Way Rides per Week',
       'average_one_way_rides_per_week':'Average One Way Rides per Week',
       'dfTA_pin':'DFTA PIN','epin':'EPIN','dfta_pin':'DFTA PIN',
       'fy2023_adjusted_service_units':'FY2023 Service Units','fy2024_adjusted_service_units':'FY2024 Service Units',
       'fy2025_adjusted_service_units':'FY2025 Service Units','fy2026_adjusted_service_units':'FY2026 Service Units'}
    def label(f):
        if f in labels:return labels[f]
        return ' '.join(s.upper() if s in ['id','zip','ctg','dfta','epin','rfp','usd','fy','cd','oac','doh'] or re.fullmatch('fy[0-9]{4}',s) else s.capitalize() for s in f.split('_'))
    payload=[];catalog=[];errors=[]
    for stem,sheet in specs:
        candidates=aliases.get(stem,[stem]); file=next((p/'analysis_csv'/(n+'.csv') for n in candidates if (p/'analysis_csv'/(n+'.csv')).exists()),None)
        if file is None:errors.append('Missing expected table: '+stem);continue
        fields,rows=read(file)
        if stem=='aging_contracts':
            first=['program_id','provider_name_raw','provider_name','document_family','principal_address','service_area_raw','contract_start','contract_end','payment_ceiling_usd']
            fields=[f for f in first if f in fields]+[f for f in fields if f not in first]
        types=[]
        for f in fields:
            vals=[r[f] for r in rows if r[f]!='']
            identifier=bool(re.search(r'(?:^|_)(?:id|code|zip|borocd|pin|epin|identifier|number)$',f)) or f in ['program_id','community_district','borough_code','class_id','zone_a_number','zone_b_number']
            numeric=bool(vals) and all(re.fullmatch(r'-?\d+(?:\.\d+)?',v) for v in vals)
            dates=bool(vals) and all(re.fullmatch(r'\d{4}-\d{2}-\d{2}',v) for v in vals)
            types.append('text' if identifier else 'date' if dates else 'number' if numeric and any('.' in v for v in vals) else 'integer' if numeric else 'text')
        converted=[]
        for i,r in enumerate(rows,2):
            line=[]
            for f,typ in zip(fields,types):
                v=r[f]
                if re.search('[\u3400-\u9fff]',v):errors.append(f'{file.name}:{i}:{f}: Chinese text')
                line.append(None if v=='' else int(v) if typ=='integer' else float(v) if typ=='number' else "'"+v if v.startswith('=') else v)
            converted.append(line)
        headers=['DFTA ID' if f=='program_id' and stem=='aging_contracts' else label(f) for f in fields]
        assert len(set(headers))==len(headers),(file,headers)
        payload.append(dict(table=file.name,sheet_name=sheet,fields=fields,headers=headers,types=types,rows=converted))
        catalog.append(dict(table=file.name,sheet_name=sheet,rows=len(rows),columns=len(fields),sha256=hashlib.sha256(file.read_bytes()).hexdigest()))
    assert not errors,'\n'.join(errors[:20])
    (metadata/'workbook_payload.json').write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8')
    (metadata/'workbook_catalog.json').write_text(json.dumps(catalog,indent=2),encoding='utf-8')
    mapping=[dict(table=d['table'],sheet=d['sheet_name'],field=f,excel_header=h,storage_type=t) for d in payload for f,h,t in zip(d['fields'],d['headers'],d['types'])]
    with (metadata/'excel_field_map.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(mapping[0]));w.writeheader();w.writerows(mapping)
    print(json.dumps({'sheets':len(payload),'rows_by_sheet':{d['sheet_name']:len(d['rows']) for d in payload},'english_only_check':'passed'}))

if __name__=='__main__':main()
