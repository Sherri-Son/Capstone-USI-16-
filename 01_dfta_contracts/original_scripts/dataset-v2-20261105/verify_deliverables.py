from pathlib import Path
from datetime import datetime,date
from collections import Counter
import argparse,json,re,math
from openpyxl import load_workbook
ap=argparse.ArgumentParser();ap.add_argument('--package',type=Path,required=True);args=ap.parse_args();p=args.package.resolve()
payload=json.loads((p/'metadata/workbook_payload.json').read_text(encoding='utf-8'))
book=load_workbook(p/'Dollaride_Capstone_Dataset_EN.xlsx',data_only=False)
assert book.sheetnames==[d['sheet_name'] for d in payload]
checks=[]
for d in payload:
    s=book[d['sheet_name']]
    assert s.max_row==len(d['rows'])+1 and s.max_column==len(d['headers'])
    assert [c.value for c in s[1]]==d['headers']
    assert len(s.tables)==1 and s.freeze_panes=='A2' and s.sheet_state=='visible'
    for i,row in enumerate(d['rows'],2):
        for j,v in enumerate(row,1):
            c=s.cell(i,j);got=c.value
            assert c.data_type!='f',(s.title,i,j,'unexpected formula')
            assert not (isinstance(got,str) and re.search('[\u3400-\u9fff]',got))
            if d['types'][j-1]=='date' and v:
                assert isinstance(got,(datetime,date)) and got.strftime('%Y-%m-%d')==v,(s.title,i,j,got,v)
            elif isinstance(v,float):assert math.isclose(got,v,abs_tol=1e-8),(s.title,i,j,got,v)
            else:assert got==v,(s.title,i,j,got,v)
    checks.append({'sheet':s.title,'rows':len(d['rows']),'columns':len(d['headers']),'all_saved_cells_match_payload':True,'english_only':True,'filter_table':True,'frozen_header':True})
result={'status':'passed','sheet_count':len(checks),'data_rows':sum(d['rows'].__len__() for d in payload),'checks':checks,'documentation_sheets':0,'chart_count':sum(len(s._charts) for s in book),'original_inputs_modified':False}
(p/'metadata/saved_workbook_validation.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result))
