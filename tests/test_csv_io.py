import pytest
import pandas as pd

from datalens.csv_io import CsvInputError, parse_csv


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (b"name,value\nalpha,1\n", (("name", "value"), (("alpha", "1"),))),
        (
            b'name,note\r\nalpha,"comma, quote "" and\r\nline"\r\n',
            (("name", "note"), (("alpha", 'comma, quote " and\r\nline'),)),
        ),
        (b"name,value\n\nalpha,1\n", (("name", "value"), (("alpha", "1"),))),
    ],
)
def test_parser_accepts_basic_csv_quoting_and_record_endings(data, expected):
    parsed = parse_csv(data)
    headers, rows = expected
    normalized_rows = tuple(
        tuple("" if pd.isna(value) else value for value in row)
        for row in parsed.frame.itertuples(index=False, name=None)
    )
    assert (parsed.headers, normalized_rows) == (headers, rows)
    assert parsed.source_bytes == data


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b'name,"unterminated\n', "invalid_csv"),
        (b'name,va"lue\n', "invalid_csv"),
        (b'name,"value"junk\n', "invalid_csv"),
        (b"name,value\ralpha,1\n", "invalid_csv"),
        (b"name,value\nalpha,1,extra\n", "ragged_row"),
        (b"name,value\nalpha,\x00\n", "prohibited_character"),
        (b"name,value\nalpha,\xef\xbb\xbf\n", "prohibited_character"),
        (b"name,value\nalpha,\xff\n", "invalid_encoding"),
        (b'name,note\n"multiline\nvalue",x\nshort\n', "ragged_row"),
    ],
)
def test_parser_rejects_malformed_csv_without_echoing_contents(data, reason):
    with pytest.raises(CsvInputError) as caught:
        parse_csv(data)

    assert caught.value.reason == reason
    assert caught.value.line is not None
    assert caught.value.column is not None
    assert "alpha" not in str(caught.value)
    assert "value" not in str(caught.value)


def test_parser_reports_physical_line_for_ragged_row_after_quoted_newline():
    with pytest.raises(CsvInputError) as caught:
        parse_csv(b'a,b\n"first\nsecond",value\nshort\n')

    assert caught.value.reason == "ragged_row"
    assert caught.value.line == 4
    assert caught.value.column == 1


@pytest.mark.parametrize(
    ("data", "expected_line", "expected_column"),
    [
        (b"a,b\nx,\xff\n", 2, 3),
        ("é,".encode() + b"\xff\n", 1, 3),
        (b"\xef\xbb\xbf" + "é,".encode() + b"\xff\n", 1, 3),
    ],
)
def test_parser_reports_invalid_utf8_physical_line_and_character_column(data, expected_line, expected_column):
    with pytest.raises(CsvInputError) as caught:
        parse_csv(data)

    assert caught.value.reason == "invalid_encoding"
    assert caught.value.line == expected_line
    assert caught.value.column == expected_column


def test_parser_enforces_upload_size_boundary_before_decoding():
    field_sizes = [65_536] * 159 + [65_374]
    exact = b"h\n" + b"".join(b"x" * size + b"\n" for size in field_sizes)
    assert len(exact) == 10 * 1024 * 1024
    assert parse_csv(exact).row_count == 160

    with pytest.raises(CsvInputError) as caught:
        parse_csv(exact + b"x")
    assert caught.value.reason == "upload_too_large"


def test_parser_enforces_row_limit_exactly():
    exact = b"h\n" + b"x\n" * 100_000
    assert parse_csv(exact).row_count == 100_000

    with pytest.raises(CsvInputError) as caught:
        parse_csv(exact + b"x\n")
    assert caught.value.reason == "too_many_rows"


def test_parser_enforces_column_limit_exactly():
    exact = (",".join(f"c{i}" for i in range(200)) + "\n" + ",".join(["x"] * 200) + "\n").encode()
    assert parse_csv(exact).column_count == 200

    too_wide = (",".join(f"c{i}" for i in range(201)) + "\nx\n").encode()
    with pytest.raises(CsvInputError) as caught:
        parse_csv(too_wide)
    assert caught.value.reason == "too_many_columns"


def test_parser_enforces_cell_limit_exactly():
    exact = (",".join(f"c{i}" for i in range(200)) + "\n") + ((",".join(["x"] * 200) + "\n") * 5_000)
    assert parse_csv(exact.encode()).row_count == 5_000

    over = exact + ((",".join(["x"] * 200) + "\n") * 1)
    # At 1,000,200 cells this also exceeds the cell cap while rows/columns remain valid.
    # Construct a less-than-row-cap fixture with 5,001 records and the 200-column limit.
    with pytest.raises(CsvInputError) as caught:
        parse_csv(over.encode())
    assert caught.value.reason == "too_many_cells"


