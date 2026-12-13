"""Copy-based deterministic cleaning and history transitions."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from datalens.profiling import profile_frame
from datalens.quality import score_quality


@dataclass(frozen=True)
class Operation:
    name: str
    column_positions: tuple[int, ...] | None
    tokens: tuple[str, ...] = ()


@dataclass(frozen=True)
class Transformation:
    operation: str
    column_positions: tuple[int, ...] | None
    changed_cell_count: int
    removed_row_count: int


@dataclass(frozen=True)
class CleaningPreview:
    revision: int
    operations: tuple[Operation, ...]
    candidate: pd.DataFrame
    transformations: tuple[Transformation, ...]
    baseline_profile: object
    baseline_quality: object
    candidate_profile: object
    candidate_quality: object


@dataclass(frozen=True)
class HistorySnapshot:
    frame: pd.DataFrame
    transformations: tuple[Transformation, ...]


@dataclass(frozen=True)
class ApplyResult:
    frame: pd.DataFrame
    undo: HistorySnapshot | None
    transformations: tuple[Transformation, ...]
    applied: bool
    revision: int


@dataclass(frozen=True)
class UndoResult:
    frame: pd.DataFrame
    transformations: tuple[Transformation, ...]
    undo: None


@dataclass(frozen=True)
class ResetResult:
    frame: pd.DataFrame
    transformations: tuple[Transformation, ...]
    undo: None
    revision: int
    preview_valid: bool


def _validate(frame: pd.DataFrame, operations: tuple[Operation, ...]) -> None:
    if not isinstance(frame, pd.DataFrame) or any(not isinstance(dtype, pd.StringDtype) for dtype in frame.dtypes):
        raise TypeError("frame must contain nullable string columns")
    for operation in operations:
        if operation.name not in {"trim", "replace_tokens", "drop_duplicates"}:
            raise ValueError("unknown cleaning operation")
        if operation.name == "drop_duplicates":
            if operation.column_positions is not None or operation.tokens:
                raise ValueError("drop_duplicates applies to complete rows")
            continue
        if not operation.column_positions or len(set(operation.column_positions)) != len(operation.column_positions):
            raise ValueError("column positions must be nonempty and unique")
        if any(isinstance(pos, bool) or not isinstance(pos, int) or not 0 <= pos < frame.shape[1]
               for pos in operation.column_positions):
            raise ValueError("column position is outside the frame")
        if operation.name == "replace_tokens" and (not operation.tokens or any(not token for token in operation.tokens)):
            raise ValueError("replacement tokens must be nonempty")
        if operation.name == "trim" and operation.tokens:
            raise ValueError("trim does not accept tokens")


def preview_cleaning(current: pd.DataFrame, operations: tuple[Operation, ...], revision: int) -> CleaningPreview:
    _validate(current, operations)
    candidate = current.copy(deep=True)
    transformations: list[Transformation] = []
    for operation in operations:
        changed = removed = 0
        if operation.name == "drop_duplicates":
            before = len(candidate)
            candidate = candidate.drop_duplicates(keep="first").reset_index(drop=True)
            removed = before - len(candidate)
        else:
            for position in operation.column_positions or ():
                series = candidate.iloc[:, position]
                if operation.name == "trim":
                    values = [pd.NA if pd.isna(v) or v.strip() == "" else v.strip() for v in series.tolist()]
                    changed += sum((pd.isna(old) != pd.isna(new)) or
                                   (not pd.isna(old) and not pd.isna(new) and old != new)
                                   for old, new in zip(series.tolist(), values))
                else:
                    values = [pd.NA if not pd.isna(v) and v in operation.tokens else v for v in series.tolist()]
                    changed += sum(not pd.isna(old) and pd.isna(new) for old, new in zip(series.tolist(), values))
                candidate.iloc[:, position] = pd.array(values, dtype="string")
        transformations.append(Transformation(operation.name, operation.column_positions, changed, removed))
    return CleaningPreview(revision, operations, candidate, tuple(transformations), profile_frame(current),
                           score_quality(current), profile_frame(candidate), score_quality(candidate))


def apply_cleaning(current: pd.DataFrame, preview: CleaningPreview, current_revision: int,
                   undo: HistorySnapshot | None, history: tuple[Transformation, ...] = ()) -> ApplyResult:
    if preview.revision != current_revision or not any(t.changed_cell_count or t.removed_row_count for t in preview.transformations):
        return ApplyResult(current.copy(deep=True), undo, history, False, current_revision)
    verified = preview_cleaning(current, preview.operations, current_revision)
    if verified.transformations != preview.transformations:
        return ApplyResult(current.copy(deep=True), undo, history, False, current_revision)
    try:
        pd.testing.assert_frame_equal(verified.candidate, preview.candidate, check_exact=True)
    except AssertionError:
        return ApplyResult(current.copy(deep=True), undo, history, False, current_revision)
    snapshot = HistorySnapshot(current.copy(deep=True), history)
    new_history = history + preview.transformations
    return ApplyResult(verified.candidate.copy(deep=True), snapshot, new_history, True, current_revision + 1)


def undo_cleaning(current: pd.DataFrame, undo_snapshot: HistorySnapshot | None,
                  transformations: tuple[Transformation, ...] = ()) -> UndoResult:
    if undo_snapshot is None:
        return UndoResult(current.copy(deep=True), transformations, None)
    return UndoResult(undo_snapshot.frame.copy(deep=True), undo_snapshot.transformations, None)


def reset_cleaning(current: pd.DataFrame, source: pd.DataFrame, revision: int,
                   transformations: tuple[Transformation, ...] = ()) -> ResetResult:
    _validate(source, ())
    _validate(current, ())
    return ResetResult(source.copy(deep=True), (), None, revision + 1, False)
