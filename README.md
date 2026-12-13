# DataLens

DataLens is a local CSV profiling and cleaning dashboard built with Python, pandas, Streamlit, and Plotly. It is a portfolio project demonstrating data validation, deterministic profiling, safe transformations, session-state design, and privacy-conscious exports.

## What it does

- Validates and previews CSV files with bounded input size and dimensions.
- Profiles missing values, repeated rows, column contents, and numeric summaries.
- Calculates a documented completeness and row-uniqueness score.
- Previews cleaning changes before Apply, with one-step Undo and Reset.
- Protects spreadsheet formula-like values in CSV downloads.
- Creates an aggregate JSON report that does not expose raw cell values or act as a data backup.
- Processes data in the local Streamlit session without a remote processing service.
- Includes a deterministic synthetic sample for trying the dashboard without a personal dataset.

## Engineering Highlights

- Strict, bounded UTF-8 CSV ingestion preserves values as strings and treats empty fields as missing.
- Deterministic profiling reports missingness, repeated rows, column summaries, and selected numeric statistics.
- A documented completeness and row-uniqueness score keeps its inputs and rounding rules explicit.
- Cleaning previews operate on a working copy and support Apply, one-step Undo, and Reset.
- CSV exports protect formula-like values; header collisions block unsafe CSV downloads. Aggregate JSON avoids raw values and is not a backup.

## Architecture

The Streamlit interface in app.py uses focused modules under src/datalens for CSV validation, profiling, scoring, cleaning, reporting, and synthetic sample generation. Uploaded source data and edits stay in session memory. Processing does not send CSV contents to an external service or persist them to disk.

## Screenshots

### Overview
![DataLens overview](screenshots/overview.png)

### Column profiling
![Column profiling](screenshots/columns.png)

### Cleaning preview at 1568 × 1003
![Cleaning preview at 1568 by 1003](screenshots/cleaning-preview-1568x1003.png)

### Cleaning preview at 1024 × 768
![Cleaning preview at 1024 by 768](screenshots/cleaning-preview-1024x768.png)

### Downloads
![Downloads and export controls](screenshots/downloads.png)

## Run locally

Requirements: Python 3.14.11 and uv.

    uv sync --locked --python 3.14.11
    uv run streamlit run app.py

Open the local address printed by Streamlit. Use Load sample to inspect the synthetic dataset, or upload a CSV file.

## Testing and benchmarks

The public copy passed all 88 tests with Python 3.14.11:

    uv run python -m pytest -q

The recorded synthetic resource benchmark completed 21 runs: three runs for each of seven workload shapes, including tall, wide, unique-value, long-field, duplicate-heavy, and distinct-row cases. All runs met the 10-second per-stage and 1-GiB peak-RSS limits. Across those runs, the longest measured stage was 1.46 seconds and peak process RSS was 254 MiB. These are results from the recorded Apple M2 test environment, not performance guarantees for other machines.

Benchmark scripts are in tests/benchmark_*.py. Run the M5 resource benchmark with:

    uv run python tests/benchmark_m5.py

Results vary by machine and workload.

## Project structure

- app.py: Streamlit interface and session workflow
- src/datalens/: CSV validation, profiling, scoring, cleaning, and exports
- tests/: unit, integration, UI-state, and benchmark scripts
- docs/: data contracts, security requirements, and architecture notes
- screenshots/: selected application views

The application is intended for local analysis. Session data is temporary and should be downloaded before closing the session. See docs/ for detailed parsing, cleaning, scoring, and security behavior.
