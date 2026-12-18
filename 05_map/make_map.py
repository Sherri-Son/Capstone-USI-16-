"""
Interactive map: NYC wheelchair demand, senior need, and DFTA senior transportation by community district
========================================================================================================
Makes ONE self-contained HTML file you can open in any browser or share.

Layers (pick one at a time, top-right menu)
  1. Need    - seniors (65+) with a disability                 acs_disabled_65plus
  2. Demand  - Medicaid wheelchair trips by riders' home        trips_by_home
  3. Supply  - DFTA rides per 1,000 seniors (FY2025)            dfta_units_per_1000_age65plus
  4. Gap     - high demand / low DFTA transport flag            gap_flag
Optional point layers (tick on/off)
  - Senior centers (Older Adult Centers), current sites
  - Medical destinations (trips ending in each ZIP code)
Hover any district to see all its numbers.

Inputs
  --merged   folder from merge_cd_master.py (uses cd_master.csv, zip_master_public.csv)
  --arya     CTAP_MAS_Aug_2026_Provider_Geography.xlsx (senior center points, ZIP center points)
  --cd_geojson  optional local file of community district boundaries. If omitted, the script
                downloads them from NYC Department of City Planning (needs internet; works in Colab).

Run in Colab
  !pip -q install folium pandas openpyxl requests shapely
  !python make_map.py
  -> merged/nyc_wheelchair_senior_map.html   (download and double-click to open)
"""
import argparse
import json
import os

import branca.colormap as cm
import folium
import pandas as pd
import requests

ap = argparse.ArgumentParser()
ap.add_argument("--merged", default="merged")
ap.add_argument("--arya", default="CTAP_MAS_Aug_2026_Provider_Geography.xlsx")
ap.add_argument("--cd_geojson", default=None)
ap.add_argument("--out", default=None)
args, _ = ap.parse_known_args()
out = args.out or os.path.join(args.merged, "nyc_wheelchair_senior_map.html")

CD_SOURCES = [   # official boundaries, tried in order
    "https://services5.arcgis.com/GfwWNkhOj9bNBqoJ/arcgis/rest/services/NYC_Community_Districts/"
    "FeatureServer/0/query?where=1%3D1&outFields=BoroCD&outSR=4326&f=geojson",
    "https://data.cityofnewyork.us/resource/jp9i-3b7y.geojson?$limit=100",
    "https://data.cityofnewyork.us/resource/5crt-au7u.geojson?$limit=100",
]
NEIGHBORHOOD = {  # NYC Planning community district names
    101: "Financial District", 102: "Greenwich Village & SoHo", 103: "Lower East Side & Chinatown",
    104: "Chelsea & Clinton", 105: "Midtown", 106: "Murray Hill & Stuyvesant Town",
    107: "Upper West Side", 108: "Upper East Side", 109: "Morningside & Hamilton Heights",
    110: "Central Harlem", 111: "East Harlem", 112: "Washington Heights & Inwood",
    201: "Mott Haven & Melrose", 202: "Hunts Point & Longwood", 203: "Morrisania & Crotona",
    204: "Highbridge & Concourse", 205: "Fordham & University Heights", 206: "Belmont & East Tremont",
    207: "Kingsbridge Heights & Bedford Park", 208: "Riverdale & Fieldston", 209: "Parkchester & Soundview",
    210: "Throgs Neck & Co-op City", 211: "Morris Park & Bronxdale", 212: "Williamsbridge & Baychester",
    301: "Greenpoint & Williamsburg", 302: "Fort Greene & Brooklyn Heights", 303: "Bedford-Stuyvesant",
    304: "Bushwick", 305: "East New York & Starrett City", 306: "Park Slope & Carroll Gardens",
    307: "Sunset Park", 308: "Crown Heights North", 309: "Crown Heights South",
    310: "Bay Ridge & Dyker Heights", 311: "Bensonhurst", 312: "Borough Park", 313: "Coney Island",
    314: "Flatbush & Midwood", 315: "Sheepshead Bay", 316: "Brownsville", 317: "East Flatbush",
    318: "Canarsie & Flatlands",
    401: "Astoria", 402: "Sunnyside & Woodside", 403: "Jackson Heights", 404: "Elmhurst & Corona",
    405: "Ridgewood & Maspeth", 406: "Rego Park & Forest Hills", 407: "Flushing & Whitestone",
    408: "Hillcrest & Fresh Meadows", 409: "Kew Gardens & Woodhaven", 410: "South Ozone Park & Howard Beach",
    411: "Bayside & Little Neck", 412: "Jamaica & Hollis", 413: "Queens Village", 414: "The Rockaways",
    501: "North Shore (St. George)", 502: "Mid-Island", 503: "South Shore",
}
SHARED = {  # district pairs whose numbers are split evenly from one shared area
    201: "Census numbers shared with Bronx CD 2", 202: "Census numbers shared with Bronx CD 1",
    203: "Census numbers shared with Bronx CD 6", 206: "Census numbers shared with Bronx CD 3",
    101: "Census numbers shared with Manhattan CD 2", 102: "Census numbers shared with Manhattan CD 1",
    105: "Census numbers shared with Manhattan CD 6", 106: "Census numbers shared with Manhattan CD 5",
    308: "Trip numbers shared with Brooklyn CD 9", 309: "Trip numbers shared with Brooklyn CD 8",
}


