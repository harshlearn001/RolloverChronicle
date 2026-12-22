import csv
from pathlib import Path
import sys
import tempfile
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "code"))

from rollover_engine.cm_adapter import (
    EXPECTED_CM_COLUMNS,
    load_cm_snapshot_csv,
)


def make_cm_row(
    trade_date="2026-09-29",
    isin="INE144J01027",
    symbol="20MICRONS",
    instrument_id="10001",
    instrument_type="STK",
    series="EQ",
    close="212.80",
    previous_close="212.94",
):
    row = {column: "" for column in EXPECTED_CM_COLUMNS}

    row.update({
        "TradDt": trade_date,
        "BizDt": trade_date,
        "Sgmt": "CM",
        "Src": "NSE",
        "FinInstrmTp": instrument_type,
        "FinInstrmId": instrument_id,
        "ISIN": isin,
        "TckrSymb": symbol,
        "SctySrs": series,
        "ClsPric": close,
        "PrvsClsgPric": previous_close,
    })

    return row


class TestCMAdapter(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def write_csv(self, rows, columns=None):
        path = self.folder / "synthetic_cm.csv"
        columns = columns or EXPECTED_CM_COLUMNS

        with path.open(
            "w",
            encoding="utf-8",
            newline="",
        ) as handle:

            writer = csv.DictWriter(
                handle,
                fieldnames=columns,
                extrasaction="ignore",
            )

            writer.writeheader()
            writer.writerows(rows)

        return path

    def test_load_valid_equity_record(self):
        path = self.write_csv([make_cm_row()])

        records = load_cm_snapshot_csv(
            path,
            expected_trade_date="2026-09-29",
        )

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["isin"], "INE144J01027")
        self.assertEqual(records[0]["symbol"], "20MICRONS")
        self.assertAlmostEqual(records[0]["close"], 212.80)
        self.assertAlmostEqual(records[0]["previous_close"], 212.94)

    def test_load_previous_month_date(self):
        row = make_cm_row(
            trade_date="2026-08-25"
        )

        path = self.write_csv([row])

        records = load_cm_snapshot_csv(
            path,
            expected_trade_date="2026-08-25",
        )

        self.assertEqual(
            records[0]["trade_date"],
            "2026-08-25",
        )

    def test_reject_trade_date_mismatch(self):
        path = self.write_csv([
            make_cm_row(trade_date="2026-08-25")
        ])

        with self.assertRaises(ValueError):
            load_cm_snapshot_csv(
                path,
                expected_trade_date="2026-09-29",
            )

    def test_reject_non_stk_instrument(self):
        path = self.write_csv([
            make_cm_row(instrument_type="OPTSTK")
        ])

        with self.assertRaises(ValueError):
            load_cm_snapshot_csv(path)

    def test_reject_non_eq_series(self):
        path = self.write_csv([
            make_cm_row(series="BE")
        ])

        with self.assertRaises(ValueError):
            load_cm_snapshot_csv(path)

    def test_reject_duplicate_isin(self):
        rows = [
            make_cm_row(
                instrument_id="10001",
                symbol="AAA",
            ),
            make_cm_row(
                instrument_id="10002",
                symbol="BBB",
            ),
        ]

        path = self.write_csv(rows)

        with self.assertRaises(ValueError):
            load_cm_snapshot_csv(path)

    def test_reject_duplicate_symbol(self):
        rows = [
            make_cm_row(
                isin="INE144J01027",
                instrument_id="10001",
            ),
            make_cm_row(
                isin="INE253B01015",
                instrument_id="10002",
            ),
        ]

        path = self.write_csv(rows)

        with self.assertRaises(ValueError):
            load_cm_snapshot_csv(path)

    def test_reject_duplicate_instrument_id(self):
        rows = [
            make_cm_row(
                isin="INE144J01027",
                symbol="AAA",
                instrument_id="10001",
            ),
            make_cm_row(
                isin="INE253B01015",
                symbol="BBB",
                instrument_id="10001",
            ),
        ]

        path = self.write_csv(rows)

        with self.assertRaises(ValueError):
            load_cm_snapshot_csv(path)

    def test_reject_invalid_close(self):
        path = self.write_csv([
            make_cm_row(close="0")
        ])

        with self.assertRaises(ValueError):
            load_cm_snapshot_csv(path)

    def test_reject_invalid_previous_close(self):
        path = self.write_csv([
            make_cm_row(previous_close="-1")
        ])

        with self.assertRaises(ValueError):
            load_cm_snapshot_csv(path)

    def test_reject_wrong_schema(self):
        path = self.write_csv(
            [make_cm_row()],
            columns=EXPECTED_CM_COLUMNS[:-1],
        )

        with self.assertRaises(ValueError):
            load_cm_snapshot_csv(path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