def test_parser_enforces_decoded_field_codepoint_limit():
    exact = ("h\n" + "é" * 65_536 + "\n").encode()
    assert parse_csv(exact).frame.iloc[0, 0] == "é" * 65_536

    too_long = ("h\n" + "é" * 65_537 + "\n").encode()
    with pytest.raises(CsvInputError) as caught:
        parse_csv(too_long)
    assert caught.value.reason == "field_too_long"

    exact_header = ("h" * 65_536 + "\nx\n").encode()
    assert parse_csv(exact_header).headers == ("h" * 65_536,)

    long_header = ("h" * 65_537 + "\nx\n").encode()
    with pytest.raises(CsvInputError) as caught:
        parse_csv(long_header)
    assert caught.value.reason == "field_too_long"


def test_parser_rejects_invalid_headers_and_header_only_input():
    for content, expected in (
        (b"name,value\n", "no_data_rows"),
        (b"name,,value\nx,,y\n", "blank_header"),
        ("name,\u2003\nx,y\n".encode(), "blank_header"),
        (b"name,name\nx,y\n", "duplicate_header"),
    ):
        with pytest.raises(CsvInputError) as caught:
            parse_csv(content)
        assert caught.value.reason == expected


def test_parser_builds_ordered_nullable_string_dataframe_without_coercion():
    data = b"identifier,empty,label\n00123,,NA\nNA, ,None\n"

    parsed = parse_csv(data)

    assert parsed.frame.shape == (2, 3)
    assert list(parsed.frame.columns) == ["identifier", "empty", "label"]
    assert all(dtype == pd.StringDtype() for dtype in parsed.frame.dtypes)
    assert parsed.frame.iloc[0, 0] == "00123"
    assert pd.isna(parsed.frame.iloc[0, 1])
    assert parsed.frame.iloc[0, 2] == "NA"
    assert parsed.frame.iloc[1, 0] == "NA"
    assert parsed.frame.iloc[1, 1] == " "
    assert parsed.frame.iloc[1, 2] == "None"
    assert parsed.source_bytes == data


def test_parser_preserves_null_numeric_looking_and_unicode_literals():
    values = ["null", "123456789012345678901234567890", "1.23e+45", "雪と水"]
    data = ("value\n" + "\n".join(values) + "\n").encode("utf-8")

    parsed = parse_csv(data)

    assert parsed.frame["value"].tolist() == values
    assert all(dtype == pd.StringDtype() for dtype in parsed.frame.dtypes)


def test_parser_accepts_leading_bom_case_distinct_headers_and_empty_records():
    data = b"\xef\xbb\xbfName,name\n,\n\"\",value\n"

    parsed = parse_csv(data)

    assert parsed.headers == ("Name", "name")
    assert parsed.row_count == 2
    assert parsed.frame.shape == (2, 2)
    assert pd.isna(parsed.frame.iloc[0, 0])
    assert pd.isna(parsed.frame.iloc[0, 1])
    assert pd.isna(parsed.frame.iloc[1, 0])
    assert parsed.frame.iloc[1, 1] == "value"
    assert parsed.source_bytes == data


@pytest.mark.parametrize("data", [b"", b"\n\n"])
def test_parser_rejects_input_without_header(data):
    with pytest.raises(CsvInputError) as caught:
        parse_csv(data)

    assert caught.value.reason == "no_header"


def test_parser_counts_comma_only_record_as_data_and_maps_empties():
    parsed = parse_csv(b"left,right\n,\n")

    assert parsed.row_count == 1
    assert parsed.frame.shape == (1, 2)
    assert parsed.frame.isna().all().all()


@pytest.mark.parametrize("record_ending", [b"\n", b"\r\n"])
def test_parser_preserves_single_column_quoted_empty_record(record_ending):
    parsed = parse_csv(b"value" + record_ending + b'""' + record_ending + b"x" + record_ending)

    assert parsed.row_count == 2
    assert pd.isna(parsed.frame.iloc[0, 0])
    assert parsed.frame.iloc[1, 0] == "x"


@pytest.mark.parametrize("record_ending", [b"\n", b"\r\n"])
def test_parser_rejects_quoted_empty_header_as_blank(record_ending):
    with pytest.raises(CsvInputError) as caught:
        parse_csv(b'""' + record_ending + b"x" + record_ending)

    assert caught.value.reason == "blank_header"


def test_parser_failure_does_not_modify_original_input_bytes():
    original = b"name,value\nalpha,1,extra\n"
    snapshot = original[:]

    with pytest.raises(CsvInputError):
        parse_csv(original)

    assert original == snapshot
