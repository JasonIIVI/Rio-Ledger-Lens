"""Bring in a ledger as an accounting system exports it, through a mapping file.

No system exports the columns ``schema`` asks for, so a mapping file says which of the
export's columns is which, and this module rewrites the rows into that shape. The design
is ``docs/import-ledger.md``. What it holds to:

* every row read is loaded or counted by kind, and a row it cannot read stops the import;
* a total the export prints is compared, to the cent, with the rows above it;
* a value the export does not have is written as a stand-in and marked (``schema.MARK_COLUMNS``),
  so the tests that would read it leave the entry out;
* nothing is guessed: not a column, not an entry, not whether a day or a month comes first.

A row is numbered as a spreadsheet numbers it, from 1 at the top of the file. In a CSV that
is a record: a quoted cell that spans two lines is still one row.
"""

from __future__ import annotations

import csv
import json
import math
import os
import re
import stat
import tempfile
import warnings
import zipfile
import zlib
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path
from xml.etree.ElementTree import ParseError

import openpyxl
import pandas as pd
from openpyxl.utils.exceptions import InvalidFileException

from .ingest import known_values, ledger_digest, load_csv, plural, prepare, quote
from .schema import ACCOUNT_TYPES, REQUIRED_COLUMNS, SOURCES, UNKNOWN

VERSION = 1
KEYS = ("version", "sheet", "header_row", "columns", "date_format", "entered_at_format",
        "filled_down", "sources", "account_types", "not_in_export")
#: The ledger columns a mapping file may name, ``amount`` standing for debit and credit in one.
MAPPABLE = ("entry_id", "posting_date", "entered_at", "account_code", "account_name", "account_type",
            "description", "debit", "credit", "amount", "source", "created_by")
#: The ones no export is asked for: they follow from the rest.
WORKED_OUT = ("line_no", "fiscal_year", "period")
#: What an export may lack, if the mapping file says so.
OPTIONAL = ("entered_at", "account_code", "account_name", "account_type", "description", "source",
            "created_by")
#: What an export may print on an entry's first row only.
FILLABLE = ("entry_id", "posting_date", "entered_at", "description", "source", "created_by")
_AMOUNTS = ("debit", "credit", "amount")
#: What the ledger file holds: the contract's columns, then the marks.
WRITTEN_COLUMNS = (*REQUIRED_COLUMNS, "entered_at_basis", "created_by_known")
#: Stands in for a user the export does not name; ``created_by_known`` is what says so.
NO_USER = "unknown"
#: A mapping file is a page of text; a file this size is something else.
MAX_MAPPING_BYTES = 64 * 1024
#: A message lists this many of a kind, then counts the rest.
_LISTED = 5

#: "Total for JE-1", "Grand total", "Entry total:": how a total is labelled. The first may also
#: begin an account's name (Total Fire Protection); the second is nothing but a label.
_TOTAL = re.compile(r"(?:grand|report|sub)?[\s-]*totals?\b", re.IGNORECASE)
_LABEL = re.compile(r"(?:[^\W\d_]+[\s-]+){0,2}(?:sub)?totals?\s*:?", re.IGNORECASE)
_SAYS_TOTAL = re.compile(r"\b(?:sub)?totals?\b", re.IGNORECASE)
#: Two numbers in a date format with nothing between them.
_TOUCHING = re.compile(r"%[YymdjHIMS]%[YymdjHIMS]")
#: What a spreadsheet shows, and saves to a CSV, for a number too long for its cell.
_CUT_SHORT = re.compile(r"[0-9]\.[0-9]+E\+[0-9]+|#{2,}")
_AMOUNT = re.compile(r"(?P<open>\()?(?P<sign>[-+])?(?P<whole>[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)?"
                     r"(?:\.(?P<part>[0-9]*))?(?P<close>\))?(?P<after>-)?")
_ISO = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})"
                  r"(?:[T ]([0-9]{2}):([0-9]{2})(?::([0-9]{2})(?:\.[0-9]+)?)?)?")
#: No amount is this large, and below it whole cents are exact in a float.
_AMOUNT_CEILING = 1e13
#: A year outside these is a typing error, or a date pandas cannot hold.
_YEARS = range(1900, 2200)
#: What a spreadsheet leaves in a cell whose formula failed.
_SHEET_ERRORS = frozenset({"#N/A", "#REF!", "#VALUE!", "#DIV/0!", "#NAME?", "#NULL!", "#NUM!",
                           "#SPILL!", "#CALC!"})
_NOON = time(12)
_MIDNIGHT = time(0)

Row = Sequence[object]


class ExportError(ValueError):
    """An export, or its mapping file, that cannot be brought in."""


# --- the mapping file --------------------------------------------------------------------

@dataclass(frozen=True)
class ColumnMap:
    """What a mapping file states. Built by :func:`parse_mapping`, which checks it."""

    columns: Mapping[str, str]
    header_row: int = 1
    sheet: str | None = None
    date_format: str | None = None
    entered_at_format: str | None = None
    filled_down: tuple[str, ...] = ()
    #: the export's name for a source or an account type, case folded, to the ledger's
    sources: Mapping[str, str] = field(default_factory=dict)
    account_types: Mapping[str, str] = field(default_factory=dict)
    not_in_export: tuple[str, ...] = ()


