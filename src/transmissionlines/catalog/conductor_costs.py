"""Match supplemental conductor costs to catalog identities."""

from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import pandas as pd

from transmissionlines.catalog.constants import CONDUCTOR_COST_FIELDS


def _size(value: Any) -> Decimal | None:
    if value is None or pd.isna(value):
        return None
    try:
        result = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    return result if result.is_finite() else None


def match_conductor_costs(path: Path, *, conductors: pd.DataFrame) -> list[dict[str, Any]]:
    """Match cost rows to unique catalog conductors.

    Parameters
    ----------
    path : Path
        CSV containing family, code, and the three cost columns.
    conductors : pandas.DataFrame
        Complete conductor table, before any browsing filters.

    Returns
    -------
    list of dict
        Each input row with its parsed identity, match status and record ID.

    Raises
    ------
    ValueError
        If an input identity or cost is invalid.
    """
    costs = pd.read_csv(path, dtype={"family": str, "code": str})
    for column in CONDUCTOR_COST_FIELDS:
        costs[column] = pd.to_numeric(costs[column], errors="raise")
        if costs[column].isna().any() or not costs[column].map(
            lambda value: _size(value) is not None and value >= 0
        ).all():
            raise ValueError(f"invalid cost in {column}")

    index: dict[tuple[str, str, Decimal], list[str]] = defaultdict(list)
    for row in conductors.itertuples(index=False):
        size = _size(row.size)
        if size is not None and isinstance(row.family, str) and isinstance(row.codeword, str):
            index[(row.family.strip().casefold(), row.codeword.strip().casefold(), size)].append(
                row.record_id
            )

    parsed = []
    for row in costs.to_dict("records"):
        family, code = row["family"], row["code"]
        if not isinstance(family, str) or not isinstance(code, str):
            raise ValueError("cost rows require family and code")
        size_text, separator, codeword = code.partition("_")
        size = _size(size_text)
        if not family.strip() or not separator or not codeword.strip() or size is None:
            raise ValueError(f"invalid conductor cost identity: {family!r}, {code!r}")
        key = (family.strip().casefold(), codeword.strip().casefold(), size)
        parsed.append((row, key, codeword.strip()))

    counts = Counter(key for _, key, _ in parsed)
    result = []
    for row, key, codeword in parsed:
        candidates = index.get(key, [])
        status = "unmatched" if not candidates else (
            "matched" if len(candidates) == 1 and counts[key] == 1 else "ambiguous"
        )
        result.append({
            **row, "codeword": codeword, "status": status,
            "record_id": candidates[0] if status == "matched" else None,
        })
    return result
