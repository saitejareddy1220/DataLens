"""Local Streamlit dashboard. Processing stays in the pure datalens core."""
from __future__ import annotations

from dataclasses import dataclass, field
from html import escape
import itertools
import json
from pathlib import PurePosixPath
from uuid import uuid4

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from datalens.cleaning import Operation, apply_cleaning, preview_cleaning, undo_cleaning, reset_cleaning
from datalens.csv_io import parse_csv, preflight_csv_export, export_safe_csv, summarize_export_safety
from datalens.profiling import profile_frame, profile_numeric_column
from datalens.quality import score_quality, display_score
from datalens.reporting import build_aggregate_report, serialize_aggregate_report
from datalens.sample import generate_sample

PAGES = ('Overview', 'Columns', 'Clean data', 'Downloads')
WARNING = ('CSV download is unavailable because protected column names would collide. '
           'JSON is a summary, not a data backup. If this session ends, your cleaning changes cannot be recovered.')
ACK = 'I understand there is no recovery download for this dataset and choose to apply changes in this session.'
OPERATIONS = ('trim', 'replace_tokens', 'drop_duplicates')
OP_LABELS = {'trim': 'Trim', 'replace_tokens': 'Replace tokens', 'drop_duplicates': 'Remove duplicates'}
PREVIEW_METRIC_COLUMN_CONFIG = {
    'Metric': st.column_config.TextColumn('Metric', width=260),
    'Current': st.column_config.TextColumn('Current', width=120),
    'After apply': st.column_config.TextColumn('After apply', width=120),
}


@dataclass
class DashboardState:
    identity: str = ''
    name: str = ''
    synthetic: bool = False
    source: object = None
    working: object = None
    revision: int = 0
    history: tuple = ()
    undo_snapshot: object = None
    profile: object = None
    quality: object = None
    safety: object = None
    acknowledgement: object = None
    draft: tuple = ()
    preview: object = None
    preview_identity: str = ''
    numeric_positions: tuple = ()
    numeric_profiles: dict = field(default_factory=dict)
    inspected: int = 0
    pending: object = None
    reset_pending: bool = False
    downloads: dict = field(default_factory=dict)

    @property
    def acknowledged(self):
        return self.acknowledgement == (self.identity, self.safety.header_collision_positions) if self.safety else False


def accept_candidate(state, candidate):
    parsed, name, synthetic, safety, profile, quality = candidate
    fresh = DashboardState(identity=uuid4().hex, name=name, synthetic=synthetic, source=parsed,
                           working=parsed.frame.copy(deep=True), safety=safety, profile=profile, quality=quality)
    state.__dict__.update(fresh.__dict__)


def request_replacement(state, raw, name, synthetic=False):
    parsed = parse_csv(raw)
    safety = preflight_csv_export(parsed.headers)
    # Prepare every fallible part before changing accepted state.
    candidate = (parsed, name, synthetic, safety, profile_frame(parsed.frame), score_quality(parsed.frame))
    if state.history:
        state.pending = candidate
    else:
        accept_candidate(state, candidate)


def resolve_replacement(state, confirmed):
    if state.pending is None:
        raise ValueError('No replacement is pending.')
    candidate = state.pending
    if confirmed:
        accept_candidate(state, candidate)
    else:
        state.pending = None


def set_draft(state, operations):
    operations = tuple(operations)
    if operations != state.draft:
        state.draft = operations
        state.preview = None


def create_preview(state):
    candidate = preview_cleaning(state.working, state.draft, state.revision)
    state.preview = candidate
    state.preview_identity = state.identity


def set_acknowledgement(state, checked):
    state.acknowledgement = (state.identity, state.safety.header_collision_positions) if checked else None


def set_numeric(state, positions):
    positions = tuple(sorted(set(positions)))
    if positions != state.numeric_positions:
        profiles = {p: profile_numeric_column(state.working, p) for p in positions}
        state.numeric_positions, state.numeric_profiles = positions, profiles
        state.downloads.clear()