def _listed(items: Sequence[str], most: int = _LISTED) -> str:
    more = len(items) - most
    return ", ".join(items[:most]) + (f" and {more} more" if more > 0 else "")


def _format_problem(fmt: object) -> str | None:
    """Why ``fmt`` cannot state how a date is written, or None.

    Only the directives that mean one thing are taken, and an hour on a 12-hour clock needs
    its AM or PM: without it ``strptime`` reads an afternoon as a morning and says nothing,
    and so it does with a PM beside a 24-hour clock.
    """
    if not isinstance(fmt, str):
        return "must be text such as %m/%d/%Y"
    found = re.findall(r"%(.)", fmt, re.DOTALL)
    odd = sorted({d for d in found if d not in "YymdBbjHIpMSfAa%"})
    if odd or "%" in re.sub(r"%.", "", fmt, flags=re.DOTALL):
        return f"holds what is no date directive here ({quote(fmt)})"
    if len(set(found)) < len(found):
        return f"gives one directive twice ({quote(fmt)})"
    day = "j" in found or ("d" in found and bool({"m", "b", "B"} & set(found)))
    if not day or not {"Y", "y"} & set(found):
        return f"must give the day, the month and the year ({quote(fmt)})"
    if ("I" in found) != ("p" in found) or {"H", "I"} <= set(found):
        return f"must give an hour as %H, or as %I with %p ({quote(fmt)})"
    return None


def _table(name: str, value: object, allowed: Sequence[str], problems: list[str]) -> dict[str, str]:
    """A translation table, its keys case folded."""
    if not isinstance(value, dict):
        problems.append(f"{name} must be an object")
        return {}
    wrong = [quote(v) for v in value.values() if v not in allowed]
    if wrong:
        problems.append(f"{name} may translate to {', '.join(allowed)}, not {_listed(wrong)}")
    table = {_plain(key).casefold(): v for key, v in value.items()}
    if len(table) < len(value) or "" in table:
        problems.append(f"{name} names one value twice (case does not count) or a blank one")
    return table


def _names(name: str, value: object, allowed: Sequence[str], problems: list[str]) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        problems.append(f"{name} must be a list of column names")
        return ()
    wrong = [quote(v) for v in value if v not in allowed]
    if wrong:
        problems.append(f"{name} may hold {', '.join(allowed)}, not {_listed(wrong)}")
    if len(set(value)) < len(value):
        problems.append(f"{name} names a column twice")
    return tuple(value)


def _column_problems(columns: Mapping[str, str], absent: Sequence[str]) -> list[str]:
    """What is wrong with the columns as a set: each one mapped, or said not to be there."""
    problems = []
    for name in ("entry_id", "posting_date"):
        if name not in columns:
            problems.append(f"columns must map {name}")
    pair = [name for name in ("debit", "credit") if name in columns]
    if "amount" in columns and pair:
        problems.append("map amount, or debit and credit, not both")
    elif "amount" not in columns and len(pair) < 2:
        problems.append("columns must map debit and credit, or amount")
    for name in OPTIONAL:
        if name in columns and name in absent:
            problems.append(f"{name} is both mapped and in not_in_export")
        elif name not in columns and name not in absent:
            problems.append(f"{name} is neither mapped nor in not_in_export")
    if "account_code" in absent and "account_name" in absent:
        problems.append("an account code or an account name is needed")
    if len(pair) == 2 and columns["debit"] == columns["credit"]:
        problems.append("debit and credit are mapped to one column; a signed one is amount")
    if list(columns.values()).count(columns.get("entry_id", "")) > 1:
        problems.append("entry_id must have a column of its own: sharing one would join entries")
    if columns.get("entered_at", "") == columns.get("posting_date"):
        # The tests on when an entry was keyed would then judge the posting date, and look run.
        problems.append("entered_at and posting_date are mapped to one column: if the export has no date "
                        "of keying, put entered_at in not_in_export")
    return problems


