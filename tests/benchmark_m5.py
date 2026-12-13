"""Actual Streamlit-process resource gate; no additional dependencies.

Run with python tests/benchmark_m5.py. Each workload/run starts a fresh
loopback server. A minimal stdlib WebSocket client starts one Streamlit
session; the script renders the same dashboard functions inside that session.
Only synthetic input and aggregate measurement records are written to disk.
"""
from __future__ import annotations

import base64
import gc
import json
import os
from pathlib import Path
import platform
import resource
import socket
import struct
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WORKLOADS = ('tall','wide','unique','long-ascii','long-utf8','lifecycle-duplicates','lifecycle-distinct')


def make(name):
    if name in ('tall','lifecycle-duplicates'):
        return (','.join(f'c{i}' for i in range(10))+'\n'+(','.join([' x ']*10)+'\n')*100_000).encode()
    if name == 'wide':
        row = ','.join(' x ' if i%2 else '' for i in range(200))+'\n'
        return (','.join(f'c{i}' for i in range(200))+'\n'+row*5_000).encode()
    if name == 'unique':
        return ('id,value\n'+''.join(f'id-{i}, {i}\n' for i in range(100_000))).encode()
    if name == 'lifecycle-distinct':
        return (','.join(f'c{i}' for i in range(10))+'\n'+''.join(f'id-{i},'+','.join([' x ']*9)+'\n' for i in range(100_000))).encode()
    char, rows = ('a',159) if name == 'long-ascii' else ('é',79)
    return ('id,value\n'+''.join(f' {i},'+char*65_536+'\n' for i in range(rows))).encode()


def run_session(workload, result_path):
    # Warm imports before measurement; functions below are the production UI/handlers.
    import streamlit as st
    import pandas as pd
    import plotly
    from app import (DashboardState, request_replacement, set_numeric, set_draft, create_preview,
                     apply_preview, prepare_csv, prepare_json, overview, columns_page, clean_page,
                     downloads_page, undo, request_reset, resolve_reset)
    from datalens.cleaning import Operation
    st.set_page_config(layout='wide')
    st.set_option('client.disableDataExport',True)
    raw = make(workload)
    state = DashboardState()
    times = {}
    def measured(name, action):
        start = time.perf_counter()
        action()
        times[name] = time.perf_counter()-start
    def ingest():
        request_replacement(state,raw,'synthetic-benchmark.csv')
        if workload == 'unique': set_numeric(state,(1,))
        overview(state)
        columns_page(state)
    measured('ingest_profile_score_numeric_ui',ingest)
    position = 0 if workload.startswith('long') else 1
    set_draft(state,(Operation('trim',(position,)),))
    measured('preview',lambda:create_preview(state))
    measured('apply',lambda:apply_preview(state))
    # Keep source/current/undo and a fresh transient preview alive during exports.
    measured('preview_with_undo',lambda:create_preview(state))
    measured('csv_export',lambda:prepare_csv(state))
    measured('json_export',lambda:prepare_json(state))
    # Render all remaining native controls with both export buffers live.
    measured('clean_download_ui',lambda:(clean_page(state),downloads_page(state)))
    measured('undo',lambda:undo(state))
    request_reset(state)
    measured('reset',lambda:resolve_reset(state,True))
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    rss_bytes = peak if sys.platform == 'darwin' else peak*1024
    result = {'workload':workload,'pid':os.getpid(),'bytes':len(raw),
              'rows':state.profile.row_count,'columns':state.profile.column_count,
              'seconds':times,'peak_rss_bytes':rss_bytes,
              'python':platform.python_version(),'pandas':pd.__version__,
              'streamlit':st.__version__,'plotly':plotly.__version__,
              'pass':rss_bytes <= 1024**3 and all(t <= 10 for t in times.values())}
    Path(result_path).write_text(json.dumps(result))
    st.success('Synthetic benchmark complete')


def start_session(port):
    from streamlit.proto.BackMsg_pb2 import BackMsg
    connection = socket.create_connection(('127.0.0.1',port),timeout=2)
    key = base64.b64encode(os.urandom(16)).decode()
    request = (f'GET /_stcore/stream HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n'
               f'Origin: http://127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
               f'Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Protocol: streamlit\r\n\r\n')
    connection.sendall(request.encode())
    response = connection.recv(8192)
    if b'101 Switching Protocols' not in response: raise RuntimeError('WebSocket handshake rejected')
    message = BackMsg()
    message.rerun_script.query_string = ''
    payload = message.SerializeToString()
    mask = os.urandom(4)
    size = len(payload)
    header = bytes([0x82,0x80|size]) if size < 126 else bytes([0x82,0xFE])+struct.pack('!H',size)
    connection.sendall(header+mask+bytes(b^mask[i%4] for i,b in enumerate(payload)))
    connection.settimeout(.2)
    return connection


def main():
    results = []
    for workload in WORKLOADS:
        for run in range(1,4):
            with tempfile.TemporaryDirectory(prefix='datalens-m5-') as temp:
                result_path = Path(temp)/'result.json'
                with socket.socket() as probe:
                    probe.bind(('127.0.0.1',0))
                    port = probe.getsockname()[1]
                with (Path(temp)/'server.log').open('w+') as log:
                    process = subprocess.Popen([sys.executable,'-m','streamlit','run',str(Path(__file__).resolve()),
                        '--server.address','127.0.0.1','--server.port',str(port),
                        '--browser.gatherUsageStats','false','--server.fileWatcherType','none',
                        '--',workload,str(result_path)],cwd=ROOT,stdout=log,stderr=log)
                    connection = None
                    try:
                        deadline = time.monotonic()+60
                        while connection is None and time.monotonic()<deadline:
                            try: connection = start_session(port)
                            except (OSError,RuntimeError): time.sleep(.1)
                        if connection is None: raise RuntimeError('Server did not start')
                        while not result_path.exists() and time.monotonic()<deadline:
                            try: connection.recv(1024*1024)
                            except socket.timeout: pass
                            if process.poll() is not None: break
                        if not result_path.exists():
                            log.seek(0)
                            raise RuntimeError('Benchmark did not finish: '+log.read())
                        result = json.loads(result_path.read_text())
                        result['run'] = run
                        results.append(result)
                        print(json.dumps(result),flush=True)
                    finally:
                        if connection: connection.close()
                        process.terminate()
                        process.wait(timeout=10)
    destination = ROOT/'docs'/'m5-resource-results.json'
    destination.write_text(json.dumps({'os':platform.platform(),'rss_units':'bytes',
                                      'results':results},indent=2)+'\n')
    if not all(r['pass'] for r in results): raise SystemExit(1)


if __name__ == '__main__':
    import streamlit.runtime.scriptrunner as runner
    if runner.get_script_run_ctx(suppress_warning=True) is not None:
        run_session(*sys.argv[1:])
    else:
        main()
