from pathlib import Path
import json,zipfile,io,re,collections
from pypdf import PdfReader

ROOT=Path(__file__).parent
tables=json.loads((ROOT/'workbook_records.json').read_text(encoding='utf-8'))
z=zipfile.ZipFile(r'C:/Users/wmdgod/Desktop/2026fall/capstone/FOIL Request-20261105T022416Z-1-001.zip')
paths={Path(p).name:p for p in z.namelist() if p.lower().endswith('.pdf')}
areas=collections.defaultdict(list)
for a in tables['Aging Service Areas']:areas[a['Contract ID']].append(a)
boros={'Manhattan':1,'Bronx':2,'Brooklyn':3,'Queens':4,'Staten Island':5}
aliases={'BK':'Brooklyn','BX':'Bronx','MN':'Manhattan'}
results=[]; body_comparisons=[]
def norm(s):return re.sub(r'\s+',' ',s).strip()
def explicit_pairs(s):
    found=[];current=None
    # Parse explicit borough/CD lists (including ranges) without using workbook's prior parser.
    for m in re.finditer(r'(?:(Manhattan|Bronx|Brooklyn|Queens|Staten Island|BK|BX|MN)\s*)?CDs?\s*([\d\s,\-–and]+)',s,re.I):
        if m[1]:current=aliases.get(m[1],m[1].title())
        if not current:continue
        nums=[]
        for n in re.finditer(r'(\d+)(?:\s*[-–]\s*(\d+))?',m[2]):
            lo=int(n[1]);hi=int(n[2]) if n[2] else lo
            nums.extend(range(lo,hi+1))
        found.extend((current,n) for n in nums)
    return sorted(set(found))
for c in tables['Aging Contracts']:
    aa=areas[c['Contract ID']]; reader=PdfReader(io.BytesIO(z.read(paths[c['Source File']])))
    pg=int(aa[0]['Source PDF Page']);text=norm(reader.pages[pg-1].extract_text())
    body=norm(reader.pages[1].extract_text())
    observed=sorted((a['Borough'],int(a['Community District']) if a['Community District'] else None) for a in aa)
    raw=c['Community Districts Served']; basis=aa[0]['Geography Basis']
    expected=[];quote='';method=''
    if basis=='explicit_appendix_cd':
        m=re.search(r'Community Districts:\s*(.*?)(?:Contractor Address|Contract Term|Contract Dates|$)',text,re.I)
        quote=m[1][:900] if m else text
        expected=explicit_pairs(quote);method='independent_pdf_appendix_cd_parse'
    elif basis=='explicit_contract_cd':
        # New transportation contracts use plain borough/CD ranges in appendix.
        m=re.search(r'Community Districts:\s*(.*?)(?:Contractor Address|Contract Term|Contract Dates|$)',text,re.I)
        if m:
            quote=m[1][:900];expected=explicit_pairs(quote)
        if not expected:
            m=re.search(r'community districts?\s*([\d,\s\-–and]+)\s*in the Borough(?:s|\(s\))? of(?: the)?\s*(Bronx|Manhattan|Brooklyn|Queens|Staten Island)',text,re.I)
            if m:
                quote=m[0];nums=[]
                for n in re.finditer(r'(\d+)(?:\s*[-–]\s*(\d+))?',m[1]):nums.extend(range(int(n[1]),int(n[2] or n[1])+1))
                expected=sorted(set((m[2].title(),n) for n in nums))
        method='independent_pdf_contract_cd_parse'
    elif basis=='boroughwide_clause_expanded_to_cd_membership':
        m=re.search(r'(?:Brooklyn|borough)(?:.{0,150})',text,re.I);quote=m[0] if m else text
        expected=[('Brooklyn',n) for n in range(1,19)] if re.search('Brooklyn',text,re.I) else []
        method='borough_clause_membership_expansion_not_observed_district_supply'
    elif basis=='citywide_clause_kept_unallocated':
        m=re.search(r'.{0,60}(?:citywide|city-wide|City of New York).{0,60}',text,re.I);quote=m[0] if m else text
        expected=[('Citywide',None)] if m else [];method='citywide_unallocated'
    valid_borocd=all((int(a['BoroCD'])==boros[a['Borough']]*100+int(a['Community District'])) if a['BoroCD'] else a['Borough']=='Citywide' for a in aa)
    results.append({'source_file':c['Source File'],'contract_excel_row':c['excel_row'],'source_pdf_page':pg,'basis':basis,'observed':observed,'expected_pdf':expected,'source_quote':quote,'method':method,'matched':observed==expected,'borocd_valid':valid_borocd,'relation_rows':len(aa)})
    if basis=='explicit_appendix_cd':
        m=re.search(r'Community District\(s\)\s*(.*?)(?:of the Borough|hereinafter|WHEREAS|$)',body,re.I)
        if m:
            bquote=m[0][:1000];bpairs=explicit_pairs(bquote)
            body_comparisons.append({'source_file':c['Source File'],'contract_excel_row':c['excel_row'],'body_page':2,'appendix_page':pg,'body_quote':bquote,'body_pairs':bpairs,'appendix_pairs':expected,'scope_differs':bool(bpairs) and bpairs!=expected})
out={'coverage':{'contracts':len(results),'relations':sum(r['relation_rows'] for r in results),'matched_contracts':sum(r['matched'] for r in results),'matched_relations':sum(r['relation_rows'] for r in results if r['matched']),'borocd_failures':sum(not r['borocd_valid'] for r in results),'body_scope_comparisons':len(body_comparisons)},'exceptions':[r for r in results if not r['matched']],'body_scope_differences':[r for r in body_comparisons if r['scope_differs']],'results':results,'body_scope_comparisons':body_comparisons}
(ROOT/'service_area_audit.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in out.items() if k not in ['results','body_scope_comparisons']},ensure_ascii=False,indent=2))