def parse_mapping(text: str) -> ColumnMap:
    """The mapping in the text of a mapping file; :class:`ExportError` names everything wrong with it."""
    twice: list[str] = []

    def no_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
        twice.extend(key for key, count in Counter(key for key, _ in pairs).items() if count > 1)
        return dict(pairs)

    def no_constant(name: str) -> object:
        raise ValueError(f"{name} is not JSON")

    try:
        payload = json.loads(text, object_pairs_hook=no_duplicates, parse_constant=no_constant)
    except json.JSONDecodeError as exc:
        raise ExportError(f"not JSON ({exc})") from None
    except (ValueError, RecursionError) as exc:
        raise ExportError(f"not JSON a mapping file can hold ({type(exc).__name__})") from None
    if not isinstance(payload, dict):
        raise ExportError("must hold a JSON object with version and columns")

    problems: list[str] = []
    if twice:
        problems.append("key(s) given twice: " + _listed([quote(key) for key in sorted(set(twice))]))
    unknown = sorted(set(payload) - set(KEYS))
    if unknown:
        problems.append("unknown key(s): " + _listed([quote(key) for key in unknown]))
    version = payload.get("version")
    if not (type(version) is int and version == VERSION):
        problems.append(f"version must be {VERSION}")
    header_row = payload.get("header_row", 1)
    if not (type(header_row) is int and header_row >= 1):
        problems.append("header_row must be a whole number, 1 for the first row")
        header_row = 1
    sheet = payload.get("sheet")
    if "sheet" in payload and not (isinstance(sheet, str) and sheet):
        problems.append("sheet must be the name of a sheet")
    for name in ("date_format", "entered_at_format"):
        problem = _format_problem(payload[name]) if name in payload else None
        if problem:
            problems.append(f"{name} {problem}")
    absent = _names("not_in_export", payload.get("not_in_export", []), OPTIONAL, problems)
    filled = _names("filled_down", payload.get("filled_down", []), FILLABLE, problems)
    sources = _table("sources", payload.get("sources", {}), SOURCES, problems)
    account_types = _table("account_types", payload.get("account_types", {}), ACCOUNT_TYPES, problems)

    columns: dict[str, str] = {}
    given = payload.get("columns")
    if not isinstance(given, dict):
        problems.append("columns must be an object: the ledger's name for each column, then the export's")
    else:
        for name, heading in given.items():
            if name not in MAPPABLE:
                problems.append(f"columns cannot map {quote(name)}: "
                                + ("it is worked out" if name in WORKED_OUT else "no such ledger column"))
            elif not isinstance(heading, str) or not _heading(heading):
                problems.append(f"columns must give the export's heading for {name}, as text")
            columns[name] = _heading(heading)
        problems += _column_problems(columns, absent)
        unmapped = [name for name in filled if name in FILLABLE and name not in columns]
        if unmapped:
            problems.append(f"filled_down names {', '.join(unmapped)}, which columns does not map")
    if problems:
        raise ExportError("; ".join(problems))
    return ColumnMap(columns, header_row, sheet, payload.get("date_format"), payload.get("entered_at_format"),
                    filled, sources, account_types, absent)


# --- reading the files -------------------------------------------------------------------

def _check_file(path: Path) -> os.stat_result:
    """A file that can be read to its end: not a directory, nor a pipe a read would wait on."""
    try:
        status = os.stat(path)
    except (OSError, ValueError) as exc:
        raise ExportError(f"{path}: cannot be read ({exc})") from None
    if not stat.S_ISREG(status.st_mode):
        raise ExportError(f"{path}: not a regular file")
    return status


def load_mapping(path: str | Path) -> ColumnMap:
    path = Path(path)
    if _check_file(path).st_size > MAX_MAPPING_BYTES:
        raise ExportError(f"{path}: too large to be a mapping file")
    try:
        return parse_mapping(path.read_bytes().decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError) as exc:
        raise ExportError(f"{path}: cannot be read ({exc})") from None
    except ExportError as exc:
        raise ExportError(f"{path}: {exc}") from None


def _read_csv(path: Path) -> list[Row]:
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            # strict: a quote that is never closed would swallow the rest of the file as one cell
            return list(csv.reader(handle, strict=True))
    except UnicodeDecodeError:
        raise ExportError(f"{path}: not UTF-8 text; save it as CSV UTF-8, or as .xlsx") from None
    except csv.Error as exc:
        raise ExportError(f"{path}: not a CSV that can be read ({exc})") from None
    except OSError as exc:
        raise ExportError(f"{path}: cannot be read ({exc})") from None


def _cell_value(value: object, number_format: object) -> object:
    """A cell as the sheet shows it, where its value alone does not say: the zeros a code is
    padded with by its format, and a date with no time of day, which is stored as midnight."""
    shown = number_format if isinstance(number_format, str) else ""
    if isinstance(value, datetime) and value.time() == _MIDNIGHT and "h" not in shown.lower():
        return value.date()
    if type(value) is int and value >= 0 and re.fullmatch(r"0{2,}", shown):
        return str(value).zfill(len(shown))
    return value


def _sheet_rows(values: openpyxl.Workbook, formulas: openpyxl.Workbook, name: str) -> list[Row]:
    """One sheet's rows, all of one width, blank ones kept so that a row keeps its number."""
    rows: list[list[object]] = []
    shown, written = values[name], formulas[name]
    for sheet in (shown, written):
        # The size a file states for its sheet is what a reader stops at, and some exporters
        # state it wrong: rows and columns past it would be left out in silence.
        sheet.reset_dimensions()
    for cells, sources in zip(shown.rows, written.rows):
        for cell, source in zip(cells, sources):
            # "str" is a formula whose saved result is empty text, which is a blank cell
            if cell.value is None and source.data_type == "f" and cell.data_type != "str":
                raise ExportError(f"{source.coordinate} holds a formula with no saved value: open the workbook, "
                                  "save it, and import it again")
        rows.append([_cell_value(cell.value, cell.number_format if cell.value is not None else None)
                     for cell in cells])
    width = max(map(len, rows), default=0)
    return [row + [None] * (width - len(row)) for row in rows]