def _commit_frame(state, frame, history, undo_snapshot, revision):
    profile, quality = profile_frame(frame), score_quality(frame)
    numeric = {p: profile_numeric_column(frame, p) for p in state.numeric_positions}
    state.working, state.history, state.undo_snapshot = frame, history, undo_snapshot
    state.revision, state.profile, state.quality = revision, profile, quality
    state.numeric_profiles = numeric
    state.preview = None
    state.downloads.clear()


def apply_preview(state):
    preview = state.preview
    if (preview is None or state.preview_identity != state.identity or
            preview.revision != state.revision or preview.operations != state.draft):
        raise ValueError('Preview is stale. Preview the current operations again.')
    safety = preflight_csv_export(state.source.headers)
    if safety != state.safety:
        state.safety = safety
        state.acknowledgement = None
    if not safety.csv_available and not state.acknowledged:
        raise ValueError('Acknowledge the recovery limitation before Apply.')
    result = apply_cleaning(state.working, preview, state.revision, state.undo_snapshot, state.history)
    if result.applied:
        _commit_frame(state, result.frame, result.transformations, result.undo, result.revision)
    return result.applied


def undo(state):
    if state.undo_snapshot is None:
        return False
    result = undo_cleaning(state.working, state.undo_snapshot, state.history)
    _commit_frame(state, result.frame, result.transformations, None, state.revision + 1)
    return True


def request_reset(state):
    state.reset_pending = True


def resolve_reset(state, confirmed):
    if not state.reset_pending:
        raise ValueError('No reset is pending.')
    if confirmed:
        result = reset_cleaning(state.working, state.source.frame, state.revision, state.history)
        _commit_frame(state, result.frame, (), None, result.revision)
        state.draft = ()
    state.reset_pending = False


def prepare_csv(state):
    # Never serve a cached CSV without rechecking the current headers.
    if not preflight_csv_export(state.source.headers).csv_available:
        raise ValueError('CSV download is blocked by protected column collisions.')
    if 'csv' not in state.downloads:
        state.downloads['csv'] = export_safe_csv(state.working, state.source.headers).data
    return state.downloads['csv']


def prepare_json(state):
    if 'json' not in state.downloads:
        report = build_aggregate_report(state.profile, state.quality, state.numeric_positions,
                                        state.numeric_profiles, state.history,
                                        summarize_export_safety(state.working, state.source.headers))
        state.downloads['json'] = serialize_aggregate_report(report)
    return state.downloads['json']


def short(value):
    value = str(value)
    return value if len(value) <= 200 else value[:188] + '…[truncated]'


def _bounded_chart_label(value, rank=None):
    value = str(value)
    prefix = f'{rank} · ' if rank is not None else ''
    available = 200 - len(prefix)
    if len(value) > available:
        value = value[:available-12] + '…[truncated]'
    return prefix + value


def column_label(state, position):
    # Widget labels may interpret Markdown; use positional labels only.
    return f'Column {position + 1}'


def display_frame(frame):
    # Quoted text makes literal "Missing" and whitespace distinct from the sentinel.
    return pd.DataFrame({short(f'{p+1} · {name}'):
                         ['Missing (empty field)' if pd.isna(v) else short(json.dumps(v, ensure_ascii=False))
                          for v in frame.iloc[:100, p].tolist()]
                         for p, name in enumerate(frame.columns)})


def show_preview(frame):
    st.caption('First 100 rows • Text is quoted; Missing (empty field) denotes the missing sentinel.')
    st.dataframe(display_frame(frame), hide_index=True, height=230)


