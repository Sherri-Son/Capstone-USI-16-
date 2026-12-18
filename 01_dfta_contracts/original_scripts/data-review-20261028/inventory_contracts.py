from pathlib import Path
import hashlib, subprocess, re, json, csv
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pypdf import PdfReader
import pypdfium2 as pdfium

ROOT=Path(r'C:/Users/wmdgod/Documents/ChatGPT/capstone')
SOURCE=ROOT/'sources/aging-20261020/Department of Aging'
OUT=ROOT/'tmp/data-review-20261028'
TXT=OUT/'contract-text'
TXT.mkdir(parents=True, exist_ok=True)
PDFTOTEXT=r'C:/Users/wmdgod/.cache/codex-runtimes/codex-primary-runtime/dependencies/native/poppler/Library/bin/pdftotext.exe'

def inspect(path):
    content=path.read_bytes()
    sha=hashlib.sha256(content).hexdigest()
    reader=PdfReader(path)
    dst=TXT/(path.stem+'.txt')
    doc=pdfium.PdfDocument(str(path))
    pages=[]
    for page in doc:
        tp=page.get_textpage()
        pages.append(tp.get_text_range())
        tp.close(); page.close()
    doc.close()
    dst.write_text('\f'.join(pages),encoding='utf-8')
    counts=[len(re.sub(r'\s','',p)) for p in pages]
    evidence=[]
    for i,page in enumerate(pages,1):
        s=re.sub(r'\s+',' ',page)
        for typ,pat in [
            ('OACN network contract',r'Older Adult Center Network\s*\(OACN\)\s*Scope of Services'),
            ('OAC contract',r'Older Adult Centers?\s*\(OAC\)\s*(?:Program\s*)?Scope of Services'),
            ('Transportation contract',r'(?:NYC Aging\s+)?Transportation Program\s+Scope of Services'),
            ('Transportation renewal contract',r'SENIOR TRANSPORTATION PROGRAM'),
            ('NORC contract',r'(?:NORC|Naturally Occurring Retirement Communit\w+).*?Scope of Services')]:
            m=re.search(pat,s,re.I)
            if m: evidence.append((typ,i,m.group(0)[:180]))
    # Short renewal contracts may instead identify transportation in the agency PIN and sole service row.
    first=' '.join(pages[:4])
    if not evidence and re.search(r'\d{5}TRAN\w+',first,re.I) and re.search(r'TRAN\s*-?\s*TRANSPORTATION',first,re.I):
        evidence=[('Transportation renewal contract',1,'Agency PIN contains TRAN and service table lists TRAN - TRANSPORTATION')]
    if 'RFP' in path.name.upper():
        family='RFP reference (not an awarded contract)'; status='verified_document_type_by_title'
        ev='Title: '+path.stem; ep='1'
    elif evidence:
        priority=['OACN network contract','OAC contract','Transportation contract','Transportation renewal contract','NORC contract']
        best=min(evidence,key=lambda e:priority.index(e[0]))
        family,ep,ev=best; status='verified_by_extracted_scope_title_not_full_manual_review'
    else:
        family='Unclassified contract'; status='tentative_needs_scope_review'; ep=''; ev=''
    readpct=round(sum(c>=100 for c in counts)/len(reader.pages)*100,1) if len(reader.pages) else 0
    quality='substantial_extractable_text' if readpct>=90 else ('mixed_extractable_and_sparse_pages' if readpct>=50 else 'mostly_sparse_or_scanned')
    sparse=[i+1 for i,c in enumerate(counts) if c<100]
    return {'relative_filename':str(path.relative_to(SOURCE)), 'pages':len(reader.pages), 'file_bytes':len(content),
            'sha256':sha, 'duplicate_of':'', 'filename_program_id':path.name.split('_')[0] if 'RFP' not in path.name.upper() else '',
            'family':family,'family_status':status,'family_evidence_page':ep,'family_evidence':ev,
            'text_quality':quality,'pages_with_100plus_nonspace_chars':sum(c>=100 for c in counts),'text_characters':sum(counts),
            'sparse_text_pages':';'.join(map(str,sparse)),'review_status':'batch_inventory_only',
            'extraction_status':'ok_pdfium',
            'text_file':str(dst.relative_to(OUT))}

paths=sorted(SOURCE.glob('*.pdf'))
rows=[]
for p in paths:
    try: rows.append(inspect(p))
    except Exception as e: rows.append({'relative_filename':p.name,'extraction_status':'error: '+str(e)})
rows.sort(key=lambda x:x['relative_filename'])
hashes=defaultdict(list)
for row in rows:
    if row.get('sha256'): hashes[row['sha256']].append(row['relative_filename'])
for row in rows:
    if row.get('sha256') and len(hashes[row['sha256']])>1: row['duplicate_of']=hashes[row['sha256']][0] if hashes[row['sha256']][0]!=row['relative_filename'] else ''
cols=list(rows[0])
with (OUT/'contract_inventory.csv').open('w',newline='',encoding='utf-8-sig') as f:
    writer=csv.DictWriter(f,fieldnames=cols); writer.writeheader(); writer.writerows(rows)
(OUT/'contract_inventory.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
ids=defaultdict(list)
for r in rows:
    if r.get('filename_program_id'): ids[r['filename_program_id']].append(r['relative_filename'])
summary={'pdf_files':len(rows),'total_pdf_pages':sum(r.get('pages',0) for r in rows),'families':dict(Counter(r.get('family','error') for r in rows)),
    'text_quality':dict(Counter(r.get('text_quality','error') for r in rows)),'exact_duplicate_groups':[v for v in hashes.values() if len(v)>1],
    'same_filename_program_id_multiple_files':{k:v for k,v in ids.items() if len(v)>1},
    'unclassified':[r['relative_filename'] for r in rows if r.get('family')=='Unclassified contract']}
(OUT/'contract_inventory_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(summary,ensure_ascii=False,indent=2))
