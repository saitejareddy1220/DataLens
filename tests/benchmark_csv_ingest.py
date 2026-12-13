"""Generate deterministic M2 CSV workloads for fresh-process resource checks."""

from __future__ import annotations

import json
import resource
import sys
import time

from datalens.csv_io import CsvInputError, parse_csv


def workload(name: str) -> bytes:
    if name == "tall":
        header = ",".join(f"c{column}" for column in range(10))
        row = ",".join("repeat" for _ in range(10))
        return (header + "\n" + (row + "\n") * 100_000).encode()
    if name == "wide":
        header = ",".join(f"c{column}" for column in range(200))
        rows = [",".join("" if (row + column) % 2 else "x" for column in range(200)) for row in range(5_000)]
        return (header + "\n" + "\n".join(rows) + "\n").encode()
    if name == "high-cardinality":
        rows = ["id,value"]
        rows.extend(f"record-{row},12345678901234567890.{row}" for row in range(100_000))
        return ("\n".join(rows) + "\n").encode()
    if name == "long-fields":
        field = "é" * 65_536
        return ("h\n" + (field + "\n") * 79).encode()
    raise ValueError(f"unknown workload: {name}")


def rejection_fixtures() -> tuple[bytes, ...]:
    max_bytes = 10 * 1024 * 1024
    field_sizes = [65_536] * 159 + [65_374]
    exact_byte_limit = b"h\n" + b"".join(b"x" * size + b"\n" for size in field_sizes)
    assert len(exact_byte_limit) == max_bytes
    too_many_rows = b"h\n" + b"x\n" * 100_001
    too_many_columns = (",".join(f"c{i}" for i in range(201)) + "\nx\n").encode()
    header = ",".join(f"c{i}" for i in range(200)) + "\n"
    row = ",".join("x" for _ in range(200)) + "\n"
    too_many_cells = (header + row * 5_001).encode()
    too_long_field = ("h\n" + "é" * 65_537 + "\n").encode()
    return (
        exact_byte_limit + b"x",
        too_many_rows,
        too_many_columns,
        too_many_cells,
        too_long_field,
    )


def main() -> None:
    name = sys.argv[1]
    # Imports are complete before the timed operation. Each invocation is a fresh process.
    if name == "rejection-boundaries":
        start = time.perf_counter()
        reasons = []
        for data in rejection_fixtures():
            try:
                parse_csv(data)
            except CsvInputError as error:
                reasons.append(error.reason)
            else:
                raise AssertionError("over-limit fixture was accepted")
        elapsed = time.perf_counter() - start
        print(
            json.dumps(
                {
                    "workload": name,
                    "seconds": elapsed,
                    "peak_rss_platform_units": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                    "reasons": reasons,
                }
            )
        )
        return

    data = workload(name)
    start = time.perf_counter()
    result = parse_csv(data)
    elapsed = time.perf_counter() - start
    print(
        json.dumps(
            {
                "workload": name,
                "input_bytes": len(data),
                "rows": result.row_count,
                "columns": result.column_count,
                "seconds": elapsed,
                "peak_rss_platform_units": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            }
        )
    )


if __name__ == "__main__":
    main()
