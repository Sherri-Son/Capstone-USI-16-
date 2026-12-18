# Step 3: Disability and senior population (Census)

`acs_s1810_puma_raw.csv` is the Census download used for every district's disability and senior counts: American Community Survey (ACS) table S1810, Disability Characteristics, 2019–2023 5-year estimates, by Public Use Microdata Area (PUMA).

The download is done by [`../04_merged_tables/merge_cd_master.py`](../04_merged_tables/merge_cd_master.py) (function `load_acs`), which needs a free Census API (Application Programming Interface) key. The [main README](../README.md#step-3-disability-and-senior-population-census) lists the variables used and how PUMAs are matched to community districts.
