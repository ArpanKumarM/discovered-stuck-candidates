"""Track A: CSV ingestion (DoD §3.1, AC13-AC15)."""

from pathlib import Path

import pytest

from stuck_report import ingest
from stuck_report.models import REQUIRED_COLUMNS, IngestResult, InputError, Row

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "data" / "sample.csv"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "ingest"

HEADER = "Candidate Name,Email,Job Title,Hiring Manager,Status,Status Date"
R1 = "Kai Lopez,kai@example.com,Office Assistant,Dana Wu,Interview Scheduled,2026-11-10"
R2 = "Lena Lee,lena@example.com,HVAC Technician,Mike Torres,Offer Sent,12 Nov 2026"
FIELDS = ("name", "email", "job_title", "manager", "status", "status_date")


def csv_bytes(*lines: str, nl: str = "\n", final: bool = True) -> bytes:
    text = nl.join(lines) + (nl if final else "")
    return text.encode("utf-8")


def fields(row: Row) -> tuple[str, ...]:
    return tuple(getattr(row, f) for f in FIELDS)


def snapshot(result: IngestResult) -> list[tuple]:
    return [(r.line, r.readable, r.raw_text, fields(r)) for r in result.rows]


def error_of(data: bytes) -> str:
    with pytest.raises(InputError) as exc:
        ingest.parse_bytes(data)
    return str(exc.value)


# --- the sample file ---------------------------------------------------------

def test_sample_file():
    result = ingest.read(SAMPLE)
    assert not result.empty
    assert len(result.rows) == 47
    assert all(r.readable for r in result.rows)
    assert [r.line for r in result.rows] == list(range(2, 49))
    assert result.columns == list(REQUIRED_COLUMNS) + ["Assessment Score"]
    assert result.ignored_columns == []
    assert result.blank_lines == 0
    first = result.rows[0]
    assert fields(first) == ("Kai Lopez", "kai.lopez@example.com", "Office Assistant",
                             "Dana Wu", "Interview Scheduled", "2026-11-10")
    assert first.extras == {"Assessment Score": ""}
    assert result.rows[1].extras == {"Assessment Score": "64"}
    assert result.rows[1].status_date == ""


def test_read_equals_parse_bytes():
    assert snapshot(ingest.read(SAMPLE)) == snapshot(ingest.parse_bytes(SAMPLE.read_bytes()))


def test_read_missing_file_is_input_error(tmp_path):
    with pytest.raises(InputError, match="could not be found"):
        ingest.read(tmp_path / "nope.csv")


# --- encoding ------------------------------------------------------------------

def test_bom_and_no_bom_identical():
    plain = SAMPLE.read_bytes()
    with_bom = b"\xef\xbb\xbf" + plain
    a, b = ingest.parse_bytes(plain), ingest.parse_bytes(with_bom)
    assert snapshot(a) == snapshot(b)
    assert a.columns == b.columns
    assert b.columns[0] == "Candidate Name"
    assert [r.extras for r in a.rows] == [r.extras for r in b.rows]


def test_bom_crlf_fixture():
    result = ingest.read(FIXTURES / "bom_crlf.csv")
    assert result.columns[0] == "candidate name "
    assert len(result.rows) == 1
    assert result.rows[0].name == "Lopez, Kai"
    assert result.rows[0].status_date == "2026-11-10"


def test_non_utf8_is_input_error():
    msg = error_of(csv_bytes(HEADER, "Ren\xe9 Diaz,a@b.c,Plumber,Dana Wu,Offer Sent,2026-11-10")
                   .replace("Ren\xe9".encode("utf-8"), b"Ren\xe9"))
    assert "UTF-8" in msg
    assert "line 2" in msg


def test_non_utf8_fixture():
    with pytest.raises(InputError, match="UTF-8"):
        ingest.read(FIXTURES / "latin1.csv")


@pytest.mark.parametrize("data", [
    csv_bytes(HEADER, R1).replace(b"Kai", b"K\x00ai"),
    b"\x00\x01\x02\x03",
    "Candidate Name".encode("utf-16"),
])
def test_nul_bytes_are_binary_content(data):
    assert "binary" in error_of(data)


# --- headers -------------------------------------------------------------------

def test_reordered_columns_give_identical_rows():
    cols = HEADER.split(",")
    order = [5, 2, 0, 4, 1, 3]

    def shuffle(line):
        cells = line.split(",")
        return ",".join(cells[i] for i in order)

    a = ingest.parse_bytes(csv_bytes(HEADER, R1, R2))
    b = ingest.parse_bytes(csv_bytes(shuffle(HEADER), shuffle(R1), shuffle(R2)))
    assert snapshot(a) == snapshot(b)
    assert b.columns == [cols[i] for i in order]


