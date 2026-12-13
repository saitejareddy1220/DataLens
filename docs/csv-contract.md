# CSV contract

This document defines the CSV parsing and export behavior used by DataLens.

## Input

- Accept one local CSV, at most 10 MiB (10,485,760 bytes), measured before decoding and including BOM/header. Require strict UTF-8, allowing only a leading UTF-8 BOM. No delimiter, encoding, type or date guessing.
- Comma delimiter; one header row; doubled double-quote escaping; LF/CRLF record separators. Preserve LF/CRLF inside quoted fields. Ignore truly empty physical lines outside quoted fields; reject bare CR, NUL, nonleading BOM, invalid UTF-8, unmatched quotes, quotes within unquoted fields, characters after closing quote except delimiter/record terminator, and ragged records.
- Require at least one column and at least one data record. Reject blank or Unicode-whitespace-only headers and exact duplicate decoded header strings (case-sensitive). Preserve other header spelling/spacing and order.
- Limits, applied together: at most 100,000 data rows, 200 columns, 1,000,000 data cells and 65,536 Unicode code points per decoded field including header fields. Ignore truly empty physical lines in row count. Check exact limit and limit+1 for each cap independently before constructing a full pandas frame.
- Empty decoded fields, quoted or not, map to `pandas.NA` in a pandas nullable `string` column. This is a missing sentinel, not a string token: literal `NA`, `null`, `None`, whitespace-only values and all other nonempty decoded values remain strings and cannot collide with it. Preserve `00123`, large integer-looking strings and scientific-looking strings. No Unicode normalization or implicit type inference. Every canonical column has stored type `string`; missingness is represented separately by `pandas.NA`.
- Preserve source bytes and canonical strings; processing works on copies. Errors state location/reason without echoing field contents or full filenames.

## Resource gates

Benchmark on owner's Mac, at least 8 GiB RAM, one session, fresh process per workload. Record CPU/OS, interpreter/package versions, peak RSS and monotonic elapsed times. Warm imports first; measure operations thereafter. No benchmark dependency.

Every workload must stay at or below 1 GiB process peak RSS and 10 seconds per named stage, in all three runs: ingest/profile/score, cleaning preview or Apply, and each export. Cases: 100k×10 short repeated strings; 5k×200 short/empty values; 100k×2 unique IDs and numeric values; near-10-MiB files with 65,536-code-point fields including multibyte UTF-8; and integrated source/current/undo/preview/export lifecycle for mostly duplicate and distinct rows. Platform RSS units must be documented. Failure blocks milestone; limits/budgets cannot be silently relaxed.

The Streamlit upload widget may buffer before backend validation; limits bound accepted processing, not hostile local-process resource use.

## Export CSV

UTF-8 without BOM, comma-separated, CRLF records, quote every field and double embedded quotes, include header and no index. Missing writes as empty and reimports as missing. Sanitize headers and values on an export copy using the rule in security.md; validate structure/header uniqueness after sanitization. Reject a sanitized-header collision, never rename or offer unsafe bypass. JSON is an aggregate report, not a recovery copy.
