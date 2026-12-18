# Validation of this delivered code package

On 18 November 2026, all eight code cells in the notebook executed from a fresh Python 3.12.14 kernel against the original November 5 FOIL archive. All 129 required source members passed their hash checks. The seven reconstructed sheets matched all **18,941 reference cells, including headers**, with zero value differences. See `audit/reproduction_check.json` for per-sheet results.

The 18 recovered original script copies passed their recorded SHA-256 checks. The user's original workbook was unchanged. The executed notebook was exported to HTML and its introduction, outputs, comparison table, and limitations were visually inspected. The JupyterLab GUI itself was not launched; execution used nbclient and the Python kernel.

This is a reproduction test, not an independent source-data correctness certification. Five pre-existing source inconsistencies remain in `outputs/raw_csv/aging_quality_issues.csv`: three renewal budget-total conflicts, the C75 term-date conflict, and the C86 payment-ceiling/appendix-total conflict. See those records before interpreting the affected values.

## Files excluded from the shareable ZIP

The original source archive, staged source PDFs/Excel files, temporary extracted full text, Python environments, and bytecode caches are excluded. The reference workbook, derived CSVs, code, audit reports, notebook, and HTML walkthrough are included. Supply the original source archive separately to rerun the notebook.