def _read_workbook(path: Path, sheet: str | None) -> list[Row]:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # openpyxl's, on styles and extensions it leaves out
            values = openpyxl.load_workbook(path, read_only=True, data_only=True)
            formulas = openpyxl.load_workbook(path, read_only=True)
            try:
                names = [ws.title for ws in values.worksheets]
                if sheet is not None:
                    if sheet not in names:
                        raise ExportError(f"no sheet named {quote(sheet)}; it has {_listed([quote(n) for n in names])}")
                    return _sheet_rows(values, formulas, sheet)
                read = {name: _sheet_rows(values, formulas, name) for name in names}
            finally:
                values.close()
                formulas.close()
    except ExportError as exc:
        raise ExportError(f"{path}: {exc}") from None
    except (InvalidFileException, zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, ParseError, OSError,
            KeyError, ValueError, TypeError, AttributeError, IndexError) as exc:
        # what openpyxl raises on a damaged one, and zipfile on one with a password (RuntimeError)
        raise ExportError(f"{path}: not a workbook that can be read ({type(exc).__name__})") from None
    filled = [name for name, rows in read.items() if any(_plain(cell) for row in rows for cell in row)]
    if len(filled) > 1:
        raise ExportError(f"{path}: more than one sheet holds something ({_listed([quote(n) for n in filled])}); "
                          "name the ledger's with sheet in the mapping file")
    if not filled:
        raise ExportError(f"{path}: no sheet holds anything that can be read (a Strict Open XML workbook looks "
                          "empty here: save it as an ordinary .xlsx)")
    return read[filled[0]]


def read_rows(path: str | Path, sheet: str | None = None) -> list[Row]:
    """Every row of a CSV or an Excel workbook, blank ones too, as the file holds them."""
    path = Path(path)
    _check_file(path)
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        return _read_workbook(path, sheet)
    if suffix != ".csv":
        raise ExportError(f"{path}: only .csv and .xlsx can be read; save the export as one of them")
    if sheet is not None:
        raise ExportError(f"{path}: the mapping file names a sheet, and a CSV has none")
    return _read_csv(path)


# --- reading a cell ----------------------------------------------------------------------

def _plain(value: object) -> str:
    """A cell as text without the space around it. A code a sheet holds as a number is the
    whole number it shows."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        value = int(value)
    return str(value).strip()


def _heading(value: object) -> str:
    """A column heading on one line: a sheet wraps long ones."""
    return " ".join(_plain(value).split())


def _cents(value: object) -> int | None:
    """An amount in whole cents, or None for what is not plainly one.

    A comma must sit where a thousands separator sits, and a fraction of a cent is refused:
    "1.234,00" is a European 1,234.00, and reading it as 1.23 would be a number, only wrong.
    So is "1.500", which is 1.50 with a zero to spare or a European fifteen hundred.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if not math.isfinite(value) or abs(value) >= _AMOUNT_CEILING:
            return None
        cents = round(value * 100)
        return cents if abs(value * 100 - cents) < 0.01 else None
    text = _plain(value)
    before, sign, after = re.sub("[\u00a3\u20ac]", "$", text).partition("$")
    if sign and before.strip() in ("", "-", "("):
        text = before.strip() + after.strip()
    if text == "-":  # how a sheet's accounting format prints a zero
        return 0
    match = _AMOUNT.fullmatch(text)
    if match is None or not (match["whole"] or match["part"]):
        return None
    minus = [bool(match["open"]), match["sign"] == "-", bool(match["after"])]
    if bool(match["open"]) != bool(match["close"]) or sum(minus) > 1 or (match["sign"] and any(minus[::2])):
        return None
    whole, part = (match["whole"] or "0").replace(",", ""), match["part"] or ""
    if part[2:].strip("0") or len(whole) > 13:
        return None
    if len(part) == 3 and re.fullmatch("[1-9][0-9]{0,2}", match["whole"] or ""):
        return None
    cents = int(whole) * 100 + int(part[:2].ljust(2, "0"))
    return -cents if any(minus) else cents


def _moment(value: object, fmt: str | None) -> tuple[datetime, bool] | None:
    """A date cell and whether it gives a time of day, or None for what cannot be read one way."""
    if isinstance(value, datetime):
        found, timed = value, True
    elif isinstance(value, date):
        found, timed = datetime.combine(value, _MIDNIGHT), False
    elif fmt is not None:
        text, touching = _plain(value), _TOUCHING.search(fmt) is not None
        if touching and text.isdigit():
            # A sheet holds 01122025 as the number 1122025, and strptime reads that as 2 November.
            text = text.zfill(len(datetime(2025, 1, 2).strftime(fmt)))
        try:
            found, timed = datetime.strptime(text, fmt), "%H" in fmt or "%I" in fmt
        except ValueError:
            return None
        if touching and found.strftime(fmt).casefold() != text.casefold():
            return None
    else:
        match = _ISO.fullmatch(_plain(value))
        if match is None:
            return None
        try:
            year, month, day, hour, minute, second = (int(part or 0) for part in match.groups())
            found, timed = datetime(year, month, day, hour, minute, second), match[4] is not None
        except ValueError:  # the 30th of February
            return None
    return (found, timed) if found.year in _YEARS else None


def _changed(value: object) -> bool:
    """Whether a spreadsheet has already made something else of an id or a code: a date of 3-25,
    or a number too long for it, whose last digits are gone. Two ids can then look like one."""
    if isinstance(value, (date, time)):
        return True
    if isinstance(value, (int, float)):
        return abs(value) >= 1e15
    return _CUT_SHORT.fullmatch(_plain(value)) is not None


# --- the rows ----------------------------------------------------------------------------

