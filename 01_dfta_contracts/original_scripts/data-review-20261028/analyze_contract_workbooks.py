from pathlib import Path
import json,csv,re,hashlib,collections
from datetime import datetime,date
from difflib import SequenceMatcher
import openpyxl
ROOT=Path(r'C:/Users/wmdgod/Documents/ChatGPT/capstone')
SRC=ROOT/'sources/aging-20261020/Department of Aging'
OUT=ROOT/'tmp/data-review-20261028'
OUT.mkdir(parents=True,exist_ok=True)
cf=SRC/'DFTA_Contracts_Summary.xlsx'
af=SRC/'Annual_rides_by_volume.xlsx'
cw=openpyxl.load_workbook(cf,data_only=True); cs=cw['DFTA Contracts']
headers=[c.value for c in cs[3]]
records=[dict(zip(headers,[c.value for c in cs[r]]),excel_row=r) for r in range(4,125)]
assert all(x['DFTA ID'] and x['Source File'] for x in records)
norm=lambda s:re.sub(r'[^A-Z0-9]','',str(s or '').upper())
def count(col):return dict(collections.Counter(x[col] for x in records))
def groups(col):
    g=collections.defaultdict(list)
    for x in records:
        if x[col] is not None:g[str(x[col])].append(x['excel_row'])
    return {k:v for k,v in g.items() if len(v)>1}
def summary(rows):
    return {'count':len(rows),'amount_sum':sum(x['Not-to-Exceed Amount ($)'] for x in rows),'rows':[x['excel_row'] for x in rows]}
bytype={typ:summary([x for x in records if x['Contract Type']==typ]) for typ in count('Contract Type')}
byprogram={typ:summary([x for x in records if x['Program']==typ]) for typ in count('Program')}
pdfs={p.name for p in SRC.glob('*.pdf')}
sourcefiles={x['Source File'] for x in records}
missing=sorted(pdfs-sourcefiles)
missing_contracts=[s for s in missing if 'RFP' not in s]
byborough={b:summary([x for x in records if b in [p.strip() for p in str(x['Boroughs Served']).split(',')]]) for b in ['Manhattan','Brooklyn','Bronx','Queens','Staten Island','Citywide']}
datecols={c:{v:n for v,n in count(c).items()} for c in ['Term Begin','Term End','Term']}
def parsedate(v):return datetime.strptime(v,'%B %d, %Y').date()
asof=date(2026,10,28)
statuses=collections.Counter('term ended before as-of date' if parsedate(x['Term End'])<asof else 'term not started' if parsedate(x['Term Begin'])>asof else 'within stated term' for x in records)
fieldstats={}
for i,c in enumerate(headers,1):
    vals=[x[c] for x in records]
    fieldstats[c]={'column':openpyxl.utils.get_column_letter(i),'range':f'{openpyxl.utils.get_column_letter(i)}4:{openpyxl.utils.get_column_letter(i)}124','nonblank':sum(v is not None and str(v).strip()!='' for v in vals),'blank_rows':[x['excel_row'] for x in records if x[c] is None or str(x[c]).strip()==''],'distinct_nonblank':len(set(str(v) for v in vals if v is not None)),'python_types':dict(collections.Counter(type(v).__name__ for v in vals))}
boroughs=['Manhattan','Brooklyn','Bronx','Queens','Staten Island']
limits={'Manhattan':12,'Brooklyn':18,'Bronx':12,'Queens':14,'Staten Island':3}
cdrows=[]; unparsed=[]
for x in records:
    raw=x['Community Districts']
    if not raw or not re.search(r'\d',raw):
        unparsed.append({'row':x['excel_row'],'id':x['DFTA ID'],'borough':x['Boroughs Served'],'raw':raw,'reason':'missing or borough-wide/citywide, no explicit numeric community districts'})
        continue
    pieces=[p.strip() for p in raw.split(',')]
    current=x['Boroughs Served'] if x['Boroughs Served'] in boroughs else None
    seen=set()
    for piece in pieces:
        mentioned=next((b for b in boroughs if b in piece),None)
        if mentioned:current=mentioned
        numbers=re.findall(r'\d+\s*-\s*\d+|\d+',piece)
        if not current or not numbers:
            unparsed.append({'row':x['excel_row'],'raw':raw,'piece':piece,'reason':'unparsed'});continue
        for tok in numbers:
            ds=list(map(int,tok.split('-')))
            ns=range(ds[0],ds[1]+1) if len(ds)==2 else ds
            for n in ns:
                if not 1<=n<=limits[current]: raise ValueError((raw,current,n))
                seen.add((current,n))
    for b,n in sorted(seen):cdrows.append({'excel_row':x['excel_row'],'DFTA ID':x['DFTA ID'],'Contract Type':x['Contract Type'],'Program':x['Program'],'Borough':b,'CD':n,'Source File':x['Source File'],'raw':raw})
