import csv
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path


EXPECTED_COLUMNS = [
    "TRADE_DATE",
    "INSTRUMENT",
    "SOURCE_INSTRUMENT_TYPE",
    "SYMBOL",
    "INSTRUMENT_ID",
    "ORIGINAL_EXPIRY",
    "ACTUAL_EXPIRY",
    "CLOSE_PRICE",
    "OPEN_INT",
    "EXPIRY_STATUS",
    "EXPIRY_SOURCE",
    "SOURCE_FORMAT",
    "SOURCE_FILE",
]

ALLOWED_EXPIRY_STATUSES = {
    "STANDARD",
    "ADJUSTED_EXPIRY",
    "LEGACY_ORIGINAL_ONLY_UNVERIFIED",
}


def _parse_date(value, field_name, row_number):
    if not value:
        raise ValueError(
            f"Row {row_number}: missing {field_name}"
        )

    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(
            f"Row {row_number}: invalid {field_name}: {value}"
        ) from exc

    if parsed.isoformat() != value:
        raise ValueError(
            f"Row {row_number}: {field_name} must use YYYY-MM-DD"
        )

    return parsed.isoformat()


def _parse_close(value, row_number):
    try:
        parsed = Decimal(value)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(
            f"Row {row_number}: invalid CLOSE_PRICE: {value}"
        ) from exc

    if not parsed.is_finite() or parsed <= 0:
        raise ValueError(
            f"Row {row_number}: CLOSE_PRICE must be finite and positive"
        )

    return float(parsed)


def _parse_open_interest(value, row_number):
    try:
        parsed = Decimal(value)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(
            f"Row {row_number}: invalid OPEN_INT: {value}"
        ) from exc

    if not parsed.is_finite():
        raise ValueError(
            f"Row {row_number}: OPEN_INT must be finite"
        )

    if parsed < 0:
        raise ValueError(
            f"Row {row_number}: OPEN_INT cannot be negative"
        )

    if parsed != parsed.to_integral_value():
        raise ValueError(
            f"Row {row_number}: OPEN_INT must be an integer"
        )

    return int(parsed)


