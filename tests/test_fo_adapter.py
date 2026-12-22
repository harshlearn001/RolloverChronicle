import csv
from pathlib import Path
import sys
import tempfile
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "code"))

from rollover_engine.fo_adapter import (
    EXPECTED_COLUMNS,
    load_fo_snapshot_csv,
)


def make_row(
    symbol="ABC",
    original_expiry="2026-09-29",
    actual_expiry="2026-09-29",
    instrument_id="10001",
    close="100.50",
    oi="1000",
    expiry_status="STANDARD",
    trade_date="2026-09-29",
):
    return {
        "TRADE_DATE": trade_date,
        "INSTRUMENT": "FUTSTK",
        "SOURCE_INSTRUMENT_TYPE": "STF",
        "SYMBOL": symbol,
        "INSTRUMENT_ID": instrument_id,
        "ORIGINAL_EXPIRY": original_expiry,
        "ACTUAL_EXPIRY": actual_expiry,
        "CLOSE_PRICE": close,
        "OPEN_INT": oi,
        "EXPIRY_STATUS": expiry_status,
        "EXPIRY_SOURCE": "SYNTHETIC_TEST",
        "SOURCE_FORMAT": "TEST",
        "SOURCE_FILE": "synthetic.csv",
    }


class TestFOAdapter(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def write_csv(self, rows, columns=None):
        path = self.folder / "synthetic_fo.csv"
        columns = columns or EXPECTED_COLUMNS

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

            for row in rows:
                writer.writerow(row)

        return path

    def test_load_standard_udiff_record(self):
        row = make_row()
        path = self.write_csv([row])

        records = load_fo_snapshot_csv(
            path,
            expected_trade_date="2026-09-29",
        )

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["symbol"], "ABC")
        self.assertEqual(records[0]["instrument_id"], "10001")
        self.assertEqual(records[0]["oi"], 1000)
        self.assertAlmostEqual(records[0]["close"], 100.50)
        self.assertEqual(
            records[0]["expiry_status"],
            "STANDARD",
        )

    def test_load_legacy_record_without_id_or_actual_expiry(self):
        row = make_row(
            instrument_id="",
            actual_expiry="",
            expiry_status="LEGACY_ORIGINAL_ONLY_UNVERIFIED",
        )

        path = self.write_csv([row])
        records = load_fo_snapshot_csv(path)

        self.assertIsNone(records[0]["instrument_id"])
        self.assertIsNone(records[0]["actual_expiry"])
        self.assertEqual(records[0]["original_expiry"], "2026-09-29")

    def test_reject_trade_date_mismatch(self):
        row = make_row(trade_date="2026-09-30")
        path = self.write_csv([row])

        with self.assertRaises(ValueError):
            load_fo_snapshot_csv(
                path,
                expected_trade_date="2026-09-29",
            )

    def test_reject_duplicate_symbol_original_expiry(self):
        first = make_row(instrument_id="10001")
        second = make_row(instrument_id="10002")

        path = self.write_csv([first, second])

        with self.assertRaises(ValueError):
            load_fo_snapshot_csv(path)

    def test_allow_same_actual_expiry_for_distinct_original_expiries(self):
        records = [
            make_row(
                symbol="VEDL",
                original_expiry="2026-04-28",
                actual_expiry="2026-04-28",
                instrument_id="67040",
            ),
            make_row(
                symbol="VEDL",
                original_expiry="2026-05-26",
                actual_expiry="2026-04-29",
                instrument_id="66413",
                expiry_status="ADJUSTED_EXPIRY",
            ),
            make_row(
                symbol="VEDL",
                original_expiry="2026-06-30",
                actual_expiry="2026-04-29",
                instrument_id="62867",
                expiry_status="ADJUSTED_EXPIRY",
            ),
        ]

        path = self.write_csv(records)
        loaded = load_fo_snapshot_csv(path)

        self.assertEqual(len(loaded), 3)
        self.assertEqual(
            loaded[1]["actual_expiry"],
            loaded[2]["actual_expiry"],
        )
        self.assertNotEqual(
            loaded[1]["original_expiry"],
            loaded[2]["original_expiry"],
        )

    def test_reject_duplicate_instrument_id(self):
        first = make_row(instrument_id="10001")
        second = make_row(
            symbol="XYZ",
            original_expiry="2026-10-27",
            actual_expiry="2026-10-27",
            instrument_id="10001",
        )

        path = self.write_csv([first, second])

        with self.assertRaises(ValueError):
            load_fo_snapshot_csv(path)

    def test_reject_negative_open_interest(self):
        row = make_row(oi="-1")
        path = self.write_csv([row])

        with self.assertRaises(ValueError):
            load_fo_snapshot_csv(path)

    def test_reject_nonpositive_close(self):
        row = make_row(close="0")
        path = self.write_csv([row])

        with self.assertRaises(ValueError):
            load_fo_snapshot_csv(path)

    def test_reject_wrong_schema(self):
        row = make_row()
        path = self.write_csv(
            [row],
            columns=EXPECTED_COLUMNS[:-1],
        )

        with self.assertRaises(ValueError):
            load_fo_snapshot_csv(path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