cdcounts=[]
for b in boroughs:
    for n in range(1,limits[b]+1):
        rows=[x for x in cdrows if x['Borough']==b and x['CD']==n]
        cdcounts.append({'Borough':b,'CD':n,'all_contract_rows':len(rows),'OAC_contract_rows':sum(x['Program']=='Older Adult Center' for x in rows),'Transportation_contract_rows':sum(x['Program']=='Transportation' for x in rows),'source_rows':','.join(str(x['excel_row']) for x in rows)})
filename_amount_mismatch=[]
for x in records:
    ma=re.search(r'_(\d+)(?: \(\d+\))?\.pdf$',x['Source File'])
    if ma and int(ma[1])!=x['Not-to-Exceed Amount ($)']:filename_amount_mismatch.append({'row':x['excel_row'],'file':x['Source File'],'filename_number':int(ma[1]),'cell_amount':x['Not-to-Exceed Amount ($)']})
aw=openpyxl.load_workbook(af,data_only=True)
ar=aw['OAC and Transportation Service']
annual=[dict(zip(['fy','type','program','units'],[ar.cell(r,c).value for c in range(12,16)]),excel_row=r) for r in range(6,479)]
programs=sorted(set(x['program'] for x in annual))
raw_by_year={fy:{'count':len([x for x in annual if x['fy']==fy]),'units':sum(x['units'] for x in annual if x['fy']==fy),'types':{t:sum(x['units'] for x in annual if x['fy']==fy and x['type']==t) for t in ['Older Adult Center','Transportation']}} for fy in sorted(set(x['fy'] for x in annual))}
annual_programs=[{'program':p,'type':next(x['type'] for x in annual if x['program']==p),'raw_rows':[x['excel_row'] for x in annual if x['program']==p],'FY2025':next((x['units'] for x in annual if x['program']==p and x['fy']=='FY2025'),None)} for p in programs]
annualids=set(programs); contractnames={x['Contractor'] for x in records}
normalized_names={norm(x):x for x in contractnames}
joinexamples=[]
for p in programs:
    stripped=re.sub(r'^(Older Adult Center|Transportation)\s*-\s*','',p)
    matches=[x for x in records if norm(stripped)==norm(x['Contractor'])]
    fuzzy=sorted([(SequenceMatcher(None,norm(stripped),norm(x['Contractor'])).ratio(),x) for x in records],key=lambda v:v[0],reverse=True)[:2]
    joinexamples.append({'annual_program':p,'stripped_program':stripped,'exact_contractor_rows':[x['excel_row'] for x in matches],'fuzzy_candidates_not_verified':[{'score':round(score,3),'contractor':x['Contractor'],'row':x['excel_row'],'id':x['DFTA ID']} for score,x in fuzzy]})
zero_cells=[]
vis=aw['Contracted Provider']
for r in range(3,137):
    for c,fy in [(2,'FY2023'),(3,'FY2024'),(4,'FY2025')]:
        if vis.cell(r,c).value==0:
            zero_cells.append({'cell':vis.cell(r,c).coordinate,'program':vis.cell(r,1).value,'fy':fy,'raw_records':sum(x['program']==vis.cell(r,1).value and x['fy']==fy for x in annual)})
