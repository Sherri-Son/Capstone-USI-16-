import os,json,csv

out=os.path.join(os.getcwd(),"outputs","ctap-mas-aug-2026")
gis=os.path.join(out,"gis_sources")
zctas=json.load(open(os.path.join(gis,"nyc_zctas.json"),encoding="utf-8"))
districts=json.load(open(os.path.join(gis,"community_districts.json"),encoding="utf-8"))

def read_csv(name):
    with open(os.path.join(out,name),encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))
def num(v):
    try: return float(v) if v not in (None,"") else None
    except: return None
def feature(geom,props):
    return {"type":"Feature","properties":props,"geometry":geom}
def save_geojson(name,features):
    with open(os.path.join(out,name),"w",encoding="utf-8") as f:
        json.dump({"type":"FeatureCollection","name":name.replace(".geojson",""),"crs":{"type":"name","properties":{"name":"urn:ogc:def:crs:OGC:1.3:CRS84"}},"features":features},f,ensure_ascii=False)

trips={r["ZIP5"]:r for r in read_csv("zip_trip_totals_xy.csv")}
zcta_features=[]
for z in zctas:
    zip5=str(z["zcta5"]).zfill(5)
    row=trips.get(zip5)
    if not row: continue
    props={"ZIP5":zip5,"PickupRecords":int(float(row["Pickup_Records"])),"DropoffRecords":int(float(row["Dropoff_Records"])),
           "TotalEndpoints":int(float(row["Total_Endpoints"])),"ProviderCount":int(float(row["Provider_Count"])),
           "DCPCode":row["DCP_Code"],"Borough":row["Borough"],"CommunityDistrict":row["Community_District"]}
    zcta_features.append(feature(z["the_geom"],props))
save_geojson("zip_trip_volume_polygons.geojson",zcta_features)

def point_features(filename,xfield,yfield,cast_int=()):
    out_features=[]
    for r in read_csv(filename):
        x=num(r[xfield]); y=num(r[yfield])
        if x is None or y is None: continue
        props={}
        for k,v in r.items():
            if k in (xfield,yfield): continue
            props[k]=int(float(v)) if k in cast_int and v not in ("",None) else (num(v) if k in cast_int else v)
        out_features.append(feature({"type":"Point","coordinates":[x,y]},props))
    return out_features

save_geojson("provider_zip_trips.geojson",point_features("provider_zip_trips_xy.csv","Longitude","Latitude",{"Trip_Records"}))
save_geojson("trip_facility_zip_counts.geojson",point_features("trip_facility_zip_xy.csv","Longitude","Latitude",{"Trip_Records","Distinct_Facility_Count","Provider_Count"}))
save_geojson("nyc_aging_oac_sites.geojson",point_features("dfta_oac_sites_xy.csv","Longitude","Latitude"))

cd_summary={r["DCP_Code"]:r for r in read_csv("dfta_by_cd.csv")}
cd_features=[]
for d in districts:
    code=str(d.get("boro_cd",""))
    r=cd_summary.get(code,{})
    props={"DCPCode":code,"Borough":r.get("Borough",""),"CommunityDistrict":r.get("Community_District",""),
           "DFTAListedContracts":int(float(r.get("Listed_Contracts") or 0)),"DFTAActiveAug2026":int(float(r.get("Active_Aug_2026") or 0)),
           "CurrentOACSites":int(float(r.get("Current_OAC_Sites") or 0)),"PickupRecords":int(float(r.get("Pickup_Records") or 0)),
           "DropoffRecords":int(float(r.get("Dropoff_Records") or 0)),"ZIPCount":int(float(r.get("ZIP_Count") or 0))}
    cd_features.append(feature(d["the_geom"],props))
save_geojson("community_district_trip_dfta_compare.geojson",cd_features)

manifest={
 "package":"CTAP-MAS August 2026 ArcGIS overlay layers",
 "coordinate_reference":"WGS 84 longitude/latitude (EPSG:4326)",
 "layers":{
   "disability_pop_bronx":"154 census tracts from existing ArcGIS map source geodatabase; PopWithDis and related attributes. Existing map source includes the Bronx only.",
   "zcta_trip_volume":"NYC 2020 ZCTA polygons with aggregate pickup/drop-off trip records for all providers.",
   "provider_zip_trips":"Provider x endpoint type x ZIP observed trip-record counts at ZCTA interior points.",
   "trip_facility_zip_counts":"Facility destinations summarized by ZIP, with no address-level source facility locations.",
   "nyc_aging_oac_sites":"Public NYC Aging funded Older Adult Center contract sites from the current public provider feed (updated 2026-10-27).",
   "community_district_compare":"DCP community-district polygons joined to supplied DFTA contract coverage listings and ZIP-interior-point trip counts."
 },
 "privacy":"No member IDs, VINs, member addresses, or exact trip Facility_Address values are included.",
 "coverage":"The existing disability-population tract layer found in the ArcGIS project is Bronx-only. ZIP and facility layers include Brooklyn, Queens, Bronx, and the rest of NYC where the ZIP exists in the ZCTA layer.",
 "notes":"Postal ZIPs do not have official boundary polygons; 2020 ZCTAs are approximate. DFTA contract terms in the supplied summary expire before August 2026. Exact August service coverage is not verified by that CSV."
}
with open(os.path.join(out,"ArcGIS overlay layer manifest.json"),"w",encoding="utf-8") as f: json.dump(manifest,f,ensure_ascii=False,indent=2)
print(json.dumps({"zcta_trip_polygons":len(zcta_features),"provider_zip_points":len(json.load(open(os.path.join(out,"provider_zip_trips.geojson"),encoding="utf-8"))["features"]),"community_districts":len(cd_features)},indent=2))