@dataclass
class ImportStats:
    """What an import read, set aside and could not translate. Every row is counted here."""

    rows: int = 0
    loaded: int = 0
    set_aside: Counter[str] = field(default_factory=Counter)
    entries: int = 0
    debit_cents: int = 0
    credit_cents: int = 0
    totals_checked: int = 0
    lines_below_totals: int = 0
    net_totals: bool = False
    missing: tuple[str, ...] = ()
    unused: tuple[str, ...] = ()
    negative_lines: int = 0
    unbalanced: int = 0
    #: ids that may be two entries read as one: more than one posting date, more than one source
    split_dates: tuple[str, ...] = ()
    split_sources: tuple[str, ...] = ()
    codeless_lines: int = 0
    unknown_sources: Counter[str] = field(default_factory=Counter)
    unknown_types: Counter[str] = field(default_factory=Counter)
    blanks: Counter[str] = field(default_factory=Counter)

    def describe(self) -> list[str]:
        """What to print, each item a line; a value from the export is quoted."""
        aside = sum(self.set_aside.values())
        kinds = ", ".join(f"{count:,} {kind}" for kind, count in self.set_aside.items())
        agree = {0: "The export prints no total to compare",
                 1: "The export's own total agrees with the rows above it"}.get(
            self.totals_checked, f"The export's {self.totals_checked:,} totals agree with the rows above them")
        if self.totals_checked and self.net_totals:
            agree += ", as net figures"
        if self.totals_checked and self.lines_below_totals:
            agree += (f"; {plural(self.lines_below_totals, 'line stands', 'lines stand')} below the last total, "
                      "and none covers them")
        said = [
            f"Read {plural(self.rows, 'row', 'rows')}: {self.loaded:,} loaded, {aside:,} set aside"
            + (f" ({kinds})" if kinds else ""),
            f"{plural(self.entries, 'entry', 'entries')}; debits {self.debit_cents / 100:,.2f} and credits "
            f"{self.credit_cents / 100:,.2f}", agree]
        if self.missing:
            stand_in = {"account_code": " (the account goes by its name)", "account_name": " (the code stands in)"}
            said.append("Not in this export: " + ", ".join(name + stand_in.get(name, "") for name in self.missing))
        if self.unused:
            said.append("Not used: " + _listed([quote(name) for name in self.unused], 20))
        for name, count in self.blanks.items():
            said.append(f"{name} is blank on {plural(count, 'line', 'lines')}")
        for name, key, found in (("source", "sources", self.unknown_sources),
                                 ("account type", "account_types", self.unknown_types)):
            if found:
                values = _listed([f"{quote(value)} ({count:,})" for value, count in
                                  sorted(found.items(), key=lambda item: (-item[1], item[0]))])
                said.append(f"No {name} is stated for {values}: loaded as {UNKNOWN}; translate it under {key} "
                            "in the mapping file")
        if self.codeless_lines:
            said.append(f"{plural(self.codeless_lines, 'line', 'lines')} on an account with no code: the account "
                        "goes by its name")
        if self.negative_lines:
            said.append(f"{plural(self.negative_lines, 'line', 'lines')} with a negative debit or credit, loaded on "
                        "the other side")
        if self.unbalanced:
            said.append(f"{plural(self.unbalanced, 'entry does', 'entries do')} not balance; loaded as exported "
                        "(JET-10 asks about them)")
        for ids, more, again in ((self.split_dates, "posting date", "uses a number again each year"),
                                 (self.split_sources, "source", "numbers each kind of entry on its own")):
            if ids:
                said.append(f"{plural(len(ids), 'entry id has', 'entry ids have')} more than one {more}, the first "
                            f"{quote(ids[0])}: if the system {again}, two entries were read as one")
        return said


class _Problems:
    """What could not be read, each kind once, with its count and its first row."""

    def __init__(self) -> None:
        self._found: dict[str, tuple[int, int, object, str]] = {}
        self._dates: dict[str, dict[bool, tuple[int, object]]] = {}

    def add(self, what: str, row: int, value: object = None, hint: str = "") -> None:
        count, first, shown, _ = self._found.get(what, (0, row, value, hint))
        self._found[what] = (count + 1, first, shown, hint)

    def date(self, name: str, row: int, value: object) -> None:
        """Note how a date is held: as a date, or as text that does not put the year first."""
        held = isinstance(value, date)
        if held or not _ISO.fullmatch(_plain(value)):
            self._dates.setdefault(name, {}).setdefault(held, (row, value))

    def stop(self) -> None:
        # A US sheet that opens 10/03/2025 and 13/03/2025, day first, makes the one a date in
        # October and leaves the other as text: read on, half the column has day and month swapped.
        said = [f"{name} holds dates (the first on row {held[True][0]}) and text (the first on row {held[False][0]}, "
                f"{quote(_plain(held[False][1]))}): a spreadsheet that takes the day for the month makes other dates "
                "of some cells and leaves the rest as text, so export the ledger again and do not open it in between"
                for name, held in self._dates.items() if len(held) == 2]
        said += [f"{what} on {plural(count, 'row', 'rows')}, the first is row {row}"
                 + ("" if value is None else f" ({quote(_plain(value))})") + hint
                 for what, (count, row, value, hint) in self._found.items()]
        if said:
            raise ExportError("; ".join(said))


