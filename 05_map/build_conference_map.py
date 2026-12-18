#!/usr/bin/env python3
"""
build_conference_map.py

Builds the conference version of the NYC wheelchair demand vs. senior transport map:
one self-contained HTML file (3D districts, side panel, rankings, district cards)
that opens by double-click and works offline.

Three ways to feed it data
--------------------------
1. From your original folium map (easiest; pulls the districts, senior centers,
   medical destinations and labels straight out of it):
       python build_conference_map.py --from-folium nyc_wheelchair_senior_map.html

2. From a GeoJSON file of community districts:
       python build_conference_map.py --geojson districts.geojson

3. From Python / Colab with a GeoDataFrame:
       from build_conference_map import build_map
       build_map(cd_gdf, oac=oac_df, med=med_df, out="map.html")

What the district data needs
----------------------------
Required columns (one row per community district, polygon geometry in WGS84 lon/lat):
    BoroCD   int    community district code, e.g. 313
    name     str    e.g. "Coney Island (Brooklyn CD 13)"
    need     float  residents 65+ with a disability
    demand   float  Medicaid wheelchair trips by residents in the period
    supply   float  DFTA rides planned per 1,000 seniors
    gap      str    one of "high demand, low DFTA transport", "high demand", "not flagged"
                    (leave it out and the script computes it: top 25% demand AND
                    bottom 25% supply -> first; top 25% demand only -> second)

Optional display columns (formatted text shown on the district card). Missing ones are
filled in from the numbers above or shown as a dash:
    t_need t_demand t_supply t_rate t_seniors t_amb t_dial t_fac t_prov
    t_units t_oac t_ctg t_contractor t_note

Optional point layers:
    oac  senior centers:        columns lat, lon, name, operator
    med  medical destinations:  columns lat, lon, trips, zip

Requirements: Python 3.8+. Nothing else is required. If geopandas is installed you can
pass GeoDataFrames directly. The first build downloads the MapLibre map library
(about 800 KB) from cdn.jsdelivr.net and caches it next to this script, so build once
with internet; after that everything, including the output HTML, works offline.
"""

import argparse
import html
import json
import math
import os
import re
import sys
import urllib.request

MAPLIBRE_VERSION = "4.7.1"
MAPLIBRE_URLS = {
    "js": f"https://cdn.jsdelivr.net/npm/maplibre-gl@{MAPLIBRE_VERSION}/dist/maplibre-gl.js",
    "css": f"https://cdn.jsdelivr.net/npm/maplibre-gl@{MAPLIBRE_VERSION}/dist/maplibre-gl.css",
}
GAP_BOTH = "high demand, low DFTA transport"
GAP_DEMAND = "high demand"
GAP_NONE = "not flagged"

DEFAULT_SOURCES = (
    "<p><b>Sources.</b> Medicaid wheelchair trips (MAS, {period}), by rider's home district. "
    "NYC Aging/DFTA contracts, FY2025 plans. Census ACS S1810, 2019–23.</p>"
    "<p><b>Gap flag.</b> High demand = top 25% of districts by wheelchair trips; low DFTA = "
    "bottom 25% by planned rides per 1,000 seniors.</p>"
    "<p>Some joint districts share Census or trip figures; see each district's note. "
    "Dollaride capstone, NYU CUSP.</p>"
)

BOROUGHS = {1: "Manhattan", 2: "Bronx", 3: "Brooklyn", 4: "Queens", 5: "Staten Island"}


# --------------------------------------------------------------------------------------
# Geometry helpers (pure Python, no shapely needed)
# --------------------------------------------------------------------------------------
def _rdp(pts, eps):
    """Douglas-Peucker line simplification."""
    if len(pts) < 3:
        return pts
    (ax, ay), (bx, by) = pts[0], pts[-1]
    dx, dy = bx - ax, by - ay
    L = math.hypot(dx, dy)
    idx, dmax = 0, 0.0
    for i in range(1, len(pts) - 1):
        px, py = pts[i]
        d = abs(dy * (px - ax) - dx * (py - ay)) / L if L else math.hypot(px - ax, py - ay)
        if d > dmax:
            idx, dmax = i, d
    if dmax > eps:
        return _rdp(pts[: idx + 1], eps)[:-1] + _rdp(pts[idx:], eps)
    return [pts[0], pts[-1]]


def simplify_geometry(geom, tolerance=0.00012, digits=5):
    """Simplify a GeoJSON Polygon/MultiPolygon and return it as a MultiPolygon."""
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    out = []
    for poly in polys:
        rings = []
        for ring in poly:
            r = _rdp([tuple(p[:2]) for p in ring], tolerance)
            r = [[round(x, digits), round(y, digits)] for x, y in r]
            if len(r) >= 4:
                rings.append(r)
        if rings:
            out.append(rings)
    return {"type": "MultiPolygon", "coordinates": out}


def label_point(geom):
    """A point inside the largest polygon (pole-of-inaccessibility-lite: best grid point)."""
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]

    def area(r):
        return abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(r, r[1:] + r[:1]))) / 2

    poly = max(polys, key=lambda p: area(p[0]))
    outer = poly[0]

    def inside(x, y, ring):
        c = False
        for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
            if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / (y1 - y0) + x0:
                c = not c
        return c

    def edge_dist(x, y):
        best = float("inf")
        for ring in poly:
            for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
                dx, dy = x1 - x0, y1 - y0
                t = max(0, min(1, ((x - x0) * dx + (y - y0) * dy) / (dx * dx + dy * dy or 1)))
                best = min(best, math.hypot(x - x0 - t * dx, y - y0 - t * dy))
        return best

    xs, ys = [p[0] for p in outer], [p[1] for p in outer]
    best, bd = (sum(xs) / len(xs), sum(ys) / len(ys)), -1
    n = 24
    for i in range(1, n):
        for j in range(1, n):
            x = min(xs) + (max(xs) - min(xs)) * i / n
            y = min(ys) + (max(ys) - min(ys)) * j / n
            if inside(x, y, outer) and not any(inside(x, y, h) for h in poly[1:]):
                d = edge_dist(x, y)
                if d > bd:
                    best, bd = (x, y), d
    return best


# --------------------------------------------------------------------------------------
# Reading data
# --------------------------------------------------------------------------------------
def _to_features(cd):
    """Accept a GeoDataFrame, a FeatureCollection dict, or a list of features."""
    if hasattr(cd, "__geo_interface__"):  # GeoDataFrame
        if getattr(cd, "crs", None) is not None and cd.crs.to_epsg() not in (4326, None):
            cd = cd.to_crs(4326)
        fc = json.loads(cd.to_json())
        return fc["features"]
    if isinstance(cd, dict) and cd.get("type") == "FeatureCollection":
        return cd["features"]
    return list(cd)


def _rows(df):
    """Accept a pandas DataFrame, a list of dicts, or None."""
    if df is None:
        return []
    if hasattr(df, "to_dict"):
        return df.to_dict("records")
    return list(df)


def _short(name):
    return re.sub(r"\s*\(.*\)$", "", str(name))