def chart(labels, counts, axis, ranks=False):
    safe_labels = [escape(_bounded_chart_label(label, i+1 if ranks else None)) for i, label in enumerate(labels)]
    tick_labels = [str(i+1) for i in range(len(labels))] if ranks else safe_labels
    y_positions = list(range(len(labels)))
    figure = go.Figure(go.Bar(x=counts, y=y_positions, orientation='h', marker_color='#008A87',
                             customdata=safe_labels, hovertemplate='%{customdata}: %{x}<extra></extra>'))
    figure.update_layout(height=max(250, min(900, len(labels)*24+65)), margin=dict(l=0,r=10,t=10,b=20),
                         font=dict(family='sans-serif',size=14,color='#0F172A'),
                         paper_bgcolor='#FFFFFF', plot_bgcolor='#FFFFFF', xaxis_title=axis,
                         yaxis=dict(tickvals=y_positions, ticktext=tick_labels,
                                    autorange='reversed', automargin=True))
    st.plotly_chart(figure, config={'displayModeBar': False}, theme=None)
    return figure


def metric_rows(profile, quality):
    return {'Rows': profile.row_count, 'Columns': profile.column_count, 'Cells': profile.cell_count,
            'Missing cells': profile.missing_count,
            'Missing fraction': 'Unavailable' if profile.missing_fraction is None else f'{profile.missing_fraction:.6g}',
            'Distinct full rows': profile.distinct_row_count, 'Repeated rows': profile.duplicate_count,
            'Completeness and uniqueness score': display_score(quality.score) or 'Unavailable'}


def collision_warning(state):
    if not state.safety.csv_available:
        st.warning(WARNING)
        st.text('Affected columns: ' + ', '.join(str(p+1) for p in state.safety.header_collision_positions))
        st.caption('Continue read-only with Overview or Columns, or choose another CSV in the sidebar.')


def overview(state):
    p, q = state.profile, state.quality
    for container, label, value in zip(st.columns(3), ('Rows','Columns','Missing cells'),
                                      (f'{p.row_count:,}', p.column_count, f'{p.missing_count:,} · {p.missing_fraction:.1%}' if p.missing_fraction is not None else 'Unavailable')):
        with container.container(border=True): st.metric(label, value)
    with st.container(border=True):
        left, right = st.columns([1,1])
        left.subheader('Completeness and uniqueness score')
        left.text(f'Completeness {q.completeness:.1%} • Row uniqueness {q.uniqueness:.1%}' if q.completeness is not None else 'Unavailable')
        right.metric('Score / 100', display_score(q.score) or 'Unavailable', label_visibility='collapsed')
        right.caption('Measures completeness and repeated rows, not whether values are correct.')
        with st.expander('How this score is calculated'):
            st.text('C = (cells − missing cells) / cells; U = distinct full rows / rows. Score = 100 × (0.5C + 0.5U). If C = 0, score = 0. Empty datasets are unavailable. Dimensions are not rounded before calculation.')
            st.text(f'Completeness: {q.completeness_numerator}/{q.completeness_denominator}; uniqueness: {q.uniqueness_numerator}/{q.uniqueness_denominator}.')
            st.text(f'Cells: {p.cell_count:,} • Distinct full rows: {p.distinct_row_count:,}')
    left, right = st.columns([1.4,1])
    with left.container(border=True):
        st.subheader('Missing values by column')
        chart([f'{c.position+1} · {c.name}' for c in p.columns], [c.missing_count for c in p.columns], 'Missing cells')
    with right.container(border=True):
        st.subheader('Repeated rows')
        st.metric('Exact duplicates', p.duplicate_count, label_visibility='collapsed')
        st.text('Exact duplicates beyond the first occurrence.')
        st.button('Review cleaning options', on_click=lambda: st.session_state.update(page='Clean data'))
    st.subheader('Data preview')
    show_preview(state.working)


