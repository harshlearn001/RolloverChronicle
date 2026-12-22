
# RolloverChronicle

**Monthly Indian Equity Futures Rollover Analytics Engine**

RolloverChronicle is a Python-based quantitative analytics system designed to calculate monthly stock-futures rollover characteristics using NSE cash-equity and futures market data.

The project focuses on accurate calculations, historical consistency, corporate-action handling, independent validation, source-data integrity and controlled report generation.

---

## 1. Key Features

- Month-over-month cash-equity price movement using ISIN identity.
- Futures basis calculation.
- Stock futures rollover percentage using the three nearest eligible contracts.
- Rollover cost calculation using the two nearest eligible contracts.
- Strict six-month historical rollover averages.
- Six-month rollover-cost averages.
- DIFF calculation and stock ranking.
- Corporate-action exception handling.
- Independent report validation.
- Read-only monthly batch preview.
- Controlled CSV and JSON manifest export.
- SHA256 source and output integrity verification.
- Protection against accidental report overwrites.

---

## 2. Calculation Methodology

| Metric | Formula |
|---|---|
| M_O_M | ((Current Spot - Previous Spot) / Previous Spot) × 100 |
| BASIS | Nearest Eligible Futures Close - Spot |
| ROLLOVER | ((Next OI + Far OI) / (Current OI + Next OI + Far OI)) × 100 |
| ROLLOVER COST | ((Next Futures Close - Current Futures Close) / Current Futures Close) × 100 |
| DIFF | Current Rollover - Six-Month Average Rollover |

### Historical Calculation Rules

- Exactly six valid monthly observations are required for an official six-month average.
- Partial historical averages are diagnostic only.
- Missing or excluded observations prevent an official six-month average.
- Ranking uses descending raw DIFF.
- The configured ranking method is minimum rank (`min`) for ties.
- Original contract expiry is used for contract selection.
- Unknown actual expiry and instrument identifiers are never fabricated.

---

## 3. Legacy Futures Data Handling

RolloverChronicle supports the cleaned 12-column RolloverForge futures CSV schema through its legacy adapter.

Legacy records are marked:

`LEGACY_ORIGINAL_ONLY_UNVERIFIED`

For these records:

- `INSTRUMENT_ID` remains blank.
- `ACTUAL_EXPIRY` remains blank.
- Original expiry is retained.
- Trade date is supplied explicitly.
- FUTIDX records are excluded from the normalized stock-futures output.

The system does not assume that original expiry and actual adjusted expiry are always identical.

---

## 4. Project Architecture

```text
RolloverChronicle/
│
├── code/
│   ├── config/
│   │   └── batches/
│   │       ├── 2026-09-29.json
│   │       ├── 2026-11-23.json
│   │       └── 2026-12-29.json
│   │
│   └── rollover_engine/
│       ├── __init__.py
│       ├── batch_loader.py
│       ├── calculations.py
│       ├── cm_adapter.py
│       ├── exceptions.py
│       ├── exporter.py
│       ├── fo_adapter.py
│       ├── history.py
│       ├── legacy_fo_adapter.py
│       ├── orchestrator.py
│       ├── report_validation.py
│       └── runner.py
│
├── data/
│   └── reference/
│       └── corporate_action_exceptions.json
│
├── docs/
│   └── OPERATIONS_RUNBOOK.md
│
├── tests/
│   ├── test_batch_loader.py
│   ├── test_cm_adapter.py
│   ├── test_exception_registry.py
│   ├── test_exporter.py
│   ├── test_fo_adapter.py
│   ├── test_history_engine.py
│   ├── test_legacy_fo_adapter.py
│   ├── test_orchestrator.py
│   ├── test_report_validation.py
│   ├── test_rollover_rules.py
│   └── test_runner.py
│
├── reports/
├── logs/
├── backups/
├── .gitignore
└── README.md
```

---

## 5. Requirements

- Windows operating system.
- Python 3.15.2 (validated project runtime as of 22 December 2026).
- Git.

The current calculation engine and automated tests use Python standard-library modules.

---

## 6. Installation

Clone the repository:

```powershell
git clone https://github.com/harshlearn001/RolloverChronicle.git

Set-Location "RolloverChronicle"

python --version
```

---

## 7. Run Automated Tests

Execute the complete test suite:

```powershell
Set-Location "H:\RolloverChronicle"

$env:PYTHONDONTWRITEBYTECODE = "1"

python -m unittest discover -s tests -v

Remove-Item Env:\PYTHONDONTWRITEBYTECODE
```

