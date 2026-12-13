"""Fresh-process M3 profiling benchmarks; invoke with a workload name."""
from __future__ import annotations

import json
import resource
import sys
import time

import pandas as pd

from datalens.profiling import profile_frame, profile_numeric_column
from datalens.quality import score_quality


def build(name: str) -> pd.DataFrame:
    if name == "tall":
        return pd.DataFrame({f"c{i}": pd.array(["repeat"] * 100_000, dtype="string") for i in range(10)})
    if name == "wide":
        return pd.DataFrame({f"c{i}": pd.array([None if (r+i)%2 else "x" for r in range(5_000)], dtype="string") for i in range(200)})
    if name == "unique-numeric":
        return pd.DataFrame({"id": pd.array([f"id-{i}" for i in range(100_000)], dtype="string"),
                             "value": pd.array([str(i) for i in range(100_000)], dtype="string")})
    if name == "mixed-numeric":
        vals = [str(i) if i % 3 == 0 else None if i % 3 == 1 else "bad" for i in range(100_000)]
        return pd.DataFrame({"id": pd.array([f"id-{i}" for i in range(100_000)], dtype="string"),
                             "value": pd.array(vals, dtype="string")})
    raise ValueError("unknown workload")


def main() -> None:
    name = sys.argv[1]
    frame = build(name)
    start = time.perf_counter()
    profile_frame(frame)
    score_quality(frame)
    profile_seconds = time.perf_counter() - start
    start = time.perf_counter()
    profile_numeric_column(frame, 1)
    numeric_seconds = time.perf_counter() - start
    print(json.dumps({"workload": name, "rows": len(frame), "columns": len(frame.columns),
                      "profile_score_seconds": profile_seconds, "numeric_seconds": numeric_seconds,
                      "peak_rss_platform_units": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}))


if __name__ == "__main__":
    main()