def columns_page(state):
    positions = list(range(len(state.source.headers)))
    state.inspected = st.selectbox('Column to inspect', positions, index=state.inspected,
                                  format_func=lambda p: column_label(state,p), key='inspect', persist_state='session')
    st.text(f'{state.inspected+1} · {short(state.source.headers[state.inspected])}')
    st.caption('Text (stored as string)')
    c = state.profile.columns[state.inspected]
    for box, label, value in zip(st.columns(3), ('Present','Missing','Distinct values'), (c.nonmissing_count,c.missing_count,c.distinct_count)):
        with box.container(border=True): st.metric(label,value)
    left, right = st.columns(2)
    with left.container(border=True):
        st.subheader('Most common values')
        st.caption('Top 10 at most • Missing entries excluded • Ties retain first occurrence')
        chart([json.dumps(v, ensure_ascii=False) for v,n in c.top_values], [n for v,n in c.top_values], 'Rows', ranks=True)
    with right.container(border=True):
        st.subheader('Numeric analysis (derived)')
        st.text('Choose columns to analyze. Stored text stays unchanged.')
        selected = st.multiselect('Numeric columns', positions, default=list(state.numeric_positions),
                                  format_func=lambda p: column_label(state,p), key='numeric', persist_state='session')
        set_numeric(state, selected)
        for position, result in state.numeric_profiles.items():
            st.text(f'{position+1} · {short(state.source.headers[position])}')
            st.caption(f'{result.valid_count:,} valid · {result.invalid_count:,} invalid · {result.missing_count:,} missing')
            labels = {'min':'Minimum','max':'Maximum','mean':'Mean','median':'Median','std':'Sample standard deviation','q1':'Q1','q3':'Q3'}
            st.dataframe(pd.DataFrame([{'Statistic':labels[name], 'Value':f'{value.value:.6g}' if value.value is not None else f'Unavailable ({value.status})'} for name,value in result.statistics]), hide_index=True)
            if result.invalid_reasons: st.text('Invalid reasons: ' + ', '.join(f'{reason}: {n}' for reason,n in result.invalid_reasons))
        with st.expander('Numeric interpretation and unavailable results'):
            st.text('Explicit ASCII decimal interpretation only, without trimming. Binary64 precision applies. Non-finite conversion and nonzero underflow are excluded. Statistics may be unavailable: no_valid_values, insufficient_values or numeric_overflow. Sample standard deviation uses ddof=1; quartiles use linear interpolation.')


