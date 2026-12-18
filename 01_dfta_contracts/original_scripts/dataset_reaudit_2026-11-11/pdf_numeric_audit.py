"""Independent re-audit against fresh source bytes; never changes the workbook."""
from pathlib import Path
from collections import defaultdict,Counter
from datetime import datetime,date
import json,io,zipfile,hashlib,re
import openpyxl,pdfplumber

ROOT=Path('C:/Users/wmdgod/Documents/ChatGPT/capstone')
OUT=ROOT/'tmp/dataset_reaudit_2026-11-11';OUT.mkdir(exist_ok=True,parents=True)
ARCHIVE=Path('C:/Users/wmdgod/Desktop/2026fall/capstone/FOIL Request-20261105T022416Z-1-001.zip')
WORKBOOK=Path('C:/Users/wmdgod/Desktop/2026fall/capstone/Dollaride_Capstone_Dataset_EN.xlsx')
wb=openpyxl.load_workbook(WORKBOOK,read_only=True,data_only=True)
tables={}
for s in wb:
 rows=list(s.values);tables[s.title]=[dict(zip(rows[0],r))|{'excel_row':i} for i,r in enumerate(rows[1:],2)]
contracts=tables['Aging Contracts']; plans=tables['Aging Service Plans']; budgets=tables['Transport Budgets'];areas=tables['Aging Service Areas']
P=defaultdict(list);B=defaultdict(list);A=defaultdict(list)
for r in plans:P[r['Contract ID']].append(r)
for r in budgets:B[r['Contract ID']].append(r)
for r in areas:A[r['Contract ID']].append(r)
checks=[];files=[];ambiguities=[];conflicts=[]
def fold(s):return re.sub(r'[^A-Z0-9]','',str(s).upper())
def clean(s):return re.sub(r'\s+',' ',s).strip()
def check(kind,c,expected,observed,extra=None):
 rec={'check':kind,'source_file':c['Source File'],'excel_row':c['excel_row'],'expected_source':expected,'observed_workbook':observed,'passed':expected==observed}
 if extra:rec.update(extra)
 checks.append(rec);return rec['passed']
def num(s):
 s=re.sub(r'[$,\s]','',str(s))
 return int(float(s)) if re.fullmatch(r'\d+(\.0+)?',s) else None
def dt(s):
 for fmt in ['%m/%d/%Y','%B %d, %Y']:
  try:return datetime.strptime(clean(s),fmt).date().isoformat()
  except ValueError:pass
 raise ValueError(s)
def dval(x):return x.date().isoformat() if isinstance(x,datetime) else str(x) if x is not None else None
def year_header(page, before, years):
 words=page.extract_words(x_tolerance=2,y_tolerance=3)
 candidates=[w for w in words if re.fullmatch(r'F(?:Y)?\d{2}',w['text']) and w['top']<before-2]
 lines=defaultdict(list)
 for w in candidates:lines[round(w['top']/4)*4].append(w)
 valid=[]
 for y,ww in lines.items():
  m={2000+int(re.search(r'\d+',w['text'])[0]):(w['x0']+w['x1'])/2 for w in ww}
  if all(year in m for year in years):valid.append((y,m))
 if not valid:return None
 return sorted(valid)[-1][1]
def extract_geometric_row(page,label_regex,years,previous_page=None):
 words=page.extract_words(x_tolerance=2,y_tolerance=3)
 # Match first cell labels using text line coordinates, independent of old parsed CSV values.
 label_matches=[w for w in words if re.fullmatch(label_regex,w['text']) and w['x0']<330]
 valid=[]
 for w in label_matches:
  heads=year_header(page,w['top'],years)
  if heads is None and previous_page is not None:heads=year_header(previous_page,previous_page.height,years)
  if heads and min(heads.values())>w['x0']:valid.append((w,heads))
 if not valid:return None
 w,heads=valid[0]
 sorted_centers=[heads[y] for y in years]
 values=[]
 for i,y in enumerate(years):
  center=heads[y]
  left=(sorted_centers[i-1]+center)/2 if i else center-(sorted_centers[1]-center)/2
  right=(center+sorted_centers[i+1])/2 if i+1<len(years) else center+(center-sorted_centers[i-1])/2
  selected=[v for v in words if abs(v['top']-w['top'])<5 and (v['x0']+v['x1'])/2>=left and (v['x0']+v['x1'])/2<right]
  raw=''.join(v['text'] for v in sorted(selected,key=lambda z:z['x0']))
  values.append(raw)
 return {'values':dict(zip(years,values)),'label':w['text'],'row_top':w['top'],'header_x':heads}