# --------------------------------------------------------------------------- boundaries
def load_cd_shapes():
    if args.cd_geojson:
        gj = json.load(open(args.cd_geojson))
    else:
        gj = None
        for url in CD_SOURCES:
            try:
                r = requests.get(url, timeout=60)
                r.raise_for_status()
                gj = r.json()
                if gj.get("features"):
                    print("District boundaries from:", url.split("?")[0])
                    break
            except Exception as e:
                print("Could not load", url.split("?")[0], "-", e)
        if not gj:
            raise SystemExit("No boundary file. Download NYC 'Community Districts' GeoJSON and pass --cd_geojson.")
    for f in gj["features"]:
        p = f["properties"]
        code = next((p[k] for k in ("BoroCD", "borocd", "boro_cd") if k in p), None)
        p["BoroCD"] = int(float(code))
    gj["features"] = [f for f in gj["features"] if f["properties"]["BoroCD"] % 100 <= 18]  # drop parks/airports
    return gj


# --------------------------------------------------------------------------- data
cd = pd.read_csv(os.path.join(args.merged, "cd_master.csv"))
cd["BoroCD"] = cd["BoroCD"].astype(int)
rec = cd.set_index("BoroCD").to_dict("index")
gj = load_cd_shapes()


def fmt(v, d=0):
    try:
        return f"{float(v):,.{d}f}"
    except (TypeError, ValueError):
        return "n/a"


for f in gj["features"]:
    code = f["properties"]["BoroCD"]
    r = rec.get(code, {})
    f["properties"].update({
        "name": f'{NEIGHBORHOOD.get(code, "")} ({r.get("cd_name", code)})',
        "need": r.get("acs_disabled_65plus"),
        "demand": r.get("trips_by_home"),
        "supply": r.get("dfta_units_per_1000_age65plus"),
        "gap": r.get("gap_flag") if isinstance(r.get("gap_flag"), str) and r.get("gap_flag") else "not flagged",
        "t_need": fmt(r.get("acs_disabled_65plus")),
        "t_seniors": fmt(r.get("acs_age65plus")),
        "t_amb": fmt(r.get("acs_ambulatory")),
        "t_demand": fmt(r.get("trips_by_home")),
        "t_rate": fmt(r.get("trips_per_1000_disabled_65plus"), 1),
        "t_dial": fmt(r.get("riders_home_dialysis_trips")),
        "t_fac": fmt(r.get("trips_to_facilities_here")),
        "t_prov": fmt(r.get("providers_serving_residents")),
        "t_supply": fmt(r.get("dfta_units_per_1000_age65plus"), 1),
        "t_units": fmt(r.get("dfta_transport_units_fy2025_est")),
        "t_contractor": r.get("dfta_transport_contractors") or "none listed",
        "t_oac": fmt(r.get("oac_sites_current")),
        "t_ctg": r.get("ctg_zones") or "n/a",
        "t_gap": r.get("gap_flag") if isinstance(r.get("gap_flag"), str) and r.get("gap_flag") else "not flagged",
        "t_note": SHARED.get(code, ""),
    })

# --------------------------------------------------------------------------- map
m = folium.Map(location=[40.70, -73.92], zoom_start=11, tiles=None, control_scale=True)
folium.TileLayer(
    tiles="https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
    attr="Esri, HERE, Garmin, OpenStreetMap contributors", name="Base map", control=False).add_to(m)