def test_unknown_columns_listed_and_rows_unchanged():
    a = ingest.parse_bytes(csv_bytes(HEADER, R1, R2))
    b = ingest.parse_bytes(csv_bytes(
        "Source," + HEADER + ",Recruiter Notes",
        "LinkedIn," + R1 + ",call back",
        "Referral," + R2 + ",",
    ))
    assert snapshot(a) == snapshot(b)
    assert b.ignored_columns == ["Source", "Recruiter Notes"]
    assert b.rows[0].extras == {"Source": "LinkedIn", "Recruiter Notes": "call back"}


def test_sample_with_two_unknown_columns():
    lines = SAMPLE.read_text(encoding="utf-8").splitlines()
    widened = [lines[0] + ",Source,Notes"] + [l + ",x,y" for l in lines[1:]]
    a = ingest.read(SAMPLE)
    b = ingest.parse_bytes(csv_bytes(*widened))
    assert snapshot(a) == snapshot(b)
    assert b.ignored_columns == ["Source", "Notes"]


def test_optional_column_not_ignored_and_case_insensitive():
    result = ingest.parse_bytes(csv_bytes(HEADER + ", assessment  SCORE ", R1 + ",88"))
    assert result.ignored_columns == []
    assert result.rows[0].extras == {" assessment  SCORE ": "88"}


@pytest.mark.parametrize("header", [
    "candidate name,EMAIL,job title,HIRING MANAGER,status,status date",
    "  Candidate Name ,Email  ,Job  Title,Hiring\tManager,Status,  Status Date",
])
def test_header_case_and_space_variants(header):
    a = ingest.parse_bytes(csv_bytes(HEADER, R1))
    b = ingest.parse_bytes(csv_bytes(header, R1))
    assert snapshot(a) == snapshot(b)
    assert b.ignored_columns == []
    assert b.columns == header.split(",")


def test_missing_required_column_named():
    header = HEADER.replace(",Status,", ",")
    row = R1.replace(",Interview Scheduled,", ",")
    msg = error_of(csv_bytes(header, row))
    assert '"Status"' in msg and "missing" in msg


def test_several_missing_columns_all_named():
    msg = error_of(csv_bytes("Candidate Name,Email,Job Title", "a,b,c"))
    for name in ("Hiring Manager", "Status", "Status Date"):
        assert f'"{name}"' in msg


def test_duplicate_required_column_named():
    msg = error_of(csv_bytes(HEADER + ",status ", R1 + ",Rejected"))
    assert '"Status"' in msg and "more than once" in msg


def test_duplicate_required_column_wording_unchanged():
    msg = error_of(csv_bytes(HEADER + ",Email", R1 + ",x@y.z"))
    assert msg == ('The column "Email" appears more than once in the header row. '
                   'Please remove the extra copy and try again.')


def test_duplicate_optional_column_is_error():
    # Regression: the second "Assessment Score" column was silently dropped.
    msg = error_of(csv_bytes(
        HEADER + ",Notes,Assessment Score,Assessment Score", R1 + ",FIRST,10,85"))
    assert msg == ('The column "Assessment Score" appears more than once in the '
                   'header row. Please remove the extra copy and try again.')


@pytest.mark.parametrize("second", ["Notes", " notes ", "NOTES"])
def test_duplicate_unknown_column_is_error(second):
    msg = error_of(csv_bytes(HEADER + ",Notes," + second, R1 + ",n1,n2"))
    assert '"Notes"' in msg and "more than once" in msg


def test_several_duplicate_columns_all_named():
    msg = error_of(csv_bytes(
        HEADER + ",Notes,Status,notes,Assessment Score,assessment score",
        R1 + ",a,b,c,d,e"))
    for name in ("Notes", "Status", "Assessment Score"):
        assert f'"{name}"' in msg
    assert "each appear more than once" in msg


def test_blank_header_cells_kept_as_unnamed_columns():
    result = ingest.parse_bytes(csv_bytes(HEADER + ",,", R1 + ",left,right", R2 + ",,"))
    names = ["(unnamed column 7)", "(unnamed column 8)"]
    assert result.ignored_columns == names
    assert result.rows[0].extras == {names[0]: "left", names[1]: "right"}
    assert result.rows[1].extras == {names[0]: "", names[1]: ""}
    assert fields(result.rows[0]) == tuple(R1.split(","))
    assert result.columns == HEADER.split(",") + ["", ""]
    assert set(result.ignored_columns) <= set(result.rows[0].extras)


def test_whitespace_only_header_cell_is_unnamed():
    result = ingest.parse_bytes(csv_bytes(" ," + HEADER, "x," + R1))
    assert result.ignored_columns == ["(unnamed column 1)"]
    assert result.rows[0].extras == {"(unnamed column 1)": "x"}


