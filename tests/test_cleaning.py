from __future__ import annotations

import pandas as pd

from datalens.cleaning import Operation, apply_cleaning, preview_cleaning, reset_cleaning, undo_cleaning


def data() -> pd.DataFrame:
    return pd.DataFrame({"id": pd.array(["001", "001", "002"], dtype="string"),
                         "value": pd.array([" NA ", " NA ", " "], dtype="string")})


def test_ordered_preview_apply_undo_reset_preserves_source() -> None:
    source = data()
    before = source.copy(deep=True)
    operations = (Operation("trim", (1,)), Operation("replace_tokens", (1,), ("NA",)))
    preview = preview_cleaning(source, operations, 0)
    assert [item.changed_cell_count for item in preview.transformations] == [3, 2]
    assert preview.baseline_profile.row_count == 3
    assert preview.baseline_profile.missing_count == 0
    assert preview.baseline_profile.distinct_row_count == 2
    assert preview.baseline_quality.score == 100 * (1 + 2 / 3) / 2
    assert preview.candidate.iloc[:, 1].isna().all()
    assert preview.candidate_profile.missing_count == 3
    assert preview.candidate_quality.completeness == 0.5
    assert preview.candidate_profile.duplicate_count == 1
    assert preview.candidate_quality.uniqueness == 2 / 3
    assert preview.candidate_quality.score == 100 * (0.5 + 2 / 3) / 2
    applied = apply_cleaning(source, preview, 0, None)
    assert applied.frame.iloc[:, 1].isna().all()
    undone = undo_cleaning(applied.frame, applied.undo)
    pd.testing.assert_frame_equal(undone.frame, source)
    reset = reset_cleaning(applied.frame, source, revision=2)
    pd.testing.assert_frame_equal(reset.frame, source)
    pd.testing.assert_frame_equal(source, before)


def test_drop_duplicates_keeps_first_and_is_idempotent() -> None:
    source = data()
    op = (Operation("drop_duplicates", None),)
    candidate = preview_cleaning(source, op, 4).candidate
    assert list(candidate["id"]) == ["001", "002"]
    assert preview_cleaning(candidate, op, 5).transformations[0].removed_row_count == 0
    reset = reset_cleaning(candidate, source, revision=6)
    pd.testing.assert_frame_equal(reset.frame, source)


def test_stale_preview_is_rejected_without_mutation() -> None:
    source = data()
    preview = preview_cleaning(source, (Operation("trim", (1,)),), 2)
    result = apply_cleaning(source, preview, 3, None)
    assert not result.applied
    pd.testing.assert_frame_equal(source, data())


def test_operation_order_and_repeated_explicit_batch_are_deterministic() -> None:
    source = pd.DataFrame({"value": pd.array([" NA "], dtype="string")})
    reverse = (Operation("replace_tokens", (0,), ("NA",)), Operation("trim", (0,)))
    first = preview_cleaning(source, reverse, 0)
    assert first.candidate.iloc[0, 0] == "NA"
    assert [item.changed_cell_count for item in first.transformations] == [0, 1]
    second = preview_cleaning(first.candidate, reverse, 1)
    assert pd.isna(second.candidate.iloc[0, 0])
    again = preview_cleaning(source, reverse, 0)
    pd.testing.assert_frame_equal(first.candidate, again.candidate)
    assert first.transformations == again.transformations


def test_noop_batch_creates_no_undo_snapshot() -> None:
    source = pd.DataFrame({"value": pd.array(["already-trimmed"], dtype="string")})
    preview = preview_cleaning(source, (Operation("trim", (0,)),), 7)
    result = apply_cleaning(source, preview, 7, None)
    assert not result.applied and result.undo is None and result.transformations == ()


def test_invalid_operations_are_rejected_without_mutating_input() -> None:
    source = data()
    before = source.copy(deep=True)
    invalid = (Operation("unknown", (0,)), Operation("trim", (9,)),
               Operation("trim", (1, 1)), Operation("replace_tokens", (1,), ()),
               Operation("drop_duplicates", (0,)))
    for operation in invalid:
        try:
            preview_cleaning(source, (operation,), 0)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid operation was accepted")
    pd.testing.assert_frame_equal(source, before)


def test_second_undo_is_a_noop() -> None:
    source = data()
    preview = preview_cleaning(source, (Operation("trim", (1,)),), 0)
    applied = apply_cleaning(source, preview, 0, None)
    first = undo_cleaning(applied.frame, applied.undo, applied.transformations)
    second = undo_cleaning(first.frame, first.undo, first.transformations)
    pd.testing.assert_frame_equal(first.frame, source)
    pd.testing.assert_frame_equal(second.frame, source)
    assert second.undo is None