def make_tip():
    return folium.GeoJsonTooltip(
        fields=["name", "t_need", "t_seniors", "t_amb", "t_demand", "t_rate", "t_dial", "t_fac", "t_prov",
                "t_supply", "t_units", "t_contractor", "t_oac", "t_ctg", "t_gap", "t_note"],
        aliases=["<b>District</b>", "Seniors 65+ with a disability", "Seniors 65+", "People with walking difficulty",
                 "Wheelchair trips by residents (Aug 2026)", "  per 1,000 seniors with a disability",
                 "  of which dialysis", "Trips ending at facilities here", "Providers serving residents",
                 "DFTA rides per 1,000 seniors (FY2025)", "DFTA rides planned (FY2025, est.)",
                 "DFTA transportation contractor", "Senior centers (current)", "CTG zone(s)", "Gap flag", "Note"],
        sticky=True, style="font-size:12px; max-width:380px;")


def ramp(values, colors, caption):
    v = [x for x in values if pd.notna(x)]
    return cm.LinearColormap(colors, vmin=min(v), vmax=max(v), caption=caption)


LAYERS = [
    ("1. Need: seniors with a disability", "need",
     ramp(cd.acs_disabled_65plus, ["#fff5eb", "#fdae6b", "#e6550d", "#7f2704"],
          "Residents 65+ with a disability (ACS 2019-23)")),
    ("2. Demand: wheelchair trips by residents", "demand",
     ramp(cd.trips_by_home, ["#f7fbff", "#9ecae1", "#3182bd", "#08306b"],
          "Medicaid wheelchair trips by riders' home district, Aug 2026")),
    ("3. Supply: DFTA rides per 1,000 seniors", "supply",
     ramp(cd.dfta_units_per_1000_age65plus, ["#f7fcf5", "#a1d99b", "#31a354", "#00441b"],
          "DFTA transportation rides planned per 1,000 seniors, FY2025 (lighter = less)")),
]
GAP_COLORS = {"high demand, low DFTA transport": "#b2182b", "high demand": "#f4a582", "not flagged": "#e0e0e0"}

legend_html = {}
for i, (label, key, cmap) in enumerate(LAYERS):
    fg = folium.FeatureGroup(name=label, overlay=False, show=(i == 0))
    folium.GeoJson(
        gj,
        style_function=lambda f, key=key, cmap=cmap: {
            "fillColor": cmap(f["properties"][key]) if f["properties"][key] is not None
            and pd.notna(f["properties"][key]) else "#cccccc",
            "color": "#555", "weight": 0.7, "fillOpacity": 0.75},
        highlight_function=lambda f: {"weight": 3, "color": "#000"},
        tooltip=make_tip(),
    ).add_to(fg)
    fg.add_to(m)
    legend_html[label] = cmap._repr_html_()

fg = folium.FeatureGroup(name="4. Gap: high demand & low DFTA transport", overlay=False, show=False)
folium.GeoJson(
    gj,
    style_function=lambda f: {"fillColor": GAP_COLORS.get(f["properties"]["gap"], "#e0e0e0"),
                              "color": "#555", "weight": 0.7, "fillOpacity": 0.8},
    highlight_function=lambda f: {"weight": 3, "color": "#000"},
    tooltip=make_tip(),
).add_to(fg)
fg.add_to(m)
legend_html[fg.layer_name] = "".join(
    f'<div><span style="display:inline-block;width:14px;height:14px;background:{c};margin-right:6px;'
    f'border:1px solid #777"></span>{k}</div>' for k, c in GAP_COLORS.items()) + \
    '<div style="font-size:11px;color:#555;margin-top:4px">High demand = top 25% of districts for trips; ' \
    'low DFTA = bottom 25% for planned rides</div>'

# --------------------------------------------------------------------------- points
oac = pd.read_excel(args.arya, sheet_name="DFTA OAC Sites", header=3).dropna(subset=["Latitude", "Longitude"])
pts = folium.FeatureGroup(name="Senior centers (Older Adult Centers)", show=False)
for _, r in oac.iterrows():
    folium.CircleMarker([r.Latitude, r.Longitude], radius=3, color="#1b2a5b", fill=True, fill_opacity=0.9,
                        weight=1, tooltip=f"{r['Site / program']}<br>{r['Sponsor']}").add_to(pts)
pts.add_to(m)

