# Security and export contract

No uploaded contents may be sent to external services or executed as instructions.

## Local data handling

Bind Streamlit to loopback, disable telemetry and remote assets, do not use unsafe HTML, log dataset values, or globally cache frames across sessions. Render input as text. Session data is in memory only; session termination loses changes. Validate replacement fully before swapping. Errors identify location/reason without field contents or full filenames. Original bytes/frame remain unchanged through cleaning/export.

## Spreadsheet formula protection

Apply identical protection to every exported header and nonmissing cell on an export copy. A field is dangerous if it contains any C0 control character or DEL, or its first character after skipping Unicode whitespace and Unicode category `Cf` is `=`, `+`, `-` or `@`. Prefix exactly one ASCII apostrophe to the original field; do not strip or evaluate content. An existing apostrophe alone is safe unless another rule triggers. Negative number-like values such as `-12` are prefixed. Source/working frame is not altered.

After sanitizing headers, require exact uniqueness. For headers `=x` and `'=x`, sanitization collides: block CSV download, do not rename or offer bypass, and report affected column positions without echoing header content. Run the same pure preflight immediately after upload validation and again at export. Cleaning, Undo and Reset cannot resolve header collisions.

Before export disclose numbers of escaped headers/cells and that text prefixes change CSV content, including negative numeric-looking values. JSON includes positions/counts, never raw names/values. CSV does not claim universal spreadsheet compatibility.

## Recovery limitation and acknowledgement (PR-08)

Collision preflight runs after an upload is accepted and before cleaning controls are enabled. When collision blocks CSV, show a persistent warning near cleaning and download controls, naming affected column positions and stating: CSV is unavailable; JSON is a summary, not a backup; session loss makes changes unrecoverable. Keep read-only profile/preview available and allow selecting another CSV.

For this case, Apply remains disabled until an initially unchecked acknowledgement is selected: “I understand there is no recovery download for this dataset and choose to apply changes in this session.” Enforce it in the Apply handler as well as UI. It never enables unsafe CSV. Bind acknowledgement to accepted-upload instance and collision result. It survives reruns, Apply, Undo and Reset; accepted replacement resets it even for identical bytes; collision-result change resets it; rejected/canceled replacement preserves it. With acknowledgement absent or withdrawn, no Apply may change frame/history/undo. Keep warning visible after acknowledgement.

A safely downloaded CSV is not a lossless session backup: it may contain apostrophe prefixes and omits history/undo. Some accepted collision-blocked datasets have no recovery download at all. Aggregate JSON excludes names, values and raw rows, and cannot restore source or cleaned data. Acknowledgement does not create recovery. The user must decide whether to continue in-session or select another file before applying cleaning.

## Versioned aggregate JSON

Schema version 1 uses fixed top-level, column and operation order; identical state serializes to identical UTF-8 JSON bytes. The top-level object has exactly these keys, in this order:

| Key | JSON type | Contents |
| --- | --- | --- |
| `schema_version` | integer | Exactly `1`. |
| `dataset` | object | Dataset counts and missingness. |
| `columns` | array of objects | One entry per column in source order; entries use zero-based positions and never names. |
| `quality` | object | Formula inputs, dimensions, override and score. |
| `policies` | object | Fixed policy identifiers and selected numeric column positions. |
| `transformations` | array of objects | Applied operations in order, with positions/counts only. |
| `export_safety` | object | CSV availability, collision and escaping counts/positions. |

All counts and positions are nonnegative JSON integers. Fractions and statistics are finite JSON numbers or `null`; nonfinite JSON tokens are forbidden. Missing statistic status is explicit, so `null` is never ambiguous. No key contains raw rows, filename, header/category values, user token strings or timestamps.

### Nested field definitions

