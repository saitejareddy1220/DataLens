"""Strict, deterministic and privacy-preserving aggregate JSON reports."""
from __future__ import annotations

import json
import math
from collections.abc import Mapping

from datalens.cleaning import Transformation
from datalens.csv_io import ExportSafety
from datalens.profiling import DatasetProfile, NumericProfile
from datalens.quality import QualityScore

_TOP = ("schema_version", "dataset", "columns", "quality", "policies", "transformations", "export_safety")
_STAT_MAP = {"min": "min", "max": "max", "mean": "mean", "median": "median", "std": "sample_std", "q1": "q1", "q3": "q3"}


def build_aggregate_report(profile: DatasetProfile, quality: QualityScore,
                           numeric_positions: tuple[int, ...] = (),
                           numeric_profiles: Mapping[int, NumericProfile] | None = None,
                           transformations: tuple[Transformation, ...] = (),
                           export_safety: ExportSafety | None = None) -> dict:
    numeric_profiles = numeric_profiles or {}
    safety = export_safety or ExportSafety(True, (), 0, 0, (), ())
    columns = []
    for column in profile.columns:
        numeric = None
        if column.position in numeric_positions:
            result = numeric_profiles[column.position]
            stats = {out: {"value": dict(result.statistics)[source].value,
                           "status": dict(result.statistics)[source].status}
                     for source, out in _STAT_MAP.items()}
            numeric = {"valid_count": result.valid_count, "invalid_count": result.invalid_count,
                       "missing_count": result.missing_count, "statistics": stats}
        columns.append({"position": column.position, "row_count": profile.row_count,
                        "missing_count": column.missing_count, "nonmissing_count": column.nonmissing_count,
                        "distinct_nonmissing_count": column.distinct_count,
                        "top_values": [{"rank": rank, "count": count}
                                       for rank, (_, count) in enumerate(column.top_values, 1)],
                        "numeric": numeric})
    dimensions = lambda num, den, val: {"numerator": num, "denominator": den, "value": val}
    report = {
        "schema_version": 1,
        "dataset": {"row_count": profile.row_count, "column_count": profile.column_count,
                    "cell_count": profile.cell_count, "missing_cell_count": profile.missing_count,
                    "missing_fraction": profile.missing_fraction,
                    "distinct_row_count": profile.distinct_row_count,
                    "duplicate_row_count": profile.duplicate_count},
        "columns": columns,
        "quality": {"missing_cell_count": profile.missing_count, "cell_count": profile.cell_count,
                    "distinct_row_count": profile.distinct_row_count, "row_count": profile.row_count,
                    "completeness": dimensions(quality.completeness_numerator, quality.completeness_denominator, quality.completeness),
                    "uniqueness": dimensions(quality.uniqueness_numerator, quality.uniqueness_denominator, quality.uniqueness),
                    "weights": {"completeness": .5, "uniqueness": .5},
                    "zero_completeness_override": quality.zero_completeness_override,
                    "score": quality.score, "score_status": quality.status},
        "policies": {"csv_policy": "csv-v1", "missing_policy": "empty-to-pandas-na-v1",
                     "numeric_policy": "binary64-ascii-v1", "quality_policy": "completeness-uniqueness-v1",
                     "cleaning_policy": "explicit-ordered-v1", "export_safety_policy": "spreadsheet-prefix-v1",
                     "numeric_column_positions": list(numeric_positions)},
        "transformations": [{"operation": item.operation,
                              "column_positions": list(item.column_positions) if item.column_positions is not None else None,
                              "changed_cell_count": item.changed_cell_count,
                              "removed_row_count": item.removed_row_count} for item in transformations],
        "export_safety": {"csv_available": safety.csv_available,
                          "header_collision_positions": list(safety.header_collision_positions),
                          "escaped_header_count": safety.escaped_header_count,
                          "escaped_cell_count": safety.escaped_cell_count,
                          "escaped_header_positions": list(safety.escaped_header_positions),
                          "escaped_cell_positions": list(safety.escaped_cell_positions),
                          "json_is_data_backup": False},
    }
    validate_aggregate_report(report)
    return report


