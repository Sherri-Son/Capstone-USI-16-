"""
Merge all team datasets into one table per NYC community district (CD) and one per ZIP code.
==========================================================================================
Decisions (agreed with team)
  1. ZIP -> CD uses Mingda's crosswalk (2023 city document; a ZIP in several CDs is split evenly).
     Arya's crosswalk (2020 ZCTA interior point, one CD per ZIP) is the fallback for ZIPs Mingda's
     lacks. Arya's alone leaves Bronx CD 7 and Manhattan CD 5 with no ZIPs and puts 11238/11239
     in parks, so it is not used as the main source.
  2. Demand = rider HOME ZIP (from Enrollee_Address; only the 5-digit ZIP is kept).
     Destinations = medical FACILITY ZIP, kept as a separate measure.
  3. DFTA (Department for the Aging) coverage = most recent contract period
     (FY2025 planned units; FY2026 exists only for the 9 standalone transportation contracts).
  4. One row per each of the 59 community districts. Disability counts for all boroughs
     come from the American Community Survey (ACS), table S1810, by PUMA
     (Public Use Microdata Area), which in NYC follow community districts.

Inputs (put in the same folder, or pass paths)
  --trips   NYC Wheelchair Providers (Aug 2026).xlsx            FOIL Request > DOH (tab All Data)
  --arya    CTAP_MAS_Aug_2026_Provider_Geography.xlsx           Arya (tabs ZIP to CD, DFTA OAC Sites)
  --mingda  Dollaride_Capstone_Dataset_Reproduced.xlsx          Mingda (Aging Contracts / Service Areas /
                                                                Service Plans / OAC Transport Directory)
  --ctg     ctg_zip_to_zone.csv                                 Sherri (CTG zones)
  --census_key  free key from https://api.census.gov/data/key_signup.html (required since May 2026).
                Or set it once in Colab:  import os; os.environ["CENSUS_KEY"] = "..."

Outputs (in --out)
  cd_master.csv           internal, full counts
  cd_master_public.csv    trip counts under 11 shown as "<11" (share this one)
  zip_master.csv          one row per NYC ZIP (home trips, facility trips, CD, CTG zone, OAC sites)
  zip_master_public.csv
  merge_qa.txt            totals and checks

Run in Colab:
  !pip -q install pandas openpyxl requests
  !python merge_cd_master.py --census_key YOUR_KEY
"""
import argparse
import os
import re

import numpy as np
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--trips", default="NYC Wheelchair Providers (Aug 2026).xlsx")
ap.add_argument("--arya", default="CTAP_MAS_Aug_2026_Provider_Geography.xlsx")
ap.add_argument("--mingda", default="Dollaride_Capstone_Dataset_Reproduced.xlsx")
ap.add_argument("--ctg", default="ctg_zip_to_zone.csv")
ap.add_argument("--acs_year", type=int, default=2023)
ap.add_argument("--no_acs", action="store_true")
ap.add_argument("--census_key", default=os.environ.get("CENSUS_KEY"))
ap.add_argument("--dfta_year", type=int, default=2025)
ap.add_argument("--out", default="merged")
args, _ = ap.parse_known_args()
os.makedirs(args.out, exist_ok=True)
qa = []

BORO = {1: "Manhattan", 2: "Bronx", 3: "Brooklyn", 4: "Queens", 5: "Staten Island"}
N_CD = {1: 12, 2: 12, 3: 18, 4: 14, 5: 3}
ALL_CDS = [b * 100 + n for b in N_CD for n in range(1, N_CD[b] + 1)]   # 59 districts


def zip5(s):
    return s.astype(str).str.extract(r"(\d{5})")[0]


def suppress(df, cols, k=11):
    out = df.copy()
    for c in cols:
        v = out[c].fillna(0).round(0).astype(int)
        out[c] = v.astype(object).where((v >= k) | (v == 0), f"<{k}")
    return out


# --------------------------------------------------------------------------- base: 59 CDs
cd = pd.DataFrame({"BoroCD": ALL_CDS})
cd["borough"] = cd.BoroCD // 100
cd["borough"] = cd["borough"].map(BORO)
cd["cd_name"] = cd.borough + " CD " + (cd.BoroCD % 100).astype(str)