zx = pd.read_excel(args.arya, sheet_name="ZIP to CD", header=3)
zx["zip"] = zx["ZCTA / ZIP code"].astype(int).astype(str).str.zfill(5)
zp = pd.read_csv(os.path.join(args.merged, "zip_master_public.csv"), dtype={"zip": str})
zp["fac"] = pd.to_numeric(zp["trips_to_facilities_here"], errors="coerce")   # "<11" -> hidden
zp = zp.merge(zx[["zip", "Interior latitude", "Interior longitude"]], on="zip").dropna(subset=["fac"])
zp = zp[zp.fac > 0]
fac = folium.FeatureGroup(name="Medical destinations (trips ending per ZIP)", show=False)
for _, r in zp.iterrows():
    folium.CircleMarker([r["Interior latitude"], r["Interior longitude"]], radius=max(3, (r.fac ** 0.5) / 2.5),
                        color="#d95f0e", fill=True, fill_opacity=0.5, weight=1,
                        tooltip=f"ZIP {r.zip}: {int(r.fac):,} trips ended at facilities here").add_to(fac)
fac.add_to(m)

# district labels (always on top, do not block hovering)
from shapely.geometry import shape
labels = folium.FeatureGroup(name="District names", show=True)
for f in gj["features"]:
    code = f["properties"]["BoroCD"]
    pt = shape(f["geometry"]).representative_point()      # a point guaranteed inside the shape
    full = NEIGHBORHOOD.get(code, "")
    short = full.split(" & ")[0].replace(" (St. George)", "")
    html = (f'<div class="cdlab"><div class="short">{short}</div>'
            f'<div class="full">{full}</div></div>')
    folium.Marker([pt.y, pt.x], icon=folium.DivIcon(html=html, icon_size=(0, 0)), interactive=False).add_to(labels)
labels.add_to(m)

folium.LayerControl(collapsed=False, position="topright").add_to(m)

# --------------------------------------------------------------------------- title + legend that follows the layer
legends = json.dumps(legend_html)
m.get_root().html.add_child(folium.Element(f"""
<div style="position:fixed;top:10px;left:50px;z-index:9999;background:white;padding:8px 12px;
     border-radius:6px;box-shadow:0 1px 4px rgba(0,0,0,.3);font-family:sans-serif;max-width:430px">
  <div style="font-size:16px;font-weight:bold">Wheelchair demand, senior need &amp; senior transportation</div>
  <div style="font-size:12px;color:#444">NYC community districts. Hover a district for details.
  Sources: Medicaid wheelchair trips (MAS, Aug 2026); NYC Aging/DFTA contracts (FY2025 plans);
  Census ACS S1810 (2019-23). Dollaride capstone, NYU CUSP.</div>
</div>
<style>
  .cdlab {{ transform: translate(-50%, -50%); text-align: center; white-space: nowrap; pointer-events: none;
           font-family: sans-serif; color: #1a1a1a; font-weight: 600;
           text-shadow: 0 0 3px #fff, 0 0 3px #fff, 0 0 3px #fff, 0 0 4px #fff; }}
  .cdlab .short {{ font-size: 10px; }}
  .cdlab .full {{ display: none; font-size: 12px; }}
  .zoom-mid .cdlab .short, .zoom-high .cdlab .short {{ display: none; }}
  .zoom-mid .cdlab .full {{ display: block; }}
  .zoom-high .cdlab .full {{ display: block; font-size: 13.5px; }}
  .zoom-low .cdlab {{ display: none; }}
  .leaflet-marker-pane .leaflet-div-icon {{ background: none; border: none; }}
</style>
<div id="legendbox" style="position:fixed;bottom:25px;left:10px;z-index:9999;background:white;padding:8px 10px;
     border-radius:6px;box-shadow:0 1px 4px rgba(0,0,0,.3);font-family:sans-serif;font-size:12px;max-width:440px"></div>
<script>
const LEG = {legends};
function showLegend(name) {{ document.getElementById('legendbox').innerHTML = '<b>' + name + '</b><br>' + (LEG[name] || ''); }}
document.addEventListener('DOMContentLoaded', function() {{
  showLegend(Object.keys(LEG)[0]);
  setTimeout(function() {{
    for (const k in window) {{
      if (k.startsWith('map_') && window[k] && window[k].on) {{
        const mp = window[k];
        mp.on('baselayerchange', function(e) {{ showLegend(e.name); }});
        const setZoomClass = function() {{
          const z = mp.getZoom(), c = mp.getContainer();
          c.classList.remove('zoom-low', 'zoom-mid', 'zoom-high');
          c.classList.add(z <= 9 ? 'zoom-low' : (z <= 11 ? 'zoom-codes' : (z === 12 ? 'zoom-mid' : 'zoom-high')));
        }};
        mp.on('zoomend', setZoomClass); setZoomClass();
      }}
    }}
  }}, 300);
}});
</script>
"""))

m.save(out)
print("Saved:", out)
