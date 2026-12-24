"""A ledger as an accounting system exports it, brought in through a mapping file.

What matters is that nothing is lost, guessed or invented in silence: every row is loaded or
counted, the export's own totals agree, and a value the export lacks is marked. All data here is
synthetic.
"""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from collections import Counter
from datetime import date, datetime

import openpyxl
import pandas as pd
import pytest

from ledgerlens import importer, jets
from ledgerlens.cli import main
from ledgerlens.importer import ExportError, import_rows, parse_mapping, read_rows
from ledgerlens.ingest import identity_path, ledger_digest, load_csv, prepare
from ledgerlens.schema import REQUIRED_COLUMNS

COLUMNS = {"entry_id": "JE", "posting_date": "Date", "account_code": "Acct", "account_name": "Account",
           "account_type": "Class", "description": "Memo", "debit": "Debit", "credit": "Credit",
           "source": "Journal", "created_by": "User", "entered_at": "Entered"}
HEADER = list(COLUMNS.values())


def mapping(**changes):
    return parse_mapping(json.dumps({"version": 1, "columns": COLUMNS, **changes}))


def row(je="1", date="2025-03-10", acct="6100", name="Rent", kind="Expense", memo="rent", debit="", credit="",
        journal="AP", user="jlee", entered="2025-03-10 16:42"):
    return [je, date, acct, name, kind, memo, debit, credit, journal, user, entered]


def entry(je="1", amount="100.00", **kw):
    return [row(je, debit=amount, **kw), row(je, acct="1000", name="Cash", kind="Asset", credit=amount, **kw)]


def bring(rows, header=HEADER, year_end=12, **changes):
    return import_rows([header, *rows], mapping(**changes), year_end)


def _without(*missing):
    keep = {k: v for k, v in COLUMNS.items() if k not in missing}
    return {"columns": keep, "not_in_export": list(missing)}


# --- the whole way round -----------------------------------------------------------------

def _as_export(ledger):
    """The default ledger as another system might print it: other names, other spellings, one
    signed column, US dates, titles above and a total below."""
    kinds = {"Revenue": "Income"}
    out = [["Example Co"], ["Journal"], [],
           ["JE Number", "GL Date", "Keyed", "Acct", "Account", "Class", "Memo", "Net", "Journal", "By"]]
    for r in ledger.itertuples():
        net = round(r.debit - r.credit, 2)
        out.append([r.entry_id, f"{r.posting_date:%m/%d/%Y}", f"{r.entered_at:%m/%d/%Y %I:%M:%S %p}", r.account_code,
                    r.account_name, kinds.get(r.account_type, r.account_type), r.description,
                    f"({-net:,.2f})" if net < 0 else f"{net:,.2f}", {"Manual": "GJ"}.get(r.source, r.source),
                    r.created_by])
    net = round(float((ledger["debit"] - ledger["credit"]).sum()), 2)
    out.append(["TOTAL", "", "", "", "", "", "", f"{net:,.2f}", "", ""])
    return out


DEFAULT_MAP = {
    "version": 1, "header_row": 4,
    "columns": {"entry_id": "JE Number", "posting_date": "GL Date", "entered_at": "Keyed", "account_code": "Acct",
                "account_name": "Account", "account_type": "Class", "description": "Memo", "amount": "Net",
                "source": "Journal", "created_by": "By"},
    "date_format": "%m/%d/%Y", "entered_at_format": "%m/%d/%Y %I:%M:%S %p",
    "sources": {"GJ": "Manual"}, "account_types": {"Income": "Revenue"}}


def test_the_default_ledger_exported_and_imported_raises_the_same_flags(ledger):
    frame, stats = import_rows(_as_export(ledger), parse_mapping(json.dumps(DEFAULT_MAP)))
    key = ["entry_id", "test_id", "reason"]
    assert (sorted(map(tuple, jets.run_all(frame)[key].to_numpy()))
            == sorted(map(tuple, jets.run_all(ledger)[key].to_numpy())))
    assert jets.gaps(frame) == []
    assert stats.loaded == len(ledger) and stats.totals_checked == 1
    assert stats.rows == stats.loaded + sum(stats.set_aside.values())


# --- every row is accounted for ----------------------------------------------------------

def test_every_row_is_loaded_or_counted_by_kind():
    rows = [["Example Co"], ["March"], HEADER, *entry("1"), ["", ""], row("1", memo="see file", entered=""),
            *entry("2", "40.00"), ["Total", "", "", "", "", "", "140.00", "140.00"],
            ["Accrual basis, printed 3 April"]]
    frame, stats = import_rows(rows, mapping(header_row=3))
    assert stats.set_aside == {"title": 2, "header": 1, "blank": 1, "no amount": 1, "total": 1, "text": 1}
    assert (stats.rows, stats.loaded) == (11, 4) == (len(rows), len(frame))
    said = "\n".join(stats.describe())
    assert "Read 11 rows: 4 loaded, 7 set aside" in said and "2 title" in said