# --------------------------------------------------------------------------- ZIP -> CD weights
zm = pd.read_excel(args.mingda, sheet_name="ZIP CD Crosswalk")[["ZIP Code", "BoroCD"]].dropna()
zm["zip"] = zm["ZIP Code"].astype(int).astype(str).str.zfill(5)
zm["BoroCD"] = zm["BoroCD"].astype(int)
zm = zm[zm.BoroCD.isin(ALL_CDS)][["zip", "BoroCD"]].drop_duplicates()
zm["src"] = "mingda_2023"
za = pd.read_excel(args.arya, sheet_name="ZIP to CD", header=3)
za["zip"] = za["ZCTA / ZIP code"].astype(int).astype(str).str.zfill(5)
za["BoroCD"] = pd.to_numeric(za["DCP code"], errors="coerce")
za = za[za.BoroCD.isin(ALL_CDS) & ~za.zip.isin(zm.zip)][["zip", "BoroCD"]]   # drops parks/airports
za["BoroCD"] = za.BoroCD.astype(int)
za["src"] = "arya_2020_fallback"
manual = pd.DataFrame([{"zip": "10464", "BoroCD": 210, "src": "manual (City Island = Bronx CD 10)"}])
xw = pd.concat([zm, za, manual[~manual.zip.isin(zm.zip)]], ignore_index=True)
xw["w"] = 1 / xw.groupby("zip")["BoroCD"].transform("count")
qa.append(f"ZIP->CD rows: {len(xw)} | ZIPs: {xw.zip.nunique()} | CDs covered: {xw.BoroCD.nunique()} of 59 | "
          f"sources: {xw.groupby('src').zip.nunique().to_dict()}")
zip_cds = xw.groupby("zip")["BoroCD"].apply(lambda s: ", ".join(str(v) for v in sorted(s)))


def by_cd(df, zipcol, aggs):
    """Aggregate trips to CDs, splitting a trip evenly across the CDs of its ZIP."""
    m = df.merge(xw[["zip", "BoroCD", "w"]], left_on=zipcol, right_on="zip", how="inner")
    out = {}
    for name, (col, how) in aggs.items():
        if how == "count":
            out[name] = m.groupby("BoroCD")["w"].sum()
        elif how == "sum":
            out[name] = (m[col].astype(float) * m["w"]).groupby(m["BoroCD"]).sum()
        elif how == "nunique":
            out[name] = m.groupby("BoroCD")[col].nunique()
    return pd.DataFrame(out), df[zipcol].isin(xw.zip).mean()


# --------------------------------------------------------------------------- MAS trips (Aug 2026)
t = pd.read_excel(args.trips, sheet_name="All Data",
                  usecols=["Company_Name", "med_reason", "Enrollee_Address", "Facility_Address",
                           "start_zip", "finish_zip", "Total_Trip_Cost", "standing_order"])
t["home_zip"] = t["Enrollee_Address"].astype(str).str.extract(r"(\d{5})(?:-\d{4})?\s*$")[0]
t["facility_zip"] = t["Facility_Address"].astype(str).str.extract(r"(\d{5})(?:-\d{4})?\s*$")[0]
t = t.drop(columns=["Enrollee_Address", "Facility_Address"])        # never keep addresses
t["dialysis"] = t["med_reason"].astype(str).str.contains("dialysis", case=False)
t["standing"] = t["standing_order"].astype(str).str.upper().isin(["Y", "YES", "TRUE", "1"])
home, home_match = by_cd(t, "home_zip", {
    "trips_by_home": (None, "count"),
    "riders_home_dialysis_trips": ("dialysis", "sum"),
    "standing_order_trips": ("standing", "sum"),
    "providers_serving_residents": ("Company_Name", "nunique"),
    "paid_usd_by_home": ("Total_Trip_Cost", "sum")})
fac, fac_match = by_cd(t, "facility_zip", {
    "trips_to_facilities_here": (None, "count"),
    "distinct_facility_zips": ("facility_zip", "nunique")})
qa.append(f"Trips: {len(t):,}")
qa.append(f"Home ZIP -> CD matched: {home_match:.1%} | facility ZIP -> CD matched: {fac_match:.1%}")
miss = t[~t.home_zip.isin(xw.zip)].home_zip.value_counts().head(10).to_dict()
qa.append(f"Top home ZIPs with no CD (mostly outside NYC): {miss}")
for d in (home, fac):
    d.index = d.index.astype(int)
