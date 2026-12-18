# Step 2: Medicaid wheelchair trip analysis

Prepared by Arya. This folder summarizes 51,694 Medicaid wheelchair trips from August 2026 by provider, ZIP code and community district.

- `CTAP_MAS_Aug_2026_Provider_Geography.xlsx` is the main result. [GUIDE.md](GUIDE.md) explains each tab and how the counts work. (GUIDE.md also mentions an ArcGIS GeoPackage, which isn't in this repository.)
- `build_ctap_analysis.py`, `build_map_pack.py` and `render_overlay_preview.py` rebuild the workbook, the map layers and the preview image. They need the MAS trip file, which isn't in this repository because it contains Medicaid IDs and home addresses. Edit the paths near the top of each script before running.
- `CTAP-MAS Provider Targets — Aug 2026.xlsx` and `CTAP-MAS Vehicle Detail — Aug 2026 (VIN-level).xlsx` are Dollaride's provider and vehicle summaries that the analysis matches against.
- [`trip_and_contract_maps/`](trip_and_contract_maps/) has the borough counts and the Manhattan and Staten Island trip map, which can be redrawn from the included data.

See the [main README](../README.md#step-2-medicaid-wheelchair-trip-analysis) for how this step fits into the project.
