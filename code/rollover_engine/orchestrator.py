from .calculations import (
    calculate_mom,
    calculate_basis,
    calculate_rollover,
    calculate_rollover_cost,
    calculate_diff,
    rank_diffs,
    eligible_contracts,
    validate_universe,
)

from .history import calculate_historical_metric


REPORT_FIXED_COLUMNS = [
    "SYMBOL",
    "SPOT",
    "M_O_M",
    "FUTURE_PRICE",
    "BASIS",
]


def _rounded(value, decimals):
    if value is None:
        return None
    return round(float(value), decimals)


def _validate_report_labels(labels):
    required = [
        "current_rollover",
        "average_rollover",
        "current_rollover_cost",
        "average_rollover_cost",
        "previous_rollover",
        "previous_rollover_cost",
    ]

    if not isinstance(labels, dict):
        raise ValueError("final_column_labels must be an object")

    for key in required:
        value = labels.get(key)

        if not isinstance(value, str) or not value.strip():
            raise ValueError(
                f"Missing report column label: {key}"
            )

    dynamic = [labels[key] for key in required]

    if len(dynamic) != len(set(dynamic)):
        raise ValueError("Duplicate dynamic report column labels")

    if set(dynamic).intersection(REPORT_FIXED_COLUMNS + ["RANK", "DIFF"]):
        raise ValueError(
            "Dynamic report label conflicts with a fixed column"
        )


def _calculate_previous_metric(
    records,
    symbol,
    trade_date,
    metric,
    exceptions,
):
    symbol_records = [
        row for row in records
        if row["symbol"] == symbol
    ]

    if not symbol_records:
        return {
            "status": "NOT_IN_SNAPSHOT",
            "value": None,
        }

    if metric == "ROLLOVER":
        return calculate_rollover(
            records,
            symbol,
            trade_date,
            exceptions=exceptions,
        )

    return calculate_rollover_cost(
        records,
        symbol,
        trade_date,
        exceptions=exceptions,
    )