cd = cd.merge(home, left_on="BoroCD", right_index=True, how="left") \
       .merge(fac, left_on="BoroCD", right_index=True, how="left")

# --------------------------------------------------------------------------- DFTA (Mingda)
ac = pd.read_excel(args.mingda, sheet_name="Aging Contracts")
sa = pd.read_excel(args.mingda, sheet_name="Aging Service Areas").dropna(subset=["BoroCD"])
sp = pd.read_excel(args.mingda, sheet_name="Aging Service Plans")
sa["BoroCD"] = sa["BoroCD"].astype(int)
sa = sa.merge(ac[["Contract ID", "Contract Type"]], on="Contract ID", how="left")
sa["is_transport"] = sa["Contract Type"].astype(str).str.contains("TRANSPORT", case=False)

units = (sp[(sp["Fiscal Year"] == args.dfta_year) & (sp["Value Status"] == "reported_positive")]
         .groupby("Contract ID")["Planned Units"].sum())
sa["n_cds"] = sa.groupby("Contract ID")["BoroCD"].transform("nunique")
sa = sa.join(units.rename("units"), on="Contract ID")
sa["units_split"] = sa["units"] / sa["n_cds"]                      # assumption: even split
dfta = sa.groupby("BoroCD").agg(
    dfta_contracts=("Contract ID", "nunique"),
    dfta_transport_contracts=("is_transport", lambda s: sa.loc[s.index][s]["Contract ID"].nunique()),
    dfta_transport_units_est=("units_split", "sum"),
    dfta_transport_contractors=("Contract ID", lambda s: "; ".join(sorted(
        ac.set_index("Contract ID").loc[sa.loc[s.index][sa.loc[s.index, "is_transport"]]["Contract ID"].unique(),
                                        "Contractor"].astype(str).unique()))),
)
dfta = dfta.rename(columns={"dfta_transport_units_est": f"dfta_transport_units_fy{args.dfta_year}_est"})
cd = cd.merge(dfta, left_on="BoroCD", right_index=True, how="left")
qa.append(f"DFTA contracts with positive FY{args.dfta_year} transportation units: {len(units)}")

# Older Adult Centers (OACs): current sites (Arya, NYC Open Data 2026) + 2023 directory w/ rides (Mingda)
oac = pd.read_excel(args.arya, sheet_name="DFTA OAC Sites", header=3)
oac["BoroCD"] = pd.to_numeric(oac["Community board"], errors="coerce")
cd = cd.merge(oac.groupby("BoroCD").size().rename("oac_sites_current"),
              left_on="BoroCD", right_index=True, how="left")
od = pd.read_excel(args.mingda, sheet_name="OAC Transport Directory").dropna(subset=["BoroCD"])
od["BoroCD"] = od["BoroCD"].astype(int)
od_g = od.groupby("BoroCD").agg(
    oac_with_transport_2023=("Program Name", "nunique"),
    oac_rides_per_week_2023=("Directory Average One Way Rides per Week",
                             lambda s: pd.to_numeric(s, errors="coerce").sum()))
cd = cd.merge(od_g, left_on="BoroCD", right_index=True, how="left")

# --------------------------------------------------------------------------- CTG zones (Sherri)
z = pd.read_csv(args.ctg, dtype={"zip": str})
z = z[pd.to_numeric(z["zone"], errors="coerce").notna()]
z["zone"] = z["zone"].astype(float).astype(int)
zc = z.merge(xw[["zip", "BoroCD"]], on="zip", how="inner")
ctg = zc.groupby("BoroCD")["zone"].apply(lambda s: ", ".join(str(v) for v in sorted(s.unique())))
cd = cd.merge(ctg.rename("ctg_zones"), left_on="BoroCD", right_index=True, how="left")

