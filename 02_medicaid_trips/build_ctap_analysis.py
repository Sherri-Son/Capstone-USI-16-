import os, json, csv, re, collections, difflib, shutil, zipfile
from datetime import datetime
import openpyxl
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.worksheet.table import Table, TableStyleInfo

ROOT=os.getcwd()
OUT=os.path.join(ROOT,"outputs","ctap-mas-aug-2026")
GIS=os.path.join(OUT,"gis_sources")
os.makedirs(OUT,exist_ok=True)
DL=r"C:\Users\aryda\Downloads"
TARGET=os.path.join(DL,"CTAP-MAS Provider Targets — Aug 2026.xlsx")
TRIPS=os.path.join(DL,"NYC Wheelchair Providers (Aug 2026).xlsx")
VEH=os.path.join(DL,"CTAP-MAS Vehicle Detail — Aug 2026 (VIN-level).xlsx")
DFTA=os.path.join(DL,"DFTA_Contracts_Summary - DFTA Contracts.csv")

zctas=json.load(open(os.path.join(GIS,"nyc_zctas.json"),encoding="utf-8"))
districts=json.load(open(os.path.join(GIS,"community_districts.json"),encoding="utf-8"))
aging=json.load(open(os.path.join(GIS,"nyc_aging_contracts.json"),encoding="utf-8"))

def inring(x,y,ring):
    inside=False; j=len(ring)-1
    for i in range(len(ring)):
        xi,yi=ring[i]; xj,yj=ring[j]
        if (yi>y)!=(yj>y) and x<(xj-xi)*(y-yi)/(yj-yi+1e-30)+xi:
            inside=not inside
        j=i
    return inside

def contains(geom,x,y):
    if not geom: return False
    coords=geom.get("coordinates",[])
    polys=coords if geom.get("type")=="MultiPolygon" else [coords] if geom.get("type")=="Polygon" else []
    for poly in polys:
        if not poly or not inring(x,y,poly[0]): continue
        if not any(inring(x,y,hole) for hole in poly[1:]): return True
    return False

def assign_cd(lon,lat):
    for d in districts:
        if contains(d.get("the_geom"),lon,lat): return str(d.get("boro_cd"))
    return ""

def norm(x): return re.sub(r"[^a-z0-9]","",str(x or "").lower())

def zip5(v):
    if v is None or str(v).strip()=="": return ""
    try: return str(int(float(v))).zfill(5)
    except: return re.sub(r"\D","",str(v))[:5].zfill(5)

borough_map={"kings":"Brooklyn","bronx":"Bronx","queens":"Queens","new york":"Manhattan","richmond":"Staten Island"}
def borough(county):
    s=str(county or "").strip()
    return borough_map.get(s.lower(),s or "Unknown")

def cd_label(code):
    if not code: return ("Unmapped","")
    b=code[0]; boroughs={"1":"Manhattan","2":"Bronx","3":"Brooklyn","4":"Queens","5":"Staten Island"}
    bname=boroughs.get(b,"Unknown"); n=int(code[1:]) if code[1:].isdigit() else 0
    limit={"1":12,"2":12,"3":18,"4":14,"5":3}.get(b,0)
    return bname,(f"CD {n:02d}" if n<=limit else f"JIA {n:02d}")

zipmeta={}
for z in zctas:
    zc=str(z["zcta5"]).zfill(5); lat=float(z["intptlat"]); lon=float(z["intptlon"])
    zipmeta[zc]={"lat":lat,"lon":lon,"cd":assign_cd(lon,lat)}

target_book=openpyxl.load_workbook(TARGET,data_only=True,read_only=False)
ts=target_book["CTAP Targets"]
th=[ts.cell(1,c).value for c in range(1,ts.max_column+1)]
targets=[]
for r in range(2,ts.max_row+1):
    row={th[c-1]:ts.cell(r,c).value for c in range(1,len(th)+1)}
    if row.get("Company"): targets.append(row)
target_by_norm={norm(r["Company"]):r for r in targets}

trip_book=openpyxl.load_workbook(TRIPS,data_only=True,read_only=True)
ws=trip_book["All Data"]; headers=[c.value for c in next(ws.iter_rows(min_row=1,max_row=1))]
ix={name:i for i,name in enumerate(headers)}
needed=["invoice_status","Service_mode","Company_Name","start_county","start_zip","finish_county","finish_zip","trip_leg_id","trip_legs","Facility_Address"]
assert all(h in ix for h in needed)
provider_trips=collections.Counter(); pickup=collections.Counter(); dropoff=collections.Counter()
provider_zip=collections.Counter(); facilities_by_zip=collections.Counter()
facility_addresses=collections.defaultdict(set); facility_providers=collections.defaultdict(set)
statuses=collections.Counter(); modes=collections.Counter()
trip_ids=collections.defaultdict(set); total_rows=eligible_rows=trip_legs_sum=0; missing_facility_zip=0
for row in ws.iter_rows(min_row=2,values_only=True):
    if not row or not row[ix["Company_Name"]]: continue
    total_rows+=1; statuses[row[ix["invoice_status"]]]+=1; modes[row[ix["Service_mode"]]]+=1
    if row[ix["invoice_status"]]!="Eligible" or str(row[ix["Service_mode"]]).strip().lower()!="wheelchair": continue
    eligible_rows+=1; p=str(row[ix["Company_Name"]]).strip(); provider_trips[p]+=1
    if row[ix["trip_leg_id"]] is not None: trip_ids[p].add(row[ix["trip_leg_id"]])
    trip_legs_sum+=float(row[ix["trip_legs"]] or 0)
    pb=borough(row[ix["start_county"]]); pz=zip5(row[ix["start_zip"]])
    db=borough(row[ix["finish_county"]]); dz=zip5(row[ix["finish_zip"]])