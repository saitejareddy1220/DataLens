"""Fresh-process M4 operation benchmarks. Usage: workload stage."""
from __future__ import annotations

import json
import resource
import sys
import time

import pandas as pd

from datalens.cleaning import Operation, apply_cleaning, preview_cleaning, undo_cleaning
from datalens.csv_io import export_safe_csv, preflight_csv_export
from datalens.profiling import profile_frame
from datalens.quality import score_quality
from datalens.reporting import build_aggregate_report, serialize_aggregate_report


def make(name: str) -> tuple[pd.DataFrame, tuple[str, ...]]:
    if name == "tall":
        headers = tuple(f"c{i}" for i in range(10))
        return pd.DataFrame({h: pd.array(["repeat"] * 100_000, dtype="string") for h in headers}), headers
    if name == "wide":
        headers = tuple(f"c{i}" for i in range(200))
        return pd.DataFrame({h: pd.array([None if (r+i)%2 else "x" for r in range(5_000)], dtype="string") for i,h in enumerate(headers)}), headers
    if name == "unique":
        headers = ("id", "value")
        return pd.DataFrame({"id": pd.array([f"id-{i}" for i in range(100_000)], dtype="string"),
                             "value": pd.array([f" {i} " for i in range(100_000)], dtype="string")}), headers
    if name == "near-limit":
        headers = ("id", "value")
        n = 76
        return pd.DataFrame({"id": pd.array([f"id-{i}" for i in range(n)], dtype="string"),
                             "value": pd.array(["é" * 65_000 for _ in range(n)], dtype="string")}), headers
    raise ValueError("unknown workload")


def main() -> None:
    workload, stage = sys.argv[1:]
    frame, headers = make(workload)
    start = time.perf_counter()
    if stage == "clean":
        preview_cleaning(frame, (Operation("trim", (1,)),), 0)
    elif stage == "csv":
        export_safe_csv(frame, headers)
    elif stage == "json":
        profile = profile_frame(frame)
        report = build_aggregate_report(profile, score_quality(frame), export_safety=preflight_csv_export(headers))
        serialize_aggregate_report(report)
    elif stage == "lifecycle":
        profile = profile_frame(frame)
        preview = preview_cleaning(frame, (Operation("trim", (1,)),), 0)
        applied = apply_cleaning(frame, preview, 0, None)
        undone = undo_cleaning(applied.frame, applied.undo, applied.transformations)
        export_safe_csv(undone.frame, headers)
        serialize_aggregate_report(build_aggregate_report(profile_frame(undone.frame), score_quality(undone.frame)))
    else:
        raise ValueError("unknown stage")
    print(json.dumps({"workload": workload, "stage": stage, "rows": len(frame), "columns": frame.shape[1],
                      "seconds": time.perf_counter()-start,
                      "peak_rss_platform_units": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}))


if __name__ == "__main__":
    main()
