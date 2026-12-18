# Step 4: Merged tables

Prepared by Sherri. `merge_cd_master.py` joins the contract tables (Step 1), the trip analysis (Step 2), the Census counts (Step 3) and the Corporate Transportation Group (CTG) zones in `ctg_zip_to_zone.csv` into:

- `cd_master_public.csv`: one row per community district (59)
- `zip_master_public.csv`: one row per ZIP code (219)
- `merge_qa.txt`: match rates, totals, Census variables used and the flagged districts

Trip counts under 11 are shown as `<11` in both public tables. The [main README](../README.md#step-4-merged-tables) explains every join and has the full [column dictionary](../README.md#column-dictionary).
