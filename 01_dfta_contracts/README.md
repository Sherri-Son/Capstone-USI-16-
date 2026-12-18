# Dollaride Aging dataset: reproducible code package

This package reconstructs the seven worksheets in `reference/Dollaride_Capstone_Dataset_EN.xlsx` from the supplied NYC Aging source collection. It includes recovered historical scripts and a new portable Python/JupyterLab workflow prepared on November 18, 2026.

The workbook is a **combined dataset**: contract fields extracted from PDFs, registry information joined from the sponsor's contract-summary Excel file, annual values read from a second Excel file, and directory/geography tables extracted from a transportation RFP. It is not a transcription of every page of every PDF.

The original source PDFs, source Excel files, and source ZIP are **not distributed with this package**. They remain on the user's computer. Another team member must obtain the original shared FOIL ZIP before running the workflow. The included reference workbook and historical extraction caches are derived artifacts, not replacements for those source files.

## Quick start in JupyterLab

1. Extract this code package into a writable folder. Keep its subfolders together.
2. Download or copy the original source archive into `inputs/`:

   ```text
   inputs/FOIL Request-20261105T022416Z-1-001.zip
   ```

   On the original computer, that archive was located at:

   ```text
   C:/Users/wmdgod/Desktop/2026fall/capstone/FOIL Request-20261105T022416Z-1-001.zip
   ```

   You do not need to unzip it manually. The pipeline extracts only the `Department of Aging` members it needs. It does not extract or analyze the archive's DOH or NYC H+H files.

3. Use a Python environment; Python 3.12 is the runtime used while preparing this package. In a terminal opened in the package folder, run:

   ```bash
   python -m pip install -r requirements.txt
   python -m jupyter lab
   ```

   A separate virtual environment is optional. If using an existing Jupyter installation, install the requirements into the same Python environment as the notebook kernel. `%pip install -r requirements.txt` in a notebook cell installs into that kernel's environment; restart the kernel afterward if requested.

4. Open `Reproduce_Dollaride_Dataset.ipynb` in JupyterLab. Check the archive/output paths in its configuration cell, select the intended Python kernel, and run the cells in order, or use **Restart Kernel and Run All Cells**. Leave the extraction cell running until it finishes.
5. Read the run's audit output before using the workbook. The authoritative cell-comparison result is `outputs/audit/reproduction_check.json`, particularly `comparison_passed` and `mismatches`. The existence of a workbook alone does not establish that the run passed.

The extraction and spreadsheet export run locally. This workflow does not call an LLM, a paid API, an OCR service, or a web-data endpoint. Internet access is needed to obtain the original ZIP and install Python packages if they are not already available.

### Command-line alternative

From the package folder:

```bash
python src/pipeline.py --archive "inputs/FOIL Request-20261105T022416Z-1-001.zip" --output outputs
```

`--archive` can point to the ZIP elsewhere on your computer. `--output` can select another generated-output directory. Existing generated files at that destination may be overwritten. Source files and the reference workbook are not edited.

## What the seven worksheets contain

The following are the **reference workbook's expected data-row counts**, excluding headers. The reproduction audit reports what a particular run actually generated and whether its cells match.

| Worksheet | Rows | Origin and row meaning | Important limit |
|---|---:|---|---|
| Aging Contracts | 125 | One awarded-contract document: 108 OAC/OACN documents, 9 FY2024–2026 transportation agreements, and 8 earlier transportation renewals. PDF fields are combined with an exact source-filename join to `DFTA_Contracts_Summary.xlsx`. | A contract document is not a unique operator, vehicle, current service, or Dollaride contract. |
| Transport Budgets | 43 | One contract–fiscal-year budget for the 17 dedicated transportation/renewal documents: 9 × 3 plus 8 × 2. | Historical planned contract budgets; not actual spending or fares. OAC whole-program budgets are excluded from this worksheet. |
| Aging Service Plans | 502 | One contract–fiscal-year–service category. Includes OAC transportation plans, dedicated individual/group plans, and older renewal TRAN rows. | Planned quantities with different unit definitions. Preserve blank/dash/missing values and separate unit categories. |
| Aging Service Areas | 332 | One contract–borough–Community District association, including explicitly documented areas and marked boroughwide expansions. | A relationship table, not geographically allocated trips. A contract can appear many times. |
| Annual Service Volumes | 134 | One program label, with FY2023–FY2026 columns, from the hidden raw sheet of `Annual_rides_by_volume.xlsx`. | Adjusted-service-unit definition and links to contract geography remain unconfirmed; FY2026 completeness is unconfirmed. |
| OAC Transport Directory | 80 | One FY2023 program directory entry from `Transportation_RFP_2023.pdf`, including location, service description, hours, and printed average one-way rides per week. | Historical directory information; not verified current operations or measured accessible-vehicle supply. |
| ZIP CD Crosswalk | 274 | One ZIP–Community District association printed in the transportation RFP. | Many-to-many associations, not validated full ZIP containment, a census-tract crosswalk, or allocation weights. |

