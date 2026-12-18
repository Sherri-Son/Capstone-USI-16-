from pathlib import Path
import csv,json,re,collections
import pdfplumber

ROOT=Path(r'C:/Users/wmdgod/Documents/ChatGPT/capstone')
BASE=ROOT/'tmp/data-review-20261028'
OUT=ROOT/'tmp/contract-findings-20261029'
PDFDIR=ROOT/'sources/aging-20261020/Department of Aging'
OUT.mkdir(exist_ok=True,parents=True)
contracts=[r for r in csv.DictReader((BASE/'contract_rows.csv').open(encoding='utf-8-sig')) if r['Program']=='Older Adult Center']
candidates={x['id']:x for x in json.loads((OUT/'oac_candidates.json').read_text(encoding='utf-8'))}

def block(text,start,end):
    m=re.search(start+r'\s*(.*?)\s*'+end,text,re.S)
    return '\n'.join(x.strip() for x in m.group(1).strip().splitlines() if x.strip()) if m else None

out=[]
for ix,r in enumerate(contracts):
    ident=r['DFTA ID']
    source=r['Source File']
    existing=(BASE/'contract-text'/Path(source).with_suffix('.txt')).read_text(encoding='utf-8').split('\f')
    appendix_page=next((i+1 for i,p in enumerate(existing) if 'APPENDIX C' in p and 'Budget & Scope of Work' in p),None)
    candidates_pages=[x['page'] for x in candidates[ident]['candidates']]
    if ident=='W19':candidates_pages=[98]
    if not candidates_pages:candidates_pages=[appendix_page]
    with pdfplumber.open(PDFDIR/source) as pdf:
        metadata=pdf.pages[appendix_page-1].extract_text(layout=True)
        page_evidence=[]
        for pageno in candidates_pages:
            pg=pdf.pages[pageno-1]
            layout=pg.extract_text(layout=True)
            plain=pg.extract_text()
            rows=[s.strip() for s in layout.splitlines() if re.match(r'^\s*Transportation\d*\s*',s)]
            footnotes=[s.strip() for s in layout.splitlines() if re.search(r'\bTransportation:\s*includes',s)]
            words=pg.extract_words()
            trans_word=next((w for w in words if re.match(r'^Transportation\d*$',w['text']) and w['x0']<110),None)
            row_words=[]
            if trans_word:
                row_words=[w for w in words if abs((w['top']+w['bottom'])/2-(trans_word['top']+trans_word['bottom'])/2)<5]
            page_evidence.append({'page':pageno,'layout_text':layout,'plain_text':plain,'transportation_rows':rows,'footnotes':footnotes,'transportation_row_words':row_words})
    rows=[row for p in page_evidence for row in p['transportation_rows']]
    values=[None]*4;raw_cells=['']*4;status='unparsed';issue=''
    if len(rows)==1:
        raw_row=rows[0]
        content=re.sub(r'^Transportation\d*\s*','',raw_row)
        tokens=content.split()
        if len(tokens)==4 and all(re.fullmatch(r'\d[\d,]*',t) for t in tokens):
            raw_cells=tokens
            values=[int(t.replace(',','')) for t in tokens]
            status='positive_plan' if any(v>0 for v in values) else 'explicit_zero'
        elif not tokens:
            status='blank_cells'
        elif len(tokens)==4 and all(t in ['-','–','—'] for t in tokens):
            status='dash_cells';raw_cells=tokens
        else:
            issue='Unexpected tokens: '+repr(tokens)
    elif not rows:
        raw_row='';status='no_transportation_row'
    else:
        raw_row='\n'.join(rows);issue='Multiple Transportation rows'
    meta_plain='\n'.join(s.strip() for s in metadata.splitlines() if s.strip())
    record={
        'dfta_id':ident,'program_family':'OACN' if ident.startswith('W') else 'OAC',
        'source_file':source,'source_excel_row':int(r['excel_row']),
        'contractor_registry':r['Contractor'],
        'provider_appendix':block(meta_plain,r'Sponsor Name:',r'DFTA ID:'),
        'community_districts_appendix_raw':block(meta_plain,r'Community Districts:',r'Site Name and Address:'),
        'community_districts_registry':r['Community Districts'],
        'boroughs_registry':r['Boroughs Served'],
        'sites_raw':block(meta_plain,r'Site Name and Address:',r'Contract Period:'),
        'contract_period_raw':block(meta_plain,r'Contract Period:',r'Renewal Period:'),
        'term_begin_registry':r['Term Begin'],'term_end_registry':r['Term End'],
        'appendix_metadata_page':appendix_page,
        'transportation_table_page':page_evidence[0]['page'],
        'status':status,'transportation_row_raw':raw_row,
        'fy22_raw':raw_cells[0],'fy23_raw':raw_cells[1],'fy24_raw':raw_cells[2],'fy25_raw':raw_cells[3],
        'fy22_units':values[0],'fy23_units':values[1],'fy24_units':values[2],'fy25_units':values[3],
        'unit_label':'FYxx Units (contract planned service units; not established as vehicle trips or passengers)',
        'transportation_definition':' | '.join(f for p in page_evidence for f in p['footnotes']),
        'extraction_issue':issue,
        'metadata_page_text':metadata,
        'page_evidence':page_evidence,
    }
    out.append(record)
    print(ix+1,ident,status,values,'page',record['transportation_table_page'],issue,flush=True)
(OUT/'oac_transportation.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
flat=[{k:v for k,v in x.items() if k not in ['metadata_page_text','page_evidence']} for x in out]
with (OUT/'oac_transportation.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(flat[0]));w.writeheader();w.writerows(flat)
print('COUNTS',collections.Counter(x['status'] for x in out))
