import csv
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path


LEGACY_COLUMNS = [
    "INSTRUMENT",
    "SYMBOL",
    "EXP_DATE",
    "OPEN_PRICE",
    "HI_PRICE",
    "LO_PRICE",
    "CLOSE_PRICE",
    "OPEN_INT*",
    "TRD_VAL",
    "TRD_QTY",
    "NO_OF_CONT",
    "NO_OF_TRADE",
]


def _iso_date(value, field, row_number):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Row {row_number}: missing {field}")

    value = value.strip()

    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(
            f"Row {row_number}: invalid {field}: {value}"
        ) from exc

    if parsed.isoformat() != value:
        raise ValueError(
            f"Row {row_number}: {field} must use YYYY-MM-DD"
        )

    return parsed.isoformat()


def _decimal(value, field, row_number):
    try:
        parsed = Decimal(value.strip())
    except (InvalidOperation, AttributeError, TypeError) as exc:
        raise ValueError(
            f"Row {row_number}: invalid {field}: {value}"
        ) from exc

    if not parsed.is_finite():
        raise ValueError(
            f"Row {row_number}: {field} must be finite"
        )

    return parsed


def load_legacy_fo_snapshot_csv(path, expected_trade_date):
    """
    Convert one cleaned 12-column RolloverForge FO CSV
    into the normalized RolloverChronicle FUTSTK records.

    The snapshot trade date must be supplied explicitly.
    It is never inferred from the filename.

    FUTIDX records are excluded.

    Unknown metadata remains blank:
      INSTRUMENT_ID = None
      ACTUAL_EXPIRY = None

    This function performs no file writes.
    """

    path = Path(path)

    if not path.is_file():
        raise FileNotFoundError(
            f"Legacy FO snapshot not found: {path}"
        )

    expected_date = _iso_date(
        expected_trade_date,
        "expected_trade_date",
        0,
    )

    records = []
    seen_contracts = set()
    futstk_source_rows = 0
    futidx_source_rows = 0

    with path.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as handle:

        reader = csv.DictReader(handle)

        if reader.fieldnames != LEGACY_COLUMNS:
            raise ValueError(
                "Legacy FO CSV schema mismatch. "
                f"Expected columns: {LEGACY_COLUMNS}; "
                f"Received: {reader.fieldnames}"
            )

        for row_number, row in enumerate(reader, start=2):

            if None in row:
                raise ValueError(
                    f"Row {row_number}: unexpected extra CSV fields"
                )

            instrument = (row.get("INSTRUMENT") or "").strip().upper()
            symbol = (row.get("SYMBOL") or "").strip().upper()

            if instrument not in {"FUTSTK", "FUTIDX"}:
                raise ValueError(
                    f"Row {row_number}: unsupported instrument "
                    f"{instrument!r}"
                )

            if not symbol:
                raise ValueError(
                    f"Row {row_number}: missing SYMBOL"
                )

            original_expiry = _iso_date(
                row.get("EXP_DATE"),
                "EXP_DATE",
                row_number,
            )

            # Index futures are deliberately excluded.
            if instrument == "FUTIDX":
                futidx_source_rows += 1
                continue

            futstk_source_rows += 1

            close = _decimal(
                row.get("CLOSE_PRICE"),
                "CLOSE_PRICE",
                row_number,
            )

            if close <= 0:
                raise ValueError(
                    f"Row {row_number}: CLOSE_PRICE must be positive"
                )

            oi = _decimal(
                row.get("OPEN_INT*"),
                "OPEN_INT*",
                row_number,
            )

            if oi < 0:
                raise ValueError(
                    f"Row {row_number}: OPEN_INT* cannot be negative"
                )

            if oi != oi.to_integral_value():
                raise ValueError(
                    f"Row {row_number}: OPEN_INT* must be an integer"
                )

            contract_key = (symbol, original_expiry)

            if contract_key in seen_contracts:
                raise ValueError(
                    f"Row {row_number}: duplicate FUTSTK contract "
                    f"{contract_key}"
                )

            seen_contracts.add(contract_key)

            records.append({
                "trade_date": expected_date,
                "instrument": "FUTSTK",
                "source_instrument_type": instrument,
                "symbol": symbol,
                "instrument_id": None,
                "original_expiry": original_expiry,
                "actual_expiry": None,
                "close": float(close),
                "oi": int(oi),
                "expiry_status": "LEGACY_ORIGINAL_ONLY_UNVERIFIED",
                "expiry_source": "EXP_DATE",
                "source_format": "LEGACY_CSV",
                "source_file": path.name,
            })

    if not records:
        raise ValueError(
            "Legacy FO snapshot contains no FUTSTK records"
        )

    return {
        "records": records,
        "audit": {
            "source_file": str(path.resolve()),
            "source_trade_date": expected_date,
            "futstk_source_rows": futstk_source_rows,
            "futidx_excluded_rows": futidx_source_rows,
            "normalized_futstk_rows": len(records),
            "unique_futstk_symbols": len({
                row["symbol"] for row in records
            }),
            "metadata_policy": "LEGACY_ORIGINAL_ONLY_UNVERIFIED",
            "status": "LEGACY_INPUT_VALIDATED",
            "files_written": 0,
        },
    }
