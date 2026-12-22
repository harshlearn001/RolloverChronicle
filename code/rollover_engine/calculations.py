from datetime import date
from math import isfinite


def as_date(value):
    """Convert an ISO date string or date object to date."""
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def valid_number(value):
    """Check that a value is a finite numeric value."""
    if isinstance(value, bool):
        return False

    try:
        return value is not None and isfinite(float(value))
    except (TypeError, ValueError, OverflowError):
        return False


def _exception_applies(exceptions, symbol, trade_date, metric):
    """Check a supplied exception registry.

    Expected key:
        (trade_date_iso, symbol, metric)
    """
    if not exceptions:
        return False

    key = (as_date(trade_date).isoformat(), symbol, metric)
    return key in exceptions


def calculate_mom(
    current_spot,
    previous_spot,
    current_isin,
    previous_isin,
    current_symbol,
    previous_symbol,
):
    """Calculate month-on-month percentage change.

    ISIN is the primary identity.
    A symbol rename is accepted when ISIN matches.
    Different ISINs are rejected even when symbols match.
    """
    if current_isin and previous_isin:
        if current_isin != previous_isin:
            return {"status": "IDENTITY_MISMATCH", "value": None}

    elif current_isin != previous_isin:
        return {"status": "IDENTITY_UNVERIFIED", "value": None}

    elif current_symbol != previous_symbol:
        return {"status": "IDENTITY_MISMATCH", "value": None}

    if not valid_number(current_spot) or not valid_number(previous_spot):
        return {"status": "INVALID_SPOT", "value": None}

    current_spot = float(current_spot)
    previous_spot = float(previous_spot)

    if current_spot <= 0 or previous_spot <= 0:
        return {"status": "INVALID_SPOT", "value": None}

    value = ((current_spot - previous_spot) / previous_spot) * 100

    return {"status": "VALID", "value": value}


def eligible_contracts(records, trade_date):
    """Return contracts whose original expiry is on/after trade date.

    Original expiry determines contract ordering.
    Actual expiry is retained as metadata and is not used to
    collapse contracts that have different original expiries.
    """
    trade_date = as_date(trade_date)

    selected = [
        record for record in records
        if as_date(record["original_expiry"]) >= trade_date
    ]

    return sorted(
        selected,
        key=lambda row: as_date(row["original_expiry"])
    )


def calculate_basis(records, trade_date, spot):
    """Calculate nearest eligible futures price minus spot."""
    if not valid_number(spot) or float(spot) <= 0:
        return {"status": "INVALID_SPOT", "value": None}

    contracts = eligible_contracts(records, trade_date)

    if not contracts:
        return {"status": "NO_ELIGIBLE_CONTRACT", "value": None}

    future_close = contracts[0].get("close")

    if not valid_number(future_close) or float(future_close) <= 0:
        return {"status": "INVALID_FUTURE_CLOSE", "value": None}

    return {
        "status": "VALID",
        "value": float(future_close) - float(spot),
        "selected_expiry": str(contracts[0]["original_expiry"]),
    }


def calculate_rollover(
    records,
    symbol,
    trade_date,
    exceptions=None,
):
    """Calculate three-expiry rollover percentage.

    Formula:
        (Next OI + Far OI) / (Current OI + Next OI + Far OI) * 100

    Corporate-action exclusions are supplied externally.
    """
    if _exception_applies(
        exceptions, symbol, trade_date, "ROLLOVER"
    ):
        return {
            "status": "CORPORATE_ACTION_EXCLUDED",
            "value": None,
        }

    symbol_records = [
        row for row in records
        if row["symbol"] == symbol
    ]

    contracts = eligible_contracts(symbol_records, trade_date)

    if len(contracts) < 3:
        return {"status": "INSUFFICIENT_EXPIRIES", "value": None}

    oi_values = [
        row.get("oi") for row in contracts[:3]
    ]

    if any(not valid_number(value) for value in oi_values):
        return {"status": "INVALID_OI", "value": None}

    oi_values = [float(value) for value in oi_values]

    if any(value < 0 for value in oi_values):
        return {"status": "INVALID_OI", "value": None}

    total_oi = sum(oi_values)

    if total_oi <= 0:
        return {"status": "ZERO_TOTAL_OI", "value": None}

    value = ((oi_values[1] + oi_values[2]) / total_oi) * 100

    return {"status": "VALID", "value": value}


