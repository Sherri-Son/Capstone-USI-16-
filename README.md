# Where accessible rides are needed in NYC: Medicaid wheelchair trips, seniors, disability and NYC Aging transportation

Capstone project USI-16, NYU CUSP (Center for Urban Science + Progress), Fall 2026, with sponsor Dollaride. Team members' work is credited by step below. Repository and README prepared by Sherri Son, December 2026.

This repository holds the whole project, from reading NYC Aging contract PDFs to the final interactive map. NYC Aging was formerly called DFTA (Department for the Aging), and the code and tables still use "DFTA". The project brings together three groups who need accessible transportation: riders of NEMT (Non-Emergency Medical Transportation), seniors, and people with disabilities. For each of NYC's 59 community districts it compares how many of these people live there, how many Medicaid wheelchair trips residents take, and how much senior transportation NYC Aging funded. The goal is to show where need and service don't line up.

The work happened in five steps, and the repository follows the same order:

1. **DFTA contract PDFs to tables.** 125 NYC Aging contracts and 2 requests for proposals were read into seven tables of contracts, budgets, planned rides, service areas and senior center transportation.
2. **Medicaid wheelchair trip analysis.** 51,694 trips from August 2026 were summarized by provider, ZIP code and community district.
3. **Disability and senior population.** Census counts of seniors and people with disabilities were added for every district.
4. **Merged tables.** Everything above was joined into one table per community district and one per ZIP code.
5. **Interactive maps.** The merged table was turned into the project map and a 3D conference version.

If you only want to look at the results, open the map in [`05_map/`](05_map/) or read the [final report](docs/Report_USI-16.pdf).

---

## Contents

