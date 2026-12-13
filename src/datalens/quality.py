"""Pure completeness and uniqueness score calculations."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

import pandas as pd

from datalens.profiling import _validate_frame


@dataclass(frozen=True)
class QualityScore:
    completeness_numerator: int | None
    completeness_denominator: int | None
    uniqueness_numerator: int | None
    uniqueness_denominator: int | None
    completeness: float | None
    uniqueness: float | None
    completeness_weight: float
    uniqueness_weight: float
    zero_completeness_override: bool
    score: float | None
    status: str


def score_quality(frame: pd.DataFrame) -> QualityScore:
    """Calculate approved dimensions, retaining integer fractions."""
    _validate_frame(frame)
    rows, columns = frame.shape
    if rows == 0 or columns == 0:
        return QualityScore(None, None, None, None, None, None, .5, .5, False, None, "empty_dataset")
    cells = rows * columns
    missing = int(frame.isna().to_numpy().sum())
    c_num, c_den = cells - missing, cells
    distinct = int(frame.drop_duplicates().shape[0])
    u_num, u_den = distinct, rows
    completeness, uniqueness = c_num / c_den, u_num / u_den
    override = c_num == 0
    score = 0.0 if override else 100.0 * (completeness + uniqueness) / 2.0
    return QualityScore(c_num, c_den, u_num, u_den, completeness, uniqueness, .5, .5,
                        override, score, "ok")


def display_score(score: float | None) -> str | None:
    """Format a score to two decimal places using the approved rounding rule."""
    if score is None:
        return None
    return str(Decimal(str(score)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
