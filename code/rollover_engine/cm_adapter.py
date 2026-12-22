import csv
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path


EXPECTED_CM_COLUMNS = [
    "TradDt",
    "BizDt",
    "Sgmt",
    "Src",
    "FinInstrmTp",
    "FinInstrmId",
    "ISIN",
    "TckrSymb",
    "SctySrs",
    "XpryDt",
    "FininstrmActlXpryDt",
    "StrkPric",
    "OptnTp",
    "FinInstrmNm",
    "OpnPric",
    "HghPric",
    "LwPric",
    "ClsPric",
    "LastPric",
    "PrvsClsgPric",
    "UndrlygPric",
    "SttlmPric",
    "OpnIntrst",
    "ChngInOpnIntrst",
    "TtlTradgVol",
    "TtlTrfVal",
    "TtlNbOfTxsExctd",
    "SsnId",
    "NewBrdLotQty",
    "Rmks",
    "Rsvd1",
    "Rsvd2",
    "Rsvd3",
    "Rsvd4",
]


def _parse_iso_date(value, field_name, row_number):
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


def _parse_positive_price(value, field_name, row_number):
    try:
        parsed = Decimal(value)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(
            f"Row {row_number}: invalid {field_name}: {value}"
        ) from exc

    if not parsed.is_finite() or parsed <= 0:
        raise ValueError(
            f"Row {row_number}: {field_name} "
            "must be finite and positive"
        )

    return float(parsed)


def load_cm_snapshot_csv(path, expected_trade_date=None):
    """Load one cleaned NSE UDiFF cash equity snapshot.

    Expected input:
        Exact 34-column NSE CM UDiFF schema.
        FinInstrmTp = STK
        SctySrs = EQ

    Identity:
        ISIN is the primary identity.
        Symbol is retained as a secondary identifier.

    Returns normalized records suitable for the M_O_M engine.
    """

    path = Path(path)

    if not path.is_file():
        raise FileNotFoundError(
            f"CM snapshot not found: {path}"
        )

    expected_date = None

    if expected_trade_date is not None:
        expected_date = _parse_iso_date(
            str(expected_trade_date),
            "expected_trade_date",
            0,
        )

    records = []
    seen_isins = set()
    seen_symbols = set()
    seen_instrument_ids = set()

    with path.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as handle:

        reader = csv.DictReader(handle)

        if reader.fieldnames != EXPECTED_CM_COLUMNS:
            raise ValueError(
                "CM CSV schema mismatch. "
                f"Expected {len(EXPECTED_CM_COLUMNS)} columns; "
                f"received {len(reader.fieldnames or [])}."
            )

        for row_number, row in enumerate(reader, start=2):

            if None in row:
                raise ValueError(
                    f"Row {row_number}: unexpected extra CSV fields"
                )

            trade_date = _parse_iso_date(
                row["TradDt"],
                "TradDt",
                row_number,
            )

            if expected_date and trade_date != expected_date:
                raise ValueError(
                    f"Row {row_number}: trade date {trade_date} "
                    f"does not match expected {expected_date}"
                )

            if row["FinInstrmTp"] != "STK":
                raise ValueError(
                    f"Row {row_number}: expected STK, "
                    f"received {row['FinInstrmTp']}"
                )

            if row["SctySrs"] != "EQ":
                raise ValueError(
                    f"Row {row_number}: expected EQ series, "
                    f"received {row['SctySrs']}"
                )

            isin = row["ISIN"].strip()

            if (
                not isin
                or isin != isin.upper()
                or isin != row["ISIN"]
            ):
                raise ValueError(
                    f"Row {row_number}: invalid ISIN"
                )

            symbol = row["TckrSymb"].strip()

            if (
                not symbol
                or symbol != symbol.upper()
                or symbol != row["TckrSymb"]
            ):
                raise ValueError(
                    f"Row {row_number}: invalid uppercase TckrSymb"
                )

            instrument_id = row["FinInstrmId"].strip()

            if not instrument_id:
                raise ValueError(
                    f"Row {row_number}: missing FinInstrmId"
                )

            if isin in seen_isins:
                raise ValueError(
                    f"Row {row_number}: duplicate ISIN {isin}"
                )

            if symbol in seen_symbols:
                raise ValueError(
                    f"Row {row_number}: duplicate symbol {symbol}"
                )

            if instrument_id in seen_instrument_ids:
                raise ValueError(
                    f"Row {row_number}: duplicate FinInstrmId "
                    f"{instrument_id}"
                )

            close_price = _parse_positive_price(
                row["ClsPric"],
                "ClsPric",
                row_number,
            )

            previous_close = _parse_positive_price(
                row["PrvsClsgPric"],
                "PrvsClsgPric",
                row_number,
            )

            seen_isins.add(isin)
            seen_symbols.add(symbol)
            seen_instrument_ids.add(instrument_id)

            records.append({
                "trade_date": trade_date,
                "isin": isin,
                "symbol": symbol,
                "instrument_id": instrument_id,
                "close": close_price,
                "previous_close": previous_close,
                "instrument_type": row["FinInstrmTp"],
                "series": row["SctySrs"],
            })

    if not records:
        raise ValueError("CM snapshot contains no equity records")

    return records
