from __future__ import annotations

import pandas as pd
import pytest
import csv
import io

from datalens.csv_io import ExportCollisionError, export_safe_csv, preflight_csv_export, parse_csv


def test_csv_sanitizes_headers_and_cells_without_mutating_input() -> None:
    headers = ("=header", "value")
    frame = pd.DataFrame({"=header": pd.array(["-12", "safe"], dtype="string"),
                          "value": pd.array([None, "\u200b@formula"], dtype="string")})
    before = frame.copy(deep=True)
    result = export_safe_csv(frame, headers)
    assert result.safety.escaped_header_positions == (0,)
    assert result.safety.escaped_cell_positions == (0, 1)
    assert result.data.startswith(b'"\'=header","value"\r\n')
    parsed = parse_csv(result.data)
    assert parsed.headers == ("'=header", "value")
    assert parsed.frame.iloc[0, 0] == "'-12"
    assert parsed.frame.iloc[0, 1] is pd.NA or pd.isna(parsed.frame.iloc[0, 1])
    assert parsed.frame.iloc[1, 1] == "'\u200b@formula"
    pd.testing.assert_frame_equal(frame, before)


def test_preflight_collision_matches_export_rejection() -> None:
    headers = ("=x", "'=x")
    safety = preflight_csv_export(headers)
    assert safety.header_collision_positions == (0, 1)
    frame = pd.DataFrame({headers[0]: pd.array(["x"], dtype="string"),
                          headers[1]: pd.array(["y"], dtype="string")})
    with pytest.raises(ExportCollisionError) as error:
        export_safe_csv(frame, headers)
    assert error.value.positions == safety.header_collision_positions


def test_all_control_characters_and_unicode_prefixes_are_escaped() -> None:
    controls = [chr(i) for i in range(32)] + [chr(127)]
    values = ["before" + char + "after" for char in controls]
    values += ["\u200b =formula", "\u00a0@formula", "\u2000+formula", "\u3000@formula",
               "-12", "'safe", "=quote\"x", "+comma,x", "@line\nbreak"]
    frame = pd.DataFrame({"=header": pd.array(values, dtype="string")})
    result = export_safe_csv(frame, ("=header",))
    records = list(csv.reader(io.StringIO(result.data.decode("utf-8"), newline="")))
    assert records[0] == ["'=header"]
    assert [row[0] for row in records[1:]] == [value if value == "'safe" else "'" + value for value in values]
    assert result.data.startswith(b'"\'=header"\r\n')
    assert result.safety.escaped_cell_count == len(values) - 1
    assert result.safety.escaped_cell_positions == (0,)


def test_dangerous_headers_with_csv_syntax_are_quoted_and_roundtrip() -> None:
    headers = ('=quote"x', "+comma,x", "@line\nbreak", "'safe")
    values = ("=quote\"value", "+comma,value", "@line\nvalue", "'safe")
    frame = pd.DataFrame({header: pd.array([value], dtype="string")
                          for header, value in zip(headers, values)})
    result = export_safe_csv(frame, headers)
    records = list(csv.reader(io.StringIO(result.data.decode("utf-8"), newline="")))
    assert records == [["'" + headers[0], "'" + headers[1], "'" + headers[2], headers[3]],
                       ["'" + values[0], "'" + values[1], "'" + values[2], values[3]]]
    assert result.safety.escaped_header_positions == (0, 1, 2)
    assert result.safety.escaped_cell_positions == (0, 1, 2)

def test_all_control_and_unicode_prefix_cases_are_escaped_in_headers() -> None:
    headers = ["header" + chr(i) + str(i) for i in range(32)] + ["header" + chr(127)]
    headers += [chr(0x200B) + " =cf", chr(0x00A0) + "@nbsp", chr(0x2000) + "+en-space", chr(0x3000) + "-formula"]
    frame = pd.DataFrame({header: pd.array(["safe"], dtype="string") for header in headers})
    result = export_safe_csv(frame, tuple(headers))
    records = list(csv.reader(io.StringIO(result.data.decode("utf-8"), newline="")))
    assert records[0] == ["'" + header for header in headers]
    assert records[1] == ["safe"] * len(headers)
    assert result.safety.escaped_header_count == len(headers)


def test_full_safety_summary_counts_blocked_cells_without_mutation():
    from datalens.csv_io import summarize_export_safety
    frame = pd.DataFrame({'=x':pd.array(['-12',None],dtype='string'),
                          "'=x":pd.array(['\u200b@formula','safe'],dtype='string')})
    before = frame.copy(deep=True)
    safety = summarize_export_safety(frame,tuple(frame.columns))
    assert not safety.csv_available
    assert safety.header_collision_positions == (0,1)
    assert safety.escaped_header_count == 1 and safety.escaped_cell_count == 2
    assert safety.escaped_cell_positions == (0,1)
    pd.testing.assert_frame_equal(frame,before)