class _Totals:
    """The export's own totals against the rows above them.

    A total may cover the rows since the one before it, everything, or a level between, and an
    export does not say which. So it agrees when it is the sum of the rows from the top, or
    from just below any earlier total, down to it.
    """

    def __init__(self, columns: Sequence[str]) -> None:
        self._columns = columns
        self._sum = [0] * len(columns)
        self._starts = [tuple(self._sum)]
        self._seen: dict[tuple[int, ...], set[tuple[int, ...]]] = {}
        self._group: tuple[str, int] | None = None  # the first entry since the last total
        self._first: tuple[str, int] | None = None
        self.checked = 0
        self.lines_below = 0
        self.mismatch: str | None = None

    def line(self, figures: Sequence[int | None], entry: str, row: int) -> None:
        self._sum = [total + (cents or 0) for total, cents in zip(self._sum, figures)]
        self._group = self._group or (entry, row)
        self._first = self._first or (entry, row)
        self.lines_below += 1

    def total(self, figures: Sequence[int | None], row: int) -> None:
        given = tuple(i for i, cents in enumerate(figures) if cents is not None)
        wanted = tuple(self._sum[i] - (figures[i] or 0) for i in given)
        seen = self._seen.setdefault(given, set())
        if not seen:
            seen.update(tuple(start[i] for i in given) for start in self._starts)
        if wanted not in seen and self.mismatch is None:
            start = self._starts[-1] if self._group else self._starts[0]
            entry = self._group or self._first
            says = " and ".join(f"{self._columns[i]} {(figures[i] or 0) / 100:,.2f}" for i in given)
            read = " and ".join(f"{self._columns[i]} {(self._sum[i] - start[i]) / 100:,.2f}" for i in given)
            self.mismatch = (f"the total on row {row} says {says}, and the rows above it come to {read}"
                             + (f", from entry {quote(entry[0])} on row {entry[1]}" if entry else ""))
        self.checked += 1
        self.lines_below = 0
        self._starts.append(tuple(self._sum))
        for sides, known in self._seen.items():
            known.add(tuple(self._sum[i] for i in sides))
        self._group = None


def _find_columns(header: Row, mapping: ColumnMap) -> dict[str, int]:
    """Where each mapped column stands. A heading the export lacks, or has twice, is refused."""
    headings = [_heading(cell) for cell in header]
    count = Counter(headings)
    absent = sorted({quote(h) for h in mapping.columns.values() if not count[h]})
    twice = sorted({quote(h) for h in mapping.columns.values() if count[h] > 1})
    if absent:
        has = _listed([quote(h) for h in headings if h]) or "nothing"
        raise ExportError(f"the export has no column {_listed(absent)}: row {mapping.header_row}, the header_row, "
                          f"holds {has}")
    if twice:
        raise ExportError(f"the export has the column {_listed(twice)} twice, so which one is meant is not known")
    return {name: headings.index(heading) for name, heading in mapping.columns.items()}


def _translate(text: str, table: Mapping[str, str], known: Iterable[str]) -> str | None:
    """The ledger's name for a value: the mapping file's word first, then the name itself."""
    folded = text.casefold()
    return table.get(folded) or next((name for name in known if name.casefold() == folded), None)


def _kind(row: Row, filled: Sequence[int], at: Mapping[str, int], figures: Sequence[int | None],
          mapping: ColumnMap, inside: bool) -> str:
    """What a row below the headings is: "" for a posting line, else the name it is counted under,
    or "both" or "unclear" for one that cannot be told.

    ``inside`` says that an entry's id is being carried down to its next lines. A row taken for
    a total is compared with what stands above it, so a wrong guess here stops the import.
    """
    if not filled:
        return "blank"
    amounts_at = {at[name] for name in _AMOUNTS if name in at}
    others = [i for i in filled if i not in amounts_at]
    if len(others) == len(filled):  # no amount: not a line, but it may be the row that names the entry
        names_it = filled == [at["entry_id"]] and "entry_id" in mapping.filled_down
        return "text" if len(filled) == 1 and not names_it else "no amount"
    if all(i not in at.values() and _cents(row[i]) is not None for i in others):
        return "total"  # nothing but amounts, a running balance nobody mapped among them
    if len(figures) == 2 and all(figures):
        return "total" if any(_SAYS_TOTAL.search(_plain(row[i])) for i in others) else "both"
    if any(_LABEL.fullmatch(_plain(row[i])) for i in others if i != at.get("description")):
        return "total"
    first = others[0]
    if _TOTAL.match(_plain(row[first])):
        account = [at[name] for name in ("account_code", "account_name") if name in at]
        if first in account and inside:
            return "unclear"
        if not {at["posting_date"], *account} & set(others) - {first}:
            return "total"
    return ""