def calculate_rollover_cost(
    records,
    symbol,
    trade_date,
    exceptions=None,
):
    """Calculate near-to-next expiry futures price difference.

    Formula:
        (Next Close - Current Close) / Current Close * 100
    """
    if _exception_applies(
        exceptions, symbol, trade_date, "ROLLOVER_COST"
    ):
        return {
            "status": "CORPORATE_ACTION_EXCLUDED",
            "value": None,
        }

    symbol_records = [
        row for row in records
        if row["symbol"] == symbol
    ]

    contracts = eligible_contracts(symbol_records, trade_date)

    if len(contracts) < 2:
        return {"status": "MISSING_NEXT_EXPIRY", "value": None}

    current_close = contracts[0].get("close")
    next_close = contracts[1].get("close")

    if not valid_number(current_close) or float(current_close) <= 0:
        return {"status": "INVALID_CURRENT_CLOSE", "value": None}

    if not valid_number(next_close) or float(next_close) <= 0:
        return {"status": "INVALID_NEXT_CLOSE", "value": None}

    value = (
        (float(next_close) - float(current_close))
        / float(current_close)
    ) * 100

    return {"status": "VALID", "value": value}


def calculate_six_month_average(observations):
    """Require six valid observations for the official average.

    A partial average is returned only as a diagnostic value.
    """
    valid = [
        float(value)
        for value in observations
        if valid_number(value)
    ]

    available_average = (
        sum(valid) / len(valid) if valid else None
    )

    strict_average = None

    if len(observations) == 6 and len(valid) == 6:
        strict_average = sum(valid) / 6

    return {
        "average_6m": strict_average,
        "available_average": available_average,
        "valid_month_count": len(valid),
        "status": (
            "VALID_6M"
            if strict_average is not None
            else "INCOMPLETE_HISTORY"
        ),
    }


def calculate_diff(current_rollover, average_result):
    """Calculate current rollover minus strict six-month average."""
    if not valid_number(current_rollover):
        return None

    if average_result.get("status") != "VALID_6M":
        return None

    if average_result.get("valid_month_count") != 6:
        return None

    average = average_result.get("average_6m")

    if not valid_number(average):
        return None

    return float(current_rollover) - float(average)


def rank_diffs(diff_by_symbol):
    """Rank DIFF descending, using minimum rank for ties."""
    valid_items = [
        (symbol, float(value))
        for symbol, value in diff_by_symbol.items()
        if valid_number(value)
    ]

    valid_items.sort(
        key=lambda item: item[1],
        reverse=True
    )

    ranks = {}
    previous_value = None
    previous_rank = None

    for position, (symbol, value) in enumerate(valid_items, start=1):
        if previous_value is None or value != previous_value:
            previous_rank = position

        ranks[symbol] = previous_rank
        previous_value = value

    return ranks


def values_consistent(left, right, tolerance=0.01):
    """Compare numeric outputs while enforcing null parity."""
    if left is None or right is None:
        return left is None and right is None

    if not valid_number(left) or not valid_number(right):
        return False

    return abs(float(left) - float(right)) <= tolerance


def validate_universe(expected_symbols, output_symbols):
    """Require an exact, unique output symbol universe."""
    expected = list(expected_symbols)
    actual = list(output_symbols)

    return (
        len(actual) == len(set(actual))
        and set(actual) == set(expected)
        and len(actual) == len(expected)
    )