def clean_page(state):
    st.info('Changes live only in this session. Your original data stays unchanged. Downloaded CSV does not restore session history.')
    collision_warning(state)
    with st.container(border=True):
        st.subheader('1. Choose operations')
        positions = list(range(len(state.source.headers)))
        for p, name in enumerate(state.source.headers): st.text(f'{p+1} · {short(name)}')
        trim = st.checkbox('Trim surrounding whitespace', key='trim', persist_state='session')
        trim_cols = st.multiselect('Columns to trim', positions, format_func=lambda p: column_label(state,p), key='trim_cols', persist_state='session')
        replace = st.checkbox('Replace exact tokens with missing', key='replace', persist_state='session')
        with st.expander('Token replacement settings'):
            token_cols = st.multiselect('Columns for token replacement', positions, format_func=lambda p: column_label(state,p), key='token_cols', persist_state='session')
            tokens_text = st.text_area('Tokens as a JSON string list', value='[]', key='tokens', persist_state='session',
                                      help='Example: ["NA", " "]. Spaces and escaped newlines are literal; empty strings are not allowed.')
        drop = st.checkbox('Remove exact duplicate rows', key='drop', persist_state='session')
        st.caption('Keeps the first occurrence')
        order = st.selectbox('Run order', list(itertools.permutations(OPERATIONS)),
                             format_func=lambda order: ' → '.join(OP_LABELS[x] for x in order), key='order', persist_state='session')
        st.caption('Unchecked operations are skipped.')
        valid = True
        tokens = []
        if replace:
            try:
                tokens = json.loads(tokens_text)
                if not isinstance(tokens,list) or not tokens or any(not isinstance(t,str) or not t for t in tokens): raise ValueError()
            except (ValueError, TypeError):
                valid = False
                st.error('Enter a JSON list of nonempty literal strings.')
        if (trim and not trim_cols) or (replace and not token_cols):
            valid = False
            st.info('Select columns for each enabled cell operation.')
        operations = {'trim': Operation('trim',tuple(trim_cols)), 'replace_tokens': Operation('replace_tokens',tuple(token_cols),tuple(tokens) if valid else ()), 'drop_duplicates':Operation('drop_duplicates',None)}
        enabled = {'trim':trim,'replace_tokens':replace,'drop_duplicates':drop}
        set_draft(state, tuple(operations[name] for name in order if enabled[name]) if valid else ())
        if st.button('Preview changes', disabled=not valid):
            create_preview(state)
    with st.container(border=True):
        st.subheader('2. Review preview')
        candidate = state.preview
        if candidate:
            st.success('Preview ready · Not yet applied')
            for item in candidate.transformations:
                st.text(f'{OP_LABELS[item.operation]}: {item.changed_cell_count} cells changed; {item.removed_row_count} rows removed')
        current = metric_rows(state.profile,state.quality)
        after = metric_rows(candidate.candidate_profile,candidate.candidate_quality) if candidate else {}
        preview_metrics = pd.DataFrame(
            [{'Metric':k,'Current':str(v),'After apply':str(after.get(k,'—'))}
             for k,v in current.items()]
        )
        st.dataframe(
            preview_metrics,
            hide_index=True,
            width='stretch',
            column_config=PREVIEW_METRIC_COLUMN_CONFIG,
        )
        st.caption('Preview does not change your data.')
        if not state.safety.csv_available:
            checked = st.checkbox(ACK, value=state.acknowledged, key=acknowledgement_widget_key(state), persist_state='session')
            set_acknowledgement(state,checked)
        change = candidate is not None and any(t.changed_cell_count or t.removed_row_count for t in candidate.transformations)
        if st.button('Apply changes', type='primary', disabled=not change or (not state.safety.csv_available and not state.acknowledged)):
            apply_preview(state)
            st.rerun()
    with st.container(border=True):
        st.subheader('Session controls')
        a,b = st.columns(2)
        if a.button('Undo last Apply', disabled=state.undo_snapshot is None):
            undo(state)
            st.rerun()
        if b.button('Reset to original'):
            request_reset(state)
            st.rerun()
        st.caption('One undo step. Reset requires confirmation.')
    with st.expander('Preview data · First 100 rows'):
        if state.preview: show_preview(state.preview.candidate)
        else: st.text('Preview changes to inspect a candidate.')


def downloads_page(state):
    st.info('Session only. Download before leaving. Session loss cannot be recovered.')
    collision_warning(state)
    safety = summarize_export_safety(state.working,state.source.headers)
    left,right = st.columns(2)
    with left.container(border=True):
        st.subheader('Protected CSV')
        st.text('Your data with spreadsheet protection applied.')
        st.metric('Escaped headers',safety.escaped_header_count)
        st.metric('Escaped cells',safety.escaped_cell_count)
        st.text('When protection is needed, apostrophe prefixes change exported text, including negative-looking numbers. Your working values stay unchanged.')
        if safety.csv_available:
            st.download_button('Download protected CSV', prepare_csv(state), file_name='datalens-protected.csv', mime='text/csv', type='primary')
        else: st.button('Download protected CSV',disabled=True)
    with right.container(border=True):
        st.subheader('Aggregate JSON report')
        st.text('Summary metrics, numeric analysis and cleaning counts.')
        st.markdown('- No raw rows\n- No column names or category values\n- No replacement tokens')
        st.download_button('Download JSON report',prepare_json(state),file_name='datalens-report.json',mime='application/json')
    with st.container(border=True):
        st.subheader('What these downloads preserve')
        st.text('CSV preserves exported values, but is not a lossless session backup and does not restore undo history.')
        st.text('JSON is a summary, not a data backup. It cannot restore your dataset.')
    with st.expander('Spreadsheet protection details'):
        st.text('Headers and cells with formula prefixes or control characters receive an apostrophe. Protected header collisions block CSV; names are never silently changed. Spreadsheet compatibility is not universal.')