def _quantile(vals, q):
    v = sorted(vals)
    pos = (len(v) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


def read_folium(path):
    """Pull districts, point layers and short labels out of the original folium HTML."""
    src = open(path, encoding="utf-8").read()

    # 1. district GeoJSON: the first FeatureCollection whose features carry BoroCD + need
    dec = json.JSONDecoder()
    cd = None
    for m in re.finditer(r'(?:_add\(\s*|=\s*)(\{"(?:type|crs|features|bbox)")', src):
        try:
            obj, _ = dec.raw_decode(src[m.start(1):])
        except ValueError:
            continue
        if not isinstance(obj, dict) or obj.get("type") != "FeatureCollection" or not obj.get("features"):
            continue
        props = obj["features"][0].get("properties", {})
        if "BoroCD" in props and "need" in props:
            cd = obj
            break
    if cd is None:
        sys.exit("Could not find the district GeoJSON (with BoroCD and need) in " + path)

    # 2. which feature group is which, from the layer control
    groups = {}
    for name, var in re.findall(r'"([^"]+)"\s*:\s*(feature_group_\w+)', src):
        n = name.lower()
        if "medical" in n or "destination" in n:
            groups[var] = "med"
        elif "senior" in n or "center" in n or "oac" in n:
            groups[var] = "oac"
        elif "label" in n or "name" in n:
            groups[var] = "lab"

    # 3. circle markers and their tooltips
    tips = dict(re.findall(r"(circle_marker_\w+)\.bindTooltip\(\s*`<div>\s*(.*?)\s*</div>`", src, re.S))
    oac, med = [], []
    pat = re.compile(
        r"var (circle_marker_\w+) = L\.circleMarker\(\s*\[([-\d.]+),\s*([-\d.]+)\],\s*(\{.*?\})\s*\)\.addTo\((\w+)\);",
        re.S,
    )
    for var, lat, lon, opts, grp in pat.findall(src):
        kind = groups.get(grp)
        tip = re.sub(r"\s+", " ", tips.get(var, "")).strip()
        lat, lon = float(lat), float(lon)
        if kind == "oac":
            parts = [html.unescape(re.sub(r"<[^>]+>", "", p)).strip() for p in tip.split("<br>")]
            oac.append({"lat": lat, "lon": lon, "name": parts[0], "operator": parts[1] if len(parts) > 1 else ""})
        elif kind == "med":
            t = re.search(r"([\d,]+)\s*trips", tip)
            z = re.search(r"ZIP\s*(\d+)", tip)
            r = re.search(r'"radius":\s*([\d.]+)', opts)
            med.append({"lat": lat, "lon": lon, "trips": int(t.group(1).replace(",", "")) if t else 0,
                        "zip": z.group(1) if z else "", "radius": float(r.group(1)) if r else None})

    # 4. short district labels (optional; falls back to names derived from the districts)
    labels = []
    for lat, lon, short in re.findall(
        r'L\.marker\(\s*\[([-\d.]+),\s*([-\d.]+)\].*?class=\\"short\\"\\u003e(.*?)\\u003c', src, re.S
    ):
        labels.append({"lat": float(lat), "lon": float(lon), "label": html.unescape(short)})
    if len(labels) != len(cd["features"]):
        labels = None
    return cd, oac, med, labels


# --------------------------------------------------------------------------------------
# Text for the panel, worked out from the data
# --------------------------------------------------------------------------------------
_WORDS = {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven",
          8: "Eight", 9: "Nine", 10: "Ten", 11: "Eleven", 12: "Twelve"}


def _join(names):
    names = [html.escape(n.split(" & ")[0]) for n in names]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def auto_text(props, period):
    by = lambda k, rev=True: sorted(props, key=lambda p: p[k], reverse=rev)
    flagged = sorted([p for p in props if p["gap"] == GAP_BOTH], key=lambda p: -p["demand"])
    d1, d2 = by("demand")[:2]
    lead = "far ahead of any other district" if d1["demand"] > 1.25 * d2["demand"] else "the most of any district"
    n = len(flagged)
    count = _WORDS.get(n, str(n))
    q = {
        "need": f"<b>Where the need is.</b> {_join([_short(p['name']) for p in by('need')[:3]])} "
                f"have the most seniors living with a disability.",
        "demand": f"<b>Where the trips come from.</b> {html.escape(_short(d1['name']))} residents took "
                  f"{d1['demand']:,.0f} wheelchair trips in {html.escape(period)}, {lead}.",
        "supply": f"<b>Where city senior transport is thin.</b> Lighter, lower districts get fewer planned DFTA "
                  f"rides per senior; {_join([_short(p['name']) for p in by('supply', False)[:3]])} get the fewest.",
        "gap": (f"<b>The mismatch.</b> {_join([_short(p['name']) for p in flagged])} "
                f"{'is' if n == 1 else 'are'} in the top quarter for wheelchair trips and the bottom quarter "
                f"for DFTA rides.") if n else "<b>The mismatch.</b> No district is in both the top quarter "
                                             "for wheelchair trips and the bottom quarter for DFTA rides.",
    }
    h1 = (f"{count} NYC district{'s' if n != 1 else ''} pair{'' if n != 1 else 's'} heavy wheelchair demand "
          f"with the thinnest senior transport") if n else "Wheelchair demand vs. senior transport in NYC"
    dek = (f"Medicaid wheelchair trips, seniors with a disability, and NYC Aging (DFTA) transportation rides "
           f"across {len(props)} community districts.")
    return h1, dek, q


# --------------------------------------------------------------------------------------
# Building the page
# --------------------------------------------------------------------------------------
def _fmt(v, nd=0):
    try:
        return f"{float(v):,.{nd}f}"
    except (TypeError, ValueError):
        return "—"


def _maplibre(kind, cache_dir):
    """Return the MapLibre JS or CSS text, downloading it once and caching it."""
    path = os.path.join(cache_dir, f"maplibre-gl-{MAPLIBRE_VERSION}.{kind}")
    if not os.path.exists(path):
        print(f"Downloading MapLibre {kind} (one time) ...")
        with urllib.request.urlopen(MAPLIBRE_URLS[kind], timeout=60) as r:
            data = r.read()
        with open(path, "wb") as f:
            f.write(data)
    return open(path, encoding="utf-8").read()


def build_map(cd, oac=None, med=None, labels=None, out="nyc_wheelchair_senior_map_conference.html",
              period="Aug 2026", title="Wheelchair Demand vs Senior Transport", headline=None, dek=None,
              sources_html=None, offline=True, simplify=0.00012, cache_dir=None):
    """
    Build the conference map.

    cd        GeoDataFrame / GeoJSON FeatureCollection / list of features (see module docstring)
    oac       senior centers: DataFrame or list of dicts with lat, lon, name, operator
    med       medical destinations: DataFrame or list of dicts with lat, lon, trips, zip (radius optional)
    labels    optional list of dicts with lat, lon, label, in the same order as the districts
    period    label for the trip month, e.g. "Aug 2026"
    headline, dek, sources_html   override the panel text (defaults are worked out from the data)
    offline   True: MapLibre is embedded so the file runs with no internet.
              False: the file loads MapLibre from cdn.jsdelivr.net (smaller file).
    Returns the output path.
    """
    cache_dir = cache_dir or os.path.dirname(os.path.abspath(__file__))
    feats = _to_features(cd)

    # ---- district properties -------------------------------------------------------
    props = []
    for f in feats:
        p = dict(f["properties"])
        for k in ("BoroCD", "name", "need", "demand", "supply"):
            if k not in p or p[k] is None:
                raise ValueError(f"District is missing required column '{k}': {p.get('name', p)}")
        p["BoroCD"] = int(p["BoroCD"])
        for k in ("need", "demand", "supply"):
            p[k] = float(p[k])
        props.append(p)

    if any("gap" not in p or not p["gap"] for p in props):
        hi_d = _quantile([p["demand"] for p in props], 0.75)
        lo_s = _quantile([p["supply"] for p in props], 0.25)
        for p in props:
            hd, ls = p["demand"] >= hi_d, p["supply"] <= lo_s
            p["gap"] = GAP_BOTH if hd and ls else GAP_DEMAND if hd else GAP_NONE
    bad = {p["gap"] for p in props} - {GAP_BOTH, GAP_DEMAND, GAP_NONE}
    if bad:
        raise ValueError(f"Unexpected gap values {bad}; use '{GAP_BOTH}', '{GAP_DEMAND}' or '{GAP_NONE}'.")

    defaults = {
        "t_need": lambda p: _fmt(p["need"]),
        "t_demand": lambda p: _fmt(p["demand"]),
        "t_supply": lambda p: _fmt(p["supply"], 1),
        "t_rate": lambda p: _fmt(p["demand"] / p["need"] * 1000, 1) if p["need"] else "—",
    }
    text_keys = ["t_need", "t_seniors", "t_amb", "t_demand", "t_rate", "t_dial", "t_fac", "t_prov",
                 "t_supply", "t_units", "t_contractor", "t_oac", "t_ctg", "t_note"]
    keep = ["BoroCD", "name", "need", "demand", "supply", "gap"] + text_keys
    out_feats = []
    for f, p in zip(feats, props):
        for k in text_keys:
            v = p.get(k)
            if v is None or (isinstance(v, float) and math.isnan(v)) or v == "":
                p[k] = defaults[k](p) if k in defaults else ("" if k in ("t_note", "t_contractor") else "—")
            else:
                p[k] = str(v)
        out_feats.append({"type": "Feature", "properties": {k: p[k] for k in keep},
                          "geometry": simplify_geometry(f["geometry"], simplify)})

    # ---- labels ---------------------------------------------------------------------
    if labels:
        lab = [[round(l["lat"], 5), round(l["lon"], 5), str(l["label"])] for l in labels]
    else:
        lab = []
        for f, p in zip(out_feats, props):
            x, y = label_point(f["geometry"])
            lab.append([round(y, 5), round(x, 5), _short(p["name"]).split(" & ")[0]])

    # ---- points -----------------------------------------------------------------------
    oac_out = [[round(float(r["lat"]), 5), round(float(r["lon"]), 5), str(r.get("name", "")),
                str(r.get("operator", "") or "")] for r in _rows(oac)]
    med_rows = _rows(med)
    tmax = max([float(r.get("trips", 0) or 0) for r in med_rows] or [1]) or 1
    med_out = []
    for r in med_rows:
        t = float(r.get("trips", 0) or 0)
        rad = r.get("radius")
        if rad is None or (isinstance(rad, float) and math.isnan(rad)):
            rad = 3 + math.sqrt(t / tmax) * 14
        med_out.append([round(float(r["lat"]), 5), round(float(r["lon"]), 5), round(float(rad), 2), int(t),
                        str(r.get("zip", ""))])

    data = {"cd": {"type": "FeatureCollection", "features": out_feats}, "oac": oac_out, "med": med_out,
            "lab": lab, "land": json.loads(LAND_GEOJSON)}

    # ---- text -------------------------------------------------------------------------
    h1_auto, dek_auto, q = auto_text(props, period)
    cfg = {"q": q, "period": period}
    sources = sources_html if sources_html is not None else DEFAULT_SOURCES.format(period=html.escape(period))

    def js_json(obj):  # safe to drop inside a <script> tag
        return json.dumps(obj, separators=(",", ":")).replace("</", "<\\/")

    if offline:
        css = "<style>" + _maplibre("css", cache_dir) + "</style>"
        js = "<script>" + _maplibre("js", cache_dir).replace("</script", "<\\/script") + "</script>"
    else:
        css = f'<link rel="stylesheet" href="{MAPLIBRE_URLS["css"]}">'
        js = f'<script src="{MAPLIBRE_URLS["js"]}"></script>'

    page = (TEMPLATE
            .replace("@@TITLE@@", html.escape(title))
            .replace("@@H1@@", headline if headline is not None else h1_auto)
            .replace("@@DEK@@", dek if dek is not None else dek_auto)
            .replace("@@SOURCES@@", sources)
            .replace("@@CFG@@", js_json(cfg))
            .replace("@@DATA@@", js_json(data))
            .replace("@@MAPLIBRE_CSS@@", css)
            .replace("@@MAPLIBRE_JS@@", js))
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(page)
    n_flag = sum(p["gap"] == GAP_BOTH for p in props)
    print(f"Wrote {out} ({os.path.getsize(out) / 1e6:.1f} MB): {len(props)} districts, {n_flag} flagged, "
          f"{len(oac_out)} senior centers, {len(med_out)} medical destinations.")
    return out


def show_in_notebook(path, height=820):
    """Display the built map inside a Jupyter / Colab cell."""
    from IPython.display import HTML, display
    src = open(path, encoding="utf-8").read()
    display(HTML(f'<iframe srcdoc="{html.escape(src)}" style="width:100%;height:{height}px;border:0"></iframe>'))


# --------------------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="Build the conference version of the NYC wheelchair/senior map.")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--from-folium", metavar="HTML", help="original folium map to pull the data from")
    src.add_argument("--geojson", metavar="FILE", help="GeoJSON of community districts (see columns above)")
    ap.add_argument("--oac", metavar="CSV", help="senior centers CSV: lat, lon, name, operator")
    ap.add_argument("--med", metavar="CSV", help="medical destinations CSV: lat, lon, trips, zip")
    ap.add_argument("--out", default="nyc_wheelchair_senior_map_conference.html")
    ap.add_argument("--period", default="Aug 2026", help='trip month label, e.g. "Aug 2026"')
    ap.add_argument("--online-libs", action="store_true",
                    help="load MapLibre from the web instead of embedding it (smaller file, needs internet)")
    a = ap.parse_args()

    oac = med = labels = None
    if a.from_folium:
        cd, oac, med, labels = read_folium(a.from_folium)
    else:
        cd = json.load(open(a.geojson, encoding="utf-8"))
    if a.oac or a.med:
        import csv
        if a.oac:
            oac = list(csv.DictReader(open(a.oac, encoding="utf-8")))
        if a.med:
            med = list(csv.DictReader(open(a.med, encoding="utf-8")))
    build_map(cd, oac=oac, med=med, labels=labels, out=a.out, period=a.period, offline=not a.online_libs)



# --------------------------------------------------------------------------------------
# Embedded assets: surrounding land (US Census counties via us-atlas) and the page template
# --------------------------------------------------------------------------------------
LAND_GEOJSON = r'''{"type":"FeatureCollection","features":[{"type":"Feature","properties":{"n":"Nassau"},"geometry":{"type":"Polygon","coordinates":[[[-73.4965,40.9229],[-73.4606,40.8671],[-73.4319,40.7236],[-73.4247,40.6103],[-73.5575,40.5819],[-73.7513,40.5896],[-73.7693,40.624],[-73.7262,40.6532],[-73.7262,40.7245],[-73.7011,40.7529],[-73.7693,40.8001],[-73.7154,40.8697],[-73.6759,40.8568],[-73.64,40.8929],[-73.5647,40.9161],[-73.4965,40.9229]]]}},{"type":"Feature","properties":{"n":"Hunterdon"},"geometry":{"type":"Polygon","coordinates":[[[-75.1906,40.5914],[-75.1475,40.6283],[-75.1081,40.6395],[-75.0183,40.6944],[-74.9681,40.7108],[-74.8891,40.7881],[-74.8245,40.7425],[-74.724,40.7194],[-74.7276,40.6326],[-74.7025,40.6214],[-74.7132,40.5836],[-74.7743,40.5037],[-74.7994,40.5158],[-74.7491,40.4238],[-74.8102,40.417],[-74.803,40.3852],[-74.8712,40.3774],[-74.8568,40.3465],[-74.943,40.3414],[-74.9681,40.3998],[-75.0578,40.4161],[-75.0722,40.4548],[-75.065,40.5364],[-75.1009,40.5682],[-75.1619,40.5639],[-75.1906,40.5914]]]}},{"type":"Feature","properties":{"n":"Orange"},"geometry":{"type":"Polygon","coordinates":[[[-74.3687,41.5913],[-74.2646,41.6325],[-74.2502,41.605],[-74.1282,41.5827],[-74.1354,41.6154],[-74.0528,41.581],[-73.9523,41.5896],[-73.999,41.5191],[-73.999,41.4547],[-73.981,41.4392],[-73.9487,41.3946],[-73.981,41.325],[-74.2359,41.1429],[-74.3687,41.2039],[-74.6953,41.3576],[-74.7563,41.4246],[-74.7527,41.4934],[-74.4763,41.5037],[-74.4082,41.575],[-74.3687,41.5913]]]}},{"type":"Feature","properties":{"n":"Suffolk"},"geometry":{"type":"MultiPolygon","coordinates":[[[[-72.0356,41.2554],[-72.0249,41.2709],[-71.9279,41.2898],[-72.0033,41.2528],[-72.0356,41.2554]]],[[[-72.1433,41.0982],[-72.1254,41.1154],[-72.0859,41.1016],[-72.0859,41.0587],[-72.1074,41.0887],[-72.1433,41.0982]]],[[[-72.2151,41.1832],[-72.1577,41.197],[-72.2007,41.16],[-72.2151,41.1832]]],[[[-73.4247,40.6103],[-73.4319,40.7236],[-73.4606,40.8671],[-73.4965,40.9229],[-73.4857,40.9461],[-73.4067,40.9204],[-73.3996,40.9556],[-73.3673,40.9315],[-73.2955,40.9247],[-73.2309,40.9049],[-73.1483,40.929],[-73.1411,40.9659],[-73.0801,40.9728],[-73.0442,40.9625],[-72.775,40.965],[-72.635,40.9822],[-72.5848,40.9977],[-72.4771,41.0518],[-72.4448,41.0862],[-72.4017,41.0973],[-72.3551,41.1403],[-72.2797,41.1583],[-72.2366,41.1566],[-72.3012,41.1119],[-72.3335,41.1068],[-72.2797,41.0802],[-72.2618,41.0424],[-72.2007,41.032],[-72.1613,41.0535],[-72.1038,40.9917],[-72.05,41.0063],[-71.9674,41.0475],[-71.9603,41.0716],[-71.8992,41.081],[-71.8562,41.0707],[-71.8741,41.0527],[-72.1146,40.9719],[-72.3946,40.8663],[-72.574,40.813],[-72.8648,40.7331],[-73.055,40.6661],[-73.2093,40.6309],[-73.3062,40.6206],[-73.3278,40.6334],[-73.4247,40.6103]]]]}},{"type":"Feature","properties":{"n":"Somerset"},"geometry":{"type":"Polygon","coordinates":[[[-74.724,40.7194],[-74.5553,40.758],[-74.5122,40.6979],[-74.523,40.6489],[-74.462,40.6738],[-74.4512,40.6541],[-74.4046,40.6669],[-74.4261,40.6197],[-74.462,40.5991],[-74.5122,40.5819],[-74.5266,40.5596],[-74.4584,40.496],[-74.5302,40.441],[-74.584,40.4178],[-74.6199,40.374],[-74.6522,40.3912],[-74.7204,40.3749],[-74.7491,40.4238],[-74.7994,40.5158],[-74.7743,40.5037],[-74.7132,40.5836],[-74.7025,40.6214],[-74.7276,40.6326],[-74.724,40.7194]]]}},{"type":"Feature","properties":{"n":"Bergen"},"geometry":{"type":"Polygon","coordinates":[[[-74.2107,41.1334],[-73.9057,40.9977],[-73.8949,40.9968],[-73.9164,40.9178],[-73.9344,40.8817],[-73.9846,40.7992],[-74.0169,40.8233],[-74.0995,40.776],[-74.1461,40.7864],[-74.1318,40.8199],[-74.121,40.8585],[-74.1425,40.9668],[-74.2502,40.9917],[-74.2718,41.0209],[-74.2107,41.1334]]]}},{"type":"Feature","properties":{"n":"Westchester"},"geometry":{"type":"Polygon","coordinates":[[[-73.981,41.3216],[-73.5431,41.3662],[-73.5503,41.2958],[-73.4821,41.2125],[-73.7262,41.1008],[-73.6544,41.0131],[-73.658,40.9848],[-73.6831,40.9487],[-73.7585,40.9126],[-73.7657,40.8766],[-73.9164,40.9178],[-73.8949,40.9968],[-73.8877,41.1291],[-73.9308,41.2047],[-73.9703,41.2477],[-73.9451,41.2906],[-73.981,41.3216]]]}},{"type":"Feature","properties":{"n":"Middlesex"},"geometry":{"type":"Polygon","coordinates":[[[-74.6199,40.374],[-74.584,40.4178],[-74.5302,40.441],[-74.4584,40.496],[-74.5266,40.5596],[-74.5122,40.5819],[-74.462,40.5991],[-74.3041,40.6085],[-74.2897,40.5922],[-74.2143,40.6042],[-74.2036,40.5931],[-74.2179,40.5587],[-74.2502,40.545],[-74.261,40.502],[-74.261,40.4651],[-74.2251,40.453],[-74.2466,40.4075],[-74.3543,40.325],[-74.3938,40.2795],[-74.4835,40.2537],[-74.4835,40.2735],[-74.6235,40.325],[-74.6199,40.374]]]}},{"type":"Feature","properties":{"n":"Rockland"},"geometry":{"type":"Polygon","coordinates":[[[-74.2359,41.1429],[-73.981,41.325],[-73.981,41.3216],[-73.9451,41.2906],[-73.9703,41.2477],[-73.9308,41.2047],[-73.8877,41.1291],[-73.8949,40.9968],[-73.9057,40.9977],[-74.2107,41.1334],[-74.2359,41.1429]]]}},{"type":"Feature","properties":{"n":"Fairfield"},"geometry":{"type":"Polygon","coordinates":[[[-73.5431,41.3662],[-73.5288,41.5269],[-73.518,41.6669],[-73.4965,41.6385],[-73.4462,41.5226],[-73.4426,41.4916],[-73.3852,41.5148],[-73.3744,41.4891],[-73.3098,41.4685],[-73.1878,41.4083],[-73.116,41.3319],[-73.0693,41.3009],[-73.1088,41.2296],[-73.1232,41.1789],[-73.1088,41.1686],[-73.1304,41.1472],[-73.177,41.1669],[-73.2632,41.1171],[-73.2883,41.1283],[-73.3708,41.1042],[-73.3529,41.0853],[-73.3888,41.0578],[-73.4929,41.0484],[-73.5718,41.002],[-73.6042,41.0149],[-73.658,40.9848],[-73.6544,41.0131],[-73.7262,41.1008],[-73.4821,41.2125],[-73.5503,41.2958],[-73.5431,41.3662]]]}},{"type":"Feature","properties":{"n":"Essex"},"geometry":{"type":"Polygon","coordinates":[[[-74.2718,40.8972],[-74.1318,40.8199],[-74.1461,40.7864],[-74.1677,40.7477],[-74.121,40.7417],[-74.1138,40.703],[-74.1354,40.6747],[-74.2107,40.691],[-74.2215,40.7073],[-74.2861,40.7219],[-74.3256,40.7168],[-74.3723,40.74],[-74.3687,40.7932],[-74.3364,40.8138],[-74.3256,40.9083],[-74.2718,40.8972]]]}},{"type":"Feature","properties":{"n":"Mercer"},"geometry":{"type":"Polygon","coordinates":[[[-74.943,40.3414],[-74.8568,40.3465],[-74.8712,40.3774],[-74.803,40.3852],[-74.8102,40.417],[-74.7491,40.4238],[-74.7204,40.3749],[-74.6522,40.3912],[-74.6199,40.374],[-74.6235,40.325],[-74.4835,40.2735],[-74.4835,40.2537],[-74.5445,40.2168],[-74.5625,40.1902],[-74.6163,40.1824],[-74.5876,40.1386],[-74.6235,40.1429],[-74.7097,40.1816],[-74.724,40.1507],[-74.7707,40.2151],[-74.8425,40.2503],[-74.8676,40.295],[-74.943,40.3414]]]}},{"type":"Feature","properties":{"n":"Hudson"},"geometry":{"type":"Polygon","coordinates":[[[-74.1461,40.7864],[-74.0995,40.776],[-74.0169,40.8233],[-73.9846,40.7992],[-74.0097,40.7649],[-74.0241,40.709],[-74.0456,40.6901],[-74.0708,40.6609],[-74.1605,40.6446],[-74.1354,40.6747],[-74.1138,40.703],[-74.121,40.7417],[-74.1677,40.7477],[-74.1461,40.7864]]]}},{"type":"Feature","properties":{"n":"Monmouth"},"geometry":{"type":"Polygon","coordinates":[[[-74.4835,40.2537],[-74.3938,40.2795],[-74.3543,40.325],[-74.2466,40.4075],[-74.2251,40.453],[-74.1354,40.4565],[-74.0492,40.4187],[-73.999,40.4109],[-73.9846,40.4487],[-73.9703,40.3714],[-73.981,40.2795],[-74.0313,40.1232],[-74.0313,40.1008],[-74.0708,40.0888],[-74.1067,40.1369],[-74.1533,40.1],[-74.243,40.1154],[-74.261,40.167],[-74.4082,40.1721],[-74.5517,40.0794],[-74.5876,40.1386],[-74.6163,40.1824],[-74.5625,40.1902],[-74.5445,40.2168],[-74.4835,40.2537]]]}},{"type":"Feature","properties":{"n":"Sussex"},"geometry":{"type":"Polygon","coordinates":[[[-74.9932,41.0922],[-74.9214,41.1386],[-74.8819,41.1807],[-74.8317,41.2872],[-74.7527,41.3465],[-74.6953,41.3576],[-74.3687,41.2039],[-74.5015,41.0862],[-74.6415,40.9642],[-74.6522,40.9212],[-74.7097,40.8989],[-74.7312,40.9212],[-74.7707,40.9109],[-74.9681,41.0948],[-74.9932,41.0922]]]}},{"type":"Feature","properties":{"n":"Union"},"geometry":{"type":"Polygon","coordinates":[[[-74.462,40.5991],[-74.4261,40.6197],[-74.4046,40.6669],[-74.4512,40.6541],[-74.462,40.6738],[-74.3723,40.74],[-74.3256,40.7168],[-74.2861,40.7219],[-74.2215,40.7073],[-74.2107,40.691],[-74.1354,40.6747],[-74.1605,40.6446],[-74.2036,40.6309],[-74.2036,40.5931],[-74.2143,40.6042],[-74.2897,40.5922],[-74.3041,40.6085],[-74.462,40.5991]]]}},{"type":"Feature","properties":{"n":"Morris"},"geometry":{"type":"Polygon","coordinates":[[[-74.7707,40.9109],[-74.7312,40.9212],[-74.7097,40.8989],[-74.6522,40.9212],[-74.6415,40.9642],[-74.5015,41.0862],[-74.5015,41.0424],[-74.4476,41.0544],[-74.3902,41.0123],[-74.3005,40.9994],[-74.2789,40.9736],[-74.2718,40.8972],[-74.3256,40.9083],[-74.3364,40.8138],[-74.3687,40.7932],[-74.3723,40.74],[-74.462,40.6738],[-74.523,40.6489],[-74.5122,40.6979],[-74.5553,40.758],[-74.724,40.7194],[-74.8245,40.7425],[-74.8891,40.7881],[-74.8173,40.837],[-74.8066,40.8817],[-74.7707,40.9109]]]}},{"type":"Feature","properties":{"n":"Passaic"},"geometry":{"type":"Polygon","coordinates":[[[-74.5015,41.0862],[-74.3687,41.2039],[-74.2359,41.1429],[-74.2107,41.1334],[-74.2718,41.0209],[-74.2502,40.9917],[-74.1425,40.9668],[-74.121,40.8585],[-74.1318,40.8199],[-74.2718,40.8972],[-74.2789,40.9736],[-74.3005,40.9994],[-74.3902,41.0123],[-74.4476,41.0544],[-74.5015,41.0424],[-74.5015,41.0862]]]}}]}'''

TEMPLATE = r'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>@@TITLE@@</title>
<meta name="claude:search" content="An interactive research map of New York City community districts comparing seniors with a disability, Medicaid wheelchair trips, and city-funded senior transportation rides. Switch between need, demand, supply and gap views, hover or click a district for its figures, and toggle senior centers and medical destinations. A conference-style choropleth with a frosted side panel on a soft pink and violet glow.">
@@MAPLIBRE_CSS@@
<style>
/* VOICE: a research figure at a conference — calm, exact, one finding up front.
   IDEA: a transit-agency planning map: the city as solid districts, no street noise.
   PICTURE: the choropleth itself, full height, with the original red gap flag.
   COLOUR and TYPE: the user's SPACE template — #f9f9f8 ground, pink/violet glow, glass panels, ink #1a2a3c; Helvetica/Arial.
   LAYOUT: fixed side panel (finding, view switch, legend, detail, ranking, sources) + map. */
:root{color-scheme:light;--bg:#f9f9f8;--panel:rgba(255,255,255,.62);--solid:#fff;--ink:#1a2a3c;--txt:#373f47;--mute:rgba(26,42,60,.58);--line:rgba(26,42,60,.15);--acc:#b2182b;--bar:#555}
*{box-sizing:border-box;min-width:0}
html,body{height:100%}
body{margin:0;background:var(--bg);color:var(--txt);font:15px/1.5 "Helvetica Neue",Helvetica,Arial,sans-serif;overflow:hidden}
body::before{content:"";position:fixed;inset:0;z-index:0;pointer-events:none;background:radial-gradient(34vw 32vw at 6% 70%,rgba(98,96,255,.5),transparent 70%),radial-gradient(40vw 28vw at 92% 8%,rgba(255,150,225,.42),transparent 70%),radial-gradient(36vw 30vw at 55% 78%,rgba(176,170,255,.3),transparent 70%),radial-gradient(28vw 24vw at 80% 96%,rgba(255,190,235,.35),transparent 70%)}
h1,h2,button,.num{font-family:inherit}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}
</style>
</head>
<body>
<style>
.app{position:relative;z-index:1;display:grid;grid-template-columns:400px minmax(0,1fr);height:100vh;min-height:640px}
.side{background:var(--panel);-webkit-backdrop-filter:blur(12px);backdrop-filter:blur(12px);border-right:1px solid var(--line);overflow-y:auto;padding:22px 22px 20px;display:flex;flex-direction:column;gap:20px}
.band{background:linear-gradient(100deg,#e8e4ff 0%,#f3e9ff 50%,#ffe6f6 100%);border-radius:10px;padding:18px 18px 16px;box-shadow:0 2px 6px rgba(26,42,60,.12)}
h1{font-size:25px;line-height:1.15;font-weight:800;margin:0;color:#000;text-wrap:balance}
.dek{color:#645e5e;margin:8px 0 0;font-size:14px}
.tabs{display:grid;grid-template-columns:repeat(4,1fr);gap:4px;background:#dff1f7;padding:4px;border-radius:10px}
.tabs button{font-size:13px;font-weight:700;color:var(--ink);background:none;border:0;border-radius:7px;font-family:inherit;min-height:44px;cursor:pointer;line-height:1.15}
.tabs button small{display:block;font-weight:400;color:#4a6470;font-size:11px}
.tabs button[aria-pressed=true]{background:#fff;box-shadow:0 1px 3px rgba(0,0,0,.18)}
.tabs button:focus-visible,.tog input:focus-visible,.rank button:focus-visible{outline:2px solid #6260ff;outline-offset:2px}
.q{font-size:14px;margin:0}.q b{font-weight:700;color:var(--ink)}
h2{font-size:13px;font-weight:700;margin:0 0 8px;color:var(--mute)}
.leg{display:flex;gap:2px}.leg div{flex:1}.leg i{display:block;height:12px;border-radius:2px}.leg span{display:block;font-size:11px;color:var(--mute);margin-top:3px;line-height:1.25}
.cat{display:flex;flex-direction:column;gap:5px;font-size:13.5px}.cat i{display:inline-block;width:14px;height:14px;border-radius:3px;vertical-align:-2px;margin-right:8px}
.rank{display:flex;flex-direction:column;gap:2px}
.rank button{display:grid;grid-template-columns:minmax(0,1fr) 64px;gap:2px 10px;text-align:left;background:none;border:0;padding:5px 6px;font-family:inherit;border-radius:6px;color:var(--txt);font-size:13px;cursor:pointer}
.rank button:hover,.rank button.on{background:rgba(255,255,255,.8)}
.rank .n{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.rank .v{text-align:right;font-variant-numeric:tabular-nums;font-weight:700;color:var(--ink)}
.rank .bar{grid-column:1/-1;height:4px;background:var(--line);border-radius:2px}.rank .bar i{display:block;height:100%;border-radius:2px;background:var(--bar)}
.card{background:rgba(255,255,255,.6);border:1px solid rgba(255,255,255,.75);border-radius:12px;padding:14px 16px;box-shadow:0 1px 4px rgba(26,42,60,.08)}
.card h3{margin:0 0 2px;font-size:17px;font-weight:800;color:#000}.card .sub{color:var(--mute);font-size:12.5px;margin:0 0 10px}
.kv{display:grid;grid-template-columns:1fr 1fr;gap:10px 14px}.kv div{font-size:12px;color:var(--txt);line-height:1.3}.kv b{display:block;font-size:19px;font-weight:800;color:var(--ink);white-space:nowrap}
.kv em{font-style:normal;font-size:11px;color:var(--mute)}
.more{margin-top:10px;font-size:12.5px;color:var(--txt)}.more p{margin:3px 0}.flag{display:inline-block;background:var(--acc);color:#fff;font-size:11.5px;font-weight:700;padding:2px 9px;border-radius:99px;margin-bottom:8px}
.empty{color:var(--mute);font-size:13.5px;margin:0}
.tog{display:flex;flex-direction:column;gap:4px;font-size:13.5px}.tog label{display:flex;align-items:center;gap:10px;min-height:32px;cursor:pointer}.tog input{width:18px;height:18px;accent-color:var(--ink)}
.dot{width:10px;height:10px;border-radius:50%;flex:none}
.src{font-size:11.5px;color:var(--mute);border-top:1px solid var(--line);padding-top:12px;margin-top:auto}.src p{margin:0 0 5px}.src b{color:var(--txt)}
.mapw{position:relative}
#map{position:absolute;inset:0;background:transparent}
.maplibregl-map{font-family:inherit}
.maplibregl-canvas:focus{outline:none}
.mk{pointer-events:none}
.lab{white-space:nowrap;text-align:center;font-size:var(--lf,10px);line-height:1.1;font-weight:700;color:#1a1a1a;text-shadow:0 0 3px #fff,0 0 3px #fff,0 0 4px #fff,0 0 2px #fff;pointer-events:none}
.lab.off{visibility:hidden}
.nolab .lab{display:none}
.boro{white-space:nowrap;font-size:13px;font-weight:800;color:var(--mute);pointer-events:none}
.tt .maplibregl-popup-content{font-size:12.5px;border-radius:8px;padding:6px 10px;box-shadow:0 2px 8px rgba(26,42,60,.22)}.tt .maplibregl-popup-tip{display:none}
.v3d{position:absolute;left:12px;top:12px;z-index:5;display:flex;gap:4px;background:rgba(255,255,255,.8);-webkit-backdrop-filter:blur(8px);backdrop-filter:blur(8px);padding:4px;border-radius:10px;box-shadow:0 1px 4px rgba(26,42,60,.15)}
.v3d button{font:inherit;font-size:13px;font-weight:700;color:var(--ink);background:none;border:0;border-radius:7px;min-height:36px;padding:0 14px;cursor:pointer}.v3d button[aria-pressed=true]{background:#dff1f7}
.hnote{position:absolute;left:12px;top:60px;z-index:5;font-size:11.5px;color:var(--mute);background:rgba(255,255,255,.7);padding:3px 8px;border-radius:6px}
.maplibregl-ctrl-attrib{font-size:10px}
.keys{position:absolute;right:14px;bottom:26px;z-index:500;background:rgba(255,255,255,.7);-webkit-backdrop-filter:blur(8px);backdrop-filter:blur(8px);color:var(--mute);font-size:11.5px;padding:5px 10px;border-radius:8px;border:1px solid rgba(255,255,255,.8)}
.load{position:absolute;inset:0;display:grid;place-items:center;color:var(--mute);z-index:600;pointer-events:none}
@media(max-width:860px){body{overflow:auto}.app{display:flex;flex-direction:column;height:auto}.mapw{order:-1;height:62vh;min-height:360px}.side{border-right:0;overflow:visible}.keys{display:none}}
</style>
<div class="app">
  <aside class="side">
    <header class="band">
      <h1>@@H1@@</h1>
      <p class="dek">@@DEK@@</p>
    </header>
    <nav class="tabs" aria-label="Map view">
      <button data-v="need">Need<small>seniors</small></button>
      <button data-v="demand">Demand<small>trips</small></button>
      <button data-v="supply">Supply<small>DFTA rides</small></button>
      <button data-v="gap">Gap<small>flag</small></button>
    </nav>
    <section><p class="q" id="q"></p></section>
    <section><h2 id="legT"></h2><div id="leg"></div></section>
    <section class="card" id="card" aria-live="polite"><p class="empty">Hover or click a district to see its figures.</p></section>
    <section><h2 id="rankT"></h2><div class="rank" id="rank"></div></section>
    <section><h2>Layers</h2>
      <div class="tog">
        <label><input type="checkbox" id="tOac"><span class="dot" style="background:#1b2a5b;border:1.5px solid #fff;box-shadow:0 0 0 1px #1b2a5b"></span>Senior centers (Older Adult Centers)</label>
        <label><input type="checkbox" id="tMed"><span class="dot" style="background:rgba(217,95,14,.5);border:1px solid #d95f0e"></span>Medical destinations, trips ending per ZIP</label>
        <label><input type="checkbox" id="tBase">Street basemap (needs internet)</label>
        <label><input type="checkbox" id="tLab" checked>District names (more appear as you zoom in)</label>
      </div>
    </section>
    <footer class="src">@@SOURCES@@</footer>
  </aside>
  <main class="mapw">
    <div id="map" role="region" aria-label="Map of NYC community districts"></div>
    <div class="v3d"><button id="b3" aria-pressed="true">3D</button><button id="b2" aria-pressed="false">Flat</button></div>
    <div class="hnote" id="hnote"></div>
    <div class="load" id="load">Loading districts…</div>
    <div class="keys">Keys 1–4 switch views · Esc resets · Right-drag to tilt</div>
  </main>
</div>
@@MAPLIBRE_JS@@
<script>window.__DATA__=@@DATA@@;window.__CFG__=@@CFG@@;</script>
<script>
{
const RAMPS={need:['#feedde','#fdbe85','#fd8d3c','#e6550d','#a63603'],demand:['#eff3ff','#bdd7e7','#6baed6','#3182bd','#08519c'],supply:['#edf8e9','#bae4b3','#74c476','#31a354','#006d2c']};
const GAPC={'high demand, low DFTA transport':'#b2182b','high demand':'#f4a582','not flagged':'#e0e0e0'};
const V={
  need:{k:'need',h:'need',hl:'seniors with a disability',title:'Residents 65+ with a disability',q:__CFG__.q.need,rank:'Most seniors with a disability',fmt:v=>Math.round(v).toLocaleString()},
  demand:{k:'demand',h:'demand',hl:'wheelchair trips',title:'Medicaid wheelchair trips by residents, '+__CFG__.period,q:__CFG__.q.demand,rank:'Most wheelchair trips',fmt:v=>Math.round(v).toLocaleString()},
  supply:{k:'supply',h:'supply',hl:'DFTA rides per 1,000 seniors',title:'DFTA rides planned per 1,000 seniors, FY2025',q:__CFG__.q.supply,rank:'Fewest DFTA rides per 1,000 seniors',fmt:v=>v.toFixed(1),asc:true},
  gap:{k:'gap',h:'demand',hl:'wheelchair trips',title:'Gap flag',q:__CFG__.q.gap,rank:'Flagged: high demand, low DFTA transport'}
};
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const short=n=>n.replace(/\s*\(.*\)$/,'');
const $=id=>document.getElementById(id);
const RM=matchMedia('(prefers-reduced-motion: reduce)').matches;
let view='gap',feats=[],breaks={},sel=null,hov=null,byCD={},bbox={},BB=null,is3d=true,LABS=[],moved=false,ready=false,map;
const PITCH=52,BEAR=-17;
try{
map=new maplibregl.Map({container:'map',attributionControl:false,maxPitch:70,minZoom:8.5,maxZoom:15,center:[-73.93,40.70],zoom:9.6,pitch:PITCH,bearing:BEAR,
  style:{version:8,sources:{},layers:[{id:'bg',type:'background',paint:{'background-color':'#dde5ee'}}]}});
map.addControl(new maplibregl.NavigationControl({visualizePitch:true}),'top-right');
map.addControl(new maplibregl.ScaleControl({unit:'imperial'}),'bottom-left');
map.addControl(new maplibregl.AttributionControl({compact:true,customAttribution:'Land: US Census (us-atlas)'}),'bottom-right');
}catch(e){$('load').textContent='This browser cannot draw the 3D map (WebGL is turned off).';}
function quint(k){const v=feats.map(f=>f.properties[k]).sort((a,b)=>a-b);return [.2,.4,.6,.8].map(p=>v[Math.floor(p*(v.length-1))]).concat(v[v.length-1]).concat([v[0]])}
function baseColor(){if(view==='gap')return['match',['get','gap'],'high demand, low DFTA transport',GAPC['high demand, low DFTA transport'],'high demand',GAPC['high demand'],GAPC['not flagged']];
  const b=breaks[view],R=RAMPS[view],e=1e-9;return['step',['get',V[view].k],R[0],b[0]+e,R[1],b[1]+e,R[2],b[2]+e,R[3],b[3]+e,R[4]]}
function colorX(){return['case',['boolean',['feature-state','sel'],false],'#6260ff',['boolean',['feature-state','hov'],false],'#9b98ff',baseColor()]}
function heightX(){const k=V[view].h,v=feats.map(f=>f.properties[k]);return is3d?['interpolate',['linear'],['get',k],Math.min(...v),150,Math.max(...v),3800]:0}
function legend(){document.documentElement.style.setProperty('--bar',view==='gap'?'#b2182b':RAMPS[view][4]);const v=V[view];$('legT').textContent=v.title;
  if(view==='gap'){$('leg').innerHTML='<div class="cat">'+Object.entries(GAPC).map(([k,c])=>`<span><i style="background:${c}"></i>${k[0].toUpperCase()+k.slice(1)} (${feats.filter(f=>f.properties.gap===k).length})</span>`).join('')+'</div>';return}
  const b=breaks[view],lo=b[5];$('leg').innerHTML='<div class="leg">'+RAMPS[view].map((c,i)=>`<div><i style="background:${c}"></i><span>${i?v.fmt(b[i-1]):v.fmt(lo)}–<wbr>${v.fmt(b[i])}</span></div>`).join('')+'</div>'}
function ranking(){const v=V[view];$('rankT').textContent=v.rank;let rows,max;
  if(view==='gap'){rows=feats.map(f=>f.properties).filter(p=>p.gap==='high demand, low DFTA transport').sort((a,b)=>b.demand-a.demand);
    $('rank').innerHTML=rows.map(p=>`<button data-cd="${p.BoroCD}" class="${sel===p.BoroCD?'on':''}"><span class="n">${esc(short(p.name))}</span><span class="v">${esc(p.t_demand)}</span><span class="n" style="grid-column:1/-1;color:var(--mute);font-size:12px">${esc(p.t_supply)} DFTA rides per 1,000 seniors · ${esc(p.t_demand)} wheelchair trips</span></button>`).join('');return}
  rows=feats.map(f=>f.properties).sort((a,b)=>v.asc?a[v.k]-b[v.k]:b[v.k]-a[v.k]).slice(0,8);max=Math.max(...feats.map(f=>f.properties[v.k]));
  $('rank').innerHTML=rows.map(p=>`<button data-cd="${p.BoroCD}" class="${sel===p.BoroCD?'on':''}"><span class="n">${esc(short(p.name))}</span><span class="v">${v.fmt(p[v.k])}</span><span class="bar"><i style="width:${(p[v.k]/max*100).toFixed(1)}%"></i></span></button>`).join('')}
function rk(p,k,asc){const s=feats.map(f=>f.properties[k]).sort((a,b)=>asc?a-b:b-a);return s.indexOf(p[k])+1}
function card(cd){const c=$('card');if(cd==null){c.innerHTML='<p class="empty">Hover or click a district to see its figures.</p>';return}
  const p=byCD[cd];const n=feats.length;
  c.innerHTML=`${p.gap==='high demand, low DFTA transport'?'<span class="flag">High demand, low DFTA transport</span>':p.gap==='high demand'?'<span class="flag" style="background:#f4a582;color:#1a1a1a">High demand</span>':''}
  <h3>${esc(short(p.name))}</h3><p class="sub">${esc((p.name.match(/\((.*)\)/)||[])[1]||'')}</p>
  <div class="kv">
   <div><b>${esc(p.t_need)}</b>seniors 65+ with a disability <em>#${rk(p,'need')} of ${n}</em></div>
   <div><b>${esc(p.t_demand)}</b>wheelchair trips, ${esc(__CFG__.period)} <em>#${rk(p,'demand')} of ${n}</em></div>
   <div><b>${esc(p.t_supply)}</b>DFTA rides per 1,000 seniors <em>#${rk(p,'supply',true)} lowest</em></div>
   <div><b>${esc(p.t_rate)}</b>trips per 1,000 seniors with a disability</div>
  </div>
  <div class="more"><p>${esc(p.t_seniors)} seniors 65+ · ${esc(p.t_amb)} people with walking difficulty</p>
   <p>${esc(p.t_dial)} dialysis trips · ${esc(p.t_fac)} trips ending at facilities here · ${esc(p.t_prov)} providers</p>
   <p>${esc(p.t_units)} DFTA rides planned · ${esc(p.t_oac)} senior centers · CTG zone ${esc(p.t_ctg)}</p>
   <p>DFTA contractor: ${esc(p.t_contractor||'—')}</p>${p.t_note?`<p><i>${esc(p.t_note)}</i></p>`:''}</div>`}
function paint(){if(!ready)return;map.setPaintProperty('cd-ext','fill-extrusion-color',colorX());map.setPaintProperty('cd-ext','fill-extrusion-height',heightX());map.setPaintProperty('cd-fill','fill-color',colorX())}
function refresh(){paint();lift();if(ready)labels();document.querySelectorAll('.tabs button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.v===view));$('q').innerHTML=V[view].q;
  $('hnote').textContent=is3d?'Height = '+V[view].hl:'';$('hnote').style.display=is3d?'':'none';legend();ranking();card(hov??sel)}
function setView(v){if(!V[v])return;view=v;try{history.replaceState(null,'','#'+v)}catch(e){}refresh()}
function st(cd,k,on){if(cd!=null)map.setFeatureState({source:'cd',id:cd},{[k]:on})}
function setHov(cd){if(hov===cd)return;st(hov,'hov',false);hov=cd;st(hov,'hov',true);card(hov??sel)}
function cam(b,p,bear){const c=map.cameraForBounds(b,{padding:{top:60,bottom:40,left:40,right:60},bearing:bear});const ctr=maplibregl.LngLat.convert(c.center);if(p){const k=Math.pow(2,9.5-c.zoom);ctr.lat-=0.032*k;ctr.lng-=0.01*k}return{center:ctr,zoom:c.zoom+(p?0.32:0),pitch:p,bearing:bear}}
function home(anim){if(!BB)return;moved=false;const c=cam(BB,is3d?PITCH:0,is3d?BEAR:0);anim&&!RM?map.easeTo({...c,duration:900}):map.jumpTo(c)}
function pick(cd,zoom){st(sel,'sel',false);sel=cd;st(sel,'sel',true);
  if(zoom&&cd!=null){const c=cam(bbox[cd],is3d?PITCH:0,map.getBearing());c.zoom=Math.min(c.zoom,12.2);moved=true;map.easeTo({...c,duration:RM?0:800})}refresh()}
function hM(p){const k=V[view].h,v=feats.map(f=>f.properties[k]),lo=Math.min(...v),hi=Math.max(...v);return 150+(p[k]-lo)/(hi-lo)*(3800-150)}
function lift(){if(!ready)return;const z=map.getZoom(),sp=Math.sin(map.getPitch()*Math.PI/180);
  LABS.forEach(o=>{const ppm=512*Math.pow(2,z)/(40075016.7*Math.cos(o.lat*Math.PI/180));o.mk.setOffset([0,is3d?-hM(o.p)*ppm*sp:0])})}
function labels(){if(!ready)return;lift();const z=map.getZoom(),C=map.getContainer();C.classList.toggle('nolab',!$('tLab').checked);
  C.style.setProperty('--lf',(z<9.75?9.5:z<10.5?10.5:z<11.5?11.5:12.5)+'px');if(!$('tLab').checked)return;
  requestAnimationFrame(()=>{const placed=[];LABS.forEach(o=>{const el=o.el;el.classList.remove('off');const r=el.getBoundingClientRect(),b={l:r.left-2,r:r.right+2,t:r.top-1,b:r.bottom+1};
    if(placed.some(q=>b.l<q.r&&b.r>q.l&&b.t<q.b&&b.b>q.t))el.classList.add('off');else placed.push(b)})})}
function set3d(on){is3d=on;$('b3').setAttribute('aria-pressed',on);$('b2').setAttribute('aria-pressed',!on);
  if(ready){map.setLayoutProperty('cd-ext','visibility',on?'visible':'none');map.setLayoutProperty('cd-fill','visibility',on?'none':'visible');map.setLayoutProperty('cd-line','visibility',on?'none':'visible')}
  refresh();const c=sel!=null&&moved?null:cam(BB,on?PITCH:0,on?BEAR:0);map.easeTo(c?{...c,duration:RM?0:900}:{pitch:on?PITCH:0,bearing:on?BEAR:0,duration:RM?0:900})}
function init(d){
  feats=d.cd.features;feats.forEach(f=>{const p=f.properties;byCD[p.BoroCD]=p;let x0=180,y0=90,x1=-180,y1=-90;
    f.geometry.coordinates.flat(2).forEach(([x,y])=>{if(x<x0)x0=x;if(x>x1)x1=x;if(y<y0)y0=y;if(y>y1)y1=y});bbox[p.BoroCD]=[[x0,y0],[x1,y1]]});
  const all=Object.values(bbox);BB=[[Math.min(...all.map(b=>b[0][0])),Math.min(...all.map(b=>b[0][1]))],[Math.max(...all.map(b=>b[1][0])),Math.max(...all.map(b=>b[1][1]))]];
  ['need','demand','supply'].forEach(k=>breaks[k]=quint(k));
  map.addSource('land',{type:'geojson',data:d.land});
  map.addSource('esri',{type:'raster',tileSize:256,tiles:['https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}'],attribution:'Esri, HERE, Garmin, OpenStreetMap contributors'});
  map.addSource('cd',{type:'geojson',data:d.cd,promoteId:'BoroCD'});
  map.addSource('oac',{type:'geojson',data:{type:'FeatureCollection',features:d.oac.map(([a,b,n,o])=>({type:'Feature',properties:{n,o},geometry:{type:'Point',coordinates:[b,a]}}))}});
  map.addSource('med',{type:'geojson',data:{type:'FeatureCollection',features:d.med.sort((x,y)=>y[3]-x[3]).map(([a,b,r,t,z])=>({type:'Feature',properties:{r:r*1.15,t,z},geometry:{type:'Point',coordinates:[b,a]}}))}});
  map.addLayer({id:'land',type:'fill',source:'land',paint:{'fill-color':'#f7f6f3'}});
  map.addLayer({id:'land-line',type:'line',source:'land',paint:{'line-color':'#cfd5de','line-width':.8}});
  map.addLayer({id:'esri',type:'raster',source:'esri',layout:{visibility:'none'},paint:{'raster-opacity':.9}});
  map.addLayer({id:'cd-shadow',type:'fill',source:'cd',paint:{'fill-color':'#9aa3b5','fill-opacity':.35,'fill-translate':[6,6]}});
  map.addLayer({id:'cd-fill',type:'fill',source:'cd',layout:{visibility:'none'},paint:{'fill-color':colorX(),'fill-opacity':.92}});
  map.addLayer({id:'cd-line',type:'line',source:'cd',layout:{visibility:'none'},paint:{'line-color':'#777','line-width':.6}});
  map.addLayer({id:'cd-ext',type:'fill-extrusion',source:'cd',paint:{'fill-extrusion-color':colorX(),'fill-extrusion-height':heightX(),'fill-extrusion-base':0,'fill-extrusion-opacity':.94,'fill-extrusion-vertical-gradient':true}});
  map.addLayer({id:'med',type:'circle',source:'med',layout:{visibility:'none'},paint:{'circle-radius':['get','r'],'circle-color':'#d95f0e','circle-opacity':.5,'circle-stroke-color':'#d95f0e','circle-stroke-width':1}});
  map.addLayer({id:'oac',type:'circle',source:'oac',layout:{visibility:'none'},paint:{'circle-radius':3.4,'circle-color':'#1b2a5b','circle-stroke-color':'#fff','circle-stroke-width':1}});
  map.setLight({anchor:'viewport',color:'#ffffff',intensity:.4,position:[1.4,200,35]});
  const areas={};Object.entries(bbox).forEach(([k,b])=>areas[k]=(b[1][0]-b[0][0])*(b[1][1]-b[0][1]));
  const GP={'high demand, low DFTA transport':2,'high demand':1,'not flagged':0};
  LABS=d.lab.map(([a,b,n],i)=>{const p=feats[i].properties,el=document.createElement('div');el.className='lab';el.textContent=n;
    const w=document.createElement('div');w.className='mk';w.appendChild(el);const mk=new maplibregl.Marker({element:w,anchor:'center'}).setLngLat([b,a]).addTo(map);
    return{el,mk,p,lat:a,pr:GP[p.gap]*10+areas[p.BoroCD]*100}}).sort((x,y)=>y.pr-x.pr);
  [['Manhattan',40.775,-74.03],['Bronx',40.905,-73.80],['Brooklyn',40.553,-73.965],['Queens',40.805,-73.80],['Staten Island',40.62,-74.27]].forEach(([n,a,b])=>{const el=document.createElement('div');el.className='boro mk';el.textContent=n;new maplibregl.Marker({element:el,anchor:'center'}).setLngLat([b,a]).addTo(map)});
  const pop=new maplibregl.Popup({closeButton:false,closeOnClick:false,className:'tt',offset:14,maxWidth:'280px'});
  const qL=()=>[...($('tOac').checked?['oac']:[]),...($('tMed').checked?['med']:[]),is3d?'cd-ext':'cd-fill'];
  map.on('mousemove',e=>{const f=map.queryRenderedFeatures(e.point,{layers:qL()})[0];map.getCanvas().style.cursor=f?'pointer':'';
    if(!f){setHov(null);pop.remove();return}
    let h;if(f.layer.id==='oac'){setHov(null);h=`<b>${esc(f.properties.n)}</b><br>${esc(f.properties.o)}`}
    else if(f.layer.id==='med'){setHov(null);h=`ZIP ${esc(f.properties.z)}: <b>${(+f.properties.t).toLocaleString()}</b> trips ended at facilities here`}
    else{const p=byCD[f.properties.BoroCD];setHov(p.BoroCD);h=`<b>${esc(short(p.name))}</b><br>`+(view==='gap'?esc(p.gap):V[view].fmt(p[V[view].k]))}
    pop.setLngLat(e.lngLat).setHTML(h).addTo(map)});
  map.getCanvas().addEventListener('mouseleave',()=>{setHov(null);pop.remove()});
  map.on('click',e=>{const f=map.queryRenderedFeatures(e.point,{layers:[is3d?'cd-ext':'cd-fill']})[0];if(!f)return;const cd=f.properties.BoroCD;pick(sel===cd?null:cd,false);if(sel!=null)$('card').scrollIntoView({block:'nearest',behavior:'smooth'})});
  map.on('dragstart',()=>moved=true);map.on('wheel',()=>moved=true);
  map.on('moveend',labels);map.on('move',lift);map.on('resize',()=>{if(!moved&&sel==null)home(false);labels()});
  ready=true;$('load').remove();home(false);setView(V[location.hash.slice(1)]?location.hash.slice(1):'gap');map.once('idle',labels);
}
document.querySelector('.tabs').addEventListener('click',e=>{const b=e.target.closest('button');if(b)setView(b.dataset.v)});
$('rank').addEventListener('click',e=>{const b=e.target.closest('button');if(b){pick(+b.dataset.cd,true);$('card').scrollIntoView({block:'nearest',behavior:'smooth'})}});
const vis=(id,on)=>ready&&map.setLayoutProperty(id,'visibility',on?'visible':'none');
$('tOac').addEventListener('change',e=>vis('oac',e.target.checked));
$('tMed').addEventListener('change',e=>vis('med',e.target.checked));
$('tBase').addEventListener('change',e=>vis('esri',e.target.checked));
$('tLab').addEventListener('change',labels);
$('b3').addEventListener('click',()=>set3d(true));$('b2').addEventListener('click',()=>set3d(false));
document.addEventListener('keydown',e=>{if(e.target.matches('input'))return;const m={'1':'need','2':'demand','3':'supply','4':'gap'}[e.key];if(m)setView(m);
  if(e.key==='3')0;if(e.key==='Escape'){pick(null,false);home(true)}});
window.addEventListener('hashchange',()=>setView(location.hash.slice(1)));
if(map)Promise.resolve(window.__DATA__).then(d=>{const go=()=>init(d);map.isStyleLoaded()?go():map.once('load',go)}).catch(()=>{$('load').textContent='Could not load the district data.'});
}
</script>
</body>
</html>
'''


if __name__ == "__main__":
    main()