@pytest.mark.parametrize("size", [131_073, 1_000_000])
def test_very_long_cell_is_read(size):
    # Regression: Python csv's default field limit (131,072 characters) made a
    # long cell fail as "misplaced quote or other damage".
    long_value = "x" * size
    result = ingest.parse_bytes(csv_bytes(HEADER + ",Notes", R1 + "," + long_value, R2 + ",short"))
    assert len(result.rows) == 2 and all(r.readable for r in result.rows)
    assert result.rows[0].extras == {"Notes": long_value}
    assert result.rows[1].extras == {"Notes": "short"}


def test_very_long_quoted_cell_with_newlines_is_read():
    long_value = ("line, with comma\n" * 70_000)
    quoted = '"' + long_value + '"'
    result = ingest.parse_bytes(csv_bytes(HEADER + ",Notes", R1 + "," + quoted, R2 + ",ok"))
    assert result.rows[0].extras == {"Notes": long_value}
    assert result.rows[1].line == 3 + long_value.count("\n")


def test_no_header_row():
    msg = error_of(csv_bytes(R1, R2))
    assert "No header row" in msg and "line 1" in msg


def test_no_header_row_after_blank_lines():
    msg = error_of(csv_bytes("", "", R1))
    assert "No header row" in msg and "line 3" in msg


# --- empty files ------------------------------------------------------------

@pytest.mark.parametrize("data", [b"", b"   ", b"\n\n\r\n", b" \t \n  \n", b"\xef\xbb\xbf"])
def test_empty_and_whitespace_only(data):
    result = ingest.parse_bytes(data)
    assert result.empty
    assert result.rows == []
    assert result.columns == []
    assert result.ignored_columns == []


@pytest.mark.parametrize("data", [
    csv_bytes(HEADER + ",Extra"),
    csv_bytes(HEADER + ",Extra", final=False),
    csv_bytes(HEADER + ",Extra", "", "", nl="\r\n"),
])
def test_header_only(data):
    result = ingest.parse_bytes(data)
    assert result.empty
    assert result.rows == []
    assert result.columns == HEADER.split(",") + ["Extra"]
    assert result.ignored_columns == ["Extra"]


def test_empty_file_on_disk(tmp_path):
    p = tmp_path / "empty.csv"
    p.write_bytes(b"")
    assert ingest.read(p).empty


# --- csv structure ----------------------------------------------------------

def test_unclosed_quote_is_input_error_with_line():
    msg = error_of(csv_bytes(HEADER, R1, 'Bo,"bo@x.com,Plumber,Dana Wu,Offer Sent,2026-11-10', R2))
    assert "never closed" in msg and "line 3" in msg


def test_strict_mode_misplaced_quote_is_input_error_with_line():
    msg = error_of(csv_bytes(HEADER, R1, R2, '"Bo" Smith,bo@x.com,Plumber,Dana Wu,Offer Sent,2026-11-10'))
    assert "line 4" in msg


def test_quoted_comma_and_newline_keep_line_numbers():
    data = csv_bytes(
        HEADER,
        '"Lopez, Kai",kai@example.com,"Office\nAssistant",Dana Wu,Offer Sent,2026-11-10',
        '"Multi\r\nline\nname",x@example.com,Plumber,"Wu,\nDana",Rejected,2026-11-10',
        R2,
    )
    result = ingest.parse_bytes(data)
    assert [r.line for r in result.rows] == [2, 4, 8]
    assert result.rows[0].name == "Lopez, Kai"
    assert result.rows[0].job_title == "Office\nAssistant"
    assert result.rows[1].name == "Multi\r\nline\nname"
    assert result.rows[1].manager == "Wu,\nDana"
    assert fields(result.rows[2])[0] == "Lena Lee"
    assert all(r.readable for r in result.rows)


def test_quoted_newline_then_unreadable_row_line():
    data = csv_bytes(HEADER, '"A\nB",a@b.c,Plumber,Dana Wu,Offer Sent,2026-11-10', "too,few")
    result = ingest.parse_bytes(data)
    assert [(r.line, r.readable) for r in result.rows] == [(2, True), (4, False)]


def test_raw_cell_text_unchanged():
    row = "  Kai  Lopez , KAI@Example.com ,office assistant,dana wu,  offer sent ,12 nov 2026 "
    result = ingest.parse_bytes(csv_bytes(HEADER, row))
    assert fields(result.rows[0]) == tuple(row.split(","))