### Latest observed test results

**22 December 2026**

| Test Group | Tests Passed |
|---|---:|
| Original calculation and validation tests | 84 |
| Monthly runner tests | 4 |
| Legacy FO adapter tests | 12 |
| Exporter tests | 13 |
| **Total** | **113 / 113** |

- Failures: 0
- Errors: 0

Run the complete suite again after code changes and before production export.

---

## 8. Monthly Processing Workflow

The monthly processing lifecycle follows these steps:

1. Prepare the monthly batch configuration.
2. Prepare current cash-equity data.
3. Prepare previous-month cash-equity data.
4. Prepare current futures data.
5. Prepare six historical futures snapshots.
6. Validate source schemas, dates, symbols and contract identities.
7. Load the corporate-action exception registry.
8. Execute the monthly preview.
9. Review calculation and report validation.
10. Export the final CSV and JSON manifest.
11. Verify SHA256 checksums and output integrity.

See [Operations Runbook](docs/OPERATIONS_RUNBOOK.md) for detailed commands and procedures.

---

## 9. Preview and Export Architecture

RolloverChronicle separates report calculation from report publication.

### Monthly Preview

Module:

`code/rollover_engine/runner.py`

Function:

`run_batch_preview()`

Responsibilities:

- Load configured inputs.
- Validate input data.
- Apply corporate-action exceptions.
- Calculate the monthly report in memory.
- Independently validate the report.
- Return the report, audit and validation results.

**The preview does not create or overwrite report files.**

### Production Exporter

Module:

`code/rollover_engine/exporter.py`

Function:

`export_batch_report()`

Responsibilities:

- Run a fresh monthly preview.
- Require successful report validation.
- Check source-file fingerprints.
- Serialize the report into CSV.
- Verify CSV contents through read-back.
- Generate the JSON run manifest.
- Calculate SHA256 checksums.
- Refuse to overwrite existing output files.
- Attempt rollback if publication fails.

The CSV uses UTF-8 with BOM to preserve the established report format.

The exporter requires explicit test evidence supplied by the caller. It does not independently execute or cryptographically verify the test suite.

Publication of the CSV and manifest is not a single filesystem-wide atomic transaction. Both output artifacts must be checked after publication.

---

## 10. Data Integrity and Safety

The project follows these principles:

- Original market-data sources must remain unchanged.
- Missing market data must never be fabricated.
- Missing actual expiry and instrument identifiers must remain blank.
- All six historical observations are required for official historical averages.
- Corporate-action exceptions must be handled through the exception registry.
- Existing monthly reports must never be overwritten.
- Every published report must have a corresponding manifest.
- Source and output checksums must be verified.

### Git Exclusions

The `.gitignore` file excludes:

- Historical market datasets.
- Downloaded ZIP archives.
- Monthly batch data.
- Generated CSV reports.
- Run manifests.
- Runtime logs.
- Backup files.
- Python bytecode and cache directories.

The corporate-action exception registry is maintained under version control.

---

## 11. Current Project Status

**Status as of 22 December 2026**

| Component | Status |
|---|---|
| Core calculation engine | Complete |
| Cash and futures adapters | Validated |
| Legacy FO adapter | Validated |
| Six-month historical engine | Complete |
| Corporate-action exception registry | Implemented |
| Independent report validation | Complete |
| Monthly preview runner | Complete |
| Production exporter | Implemented and tested |
| Automated regression suite | 113/113 passed |
| September historical regression | Byte-for-byte match |
| December historical staging | 7/7 files verified |
| GitHub repository | Published |

### December 2026 Historical Data

- Historical period: June–November 2026.
- Historical FUTSTK records: 3,789.
- November 23 cash records: 2,773.
- November futures symbols: 218.
- Cash/futures symbol coverage: 218/218.
- Seven historical input files independently verified.

**Pending:**

- December 29 current cash EOD data.
- December 29 current futures EOD data.
- December 29 production preview and final report.

No December production report has been generated.

---

## 12. GitHub Repository

**Repository:** [RolloverChronicle](https://github.com/harshlearn001/RolloverChronicle)

**Owner:** harshlearn001

**Main branch:** `main`

---

## Project Objective

RolloverChronicle aims to provide a reproducible, auditable and reusable quantitative framework for understanding Indian equity futures rollover behaviour across monthly expiry cycles.

The long-term objective is to build a reliable historical rollover database that supports market research, stock-level positioning analysis and quantitative strategy development.