@pytest.mark.parametrize("bad, message", [
    (row("", debit="5"), "entry_id is blank on 1 row, the first is row 4"),
    (row(date="", debit="5"), "posting_date is blank on 1 row, the first is row 4"),
    (row(acct="", name="", debit="5"), "the account is blank on 1 row, the first is row 4"),
    (row(debit="1.234,00"), "debit is not an amount on 1 row, the first is row 4 ('1.234,00')"),
    (row(debit="12.345"), "debit is not an amount"),
    (row(debit="inf"), "debit is not an amount"),
    (row(date="03/04/2025", debit="5"), "posting_date is not a date"),
    (row(date="45000", debit="5"), "posting_date is not a date"),
    (row(date="2025-02-30", debit="5"), "posting_date is not a date"),
    (row(debit="5", entered="2025-03-10 10:00+02:00"), "entered_at is not a date"),
])
def test_a_row_that_cannot_be_read_stops_the_import_and_is_named(bad, message):
    with pytest.raises(ExportError) as refused:
        bring([*entry("1"), bad])
    assert message in str(refused.value)


def test_a_slash_date_is_refused_with_the_way_to_state_it():
    with pytest.raises(ExportError, match="date_format"):
        bring(entry(date="03/04/2025"))
    frame, _ = bring(entry(date="03/04/2025"), date_format="%d/%m/%Y")
    assert set(frame["posting_date"]) == {pd.Timestamp("2025-04-03")}


@pytest.mark.parametrize("text, cents", [
    ("1,234.50", 123450), ("$1,234.50", 123450), ("(1,234.50)", -123450), ("-$1,234.50", -123450),
    ("1234.5", 123450), ("1,234.50-", -123450), ("0.10", 10), ("1234.500", 123450), (0.1 + 0.2, 30), (12, 1200),
])
def test_an_amount_is_read_as_exports_write_it(text, cents):
    frame, _ = bring([row(debit=text), row(credit=text, acct="1000")])
    assert round((frame["debit"] - frame["credit"]).iloc[0] * 100) == cents


@pytest.mark.parametrize("text", ["12,34.50", "1 234.50", "abc", "1.2.3", "--5", "(5", "5%", True, float("nan"), "1e3"])
def test_what_is_not_plainly_an_amount_is_refused(text):
    with pytest.raises(ExportError, match="debit is not an amount"):
        bring([row(debit=text)])


def test_a_comma_nobody_quoted_is_refused_not_read_as_two_amounts():
    # 1,200.00 without its quotes: a debit of 1 and a credit of 200, and one cell too many
    spilled = row(debit="1", credit="200.00") + [""]
    with pytest.raises(ExportError, match="more cells than headings on 1 row, the first is row 2"):
        bring([spilled])


def test_an_accounting_format_prints_a_zero_as_a_dash():
    frame, stats = bring([row(debit=" $ 1,200.00 ", credit=" $ -   "), row(acct="1000", debit=" $ -   ", credit=" $ 1,200.00 "),
                          ["Total", "", "", "", "", "", "$1,200.00", "$1,200.00"]])
    assert frame[["debit", "credit"]].to_numpy().tolist() == [[1200.0, 0.0], [0.0, 1200.0]]
    assert stats.unbalanced == 0


# --- totals ------------------------------------------------------------------------------

def test_subtotals_and_a_grand_total_are_each_compared():
    total = lambda a: ["Total", "", "", "", "", "", a, a]  # noqa: E731
    rows = [*entry("1"), total("100.00"), *entry("2", "40.00"), total("40.00"), total("140.00")]
    _, stats = bring(rows)
    assert stats.totals_checked == 3 and stats.set_aside["total"] == 3
    with pytest.raises(ExportError) as refused:
        bring([*entry("1"), total("100.00"), *entry("2", "40.00"), total("41.00")])
    assert "row 7" in str(refused.value) and "'2'" in str(refused.value) and "41.00" in str(refused.value)


def test_a_total_that_does_not_match_a_dropped_row_stops_the_import():
    with pytest.raises(ExportError, match="140.00"):
        bring([*entry("1"), ["Grand total", "", "", "", "", "", "140.00", "140.00"]])


def test_a_row_of_amounts_alone_is_a_total_and_is_compared():
    bare = lambda a: ["", "", "", "", "", "", a, a]  # noqa: E731
    _, stats = bring([*entry("1"), bare("100.00"), [], *entry("2", "40.00"), bare("40.00")])
    assert stats.set_aside == {"header": 1, "total": 2, "blank": 1} and stats.totals_checked == 2
    with pytest.raises(ExportError, match="the total on row 4"):
        bring([*entry("1"), bare("99.99")])


def test_an_account_whose_name_begins_with_total_is_a_line():
    frame, stats = bring([["Total Wine", *r[1:]] for r in entry()])
    assert len(frame) == 2 and "total" not in stats.set_aside


# --- what the export lacks ---------------------------------------------------------------

@pytest.mark.parametrize("missing, tests", [
    (("entered_at",), ["JET-02", "JET-03", "JET-04"]), (("created_by",), ["JET-12"]),
    (("source",), ["JET-05", "JET-12"]), (("account_type",), ["JET-05"]),
    (("description",), []), (("account_code",), []), (("account_name",), []),
])
def test_a_column_the_export_lacks_leaves_out_the_tests_that_need_it(missing, tests):
    rows = [*entry("1", journal="Manual", date="2025-03-31"),
            *[row("2", "2025-03-31", "4000", "Sales", "Revenue", credit="9.00", journal="Manual"),
              row("2", "2025-03-31", "1000", "Cash", "Asset", debit="9.00", journal="Manual")]]
    frame, stats = bring(rows, **_without(*missing))
    assert [gap.test_id for gap in jets.gaps(frame)] == tests
    assert stats.missing == missing