def test_unicode_line_separator_is_not_a_line_break():
    result = ingest.parse_bytes(csv_bytes(HEADER, R1.replace("Kai", "K\u2028ai"), R2))
    assert result.rows[0].name == "K\u2028ai Lopez"
    assert [r.line for r in result.rows] == [2, 3]


# --- blank lines -----------------------------------------------------------------

def test_blank_lines_skipped_and_counted():
    data = csv_bytes("", HEADER, "", R1, "   ", ",,,,,", "", R2, "")
    result = ingest.parse_bytes(data)
    assert result.blank_lines == 5          # "", "", "   ", "", "" - not ",,,,,"
    assert [r.line for r in result.rows] == [4, 6, 8]
    assert [r.name for r in result.rows] == ["Kai Lopez", "", "Lena Lee"]


def test_line_of_commas_is_a_record_not_a_blank_line():
    # Regression: a line of commas is a CSV record with every field missing.
    # It must be kept (and go to Needs review), never skipped as blank.
    result = ingest.parse_bytes(csv_bytes(HEADER, R1, ",,,,,"))
    assert result.blank_lines == 0
    assert not result.empty
    assert len(result.rows) == 2
    commas = result.rows[1]
    assert commas.line == 3 and commas.readable
    assert (commas.name, commas.email, commas.job_title, commas.manager,
            commas.status, commas.status_date) == ("", "", "", "", "", "")


def test_header_followed_only_by_commas_is_not_empty():
    result = ingest.parse_bytes(csv_bytes(HEADER + ",Extra", ",,,,,,"))
    assert not result.empty
    assert len(result.rows) == 1 and result.rows[0].line == 2


def test_line_of_commas_with_wrong_width_is_unreadable_not_blank():
    result = ingest.parse_bytes(csv_bytes(HEADER, ",,"))
    assert result.blank_lines == 0
    assert len(result.rows) == 1 and not result.rows[0].readable
    assert result.rows[0].raw_text == ",,"


def test_row_of_empty_fields_with_one_value_is_not_blank():
    result = ingest.parse_bytes(csv_bytes(HEADER, ",,,,Offer Sent,"))
    assert result.blank_lines == 0
    assert len(result.rows) == 1 and result.rows[0].status == "Offer Sent"


# --- unreadable rows ---------------------------------------------------------------

def test_wrong_field_count_rows_unreadable():
    too_many = R1 + ",surplus"
    too_few = "Bo Diaz,bo@example.com,Plumber"
    result = ingest.parse_bytes(csv_bytes(HEADER, too_many, R2, too_few, nl="\r\n"))
    assert len(result.rows) == 3
    bad1, good, bad2 = result.rows
    assert (bad1.line, bad1.readable, bad1.raw_text) == (2, False, too_many)
    assert (bad2.line, bad2.readable, bad2.raw_text) == (4, False, too_few)
    for bad in (bad1, bad2):
        assert fields(bad) == ("",) * 6
        assert bad.extras == {}
        assert bad.key is None
    assert good.readable and good.line == 3


def test_unreadable_multiline_record_keeps_raw_text():
    record = '"Bo\nDiaz",bo@example.com,Plumber'
    result = ingest.parse_bytes(csv_bytes(HEADER, record, R2))
    bad, good = result.rows
    assert bad.readable is False
    assert bad.line == 2
    assert bad.raw_text == record
    assert good.line == 4


def test_file_of_only_unreadable_rows_is_not_empty():
    result = ingest.parse_bytes(csv_bytes(HEADER, "a,b"))
    assert not result.empty
    assert len(result.rows) == 1


# --- line endings ------------------------------------------------------------------

@pytest.mark.parametrize("nl", ["\n", "\r\n", "\r"])
@pytest.mark.parametrize("final", [True, False])
def test_line_endings_and_missing_final_newline(nl, final):
    reference = ingest.parse_bytes(csv_bytes(HEADER, R1, R2))
    result = ingest.parse_bytes(csv_bytes(HEADER, R1, R2, nl=nl, final=final))
    assert snapshot(result) == snapshot(reference)
    assert result.rows[1].status_date == "12 Nov 2026"


def test_sample_crlf_and_lf_identical():
    crlf = SAMPLE.read_bytes()
    assert b"\r\n" in crlf
    lf = crlf.replace(b"\r\n", b"\n")
    assert snapshot(ingest.parse_bytes(lf)) == snapshot(ingest.parse_bytes(crlf))


def test_messages_are_plain_english():
    # No Python exception jargon leaks into what the office manager reads.
    for data in [b"\x00", b"\xff\xfe", csv_bytes(R1), csv_bytes(HEADER, '"x')]:
        msg = error_of(data)
        for jargon in ("Error", "codec", "Traceback", "csv.", "byte 0x"):
            assert jargon not in msg
