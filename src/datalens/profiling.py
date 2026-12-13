"""Pure profiling and explicitly selected numeric summaries."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal

import pandas as pd

_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z", re.ASCII)


@dataclass(frozen=True)
class ColumnProfile:
    position: int
    name: str
    missing_count: int
    nonmissing_count: int
    distinct_count: int
    top_values: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class DatasetProfile:
    row_count: int
    column_count: int
    cell_count: int
    missing_count: int
    missing_fraction: float | None
    distinct_row_count: int
    duplicate_count: int
    columns: tuple[ColumnProfile, ...]


@dataclass(frozen=True)
class Statistic:
    value: float | None
    status: str


@dataclass(frozen=True)
class NumericProfile:
    valid_count: int
    invalid_count: int
    missing_count: int
    invalid_reasons: tuple[tuple[str, int], ...]
    statistics: tuple[tuple[str, Statistic], ...]


def _validate_frame(frame: pd.DataFrame) -> None:
    if not isinstance(frame, pd.DataFrame):
        raise TypeError("frame must be a pandas DataFrame")
    if any(not isinstance(dtype, pd.StringDtype) for dtype in frame.dtypes):
        raise TypeError("frame columns must use pandas nullable string dtype")


def profile_frame(frame: pd.DataFrame) -> DatasetProfile:
    """Return ordered, bounded profile metrics without changing ``frame``."""
    _validate_frame(frame)
    rows, columns = frame.shape
    missing = int(frame.isna().to_numpy().sum())
    if rows and columns:
        distinct_rows = int(frame.drop_duplicates().shape[0])
    else:
        distinct_rows = rows
    column_profiles: list[ColumnProfile] = []
    for position in range(columns):
        series = frame.iloc[:, position]
        values = [value for value in series.tolist() if not pd.isna(value)]
        counts: dict[str, int] = {}
        first: dict[str, int] = {}
        for index, value in enumerate(series.tolist()):
            if pd.isna(value):
                continue
            counts[value] = counts.get(value, 0) + 1
            first.setdefault(value, index)
        ranked = sorted(counts, key=lambda value: (-counts[value], first[value]))[:10]
        column_profiles.append(ColumnProfile(
            position, str(frame.columns[position]), int(series.isna().sum()), len(values),
            len(counts), tuple((value, counts[value]) for value in ranked),
        ))
    cells = rows * columns
    return DatasetProfile(rows, columns, cells, missing, missing / cells if cells else None,
                          distinct_rows, rows - distinct_rows, tuple(column_profiles))


def _stat(value: float | None, status: str = "ok") -> Statistic:
    return Statistic(value, status)


def profile_numeric_column(frame: pd.DataFrame, column_position: int) -> NumericProfile:
    """Analyze one explicitly selected stored string column by position."""
    _validate_frame(frame)
    if isinstance(column_position, bool) or not isinstance(column_position, int) or not 0 <= column_position < frame.shape[1]:
        raise ValueError("column position is outside the frame")
    valid: list[float] = []
    reasons: Counter[str] = Counter()
    missing = 0
    for raw in frame.iloc[:, column_position].tolist():
        if pd.isna(raw):
            missing += 1
            continue
        if _NUMBER.fullmatch(raw) is None:
            reasons["invalid_format"] += 1
            continue
        try:
            number = float(raw)
        except (ValueError, OverflowError):
            number = math.inf
        if not math.isfinite(number):
            reasons["out_of_range"] += 1
        elif number == 0.0 and Decimal(raw) != 0:
            reasons["underflow"] += 1
        else:
            valid.append(number)

    n = len(valid)
    if n == 0:
        stats = {name: _stat(None, "no_valid_values") for name in ("min", "max", "mean", "median", "std", "q1", "q3")}
    else:
        ordered = sorted(valid)
        stats: dict[str, Statistic] = {"min": _stat(ordered[0]), "max": _stat(ordered[-1])}
        try:
            mean = math.fsum(valid) / n
            stats["mean"] = _stat(mean) if math.isfinite(mean) else _stat(None, "numeric_overflow")
        except OverflowError:
            mean = None
            stats["mean"] = _stat(None, "numeric_overflow")
        for name, q in (("median", .5), ("q1", .25), ("q3", .75)):
            rank = (n - 1) * q
            lo, hi = math.floor(rank), math.ceil(rank)
            try:
                value = ordered[lo] + (rank - lo) * (ordered[hi] - ordered[lo])
                stats[name] = _stat(value) if math.isfinite(value) else _stat(None, "numeric_overflow")
            except OverflowError:
                stats[name] = _stat(None, "numeric_overflow")
        if n == 1:
            stats["std"] = _stat(None, "insufficient_values")
        elif mean is None:
            stats["std"] = _stat(None, "numeric_overflow")
        else:
            try:
                variance = math.fsum((x - mean) ** 2 for x in valid) / (n - 1)
                std = math.sqrt(variance)
                stats["std"] = _stat(std) if math.isfinite(std) else _stat(None, "numeric_overflow")
            except (OverflowError, ValueError):
                stats["std"] = _stat(None, "numeric_overflow")
    return NumericProfile(n, sum(reasons.values()), missing, tuple(sorted(reasons.items())), tuple(stats.items()))
