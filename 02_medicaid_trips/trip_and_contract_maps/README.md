# Dollaride NYC trip and contract maps

For the fall presentation, start with the August trip map. Use the historical contract map as a supplement when someone asks who was hired to serve a particular district. Download the whole folder and keep the `data` folder beside the HTML file and Python script.

| What you want to know | File to open |
| --- | --- |
| How many eligible trips started and ended in each of the five boroughs? | [Medicaid wheelchair trips by borough (PNG)](NYC_Wheelchair_Trips_By_Borough_Aug_2026.png) · [Counts (CSV)](data/NYC_Wheelchair_Trips_By_Borough_Aug_2026.csv) |
| Where were wheelchair trip pickups and drop-offs recorded in Manhattan and Staten Island in August 2026? | [Manhattan and Staten Island trip map (PNG)](Manhattan_and_Staten_Island_August_2026.png) |
| Which organization held an NYC Aging transportation contract for a given community district in 2021–2026? | [Historical NYC Aging contract map (interactive HTML)](NYC_Aging_Historical_Contract_Coverage.html) |

## Read the August trip map

The two panels extend the Brooklyn, Queens, and Bronx maps using the same colors and citywide scale. Darker ZIP areas have more recorded pickups and drop-offs combined in the August 1–28 Medicaid wheelchair trip data. A trip contributes one pickup and one drop-off. Navy circles mark NYC Aging-funded Older Adult Centers. Orange triangles group facilities at a representative point within each ZIP. Larger triangles indicate more distinct facility addresses.

Use this figure to locate recorded trip activity. A lightly shaded area can have few recorded trips even if residents have difficulty getting rides. Confirming a shortage requires evidence about requests and available vehicles.

## Use the historical contract map

1. Open the HTML file in a browser, leave **Both periods** selected, and choose **Queens CD 8**. The details panel shows **Allen AME Church** for July 2021–June 2023 and **Cathay Express Transportation** for July 2023–June 2026. The district appears in both periods and the provider changed.
2. Choose **Contract PDF · page** to read the service-area clause. Each link opens a one-page excerpt stored in `data/contract_pages/`. The page number shown on the map refers to its position in the original contract.
3. Switch periods to compare coverage. With both periods selected, teal means one contract in each period. Orange marks Manhattan CD 6, which appears only in the later period. In a single-period view, teal means a contract covered the district and cream means no district contract was found for that period. Gray areas fall outside the 59 community districts.

Of the 17 dedicated transportation contracts reviewed, 16 specify a district or borough. One applies citywide and is recorded separately. The documented terms end by June 30, 2026. Use the map to identify a historical provider to contact about service today. August operations and fleet availability require more recent evidence.

## Reproduce the trip figure

The [Python script](render_manhattan_staten_island.py) reads the ZIP counts and point coordinates in `data/trip_map/trip_map_inputs.xlsx` and the [NYC 2020 ZIP Code Tabulation Area boundaries](https://data.cityofnewyork.us/d/35j5-n34v) included in the same folder. From a terminal in this folder, run:

```sh
python -m pip install matplotlib==3.10.6 openpyxl==3.1.5
python render_manhattan_staten_island.py
```

The output is `Manhattan_and_Staten_Island_August_2026.png`. The script was tested with Python 3.13. To use the full project workbook, pass `--workbook "path/to/CTAP_MAS_Aug_2026_Provider_Geography.xlsx"`. The interactive contract map opens directly in a browser and requires no Python installation.