def import_rows(rows: Sequence[Row], mapping: ColumnMap, year_end: int = 12) -> tuple[pd.DataFrame, ImportStats]:
    """The rows of an export as a prepared ledger, in the export's order, and what was found.

    ``year_end`` is the month the fiscal year closes in; a year is named by the one it ends in.
    ``period`` stays the calendar month, which is what the tests and the MCP server read it as.
    """
    if len(rows) < mapping.header_row:
        raise ExportError(f"header_row is {mapping.header_row}, and the export has {plural(len(rows), 'row', 'rows')}")
    header = rows[mapping.header_row - 1]
    at = _find_columns(header, mapping)
    headings = [_heading(cell) for cell in header]
    figures_in = [name for name in _AMOUNTS if name in at]
    stats = ImportStats(rows=len(rows), missing=mapping.not_in_export, net_totals="amount" in at,
                        unused=tuple(h for i, h in enumerate(headings) if h and i not in at.values()))
    if mapping.header_row > 1:
        stats.set_aside["title"] = mapping.header_row - 1
    stats.set_aside["header"] = 1
    problems, totals = _Problems(), _Totals(figures_in)
    lines: list[dict[str, object]] = []
    carried: dict[str, object] = {}
    entry_above = day_above = ""
    carry_id = "entry_id" in mapping.filled_down

    for number, row in enumerate(rows[mapping.header_row:], start=mapping.header_row + 1):
        if [_heading(cell) for cell in row] == headings:
            stats.set_aside["header"] += 1  # printed again on a new page, maybe inside an entry
            continue
        filled = [i for i, cell in enumerate(row) if _plain(cell)]
        cells = {name: row[i] if i < len(row) else None for name, i in at.items()}
        figures = [_cents(cells[name]) if _plain(cells[name]) else None for name in figures_in]
        kind = _kind(row, filled, at, figures, mapping, bool(carried))
        if kind in ("blank", "text", "total"):
            carried, entry_above, day_above = {}, "", ""  # an entry does not go on below one of these
        if kind in ("blank", "text"):
            stats.set_aside[kind] += 1
            continue
        if len(row) > len(header):
            # A comma nobody quoted: "1,234.50" becomes two cells, and both would read as amounts.
            problems.add("there are more cells than headings", number,
                         hint=" (a value that holds a comma must be in quotes, and rows that end in a comma need a "
                              "heading row that does too)")
            continue
        if kind == "both":
            problems.add("debit and credit are both filled", number,
                         hint=" (a subtotal with no label reads this way, and so does an amount whose comma is not "
                              "in quotes)")
            continue
        if kind == "unclear":
            problems.add("a line on an account named like a total cannot be told from a total", number,
                         cells.get("account_code") or cells.get("account_name"))
            continue
        for name, cents in zip(figures_in, figures):
            if cents is None and _plain(cells[name]):
                problems.add(f"{name} is not an amount", number, cells[name], " (an amount is written 1,234.50)")
        if kind:
            stats.set_aside[kind] += 1
        if kind == "total":
            totals.total(figures, number)
            continue

        here, day = _plain(cells["entry_id"]), _plain(cells["posting_date"])
        if here and here != entry_above:
            carried, entry_above, day_above = {}, here, ""  # the entry above says nothing about this one
        elif carry_id and entry_above and not here:
            # An entry the system gave no number would be joined to the one above it, and balance.
            own = [name for name in mapping.filled_down if name != "description" and _plain(cells[name])]
            if not own and day and day_above and day != day_above:
                own = ["posting_date"]
            if own:
                problems.add(f"entry_id is blank on a row that gives its own {own[0]}", number,
                             hint=" (an entry with no number cannot be read; a column printed on every row does not "
                                  "belong in filled_down)")
                continue
        day_above = day_above or day
        for name in mapping.filled_down:
            if _plain(cells[name]):
                carried[name] = cells[name]
            else:
                cells[name] = carried.get(name)
        if kind:  # a row with no amount posts nothing, but may be the one that names the entry
            continue
        line = _line(cells, mapping, number, problems, stats)
        signed = figures if len(figures) == 2 else [figures[0], None]
        debit, credit = (cents or 0 for cents in signed)
        if len(figures) == 2 and (debit < 0 or credit < 0):
            stats.negative_lines += 1
        line["debit"] = (max(debit, 0) + max(-credit, 0)) / 100
        line["credit"] = (max(credit, 0) + max(-debit, 0)) / 100
        totals.line(figures, _plain(cells["entry_id"]), number)
        lines.append(line)

    problems.stop()
    if totals.mismatch:
        raise ExportError(totals.mismatch)
    if not lines:
        raise ExportError(f"no line with an amount below row {mapping.header_row}, the header_row")
    stats.loaded, stats.totals_checked, stats.lines_below_totals = len(lines), totals.checked, totals.lines_below
    frame = _finish(lines, stats, year_end)
    if (stats.debit_cents == 0) != (stats.credit_cents == 0):
        raise ExportError(f"every amount is a {'debit' if stats.debit_cents else 'credit'}: either one column is printed "
                          "as negatives, or the amounts carry no sign and another column says which side they are on. "
                          "A mapping file cannot state either yet, so change the export")
    return frame, stats


def _one_newline(text: str) -> str:
    """One kind of line break: a carriage return alone is not quoted when a CSV is written, and
    then ends the row when it is read."""
    return text.replace("\r\n", "\n").replace("\r", "\n") if "\r" in text else text


def _blank_hint(name: str, mapping: ColumnMap) -> str:
    if name in mapping.filled_down:
        return " (nothing is carried down past a blank row, a total or a row of text alone)"
    return " (if the export prints it once for each entry, name it in filled_down)"


