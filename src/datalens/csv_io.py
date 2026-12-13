"""Strict CSV ingestion primitives for the local DataLens pipeline."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
import csv
import io
import unicodedata

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_DATA_ROWS = 100_000
MAX_COLUMNS = 200
MAX_DATA_CELLS = 1_000_000
MAX_FIELD_CODEPOINTS = 65_536


@dataclass
class CsvInputError(ValueError):
    """A content-safe CSV rejection with a stable reason and source location."""

    reason: str
    line: int
    column: int

    def __str__(self) -> str:
        return f"CSV input rejected ({self.reason}) at line {self.line}, column {self.column}"


@dataclass(frozen=True)
class ParsedCsv:
    """Validated CSV source and its canonical nullable-string DataFrame."""

    source_bytes: bytes
    headers: tuple[str, ...]
    frame: pd.DataFrame

    @property
    def row_count(self) -> int:
        return len(self.frame.index)

    @property
    def column_count(self) -> int:
        return len(self.headers)


def _parse_records(text: str) -> tuple[tuple[str, ...], ...]:
    records: list[tuple[str, ...]] = []
    record_lines: list[int] = []
    fields: list[str] = []
    field: list[str] = []
    quoted = False
    after_quote = False
    at_field_start = True
    line = 1
    column = 1
    record_start_line = 1
    def fail(reason: str, at_line: int | None = None, at_column: int | None = None) -> None:
        raise CsvInputError(reason, at_line or line, at_column or column)

    def finish_field() -> None:
        nonlocal field, at_field_start, after_quote
        next_field_count = len(fields) + 1
        if next_field_count > MAX_COLUMNS:
            fail("too_many_columns")
        if records and next_field_count * len(records) > MAX_DATA_CELLS:
            fail("too_many_cells")
        fields.append("".join(field))
        field = []
        at_field_start = True
        after_quote = False

    def finish_record() -> None:
        nonlocal fields
        if fields or field or after_quote:
            if records and len(records) - 1 >= MAX_DATA_ROWS:
                fail("too_many_rows")
            finish_field()
            records.append(tuple(fields))
            record_lines.append(record_start_line)
        # An actually empty physical line is ignored by contract.
        fields = []

    def append_char(char: str) -> None:
        if len(field) >= MAX_FIELD_CODEPOINTS:
            fail("field_too_long")
        field.append(char)

    index = 0
    while index < len(text):
        char = text[index]

        if quoted:
            if char == '"':
                if index + 1 < len(text) and text[index + 1] == '"':
                    append_char('"')
                    index += 2
                    column += 2
                    continue
                quoted = False
                after_quote = True
            else:
                append_char(char)
                if char == "\n":
                    line += 1
                    column = 1
                else:
                    column += 1
            index += 1
            continue

        if after_quote:
            if char == ",":
                finish_field()
            elif char == "\n":
                finish_record()
                line += 1
                column = 0
                record_start_line = line
            elif char == "\r" and index + 1 < len(text) and text[index + 1] == "\n":
                finish_record()
                index += 1
                line += 1
                column = 0
                record_start_line = line
            else:
                fail("invalid_csv")
        elif at_field_start and char == '"':
            quoted = True
            at_field_start = False
        elif char == '"':
            fail("invalid_csv")
        elif char == ",":
            finish_field()
        elif char == "\n":
            finish_record()
            line += 1
            column = 0
            record_start_line = line
        elif char == "\r":
            if index + 1 >= len(text) or text[index + 1] != "\n":
                fail("invalid_csv")
            finish_record()
            index += 1
            line += 1
            column = 0
            record_start_line = line
        else:
            append_char(char)
            at_field_start = False

        index += 1
        column += 1

    if quoted:
        fail("invalid_csv", line, max(1, column))

    if fields or field or after_quote:
        finish_field()
        records.append(tuple(fields))
        record_lines.append(record_start_line)

    if records:
        width = len(records[0])
        for record_index, record in enumerate(records[1:], start=1):
            if len(record) != width:
                fail("ragged_row", record_lines[record_index], 1)

    return tuple(records)


def parse_csv(data: bytes) -> ParsedCsv:
    """Decode and structurally parse CSV bytes without echoing source content."""
    if not isinstance(data, bytes):
        raise TypeError("data must be immutable bytes")
    if len(data) > MAX_UPLOAD_BYTES:
        raise CsvInputError("upload_too_large", 1, 1)

    try:
        text = data.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as error:
        bom_offset = 3 if data.startswith(b"\xef\xbb\xbf") else 0
        prefix = data[: error.start + bom_offset]
        decoded_prefix = prefix.decode("utf-8-sig", errors="strict")
        line = decoded_prefix.count("\n") + 1
        last_newline = decoded_prefix.rfind("\n")
        raise CsvInputError("invalid_encoding", line, len(decoded_prefix) - last_newline) from None

    if "\x00" in text or "\ufeff" in text:
        offset = min(position for token in ("\x00", "\ufeff") if (position := text.find(token)) >= 0)
        line = text.count("\n", 0, offset) + 1
        last_newline = text.rfind("\n", 0, offset)
        raise CsvInputError("prohibited_character", line, offset - last_newline)

    records = _parse_records(text)
    if not records:
        raise CsvInputError("no_header", 1, 1)

    headers = records[0]
    if not headers:
        raise CsvInputError("no_header", 1, 1)
    seen_headers: set[str] = set()
    for position, header in enumerate(headers, start=1):
        if not header or header.isspace():
            raise CsvInputError("blank_header", 1, position)
        if header in seen_headers:
            raise CsvInputError("duplicate_header", 1, position)
        seen_headers.add(header)
    if len(records) == 1:
        raise CsvInputError("no_data_rows", 1, 1)

    data_rows = records[1:]
    columns = {
        header: pd.array(
            [pd.NA if row[index] == "" else row[index] for row in data_rows],
            dtype="string",
        )
        for index, header in enumerate(headers)
    }
    frame = pd.DataFrame(columns, columns=headers)

    return ParsedCsv(source_bytes=data, headers=headers, frame=frame)


@dataclass(frozen=True)
class ExportSafety:
    csv_available: bool
    header_collision_positions: tuple[int, ...]
    escaped_header_count: int
    escaped_cell_count: int
    escaped_header_positions: tuple[int, ...]
    escaped_cell_positions: tuple[int, ...]


@dataclass(frozen=True)
class CsvExport:
    data: bytes
    safety: ExportSafety


class ExportCollisionError(ValueError):
    def __init__(self, positions: tuple[int, ...]):
        self.positions = positions
        super().__init__("CSV export blocked by sanitized header collision")


def _dangerous(value: str) -> bool:
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        return True
    index = 0
    while index < len(value) and (value[index].isspace() or unicodedata.category(value[index]) == "Cf"):
        index += 1
    return index < len(value) and value[index] in "=+-@"


def _safe_field(value: str) -> tuple[str, bool]:
    dangerous = _dangerous(value)
    return ("'" + value if dangerous else value), dangerous


def preflight_csv_export(headers: tuple[str, ...]) -> ExportSafety:
    safe_headers: list[str] = []
    escaped_positions: list[int] = []
    for position, header in enumerate(headers):
        safe, changed = _safe_field(header)
        safe_headers.append(safe)
        if changed:
            escaped_positions.append(position)
    collisions = tuple(i for i, header in enumerate(safe_headers)
                       if safe_headers.count(header) > 1)
    return ExportSafety(not collisions, collisions, len(escaped_positions), 0,
                        tuple(escaped_positions), ())


def export_safe_csv(frame: pd.DataFrame, headers: tuple[str, ...]) -> CsvExport:
    if len(headers) != frame.shape[1] or len(set(headers)) != len(headers):
        raise ValueError("headers must match frame columns uniquely")
    preflight = preflight_csv_export(headers)
    if not preflight.csv_available:
        raise ExportCollisionError(preflight.header_collision_positions)
    safe_headers = [_safe_field(value)[0] for value in headers]
    escaped_cells: set[int] = set()
    escaped_cell_count = 0
    rows = frame.itertuples(index=False, name=None)
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\r\n", quoting=csv.QUOTE_ALL, doublequote=True)
    writer.writerow(safe_headers)
    for row in rows:
        output_row: list[str] = []
        for position, value in enumerate(row):
            if pd.isna(value):
                output_row.append("")
            else:
                safe, changed = _safe_field(str(value))
                output_row.append(safe)
                if changed:
                    escaped_cells.add(position)
                    escaped_cell_count += 1
        writer.writerow(output_row)
    safety = ExportSafety(True, (), preflight.escaped_header_count, escaped_cell_count,
                          preflight.escaped_header_positions, tuple(sorted(escaped_cells)))
    return CsvExport(output.getvalue().encode("utf-8"), safety)


def summarize_export_safety(frame: pd.DataFrame, headers: tuple[str, ...]) -> ExportSafety:
    """Count protection on current values even when header collisions block CSV."""
    if tuple(frame.columns) != headers:
        raise ValueError("headers must match frame columns")
    preflight = preflight_csv_export(headers)
    count = 0
    positions = []
    for position in range(frame.shape[1]):
        escaped = sum(not pd.isna(value) and _dangerous(value)
                      for value in frame.iloc[:, position].tolist())
        count += escaped
        if escaped:
            positions.append(position)
    return ExportSafety(preflight.csv_available, preflight.header_collision_positions,
                        preflight.escaped_header_count, count,
                        preflight.escaped_header_positions, tuple(positions))