def build_report_in_memory(batch_result, exceptions=None):
    """Coordinate the validated calculation modules.

    This function:
      - Uses the current FO universe.
      - Calculates spot, M_O_M, futures price and basis.
      - Calculates current rollover and rollover cost.
      - Calculates six-month historical averages.
      - Calculates previous-month rollover and cost.
      - Calculates DIFF and rank.
      - Returns report records and per-symbol diagnostics.

    It does not write files or change input data.
    """

    if not isinstance(batch_result, dict):
        raise TypeError("batch_result must be a dictionary")

    batch = batch_result.get("batch")
    rules = batch_result.get("rules")
    inputs = batch_result.get("inputs")

    if not all(isinstance(x, dict) for x in [batch, rules, inputs]):
        raise ValueError("Incomplete batch_result")

    report_date = batch["report_trade_date"]
    previous_date = batch["previous_expiry_trade_date"]

    current_cm = inputs["current_cm"]
    previous_cm = inputs["previous_cm"]
    current_fo = inputs["current_fo"]
    historical_fo = inputs["historical_fo"]
    previous_month_fo = inputs["previous_month_fo"]

    history_dates = list(historical_fo.keys())

    required_history = rules.get("required_history_months")

    if len(history_dates) != required_history:
        raise ValueError(
            "Loaded historical snapshot count does not match rules"
        )

    decimals = rules.get("rounding_decimals")

    if (
        not isinstance(decimals, int)
        or isinstance(decimals, bool)
        or decimals < 0
        or decimals > 8
    ):
        raise ValueError("Invalid rounding_decimals")

    labels = batch_result.get("final_column_labels")

    if labels is None:
        labels = batch_result.get("config", {}).get(
            "final_column_labels"
        )

    # Some callers may attach labels to the batch object.
    if labels is None:
        labels = batch.get("final_column_labels")

    _validate_report_labels(labels)

    current_cm_by_symbol = {
        row["symbol"]: row for row in current_cm
    }

    previous_cm_by_isin = {
        row["isin"]: row for row in previous_cm
    }

    current_fo_by_symbol = {}

    for record in current_fo:
        current_fo_by_symbol.setdefault(
            record["symbol"], []
        ).append(record)

    universe = sorted(current_fo_by_symbol)

    if not universe:
        raise ValueError("Current FO universe is empty")

    for symbol in universe:
        if symbol not in current_cm_by_symbol:
            raise ValueError(
                f"Current FO symbol missing from current CM: {symbol}"
            )

    symbol_rows = {}
    diagnostics = {}
    raw_diffs = {}

    for symbol in universe:

        current_cash = current_cm_by_symbol[symbol]
        previous_cash = previous_cm_by_isin.get(
            current_cash["isin"]
        )

        spot = current_cash["close"]

        if previous_cash is None:
            mom = {
                "status": "IDENTITY_UNVERIFIED",
                "value": None,
            }
        else:
            mom = calculate_mom(
                spot,
                previous_cash["close"],
                current_cash["isin"],
                previous_cash["isin"],
                current_cash["symbol"],
                previous_cash["symbol"],
            )

        current_records = current_fo_by_symbol[symbol]

        basis = calculate_basis(
            current_records,
            report_date,
            spot,
        )

        future_price = None

        if basis["status"] == "VALID":
            selected_expiry = basis["selected_expiry"]

            selected_contract = next(
                (
                    row for row in eligible_contracts(
                        current_records,
                        report_date,
                    )
                    if row["original_expiry"] == selected_expiry
                ),
                None,
            )

            if selected_contract is None:
                raise ValueError(
                    f"Basis contract could not be found for {symbol}"
                )

            future_price = selected_contract["close"]

        current_rollover = calculate_rollover(
            current_records,
            symbol,
            report_date,
            exceptions=exceptions,
        )

        current_cost = calculate_rollover_cost(
            current_records,
            symbol,
            report_date,
            exceptions=exceptions,
        )

        history_rollover = calculate_historical_metric(
            symbol,
            historical_fo,
            history_dates,
            "ROLLOVER",
            exceptions=exceptions,
        )

        history_cost = calculate_historical_metric(
            symbol,
            historical_fo,
            history_dates,
            "ROLLOVER_COST",
            exceptions=exceptions,
        )

        average_rollover = history_rollover["average"]
        average_cost = history_cost["average"]

        previous_rollover = _calculate_previous_metric(
            previous_month_fo,
            symbol,
            previous_date,
            "ROLLOVER",
            exceptions,
        )

        previous_cost = _calculate_previous_metric(
            previous_month_fo,
            symbol,
            previous_date,
            "ROLLOVER_COST",
            exceptions,
        )

        diff = calculate_diff(
            current_rollover["value"],
            average_rollover,
        )

        if diff is not None:
            raw_diffs[symbol] = diff

        symbol_rows[symbol] = {
            "spot": spot,
            "mom": mom["value"],
            "future_price": future_price,
            "basis": basis["value"],
            "current_rollover": current_rollover["value"],
            "average_rollover": average_rollover["average_6m"],
            "current_cost": current_cost["value"],
            "average_cost": average_cost["average_6m"],
            "diff": diff,
            "previous_rollover": previous_rollover["value"],
            "previous_cost": previous_cost["value"],
        }

        diagnostics[symbol] = {
            "mom_status": mom["status"],
            "basis_status": basis["status"],
            "current_rollover_status": current_rollover["status"],
            "current_cost_status": current_cost["status"],
            "historical_rollover_statuses": [
                item["status"]
                for item in history_rollover["monthly_results"]
            ],
            "average_rollover_status": average_rollover["status"],
            "historical_cost_statuses": [
                item["status"]
                for item in history_cost["monthly_results"]
            ],
            "average_cost_status": average_cost["status"],
            "previous_rollover_status": previous_rollover["status"],
            "previous_cost_status": previous_cost["status"],
        }

    ranks = rank_diffs(raw_diffs)

    # Preserve calculation precision for independent report validation.
    # These values are diagnostics only; they are not report columns.
    for symbol in universe:
        diagnostics[symbol]["raw_diff"] = raw_diffs.get(symbol)
        diagnostics[symbol]["rank"] = ranks.get(symbol)

    report_columns = (
        REPORT_FIXED_COLUMNS
        + [
            labels["current_rollover"],
            labels["average_rollover"],
            labels["current_rollover_cost"],
            labels["average_rollover_cost"],
            "RANK",
            "DIFF",
            labels["previous_rollover"],
            labels["previous_rollover_cost"],
        ]
    )

    rows = []

    for symbol in universe:
        values = symbol_rows[symbol]

        row = {
            "SYMBOL": symbol,
            "SPOT": _rounded(values["spot"], decimals),
            "M_O_M": _rounded(values["mom"], decimals),
            "FUTURE_PRICE": _rounded(
                values["future_price"], decimals
            ),
            "BASIS": _rounded(values["basis"], decimals),
            labels["current_rollover"]: _rounded(
                values["current_rollover"], decimals
            ),
            labels["average_rollover"]: _rounded(
                values["average_rollover"], decimals
            ),
            labels["current_rollover_cost"]: _rounded(
                values["current_cost"], decimals
            ),
            labels["average_rollover_cost"]: _rounded(
                values["average_cost"], decimals
            ),
            "RANK": ranks.get(symbol),
            "DIFF": _rounded(values["diff"], decimals),
            labels["previous_rollover"]: _rounded(
                values["previous_rollover"], decimals
            ),
            labels["previous_rollover_cost"]: _rounded(
                values["previous_cost"], decimals
            ),
        }

        rows.append(row)

    output_symbols = [row["SYMBOL"] for row in rows]

    if not validate_universe(universe, output_symbols):
        raise ValueError(
            "Final report universe does not match current FO universe"
        )

    if any(list(row.keys()) != report_columns for row in rows):
        raise ValueError("Final report column order validation failed")

    summary = {
        "batch_id": batch.get("batch_id"),
        "report_date": report_date,
        "previous_date": previous_date,
        "symbol_count": len(universe),
        "report_row_count": len(rows),
        "ranked_symbol_count": len(ranks),
        "valid_current_rollover_count": sum(
            d["current_rollover_status"] == "VALID"
            for d in diagnostics.values()
        ),
        "valid_average_rollover_count": sum(
            d["average_rollover_status"] == "VALID_6M"
            for d in diagnostics.values()
        ),
        "valid_current_cost_count": sum(
            d["current_cost_status"] == "VALID"
            for d in diagnostics.values()
        ),
        "valid_average_cost_count": sum(
            d["average_cost_status"] == "VALID_6M"
            for d in diagnostics.values()
        ),
        "status": "CALCULATED_IN_MEMORY",
        "files_written": 0,
    }

    return {
        "columns": report_columns,
        "rows": rows,
        "diagnostics": diagnostics,
        "summary": summary,
    }
