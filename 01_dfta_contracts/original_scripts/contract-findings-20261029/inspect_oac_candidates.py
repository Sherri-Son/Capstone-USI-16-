from pathlib import Path
import json,csv,re,collections
ROOT=Path(r'C:/Users/wmdgod/Documents/ChatGPT/capstone')
BASE=ROOT/'tmp/data-review-20261028'
OUT=ROOT/'tmp/contract-findings-20261029';OUT.mkdir(exist_ok=True,parents=True)
contracts=[r for r in csv.DictReader((BASE/'contract_rows.csv').open(encoding='utf-8-sig')) if r['Program']=='Older Adult Center']
out=[]
for r in contracts:
    pages=(BASE/'contract-text'/Path(r['Source File']).with_suffix('.txt')).read_text(encoding='utf-8').split('\f')
    found=[]
    for pi,p in enumerate(pages,1):
        if re.search(r'Service\s+Summary',p,re.I) and re.search(r'Transportation',p,re.I):
            lines=p.splitlines()
            tl=[]
            for i,l in enumerate(lines):
                if re.search('Transportation',l,re.I):tl.append('\n'.join(lines[max(0,i-1):i+5]))
            found.append({'page':pi,'transportation_lines':tl,'page_text':p})
    item={'id':r['DFTA ID'],'source_file':r['Source File'],'summary_row':r['excel_row'],'contractor':r['Contractor'],'candidates':found}
    out.append(item)
    print(r['DFTA ID'],[(f['page'],f['transportation_lines']) for f in found])
(OUT/'oac_candidates.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print('COUNTS',len(out),collections.Counter(len(x['candidates']) for x in out))