def load_fo_snapshot_csv(path, expected_trade_date=None):
    """Load and validate one normalized FUTSTK snapshot.

    The input CSV must have the exact 13-column normalized schema.

    Legacy rows may have blank INSTRUMENT_ID and ACTUAL_EXPIRY.
    Those values are returned as None and are never fabricated.

    Contracts are uniquely identified by:
        SYMBOL + ORIGINAL_EXPIRY

    Actual-expiry collisions are permitted because separate
    original contracts must remain separate.
    """

    path = Path(path)

    if not path.is_file():
        raise FileNotFoundError(
            f"FO snapshot not found: {path}"
        )

    expected_date = None

    if expected_trade_date is not None:
        expected_date = _parse_date(
            str(expected_trade_date),
            "expected_trade_date",
            0,
        )

    records = []
    contract_keys = set()
    instrument_ids = set()

    with path.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as handle:

        reader = csv.DictReader(handle)

        if reader.fieldnames != EXPECTED_COLUMNS:
            raise ValueError(
                "FO CSV schema mismatch. "
                f"Expected columns: {EXPECTED_COLUMNS}; "
                f"Received: {reader.fieldnames}"
            )

        for row_number, row in enumerate(reader, start=2):

            if None in row:
                raise ValueError(
                    f"Row {row_number}: unexpected extra CSV fields"
                )

            trade_date = _parse_date(
                row["TRADE_DATE"],
                "TRADE_DATE",
                row_number,
            )

            if expected_date and trade_date != expected_date:
                raise ValueError(
                    f"Row {row_number}: trade date {trade_date} "
                    f"does not match expected date {expected_date}"
                )

            if row["INSTRUMENT"] != "FUTSTK":
                raise ValueError(
                    f"Row {row_number}: expected FUTSTK, "
                    f"received {row['INSTRUMENT']}"
                )

            source_type = row["SOURCE_INSTRUMENT_TYPE"].strip()
            if not source_type:
                raise ValueError(
                    f"Row {row_number}: missing SOURCE_INSTRUMENT_TYPE"
                )

            symbol = row["SYMBOL"].strip()

            if (
                not symbol
                or symbol != symbol.upper()
                or symbol != row["SYMBOL"]
            ):
                raise ValueError(
                    f"Row {row_number}: invalid uppercase SYMBOL"
                )

            original_expiry = _parse_date(
                row["ORIGINAL_EXPIRY"],
                "ORIGINAL_EXPIRY",
                row_number,
            )

            actual_expiry_raw = row["ACTUAL_EXPIRY"].strip()

            actual_expiry = (
                _parse_date(
                    actual_expiry_raw,
                    "ACTUAL_EXPIRY",
                    row_number,
                )
                if actual_expiry_raw
                else None
            )

            instrument_id = row["INSTRUMENT_ID"].strip() or None

            expiry_status = row["EXPIRY_STATUS"].strip()

            if expiry_status not in ALLOWED_EXPIRY_STATUSES:
                raise ValueError(
                    f"Row {row_number}: unsupported EXPIRY_STATUS: "
                    f"{expiry_status}"
                )

            # Legacy records have no actual-expiry or instrument-ID
            # verification. Keep their unknown values blank.
            if expiry_status == "LEGACY_ORIGINAL_ONLY_UNVERIFIED":
                if actual_expiry is not None:
                    raise ValueError(
                        f"Row {row_number}: legacy unverified record "
                        "must not invent ACTUAL_EXPIRY"
                    )

                if instrument_id is not None:
                    raise ValueError(
                        f"Row {row_number}: legacy unverified record "
                        "must not invent INSTRUMENT_ID"
                    )

            elif actual_expiry is None:
                raise ValueError(
                    f"Row {row_number}: actual expiry is required "
                    f"for status {expiry_status}"
                )

            if expiry_status == "ADJUSTED_EXPIRY":
                if actual_expiry == original_expiry:
                    raise ValueError(
                        f"Row {row_number}: ADJUSTED_EXPIRY must have "
                        "different original and actual expiry"
                    )

            if expiry_status == "STANDARD":
                if actual_expiry != original_expiry:
                    raise ValueError(
                        f"Row {row_number}: STANDARD record must have "
                        "matching original and actual expiry"
                    )

            contract_key = (symbol, original_expiry)

            if contract_key in contract_keys:
                raise ValueError(
                    f"Row {row_number}: duplicate contract "
                    f"{contract_key}"
                )

            contract_keys.add(contract_key)

            if instrument_id is not None:
                if instrument_id in instrument_ids:
                    raise ValueError(
                        f"Row {row_number}: duplicate INSTRUMENT_ID "
                        f"{instrument_id}"
                    )

                instrument_ids.add(instrument_id)

            close_price = _parse_close(
                row["CLOSE_PRICE"],
                row_number,
            )

            open_interest = _parse_open_interest(
                row["OPEN_INT"],
                row_number,
            )

            expiry_source = row["EXPIRY_SOURCE"].strip()
            source_format = row["SOURCE_FORMAT"].strip()
            source_file = row["SOURCE_FILE"].strip()

            if not expiry_source:
                raise ValueError(
                    f"Row {row_number}: missing EXPIRY_SOURCE"
                )

            if not source_format or not source_file:
                raise ValueError(
                    f"Row {row_number}: missing source lineage metadata"
                )

            records.append({
                "trade_date": trade_date,
                "instrument": "FUTSTK",
                "source_instrument_type": source_type,
                "symbol": symbol,
                "instrument_id": instrument_id,
                "original_expiry": original_expiry,
                "actual_expiry": actual_expiry,
                "close": close_price,
                "oi": open_interest,
                "expiry_status": expiry_status,
                "expiry_source": expiry_source,
                "source_format": source_format,
                "source_file": source_file,
            })

    if not records:
        raise ValueError("FO snapshot contains no records")

    return records