# --------------------------------------------------------------------------- ACS (Census) by PUMA
# Table S1810 (Disability Characteristics), 5-year estimates, by PUMA (Public Use Microdata Area).
# Variables are picked by LABEL, not number, because numbers shift between years.
WANT = {  # output column: (column group, label ending)
    "acs_population":            ("C01", "!!Total civilian noninstitutionalized population"),
    "acs_with_disability":       ("C02", "!!Total civilian noninstitutionalized population"),
    "acs_age65_74":              ("C01", "!!AGE!!65 to 74 years"),
    "acs_age75plus":             ("C01", "!!AGE!!75 years and over"),
    "acs_disabled_65_74":        ("C02", "!!AGE!!65 to 74 years"),
    "acs_disabled_75plus":       ("C02", "!!AGE!!75 years and over"),
    "acs_ambulatory":            ("C02", "!!With an ambulatory difficulty"),
    "acs_ambulatory_65plus":     ("C02", "!!With an ambulatory difficulty!!Population 65 years and over"),
}


def census_get(url):
    import requests
    if args.census_key:
        url += ("&" if "?" in url else "?") + f"key={args.census_key}"
    r = requests.get(url, timeout=90)
    if not r.text.lstrip()[:1] in "[{":
        raise RuntimeError(f"Census API did not return data ({r.status_code}): {r.text[:300]}")
    return r.json()


def load_acs():
    base = f"https://api.census.gov/data/{args.acs_year}/acs/acs5/subject"
    labels = {k: v["label"] for k, v in census_get(f"{base}/groups/S1810.json")["variables"].items()
              if k.endswith("E") and not k.endswith("EA")}
    pick = {}
    for col, (grp, ending) in WANT.items():
        hits = [k for k, lab in labels.items() if k.startswith(f"S1810_{grp}_") and lab.endswith(ending)]
        if not hits:
            qa.append(f"ACS: no variable found for {col} ({grp} ...{ending})")
            continue
        pick[col] = sorted(hits)[0]
        qa.append(f"ACS {col} = {pick[col]}: {labels[pick[col]]}")
    j = census_get(f"{base}?get=NAME,{','.join(pick.values())}"
                   "&for=public%20use%20microdata%20area:*&in=state:36")
    df = pd.DataFrame(j[1:], columns=j[0]).rename(columns={v: k for k, v in pick.items()})
    df.to_csv(f"{args.out}/acs_s1810_puma_raw.csv", index=False)
    return df


if not args.no_acs:
    try:
        a = load_acs()
        a = a[a["NAME"].str.contains("Community District", na=False)].copy()
        bmap = {"Manhattan": 1, "Bronx": 2, "Brooklyn": 3, "Queens": 4, "Staten Island": 5}
        vcols = [c for c in WANT if c in a.columns]
        rows = []
        for _, r in a.iterrows():
            m = re.search(r"(Manhattan|Bronx|Brooklyn|Queens|Staten Island) Community Districts? ([\d &,and]+)",
                          r["NAME"])
            if not m:
                continue
            nums = [int(n) for n in re.findall(r"\d+", m.group(2))]
            for n in nums:   # a PUMA covering 2 CDs is split evenly between them
                rec = {"BoroCD": bmap[m.group(1)] * 100 + n, "acs_puma_shared": len(nums)}
                rec.update({c: float(r[c]) / len(nums) for c in vcols})
                rows.append(rec)
        acs = pd.DataFrame(rows).groupby("BoroCD").agg({**{c: "sum" for c in vcols}, "acs_puma_shared": "max"})
        if {"acs_age65_74", "acs_age75plus"} <= set(acs):
            acs["acs_age65plus"] = acs.pop("acs_age65_74") + acs.pop("acs_age75plus")
        if {"acs_disabled_65_74", "acs_disabled_75plus"} <= set(acs):
            acs["acs_disabled_65plus"] = acs.pop("acs_disabled_65_74") + acs.pop("acs_disabled_75plus")
        cd = cd.merge(acs.round(0), left_on="BoroCD", right_index=True, how="left")
        qa.append(f"ACS {args.acs_year} 5-year S1810 matched to {acs.index.isin(ALL_CDS).sum()} of 59 CDs "
                  "(PUMAs covering 2 CDs are split evenly; see acs_puma_shared)")
    except Exception as e:
        qa.append(f"ACS not loaded ({e}). Pass --census_key, or use --no_acs.")

# --------------------------------------------------------------------------- gap indicators
num_cols = [c for c in cd.columns if c not in ("BoroCD", "borough", "cd_name", "ctg_zones",
                                               "dfta_transport_contractors")]