def validate_aggregate_report(report: object) -> None:
    if (not isinstance(report, dict) or tuple(report) != _TOP or
            type(report.get("schema_version")) is not int or report["schema_version"] != 1):
        raise ValueError("invalid aggregate report schema")
    dataset = report.get("dataset")
    quality = report.get("quality")
    columns = report.get("columns")
    if not isinstance(dataset, dict) or not isinstance(quality, dict) or not isinstance(columns, list):
        raise ValueError("invalid aggregate report shape")
    rows, cols = dataset.get("row_count"), dataset.get("column_count")
    cells, missing = dataset.get("cell_count"), dataset.get("missing_cell_count")
    distinct, duplicates = dataset.get("distinct_row_count"), dataset.get("duplicate_row_count")
    ints = (rows, cols, cells, missing, distinct, duplicates)
    if any(type(value) is not int or value < 0 for value in ints):
        raise ValueError("invalid aggregate counts")
    if cells != rows * cols or missing > cells or distinct + duplicates != rows or len(columns) != cols:
        raise ValueError("aggregate count invariant failed")
    missing_fraction = dataset.get("missing_fraction")
    if cells == 0:
        if missing_fraction is not None:
            raise ValueError("zero-cell missing fraction must be unavailable")
    elif (type(missing_fraction) not in (int, float) or not math.isfinite(missing_fraction) or
          not 0 <= missing_fraction <= 1 or
          not math.isclose(missing_fraction, missing / cells, rel_tol=1e-12, abs_tol=1e-12)):
        raise ValueError("invalid missing fraction")
    def exact(obj: object, keys: tuple[str, ...]) -> bool:
        return isinstance(obj, dict) and tuple(obj) == keys
    def nonnegative_int(value: object) -> bool:
        return type(value) is int and value >= 0
    if not exact(dataset, ("row_count", "column_count", "cell_count", "missing_cell_count", "missing_fraction", "distinct_row_count", "duplicate_row_count")):
        raise ValueError("invalid dataset schema")
    if not exact(quality, ("missing_cell_count", "cell_count", "distinct_row_count", "row_count", "completeness", "uniqueness", "weights", "zero_completeness_override", "score", "score_status")):
        raise ValueError("invalid quality schema")
    if any(not nonnegative_int(quality[k]) for k in ("missing_cell_count", "cell_count", "distinct_row_count", "row_count")):
        raise ValueError("invalid quality counts")
    if quality["row_count"] != rows or quality["cell_count"] != cells or quality["missing_cell_count"] != missing or quality["distinct_row_count"] != distinct:
        raise ValueError("quality counts do not match dataset")
    for key in ("completeness", "uniqueness"):
        dim = quality[key]
        if not exact(dim, ("numerator", "denominator", "value")):
            raise ValueError("invalid quality dimension")
        if dim["numerator"] is None and dim["denominator"] is None and dim["value"] is None:
            continue
        if type(dim["numerator"]) is not int or type(dim["denominator"]) is not int or dim["denominator"] <= 0:
            raise ValueError("invalid quality fraction")
        if type(dim["value"]) not in (int, float) or not math.isfinite(dim["value"]):
            raise ValueError("quality fraction value must be finite")
        if not math.isclose(dim["value"], dim["numerator"] / dim["denominator"], rel_tol=1e-12, abs_tol=1e-12):
            raise ValueError("quality fraction invariant failed")
    expected_fractions = ((cells - missing, cells), (distinct, rows)) if rows and cols else ((None, None), (None, None))
    for key, (expected_num, expected_den) in zip(("completeness", "uniqueness"), expected_fractions):
        dim = quality[key]
        if (dim["numerator"], dim["denominator"]) != (expected_num, expected_den):
            raise ValueError("quality fraction does not match dataset metrics")
    if rows == 0 or cols == 0:
        if quality["score_status"] != "empty_dataset" or quality["score"] is not None:
            raise ValueError("empty dataset score must be unavailable")
    else:
        if quality["score_status"] != "ok":
            raise ValueError("nonempty dataset score must be available")
        if type(quality["score"]) not in (int, float) or not math.isfinite(quality["score"]):
            raise ValueError("quality score must be finite")
        c, u = quality["completeness"]["value"], quality["uniqueness"]["value"]
        expected_override = quality["completeness"]["numerator"] == 0
        expected_score = 0.0 if expected_override else 100 * (c + u) / 2
        if quality["zero_completeness_override"] is not expected_override or not math.isclose(quality["score"], expected_score, rel_tol=1e-12, abs_tol=1e-12):
            raise ValueError("quality score invariant failed")
    if not exact(quality["weights"], ("completeness", "uniqueness")) or quality["weights"] != {"completeness": .5, "uniqueness": .5}:
        raise ValueError("invalid quality weights")
    if type(quality["zero_completeness_override"]) is not bool or type(quality["score_status"]) is not str or quality["score_status"] not in {"ok", "empty_dataset"}:
        raise ValueError("invalid quality status")
    for position, column in enumerate(columns):
        if not exact(column, ("position", "row_count", "missing_count", "nonmissing_count", "distinct_nonmissing_count", "top_values", "numeric")):
            raise ValueError("invalid column schema")
        count_keys = ("position", "row_count", "missing_count", "nonmissing_count", "distinct_nonmissing_count")
        if any(not nonnegative_int(column[k]) for k in count_keys):
            raise ValueError("invalid column counts")
        if (column["position"] != position or column["row_count"] != rows or
                column["missing_count"] + column["nonmissing_count"] != rows or
                column["distinct_nonmissing_count"] > column["nonmissing_count"]):
            raise ValueError("column count invariant failed")
        if not isinstance(column["top_values"], list) or len(column["top_values"]) > 10:
            raise ValueError("invalid top-values list")
        for rank, item in enumerate(column["top_values"], 1):
            if not exact(item, ("rank", "count")) or not nonnegative_int(item["rank"]) or item["rank"] != rank or not nonnegative_int(item["count"]) or item["count"] > column["nonmissing_count"]:
                raise ValueError("invalid top-values entry")
        numeric = column["numeric"]
        if numeric is not None:
            if (not exact(numeric, ("valid_count", "invalid_count", "missing_count", "statistics")) or
                    any(not nonnegative_int(numeric[k]) for k in ("valid_count", "invalid_count", "missing_count")) or
                    sum(numeric[k] for k in ("valid_count", "invalid_count", "missing_count")) != rows or
                    numeric["missing_count"] != column["missing_count"] or
                    numeric["valid_count"] + numeric["invalid_count"] != column["nonmissing_count"]):
                raise ValueError("invalid numeric counts")
            if not exact(numeric["statistics"], ("min", "max", "mean", "median", "sample_std", "q1", "q3")):
                raise ValueError("invalid numeric statistics")
            for stat in numeric["statistics"].values():
                if not exact(stat, ("value", "status")):
                    raise ValueError("invalid numeric statistic")
                if type(stat["status"]) is not str or stat["status"] not in {"ok", "no_valid_values", "insufficient_values", "numeric_overflow"}:
                    raise ValueError("invalid numeric status")
                if stat["value"] is None:
                    if stat["status"] == "ok":
                        raise ValueError("numeric status/value mismatch")
                elif type(stat["value"]) not in (int, float) or not math.isfinite(stat["value"]) or stat["status"] != "ok":
                    raise ValueError("numeric status/value mismatch")
    policies = report.get("policies")
    if not exact(policies, ("csv_policy", "missing_policy", "numeric_policy", "quality_policy", "cleaning_policy", "export_safety_policy", "numeric_column_positions")):
        raise ValueError("invalid policy schema")
    expected_policies = {"csv_policy": "csv-v1", "missing_policy": "empty-to-pandas-na-v1",
                         "numeric_policy": "binary64-ascii-v1", "quality_policy": "completeness-uniqueness-v1",
                         "cleaning_policy": "explicit-ordered-v1", "export_safety_policy": "spreadsheet-prefix-v1"}
    if any(type(policies[key]) is not str or policies[key] != value for key, value in expected_policies.items()):
        raise ValueError("invalid policy identifier")
    positions = policies["numeric_column_positions"]
    if (not isinstance(positions, list) or any(type(p) is not int or not 0 <= p < cols for p in positions) or
            positions != sorted(set(positions))):
        raise ValueError("invalid selected numeric positions")
    selected = set(positions)
    if any((column["numeric"] is not None) != (column["position"] in selected) for column in columns):
        raise ValueError("numeric summaries must match selected positions")
    transforms = report.get("transformations")
    if not isinstance(transforms, list):
        raise ValueError("invalid transformation list")
    for item in transforms:
        if not exact(item, ("operation", "column_positions", "changed_cell_count", "removed_row_count")) or item["operation"] not in {"trim", "replace_tokens", "drop_duplicates"}:
            raise ValueError("invalid transformation")
        if any(not nonnegative_int(item[key]) for key in ("changed_cell_count", "removed_row_count")):
            raise ValueError("invalid transformation counts")
        positions = item["column_positions"]
        if item["operation"] == "drop_duplicates":
            if positions is not None:
                raise ValueError("duplicate removal must use full rows")
        elif (not isinstance(positions, list) or not positions or
              any(type(p) is not int or not 0 <= p < cols for p in positions) or
              len(set(positions)) != len(positions)):
            raise ValueError("invalid transformation columns")
    safety = report.get("export_safety")
    if not exact(safety, ("csv_available", "header_collision_positions", "escaped_header_count", "escaped_cell_count", "escaped_header_positions", "escaped_cell_positions", "json_is_data_backup")):
        raise ValueError("invalid export-safety schema")
    if type(safety["csv_available"]) is not bool or safety["json_is_data_backup"] is not False:
        raise ValueError("invalid export-safety flags")
    for key in ("header_collision_positions", "escaped_header_positions", "escaped_cell_positions"):
        values = safety[key]
        if (not isinstance(values, list) or any(type(p) is not int or not 0 <= p < cols for p in values) or
                values != sorted(set(values))):
            raise ValueError("invalid export-safety positions")
    for key in ("escaped_header_count", "escaped_cell_count"):
        if not nonnegative_int(safety[key]):
            raise ValueError("invalid export-safety count")
    if safety["csv_available"] != (len(safety["header_collision_positions"]) == 0):
        raise ValueError("CSV availability does not match collisions")
    for value in _walk_numbers(report):
        if not math.isfinite(value):
            raise ValueError("nonfinite JSON numbers are forbidden")
    if report["export_safety"].get("json_is_data_backup") is not False:
        raise ValueError("aggregate JSON is not a data backup")


def _walk_numbers(value: object):
    if isinstance(value, float):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from _walk_numbers(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_numbers(child)


def serialize_aggregate_report(report: dict) -> bytes:
    validate_aggregate_report(report)
    return json.dumps(report, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
