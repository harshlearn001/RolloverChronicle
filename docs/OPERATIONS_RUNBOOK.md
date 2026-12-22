# RolloverChronicle — Operations Runbook

## 1. Purpose

This runbook defines the standard monthly workflow for preparing, validating, calculating and publishing RolloverChronicle reports.

The primary objective is to maintain reproducible calculations, reliable historical data and complete audit records.

## 2. Environment

**Project:** `H:\RolloverChronicle`

**Python:** 3.15.2 (validated runtime as of 22 December 2026)

Start PowerShell:

```powershell
Set-Location "H:\RolloverChronicle"
python --version
```

## 3. Monthly Input Requirements

Every monthly batch requires:

| Input | Purpose |
|---|---|
| Current cash | Current-month equity prices and ISIN |
| Previous cash | Previous-month equity identity and prices |
| Current futures | Current-month FUTSTK contracts |
| Six historical futures snapshots | Historical rollover calculations |
| Previous-month futures snapshot | Previous-month comparison metrics |
| Corporate-action registry | Metric-specific historical exclusions |

All input dates must match the dates specified in the batch configuration.

Never infer trading dates from the computer's calendar date or filenames.

## 4. Cash Data Validation

The CM adapter validates:

- Exact expected NSE CM UDiFF schema.
- `FinInstrmTp = STK`.
- `SctySrs = EQ`.
- Expected trading date.
- Unique ISIN.
- Unique symbol.
- Unique instrument ID.
- Valid positive close price.
- Valid positive previous-close price.

ISIN is the primary identity for month-over-month comparisons.

A symbol rename with an unchanged ISIN is permitted.

## 5. Futures Data Validation

The normalized FO adapter validates:

- Exact normalized 13-column schema.
- FUTSTK instrument.
- Valid trading date.
- Unique symbol and original-expiry combination.
- Valid close price.
- Valid non-negative integer open interest.
- Required source lineage metadata.

Contract identity:

`SYMBOL + ORIGINAL_EXPIRY`

Unknown actual expiry and instrument IDs must remain blank.

### Legacy RolloverForge adapter

Module:

`code/rollover_engine/legacy_fo_adapter.py`

Function:

`load_legacy_fo_snapshot_csv(path, expected_trade_date)`

The adapter supports the cleaned 12-column legacy futures CSV.

It excludes FUTIDX records from stock-futures output and assigns the status:

`LEGACY_ORIGINAL_ONLY_UNVERIFIED`

This status does not independently verify adjusted or actual expiry.

## 6. Historical Data Policy

Exactly six valid historical monthly observations are required for official six-month averages.

Rules:

1. Historical dates must be chronological.
2. Duplicate snapshots are rejected.
3. Missing historical snapshots prevent official averages.
4. Partial averages are diagnostic only.
5. Corporate-action exceptions are applied through the exception registry.
6. Original expiry remains the contract-selection identity.

## 7. Corporate-Action Exceptions

Reference:

`data/reference/corporate_action_exceptions.json`

Exceptions are date-specific and metric-specific.

Never manually delete historical records to bypass an exception.

Review the supporting documents before adding or modifying an exception.

## 8. Run the Full Test Suite

Before monthly processing:

```powershell
Set-Location "H:\RolloverChronicle"

$env:PYTHONDONTWRITEBYTECODE = "1"

python -m unittest discover -s tests -v

Remove-Item Env:\PYTHONDONTWRITEBYTECODE
```

Record the actual test count and outcome.

A previously observed result of 113/113 passed is historical evidence, not a replacement for a fresh test run.

## 9. Monthly Preview

The preview module is:

`code/rollover_engine/runner.py`

Function:

`run_batch_preview()`

The preview:

- Loads configured inputs.
- Validates schemas and dates.
- Applies historical exceptions.
- Calculates the report in memory.
- Independently validates the result.
- Returns input audit and calculation information.

The preview must not write CSV or manifest files.

Expected success status:

`PREVIEW_VALIDATED`

Required conditions:

- Validation is true.
- Validation errors are empty.
- `files_written` equals zero.
- Batch ID and report date are correct.
- Report symbol universe is complete.

Do not proceed to export when any validation fails.

## 10. Production Export

The exporter module is:

`code/rollover_engine/exporter.py`

Function:

`export_batch_report()`

The exporter requires explicit passing test evidence supplied by the caller.

Before publication, it:

1. Runs a fresh monthly preview.
2. Requires successful validation.
3. Checks source-file fingerprints before and after calculation.
4. Serializes the CSV.
5. Reads the staged CSV back.
6. Creates the JSON manifest.
7. Calculates SHA256 checksums.
8. Refuses to overwrite existing outputs.
9. Publishes through create-only hard links.
10. Attempts rollback if publication fails.

The exporter does not execute the test suite or independently prove caller-supplied test evidence.

CSV and manifest publication is not a single filesystem-wide atomic transaction. Verify both final files after every export.

**Never invoke the production exporter before the current monthly cash and futures inputs are complete, validated and approved.**

## 11. Post-Export Verification

After an approved export:

- Confirm CSV existence.
- Confirm manifest existence.
- Verify report rows and columns.
- Read back the CSV.
- Compare the report SHA256 with the manifest.
- Verify batch identity and report date.
- Review source and configuration fingerprints.
- Confirm that original sources remain unchanged.

Preserve every completed monthly report and manifest.

Never overwrite a previously published monthly report.

## 12. Git and GitHub

Repository:

https://github.com/harshlearn001/RolloverChronicle

Main branch:

`main`

Before staging:

```powershell
git status --short --branch
git --no-pager diff --check
git --no-pager diff --stat
```

The following are excluded from Git:

- Historical market datasets.
- Downloaded ZIP archives.
- Monthly batch data.
- Generated reports and manifests.
- Runtime logs and backups.
- Python bytecode and caches.

The corporate-action exception registry remains under version control.

## 13. December 2026 Reference Status

As of 22 December 2026:

| Item | Status |
|---|---|
| June–November futures history | 6/6 validated |
| Historical FUTSTK records | 3,789 |
| November 23 cash records | 2,773 |
| November futures symbols | 218 |
| Cash/futures symbol coverage | 218/218 |
| December historical staging | 7/7 verified |
| December 29 current cash | Pending EOD |
| December 29 current futures | Pending EOD |
| December production report | Not generated |

Never substitute older market data for missing December 29 inputs.

## 14. Monthly Completion Criteria

A monthly report is complete only when:

- All required inputs are present.
- Cash and futures adapters pass.
- Six historical observations are valid.
- Cash/futures identity checks pass.
- Corporate-action exceptions are handled.
- The monthly preview validates.
- CSV read-back verification passes.
- The manifest is complete.
- SHA256 checks are verified.
- Both output files are preserved without overwriting existing reports.