- `dataset`: `row_count`, `column_count`, `cell_count`, `missing_cell_count`, `distinct_row_count`, `duplicate_row_count` are integers. `missing_fraction` is a number in `[0,1]`, or null when there are zero cells. Invariants: cells = rows × columns; missing ≤ cells; distinct + duplicate = rows.
- Each `columns[]` item: `position` integer; `row_count`, `missing_count`, `nonmissing_count`, `distinct_nonmissing_count` integers; `top_values` is an array of `{rank: integer, count: integer}` in deterministic frequency order, at most 10 entries. Rank is one-based; ties use first occurrence. Category strings are never included. `numeric` is null unless the column was selected for numeric analysis. When present, it has `valid_count`, `invalid_count`, `missing_count` integers and a `statistics` object. Each statistic (`min`, `max`, `mean`, `median`, `sample_std`, `q1`, `q3`) is `{value: finite number|null, status: string}`. Status is `ok` when value is finite; otherwise one of `no_valid_values`, `insufficient_values`, `numeric_overflow`. For a numeric column, counts sum to `row_count`. Invalid-value reason details are not serialized because they could expose input.
- `quality`: `missing_cell_count`, `cell_count`, `distinct_row_count`, `row_count` integers; `completeness` and `uniqueness` each `{numerator: integer, denominator: integer, value: finite number|null}`; `weights` is `{completeness: 0.5, uniqueness: 0.5}`; `zero_completeness_override` boolean; `score` finite number or null. `score_status` is `ok` or `empty_dataset`. Numerators/denominators reproduce dimensions exactly; score display rounding is defined in quality-score.md.
- `policies`: `csv_policy`, `missing_policy`, `numeric_policy`, `quality_policy`, `cleaning_policy`, `export_safety_policy` are fixed nonempty identifier strings (not user supplied); `numeric_column_positions` is an array of integers in source order.
- Each `transformations[]`: `operation` is one of `trim`, `replace_tokens`, `drop_duplicates`; `column_positions` is an array of integers, or null for a whole-row operation; `changed_cell_count` and `removed_row_count` are integers. Literal replacement tokens are excluded.
- `export_safety`: `csv_available` boolean; `header_collision_positions` is an array of integers; `escaped_header_count`, `escaped_cell_count` are integers; `escaped_header_positions`, `escaped_cell_positions` are arrays of integers. Positions identify columns only; no cell coordinates or values are included. `json_is_data_backup` is always false.

Illustrative valid compact report (counts are illustrative; field names/order above are normative):

```json
{
  "schema_version": 1,
  "dataset": {"row_count": 2, "column_count": 2, "cell_count": 4, "missing_cell_count": 1, "missing_fraction": 0.25, "distinct_row_count": 2, "duplicate_row_count": 0},
  "columns": [
    {"position": 0, "row_count": 2, "missing_count": 0, "nonmissing_count": 2, "distinct_nonmissing_count": 2, "top_values": [{"rank": 1, "count": 1}, {"rank": 2, "count": 1}], "numeric": null},
    {"position": 1, "row_count": 2, "missing_count": 1, "nonmissing_count": 1, "distinct_nonmissing_count": 1, "top_values": [{"rank": 1, "count": 1}], "numeric": {"valid_count": 1, "invalid_count": 0, "missing_count": 1, "statistics": {"min": {"value": 2.0, "status": "ok"}, "max": {"value": 2.0, "status": "ok"}, "mean": {"value": 2.0, "status": "ok"}, "median": {"value": 2.0, "status": "ok"}, "sample_std": {"value": null, "status": "insufficient_values"}, "q1": {"value": 2.0, "status": "ok"}, "q3": {"value": 2.0, "status": "ok"}}}}
  ],
  "quality": {"missing_cell_count": 1, "cell_count": 4, "distinct_row_count": 2, "row_count": 2, "completeness": {"numerator": 3, "denominator": 4, "value": 0.75}, "uniqueness": {"numerator": 2, "denominator": 2, "value": 1.0}, "weights": {"completeness": 0.5, "uniqueness": 0.5}, "zero_completeness_override": false, "score": 87.5, "score_status": "ok"},
  "policies": {"csv_policy": "csv-v1", "missing_policy": "empty-to-pandas-na-v1", "numeric_policy": "binary64-ascii-v1", "quality_policy": "completeness-uniqueness-v1", "cleaning_policy": "explicit-ordered-v1", "export_safety_policy": "spreadsheet-prefix-v1", "numeric_column_positions": [1]},
  "transformations": [],
  "export_safety": {"csv_available": true, "header_collision_positions": [], "escaped_header_count": 0, "escaped_cell_count": 0, "escaped_header_positions": [], "escaped_cell_positions": [], "json_is_data_backup": false}
}
```

The example is illustrative contract data, not runtime output. Before implementation, validate the sample's count invariants and strict JSON syntax. Aggregate metrics may still reveal information; downloads are user-controlled local reports and are not data backups.

## Security acceptance fixtures

- Test dangerous prefixes, Unicode whitespace/Cf variants, every C0/DEL control case, apostrophe-prefixed text, quotes, delimiters and embedded newlines in both headers and values. Assert structural round-trip and exact prefixing, with source unchanged.
- Collision pair `=x`, `'=x`: CSV rejected both at upload-time preflight and download validation, same column positions, no silent renaming. Aggregate JSON remains available but never restores contents.
- For collision case, assert warning before cleaning, initially unchecked acknowledgement, no mutation with missing acknowledgement (even direct handler), Apply succeeds only after acknowledgement, no CSV bypass, warning survives relevant lifecycle, accepted replacement resets acknowledgement, canceled/rejected replacement preserves current state. For noncolliding headers, ordinary flow has no special gate.
- JSON contains no header strings, token strings, category values, raw rows, filename or nonfinite literals; identical state produces byte-identical output and exact schema/count invariants.