def _line(cells: Mapping[str, object], mapping: ColumnMap, number: int, problems: _Problems,
          stats: ImportStats) -> dict[str, object]:
    """One posting line, but for its amounts and what depends on the lines around it."""
    text = {name: _one_newline(_plain(cells.get(name))) for name in MAPPABLE}
    for name in ("entry_id", "account_code", "account_name"):
        if text[name] and _changed(cells.get(name)):
            problems.add(f"{name} was changed by a spreadsheet", number, text[name],
                         " (format the column as text before the export is opened or saved in one)")
    for name in MAPPABLE:
        if "\0" in text[name]:
            problems.add(f"{name} holds a NUL character, which no CSV can", number)
    for name in ("entry_id", "account_code", "account_name", "account_type", "source", "created_by"):
        if text[name] in _SHEET_ERRORS:
            problems.add(f"{name} is a formula that failed", number, text[name])
    if not text["entry_id"]:
        problems.add("entry_id is blank", number, hint=_blank_hint("entry_id", mapping))
    if not text["account_code"] and not text["account_name"]:
        problems.add("the account is blank", number)
    if "account_code" in cells and not text["account_code"]:
        stats.codeless_lines += 1

    dates: dict[str, tuple[datetime, bool] | None] = {}
    for name, key, fmt in (("posting_date", "date_format", mapping.date_format),
                           ("entered_at", "entered_at_format", mapping.entered_at_format)):
        dates[name] = _moment(cells.get(name), fmt) if text[name] else None
        if text[name]:
            problems.date(name, number, cells[name])
        if text[name] and dates[name] is None:
            problems.add(f"{name} is not a date" + (f" written as {quote(fmt)}" if fmt else ""), number, cells[name],
                         f" (dates are read as YYYY-MM-DD unless {key} says how they are written)" if not fmt else "")
    if not text["posting_date"]:
        problems.add("posting_date is blank", number, hint=_blank_hint("posting_date", mapping))

    named = {}
    for name, table, known, unknown in (("source", mapping.sources, SOURCES, stats.unknown_sources),
                                        ("account_type", mapping.account_types, ACCOUNT_TYPES, stats.unknown_types)):
        found = _translate(text[name], table, known) if text[name] else None
        if text[name] and found is None:
            unknown[text[name]] += 1
        named[name] = found or UNKNOWN
    for name in ("entered_at", "source", "account_type", "created_by", "description"):
        if name in cells and not text[name]:
            stats.blanks[name] += 1

    memo = cells.get("description")
    return {"entry_id": text["entry_id"], "posting": dates["posting_date"], "entered": dates["entered_at"],
            "account_code": text["account_code"] or text["account_name"],
            "account_name": text["account_name"] or text["account_code"], **named,
            # as the export has it, but blank where it is blank: JET-07 compares these
            "description": (_one_newline(memo) if isinstance(memo, str) else text["description"])
            if text["description"] else pd.NA, "source_text": text["source"].casefold(),
            "created_by": text["created_by"] or NO_USER, "created_by_known": bool(text["created_by"])}


def _finish(lines: Sequence[dict[str, object]], stats: ImportStats, year_end: int) -> pd.DataFrame:
    """The columns that follow from the others, and the checks on whole entries."""
    frame = pd.DataFrame(list(lines))
    posting = [moment[0].date() for moment in frame.pop("posting")]
    entered = list(frame.pop("entered"))
    # A system that keeps no time writes midnight on every row. One midnight among other times
    # is a time; a column of nothing else was never timed.
    timed = any(moment is not None and moment[1] and moment[0].time() != _MIDNIGHT for moment in entered)
    basis, moments = [], []
    for day, moment in zip(posting, entered):
        basis.append("none" if moment is None else "time" if timed and moment[1] else "date")
        moments.append(moment[0] if moment is not None and basis[-1] == "time"
                       else datetime.combine(day if moment is None else moment[0].date(), _NOON))
    frame["posting_date"] = pd.to_datetime(pd.Series(posting, index=frame.index))
    frame["entered_at"] = pd.Series(moments, index=frame.index, dtype="datetime64[ns]")
    frame["entered_at_basis"] = basis
    frame["line_no"] = frame.groupby("entry_id", sort=False).cumcount() + 1
    frame["fiscal_year"] = [day.year + (day.month > year_end) for day in posting]
    frame["period"] = [day.month for day in posting]

    cents = pd.DataFrame({"debit": (frame["debit"] * 100).round().astype("int64"),
                          "credit": (frame["credit"] * 100).round().astype("int64")})
    stats.debit_cents, stats.credit_cents = int(cents["debit"].sum()), int(cents["credit"].sum())
    by_entry = (cents["debit"] - cents["credit"]).groupby(frame["entry_id"]).sum()
    stats.entries, stats.unbalanced = len(by_entry), int((by_entry != 0).sum())
    distinct = frame.groupby("entry_id", sort=False)[["posting_date", "source_text"]].nunique()
    stats.split_dates = tuple(distinct.index[distinct["posting_date"] > 1])
    stats.split_sources = tuple(distinct.index[distinct["source_text"] > 1])
    return prepare(frame[list(WRITTEN_COLUMNS)])


def write_ledger(frame: pd.DataFrame, path: Path) -> None:
    """Save an imported ledger, once it is seen to read back as itself.

    It is written beside ``path`` first and moved there last, so a ledger that cannot be read
    is never left behind, and one already at ``path`` is not lost to an import that failed.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix=f"{path.stem}-", suffix=".csv", dir=path.parent)
    os.close(handle)
    try:
        frame[list(WRITTEN_COLUMNS)].to_csv(name, index=False)
        back = load_csv(name)
        if ledger_digest(back) != ledger_digest(frame) or not known_values(back).equals(known_values(frame)):
            raise ExportError(f"{path}: the ledger did not read back as it was written, so nothing was saved")
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)
