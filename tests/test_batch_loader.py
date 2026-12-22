import csv
import json
from pathlib import Path
import sys
import tempfile
import unittest
from datetime import date, timedelta


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "code"))

from rollover_engine.batch_loader import load_batch_inputs
from rollover_engine.orchestrator import build_report_in_memory
from rollover_engine.cm_adapter import EXPECTED_CM_COLUMNS
from rollover_engine.fo_adapter import EXPECTED_COLUMNS


HISTORY_DATES = [
    "2026-03-30",
    "2026-04-28",
    "2026-05-26",
    "2026-06-30",
    "2026-07-28",
    "2026-08-25",
]


def write_csv(path, columns, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open(
        "w",
        encoding="utf-8",
        newline="",
    ) as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=columns,
        )
        writer.writeheader()
        writer.writerows(rows)

    return path


def make_cm_record(trade_date):
    row = {column: "" for column in EXPECTED_CM_COLUMNS}

    row.update({
        "TradDt": trade_date,
        "BizDt": trade_date,
        "Sgmt": "CM",
        "Src": "NSE",
        "FinInstrmTp": "STK",
        "FinInstrmId": "10001",
        "ISIN": "INE000A01001",
        "TckrSymb": "ABC",
        "SctySrs": "EQ",
        "ClsPric": "100",
        "PrvsClsgPric": "99",
    })

    return row


def make_fo_records(trade_date, symbol="ABC"):
    current = date.fromisoformat(trade_date)

    rows = []

    for index, days in enumerate((0, 28, 56), start=1):

        expiry = (current + timedelta(days=days)).isoformat()

        rows.append({
            "TRADE_DATE": trade_date,
            "INSTRUMENT": "FUTSTK",
            "SOURCE_INSTRUMENT_TYPE": "STF",
            "SYMBOL": symbol,
            "INSTRUMENT_ID": f"{trade_date.replace('-', '')}{index}",
            "ORIGINAL_EXPIRY": expiry,
            "ACTUAL_EXPIRY": expiry,
            "CLOSE_PRICE": "100",
            "OPEN_INT": str(index * 100),
            "EXPIRY_STATUS": "STANDARD",
            "EXPIRY_SOURCE": "SYNTHETIC_TEST",
            "SOURCE_FORMAT": "TEST",
            "SOURCE_FILE": "synthetic.csv",
        })

    return rows