- [Repository layout](#repository-layout)
- [How the steps connect](#how-the-steps-connect)
- [Step 1: DFTA contract PDFs to tables](#step-1-dfta-contract-pdfs-to-tables)
- [Step 2: Medicaid wheelchair trip analysis](#step-2-medicaid-wheelchair-trip-analysis)
- [Step 3: Disability and senior population (Census)](#step-3-disability-and-senior-population-census)
- [Step 4: Merged tables](#step-4-merged-tables)
- [Step 5: Interactive maps](#step-5-interactive-maps)
- [What the map shows (first findings)](#what-the-map-shows-first-findings)
- [Column dictionary](#column-dictionary)
- [Cautions for anyone using this data](#cautions-for-anyone-using-this-data)
- [What is not in this repository, and why](#what-is-not-in-this-repository-and-why)
- [Acronyms](#acronyms)

---

## Repository layout

```
Capstone-USI-16-/
├── README.md                          this file
├── docs/                              report, mid-capstone slides, literature review
│   ├── Report_USI-16.pdf
│   ├── Mid-Capstone_Presentation_USI-16.pdf
│   ├── SLR_USI-16.pdf                 systematic literature review
│   └── slr_team_share/                review questions and the core-literature spreadsheet
│
├── 01_dfta_contracts/                 Step 1: NYC Aging contract PDFs to tables (Mingda)
│   ├── README.md                      full technical guide to this step (GUIDE_ZH.md is the Chinese version)
│   ├── Reproduce_Dollaride_Dataset.ipynb / .html   step-by-step notebook and a rendered copy
│   ├── src/pipeline.py                one-command rebuild
│   ├── src/regenerate_inputs.py       rereads the PDFs
│   ├── src/legacy/                    normalization code reused from the original scripts
│   ├── original_scripts/              earlier scripts, kept for the record
│   ├── reviewed_inputs/               page locations and file checksums for the source PDFs
│   ├── reference/                     the reference workbook the rebuild is checked against
│   ├── outputs/                       the rebuilt workbook and every table as CSV
│   └── audit/                         proof that the rebuild matched the reference cell for cell
│
├── 02_medicaid_trips/                 Step 2: Medicaid wheelchair trip analysis (Arya)
│   ├── GUIDE.md                       how to read the trip workbook
│   ├── build_ctap_analysis.py         trip file → provider and ZIP code workbook
│   ├── build_map_pack.py              workbook → map layers (GeoJSON)
│   ├── render_overlay_preview.py      map layers → preview image
│   ├── CTAP_MAS_Aug_2026_Provider_Geography.xlsx
│   ├── CTAP-MAS Provider Targets — Aug 2026.xlsx
│   ├── CTAP-MAS Vehicle Detail — Aug 2026 (VIN-level).xlsx
│   └── trip_and_contract_maps/        borough counts and the Manhattan and Staten Island trip map
│
├── 03_census_disability/              Step 3: Census disability and senior counts
│   └── acs_s1810_puma_raw.csv
│
├── 04_merged_tables/                  Step 4: one table per district and per ZIP code (Sherri)
│   ├── merge_cd_master.py
│   ├── ctg_zip_to_zone.csv            Corporate Transportation Group zones by ZIP code (Sherri)
│   ├── cd_master_public.csv           59 community districts
│   ├── zip_master_public.csv          219 ZIP codes
│   └── merge_qa.txt                   checks from the merge
│
└── 05_map/                            Step 5: interactive maps (Sherri)
    ├── make_map.py                    builds the project map (folium)
    ├── nyc_wheelchair_senior_map.html
    ├── build_conference_map.py        builds the 3D conference map
    └── nyc_wheelchair_senior_map_conference.html
```

## How the steps connect

```mermaid
flowchart LR
    A["FOIL archive<br>NYC Aging contract PDFs<br>(not in repo)"] --> B["01 Contract tables<br>Dollaride_Capstone_Dataset_Reproduced.xlsx"]
    C["FOIL archive<br>MAS Medicaid trip file<br>(not in repo)"] --> D["02 Trip workbook<br>CTAP_MAS_Aug_2026_Provider_Geography.xlsx"]
    E["Census API<br>ACS table S1810"] --> F["03 acs_s1810_puma_raw.csv"]
    G["ctg_zip_to_zone.csv"] --> H
    B --> H["04 merge_cd_master.py<br>cd_master / zip_master"]
    C --> H
    D --> H
    F --> H
    H --> I["05 make_map.py<br>project map"]
    H --> J["05 build_conference_map.py<br>3D conference map"]
```

Steps 1 and 2 each start from files the team received through a FOIL (Freedom of Information Law) request. Those source files aren't in this repository (see [What is not in this repository](#what-is-not-in-this-repository-and-why)), but everything they produced is. So you can start from any step's outputs without rerunning the steps before it.

---

## Step 1: DFTA contract PDFs to tables

**Folder:** [`01_dfta_contracts/`](01_dfta_contracts/). **Prepared by:** Mingda. **Full guide:** [`01_dfta_contracts/README.md`](01_dfta_contracts/README.md).

### What goes in

The FOIL archive's "Department of Aging" folder holds 127 PDFs and 2 Excel files. The PDFs are 125 awarded contracts (108 Older Adult Center contracts, 9 transportation contracts for FY2024 to FY2026, and 8 earlier transportation renewals) plus 2 requests for proposals that are used for definitions and reference tables. The two Excel files are NYC Aging's contract summary (`DFTA_Contracts_Summary.xlsx`) and its yearly service volumes (`Annual_rides_by_volume.xlsx`).

### What the code does

`src/pipeline.py` runs the whole step. The notebook `Reproduce_Dollaride_Dataset.ipynb` runs the same code one stage at a time with explanations.

1. It checks every source file against a SHA-256 fingerprint in `reviewed_inputs/source_manifest.json`, so the run can't silently use a different version of a contract.
2. It reads the PDFs with `pdfplumber` and `pypdf` (`src/regenerate_inputs.py`). The 17 transportation contracts are read in full. The 108 long Older Adult Center contracts are read at the pages listed in `reviewed_inputs/page_manifest.json`.
3. It cleans and standardizes the records with the team's earlier code (`src/legacy/`), keeping missing values and conflicting numbers as they appear in the PDFs rather than correcting them.
4. It joins the contract summary spreadsheet by exact PDF file name and reads the yearly service volumes from that workbook's hidden raw sheet.
5. It pulls the senior center transportation directory and the ZIP-to-district table out of the 2023 transportation request for proposals.
6. It writes the seven-sheet workbook with `openpyxl`.
7. It compares every cell with the reference workbook in `reference/` and writes the result to `outputs/audit/reproduction_check.json`.

No OCR (optical character recognition), paid service or AI model is used. The extraction is written for these specific contract templates and is not a general PDF reader.

### What comes out

`outputs/Dollaride_Capstone_Dataset_Reproduced.xlsx`, with each sheet also saved as a CSV in `outputs/analysis_csv/`:

| Sheet | Rows | One row is |
|---|---:|---|
| Aging Contracts | 125 | one awarded contract document |
| Transport Budgets | 43 | one transportation contract's budget for one fiscal year |
| Aging Service Plans | 502 | one contract, fiscal year and kind of service, with its planned units |
| Aging Service Areas | 332 | one contract and one community district it lists |
| Annual Service Volumes | 134 | one program's yearly service units, FY2023 to FY2026 |
| OAC Transport Directory | 80 | one senior center transportation program from the 2023 directory |
| ZIP CD Crosswalk | 274 | one ZIP code and community district pair printed in the request for proposals |

`outputs/csv/` and `outputs/raw_csv/` hold fuller versions of these tables, including fields the final workbook leaves out. `outputs/raw_csv/aging_data_dictionary.csv` defines every field.

### How it was checked

On November 18, 2026, the notebook was rerun from scratch against the original archive. All 129 source files passed their fingerprint checks, and all 18,941 cells of the seven sheets matched the reference workbook ([`audit/reproduction_check.json`](01_dfta_contracts/audit/reproduction_check.json)). Five conflicts that exist in the contracts themselves are kept and flagged in `outputs/raw_csv/aging_quality_issues.csv` rather than fixed: budget totals that disagree in renewals 196, 367 and 44Z, a date conflict in C75, and C86's payment ceiling ($2,760,170) not matching its appendix total ($2,659,800).

### How to rerun it

You need the original FOIL archive, `FOIL Request-20261105T022416Z-1-001.zip`, from the team's shared drive. Put it in `01_dfta_contracts/inputs/` and keep it zipped.

```bash
cd 01_dfta_contracts
python -m pip install -r requirements.txt
python src/pipeline.py --archive "inputs/FOIL Request-20261105T022416Z-1-001.zip" --output outputs
```

Or open `Reproduce_Dollaride_Dataset.ipynb` in JupyterLab and run all cells. Afterwards, check that `outputs/audit/reproduction_check.json` says `"comparison_passed": true`. `original_scripts/` keeps the team's earlier scripts for the record. Some of them point to paths on the original laptop and aren't meant to be run as they are.

---

## Step 2: Medicaid wheelchair trip analysis

**Folder:** [`02_medicaid_trips/`](02_medicaid_trips/). **Prepared by:** Arya. **Guide to the workbook:** [`02_medicaid_trips/GUIDE.md`](02_medicaid_trips/GUIDE.md).

### What goes in

- `NYC Wheelchair Providers (Aug 2026).xlsx`, tab "All Data". These are Medicaid wheelchair trips arranged through MAS (Medical Answering Services), received from NYSDOH (New York State Department of Health) through Leo's FOIL request. The file is in the team's Google Drive under "FOIL Request > DOH". It isn't in this repository because it contains Medicaid IDs and home addresses.
- `CTAP-MAS Provider Targets — Aug 2026.xlsx` and `CTAP-MAS Vehicle Detail — Aug 2026 (VIN-level).xlsx` from Dollaride. These hold each provider's fleet size, monthly trips, revenue and outreach status, and each vehicle's make, model and August trips. Both are in this folder.
- NYC Aging's contract summary and its current senior center sites from NYC Open Data.

### What the code does

1. **`build_ctap_analysis.py`** counts each trip once at its pickup ZIP code and once at its drop-off ZIP code. It matches the 82 MAS providers to Dollaride's target list and assigns each ZIP code to a community district using the district that contains the ZIP code's interior point. The result is **`CTAP_MAS_Aug_2026_Provider_Geography.xlsx`**. Its tabs cover provider totals, pickups and drop-offs by ZIP code, provider coverage, trips and NYC Aging contracts by district, facility destinations by ZIP code, current senior center sites, the ZIP-to-district table, and quality checks. All 82 providers' trip totals match Dollaride's monthly figures after five provider-name spellings were matched.
2. **`build_map_pack.py`** turns those tables into map layers (GeoJSON) for ArcGIS.
3. **`render_overlay_preview.py`** draws the preview image `trip_facility_disability_overlay_preview.png`. It shows trip volume by ZIP code, medical facility destinations, senior centers, and Bronx disability by census tract (the only borough the team had tract-level disability data for).

These three scripts expect the trip file and some boundary files in an `outputs/ctap-mas-aug-2026/` folder, and `build_ctap_analysis.py` points to a Downloads folder on the original laptop (`DL = ...` near the top). Change those paths before running them.

### Trip and contract maps

[`trip_and_contract_maps/`](02_medicaid_trips/trip_and_contract_maps/) has the figures used in the fall presentation and its own [README](02_medicaid_trips/trip_and_contract_maps/README.md):

- `NYC_Wheelchair_Trips_By_Borough_Aug_2026.png` and its CSV. Brooklyn has the most pickups (17,216), followed by Queens (13,440), the Bronx (12,895), Manhattan (6,546) and Staten Island (1,597). Another 2,060 drop-offs were outside NYC.
- `Manhattan_and_Staten_Island_August_2026.png`, the trip map for the two boroughs the earlier maps left out. It can be redrawn from the included data with no other files:

```bash
cd 02_medicaid_trips/trip_and_contract_maps
python -m pip install matplotlib==3.10.6 openpyxl==3.1.5
python render_manhattan_staten_island.py
```

### How to read the counts

One trip record is one row of the MAS file. Pickup and drop-off totals are counted separately, so adding them together counts both ends of each trip. The `trip_legs` column in the source adds up to 101,957 and is kept only as a check. ZIP codes are approximated with 2020 Census ZIP Code Tabulation Areas, which don't match postal ZIP codes or district lines exactly.

---

## Step 3: Disability and senior population (Census)

**Folder:** [`03_census_disability/`](03_census_disability/). The download itself happens inside `04_merged_tables/merge_cd_master.py`, which also saves the raw table here.

Disability and age counts come from the ACS (American Community Survey) 5-year estimates for 2019 to 2023, table S1810 (Disability Characteristics), downloaded from the Census API (Application Programming Interface) by PUMA (Public Use Microdata Area). In NYC, PUMAs follow community district lines. Where one PUMA covers two districts, its counts are split evenly between them. That's the case for 8 districts: Bronx CD 1 and 2, Bronx CD 3 and 6, Manhattan CD 1 and 2, and Manhattan CD 5 and 6.

Four counts are used:

| Count | Census variables (2023) |
|---|---|
| People 65 and older | `S1810_C01_017E` + `S1810_C01_018E` (ages 65 to 74 plus 75 and over) |
| People with any disability | `S1810_C02_001E` |
| People with ambulatory difficulty (serious difficulty walking or climbing stairs) | `S1810_C02_047E` |
| People 65 and older with a disability | `S1810_C02_017E` + `S1810_C02_018E` |

Variable numbers can change between Census years, so the script finds each variable by its label and records the exact variables it used in `merge_qa.txt`. These counts cover people living in households, not people in nursing homes or other institutions.

The Census API needs a free key from <https://api.census.gov/data/key_signup.html>. Click the activation link in the email before using it.

---

## Step 4: Merged tables

**Folder:** [`04_merged_tables/`](04_merged_tables/). **Prepared by:** Sherri.

`merge_cd_master.py` joins Steps 1 to 3 and the CTG (Corporate Transportation Group) zones into one row for each of the 59 community districts (`cd_master`) and one row for each ZIP code (`zip_master`).

### How the sources were joined

1. **ZIP code to community district.** The main table is the ZIP CD Crosswalk from Step 1. When a ZIP code falls in several districts, its trips are split evenly among them. For 36 ZIP codes missing from that table, the ZIP-to-district tab from Step 2 is used instead. ZIP 10464 (City Island) was set by hand to Bronx CD 10. The Step 2 table wasn't used as the main one because it gives no ZIP codes to Bronx CD 7 or Manhattan CD 5.
2. **Trips to districts.** Each trip is placed by the rider's home ZIP code, the 5-digit ZIP at the end of `Enrollee_Address`. The script drops the addresses right after reading the ZIP code and never saves them. Destinations are counted separately using the ZIP code of `Facility_Address`. 99.9% of trips matched a home district; the other 42 riders live outside NYC.
3. **DFTA contracts to districts.** This uses the districts each contract lists in Aging Service Areas. A contract's planned FY2025 rides are split evenly across all the districts it covers.
4. **Census to districts.** As described in Step 3.
5. **CTG zones.** `ctg_zip_to_zone.csv` was read off the zone maps in the NYC H+H (Health + Hospitals) CTG contract, PDF pages 112 to 116, which came from the FOIL request. The script matches it to districts through the ZIP-to-district table.

### What comes out

| File | In this repo? | What it is |
|---|---|---|
| `cd_master_public.csv` | yes | 59 districts. Trip counts under 11 are shown as `<11` for privacy. |
| `zip_master_public.csv` | yes | 219 ZIP codes, with the same privacy rule. |
| `acs_s1810_puma_raw.csv` | yes, in `03_census_disability/` | The Census download before matching to districts. |
| `merge_qa.txt` | yes | Totals, match rates, the Census variables used, and the flagged districts. |
| `cd_master.csv`, `zip_master.csv` | no | The same tables with small counts unhidden. They stay with the team. |

### How to rerun it (Google Colab)

Upload `NYC Wheelchair Providers (Aug 2026).xlsx` (team drive), `CTAP_MAS_Aug_2026_Provider_Geography.xlsx` (Step 2), `Dollaride_Capstone_Dataset_Reproduced.xlsx` (Step 1 outputs) and `ctg_zip_to_zone.csv`, then run:

```python
!pip -q install pandas openpyxl requests
import os; os.environ["CENSUS_KEY"] = "YOUR_KEY"
!python merge_cd_master.py
```

The tables are written to a `merged/` folder.

---

## Step 5: Interactive maps

**Folder:** [`05_map/`](05_map/). **Prepared by:** Sherri.

There are two versions of the same map. Each is a single HTML file you can download and double-click to open in any browser. GitHub shows HTML files as code, so use the download button on the file's page.

| | Project map | Conference map |
|---|---|---|
| File | `nyc_wheelchair_senior_map.html` | `nyc_wheelchair_senior_map_conference.html` |
| Built by | `make_map.py` (folium) | `build_conference_map.py` (MapLibre) |
| Look | flat map on a street basemap | tilted 3D districts with a side panel, rankings and district cards |
| Internet | needed for the basemap | not needed; everything is inside the file |

### The four views

| View | What the color shows | Darker means | Column |
|---|---|---|---|
| 1. Need | Seniors 65 and older with a disability | more seniors with a disability | `acs_disabled_65plus` |
| 2. Demand | Medicaid wheelchair trips taken by residents, August 2026 | more trips | `trips_by_home` |
| 3. Supply | DFTA rides planned per 1,000 seniors, FY2025 | more senior transportation (lighter is less) | `dfta_units_per_1000_age65plus` |
| 4. Gap | Districts with high wheelchair demand and low DFTA transportation | dark red is high demand and low DFTA rides; light red is high demand only | `gap_flag` |

You can also turn on senior centers (current NYC Aging Older Adult Center sites), medical destinations (where wheelchair trips end, grouped by ZIP code, with ZIP codes under 11 trips hidden) and district names. Hover over or click a district to see all its numbers. In the conference map, keys 1 to 4 switch views, Esc resets the view, and the 3D / Flat button tilts or flattens the map. Block height shows the value of the current view.

### How to rebuild them

```python
# project map, in Colab, using the merged/ folder from Step 4
!pip -q install folium pandas openpyxl requests shapely
!python make_map.py            # downloads district boundaries from NYC City Planning
# if that download fails: download "Community Districts" as GeoJSON from NYC Open Data, then
!python make_map.py --cd_geojson "<file>"
```

```bash
# conference map, from the project map (plain Python 3, no other packages)
python build_conference_map.py --from-folium nyc_wheelchair_senior_map.html
```

`build_conference_map.py` also accepts a GeoJSON file or a GeoDataFrame. Its first run downloads the map library once (about 800 KB) and keeps it next to the script, so later builds work offline. See the comment at the top of the script for the columns it needs.

---

## What the map shows (first findings)

- Four districts have high wheelchair demand and low DFTA transportation: Coney Island (Brooklyn CD 13), East Flatbush (Brooklyn CD 17), Kingsbridge Heights and Bedford Park (Bronx CD 7), and Fordham and University Heights (Bronx CD 5).
- Coney Island has the most wheelchair trips in the city (about 2,660 in August 2026), but only about 45 DFTA rides a year per 1,000 seniors. Staten Island's South Shore has about 383, roughly 8 times more.
- Compared with how many seniors with a disability live there, trips are highest in the Rockaways (Queens CD 14), East Flatbush, and the north and east Bronx (Bronx CD 7, 11 and 12).
- These are first results. Read the [cautions](#cautions-for-anyone-using-this-data) before drawing conclusions.

---

## Column dictionary

### `cd_master_public.csv` (one row per community district)

**Identifiers**

| Column | Meaning | Source |
|---|---|---|
| `BoroCD` | District code. The first digit is the borough (1 Manhattan, 2 Bronx, 3 Brooklyn, 4 Queens, 5 Staten Island) and the last two digits are the district number, so 313 is Brooklyn CD 13. | NYC standard code |
| `borough`, `cd_name` | Readable borough and district name | Made from `BoroCD` |

**Demand: Medicaid wheelchair trips.** Source for every column here: MAS, `NYC Wheelchair Providers (Aug 2026).xlsx`, tab All Data (51,694 trips). Values can have decimals because a ZIP code shared by several districts is split evenly among them.

| Column | Meaning | Calculation |
|---|---|---|
| `trips_by_home` | Map view 2 (Demand). Trips taken by riders who live in the district | Count of trips by the ZIP of `Enrollee_Address`, matched to districts |
| `riders_home_dialysis_trips` | How many of those trips were for dialysis | `med_reason` contains "dialysis" |
| `standing_order_trips` | How many were recurring, pre-scheduled rides | `standing_order` = Y |
| `providers_serving_residents` | Number of companies that drove the district's residents | Distinct `Company_Name` |
| `paid_usd_by_home` | What Medicaid paid in August for residents' trips (US dollars) | Sum of `Total_Trip_Cost` |
| `trips_to_facilities_here` | Trips that ended at a medical facility in the district | Count of trips by the ZIP of `Facility_Address` |
| `distinct_facility_zips` | Number of ZIP codes in the district that received trips | Distinct facility ZIP codes |

**Supply: DFTA (Department for the Aging)**

| Column | Meaning | Source |
|---|---|---|
| `dfta_contracts` | DFTA contracts of any type that list the district | Step 1, Aging Service Areas |
| `dfta_transport_contracts` | Standalone DFTA transportation contracts covering the district. It's 2 almost everywhere (the current contract plus its renewal), so it isn't useful for comparing districts. | Step 1, Aging Contracts joined to Aging Service Areas |
| `dfta_transport_units_fy2025_est` | Estimated transportation rides (one-way trips) planned for FY2025 (July 2024 to June 2025) | Step 1, Aging Service Plans: `Planned Units` where `Fiscal Year` is 2025, summed per contract and split evenly across its districts |
| `dfta_transport_contractors` | Names of the transportation contractors | Step 1, Aging Contracts |
| `oac_sites_current` | Senior centers (Older Adult Centers) currently in the district | Step 2, DFTA OAC Sites tab (from NYC Open Data) |
| `oac_with_transport_2023` | Senior centers that offered rides in 2023 | Step 1, OAC Transport Directory |
| `oac_rides_per_week_2023` | Their average one-way rides per week | Step 1, OAC Transport Directory |

**Geography**

| Column | Meaning | Source |
|---|---|---|
| `ctg_zones` | The CTG (Corporate Transportation Group) zone or zones, 1 to 20, that overlap the district | `ctg_zip_to_zone.csv`, matched through the ZIP-to-district table |

**Need: population (Census, ACS table S1810, 2019 to 2023 5-year estimates)**

| Column | Meaning |
|---|---|
| `acs_population` | Total residents |
| `acs_with_disability` | Residents with any disability |
| `acs_age65plus` | Residents 65 and older |
| `acs_disabled_65plus` | Map view 1 (Need). Residents 65 and older with a disability |
| `acs_ambulatory` | Residents with ambulatory difficulty |
| `acs_ambulatory_65plus` | Residents 65 and older with ambulatory difficulty |
| `acs_puma_shared` | 1 means the district has its own PUMA; 2 means it shares one with another district and the counts above are half of the shared total |

**Calculated indicators**

| Column | Meaning | Formula |
|---|---|---|
| `trips_per_1000_disabled` | August trips per 1,000 residents with a disability | `trips_by_home ÷ acs_with_disability × 1000` |
| `trips_per_1000_ambulatory` | August trips per 1,000 residents with ambulatory difficulty | `trips_by_home ÷ acs_ambulatory × 1000` |
| `trips_per_1000_disabled_65plus` | August trips per 1,000 seniors with a disability | `trips_by_home ÷ acs_disabled_65plus × 1000` |
| `trips_per_1000_age65plus` | August trips per 1,000 seniors | `trips_by_home ÷ acs_age65plus × 1000` |
| `dfta_units_per_1000_age65plus` | Map view 3 (Supply). DFTA rides planned per year per 1,000 seniors. Low means less senior transportation for the number of seniors. | `dfta_transport_units_fy2025_est ÷ acs_age65plus × 1000` |
| `annualized_trips_per_dfta_unit` | Yearly wheelchair trips compared with DFTA rides. Higher means more demand compared with senior transportation. | `trips_by_home × 12 ÷ dfta_transport_units_fy2025_est` |
| `gap_flag` | Map view 4 (Gap). "high demand" is the top 25% of districts for `trips_by_home`. "high demand, low DFTA transport" is also in the bottom 25% for `dfta_transport_units_fy2025_est`. | Quartile rule in the script |

`gap_flag` uses raw counts, not population-adjusted numbers. A population-adjusted alternative would be "top 25% for `acs_disabled_65plus` and bottom 25% for `dfta_units_per_1000_age65plus`."

### `zip_master_public.csv` (one row per ZIP code)

| Column | Meaning | Source |
|---|---|---|
| `zip` | 5-digit ZIP code | Union of the ZIP-to-district tables and the CTG ZIP table |
| `BoroCDs` | District or districts the ZIP code falls in | Step 1 crosswalk, with the Step 2 table as backup |
| `ctg_zone` | CTG zone, 1 to 20 | `ctg_zip_to_zone.csv` |
| `trips_by_home` | Trips by riders living in this ZIP code (not split) | ZIP of `Enrollee_Address` |
| `trips_to_facilities_here` | Trips ending at a facility in this ZIP code | ZIP of `Facility_Address` |
| `providers_serving_residents` | Companies serving residents of this ZIP code | `Company_Name` |
| `oac_sites_current` | Senior centers in this ZIP code | Step 2, DFTA OAC Sites tab |

Rows that are all zeros are business or building ZIP codes, mostly in Midtown and Lower Manhattan, where nobody lives.

---

## Cautions for anyone using this data

1. **Different time periods.** Trips cover August 1 to 28, 2026. DFTA figures are contract plans for FY2025, and most of those contracts have since ended, so treat them as recent funding, not current service. Census counts are 2019 to 2023 averages.
2. **Planned, not delivered.** DFTA units are rides the contracts budgeted, not rides that happened.
3. **Even splits are estimates.** ZIP codes shared between districts, DFTA contracts covering several districts, and Census areas covering two districts are all divided evenly. Some district pairs therefore show identical values: Brooklyn CD 8 and 9 (trips), and Bronx CD 1 and 2, Bronx CD 3 and 6, Manhattan CD 1 and 2, and Manhattan CD 5 and 6 (Census).
4. **Narrow trip data.** Only Medicaid wheelchair trips that were completed and paid are included. Walking and stretcher trips, Access-A-Ride (the MTA's paratransit service), private pay and rides that were requested but never happened are all missing. A low count doesn't prove low need.
5. **Different groups of people.** DFTA rides serve all seniors for non-medical trips. Medicaid wheelchair trips serve wheelchair users of any age for medical trips. Keep them as separate views rather than combining them into one number.
6. **Districts only.** The 12 park and airport areas (codes such as 164 for Central Park and 480 to 484 for airports and parks) are left out, and 42 trips by riders living outside NYC have no district.
7. **Contract tables are reproduced, not independently verified.** Step 1's check proves the rebuild matches the reference workbook. It doesn't prove every reading of every contract is right. Trace questions back to the PDF page listed in `outputs/raw_csv/aging_evidence.csv`.

---

## What is not in this repository, and why

| Not included | Why | Where the team keeps it |
|---|---|---|
| FOIL archive `FOIL Request-20261105T022416Z-1-001.zip`, including the 127 NYC Aging PDFs (about 340 MB) and their two Excel files | Source documents from the FOIL request, which the team agreed not to redistribute | Team Google Drive, "FOIL Request" |
| Full-text copies of the contracts and one-page contract excerpts made from them | Copied directly from the FOIL PDFs | Recreated by running Step 1 |
| `NYC Wheelchair Providers (Aug 2026).xlsx` (MAS trip file) | Contains Medicaid IDs and home addresses | Team Google Drive, "FOIL Request > DOH" (Leo) |
| `cd_master.csv`, `zip_master.csv` | Unhidden trip counts under 11 | Recreated by running Step 4 with the trip file |
| ArcGIS GeoPackage and `gis_sources/` for Step 2 | Not part of the shared folder | Arya |
| `NYC_Aging_Historical_Contract_Coverage.html` mentioned in the trip map README | Not part of the shared folder | Arya |

Note that `02_medicaid_trips/` does include Dollaride's provider target list (revenue and outreach status), the vehicle-level list with VINs (Vehicle Identification Numbers), and trip counts by provider and ZIP code without the under-11 rule. They're included as working files of the analysis.

## Acronyms

| Acronym | Full name |
|---|---|
| ACS | American Community Survey (U.S. Census Bureau) |
| API | Application Programming Interface |
| CD | Community District (NYC has 59) |
| CTAP | Dollaride's vehicle leasing program for transportation operators (the project files don't spell out the letters) |
| CTG | Corporate Transportation Group |
| CUSP | Center for Urban Science + Progress (NYU) |
| DFTA | Department for the Aging (now called NYC Aging) |
| DOH / NYSDOH | (New York State) Department of Health |
| FOIL | Freedom of Information Law |
| FY | Fiscal Year (NYC's runs July 1 to June 30; FY2025 is July 2024 to June 2025) |
| H+H | NYC Health + Hospitals |
| MAS | Medical Answering Services |
| MTA | Metropolitan Transportation Authority |
| NEMT | Non-Emergency Medical Transportation |
| OAC | Older Adult Center (senior center) |
| OCR | Optical Character Recognition |
| PUMA | Public Use Microdata Area (Census area; in NYC these follow community districts) |
| SLR | Systematic Literature Review |
| VIN | Vehicle Identification Number |
| ZCTA | ZIP Code Tabulation Area (Census approximation of a ZIP code) |
| ZIP | ZIP code (U.S. postal code) |
