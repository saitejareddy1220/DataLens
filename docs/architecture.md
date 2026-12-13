# DataLens architecture

DataLens is a local Streamlit application. It processes CSV files in the active session and does not use a backend service, database, cloud service, remote assets, or external data processing.

## Data flow

The app validates bounded CSV input before creating a pandas frame. It keeps the uploaded source and a separate working copy. Profiling and quality calculations operate on the dataset without changing source values. Cleaning operations produce a preview before the user applies a change. The user can undo the last applied change or reset the working copy.

CSV and aggregate JSON exports are built from the current session data. CSV output protects spreadsheet formula-like values. The JSON report contains aggregate summaries and transformation metadata; it is not a data backup.

## Modules

- app.py provides upload, navigation, profile views, cleaning controls, session state, and downloads.
- src/datalens/csv_io.py validates CSV input and prepares safe CSV exports.
- src/datalens/profiling.py calculates dataset, column, and numeric summaries.
- src/datalens/quality.py calculates the completeness and uniqueness score.
- src/datalens/cleaning.py validates cleaning operations and creates copy-based previews and state transitions.
- src/datalens/reporting.py builds and validates the aggregate JSON report.
- src/datalens/sample.py generates a deterministic synthetic dataset in memory.

## Session behavior

Uploaded bytes, the original frame, working frame, undo snapshot, operation history, and transient preview stay in Streamlit session state. The app does not persist uploaded data to disk. A browser refresh or session loss can clear the working data. Users should download needed output before leaving the session.

## Limits and policies

Input size, rows, columns, cells, and field lengths are bounded. CSV parsing, missing-value handling, cleaning semantics, scoring, and security controls are defined in the accompanying csv-contract.md, cleaning-policy.md, quality-score.md, and security.md documents.