cd[num_cols] = cd[num_cols].fillna(0)
ucol = f"dfta_transport_units_fy{args.dfta_year}_est"
for col, name in [("acs_with_disability", "trips_per_1000_disabled"),
                  ("acs_ambulatory", "trips_per_1000_ambulatory"),
                  ("acs_disabled_65plus", "trips_per_1000_disabled_65plus"),
                  ("acs_age65plus", "trips_per_1000_age65plus")]:
    if col in cd:
        cd[name] = (cd.trips_by_home / cd[col].replace(0, np.nan) * 1000).round(1)
if "acs_age65plus" in cd:
    cd["dfta_units_per_1000_age65plus"] = (cd[ucol] / cd["acs_age65plus"].replace(0, np.nan) * 1000).round(1)
cd["trips_per_dfta_transport_contract"] = (
    cd.trips_by_home / cd.dfta_transport_contracts.replace(0, np.nan)).round(0)
cd["annualized_trips_per_dfta_unit"] = (cd.trips_by_home * 12 / cd[ucol].replace(0, np.nan)).round(1)
hi_demand = cd.trips_by_home >= cd.trips_by_home.quantile(0.75)
lo_supply = cd[ucol] <= cd[ucol].quantile(0.25)
cd["gap_flag"] = np.where(hi_demand & lo_supply, "high demand, low DFTA transport",
                  np.where(hi_demand, "high demand", ""))
cd = cd.sort_values("trips_by_home", ascending=False)
cd[num_cols] = cd[num_cols].round(1)

# --------------------------------------------------------------------------- ZIP table
nyc_zips = sorted(set(xw.zip) | set(z.zip))
zt = pd.DataFrame({"zip": nyc_zips})
zt["BoroCDs"] = zt.zip.map(zip_cds)
zt = zt.merge(z[["zip", "zone"]].rename(columns={"zone": "ctg_zone"}), on="zip", how="left")
zt = zt.merge(t.groupby("home_zip").size().rename("trips_by_home"), left_on="zip", right_index=True, how="left")
zt = zt.merge(t.groupby("facility_zip").size().rename("trips_to_facilities_here"),
              left_on="zip", right_index=True, how="left")
zt = zt.merge(t.groupby("home_zip")["Company_Name"].nunique().rename("providers_serving_residents"),
              left_on="zip", right_index=True, how="left")
oac["zip"] = zip5(oac["ZIP code"])
zt = zt.merge(oac.groupby("zip").size().rename("oac_sites_current"), left_on="zip", right_index=True, how="left")
zt[["trips_by_home", "trips_to_facilities_here", "providers_serving_residents", "oac_sites_current"]] = \
    zt[["trips_by_home", "trips_to_facilities_here", "providers_serving_residents", "oac_sites_current"]].fillna(0).astype(int)

# --------------------------------------------------------------------------- save + QA
trip_cols = ["trips_by_home", "riders_home_dialysis_trips", "standing_order_trips", "trips_to_facilities_here"]
cd.to_csv(f"{args.out}/cd_master.csv", index=False)
suppress(cd, trip_cols).to_csv(f"{args.out}/cd_master_public.csv", index=False)
zt.to_csv(f"{args.out}/zip_master.csv", index=False)
suppress(zt, ["trips_by_home", "trips_to_facilities_here"]).to_csv(f"{args.out}/zip_master_public.csv", index=False)

qa.append(f"CD rows: {len(cd)} (expected 59)")
qa.append(f"Trips assigned to a home CD: {int(cd.trips_by_home.sum()):,} of {len(t):,} "
          f"({cd.trips_by_home.sum() / len(t):.1%})")
qa.append(f"CDs with zero home trips: {cd.loc[cd.trips_by_home == 0, 'cd_name'].tolist()}")
qa.append(f"Gap-flagged CDs: {cd.loc[cd.gap_flag != '', ['cd_name', 'gap_flag']].values.tolist()}")
open(f"{args.out}/merge_qa.txt", "w").write("\n".join(qa))
print("\n".join(qa))
show = ["cd_name", "trips_by_home", "trips_to_facilities_here", "dfta_transport_contracts", ucol,
        "oac_sites_current", "ctg_zones", "gap_flag"]
print(cd[show].head(12).to_string(index=False))
