import json

import pandas as pd
import pytest

from app import DashboardState, accept_candidate, request_replacement, resolve_replacement, create_preview, apply_preview, undo, request_reset, resolve_reset, set_acknowledgement, set_numeric, prepare_csv, prepare_json, set_draft
from datalens.cleaning import Operation

RAW = b'id,value\n001, NA \n001, NA \n002, \n'
OPS = (Operation('trim', (1,)), Operation('replace_tokens', (1,), ('NA',)))


def loaded(raw=RAW):
    state = DashboardState()
    request_replacement(state, raw, 'fixture.csv')
    return state


def test_preview_apply_undo_reset_and_exports():
    s = loaded()
    original = s.source.frame.copy(deep=True)
    set_draft(s, OPS)
    create_preview(s)
    assert s.preview.candidate_profile.missing_count == 3
    pd.testing.assert_frame_equal(s.working, original)
    assert apply_preview(s)
    assert json.loads(prepare_json(s))['dataset']['missing_cell_count'] == 3
    assert undo(s)
    pd.testing.assert_frame_equal(s.working, original)
    assert not undo(s)
    create_preview(s)
    apply_preview(s)
    request_reset(s)
    resolve_reset(s, False)
    assert s.working.iloc[:, 1].isna().all()
    request_reset(s)
    resolve_reset(s, True)
    pd.testing.assert_frame_equal(s.working, original)
    pd.testing.assert_frame_equal(s.source.frame, original)
    assert not s.history and s.undo_snapshot is None and s.preview is None


def test_collision_acknowledgement_lifecycle_and_summary():
    s = loaded(b"=x,'=x\n A ,=1+1\n")
    set_draft(s, (Operation('trim', (0,)),))
    create_preview(s)
    before = s.working.copy(deep=True)
    with pytest.raises(ValueError):
        apply_preview(s)
    pd.testing.assert_frame_equal(s.working, before)
    assert not s.history and s.undo_snapshot is None
    set_acknowledgement(s, True)
    assert apply_preview(s)
    with pytest.raises(ValueError):
        prepare_csv(s)
    report = json.loads(prepare_json(s))
    assert report['export_safety']['escaped_cell_count'] == 1
    assert report['export_safety']['csv_available'] is False
    assert undo(s) and s.acknowledged
    request_reset(s)
    resolve_reset(s, True)
    assert s.acknowledged
    set_acknowledgement(s, False)
    set_draft(s, (Operation('trim', (0,)),))
    create_preview(s)
    with pytest.raises(ValueError):
        apply_preview(s)
    set_acknowledgement(s, True)
    apply_preview(s)
    old_identity = s.identity
    request_replacement(s, s.source.source_bytes, 'same.csv')
    resolve_replacement(s, False)
    assert s.identity == old_identity and s.acknowledged
    request_replacement(s, s.source.source_bytes, 'same.csv')
    resolve_replacement(s, True)
    assert s.identity != old_identity and not s.acknowledged


def test_stale_draft_noop_invalid_replacement_and_isolation():
    s = loaded()
    set_draft(s, OPS)
    create_preview(s)
    stale = s.preview
    set_draft(s, (Operation('trim', (0,)),))
    s.preview = stale
    with pytest.raises(ValueError):
        apply_preview(s)
    set_draft(s, ())
    create_preview(s)
    assert not apply_preview(s)
    assert not s.history and s.undo_snapshot is None
    with pytest.raises(ValueError):
        request_replacement(s, b'bad', 'bad.csv')
    assert s.source.source_bytes == RAW
    other = loaded()
    set_draft(s, OPS)
    create_preview(s)
    apply_preview(s)
    assert other.working.iloc[0, 1] == ' NA '
    set_numeric(s, (1,))
    report = json.loads(prepare_json(s))
    assert report['policies']['numeric_column_positions'] == [1]
    assert report['columns'][1]['numeric']['missing_count'] == 3


def test_failure_after_core_apply_is_atomic(monkeypatch):
    s = loaded()
    set_draft(s, OPS)
    create_preview(s)
    before = s.working.copy(deep=True)
    def fail(_):
        raise RuntimeError('injected failure')
    monkeypatch.setattr('app.profile_frame',fail)
    with pytest.raises(RuntimeError):
        apply_preview(s)
    pd.testing.assert_frame_equal(s.working,before)
    assert s.revision == 0 and not s.history and s.undo_snapshot is None


def test_stale_identity_revision_and_collision_change():
    s = loaded()
    set_draft(s,OPS)
    create_preview(s)
    s.preview_identity = 'another-upload'
    with pytest.raises(ValueError): apply_preview(s)
    create_preview(s)
    s.revision += 1
    with pytest.raises(ValueError): apply_preview(s)
    s = loaded(b"=x,'=x\n A ,B\n")
    set_draft(s,(Operation('trim',(0,)),))
    create_preview(s)
    set_acknowledgement(s,True)
    from datalens.csv_io import preflight_csv_export
    s.safety = preflight_csv_export(('ordinary','headers'))
    with pytest.raises(ValueError): apply_preview(s)
    assert not s.acknowledged and not s.history


def test_export_refresh_and_repeated_order_sensitive_batch():
    s = loaded(b'value\n NA \n')
    set_numeric(s,(0,))
    original_csv, original_json = prepare_csv(s), prepare_json(s)
    set_draft(s,(Operation('replace_tokens',(0,),('NA',)),Operation('trim',(0,))))
    create_preview(s)
    assert prepare_csv(s) == original_csv and prepare_json(s) == original_json
    apply_preview(s)
    assert s.working.iloc[0,0] == 'NA'
    assert prepare_csv(s) != original_csv
    create_preview(s)
    apply_preview(s)
    assert pd.isna(s.working.iloc[0,0])
    assert json.loads(prepare_json(s))['dataset']['missing_cell_count'] == 1
    undo(s)
    assert s.working.iloc[0,0] == 'NA'
    request_reset(s)
    resolve_reset(s,True)
    assert prepare_csv(s) == original_csv and prepare_json(s) == original_json


def test_numeric_boundaries_in_current_report():
    s = loaded(b'value\n1e309\n1e-9999\nNaN\n 2\n"1,000"\n0e-9999\n')
    set_numeric(s,(0,))
    result = json.loads(prepare_json(s))['columns'][0]['numeric']
    assert (result['valid_count'],result['invalid_count'],result['missing_count']) == (1,5,0)
    assert result['statistics']['mean'] == {'value':0.0,'status':'ok'}
    s = loaded(b'value\n-1e308\n1e308\n')
    set_numeric(s,(0,))
    result = json.loads(prepare_json(s))['columns'][0]['numeric']['statistics']
    assert result['mean'] == {'value':0.0,'status':'ok'}
    for name in ('median','q1','q3','sample_std'):
        assert result[name] == {'value':None,'status':'numeric_overflow'}
