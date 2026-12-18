"""Render the August 2026 Manhattan and Staten Island wheelchair-trip map.

Run with the included aggregate data or provide the project geography workbook
with --workbook. Paths for the default inputs and output are relative to this
script. No network requests are needed.
"""
import argparse
from collections import Counter
from pathlib import Path
import json
import math

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.cm import ScalarMappable
from matplotlib.colors import Normalize
from matplotlib.lines import Line2D
from matplotlib.patches import Polygon
from openpyxl import load_workbook


BASE = Path(__file__).resolve().parent
DATA = BASE / "data" / "trip_map"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--workbook", type=Path, default=DATA / "trip_map_inputs.xlsx",
                    help="Bundled aggregate workbook or original provider geography workbook.")
parser.add_argument("--output", type=Path, default=BASE / "Manhattan_and_Staten_Island_August_2026.png",
                    help="PNG output path. Defaults to the folder containing this script.")
args = parser.parse_args()
BOUNDARIES = DATA / "nyc_2020_zcta.geojson"
PANELS = {
    "Manhattan": (-74.055, -73.900, 40.675, 40.890),
    "Staten Island": (-74.270, -74.045, 40.480, 40.665),
}


book = load_workbook(args.workbook, read_only=True, data_only=True)


def data_rows(sheet_name, required_headers):
    """Find headers in the extract (row 1) or the original workbook (row 4)."""
    rows = book[sheet_name].iter_rows(values_only=True)
    required = set(required_headers)
    for header in rows:
        if required.issubset(header):
            indices = [header.index(column) for column in required_headers]
            for row in rows:
                yield tuple(row[index] for index in indices)
            return
    raise ValueError(f"{sheet_name} has no header row with {required_headers}.")


def counts_by_zip(sheet, count_column):
    counts = Counter()
    for zip_code, records in data_rows(sheet, ["ZIP code", count_column]):
        if not isinstance(records, int) or records < 1:
            raise ValueError(f"Invalid trip count for ZIP {zip_code} in {sheet}: {records}")
        counts[str(zip_code or "").zfill(5)] += records
    return counts


pickups = counts_by_zip("Pickup ZIP", "Pickup trip records")
dropoffs = counts_by_zip("Dropoff ZIP", "Drop-off trip records")
assert sum(pickups.values()) == sum(dropoffs.values()) == 51694
endpoints = pickups + dropoffs
boundaries = json.loads(BOUNDARIES.read_bytes())["features"]
zips = {feature["properties"]["zcta5"] for feature in boundaries}
crosswalk = {str(zip_code).zfill(5): (latitude, longitude)
             for zip_code, latitude, longitude in data_rows(
                 "ZIP to CD", ["ZCTA / ZIP code", "Interior latitude", "Interior longitude"])}
assert len(zips) == len(boundaries) == 221 and zips == crosswalk.keys()
for feature in boundaries:
    properties = feature["properties"]
    expected = crosswalk[properties["zcta5"]]
    assert (float(properties["intptlat"]), float(properties["intptlon"])) == expected
maximum = max(endpoints[code] for code in zips)
assert maximum == endpoints["10461"] == 3414
assert endpoints["10029"] == 2423 and endpoints["10305"] == 627

facility_fields = ["ZCTA interior longitude", "ZCTA interior latitude", "Distinct facility addresses"]
facilities = [(float(lon), float(lat), int(count))
              for lon, lat, count in data_rows("Facility ZIP", facility_fields)
              if lat is not None and lon is not None]
sites = [(float(lon), float(lat)) for lon, lat in data_rows("DFTA OAC Sites", ["Longitude", "Latitude"])
         if lat is not None and lon is not None]
book.close()
norm = Normalize(vmin=0, vmax=maximum)
cmap = plt.get_cmap("YlGnBu")
fig, axes = plt.subplots(1, 2, figsize=(11.7, 7.6), dpi=220)
fig.patch.set_facecolor("white")
fig.subplots_adjust(left=.06, right=.97, top=.86, bottom=.245, wspace=.16)


