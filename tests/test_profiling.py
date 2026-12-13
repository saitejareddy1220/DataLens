from __future__ import annotations

import pandas as pd
import pytest

from datalens.profiling import profile_frame, profile_numeric_column


def frame(rows: list[list[str | None]], columns: list[str] | None = None) -> pd.DataFrame:
    return pd.DataFrame({name: pd.array([row[i] for row in rows], dtype="string")
                         for i, name in enumerate(columns or [f"c{i}" for i in range(len(rows[0]))])})


def test_profile_exact_counts_missing_duplicates_and_ties() -> None:
    data = frame([["001", "A"], ["002", None], ["002", None]])
    before = data.copy(deep=True)
    result = profile_frame(data)
    assert (result.row_count, result.column_count, result.cell_count) == (3, 2, 6)
    assert (result.missing_count, result.distinct_row_count, result.duplicate_count) == (2, 2, 1)
    assert result.columns[0].distinct_count == 2
    assert result.columns[1].top_values == (("A", 1),)
    pd.testing.assert_frame_equal(data, before)


def test_top_values_are_bounded_and_ties_follow_first_occurrence() -> None:
    data = frame([[str(i % 12)] for i in range(24)])
    result = profile_frame(data).columns[0]
    assert len(result.top_values) == 10
    assert [value for value, _ in result.top_values] == [str(i) for i in range(10)]


def test_numeric_grammar_stats_and_source_preservation() -> None:
    data = frame([[value] for value in ["1", "2", "3", None, "001", "NA", " 2"]])
    before = data.copy(deep=True)
    result = profile_numeric_column(data, 0)
    assert (result.valid_count, result.invalid_count, result.missing_count) == (4, 2, 1)
    assert dict(result.invalid_reasons) == {"invalid_format": 2}
    stats = dict(result.statistics)
    assert stats["min"].value == 1 and stats["max"].value == 3
    assert stats["mean"].value == 1.75
    assert stats["median"].value == 1.5
    pd.testing.assert_frame_equal(data, before)


def test_numeric_boundary_reasons_and_individual_overflow_statuses() -> None:
    data = frame([[x] for x in ["1e309", "1e-9999", "0e-9999", "1e308", "1e308"]])
    result = profile_numeric_column(data, 0)
    assert (result.valid_count, result.invalid_count) == (3, 2)
    assert dict(result.invalid_reasons) == {"out_of_range": 1, "underflow": 1}
    stats = dict(result.statistics)
    assert stats["min"].value == 0.0
    assert stats["mean"].status == "numeric_overflow"
    assert stats["std"].status == "numeric_overflow"
    assert stats["median"].value == 1e308


def test_numeric_mixed_sign_overflow_and_quartiles() -> None:
    result = profile_numeric_column(frame([[x] for x in ["-1e308", "1e308"]]), 0)
    stats = dict(result.statistics)
    assert stats["mean"].value == 0.0
    for name in ("median", "q1", "q3", "std"):
        assert stats[name].status == "numeric_overflow"
    ordinary = dict(profile_numeric_column(frame([[x] for x in ["1", "2", "3", None]]), 0).statistics)
    assert (ordinary["q1"].value, ordinary["q3"].value) == (1.5, 2.5)


def test_true_zero_underflow_looking_decimal_is_valid() -> None:
    result = profile_numeric_column(frame([["0e-9999"], ["1e-9999"]]), 0)
    assert (result.valid_count, result.invalid_count) == (1, 1)
    assert dict(result.invalid_reasons) == {"underflow": 1}
    assert dict(result.statistics)["min"].value == 0.0


def test_even_sample_quantile_interpolation() -> None:
    stats = dict(profile_numeric_column(frame([[x] for x in ["1", "2", "3", "4"]]), 0).statistics)
    assert (stats["median"].value, stats["q1"].value, stats["q3"].value) == (2.5, 1.75, 3.25)


def test_constant_multirow_numeric_column_has_zero_standard_deviation() -> None:
    result = profile_numeric_column(frame([["7.5"] for _ in range(4)]), 0)
    stats = dict(result.statistics)
    assert result.valid_count == 4
    assert stats["min"].value == stats["max"].value == 7.5
    assert stats["mean"].value == stats["median"].value == 7.5
    assert stats["std"].value == 0.0


def test_numeric_empty_single_and_selection_errors() -> None:
    data = frame([["4"]])
    stats = dict(profile_numeric_column(data, 0).statistics)
    assert stats["std"].status == "insufficient_values"
    assert profile_numeric_column(frame([["x"]]), 0).statistics[0][1].status == "no_valid_values"
    with pytest.raises(ValueError):
        profile_numeric_column(data, 1)
