from __future__ import annotations

import pandas as pd
import pytest

from datalens.quality import display_score, score_quality


def make(rows: list[list[str | None]]) -> pd.DataFrame:
    return pd.DataFrame({f"c{i}": pd.array([row[i] for row in rows], dtype="string")
                         for i in range(len(rows[0]) if rows else 2)})


def test_approved_score_fixture_and_all_missing_override() -> None:
    result = score_quality(make([["001", "A"], ["002", None], ["002", None]]))
    assert (result.completeness_numerator, result.completeness_denominator) == (4, 6)
    assert (result.uniqueness_numerator, result.uniqueness_denominator) == (2, 3)
    assert result.score == 100 * (4 / 6 + 2 / 3) / 2
    empty_score = score_quality(make([[None, None], [None, None]]))
    assert empty_score.zero_completeness_override and empty_score.score == 0


def test_empty_dataset_metrics_unavailable() -> None:
    result = score_quality(make([]))
    assert result.status == "empty_dataset"
    assert result.score is None and result.completeness is None


def test_half_up_rounding_on_independent_expected_values() -> None:
    for missing_metric_cells, expected_c_num, expected_score, expected_display in (
        (5_332, 2_668, 66.675, "66.68"),
        (5_336, 2_664, 66.65, "66.65"),
    ):
        metric_cells = [None] * missing_metric_cells + ["x"] * (6_000 - missing_metric_cells)
        rows = [[f"id-{i}", *metric_cells[3*i:3*i+3]] for i in range(2_000)]
        data = pd.DataFrame({f"c{j}": pd.array([row[j] for row in rows], dtype="string")
                             for j in range(4)})
        result = score_quality(data)
        assert (result.completeness_numerator, result.completeness_denominator) == (expected_c_num, 8_000)
        assert (result.uniqueness_numerator, result.uniqueness_denominator) == (2_000, 2_000)
        assert result.score == pytest.approx(expected_score, rel=1e-12, abs=1e-12)
        assert display_score(result.score) == expected_display


def test_zero_column_frame_is_unavailable() -> None:
    result = score_quality(pd.DataFrame(index=range(2)))
    assert result.status == "empty_dataset"
    assert result.score is None and result.uniqueness is None