def test_what_stands_in_for_a_missing_value_is_marked():
    frame, _ = bring(entry(), **_without("entered_at", "created_by", "source", "account_type"))
    first = frame.iloc[0]
    assert (first.entered_at, first.entered_at_basis) == (pd.Timestamp("2025-03-10 12:00"), "none")
    assert (first.created_by, first.created_by_known) == ("unknown", False)
    assert (first.source, first.account_type) == ("Unknown", "Unknown")


def test_an_entry_date_without_a_time_is_known_only_to_the_day():
    frame, _ = bring(entry(entered="2025-03-11"))
    assert set(frame["entered_at_basis"]) == {"date"}
    assert set(frame["entered_at"]) == {pd.Timestamp("2025-03-11 12:00")}
    # a column of midnights was never timed; one midnight among times was
    frame, _ = bring(entry(entered="2025-03-11 00:00:00"))
    assert set(frame["entered_at_basis"]) == {"date"}
    frame, _ = bring([*entry("1", entered="2025-03-11 00:00"), *entry("2", entered="2025-03-11 09:30")])
    assert set(frame["entered_at_basis"]) == {"time"}


def test_a_blank_cell_is_marked_for_its_own_entry_only():
    frame, _ = bring([*entry("1", entered="", user=""), *entry("2")])
    by = frame.drop_duplicates("entry_id").set_index("entry_id")
    assert by["entered_at_basis"].to_dict() == {"1": "none", "2": "time"}
    assert by["created_by_known"].to_dict() == {"1": False, "2": True}


def test_a_source_or_type_in_no_table_becomes_unknown_and_is_named():
    frame, stats = bring([*entry("1", journal="gj"), *entry("2", journal="XX\u202e"), *entry("3", journal="ap")],
                         sources={"GJ": "Manual"})
    assert frame.drop_duplicates("entry_id")["source"].tolist() == ["Manual", "Unknown", "AP"]
    assert stats.unknown_sources == Counter({"XX\u202e": 2})
    said = "\n".join(stats.describe())
    assert "source" in said and "'XX\\u202e'" in said and "\u202e" not in said


# --- what an export does that a ledger does not ------------------------------------------

def test_an_entry_id_printed_once_is_carried_down_only_when_the_mapping_says_so():
    rows = [row("1", debit="100"), row("", "", acct="1000", credit="100"), [""],
            row("2", debit="5"), row("", "", acct="1000", credit="5")]
    with pytest.raises(ExportError, match="filled_down"):
        bring(rows)
    frame, _ = bring(rows, filled_down=["entry_id", "posting_date"])
    assert frame.groupby("entry_id")["debit"].sum().to_dict() == {"1": 100.0, "2": 5.0}
    # a blank row ends an entry: what follows it is not the entry above
    with pytest.raises(ExportError, match="entry_id is blank"):
        bring([*rows[:3], row("", debit="7")], filled_down=["entry_id", "posting_date"])


def test_what_is_carried_down_stops_at_the_next_entry():
    rows = [row("1", debit="5"), row("", "", credit="5", user=""), row("2", "", debit="5", user="")]
    with pytest.raises(ExportError, match="posting_date is blank on 1 row, the first is row 4"):
        bring(rows, filled_down=["entry_id", "posting_date", "created_by"])
    rows[2][1] = "2025-04-01"
    frame, _ = bring(rows, filled_down=["entry_id", "posting_date", "created_by"])
    assert frame["created_by_known"].tolist() == [True, True, False]


def test_a_row_that_only_names_the_entry_is_carried_down_too():
    frame, stats = bring([["7", "2025-03-10", "", "", "", "rent run"], row("", "", debit="5"), row("", "", credit="5")],
                         filled_down=["entry_id", "posting_date"])
    assert set(frame["entry_id"]) == {"7"} and stats.set_aside["no amount"] == 1


def test_a_heading_printed_again_on_a_new_page_is_not_a_line():
    _, stats = bring([*entry("1"), HEADER, *entry("2")])
    assert stats.set_aside == {"header": 2} and stats.entries == 2


def test_a_formula_that_failed_is_not_an_entry_id():
    with pytest.raises(ExportError, match="entry_id is a formula that failed on 2 rows"):
        bring(entry("#REF!"))


def test_a_negative_debit_is_a_credit_and_the_number_of_them_is_said():
    frame, stats = bring([row(debit="-50.00"), row(acct="1000", credit="-50.00")])
    assert frame[["debit", "credit"]].to_numpy().tolist() == [[0.0, 50.0], [50.0, 0.0]]
    assert stats.negative_lines == 2 and any("2 lines" in line for line in stats.describe())


def test_an_unbalanced_entry_is_loaded_and_counted():
    frame, stats = bring([*entry("1"), row("2", debit="5.00")])
    assert stats.unbalanced == 1 and "2" in set(frame["entry_id"])
    assert set(jets.run_all(frame, only=["JET-10"])["entry_id"]) == {"2"}