with zipfile.ZipFile(ARCHIVE) as z:
 members={Path(n).name:n for n in z.namelist() if n.endswith('.pdf') and '/Department of Aging/' in n}
 for idx,c in enumerate(contracts):
  cid=c['Contract ID'];fn=c['Source File'];member=members[fn];payload=z.read(member);sha=hashlib.sha256(payload).hexdigest()
  check('contract_id_pdf_hash',c,'AGING_C_'+sha[:16],cid)
  pdf=pdfplumber.open(io.BytesIO(payload));cache={};texts={}
  def page(n):
   if n not in cache:cache[n]=pdf.pages[n-1]
   return cache[n]
  def text(n):
   if n not in texts:texts[n]=page(n).extract_text(layout=False) or ''
   return texts[n]
  ppages=sorted(set(r['Source PDF Page'] for r in P[cid]));meta_page=A[cid][0]['Source PDF Page'];meta=text(meta_page);term_page=c['Term Source Page'];term=text(term_page)
  provider_source=re.search(r'Sponsor Name:\s*(.*?)\s*(?:DFTA ID:|NYC Aging ID:)',meta,re.S)
  if provider_source:
   source_name=clean(provider_source[1]);check('provider_name',c,fold(source_name),fold(c['Contractor']),{'source_page':meta_page,'source_text':source_name})
  else:
   check('provider_name_present',c,True,fold(c['Contractor']) in fold(meta+' '+text(2)),{'source_page':[meta_page,2]})
  idpage=meta_page
  idm=re.search(r'(?:DFTA|NYC Aging) ID:\s*([A-Z0-9]+)',meta)
  if idm is None and c['Contract Type']=='TRANSPORTATION_RENEWAL':
   idpage=3;idm=re.search(r'(?:DFTA|NYC Aging) ID:\s*([A-Z0-9]+)',text(3))
  check('dfta_id',c,idm[1] if idm else None,str(c['DFTA ID']),{'source_page':idpage})
  fam=c['Contract Type'];source_term=None
  if fam in ['OAC','OACN']:
   m=re.search(r'term of this Agreement begins on\s+([A-Za-z]+\s+\d+,\s+\d{4}).*?through\s+([A-Za-z]+\s+\d+,\s+\d{4})',clean(term),re.I)
  elif fam=='TRANSPORTATION_RENEWAL':
   m=re.search(r'term of this renewal contract shall be\s*(\d{1,2}/\d{1,2}/\d{4})\s*through\s*(\d{1,2}/\d{1,2}/\d{4})',clean(term),re.I)
  else:m=re.search(r'Contract Period:\s*(\d{1,2}/\d{1,2}/\d{4}).{0,10}?(\d{1,2}/\d{1,2}/\d{4})',clean(term))
  if m:
   source_term=tuple(dt(x) for x in m.groups());check('contract_start',c,source_term[0],dval(c['Term Begin']),{'source_page':term_page});check('contract_end',c,source_term[1],dval(c['Term End']),{'source_page':term_page})
  else:ambiguities.append({'file':fn,'kind':'term_parse_failed','page':term_page,'excerpt':clean(term)[:1000]})
  if fam=='TRANSPORTATION':
   bm=re.search(r'term of this Agreement begins on\s+([A-Za-z]+\s+\d+,\s+\d{4}).*?through\s+([A-Za-z]+\s+\d+,\s+\d{4})',clean(text(4)),re.I)
   if bm:check('dedicated_body_vs_appendix_term',c,tuple(dt(x) for x in bm.groups()),source_term,{'source_pages':[4,term_page]})
   else:ambiguities.append({'file':fn,'kind':'additional_dedicated_body_term_parse_failed','page':4})
  am=re.search(r'Contract Period:\s*(\d{1,2}/\d{1,2}/\d{4}).{0,10}?(\d{1,2}/\d{1,2}/\d{4})',clean(meta))
  if fam in ['OAC','OACN'] and am and source_term:
   appterm=tuple(dt(x) for x in am.groups());conflict=appterm!=source_term
   check('term_conflict_flag',c,str(conflict),c['Term Conflict Flag'],{'source_pages':[term_page,meta_page],'body_term':source_term,'appendix_term':appterm})
   if conflict:conflicts.append({'file':fn,'kind':'body_appendix_term_conflict','body':source_term,'appendix':appterm,'workbook_flag':c['Term Conflict Flag']})
  rm=re.search(r'Renewal Period:\s*(\d{1,2}/\d{1,2}/\d{4}).{0,10}?(\d{1,2}/\d{1,2}/\d{4})',clean(meta))
  if rm:
   check('listed_renewal_start',c,dt(rm[1]),dval(c['Listed Renewal Start']),{'source_page':meta_page});check('listed_renewal_end',c,dt(rm[2]),dval(c['Listed Renewal End']),{'source_page':meta_page})
  for pn in ppages:
   grp=[r for r in P[cid] if r['Source PDF Page']==pn];years=sorted(set(r['Fiscal Year'] for r in grp));pg=page(pn);pt=text(pn)
   for code in sorted(set(r['Service Code'] for r in grp)):
    code_rows=[r for r in grp if r['Service Code']==code]
    regex={'OAC_TRANSPORTATION_COMBINED':r'Transportation\d*','INDIVIDUAL_RIDES':r'Individual','GROUP_RIDES':r'Group','TRAN_RENEWAL_UNDEFINED':r'TRANSPORTATION'}[code]
    geom=extract_geometric_row(pg,regex,years,page(pn-1) if fn=='W19_PRESBYTERIAN_SENIOR_SERVICES_17378882.pdf' else None)
    for r in code_rows:
     if geom:
      raw=geom['values'][r['Fiscal Year']];v=num(raw)
      status='reported_positive' if v is not None and v>0 else 'reported_zero' if v==0 else 'dash_cells' if raw in ['-','–','—'] else 'blank_cells' if not raw else 'UNRESOLVED'
     else:raw=None;v=None;status='no_transportation_row' if code=='OAC_TRANSPORTATION_COMBINED' else 'service_row_not_listed'
     check('planned_units',r,v,r['Planned Units'],{'source_page':pn,'fiscal_year':r['Fiscal Year'],'service_code':code,'source_raw_cell':raw,'geometry':geom})
     check('plan_value_status',r,status,r['Value Status'],{'source_page':pn,'fiscal_year':r['Fiscal Year'],'source_raw_cell':raw})
     expected_unit={'OAC_TRANSPORTATION_COMBINED':'person_one_way_service_unit','INDIVIDUAL_RIDES':'person_one_way_ride','GROUP_RIDES':'group_one_way_ride_min_5_people','TRAN_RENEWAL_UNDEFINED':'undefined_original_contract_reference'}[code]
     check('plan_unit_category',r,expected_unit,r['Unit Type'],{'service_code':code,'definition_review':'OAC-NORC RFP physical pp57-58; Transportation RFP physical pp4,14,33,41. Renewal Article3.01 refers to unavailable original definitions.'})
     check('plan_comparable_unit_group',r,code,r['Comparable Unit Group'])
     check('plan_measurement_basis',r,'contract_plan',r['Measurement Basis'])
     if status=='UNRESOLVED':ambiguities.append({'file':fn,'kind':'geometric_cell_unresolved','page':pn,'raw':raw,'row':r['excel_row']})
     if source_term:
      fy=r['Fiscal Year'];start=f'{fy-1}-07-01';end=f'{fy}-06-30';cov='full_fiscal_year' if source_term[0]<=start and source_term[1]>=end else 'partial_fiscal_year'
      check('plan_period_coverage',r,cov,r['Period Coverage'],{'fiscal_year':fy,'source_term':source_term})
  for r in B[cid]:
   pn=r['Source PDF Page'];pg=page(pn);tt=pg.extract_tables();budgettables=[t for t in tt if any(row and any(cell and ('Contract' in cell and ('Funds' in cell or 'Amount' in cell)) for cell in row) for row in t)]
   source_amount=None;raw=None;fy=r['Fiscal Year']
   for table in budgettables:
    hdr=table[0]; col=next((i for i,v in enumerate(hdr) if v and re.search(r'F(?:Y)?'+str(fy)[-2:]+r'\b',v)),None)
    if col is not None:
     brow=next((row for row in table[1:] if row and row[0] and 'Contract' in row[0]),None)
     if brow:raw=brow[col];source_amount=num(raw);break
   check('budget_amount',r,source_amount,r['Budget USD'],{'source_page':pn,'fiscal_year':fy,'source_raw_cell':raw})
   if source_amount is None:ambiguities.append({'file':fn,'kind':'budget_table_parse_failed','page':pn,'year':fy})
   if source_term:
    start=max(source_term[0],f'{fy-1}-07-01');end=min(source_term[1],f'{fy}-06-30');cov='full_fiscal_year' if start==f'{fy-1}-07-01' and end==f'{fy}-06-30' else 'partial_fiscal_year'
    for key,ev in [('Period Start',start),('Period End',end),('Period Coverage',cov)]:check('budget_'+key.lower().replace(' ','_'),r,ev,dval(r[key]) if 'Period ' in key and key!='Period Coverage' else r[key],{'fiscal_year':fy})
   if fam=='TRANSPORTATION_RENEWAL':
    low=re.search(r'Contract Total Amount:\s*\$([\d,.]+)',clean(text(pn)));upper=sum(x['Budget USD'] for x in B[cid])
    if low and num(low[1])!=upper and not any(x.get('file')==fn and x.get('kind')=='budget_top_lower_conflict' for x in conflicts):conflicts.append({'file':fn,'kind':'budget_top_lower_conflict','source_page':pn,'upper_table_sum':upper,'lower_labeled_total':num(low[1]),'retained':'upper table annual columns','workbook_exposes_budget_conflict':False})
  files.append({'file':fn,'archive_member':member,'sha256':sha,'pages_checked':sorted(cache),'plan_rows':len(P[cid]),'budget_rows':len(B[cid]),'family':fam})
  pdf.close()
  if (idx+1)%10==0:print('Completed',idx+1,'/',len(contracts),flush=True)