def in_bounds(x, y, bounds):
    west, east, south, north = bounds
    return west <= x <= east and south <= y <= north


def draw_panel(ax, name, bounds):
    west, east, south, north = bounds
    ax.set_facecolor("#F4F6F8")
    for feature in boundaries:
        count = endpoints[feature["properties"]["zcta5"]]
        if count == 0:
            continue
        geometry = feature["geometry"]
        polygons = geometry["coordinates"]
        if geometry["type"] == "Polygon":
            polygons = [polygons]
        for polygon in polygons:
            ax.add_patch(Polygon(polygon[0], closed=True, facecolor=cmap(norm(count)),
                                 edgecolor="#58707C", linewidth=.22, alpha=.72, zorder=2))
    visible_facilities = [(x, y, n) for x, y, n in facilities if in_bounds(x, y, bounds)]
    visible_sites = [(x, y) for x, y in sites if in_bounds(x, y, bounds)]
    fx, fy, addresses = zip(*visible_facilities)
    ax.scatter(fx, fy, s=[8 + 4 * math.sqrt(n) for n in addresses], marker="^",
               color="#D86643", edgecolor="white", linewidth=.35, alpha=.86, zorder=4)
    sx, sy = zip(*visible_sites)
    ax.scatter(sx, sy, s=12, marker="o", color="#183D67", edgecolor="white",
               linewidth=.4, alpha=.92, zorder=5)
    ax.set_xlim(west, east)
    ax.set_ylim(south, north)
    ax.set_aspect("equal", adjustable="box", anchor="S")
    ax.set_title(name, fontsize=13, fontweight="bold", color="#17365D", pad=8)
    ax.tick_params(axis="both", labelsize=7, colors="#555555")
    ax.set_xlabel("Longitude", fontsize=8)
    ax.set_ylabel("Latitude", fontsize=8)
    ax.grid(color="white", linewidth=.6, zorder=0)
    ax.text(.02, .02, "Disability tract layer not present in source project",
            transform=ax.transAxes, fontsize=7, color="#555555", va="bottom",
            bbox=dict(facecolor="white", alpha=.8, edgecolor="none", pad=2))
    print(name, "viewport markers:", len(visible_sites), "OAC sites,", len(visible_facilities), "facility ZIPs")


for axis, (name, bounds) in zip(axes, PANELS.items()):
    draw_panel(axis, name, bounds)
fig.suptitle("August 2026 wheelchair trip demand and NYC Aging sites", fontsize=16,
             fontweight="bold", color="#17365D", y=.96)
fig.text(.5, .905, "Trip records by 2020 ZIP Code Tabulation Area; public Older Adult Center sites shown as point markers",
         ha="center", fontsize=10, color="#4F5B66")
color_axis = fig.add_axes([.185, .153, .63, .019])
colorbar = fig.colorbar(ScalarMappable(norm=norm, cmap=cmap), cax=color_axis,
                        orientation="horizontal", ticks=list(range(0, maximum + 1, 500)))
colorbar.set_label("Pickup + drop-off trip records across providers", fontsize=9)
handles = [
    Line2D([], [], marker="o", color="none", markerfacecolor="#183D67", markeredgecolor="white",
           markersize=7, label="NYC Aging-funded Older Adult Center site"),
    Line2D([], [], marker="^", color="none", markerfacecolor="#D86643", markeredgecolor="white",
           markersize=7, label="MAS facility destinations summarized by ZIP interior point"),
]
fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(.5, .037), ncol=2,
           frameon=False, fontsize=9)
fig.text(.5, .021, "August 1–28, 2026 MAS wheelchair trips. ZIP polygons approximate postal areas. Views include nearby ZIPs.",
         ha="center", fontsize=8, color="#555555")
target = args.output.resolve()
target.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(target, facecolor="white", bbox_inches="tight", pad_inches=.12)
plt.close(fig)
print("Mapped ZIPs with records:", sum(endpoints[z] > 0 for z in zips), "of", len(zips))
print("Plotted / all endpoints:", sum(endpoints[z] for z in zips), "/", sum(endpoints.values()))
print("Shared scale:", maximum, "File:", target)
