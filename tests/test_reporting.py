from __future__ import annotations

import json

import pandas as pd
import pytest

from datalens.csv_io import preflight_csv_export
from datalens.profiling import profile_frame, profile_numeric_column
from datalens.cleaning import Transformation
from datalens.quality import score_quality
from datalens.reporting import build_aggregate_report, serialize_aggregate_report, validate_aggregate_report


def test_report_is_private_strict_and_deterministic() -> None:
    frame = pd.DataFrame({"secret-header": pd.array(["secret-value", "bad"], dtype="string")})
    profile, quality = profile_frame(frame), score_quality(frame)
    report = build_aggregate_report(profile, quality, (0,), {0: profile_numeric_column(frame, 0)},
                                    export_safety=preflight_csv_export(("secret-header",)))
    raw = serialize_aggregate_report(report)
    assert raw == serialize_aggregate_report(report)
    for secret in (b"secret-header", b"secret-value", b'"bad"'):
        assert secret not in raw
    assert json.loads(raw)["schema_version"] == 1
    assert report["columns"][0]["top_values"] == [{"rank": 1, "count": 1}, {"rank": 2, "count": 1}]


def test_report_transformations_exclude_replacement_tokens() -> None:
    frame = pd.DataFrame({"a": pd.array(["secret-token"], dtype="string")})
    transformation = Transformation("replace_tokens", (0,), 1, 0)
    report = build_aggregate_report(profile_frame(frame), score_quality(frame), transformations=(transformation,))
    data = serialize_aggregate_report(report)
    assert b"secret-token" not in data
    assert report["transformations"] == [{"operation": "replace_tokens", "column_positions": [0],
                                           "changed_cell_count": 1, "removed_row_count": 0}]


def test_report_rejects_nonfinite_values_and_broken_counts() -> None:
    frame = pd.DataFrame({"a": pd.array(["1"], dtype="string")})
    report = build_aggregate_report(profile_frame(frame), score_quality(frame))
    broken = dict(report)
    broken["dataset"] = dict(report["dataset"], cell_count=2)
    with pytest.raises(ValueError):
        validate_aggregate_report(broken)
    broken = dict(report)
    broken["quality"] = dict(report["quality"], score=float("nan"))
    with pytest.raises(ValueError):
        serialize_aggregate_report(broken)


def test_report_rejects_self_consistent_but_wrong_quality_fractions() -> None:
    frame = pd.DataFrame({"a": pd.array(["1", None], dtype="string")})
    report = build_aggregate_report(profile_frame(frame), score_quality(frame))
    broken = dict(report)
    quality = dict(report["quality"])
    quality["completeness"] = {"numerator": 0, "denominator": 2, "value": 0.0}
    broken["quality"] = quality
    with pytest.raises(ValueError):
        validate_aggregate_report(broken)


def test_report_rejects_non_numeric_statistic_values() -> None:
    frame = pd.DataFrame({"a": pd.array(["1", "2"], dtype="string")})
    report = build_aggregate_report(profile_frame(frame), score_quality(frame), (0,),
                                    {0: profile_numeric_column(frame, 0)})
    column = dict(report["columns"][0])
    numeric = dict(column["numeric"])
    statistics = dict(numeric["statistics"])
    statistics["mean"] = {"value": "sensitive-value", "status": "ok"}
    numeric["statistics"] = statistics
    column["numeric"] = numeric
    broken = dict(report)
    broken["columns"] = [column]
    with pytest.raises(ValueError):
        serialize_aggregate_report(broken)


def test_report_rejects_invalid_missing_fraction_and_score_types() -> None:
    empty = pd.DataFrame({"a": pd.array([], dtype="string")})
    report = build_aggregate_report(profile_frame(empty), score_quality(empty))
    broken = dict(report)
    broken["dataset"] = dict(report["dataset"], missing_fraction="not-a-number")
    with pytest.raises(ValueError):
        validate_aggregate_report(broken)
    frame = pd.DataFrame({"a": pd.array(["1"], dtype="string")})
    report = build_aggregate_report(profile_frame(frame), score_quality(frame))
    broken = dict(report)
    broken["quality"] = dict(report["quality"], score="not-a-number")
    with pytest.raises(ValueError):
        validate_aggregate_report(broken)


def test_report_schema_version_requires_integer_one() -> None:
    frame = pd.DataFrame({"a": pd.array(["1"], dtype="string")})
    report = build_aggregate_report(profile_frame(frame), score_quality(frame))
    broken = dict(report, schema_version=True)
    with pytest.raises(ValueError):
        validate_aggregate_report(broken)


def test_report_rejects_unrecognized_policy_identifiers() -> None:
    frame = pd.DataFrame({"a": pd.array(["1"], dtype="string")})
    report = build_aggregate_report(profile_frame(frame), score_quality(frame))
    broken = dict(report)
    broken["policies"] = dict(report["policies"], csv_policy="sensitive-value")
    with pytest.raises(ValueError):
        serialize_aggregate_report(broken)


def test_report_numeric_summaries_match_selected_positions() -> None:
    frame = pd.DataFrame({"a": pd.array(["1"], dtype="string")})
    report = build_aggregate_report(profile_frame(frame), score_quality(frame))
    numeric = build_aggregate_report(profile_frame(frame), score_quality(frame), (0,),
                                     {0: profile_numeric_column(frame, 0)})["columns"][0]["numeric"]
    broken = dict(report, columns=[dict(report["columns"][0], numeric=numeric)])
    with pytest.raises(ValueError):
        validate_aggregate_report(broken)


def test_report_numeric_counts_match_column_missingness() -> None:
    frame = pd.DataFrame({"a": pd.array(["1", None], dtype="string")})
    report = build_aggregate_report(profile_frame(frame), score_quality(frame), (0,),
                                    {0: profile_numeric_column(frame, 0)})
    column = dict(report["columns"][0])
    numeric = dict(column["numeric"])
    numeric.update(valid_count=1, invalid_count=0, missing_count=0)
    column["numeric"] = numeric
    broken = dict(report, columns=[column])
    with pytest.raises(ValueError):
        validate_aggregate_report(broken)


def test_report_rejects_boolean_and_text_in_integer_fields() -> None:
    frame = pd.DataFrame({"a": pd.array(["1"], dtype="string")})
    report = build_aggregate_report(profile_frame(frame), score_quality(frame))
    bad_column = dict(report["columns"][0], position=False, distinct_nonmissing_count="secret")
    broken = dict(report, columns=[bad_column])
    with pytest.raises(ValueError):
        serialize_aggregate_report(broken)
    bad_quality = dict(report["quality"], row_count=True)
    broken = dict(report, quality=bad_quality)
    with pytest.raises(ValueError):
        validate_aggregate_report(broken)
