import fs from 'node:fs/promises';
import path from 'node:path';
import {Workbook,SpreadsheetFile} from '@oai/artifact-tool';

const root=path.resolve(process.argv[2]);
const payload=JSON.parse(await fs.readFile(path.join(root,'metadata/workbook_payload.json'),'utf8'));
const qa=path.resolve(process.argv[3]);await fs.mkdir(qa,{recursive:true});
const wb=Workbook.create();
const col=n=>{let s='';for(n++;n;n=Math.floor((n-1)/26))s=String.fromCharCode(65+(n-1)%26)+s;return s;};
let idx=0;
for(const d of payload){
 const s=wb.worksheets.add(d.sheet_name);s.showGridLines=false;
 const values=d.rows.map(row=>row.map((v,j)=>d.types[j]==='date'&&v?new Date(v+'T00:00:00Z'):v));
 const matrix=[d.headers,...values];const range=s.getRangeByIndexes(0,0,matrix.length,d.headers.length);
 range.values=matrix;range.format={font:{name:'Arial',size:10},verticalAlignment:'center',wrapText:true,rowHeight:32};
 const widths=d.fields.map((f,j)=>{
   const typ=d.types[j];
   if(f==='document_family')return 36;
   if(f==='program_label_raw')return 52;
   if(typ==='date')return 15;
   if(typ==='integer'||typ==='number')return Math.max(17,Math.min(27,d.headers[j].length*.55));
   if(/name|address|service_area|description|condition|term_text|days_hours|coverage|excerpt|purpose/.test(f))return 46;
   if(/source_file|source_pdf|sha256/.test(f))return 58;
   if(/status|flag|scope|basis|unit|identifier|id$/.test(f))return 28;
   return 24;
 });
 widths.forEach((w,j)=>{
   s.getRange(`${col(j)}1:${col(j)}${matrix.length}`).format.columnWidth=w;
   const r=s.getRangeByIndexes(1,j,Math.max(values.length,1),1),t=d.types[j];
   if(t==='date')r.setNumberFormat('yyyy-mm-dd');
   else if(t==='integer')r.setNumberFormat(/year|page|source_row/.test(d.fields[j])?'0':'#,##0');
   else if(t==='number')r.setNumberFormat(/share|percentage/.test(d.fields[j])?'0.0':/#/.test(d.fields[j])?'#,##0':'#,##0.00');
   else r.setNumberFormat('@');
   if(/^(?:fiscal_year|source_document_year|community_district(?:_raw)?|borocd)$/.test(d.fields[j])||t==='date')r.format.horizontalAlignment='center';
 });
 // Fit populated rows to wrapped source text. Keep metadata readable without giant row gaps.
 values.forEach((row,i)=>{
   let lines=1;for(let j=0;j<row.length;j++){
     if(typeof row[j]==='string')lines=Math.max(lines,Math.ceil(row[j].length/(widths[j]*.95)));
   }
   s.getRangeByIndexes(i+1,0,1,d.headers.length).format.rowHeight=Math.max(30,Math.min(125,lines*14+10));
 });
 const t=s.tables.add(`A1:${col(d.headers.length-1)}${matrix.length}`,true,`Dataset${++idx}`);
 t.showFilterButton=true;
 range.format.borders={insideVertical:{style:'thin',color:'#D9E2E8'}};
 s.getRangeByIndexes(0,0,1,d.headers.length).format={fill:'#243E55',font:{name:'Arial',size:10,bold:true,color:'#FFFFFF'},wrapText:true,rowHeight:52,verticalAlignment:'center',horizontalAlignment:'center'};
 s.freezePanes.freezeRows(1);
}
wb.recalculate();
const result=await wb.inspect({kind:'sheet',include:'id,name',maxChars:5000});
await fs.writeFile(path.join(qa,'sheet_inspection.json'),JSON.stringify(result,null,2));
const errors=await wb.inspect({kind:'match',searchTerm:'#REF!|#DIV/0!|#VALUE!|#NAME\\?|#NUM!',options:{useRegex:true,maxResults:30},maxChars:2000});
await fs.writeFile(path.join(qa,'formula_error_scan.json'),JSON.stringify(errors,null,2));
await (await SpreadsheetFile.exportXlsx(wb)).save(path.join(root,'Dollaride_Capstone_Dataset_EN.xlsx'));
for(const d of payload){
 const end=col(Math.min(d.headers.length,7)-1);const maxrow=Math.min(d.rows.length+1,5);
 const img=await wb.render({sheetName:d.sheet_name,range:`A1:${end}${maxrow}`,format:'png',scale:1});
 await fs.writeFile(path.join(qa,d.sheet_name.replaceAll(' ','_')+'.png'),new Uint8Array(await img.arrayBuffer()));
}
console.log(JSON.stringify({workbook:path.join(root,'Dollaride_Capstone_Dataset_EN.xlsx'),worksheets:payload.length,language:'English',documentation_sheets:0}));
