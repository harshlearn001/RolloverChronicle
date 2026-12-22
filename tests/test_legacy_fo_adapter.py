import csv
from pathlib import Path
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "code"))

from rollover_engine.legacy_fo_adapter import (
    LEGACY_COLUMNS,
    load_legacy_fo_snapshot_csv,
)
from rollover_engine.fo_adapter import (
    EXPECTED_COLUMNS,
    load_fo_snapshot_csv,
)


def make_row(
    instrument="FUTSTK",
    symbol="ABC",
    expiry="2026-12-30",
    close="105.50",
    oi="1000",
):
    return {
        "INSTRUMENT": instrument,
        "SYMBOL": symbol,
        "EXP_DATE": expiry,
        "OPEN_PRICE": "100.00",
        "HI_PRICE": "110.00",
        "LO_PRICE": "95.00",
        "CLOSE_PRICE": close,
        "OPEN_INT*": oi,
        "TRD_VAL": "100000",
        "TRD_QTY": "1000",
        "NO_OF_CONT": "100",
        "NO_OF_TRADE": "50",
    }


def write_legacy_csv(path, rows, columns=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=columns or LEGACY_COLUMNS,
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(rows)

    return path


class TestLegacyFOAdapter(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

        self.source = self.root / "legacy_input.csv"
        self.trade_date = "2026-11-23"

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_valid_conversion_and_index_exclusion(self):
        rows = [
            make_row("FUTSTK", "ABC"),
            make_row("FUTSTK", "XYZ", "2027-01-27", "205.25", "2500"),
            make_row("FUTIDX", "NIFTY", "2026-12-30", "25000", "5000"),
        ]

        write_legacy_csv(self.source, rows)

        result = load_legacy_fo_snapshot_csv(
            self.source,
            expected_trade_date=self.trade_date,
        )

        records = result["records"]
        audit = result["audit"]

        self.assertEqual(len(records), 2)
        self.assertEqual(
            {row["symbol"] for row in records},
            {"ABC", "XYZ"},
        )
        self.assertEqual(audit["futstk_source_rows"], 2)
        self.assertEqual(audit["futidx_excluded_rows"], 1)
        self.assertEqual(audit["normalized_futstk_rows"], 2)
        self.assertEqual(audit["files_written"], 0)

        self.assertTrue(
            all(row["instrument"] == "FUTSTK" for row in records)
        )

    def test_explicit_trade_date_is_used(self):
        write_legacy_csv(
            self.source,
            [make_row()],
        )

        result = load_legacy_fo_snapshot_csv(
            self.source,
            expected_trade_date="2026-11-23",
        )

        self.assertEqual(
            result["records"][0]["trade_date"],
            "2026-11-23",
        )

    def test_unknown_metadata_is_preserved_as_blank(self):
        write_legacy_csv(
            self.source,
            [make_row()],
        )

        record = load_legacy_fo_snapshot_csv(
            self.source,
            self.trade_date,
        )["records"][0]

        self.assertIsNone(record["instrument_id"])
        self.assertIsNone(record["actual_expiry"])
        self.assertEqual(
            record["expiry_status"],
            "LEGACY_ORIGINAL_ONLY_UNVERIFIED",
        )
        self.assertEqual(record["expiry_source"], "EXP_DATE")
        self.assertEqual(record["source_format"], "LEGACY_CSV")
        self.assertEqual(record["source_file"], "legacy_input.csv")

    def test_original_expiry_close_and_oi_are_mapped(self):
        write_legacy_csv(
            self.source,
            [
                make_row(
                    symbol="ABC",
                    expiry="2026-12-30",
                    close="105.50",
                    oi="123456",
                )
            ],
        )

        record = load_legacy_fo_snapshot_csv(
            self.source,
            self.trade_date,
        )["records"][0]

        self.assertEqual(record["original_expiry"], "2026-12-30")
        self.assertEqual(record["close"], 105.50)
        self.assertEqual(record["oi"], 123456)

    def test_duplicate_futstk_contract_rejected(self):
        write_legacy_csv(
            self.source,
            [
                make_row(symbol="ABC"),
                make_row(symbol="ABC"),
            ],
        )

        with self.assertRaisesRegex(ValueError, "duplicate FUTSTK"):
            load_legacy_fo_snapshot_csv(
                self.source,
                self.trade_date,
            )

    def test_fractional_open_interest_rejected(self):
        write_legacy_csv(
            self.source,
            [make_row(oi="1000.5")],
        )

        with self.assertRaisesRegex(ValueError, "must be an integer"):
            load_legacy_fo_snapshot_csv(
                self.source,
                self.trade_date,
            )

    def test_negative_open_interest_rejected(self):
        write_legacy_csv(
            self.source,
            [make_row(oi="-100")],
        )

        with self.assertRaisesRegex(ValueError, "cannot be negative"):
            load_legacy_fo_snapshot_csv(
                self.source,
                self.trade_date,
            )

    def test_nonpositive_close_rejected(self):
        write_legacy_csv(
            self.source,
            [make_row(close="0")],
        )

        with self.assertRaisesRegex(ValueError, "must be positive"):
            load_legacy_fo_snapshot_csv(
                self.source,
                self.trade_date,
            )

    def test_invalid_snapshot_date_rejected(self):
        write_legacy_csv(
            self.source,
            [make_row()],
        )

        with self.assertRaisesRegex(ValueError, "invalid expected_trade_date"):
            load_legacy_fo_snapshot_csv(
                self.source,
                "23-11-2026",
            )

    def test_wrong_legacy_schema_rejected(self):
        write_legacy_csv(
            self.source,
            [make_row()],
            columns=LEGACY_COLUMNS[:-1],
        )

        with self.assertRaisesRegex(ValueError, "schema mismatch"):
            load_legacy_fo_snapshot_csv(
                self.source,
                self.trade_date,
            )

    def test_normalized_records_pass_existing_fo_adapter(self):
        write_legacy_csv(
            self.source,
            [
                make_row("FUTSTK", "ABC"),
                make_row("FUTIDX", "NIFTY"),
            ],
        )

        result = load_legacy_fo_snapshot_csv(
            self.source,
            self.trade_date,
        )

        normalized_path = self.root / "normalized.csv"

        output_rows = []

        for record in result["records"]:
            output_rows.append({
                "TRADE_DATE": record["trade_date"],
                "INSTRUMENT": record["instrument"],
                "SOURCE_INSTRUMENT_TYPE": record["source_instrument_type"],
                "SYMBOL": record["symbol"],
                "INSTRUMENT_ID": "",
                "ORIGINAL_EXPIRY": record["original_expiry"],
                "ACTUAL_EXPIRY": "",
                "CLOSE_PRICE": str(record["close"]),
                "OPEN_INT": str(record["oi"]),
                "EXPIRY_STATUS": record["expiry_status"],
                "EXPIRY_SOURCE": record["expiry_source"],
                "SOURCE_FORMAT": record["source_format"],
                "SOURCE_FILE": record["source_file"],
            })

        with normalized_path.open(
            "w",
            encoding="utf-8-sig",
            newline="",
        ) as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=EXPECTED_COLUMNS,
            )
            writer.writeheader()
            writer.writerows(output_rows)

        loaded = load_fo_snapshot_csv(
            normalized_path,
            expected_trade_date=self.trade_date,
        )

        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0]["symbol"], "ABC")
        self.assertIsNone(loaded[0]["instrument_id"])
        self.assertIsNone(loaded[0]["actual_expiry"])

    def test_source_file_is_not_modified(self):
        write_legacy_csv(
            self.source,
            [make_row()],
        )

        before = self.source.read_bytes()

        load_legacy_fo_snapshot_csv(
            self.source,
            self.trade_date,
        )

        after = self.source.read_bytes()

        self.assertEqual(before, after)
        self.assertTrue(self.source.is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
