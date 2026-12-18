# Guide to the August 2026 CTAP–MAS analysis

This folder contains a workbook of wheelchair trip records, a map-ready ArcGIS GeoPackage, and a preview map. This guide explains what is in them and how to read the results.

## Start with the workbook

Open `CTAP_MAS_Aug_2026_Provider_Geography.xlsx`. The main tabs are:

- **Overview** — the headline counts, method, and cautions.
- **Provider Overview** — each MAS provider matched to a CTAP Targets provider, with trip totals and a check against the CTAP monthly-trip figure.
- **Pickup ZIP** and **Dropoff ZIP** — trip-record counts by provider, borough, and ZIP, split by pickup and drop-off.
- **Provider Coverage** — each provider’s observed borough and ZIP footprint in these August records. This describes where trips appeared; it is not a complete statement of the provider’s service territory.
- **DFTA by CD** — trip counts assigned to community districts, alongside the DFTA coverage recorded in the supplied contract list.
- **Facility ZIP** — facility destinations summarized by ZIP. Individual trip addresses are not included.
- **DFTA OAC Sites** — public NYC Aging funded Older Adult Center locations from the city’s current contract feed.
- **DFTA Contract Detail** — the contract entries supplied with the project, retained for reference.
- **ZIP to CD** — the ZIP-to-community-district crosswalk used for the comparison.
- **QA and Sources** — reconciliation checks, source notes, and known differences.

## How the trip counts work

The MAS detail contains 51,694 eligible wheelchair trip records from 82 providers. One source row, identified by a unique `trip_leg_id`, is counted as one trip record. Each record contributes once to its pickup totals and once to its drop-off totals. As a result, pickup and drop-off totals are separate endpoint counts; adding both together counts the two ends of a trip.

The separate `trip_legs` field in the source sums to 101,957. It is shown as a diagnostic, not used as the trip-record count. All 82 provider record totals match the CTAP Targets monthly-trip totals after five provider-name variants were matched. The workbook documents those matches in **Provider Overview**.

## Reading the DFTA comparison

The supplied DFTA contract detail has 121 entries, although its preamble says 125. None of the listed contract terms overlap August 2026. For that reason, **DFTA by CD** should be read as a comparison with the districts listed in the supplied historical contract information, not as proof of active August coverage.

The public NYC Aging Older Adult Center locations are a separate, current facility layer. They are included as context and should not be confused with the supplied contract-period comparison.

## ZIP and district geography

The analysis uses 2020 ZIP Code Tabulation Areas (ZCTAs) as an approximate stand-in for postal ZIP codes. ZIP areas and community-district boundaries do not line up exactly. To make the comparison, each ZCTA is assigned to the district containing its interior point. Some trips have ZIPs outside the New York City ZCTA layer and therefore have no district assignment; they remain in the ZIP summaries.

The source ArcGIS disability-population layer contains Bronx census tracts only. Brooklyn and Queens appear in the trip and facility maps, but the supplied project does not include disability-population data for those boroughs.

## ArcGIS files

`CTAP_MAS_Aug2026_ArcGIS_Overlay.gpkg` is an ArcGIS-compatible GeoPackage in EPSG:4326. It contains:

- `disability_bronx` — the supplied Bronx disability-population tracts.
- `zip_trip_volume` — ZCTA polygons with pickup and drop-off record counts.
- `provider_zip_trips` — provider-level pickup/drop-off ZIP records at ZCTA interior points.
- `trip_facility_zip` — facility trip destinations aggregated to ZIP.
- `dfta_oac_sites` — public NYC Aging Older Adult Center locations.
- `community_district_compare` — district polygons with assigned trip totals and the supplied DFTA coverage information.

The PNG preview shows Brooklyn, Queens, and the Bronx. It is a quick visual summary; use the GeoPackage layers for inspection in ArcGIS Pro. The layers were prepared separately and were not saved into the original ArcGIS project.

## Privacy and interpretation

Exact medical facility trip addresses, member IDs, and VIN values are excluded from the workbook and map package. Public NYC Aging site locations are shown as public facility points. Counts describe the records provided for August 2026; they do not establish demand outside that month or a provider’s complete capacity or service area.