result={'workbook':str(WORKBOOK),'workbook_sha256':hashlib.sha256(WORKBOOK.read_bytes()).hexdigest(),'archive':str(ARCHIVE),'method':'Read fresh archive PDF bytes with pdfplumber. Independently locate fiscal-year header centers and transportation row words, assign cells geometrically; budget extraction uses PDF ruling tables. Compare all current workbook plan/budget rows and contract name, ID, term and renewal fields. Source dates determine fiscal-period coverage. No old PASS metadata used as evidence.','summary':{'contracts':len(contracts),'plan_rows':len(plans),'budget_rows':len(budgets),'unique_pdf_pages_checked':sum(len(f['pages_checked']) for f in files),'checks':len(checks),'passed':sum(c['passed'] for c in checks),'failed':sum(not c['passed'] for c in checks)},'failures':[c for c in checks if not c['passed']],'ambiguities':ambiguities,'source_conflicts':conflicts,'files':files,'checks':checks}
(OUT/'pdf_numeric_audit.json').write_text(json.dumps(result,ensure_ascii=False,default=str,indent=2),encoding='utf-8')
print(json.dumps(result['summary']));print('FAILURES',json.dumps(result['failures'],ensure_ascii=False,default=str));print('CONFLICTS',json.dumps(conflicts,ensure_ascii=False))