def test_one_id_on_several_dates_is_said_because_it_may_be_two_entries():
    _, stats = bring([*entry("1"), *entry("1", date="2026-03-10")])
    assert stats.split_dates == ("1",)
    assert any("more than one posting date" in line for line in stats.describe())


@pytest.mark.parametrize("year_end, date, year", [
    (12, "2025-07-01", 2025), (6, "2025-06-30", 2025), (6, "2025-07-01", 2026), (1, "2025-02-01", 2026)])
def test_the_fiscal_year_is_named_by_the_year_it_ends_in(year_end, date, year):
    frame, _ = bring(entry(date=date), year_end=year_end)
    assert set(frame["fiscal_year"]) == {year} and set(frame["period"]) == {int(date[5:7])}


def test_an_account_without_a_code_goes_by_its_name():
    frame, _ = bring(entry(), **_without("account_code"))
    assert set(frame["account_code"]) == {"Rent", "Cash"}


# --- the mapping file --------------------------------------------------------------------

@pytest.mark.parametrize("change, message", [
    ({"version": 2}, "version must be 1"), ({"colums": {}}, "unknown key(s): 'colums'"),
    ({"columns": {k: v for k, v in COLUMNS.items() if k != "entry_id"}}, "entry_id"),
    ({"columns": {k: v for k, v in COLUMNS.items() if k != "source"}}, "source is neither mapped nor in not_in_export"),
    ({"columns": {**COLUMNS, "amount": "Net"}}, "amount"),
    ({"columns": {k: v for k, v in COLUMNS.items() if k != "credit"}}, "debit and credit"),
    ({"columns": {**COLUMNS, "period": "P"}}, "'period'"), ({"columns": {**COLUMNS, "source": 3}}, "source"),
    ({"not_in_export": ["source"]}, "source is both mapped and in not_in_export"),
    ({"not_in_export": ["entry_id"]}, "entry_id"), (_without("account_code", "account_name"), "account"),
    ({"header_row": 0}, "header_row"), ({"header_row": True}, "header_row"), ({"date_format": "%m/%d"}, "date_format"),
    ({"date_format": "%Q"}, "date_format"), ({"entered_at_format": "%d %b"}, "entered_at_format"),
    ({"sources": {"GJ": "manual"}}, "sources"), ({"sources": {"GJ": "Manual", "gj": "AP"}}, "sources"),
    ({"account_types": {"Income": "Sales"}}, "account_types"), ({"filled_down": ["debit"]}, "filled_down"),
    ({"columns": {**COLUMNS, "entered_at": "Date"}}, "no date of keying"),
    ({"columns": {**COLUMNS, "credit": "Debit"}}, "mapped to one column"), ({"filled_down": "entry_id"}, "a list"),
    ({"sources": []}, "sources must be an object"), ({"not_in_export": ["memo"]}, "'memo'"),
    ({"columns": {**COLUMNS, "memo": "M"}}, "no such ledger column"), ({"date_format": 5}, "must be text"),
    ({"entered_at_format": "%m/%d/%Y %I:%M"}, "%I with %p"), ({"date_format": "%d/%m/%Y %d"}, "twice"),
    ({"date_format": "%d/%m/%Y%"}, "date_format"), ({**_without("source"), "filled_down": ["source"]}, "does not map"),
    ({"not_in_export": ["source", "source"]}, "a column twice"), ({"sheet": ""}, "sheet"), ({"columns": []}, "columns"),
])
def test_a_mapping_that_leaves_something_unsaid_or_unread_is_refused(change, message):
    with pytest.raises(ExportError) as refused:
        mapping(**change)
    assert message in str(refused.value)


@pytest.mark.parametrize("text", ["", "[]", "{", '{"version": 1, "version": 1, "columns": {}}', "[" * 100_000, "NaN"])
def test_text_that_is_not_a_mapping_is_refused(text):
    with pytest.raises(ExportError):
        parse_mapping(text)


def test_every_problem_in_a_mapping_is_named_at_once():
    with pytest.raises(ExportError) as refused:
        mapping(version=3, header_row=-1, sources={"x": "y"})
    assert all(word in str(refused.value) for word in ("version", "header_row", "sources"))


def test_a_column_the_export_does_not_have_or_has_twice_is_refused():
    with pytest.raises(ExportError, match="'Memo'"):
        import_rows([[h for h in HEADER if h != "Memo"]], mapping())
    with pytest.raises(ExportError, match="twice"):
        import_rows([[*HEADER, "Memo"], *entry()], mapping())
    with pytest.raises(ExportError, match="header_row"):
        import_rows([HEADER], mapping(header_row=5))
    with pytest.raises(ExportError, match="no line"):
        import_rows([HEADER], mapping())


# --- reading the file --------------------------------------------------------------------

def _csv(path, rows, encoding="utf-8"):
    text = io.StringIO()
    csv.writer(text).writerows(rows)
    path.write_bytes(text.getvalue().encode(encoding))
    return path