dictionary_meanings=[
('DFTA ID','合同中的 DFTA 项目标识，同一编号可跨原合同/续约重复；不是车或乘客 ID。'),
('Contractor','签约机构法定名称，不等同于某个年度项目/服务站点。'),
('First Name','汇总表联系人名字，来源/时效需确认；用于联系，不是需求指标。'),
('Last Name','汇总表联系人姓氏，来源/时效需确认。'),
('Email','机构或联系人邮箱；不需要放入公开分析。'),
('Email Status','邮箱状态标签：valid、unknown、accept_all_unverifiable；验证方法未知，不代表合同有效或政府核验。'),
('Phone Number','联系号码，按文本保留。'),
('Contract Type','四种合同类别；OAC 综合服务合同与独立交通合同须分开。'),
('Program','Older Adult Center 或 Transportation，不能解释成 AAR/NEMT/WAV。'),
('Boroughs Served','文件所列服务行政区，多值或 Citywide；跨区合同不能与单区合同相加当独立合同总数。'),
('Community Districts','文件列示社区区范围，格式不统一，含区间/省略行政区/borough-wide/缺失；不是乘客出发地。'),
('Not-to-Exceed Amount ($)','合同规定最高金额，非实际支出；综合 OAC 金额非纯交通预算；跨年份/跨地区不可机械分摊。'),
('Term Begin','明列合同开始日期，目前存为英文文本；续约/修订完整性未知。'),
('Term End','明列合同结束日期，不能据旧文件推断当前停止服务或未来招标时间。'),
('Term','期限原文，当前 two/three year 文字；与起止日期核对。'),
('EIN','机构税务标识候选连接键，但年度服务量表无 EIN；同机构多个合同合理重复。'),
('Principal Address','签约机构主要地址，不能当作服务中心地址、乘客 OD、车辆基地或充电地点。'),
('DFTA PIN #','部门采购/合同标识，部分交通合同缺失；保留原文本。'),
('EPIN #','采购标识；本表完整且唯一，仍须结合合同年份及源文件解释。'),
('Contract #','注册/合同编号，绝大多数空白；空白不证明无合同或未注册。'),
('Source File','指向本包 PDF 的可核对文件名；本表逐行唯一，但漏列四份续约 PDF。')]
dictionary=[{'field':k,'meaning_and_limit':m,**fieldstats[k]} for k,m in dictionary_meanings]
report={
 'as_of':'2026-10-28','source_paths':{'contracts':str(cf),'annual':str(af)},
 'hashes':{'contracts':hashlib.sha256(cf.read_bytes()).hexdigest(),'annual':hashlib.sha256(af.read_bytes()).hexdigest(),'annual_old':hashlib.sha256((ROOT/'sources/nyc-aging/Annual_rides_by_volume.xlsx').read_bytes()).hexdigest()},
 'contract_data_range':'DFTA Contracts!A4:U124','data_record_count':len(records),'detail_total_L125':cs['L125'].value,'computed_detail_amount_sum':sum(x['Not-to-Exceed Amount ($)'] for x in records),
 'claimed_title_A2':cs['A2'].value,'summary_count_B7':cw['Summary']['B7'].value,'summary_amount_C7':cw['Summary']['C7'].value,
 'bytype':bytype,'byprogram':byprogram,'byborough_from_J_only':byborough,'date_distributions':datecols,'term_status_asof':dict(statuses),
 'duplicates':{k:groups(k) for k in ['DFTA ID','Contractor','EIN','DFTA PIN #','EPIN #','Contract #','Source File']},
 'fieldstats':fieldstats,'data_dictionary':dictionary,'sourcefiles_absent_on_disk':sorted(sourcefiles-pdfs),'pdf_files_without_summary_record':missing,'missing_contract_pdfs':missing_contracts,
 'pdf_count':len(pdfs),'contract_pdf_count':len([p for p in pdfs if 'RFP' not in p]),
 'filename_amount_mismatch':filename_amount_mismatch,'explicit_community_district_mentions':len(cdrows),'community_district_counts':cdcounts,'community_district_unresolved':unparsed,
 'annual':{'sheet_states':{s.title:s.sheet_state for s in aw},'raw_range':'OAC and Transportation Service!L6:O478','raw_rows':len(annual),'unique_programs':len(programs),'by_year':raw_by_year,'zero_cells_count':len(zero_cells),'zeros_without_raw_record':sum(x['raw_records']==0 for x in zero_cells),'zeros':zero_cells,'duplicate_keys':len(annual)-len(set((x['fy'],x['type'],x['program']) for x in annual)),'invalid_units':[x for x in annual if not isinstance(x['units'],(int,float)) or x['units']<=0]},
 'join_assessment':{'exact_annual_label_vs_legal_name':len(annualids&contractnames),'normalized_after_removing_type_prefix_matched_programs':sum(bool(x['exact_contractor_rows']) for x in joinexamples),'program_count':len(programs),'examples_and_unverified_candidates':joinexamples},
 'records':records,'annual_programs':annual_programs
}
(OUT/'excel_analysis_evidence.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
for filename,rows in [('contract_rows.csv',records),('contract_community_district_bridge.csv',cdrows),('community_district_counts.csv',cdcounts),('annual_programs.csv',annual_programs),('data_dictionary.csv',dictionary)]:
    with (OUT/filename).open('w',encoding='utf-8-sig',newline='') as f:
        wr=csv.DictWriter(f,fieldnames=list(rows[0]));wr.writeheader();wr.writerows(rows)
compact={k:v for k,v in report.items() if k in ['data_record_count','detail_total_L125','computed_detail_amount_sum','summary_count_B7','summary_amount_C7','bytype','byprogram','byborough_from_J_only','date_distributions','term_status_asof','pdf_count','contract_pdf_count','missing_contract_pdfs','filename_amount_mismatch','explicit_community_district_mentions','community_district_unresolved']}
compact['missingness']={k:{'blank_count':len(v['blank_rows']),'distinct':v['distinct_nonblank']} for k,v in fieldstats.items()}
compact['annual']={k:v for k,v in report['annual'].items() if k not in ['zeros']}
compact['join']={k:v for k,v in report['join_assessment'].items() if k!='examples_and_unverified_candidates'}
compact['duplicates']=report['duplicates']
print(json.dumps(compact,ensure_ascii=False,indent=2,default=str))