The raw inventory has **127 PDFs: 125 contract documents and 2 RFP references**. The RFPs provide definitions and supplementary tables; they are not two additional awarded contracts.

### Excel sources and joins

- `DFTA_Contracts_Summary.xlsx` → `DFTA Contracts` worksheet: row 3 contains the A:U headers; rows 4–124 contain 121 detail records. Column U is the source PDF filename. The portable workflow joins by that exact filename, not by approximate organization names. Principal Address is column Q, DFTA PIN R, EPIN S, and contract number T. The final analysis workbook selects only a subset of the available fields.
- Four earlier renewal documents are absent from those 121 summary detail rows. Their missing registry fields remain missing. A principal/office address copied from the summary is not a verified service site, garage, charging location, or rider origin.
- `Annual_rides_by_volume.xlsx` → hidden `OAC and Transportation Service` worksheet: L5:O5 contains `NYC_Fiscal_Year`, `sf_program_type_name`, `sf_name`, and `Adjusted_Service_Units`. The supplied raw records are read from those columns and pivoted to 134 program rows. The visible `Contracted Provider` sheet is used as a consistency check. A displayed zero without a corresponding raw record remains missing with a status flag; the code does not invent a zero observed volume.

## Original scripts and the portable adapter

`original_scripts/` preserves recovered historical code. Some scripts refer to the original user's absolute paths, historical intermediate CSV/JSON files, JavaScript tooling, or broader analyses outside the final Aging workbook. They are retained for provenance and inspection; they are not all standalone commands for a different computer. `audit/original_code_manifest.json` records the copied code files and hashes.

`src/pipeline.py` is the new portable entry point. It performs these steps:

1. Verify the ZIP's 129 Aging members against `reviewed_inputs/source_manifest.json` and stage only those members under the output directory.
2. Call `src/regenerate_inputs.py` to reread PDF fields and rebuild `contract_inventory.json`, `oac_transportation.json`, and `transport_contracts.json`.
3. Apply the recovered normalization code in `src/legacy/`, rechecking relevant original PDF pages and preserving conflicts and missing values.
4. Join the source contract summary and read the source annual-service workbook.
5. Extract the RFP directory and ZIP/CD associations, then select the seven analysis tables.
6. Export the English workbook using **openpyxl**. This replaces the historical JavaScript/artifact-tool export dependency. Cell values, headers, worksheet order, and data types are compared; formatting and file bytes are not promised to be identical.
7. Compare the result with the supplied reference workbook and write the comparison report. The reference workbook is used for comparison only, not as an extraction input.

The default regeneration uses `reviewed_inputs/page_manifest.json` only for SHA-256-checked OAC page locations. Values are reread from the PDFs. The 17 transportation/renewal PDFs are read in full; the 108 long OAC/OACN contracts are read at relevant key pages. This is **not a new full legal review of every contract page**.

The historical extraction JSON files in `reviewed_inputs/` are retained for transparency. The default `run_all` workflow creates new extraction caches; it does not use those historical measured values as the regenerated output. The page locator contains page metadata, not service-volume values.

## Manual rules and source-specific assumptions

This is a reproducible workflow for the supplied collection, **not a general PDF parser or OCR system**. Different contract templates, scanned pages, or revised source workbooks may need code and review changes. Hash or schema failures should be investigated rather than disabled simply to make a run finish.

Some historical rules are intentionally explicit:

- The old transportation script contains reviewed units, lower-table budget totals, and service-area lists for 8 short FY2022–FY2023 renewals. These are historical manual transcriptions, not values newly inferred by an AI on each run. The downstream contract builder independently reads printed renewal terms and plan values again.
- W19's transportation table is on physical PDF page 98, continuing beyond its metadata page. Blank cells, printed dashes, explicit zero values, and absent rows are treated differently.
- The supplied contract generations have fixed fiscal-year columns and date patterns. The service narratives and constants, such as minimum group size, are reviewed source-specific interpretations with source-page references.
- Dedicated **individual rides**, **group rides**, **OAC combined service units**, and older **undefined TRAN units** remain separate categories. Multiplying group rides by five gives a derived planning minimum, not observed passengers. Annual `Adjusted_Service_Units` are a separate source measure whose precise definition remains unconfirmed.
- Some source documents contain conflicting totals or dates. For example, C86's body ceiling and Appendix C total differ. The workflow preserves conflicting source values and flags; it does not silently choose a convenient corrected amount.