def _xlsx(path, rows, **sheets):
    book = openpyxl.Workbook()
    for r in rows:
        book.active.append(r)
    for name, others in sheets.items():
        sheet = book.create_sheet(name)
        for r in others:
            sheet.append(r)
    book.save(path)
    return path


def test_excel_and_csv_bring_in_the_same_ledger(tmp_path):
    rows = [HEADER, *entry("1"), *entry("2", "40.00")]
    from_csv, _ = import_rows(read_rows(_csv(tmp_path / "a.csv", rows, "utf-8-sig")), mapping())
    typed = [HEADER] + [[r[0], datetime.fromisoformat(r[1]), int(r[2]), *r[3:6], float(r[6] or 0) or None,
                         float(r[7] or 0) or None, r[8], r[9], datetime.fromisoformat(r[10])] for r in rows[1:]]
    from_xlsx, _ = import_rows(read_rows(_xlsx(tmp_path / "a.xlsx", typed)), mapping())
    pd.testing.assert_frame_equal(from_csv, from_xlsx)


def test_a_blank_row_in_excel_keeps_its_place_and_is_counted(tmp_path):
    rows = read_rows(_xlsx(tmp_path / "a.xlsx", [["Title"], [], HEADER, *entry()]))
    _, stats = import_rows(rows, mapping(header_row=3))
    assert stats.set_aside == {"title": 2, "header": 1} and stats.rows == 5


def test_a_cell_is_read_as_the_sheet_shows_it(tmp_path):
    path = _xlsx(tmp_path / "a.xlsx", [["Code", "Day", "Moment"], [100, datetime(2025, 3, 10), datetime(2025, 3, 10)], [6100]])
    book = openpyxl.load_workbook(path)
    book.active["A2"].number_format, book.active["B2"].number_format = "0000", "m/d/yyyy"
    book.save(path)
    assert read_rows(path)[1:] == [["0100", date(2025, 3, 10), datetime(2025, 3, 10)], [6100, None, None]]


def test_a_workbook_that_misstates_its_size_is_still_read_whole(tmp_path):
    good, bad = _xlsx(tmp_path / "a.xlsx", [HEADER, *entry()]), tmp_path / "b.xlsx"
    with zipfile.ZipFile(good) as old, zipfile.ZipFile(bad, "w") as new:
        for item in old.infolist():
            new.writestr(item, re.sub(rb'<dimension ref="[^"]*"', b'<dimension ref="A1:A1"', old.read(item)))
    assert b'ref="A1:A1"' in zipfile.ZipFile(bad).read("xl/worksheets/sheet1.xml")
    assert read_rows(bad) == read_rows(good)


def test_a_formula_with_no_saved_value_is_refused_not_read_as_blank(tmp_path):
    path = _xlsx(tmp_path / "a.xlsx", [HEADER, row(debit="=50+50"), row(acct="1000", credit=100.0)])
    with pytest.raises(ExportError, match="formula"):
        import_rows(read_rows(path), mapping())


def test_a_workbook_with_several_sheets_needs_one_named(tmp_path):
    path = _xlsx(tmp_path / "a.xlsx", [HEADER, *entry()], Notes=[["hello"]], Empty=[])
    with pytest.raises(ExportError, match="'Notes'"):
        read_rows(path)
    assert len(read_rows(path, "Sheet")) == 3
    with pytest.raises(ExportError, match="'Nope'"):
        read_rows(path, "Nope")


def test_a_file_that_is_not_an_export_is_one_message(tmp_path):
    (tmp_path / "bad.xlsx").write_bytes(b"not a workbook")
    (tmp_path / "old.xls").write_bytes(b"x")
    (tmp_path / "latin.csv").write_bytes("JE,Caf\u00e9\n".encode("latin-1"))
    (tmp_path / "quote.csv").write_text('JE,Memo\n1,"never closed\n')
    (tmp_path / "dir.csv").mkdir()
    for name, word in [("bad.xlsx", "workbook"), ("old.xls", ".xlsx"), ("latin.csv", "UTF-8"), ("quote.csv", "CSV"),
                       ("dir.csv", "regular file"), ("missing.csv", "missing.csv")]:
        with pytest.raises(ExportError, match=word):
            read_rows(tmp_path / name)
    with pytest.raises(ExportError, match="a CSV has none"):
        read_rows(_csv(tmp_path / "a.csv", [HEADER]), "Sheet1")


def test_a_mapping_file_that_cannot_be_read_is_one_message(tmp_path):
    (tmp_path / "big.json").write_text(" " * 70_000)
    (tmp_path / "latin.json").write_bytes(b'{"version": "\xe9"}')
    (tmp_path / "short.json").write_text('{"version": 1}')
    for name, word in [("big.json", "too large"), ("latin.json", "cannot be read"), ("short.json", "columns must be")]:
        with pytest.raises(ExportError, match=word) as refused:
            importer.load_mapping(tmp_path / name)
        assert name in str(refused.value)


# --- the command -------------------------------------------------------------------------

@pytest.fixture
def export(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "map.json").write_text(json.dumps({"version": 1, **_without("entered_at", "created_by")}))
    return _csv(tmp_path / "export.csv", [HEADER, *entry("1"), *entry("2", "40.00", journal="Manual"),
                                          ["Total", "", "", "", "", "", "140.00", "140.00"]])


