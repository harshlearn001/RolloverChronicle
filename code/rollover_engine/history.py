from .calculations import (
    as_date,
    calculate_rollover,
    calculate_rollover_cost,
    calculate_six_month_average,
)


SUPPORTED_METRICS = {
    "ROLLOVER",
    "ROLLOVER_COST",
}


def calculate_historical_metric(
    symbol,
    monthly_snapshots,
    history_dates,
    metric,
    exceptions=None,
):
    """Calculate a six-month historical metric for one symbol.

    monthly_snapshots:
        Dictionary keyed by ISO trade date.
        Each value is a list of normalized futures records.

    history_dates:
        Six configured historical trade dates in chronological order.

    metric:
        ROLLOVER or ROLLOVER_COST.

    Exceptions are passed from the external registry.
    """

    if metric not in SUPPORTED_METRICS:
        raise ValueError(f"Unsupported historical metric: {metric}")

    if not isinstance(monthly_snapshots, dict):
        raise TypeError("monthly_snapshots must be a dictionary")

    if len(history_dates) != 6:
        raise ValueError(
            "Exactly six historical dates are required"
        )

    normalized_dates = [
        as_date(value).isoformat()
        for value in history_dates
    ]

    if len(set(normalized_dates)) != 6:
        raise ValueError("Duplicate historical dates are not allowed")

    if normalized_dates != sorted(normalized_dates):
        raise ValueError(
            "Historical dates must be in chronological order"
        )

    normalized_snapshots = {}

    for snapshot_date, records in monthly_snapshots.items():
        key = as_date(snapshot_date).isoformat()

        if key in normalized_snapshots:
            raise ValueError(
                f"Duplicate snapshot date: {key}"
            )

        normalized_snapshots[key] = records

    monthly_results = []
    observations = []

    for trade_date in normalized_dates:

        if trade_date not in normalized_snapshots:
            result = {
                "trade_date": trade_date,
                "status": "MISSING_SNAPSHOT",
                "value": None,
            }

        else:
            records = normalized_snapshots[trade_date]

            # Distinguish a missing symbol from a symbol that exists
            # but does not have enough eligible contracts.
            symbol_present = any(
                row.get("symbol") == symbol
                for row in records
            )

            if not symbol_present:
                result = {
                    "trade_date": trade_date,
                    "status": "NOT_IN_SNAPSHOT",
                    "value": None,
                }

            else:
                if metric == "ROLLOVER":
                    calculated = calculate_rollover(
                        records,
                        symbol,
                        trade_date,
                        exceptions=exceptions,
                    )
                else:
                    calculated = calculate_rollover_cost(
                        records,
                        symbol,
                        trade_date,
                        exceptions=exceptions,
                    )

                result = {
                    "trade_date": trade_date,
                    "status": calculated["status"],
                    "value": calculated["value"],
                }

        monthly_results.append(result)
        observations.append(result["value"])

    average_result = calculate_six_month_average(observations)

    return {
        "symbol": symbol,
        "metric": metric,
        "monthly_results": monthly_results,
        "average": average_result,
    }