Each regenerated cache has a `regeneration_audit.json` describing the retained manual dictionaries, constants, script hashes, and extraction scope. A rerun does not itself perform a fresh visual review; the regenerated records do not claim otherwise.

The contract audit retains five source conflicts in `outputs/raw_csv/aging_quality_issues.csv`: inconsistent upper/lower budget totals in renewals **196, 367, and 44Z**; a body-versus-Appendix term disagreement for **C75**; and **C86**'s body payment ceiling of **$2,760,170** versus its Appendix total of **$2,659,800**. The seven-sheet workbook deliberately selects fewer fields, so every conflict detail is not necessarily displayed there. These flags are part of the result, not evidence that the source documents were silently corrected.

## What the supplementary fields do—and do not—add

The extra directory, ZIP/CD, source-page, status, and identifier fields make the existing source collection easier to interpret and join. They are not newly acquired travel records. Generated IDs are technical identifiers; status and unit fields include explicit processing interpretations.

This seven-sheet package contains no passenger-level origin–destination (OD) observations, census-tract demand, WAV fleet inventory, unmet-demand measurements, or verified charging-site feasibility. It does not include the separate NYC H+H payment/contract material, DOH request correspondence, MTA ridership, TLC records, census indicators, or charger datasets. Those sources require separate decisions and evidence before being joined to this dataset.

Community Districts describe documented service coverage. Do not join the service-area table and then sum repeated contract totals as if each district had its own allocation. Do not use an organization's office address as proof of where its riders live or where vehicles are stationed. Contracted/planned service and reported annual service are also different measures; neither alone establishes unmet accessible-transportation demand.

## Outputs and audit interpretation

With the default output folder, inspect:

| Path | Purpose |
|---|---|
| `outputs/Dollaride_Capstone_Dataset_Reproduced.xlsx` | Reconstructed seven-sheet workbook |
| `outputs/analysis_csv/` | The seven selected analysis tables |
| `outputs/csv/` and `outputs/raw_csv/` | Broader extraction/normalization tables, including fields excluded from the final workbook |
| `outputs/metadata/` | Worksheet payload, field mappings, selection rules, and table catalog |
| `outputs/audit/source_validation.json` | Actual source-member hash checks |
| `outputs/audit/summary_join.json` | Exact summary matches and four unmatched renewal files |
| `outputs/audit/annual_source_cells.csv` | Annual values traced to their source cells |
| `outputs/audit/aging/validation.json` | Contract checks and recorded source inconsistencies |
| `outputs/work/regenerated_inputs/regeneration_audit.json` | Manual rules and PDF extraction scope |
| `outputs/audit/reproduction_check.json` | Result of the final cell-by-cell comparison |

This README does not assert that a future or unfinished run has passed. Check the report produced by the actual run. If the run fails before comparison, an old report from a previous run is not evidence that the new run passed; use a fresh output directory when comparing revisions.

Matching the reference workbook proves **reproduction equivalence**, not independent correctness of every source interpretation. Historical CSVs, old extraction JSON, and old numeric audits can share the same upstream logic; agreement among them is not multiple independent confirmations. A disagreement should be traced to the original PDF page or Excel cell. Source conflicts and interpretation questions may still require confirmation with the sponsor.

## Common problems

- **ZIP not found:** obtain the original archive and check the notebook's `ARCHIVE` path. The reference workbook cannot replace it.
- **Source revision mismatch:** check that the ZIP contains the intended original source files. Different ZIP packaging can be acceptable if the required member files match; changed member contents require review and a deliberate manifest update.
- **Missing package or wrong kernel:** install `requirements.txt` using the active notebook kernel's Python environment, then restart that kernel.
- **PDF parsing assertion fails:** keep the traceback and source filename/page. Do not replace an unparsed cell with zero.
- **Final cells differ:** inspect `outputs/audit/reproduction_check.json`. Do not overwrite the reference workbook to conceal the difference.

Keep the downloaded ZIP unchanged so every output remains traceable to the supplied source version.