def test_the_command_writes_a_ledger_the_other_commands_read(export, tmp_path, capsys):
    out = tmp_path / "books" / "company.csv"
    assert main(["import-ledger", str(export), "--map", "map.json", "--out", str(out)]) == 0
    said = " ".join(capsys.readouterr().out.split())
    for part in ("Read 6 rows: 4 loaded, 2 set aside (1 header, 1 total)", "2 entries", "debits 140.00", "credits 140.00",
                 "Not in this export: entered_at, created_by", "JET-03 After-hours posting: not run",
                 "--fiscal-year-end", "company.controls.json", "narrate"):
        assert part in said, part
    frame = load_csv(out)
    assert list(frame.columns[:len(REQUIRED_COLUMNS)]) == list(REQUIRED_COLUMNS)
    assert set(frame["entered_at_basis"]) == {"none"} and not frame["created_by_known"].any()
    assert not identity_path(out).exists()
    assert main(["test", str(out)]) == 0
    assert "4 did not run" in capsys.readouterr().out


def test_the_command_writes_nothing_when_it_refuses(export, tmp_path, capsys):
    out = tmp_path / "company.csv"
    export.write_text(export.read_text().replace("140.00,140.00", "141.00,141.00"))
    assert main(["import-ledger", str(export), "--map", "map.json", "--out", str(out)]) == 1
    assert "error:" in capsys.readouterr().out and not out.exists()


def test_the_command_guards_where_it_writes(export, tmp_path, capsys):
    before = export.read_bytes()
    assert main(["import-ledger", str(export), "--map", "map.json", "--out", str(export)]) == 2
    assert export.read_bytes() == before
    out = tmp_path / "pulled.csv"
    identity_path(out).write_text("{}")  # another ledger's identity: this one's reviews would be filed under it
    assert main(["import-ledger", str(export), "--map", "map.json", "--out", str(out)]) == 2
    assert not out.exists()
    (tmp_path / ".git").mkdir()
    assert main(["import-ledger", str(export), "--map", "map.json", "--out", str(tmp_path / "x.csv")]) == 2
    assert main(["import-ledger", str(export), "--map", "nope.json", "--out", "data/x.csv"]) == 1
    assert "nope.json" in capsys.readouterr().out
    assert main(["import-ledger", str(export), "--map", "map.json", "--out", "data/x.csv"]) == 0


