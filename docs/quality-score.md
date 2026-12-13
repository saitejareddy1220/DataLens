# Quality score and profiling contract

This document defines the profiling metrics and quality-score calculation.

## Dataset metrics

Implemented by `datalens.profiling.profile_frame` and `datalens.quality.score_quality`. The result records are immutable dataclasses. The profile preserves column order, reports at most ten nonmissing top values per column, and breaks frequency ties by first occurrence. The score result retains integer numerators and denominators, unrounded dimensions, equal weights, the zero-completeness override and an availability status. `display_score` formats a numeric score to two decimals with decimal `ROUND_HALF_UP`.

For N rows, K columns, M missing cells and R distinct full rows: `C=(N×K-M)/(N×K)` completeness and `U=R/N` row uniqueness. Exact decoded strings compare; all missing sentinels compare equal. Duplicates beyond first = `N-R`.

If N=0 or K=0, fractions and score are unavailable. Otherwise score is 0 when C=0; otherwise `100×(C+U)/2`. Do not round dimensions before calculation. Report integer numerators/denominators. Display score at two decimals using decimal ROUND_HALF_UP. Name it “Completeness and uniqueness score”; it does not measure correctness or domain validity.

Dataset profile: rows, columns, cells, missing count/fraction, distinct full rows and duplicate count. Per column: missing/nonmissing counts, distinct nonmissing values, bounded top ten frequencies; ties by first occurrence, missing excluded. Preview first 100 rows. Charts: missing count by column and top-ten values for one selected column.

### Stored and analyzed column types (DL-02)

Every ingested column is stored as pandas nullable `string`; empty CSV fields are `pandas.NA`. The dashboard must label the stored type as **Text (stored as string)** and must not infer or claim a source numeric/date/boolean type. When a user selects a column for numeric analysis, show a separate **Numeric analysis (derived)** label and its valid, invalid, missing counts and statistics. Selection does not change stored type or source values. Nonselected columns show no inferred type. Numeric grammar and statuses are defined above.

## Selected numeric summaries

Implemented by `datalens.profiling.profile_numeric_column`, which accepts an explicit zero-based column position and does not mutate the stored string frame. It returns valid, invalid and missing counts, invalid-reason counts without raw values, and per-statistic values and statuses. M3 tests cover grammar, quartiles, true zero versus underflow, overflow, and source preservation.

Numeric analysis applies only to user-selected columns and never changes stored source strings. Exact ASCII grammar: `[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?`. No trimming, thousands separators, locale parsing, NaN or Infinity. Convert to binary64. Nonfinite conversion is invalid `out_of_range`; nonzero decimal converting to zero is invalid `underflow`; missing, valid and invalid counts sum to rows. Decimal is used only to distinguish zero from underflow.

Return min, max, mean, median, sample standard deviation (`ddof=1`), Q1/Q3. No valid values: null statistics, `no_valid_values`; one valid value: standard deviation null, `insufficient_values`. Constant multirow data has zero standard deviation when intermediate calculations are finite.

Use `math.fsum` for mean numerator; overflow makes mean null. Standard deviation uses mean and squared deviations; overflow makes it null. For quantile q, sort values and use rank `(n-1)q`, adjacent floor/ceiling values and linear interpolation `lower+fraction×(upper-lower)`. Overflowing intermediate makes that quantile null. Any statistic yielding nonfinite output is null with `numeric_overflow`; other statistics remain available. Do not drop valid inputs or substitute zero. Tolerances: relative and absolute 1e-12; counts/status/null exact. JSON retains finite binary64 values/null; UI displays six significant digits.

## Acceptance fixtures

1. `(001,A)`, `(002,missing)`, `(002,missing)`: rows 3, cols 2, cells 6, missing 2, distinct rows 2, duplicates 1, C=4/6, U=2/3, score 66.67.
2. Numeric `1,2,3,missing`: valid 3, missing 1, invalid 0; mean/median 2, sample std 1, min/max 1/3, Q1/Q3 1.5/2.5.
3. Two identical all-missing rows/two columns: C=0, U=1/2, score 0.00. Empty internal frame: unavailable fractions/score.
4. `001`, `NA`, `null`, one space, `""`: first four strings; final field missing.
5. `1e309`, `1e-9999`, `NaN`, ` 2`, `1,000`: invalid with range/underflow/grammar reasons; `0e-9999` valid zero. Two `1e308`: valid 2; min/max/median 1e308; mean and sample std null `numeric_overflow`.
6. `-1e308,1e308`: mean 0; median/Q1/Q3 and std null when specified intermediate overflows. Check exact statuses/nulls.
