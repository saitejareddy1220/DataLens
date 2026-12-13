import json
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from app import DashboardState, request_replacement, display_frame, short, ACK, acknowledgement_widget_key, resolve_replacement


def button(at, label):
    return next(b for b in at.button if b.label == label)


def start(raw=b'name,value\n A ,B\n'):
    at = AppTest.from_file('../app.py', default_timeout=20)
    state = DashboardState()
    request_replacement(state,raw,'synthetic.csv')
    at.session_state['model'] = state
    at.run()
    assert not at.exception
    return at


def page(at, value):
    at.radio[0].set_value(value).run()
    assert not at.exception


def test_empty_sample_navigation_and_numeric_persistence():
    at = AppTest.from_file('../app.py').run()
    assert not at.exception and not at.get('download_button')
    button(at,'Load sample').click().run()
    assert at.session_state['model'].profile.row_count == 12
    page(at,'Columns')
    at.multiselect(key='numeric').set_value([2]).run()
    assert not at.exception
    page(at,'Overview')
    page(at,'Columns')
    assert at.multiselect(key='numeric').value == [2]
    assert at.session_state['model'].numeric_positions == (2,)
    for p in ('Clean data','Downloads','Overview'):
        page(at,p)
    assert at.session_state['model'].profile.missing_count == 3


@pytest.mark.parametrize('collision',[False,True])
def test_rendered_cleaning_acknowledgement_and_history(collision):
    at = start(b"=x,'=x\n A ,B\n" if collision else b'name,value\n A ,B\n')
    page(at,'Clean data')
    assert bool(at.warning) == collision
    at.checkbox(key='trim').check().run()
    at.multiselect(key='trim_cols').set_value([0]).run()
    button(at,'Preview changes').click().run()
    assert at.session_state['model'].working.iloc[0,0] == ' A '
    if collision:
        assert button(at,'Apply changes').disabled
        ack_key = acknowledgement_widget_key(at.session_state.model)
        assert not at.checkbox(key=ack_key).value
        at.checkbox(key=ack_key).check().run()
    assert not button(at,'Apply changes').disabled
    button(at,'Apply changes').click().run()
    assert not at.exception
    assert at.session_state['model'].working.iloc[0,0] == 'A'
    page(at,'Downloads')
    assert len(at.get('download_button')) == (1 if collision else 2)
    page(at,'Clean data')
    if collision: assert at.checkbox(key=acknowledgement_widget_key(at.session_state.model)).value and at.warning
    button(at,'Undo last Apply').click().run()
    assert at.session_state['model'].working.iloc[0,0] == ' A '
    assert button(at,'Undo last Apply').disabled
    button(at,'Preview changes').click().run()
    button(at,'Apply changes').click().run()
    button(at,'Reset to original').click().run()
    button(at,'Cancel reset').click().run()
    assert at.session_state['model'].working.iloc[0,0] == 'A'
    button(at,'Reset to original').click().run()
    button(at,'Confirm reset').click().run()
    assert at.session_state['model'].working.iloc[0,0] == ' A '
    assert not at.checkbox(key='trim').value
    if collision: assert at.checkbox(key=acknowledgement_widget_key(at.session_state.model)).value


def test_cleaning_preview_table_assigns_room_for_full_metric_labels():
    at = start(b"=x,'=x\n A ,B\n")
    page(at,'Clean data')
    table = at.dataframe[0]
    assert list(table.value.columns) == ['Metric', 'Current', 'After apply']
    assert 'Completeness and uniqueness score' in table.value['Metric'].tolist()
    from app import PREVIEW_METRIC_COLUMN_CONFIG
    assert PREVIEW_METRIC_COLUMN_CONFIG['Metric']['width'] == 260
    assert PREVIEW_METRIC_COLUMN_CONFIG['Current']['width'] == 120
    assert PREVIEW_METRIC_COLUMN_CONFIG['After apply']['label'] == 'After apply'
    assert PREVIEW_METRIC_COLUMN_CONFIG['After apply']['width'] == 120


def test_accepted_replacement_resets_persisted_collision_acknowledgement():
    raw = b"=x,'=x\n A ,B\n"
    at = start(raw)
    page(at,'Clean data')
    state = at.session_state.model
    old_key = acknowledgement_widget_key(state)
    at.checkbox(key=old_key).check().run()
    assert state.acknowledged

    state.history = ('trim',)
    old_identity = state.identity
    request_replacement(state,raw,'same.csv')
    assert state.pending is not None
    resolve_replacement(state,True)
    assert state.identity != old_identity and not state.acknowledged
    at.run()

    new_key = acknowledgement_widget_key(at.session_state.model)
    assert new_key != old_key
    assert not at.checkbox(key=new_key).value


def test_bounded_literal_display_and_missing_disambiguation():
    values = ['Missing',None,' ','<b>hello</b>','x'*300] * 30
    frame = pd.DataFrame({'header':pd.array(values,dtype='string')})
    shown = display_frame(frame)
    assert len(shown) == 100
    assert shown.iloc[0,0] != shown.iloc[1,0]
    assert shown.iloc[2,0] == '" "'
    assert shown.iloc[3,0] == '"<b>hello</b>"'
    assert len(shown.iloc[4,0]) == 200 and shown.iloc[4,0].endswith('…[truncated]')


def test_literal_names_never_enter_markdown_or_widget_labels():
    at = start(b'<b>header</b>,=x\n001,=1+1\n')
    for p in ('Overview','Columns','Clean data','Downloads'):
        page(at,p)
        assert all('<b>header</b>' not in x.value for x in at.markdown)
    import streamlit as st
    assert st.get_option('client.disableDataExport') is True


def test_long_top_value_labels_keep_positional_identity_after_truncation():
    frame = pd.DataFrame({'value':pd.array(['x'*220+'A','x'*220+'B'],dtype='string')})
    at = AppTest.from_file('../app.py',default_timeout=20)
    state = DashboardState()
    request_replacement(state,b'value\n'+(b'x'*220)+b'A\n'+(b'x'*220)+b'B\n','long.csv')
    at.session_state['model'] = state
    at.run()
    page(at,'Columns')
    assert state.profile.columns[0].top_values[0][0] != state.profile.columns[0].top_values[1][0]
    from app import chart
    figure = chart(['"' + v + '"' for v,_ in state.profile.columns[0].top_values], [1,1], 'Rows', ranks=True)
    labels = list(figure.data[0].customdata)
    assert len(labels) == 2 and labels[0] != labels[1]
    from app import _bounded_chart_label
    bounded = [_bounded_chart_label('"' + v + '"',i+1) for i,(v,_) in enumerate(state.profile.columns[0].top_values)]
    assert all(len(label) <= 200 for label in bounded)
    assert len(set(figure.data[0].customdata)) == 2