def test_the_written_ledger_reads_back_as_the_one_imported(ledger, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _csv(tmp_path / "e.csv", _as_export(ledger))
    (tmp_path / "m.json").write_text(json.dumps(DEFAULT_MAP))
    assert main(["import-ledger", "e.csv", "--map", "m.json", "--out", "out.csv"]) == 0
    back = load_csv(tmp_path / "out.csv")
    key = ["posting_date", "entry_id", "line_no"]
    same = prepare(ledger[list(REQUIRED_COLUMNS)].sort_values(key).reset_index(drop=True))
    assert ledger_digest(back.sort_values(key).reset_index(drop=True)) == ledger_digest(same)


def test_the_importer_names_every_contract_column_once():
    known = {*importer.MAPPABLE, *importer.WORKED_OUT} - {"amount"}
    assert known == set(REQUIRED_COLUMNS)


# --- what a review found: each of these loaded wrong, or was refused for no good reason ---

SMALL = ["JE", "Date", "Account", "Memo", "Debit", "Credit"]
SMALL_MAP = {"columns": {"entry_id": "JE", "posting_date": "Date", "account_name": "Account", "description": "Memo",
                         "debit": "Debit", "credit": "Credit"},
             "not_in_export": ["entered_at", "created_by", "source", "account_type", "account_code"]}
NET_MAP = {"columns": {**{k: v for k, v in SMALL_MAP["columns"].items() if k not in ("debit", "credit")}, "amount": "Net"},
           "not_in_export": SMALL_MAP["not_in_export"]}
FILLED = {"filled_down": ["entry_id", "posting_date"]}
DAY = "2025-03-10"
RENT = [["1", DAY, "Rent", "m", "100.00", ""], ["", "", "Cash", "m", "", "100.00"]]


def small(rows, header=SMALL, **changes):
    return import_rows([header, *rows], parse_mapping(json.dumps({"version": 1, **SMALL_MAP, **changes})))


def said(stats):
    return "\n".join(stats.describe())


@pytest.mark.parametrize("subtotal", [
    ["1", DAY, "Total", "", "100.00", "100.00"], ["", "", "Entry total", "", "100.00", "100.00"],
    ["", "", "2 lines", "total", "100.00", "100.00"], ["", "Overall Total", "", "", "100.00", "100.00"]])
def test_a_subtotal_labelled_in_any_column_is_not_a_line(subtotal):
    frame, stats = small([*RENT, subtotal], **FILLED)
    assert len(frame) == 2 and stats.totals_checked == 1
    subtotal[4] = subtotal[5] = "99.00"
    with pytest.raises(ExportError, match="the total on row 4"):
        small([*RENT, subtotal], **FILLED)


def test_a_subtotal_of_a_signed_column_is_not_a_line_of_nothing():
    rows = [["1", DAY, "Rent", "m", "100.00"], ["", "", "Cash", "m", "-100.00"], ["", "", "Total", "", "0.00"]]
    frame, stats = small(rows, header=[*SMALL[:4], "Net"], **{**NET_MAP, **FILLED})
    assert len(frame) == 2 and "net" in said(stats)


def test_a_line_with_both_a_debit_and_a_credit_is_refused():
    with pytest.raises(ExportError, match="debit and credit are both filled on 1 row, the first is row 4"):
        small([*RENT, ["", "", "2 lines", "", "100.00", "100.00"]], **FILLED)
    # the same check catches an unquoted 1,200.00 where a CSV leaves out the blanks at the end of a row
    with pytest.raises(ExportError, match="both filled"):
        small([["1", DAY, "Rent", "m", "1", "200.00"]])


def test_a_bare_subtotal_beside_a_balance_nobody_mapped_is_still_a_total():
    rows = [[*RENT[0], "100.00"], [*RENT[1], "0.00"], ["", "", "", "", "100.00", "100.00", "0.00"]]
    _, stats = small(rows, header=[*SMALL, "Balance"], **FILLED)
    assert stats.totals_checked == 1 and "Not used: 'Balance'" in said(stats)


def test_an_account_named_like_a_total_inside_an_entry_is_asked_about():
    with pytest.raises(ExportError, match="cannot be told from a total on 1 row, the first is row 3"):
        small([RENT[0], ["", "", "Total Fire Protection", "m", "", "100.00"]], **FILLED)


def test_a_column_of_dates_and_text_is_refused_because_the_dates_may_be_swapped():
    # 10/03/2025, day first, opened in a US Excel: a date in October. 13/03/2025 stayed text.
    rows = [["1", datetime(2025, 10, 3), "Rent", "m", 100, None], ["1", "13/03/2025", "Cash", "m", None, 100]]
    for how in ({}, {"date_format": "%d/%m/%Y"}):
        with pytest.raises(ExportError, match="posting_date holds dates .*row 2.* and text .*row 3"):
            small(rows, **how)
    rows[1][1] = DAY  # written year first there is nothing to swap
    assert small(rows)[1].loaded == 2


@pytest.mark.parametrize("line", [["", DAY, "Payroll", "m", "900.00", ""], ["", "2025-03-11", "Payroll", "m", "900.00", ""]])
def test_an_entry_with_no_number_of_its_own_is_not_joined_to_the_one_above(line):
    rest = ["", "", "Cash", "m", "", "900.00"]
    with pytest.raises(ExportError, match="entry_id is blank on a row that gives its own posting_date on 1 row"):
        small([*RENT, line, rest], **FILLED)


def test_a_carried_id_stops_where_the_date_changes():
    rows = [RENT[0], ["", DAY, *RENT[1][2:]]]
    assert small(rows, filled_down=["entry_id"])[1].entries == 1
    rows[1][1] = "2025-03-11"
    with pytest.raises(ExportError, match="its own posting_date"):
        small(rows, filled_down=["entry_id"])


@pytest.mark.parametrize("fmt, cell, day", [
    ("%m%d%Y", 1122025, "2025-01-12"), ("%d%m%Y", 1032025, "2025-03-01"), ("%m%d%y", "11225", "2025-01-12"),
    ("%Y%m%d", 20250310, "2025-03-10"), ("%m%d%Y", "122025", None), ("%d/%m/%Y", "1/3/2025", "2025-03-01")])
def test_a_date_that_lost_its_leading_zero_is_not_read_as_another_day(fmt, cell, day):
    rows = [["1", cell, *r[2:]] for r in RENT]
    if day is None:
        with pytest.raises(ExportError, match="posting_date is not a date"):
            small(rows, date_format=fmt)
    else:
        assert set(small(rows, date_format=fmt)[0]["posting_date"]) == {pd.Timestamp(day)}


def test_what_no_total_covers_is_said():
    second = [["2", DAY, "Rent", "m", "40.00", ""], ["", "", "Cash", "m", "", "40.00"]]
    _, stats = small([*RENT, ["Total", "", "", "", "100.00", "100.00"], *second], **FILLED)
    assert "2 lines stand below the last total" in said(stats)
    _, stats = small([*RENT, *second], **FILLED)
    assert "prints no total" in said(stats) and "below the last total" not in said(stats)


@pytest.mark.parametrize("text, read", [("1.500", False), ("12.500", False), ("0.500", True), ("1234.500", True)])
def test_a_dot_before_three_digits_may_be_a_thousands_separator(text, read):
    rows = [["1", DAY, "Rent", "m", text, ""], ["1", DAY, "Cash", "m", "", text]]
    if read:
        assert small(rows)[1].loaded == 2
    else:
        with pytest.raises(ExportError, match="debit is not an amount"):
            small(rows)


@pytest.mark.parametrize("cell", ["2.02503E+11", "#######", 1.23456789012345e16, 12345678901234500, datetime(2025, 3, 1),
                                  date(2025, 3, 1)])
def test_an_id_a_spreadsheet_has_changed_is_refused(cell):
    with pytest.raises(ExportError, match="entry_id was changed by a spreadsheet on 2 rows"):
        small([[cell, *r[1:2], *r[2:]] for r in RENT])


def test_one_id_under_two_sources_is_said_because_it_may_be_two_entries():
    _, stats = bring([*entry("1001", journal="AR"), *entry("1001", journal="AP")])
    assert "'1001'" in said(stats) and "more than one source" in said(stats)


def test_a_ledger_with_one_side_only_is_refused():
    for rows in ([["1", DAY, "Rent", "m", "100.00", ""], ["1", DAY, "Cash", "m", "", "-100.00"]],
                 [["1", DAY, "Rent", "m", "", "-100.00"], ["1", DAY, "Cash", "m", "100.00", ""]]):
        with pytest.raises(ExportError, match="every amount is a debit"):
            small(rows)
    with pytest.raises(ExportError, match="every amount is a credit"):
        small([["1", DAY, "Rent", "m", "", "100.00"]])


def test_columns_nobody_mapped_are_named():
    rows = [[*RENT[0], "USD"], [*RENT[1], "JPY"]]
    assert "Not used: 'Currency'" in said(small(rows, header=[*SMALL, "Currency"], **FILLED)[1])


def test_a_memo_on_the_row_that_names_the_entry_is_carried_when_stated_and_counted_when_not():
    rows = [["1", DAY, "", "Invoice 881"], ["", "", "Rent", "", "100.00", ""], ["", "", "Cash", "own", "", "100.00"]]
    _, stats = small(rows, **FILLED)
    assert "description is blank on 1 line" in said(stats)
    frame, _ = small(rows, filled_down=["entry_id", "posting_date", "description"])
    assert frame["description"].tolist() == ["Invoice 881", "own"]


def test_an_entry_id_alone_on_its_row_names_the_lines_below():
    rows = [["JE-1"], ["", DAY, *RENT[0][2:]], ["", DAY, *RENT[1][2:]]]
    assert set(small(rows, filled_down=["entry_id"])[0]["entry_id"]) == {"JE-1"}


def test_headings_printed_inside_an_entry_do_not_end_it_and_what_does_is_said():
    assert small([RENT[0], SMALL, RENT[1]], **FILLED)[1].entries == 1
    with pytest.raises(ExportError, match="entry_id is blank .*a blank row"):
        small([RENT[0], [], RENT[1]], **FILLED)


def test_pounds_and_euros_are_read():
    assert small([["1", DAY, "Rent", "m", "\u00a31,200.00", ""], ["1", DAY, "Cash", "m", "", "\u20ac1,200.00"]])[1].unbalanced == 0


def test_a_format_in_a_message_is_quoted():
    with pytest.raises(ExportError) as refused:
        small(RENT, date_format="%d/%m/%Y\u202e")
    assert "\u202e" not in str(refused.value) and "\\u202e" in str(refused.value)


def test_an_entry_id_needs_a_column_of_its_own():
    with pytest.raises(ExportError, match="entry_id must have a column of its own"):
        small(RENT, columns={**SMALL_MAP["columns"], "entry_id": "Date"})


def test_a_damaged_or_locked_workbook_is_one_message(tmp_path):
    good = _xlsx(tmp_path / "good.xlsx", [HEADER, *entry()])
    raw = good.read_bytes()
    with zipfile.ZipFile(good) as book:
        at = book.getinfo("xl/worksheets/sheet1.xml").header_offset + 60
    (tmp_path / "bad.xlsx").write_bytes(raw[:at] + b"\xff" * 40 + raw[at + 40:])
    locked = bytearray(raw)
    for sign, flag in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        start = 0
        while (start := locked.find(sign, start)) >= 0:
            locked[start + flag] |= 1
            start += 4
    (tmp_path / "locked.xlsx").write_bytes(bytes(locked))
    for name in ("bad.xlsx", "locked.xlsx"):
        with pytest.raises(ExportError, match="workbook"):
            read_rows(tmp_path / name)
    with pytest.raises(ExportError, match="no sheet holds anything"):
        read_rows(_xlsx(tmp_path / "empty.xlsx", []))


def test_what_is_written_is_what_was_read_or_nothing_is(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "m.json").write_text(json.dumps({"version": 1, **SMALL_MAP}))
    rows = [["1", DAY, "Rent", "a\rb", "100.00", ""], ["1", DAY, "Cash", 'say "hi"\r\nthere', "", "100.00"]]
    _csv(tmp_path / "e.csv", [SMALL, *rows])
    argv = ["import-ledger", "e.csv", "--map", "m.json", "--out", "out.csv"]
    assert main(argv) == 0
    assert load_csv(tmp_path / "out.csv")["description"].tolist() == ["a\nb", 'say "hi"\nthere']
    before = (tmp_path / "out.csv").read_bytes()
    monkeypatch.setattr(importer, "load_csv", lambda path: load_csv(path).iloc[:1])
    assert main(argv) == 1 and "did not read back" in capsys.readouterr().out
    assert (tmp_path / "out.csv").read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["e.csv", "m.json", "out.csv"]


def test_a_character_no_csv_can_hold_is_refused():
    with pytest.raises(ExportError, match="description holds a NUL character"):
        small([[*RENT[0][:3], "a\x00b", "100.00", ""], RENT[1]], **FILLED)