class TestBatchLoader(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

        self.config_dir = (
            self.root / "code" / "config" / "batches"
        )
        self.config_dir.mkdir(parents=True, exist_ok=True)

        self.config_path = (
            self.config_dir / "2026-09-29.json"
        )

        self.base = (
            self.root / "data" / "batches" / "2026-09-29"
            / "04_SELECTION"
        )

        current_cm = (
            self.base / "CM_CURRENT"
            / "cm_equity_latest_20260929.csv"
        )

        previous_cm = (
            self.base / "CM_PREVIOUS"
            / "cm_equity_previous_20260825.csv"
        )

        current_fo = (
            self.base / "FO_CURRENT"
            / "fo_futures_latest_20260929.csv"
        )

        write_csv(
            current_cm,
            EXPECTED_CM_COLUMNS,
            [make_cm_record("2026-09-29")],
        )

        write_csv(
            previous_cm,
            EXPECTED_CM_COLUMNS,
            [make_cm_record("2026-08-25")],
        )

        write_csv(
            current_fo,
            EXPECTED_COLUMNS,
            make_fo_records("2026-09-29"),
        )

        history_entries = []

        for trade_date in HISTORY_DATES:

            file_path = (
                self.base / "FO_HISTORY"
                / f"fo_futures_{trade_date.replace('-', '')}.csv"
            )

            write_csv(
                file_path,
                EXPECTED_COLUMNS,
                make_fo_records(trade_date),
            )

            history_entries.append({
                "month": trade_date[:7],
                "trade_date": trade_date,
                "file": file_path.relative_to(self.root).as_posix(),
            })

        config = {
            "schema_version": 1,
            "project": "RolloverChronicle",
            "batch": {
                "batch_id": "2026-09-29",
                "purpose": "HISTORICAL_BACKFILL",
                "report_month": "2026-09",
                "report_trade_date": "2026-09-29",
                "expiry_trade_date": "2026-09-29",
                "previous_month": "2026-08",
                "previous_expiry_trade_date": "2026-08-25",
            },
            "calculation_rules": {
                "instrument": "FUTSTK",
                "required_history_months": 6,
                "require_all_six_valid_months": True,
                "rollover_expiries": 3,
                "rank_method": "min",
                "rounding_decimals": 2,
            },
            "inputs": {
                "current_cash": current_cm.relative_to(self.root).as_posix(),
                "previous_cash": previous_cm.relative_to(self.root).as_posix(),
                "current_futures": current_fo.relative_to(self.root).as_posix(),
            },
            "historical_fo_snapshots": history_entries,
            "previous_month_snapshot": {
                "month": "2026-08",
                "trade_date": "2026-08-25",
                "file": history_entries[-1]["file"],
            },
            "final_column_labels": {
                "current_rollover": "ROLLOVER_SEP_2026",
                "average_rollover": "AVG_ROLL_6M",
                "current_rollover_cost": "ROLLOVER_COST_SEP_2026",
                "average_rollover_cost": "AVG_COST_6M",
                "previous_rollover": "ROLLOVER_AUG_2026",
                "previous_rollover_cost": "ROLLOVER_COST_AUG_2026",
            },
        }

        self.config = config

        self.config_path.write_text(
            json.dumps(config, indent=2),
            encoding="utf-8",
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_batch_loader_exposes_final_report_labels(self):
        result = load_batch_inputs(
            self.config_path,
            project_root=self.root,
        )

        labels = result["final_column_labels"]

        self.assertEqual(
            labels["current_rollover"],
            "ROLLOVER_SEP_2026",
        )

        self.assertEqual(
            labels["average_rollover"],
            "AVG_ROLL_6M",
        )

        self.assertEqual(
            labels["previous_rollover"],
            "ROLLOVER_AUG_2026",
        )

    def test_synthetic_batch_to_orchestrator_handoff(self):
        loaded = load_batch_inputs(
            self.config_path,
            project_root=self.root,
        )

        files_before = sorted(
            item.relative_to(self.root).as_posix()
            for item in self.root.rglob("*")
            if item.is_file()
        )

        report = build_report_in_memory(
            loaded,
            exceptions=set(),
        )

        files_after = sorted(
            item.relative_to(self.root).as_posix()
            for item in self.root.rglob("*")
            if item.is_file()
        )

        self.assertEqual(report["summary"]["status"], "CALCULATED_IN_MEMORY")
        self.assertEqual(report["summary"]["symbol_count"], 1)
        self.assertEqual(report["summary"]["report_row_count"], 1)
        self.assertEqual(len(report["columns"]), 13)

        self.assertEqual(
            report["columns"][5],
            "ROLLOVER_SEP_2026",
        )

        self.assertEqual(
            report["columns"][6],
            "AVG_ROLL_6M",
        )

        self.assertEqual(
            report["columns"][10],
            "DIFF",
        )

        self.assertEqual(
            report["rows"][0]["SYMBOL"],
            "ABC",
        )

        self.assertEqual(report["summary"]["files_written"], 0)
        self.assertEqual(files_before, files_after)

    def test_load_valid_batch(self):
        result = load_batch_inputs(
            self.config_path,
            project_root=self.root,
        )

        self.assertEqual(
            result["audit"]["status"],
            "INPUTS_VALIDATED",
        )

        self.assertEqual(
            result["audit"]["historical_snapshots"],
            6,
        )

        self.assertEqual(
            result["audit"]["current_fo_symbols"],
            1,
        )

        self.assertEqual(
            result["audit"]["previous_isin_matches"],
            1,
        )

    def test_previous_month_fo_references_august_history(self):
        result = load_batch_inputs(
            self.config_path,
            project_root=self.root,
        )

        self.assertIs(
            result["inputs"]["previous_month_fo"],
            result["inputs"]["historical_fo"]["2026-08-25"],
        )

    def test_missing_historical_file_rejected(self):
        target = (
            self.base / "FO_HISTORY" / "fo_futures_20260330.csv"
        )

        target.unlink()

        with self.assertRaises(FileNotFoundError):
            load_batch_inputs(
                self.config_path,
                project_root=self.root,
            )

    def test_current_fo_symbol_missing_from_cash_rejected(self):
        current_fo = (
            self.base / "FO_CURRENT"
            / "fo_futures_latest_20260929.csv"
        )

        write_csv(
            current_fo,
            EXPECTED_COLUMNS,
            make_fo_records("2026-09-29", symbol="XYZ"),
        )

        with self.assertRaises(ValueError):
            load_batch_inputs(
                self.config_path,
                project_root=self.root,
            )

    def test_previous_month_snapshot_path_mismatch_rejected(self):
        self.config["previous_month_snapshot"]["file"] = (
            self.config["historical_fo_snapshots"][0]["file"]
        )

        self.config_path.write_text(
            json.dumps(self.config, indent=2),
            encoding="utf-8",
        )

        with self.assertRaises(ValueError):
            load_batch_inputs(
                self.config_path,
                project_root=self.root,
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