WIDGET_KEYS = ('inspect','numeric','trim','trim_cols','replace','token_cols','tokens','drop','order')


def clear_dataset_widgets():
    for key in WIDGET_KEYS: st.session_state.pop(key,None)
    for key in tuple(st.session_state):
        if key.startswith('ack_'): st.session_state.pop(key,None)


def acknowledgement_widget_key(state):
    """Keep a collision acknowledgement attached to one accepted dataset."""
    return f'ack_{state.identity}'


def main():
    st.set_page_config(page_title='DataLens', page_icon='📊', layout='wide')
    # SEC-M5-01: this is a supported native control, not CSS hiding.
    st.set_option('client.disableDataExport', True)
    if 'model' not in st.session_state: st.session_state.model = DashboardState()
    state = st.session_state.model
    with st.sidebar:
        st.title('▥ DataLens')
        st.caption('Local CSV workspace')
        page = st.radio('Navigation', PAGES, key='page', label_visibility='collapsed')
        st.divider()
        upload = st.file_uploader('Choose CSV',type=['csv'],key='upload')
        st.caption('UTF-8 • Up to 10 MiB')
        # Native uploader file_id identifies a user event, rather than hashing content.
        event = upload.file_id if upload is not None else None
        if event != st.session_state.get('upload_event'):
            st.session_state.upload_event = event
            if upload is not None:
                try:
                    previous = state.identity
                    request_replacement(state,upload.getvalue(),PurePosixPath(upload.name.replace('\\','/')).name)
                    if state.identity != previous: clear_dataset_widgets()
                except ValueError as error:
                    st.error(str(error))
        if st.button('Load sample'):
            previous = state.identity
            request_replacement(state,generate_sample(),'Synthetic sample',True)
            if state.identity != previous: clear_dataset_widgets()
        st.divider()
        st.caption('Local processing only. Session only. Download before leaving.')
    if state.pending:
        st.warning('Replace this dataset and discard applied changes and undo history? Download first if available. JSON is not a backup.')
        a,b=st.columns(2)
        if a.button('Confirm replacement'):
            resolve_replacement(state,True)
            clear_dataset_widgets()
            st.rerun()
        if b.button('Cancel replacement'):
            resolve_replacement(state,False)
            st.rerun()
    if state.reset_pending:
        st.warning('Reset to the original dataset? Applied changes and undo history will be discarded. Download first if available.')
        a,b=st.columns(2)
        if a.button('Confirm reset'):
            resolve_reset(state,True)
            for key in WIDGET_KEYS:
                if key not in ('ack','numeric','inspect'): st.session_state.pop(key,None)
            st.rerun()
        if b.button('Cancel reset'):
            resolve_reset(state,False)
            st.rerun()
    titles = {'Overview':('Understand your dataset','Review missing values and repeated rows before making changes.'),
              'Columns':('Explore your columns','Inspect values and choose numeric analysis without changing stored text.'),
              'Clean data':('Preview before you apply','Choose changes, review their impact, then apply them to a working copy.'),
              'Downloads':('Take your results with you','Download your data or a summary report from the current working copy.')}
    st.title(titles[page][0])
    st.caption(titles[page][1])
    if state.source is None:
        st.info('Choose a CSV or load the synthetic sample to begin. Data and changes stay only in this local session.')
        return
    st.text(f'{short(state.name)} • {"Working copy" if state.history else "Original data"}')
    {'Overview':overview,'Columns':columns_page,'Clean data':clean_page,'Downloads':downloads_page}[page](state)
    st.divider()
    st.caption('DataLens • Local CSV workspace')


if __name__ == '__main__':
    main()
