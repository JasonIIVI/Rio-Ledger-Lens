"""The workflow files, checked without a YAML parser (none is a dependency).

``weekly.yml`` and ``claude.yml`` run only from ``main`` (the weekly one on
its schedule or by hand), so a mistake in them surfaces after the change that
made it has merged. What can be pinned before then is pinned here: what the
weekly run is allowed to do, that nothing but its own token is interpolated
into a script, that it mentions nobody, that every ``ledgerlens ...`` line in
any workflow still parses with the CLI as it is today (a renamed flag fails in
this suite rather than on a Monday), and what the step that opens the Issue
does, by running its script against a stand-in for ``gh``.
"""

import os
import re
import shlex
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from ledgerlens import evaluate, summary
from ledgerlens.cli import build_parser, main
from ledgerlens.ledger_context import LedgerContext

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"

#: The ledgerlens commands each workflow runs, in order. A new workflow, or a new
#: command in one, is added here on purpose: the check below cannot pass by
#: finding nothing.
COMMANDS = {
    "ci.yml": ["generate", "test"],
    "claude.yml": [],
    "publish.yml": [],
    "weekly.yml": ["generate", "test", "score", "summary", "summary"],
}

_YAML_PREFIX = re.compile(r"^[ \t]*(?:-[ \t]+)?(?:run:[ \t]*)?")  # "- run: " before an inline script


def read(name):
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def uncommented(text):
    return re.sub(r"(?m)^[ \t]*#.*$", "", text)


_QUOTED = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
#: An fd digit if the word starts with one, the operator, and the whitespace before its target.
_REDIRECT = re.compile(r"((?:(?<=\s)|^)\d+)?(>>|>&|>\||<&|&>>?|>|<)\s*")


def shell_line(line):
    """``line`` with its comment and its redirects removed, the way a shell reads them.

    A ``#`` opens a comment only at the start of a word, outside quotes; inside a
    word (``out/run#1.csv``) or quoted it is a ``#``. A redirect is ``>``, ``>>``,
    ``>|``, ``<``, ``>&``, ``<&`` or ``&>``, an fd digit before it when the word
    starts with one (``2>&1``), and the word after it; the word ends at whitespace or
    at a metacharacter (``;``, ``|``, ``&``, a bracket, another redirect), and a quoted
    part glued to it (``>"$OUT"/s.json``) belongs to it. Outside quotes only.
    """
    out, i, eat_target = [], 0, False
    while i < len(line):
        quoted = _QUOTED.match(line, i)
        if quoted:
            if not eat_target:  # a quoted span inside a target is part of the target
                out.append(quoted.group(0))
            i = quoted.end()
            continue
        ch = line[i]
        if eat_target:
            if ch.isspace() or ch in ";|&()<>":
                eat_target = False  # a metacharacter is read again below, as the shell reads it
                if ch.isspace():
                    out.append(ch)
                    i += 1
                continue
            i += 1  # the target's unquoted part goes with the operator
            continue
        if ch == "#" and (i == 0 or line[i - 1].isspace()):
            break
        redirect = _REDIRECT.match(line, i)
        if redirect:
            i, eat_target = redirect.end(), True
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def commands(text):
    """Every ``ledgerlens <args>`` a workflow's scripts run, as argv lists.

    Each line is split the way a shell would split it, into simple commands at
    ``;``, ``&&``, ``||``, ``|`` and ``$( )``, and a command counts when its
    first word (after any ``VAR=value``) is ``ledgerlens``. So ``--cov=ledgerlens``,
    ``from ledgerlens import`` (the Python heredoc in ci.yml) and ``ledgerlens-mcp``
    are not taken for one. Comment lines go first: prose may say "; ledgerlens x". Then
    each line loses its trailing comment and its redirects (:func:`shell_line`) before it
    is split.
    """
    text = uncommented(text)
    text = re.sub(r"\\\n[ \t]*", " ", text)        # a continued line is one command
    text = re.sub(r"\$\{\{.*?\}\}", "EXPR", text)  # an expression is one shell word
    found = []
    for line in text.splitlines():
        if "ledgerlens" not in line:
            continue
        lexer = shlex.shlex(shell_line(_YAML_PREFIX.sub("", line)), posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        lexer.commenters = ""  # comments are gone already (shell_line); a "#" left is a "#"
        try:
            tokens = list(lexer)
        except ValueError:  # not shell (an unpaired quote); the count check below notices a miss
            continue
        words = []
        for token in [*tokens, ";"]:
            if not set(token) <= set("();|&"):
                words.append(token)
                continue
            while words and re.fullmatch(r"\w+=.*", words[0]):  # VAR=value before the command
                words.pop(0)
            if words[:1] == ["ledgerlens"]:
                found.append(words[1:])
            words = []
    return found


#: Every subcommand the CLI has today, for the loose count in the parse check.
SUBCOMMANDS = sorted(next(a for a in build_parser()._actions if a.dest == "command").choices)


def parse(argv):
    try:
        return build_parser().parse_args(argv)
    except SystemExit:
        pytest.fail(f"`ledgerlens {' '.join(argv)}` no longer parses")


def loose_count(text):
    """Every ``ledgerlens <subcommand>`` outside a comment, read the way ``commands`` reads a
    line, so a trailing comment that names a command is not counted against the extractor."""
    shell = "\n".join(shell_line(_YAML_PREFIX.sub("", line)) for line in uncommented(text).splitlines())
    return len(re.findall(rf"\bledgerlens[ \t]+(?:{'|'.join(SUBCOMMANDS)})\b", shell))


def test_every_workflow_is_listed_here():
    assert {p.name for p in WORKFLOWS.iterdir()} == set(COMMANDS)


@pytest.mark.parametrize("name", sorted(COMMANDS))
def test_every_ledgerlens_command_in_a_workflow_still_parses(name):
    text = read(name)
    found = commands(text)
    assert [argv[0] for argv in found] == COMMANDS[name]
    for argv in found:
        parse(argv)
    # Nothing the splitting above cannot see (`time ledgerlens ...`, a line it could not
    # read as shell): every "ledgerlens <subcommand>" outside a comment is a command found.
    assert loose_count(text) == len(found)


def test_a_trailing_comment_that_names_a_command_counts_for_neither_half():
    text = "          ledgerlens generate --out-dir data  # seeded; ledgerlens test reads it next\n"
    assert commands(text) == [["generate", "--out-dir", "data"]] and loose_count(text) == 1


def test_the_extractor_reads_scripts_the_way_a_shell_would():
    text = "\n".join([
        "        run: pytest -q --cov=ledgerlens --cov-report=term-missing",
        "          from ledgerlens import evaluate, jets",
        "          from ledgerlens.ingest import load_csv",
        "          # then; ledgerlens generate is seeded",
        "          ledgerlens-mcp --ledger data/ledger.csv",
        "        run: ledgerlens test data/ledger.csv --labels data/labels.csv > log.txt",
        "          cd x && ledgerlens generate --out-dir data; ledgerlens score \\",
        "            data/ledger.csv",
        '          n=$(ledgerlens summary "data/my ledger.csv" --format json | jq .entries)',
        "          TZ=UTC ledgerlens benford data/ledger.csv || true",
        "          echo \"the run's log names ledgerlens\"",
        "          ledgerlens score data/ledger.csv --out out/run#1.csv --top 3",
        "          ledgerlens test data/ledger.csv > out/test.log --top 5",
        "          ledgerlens generate --out-dir data  # seeded: the same ledger every week",
        "          ledgerlens test data/ledger.csv --labels data/labels.csv > test.log 2>&1",
        "          ledgerlens summary data/ledger.csv --format json 2>/dev/null >out/s.json",
        "          ledgerlens score data/ledger.csv --top 5 >& out/all.log",
        '          ledgerlens summary "data/#1 ledger.csv" --out "out/a > b.md"  # quoted: text',
        "          ledgerlens benford data/ledger.csv  # the generator's default",
        '          n=$(ledgerlens summary data/ledger.csv --format json 2>/dev/null); echo "$n"',
        "          ledgerlens test data/ledger.csv >out/log; ledgerlens score data/ledger.csv",
        '          ledgerlens score data/ledger.csv --top 5 >"$OUT"/s.json --top 3',
        "          ledgerlens benford data/ledger.csv >| out/b.txt --by created_by|tee out/t.txt",
    ])
    assert commands(text) == [
        ["test", "data/ledger.csv", "--labels", "data/labels.csv"],
        ["generate", "--out-dir", "data"],
        ["score", "data/ledger.csv"],
        ["summary", "data/my ledger.csv", "--format", "json"],
        ["benford", "data/ledger.csv"],
        # a shell reads both of these to the end of the line; a flag hidden after a "#"
        # inside a word, or after a redirect's target, is parsed like any other
        ["score", "data/ledger.csv", "--out", "out/run#1.csv", "--top", "3"],
        ["test", "data/ledger.csv", "--top", "5"],
        # a "#" that starts a word opens a comment (an apostrophe in it is not an unpaired
        # quote), and every redirect form goes with its target; inside quotes both are text
        ["generate", "--out-dir", "data"],
        ["test", "data/ledger.csv", "--labels", "data/labels.csv"],
        ["summary", "data/ledger.csv", "--format", "json"],
        ["score", "data/ledger.csv", "--top", "5"],
        ["summary", "data/#1 ledger.csv", "--out", "out/a > b.md"],
        ["benford", "data/ledger.csv"],
        # a target ends at a metacharacter as well as at whitespace, a quoted part glued to it
        # belongs to it, and `>|` is a redirect: the words after them are the next command's
        ["summary", "data/ledger.csv", "--format", "json"],
        ["test", "data/ledger.csv"],
        ["score", "data/ledger.csv"],
        ["score", "data/ledger.csv", "--top", "5", "--top", "3"],
        ["benford", "data/ledger.csv", "--by", "created_by"],
    ]


def test_a_flag_the_cli_does_not_have_fails_the_check():
    with pytest.raises(pytest.fail.Exception, match="no longer parses"):
        parse(["summary", "data/ledger.csv", "--fmt", "json"])


# --- the weekly run ----------------------------------------------------------


@pytest.fixture(scope="module")
def weekly():
    return read("weekly.yml")


def block(text, key):
    """The lines under a top-level ``key:``, up to the next line that is not indented."""
    match = re.search(rf"(?m)^{key}:[ \t]*\n((?:[ \t]+\S.*\n|[ \t]*\n)+)", text)
    assert match, f"no top-level {key}: block"
    return [line for line in match.group(1).splitlines() if line.strip()]


def test_the_weekly_run_may_write_issues_and_nothing_else(weekly):
    assert len(re.findall(r"(?m)^[ \t]*permissions:", weekly)) == 1  # no job widens it
    assert block(weekly, "permissions") == ["  contents: read", "  issues: write"]
    assert len(re.findall(r":[ \t]*write\b", uncommented(weekly))) == 1


def test_the_weekly_run_starts_on_its_schedule_or_by_hand_only(weekly):
    triggers = [line for line in block(uncommented(weekly), "on") if re.match(r"  \S", line)]
    assert triggers == ["  schedule:", "  workflow_dispatch:"]
    assert re.search(r'(?m)^    - cron: "23 13 \* \* 1"', weekly)  # Mondays, 13:23 UTC
    # nothing a stranger can cause: no pull request, no comment, no Issue starts it
    for event in ("pull_request", "pull_request_target", "issue_comment", "issues:", "push:"):
        assert event not in uncommented(weekly).replace("issues: write", ""), event


def test_nothing_but_the_runs_own_token_is_interpolated(weekly):
    """An expression pasted into a script is how event text becomes shell."""
    assert re.findall(r"\$\{\{(.*?)\}\}", weekly) == [" github.token "]
    assert "GH_TOKEN: ${{ github.token }}" in weekly
    assert "secrets." not in weekly and "github.event" not in weekly
    assert "QBO_" not in weekly  # no QuickBooks setting reaches CI


def test_the_weekly_workflow_mentions_nobody(weekly):
    """claude.yml answers an "@" mention in an Issue's title or body, also when one is assigned."""
    text = re.sub(r"(?m)^[ \t]*-?[ \t]*uses:.*$", "", weekly)  # actions/checkout@v7 is not a mention
    assert "@" not in text


def test_the_weekly_run_posts_the_summary_it_wrote(weekly):
    argvs = commands(weekly)
    generate, test, score, markdown, as_json = (parse(argv) for argv in argvs)
    assert generate.out_dir == "data"
    assert {a.ledger for a in (test, score, markdown, as_json)} == {"data/ledger.csv"}
    assert {a.labels for a in (test, score, markdown, as_json)} == {"data/labels.csv"}
    assert (markdown.format, markdown.out) == ("markdown", "out/summary.md")
    assert (as_json.format, as_json.out) == ("json", "out/summary.json")
    # out/ is where a summary may be written inside a checkout, and where git ignores it
    assert re.search(r"gh issue create .*--body-file out/summary\.md\b", weekly)
    assert re.search(r"jq -r '[^']*' out/summary\.json\b", weekly)
    assert weekly.count("--label weekly-run") == 2 and "gh label create weekly-run" in weekly
    assert weekly.index("gh issue create") < weekly.index("gh issue close")  # never closes without a successor


def test_the_issue_title_is_built_from_keys_the_summary_has(weekly, small_ledger):
    """jq prints "null" for a missing key and exits 0: a renamed key would title every Issue
    "null of null entries" without failing anything."""
    title = re.search(r"jq -r '\"([^']*)\"' out/summary\.json", weekly).group(1)
    keys = re.findall(r"\\\(\.(\w+)\)", title)
    assert keys == ["run_date", "flagged", "entries"]
    payload = summary.collect(LedgerContext(small_ledger[0]).load(), today=date(2001, 2, 3))
    assert payload["run_date"] == "2001-02-03"
    assert isinstance(payload["flagged"], int) and isinstance(payload["entries"], int)
    assert "rule tier" in title  # "flagged" is the rule tier's count, and the title says so


def test_the_weekly_run_uses_the_actions_ci_already_trusts(weekly):
    def uses(text):
        return set(re.findall(r"(?m)^[ \t]*-?[ \t]*uses:[ \t]*(\S+)", text))

    assert uses(weekly) and uses(weekly) <= uses(read("ci.yml"))
    assert re.search(r"uses: actions/checkout@\S+\n[ \t]+with:\n[ \t]+persist-credentials: false", weekly)
    assert "timeout-minutes:" in weekly


def test_the_workflows_keep_to_what_the_extractor_can_read():
    for name in COMMANDS:
        text = read(name)
        assert "\t" not in text, name
        assert not re.search(r"run:[ \t]*>", text), name  # a folded scalar joins commands into one line
        # Printable ASCII and line feeds only. These tests end a line, and so a comment, at a
        # line feed; a YAML parser also ends one at U+0085, U+2028 and U+2029. A key written
        # after a comment and one of those was a key to the runner and a comment to every pin.
        assert not re.search(r"[^\n\x20-\x7e]", text), name


# --- the other two, as the weekly run relies on them ---------------------------


def test_ci_runs_3_9_on_an_image_that_still_has_it():
    """ubuntu-latest became Ubuntu 26.04 in November 2026, and setup-python has no 3.9 for it:
    the 3.9 job stopped before any test ran. 3.9 runs on 24.04, the others on the latest."""
    test_job = job(read("ci.yml"), "test")
    assert re.search(r'(?m)^ +python-version: \["3\.9", "3\.11", "3\.12"\]$', test_job)
    assert re.search(r"(?m)^    runs-on: (.+)$", test_job).group(1) == (
        "${{ matrix.python-version == '3.9' && 'ubuntu-24.04' || 'ubuntu-latest' }}")


def job(ci, name):
    """One job's lines in ci.yml, from its key to the next job's key, comment lines taken out
    first. A comment has no indent of its own in YAML, so a line written below the comment
    block that sits above the next job still belongs to this one: read to the first line at
    the jobs' indent of the raw text, a job ended at that comment, and a key added below it
    (a `continue-on-error`, an `if`, an `env`) was in no job's lines."""
    match = re.search(rf"(?ms)^  {name}:\n(.*?)(?=^  \S|\Z)", uncommented(ci))
    assert match, f"ci.yml has no {name} job"
    return match.group(1)


def as_run(job_text):
    """A job as the runner reads it: its lines without the comment lines and the blank ones."""
    return [line for line in uncommented(job_text).splitlines() if line.strip()]


def outside_scripts(job_text):
    """A job's lines outside its `run: |` scripts: every key the runner reads, and no line of
    a script (those are indented deeper than the `run` key that holds them)."""
    kept, deeper_than = [], None
    for line in as_run(job_text):
        if deeper_than is not None and len(line) - len(line.lstrip(" ")) > deeper_than:
            continue
        deeper_than = line.index("run:") if re.fullmatch(r" *(?:- )?run: \|", line) else None
        kept.append(line)
    return kept


def step_lines(workflow, name):
    """The lines of the step called ``name`` as the runner reads them: its name line, then
    every line indented under it (its other keys, and its script one level deeper)."""
    lines = as_run(workflow)
    start = lines.index(f"      - name: {name}")
    end = next((i for i in range(start + 1, len(lines)) if not lines[i].startswith(" " * 8)),
               len(lines))
    return lines[start:end]


def step_script(workflow, name):
    """The script of the step called ``name``, as the runner's shell is handed it."""
    block = workflow.split(f"      - name: {name}\n", 1)[1].split("        run: |\n", 1)[1]
    lines = []
    for line in block.splitlines():
        if line.strip() and not line.startswith(" " * 10):
            break
        lines.append(line[10:])
    return "\n".join(lines) + "\n"


RUNS_ON = "${{ matrix.python-version == '3.9' && 'ubuntu-24.04' || 'ubuntu-latest' }}"

#: The coverage floor of the test job, per leg: the 3.9 leg cannot install the MCP SDK, so
#: mcp_server.py counts as untested there and its total is about a point lower.
FLOOR = "${{ matrix.python-version == '3.9' && '96' || '97' }}"

#: The Python of the two steps that guard what a job has installed, as ci.yml gives it to
#: `python -c`: the text the two pins below hold the workflow to. What the steps do is
#: tested after them, by running the workflow's own lines and not these.
NO_PYARROW = ("import importlib.util, sys; "
              "sys.exit('pyarrow is installed in this job' if importlib.util.find_spec('pyarrow') else 0)")
IMPORTS = ("import sys, anthropic, pyarrow, pytest_cov, streamlit; "
           "from streamlit.testing.v1 import AppTest; "
           "mcp = __import__('mcp') if sys.version_info >= (3, 10) else None; "
           "print('streamlit', streamlit.__version__, 'pyarrow', pyarrow.__version__, "
           "'anthropic', anthropic.__version__, 'mcp', 'imported' if mcp else 'not for this Python')")

#: What a test in this suite skips itself without, as `pytest.importorskip` is given it.
#: numpy is not here: the package itself depends on it, so no install lacks it.
SKIPPED_WITHOUT = {"anthropic", "mcp", "pyarrow", "pytest_cov", "streamlit.testing.v1"}


def up_to_install(*versions):
    """What both jobs start with: the image, the Pythons, the checkout, the interpreter, pip."""
    pythons = ", ".join(f'"{version}"' for version in versions)
    return [
        f"    runs-on: {RUNS_ON}",
        "    strategy:",
        "      fail-fast: false",
        "      matrix:",
        f"        python-version: [{pythons}]",
        "    steps:",
        "      - uses: actions/checkout@v7",
        "      - name: Set up Python ${{ matrix.python-version }}",
        "        uses: actions/setup-python@v7",
        "        with:",
        "          python-version: ${{ matrix.python-version }}",
        "          cache: pip",
        "      - name: Install",
        "        run: |",
        "          python -m pip install --upgrade pip",
    ]


def test_the_test_job_is_these_lines_and_installs_no_streamlit():
    """Streamlit requires pyarrow, and with pyarrow pandas 3 keeps text columns in Arrow. The
    test job's 3.11 and 3.12 legs are the suite's only runs on pandas 3 without it (the
    maintainer's 3.12 venv has both), so the app extra stays out of this job, and a step
    fails if pyarrow arrives some other way. Every line is pinned, not the install line
    alone, because a line beside these changes what they do: a second install, an `if`, a
    `continue-on-error`, an `env`."""
    assert as_run(job(read("ci.yml"), "test")) == [
        *up_to_install("3.9", "3.11", "3.12"),
        '          pip install -e ".[dev,llm,mcp]"',
        "      - name: No pyarrow in this job",
        "        run: |",
        f'          python -c "{NO_PYARROW}"',
        "      - name: Lint",
        "        run: ruff check src tests app.py demo",
        "      - name: Type check",
        "        run: mypy",
        "      - name: Test",
        "        run: |",
        "          pytest -q --cov=ledgerlens --cov-report=",
        f"          coverage report --show-missing --omit='*/ledgerlens/dashboard/*' --fail-under={FLOOR}",
    ]


def test_the_coverage_floor_is_compared_to_two_decimals(tmp_path):
    """The test job fails under a coverage floor. At coverage's default of whole percents the
    total is rounded before it is compared: with pytest-cov 7.1 a total of 3.97% against a
    floor of 4 printed "FAIL Required test coverage of 4% not reached" and exited 0, on
    Python 3.9 and 3.12 alike. pyproject.toml sets two decimals. This runs a suite that
    covers two statements of three under this repository's own coverage settings: 66.67%
    must fail a floor of 67 and pass a floor of 66, both as the dashboard job compares it
    (pytest-cov) and as the test job does (`coverage report`, which leaves the dashboard out)."""
    pytest.importorskip("pytest_cov")
    (tmp_path / "thing.py").write_text("X = 1\n\n\ndef unused():\n    return 2\n")
    (tmp_path / "test_thing.py").write_text("import thing\n\n\ndef test_x():\n    assert thing.X == 1\n")
    settings = Path(__file__).resolve().parents[1] / "pyproject.toml"
    # the outer run may itself be measured: its coverage settings must not reach this one
    env = {k: v for k, v in os.environ.items() if not k.startswith(("COV_CORE_", "COVERAGE_"))}
    env.update(COVERAGE_FILE=str(tmp_path / ".coverage"), PYTHONDONTWRITEBYTECODE="1")
    env.pop("PYTHONPATH", None)

    def run(floor):
        return subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--rootdir", str(tmp_path),
             "--cov=thing", f"--cov-config={settings}", f"--cov-fail-under={floor}", "test_thing.py"],
            cwd=tmp_path, env=env, capture_output=True, text=True)

    under, over = run(67), run(66)
    for done in (under, over):  # the suite ran, and its total is printed to two decimals
        assert "1 passed" in done.stdout, done.stdout + done.stderr
        assert re.search(r"(?m)^TOTAL +3 +1 +66\.67%$", done.stdout), done.stdout + done.stderr
    assert under.returncode != 0, under.stdout  # at whole percents this run exits 0
    assert over.returncode == 0, over.stdout + over.stderr

    def report(floor, *more):
        return subprocess.run([sys.executable, "-m", "coverage", "report", f"--rcfile={settings}",
                               f"--fail-under={floor}", *more], cwd=tmp_path, env=env, capture_output=True, text=True)

    assert "66.67%" in report(66).stdout and report(66).returncode == 0
    assert report(67).returncode != 0
    assert "thing.py" not in report(66, "--omit=*/thing.py").stdout.replace("test_thing.py", "")


def test_the_dashboard_job_is_the_whole_suite_with_every_extra_under_both_streamlits():
    """The test job installs no Streamlit, so there tests/test_app.py skips itself, and so
    does the one test in tests/test_report.py that needs pyarrow. This job began as those
    two files with the app extra installed. It now runs the whole suite so: with pyarrow,
    pandas 3 keeps text columns in Arrow, and until this job did, no CI job ran the rest of
    the suite that way (the maintainer's 3.12 venv did, on the pandas it has). On 3.9 under
    Streamlit 1.50 (the last one 3.9 can install) and on 3.12 under the newest; 3.9 on the
    image that still has it, as in the test job. A suite with skipped tests is still a green
    job, so what a test would skip without is imported first, in a step of its own, and the
    run lists what it skipped (-rs; no second -q, which would hide how many passed). Every
    line is pinned, as for the test job."""
    assert as_run(job(read("ci.yml"), "dashboard")) == [
        *up_to_install("3.9", "3.12"),
        '          pip install -e ".[dev,llm,mcp,app]"',
        "      - name: Import what the tests below would skip without",
        "        run: |",
        f'          python -c "{IMPORTS}"',
        "      - name: Test the whole suite",
        "        env:",
        "          COVERAGE_CORE: sysmon",
        "        run: pytest -rs --cov=ledgerlens.dashboard --cov-report=term-missing --cov-fail-under=97",
    ]


def test_the_import_step_names_every_package_a_test_skips_itself_without():
    """The step is the suite's guard against a green job that skipped what it was there to
    run, so its list has to be the suite's own: every package a test file hands to
    `pytest.importorskip`. A new one added to a test fails here until the step imports it."""
    tests = Path(__file__).resolve().parent
    asked = set()
    for path in sorted(tests.glob("test_*.py")):
        asked |= set(re.findall(r"""importorskip\(\s*["']([^"']+)["']""", path.read_text(encoding="utf-8")))
    assert asked - {"numpy"} == SKIPPED_WITHOUT
    # What the step imports, read from its own text. `sys` is not a package, and
    # `streamlit` is there for its version: the tests ask for its testing module.
    plain, harness, sdk = (part.strip() for part in IMPORTS.split(";")[:3])
    imported = set(plain[len("import "):].split(", ")) - {"sys", "streamlit"}
    imported.add(re.fullmatch(r"from (\S+) import AppTest", harness).group(1))
    imported.add(re.fullmatch(r"mcp = __import__\('(\w+)'\) if .+ else None", sdk).group(1))
    assert plain.startswith("import ") and imported == SKIPPED_WITHOUT
    # The step asks for the SDK exactly where the mcp extra installs it: its bound is the
    # extra's marker. Between two Pythons that both run this suite (3.11 for 3.10, say) no
    # run of the step could tell a wrong bound from the right one.
    pyproject = (tests.parent / "pyproject.toml").read_text(encoding="utf-8")
    bound = re.search(r"sys\.version_info >= \((\d+), (\d+)\)", IMPORTS)
    marker = re.search(r"""(?m)^mcp = \["mcp[^;"]*; python_version >= '(\d+)\.(\d+)'"\]$""", pyproject)
    assert bound and marker and bound.groups() == marker.groups() == ("3", "10")


PYTHON_STUB = r"""
# Stands in for the job's python: records what it was handed (the argument count, then every
# argument, each ended by a NUL) and then runs it with this suite's interpreter and no
# site-packages (-S), so that only the stand-in packages on PYTHONPATH can be imported.
printf '%s\0' "$#" "$@" >> "$PYTHON_LOG"
exec "$PYTHON_REAL" -S "$@"
"""


def python_calls(log_path):
    """The calls the stand-in python recorded, each an argv list."""
    if not log_path.exists():
        return []
    fields = log_path.read_text().split("\0")[:-1]  # every field ends with a NUL
    calls, i = [], 0
    while i < len(fields):
        count = int(fields[i])
        calls.append(fields[i + 1:i + 1 + count])
        i += 1 + count
    return calls


def run_step(name, where, *installed, harness="AppTest = object\n"):
    """The script of the step called ``name``, run as the runner runs it: as ci.yml has it,
    through `bash -e` in an empty folder, where the only `python` is a stand-in that records
    what it is handed and runs it with nothing importable but ``installed`` (stand-in
    packages). Run, not read, and read from the workflow rather than from the text pinned
    above: a script weakened in the workflow and in that text at once still fails here. The
    step must be its name and that script and nothing else, since a key beside them (a
    `shell`, an `env`) changes what runs it. What this cannot see: a script written to tell
    this harness from a runner (an empty folder, a stripped environment, `-S`). The result
    depends neither on what this interpreter has installed nor on where pytest was started.
    ``harness`` is what streamlit/testing/v1.py holds, or None for a Streamlit with no
    testing package at all."""
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("needs bash, as the runner has")
    packages, stub, checkout = where / "packages", where / "bin", where / "checkout"
    if os.pathsep in str(stub):
        pytest.skip("the stand-in's folder cannot be all of PATH: its path holds the separator")
    for folder in (packages, stub, checkout):
        folder.mkdir(parents=True)
    _name, run, *script = step_lines(read("ci.yml"), name)
    assert run == "        run: |" and all(line.startswith(" " * 10) for line in script), name
    for package in installed:
        (packages / package).mkdir()
        (packages / package / "__init__.py").write_text('__version__ = "0.0"\n')
    if "streamlit" in installed and harness is not None:
        (packages / "streamlit" / "testing").mkdir()
        (packages / "streamlit" / "testing" / "__init__.py").write_text("")
        if harness:
            (packages / "streamlit" / "testing" / "v1.py").write_text(harness)
    (stub / "python").write_text(f"#!{bash}" + PYTHON_STUB)
    (stub / "python").chmod(0o755)
    env = {"PATH": str(stub),  # the stand-in is the only python there is
           "PYTHONPATH": str(packages), "PYTHON_REAL": sys.executable,
           "PYTHON_LOG": str(where / "python.log")}
    if "LD_LIBRARY_PATH" in os.environ:  # setup-python sets it, for its interpreter's own library
        env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH"]
    run = subprocess.run([bash, "-e", "-c", step_script(read("ci.yml"), name)], cwd=checkout,
                         capture_output=True, text=True, env=env)
    # One call, and nothing between `python` and its `-c`: under `python -S` the job's own
    # interpreter would not look in site-packages, where what a job installs is.
    assert [call[:-1] for call in python_calls(where / "python.log")] == [["-c"]], run.stderr
    return run


def test_the_no_pyarrow_step_fails_where_pyarrow_can_be_imported(tmp_path):
    step = "No pyarrow in this job"
    without = run_step(step, tmp_path / "without")
    assert (without.returncode, without.stdout, without.stderr) == (0, "", "")
    having = run_step(step, tmp_path / "with", "pyarrow")
    assert (having.returncode, having.stderr) == (1, "pyarrow is installed in this job\n")


def test_the_import_step_fails_without_any_one_of_what_the_tests_would_skip_for(tmp_path):
    step = "Import what the tests below would skip without"
    # The MCP SDK cannot be installed below Python 3.10, so the step asks for it from 3.10
    # on. The stand-in python is this suite's interpreter: on 3.9 this test shows the step
    # passing without the SDK, and on 3.10 and later failing without it.
    with_sdk = sys.version_info >= (3, 10)
    every = ("anthropic", "pyarrow", "pytest_cov", "streamlit") + (("mcp",) if with_sdk else ())
    whole = run_step(step, tmp_path / "all", *every)
    sdk = "imported" if with_sdk else "not for this Python"
    assert (whole.returncode, whole.stdout) == (0, f"streamlit 0.0 pyarrow 0.0 anthropic 0.0 mcp {sdk}\n")
    for missing in every:
        short = run_step(step, tmp_path / f"no-{missing}", *(n for n in every if n != missing))
        assert short.returncode == 1 and f"No module named '{missing}'" in short.stderr, missing
    # tests/test_app.py skips itself where Streamlit has no testing package, or one with no
    # v1 module. A v1 with no AppTest in it is an error there, not a skip: that variant
    # holds the step to the name the file imports.
    for name, harness, said in (("no-testing", None, "No module named 'streamlit.testing'"),
                                ("no-v1", "", "No module named 'streamlit.testing.v1'"),
                                ("no-apptest", "OTHER = 1\n", "cannot import name 'AppTest'")):
        bare = run_step(step, tmp_path / name, *every, harness=harness)
        assert bare.returncode == 1 and said in bare.stderr, (name, bare.stderr)


def test_ci_runs_for_a_pull_request_a_push_to_main_and_by_hand():
    """A change to ci.yml is first run by the pull request that makes it."""
    assert block(uncommented(read("ci.yml")), "on") == [
        "  push:", "    branches: [main]", "  pull_request:", "    branches: [main]",
        "  workflow_dispatch:"]


def test_ci_has_these_five_jobs_and_nothing_set_for_all_of_them():
    """Eight checks: the suite on three Pythons, the dashboard job on two, the package, and the two gates.
    And no key at the top but the name, the triggers and the jobs: an `env`, a `defaults` or
    a `permissions` there changes every job without touching a line the pins above read (a
    PYTEST_ADDOPTS for the whole workflow, say). Whole lines, so a key that is quoted or
    carries a comment is read as well."""
    ci = uncommented(read("ci.yml"))
    assert re.findall(r"(?m)^(\S.*)$", ci) == ["name: CI", "on:", "jobs:"]
    # Every line at the jobs' indent, whole: a sixth job's key may carry a comment, be
    # quoted, or hold the job in flow style on its own line.
    assert re.findall(r"(?m)^  (\S.*)$", ci.split("\njobs:\n", 1)[1]) == [
        "test:", "dashboard:", "package:", "rule-1:", "detection-quality:"]


BUILD = [
    "      - name: Build",
    "        run: |",
    "          python -m pip install --upgrade pip",
    "          pip install build twine",
    "          python -m build",
    "          twine check --strict dist/*",
]
USE = [
    "      - name: Install it where there is no checkout, and use it",
    "        run: python .github/check_package.py dist",
]


def test_ci_builds_and_uses_the_package_as_the_publishing_workflow_does():
    """What is published was built and checked by these lines, and so was every pull request."""
    assert as_run(job(read("ci.yml"), "package")) == [
        "    runs-on: ubuntu-latest",
        "    steps:",
        "      - uses: actions/checkout@v7",
        "      - uses: actions/setup-python@v7",
        "        with:",
        '          python-version: "3.12"',
        *BUILD,
        *USE,
    ]
    build = as_run(job(read("publish.yml"), "build"))
    # Handed over before it is used: using it runs other packages' code beside the files. The
    # job that uploads needs this one, so a check that fails still publishes nothing.
    assert build[build.index(BUILD[0]):] == [
        *BUILD,
        "      - uses: actions/upload-artifact@v7",
        "        with:",
        "          name: dist",
        "          path: dist/",
        "          if-no-files-found: error",
        *USE,
    ]


def test_publishing_is_by_hand_and_only_the_upload_can_ask_for_a_key():
    """The job that builds runs this repository's code and its dependencies', so it can ask for
    no key; the job that can runs neither, and uploads the files it was handed."""
    text = uncommented(read("publish.yml"))
    assert re.findall(r"(?m)^(\S.*)$", text) == ["name: Publish", "on:", "permissions: {}", "concurrency:", "jobs:"]
    assert block(text, "on") == [
        "  workflow_dispatch:", "    inputs:", "      index:", "        description: Where to publish",
        "        type: choice", "        options: [testpypi, pypi]", "        default: testpypi"]
    assert re.findall(r"(?m)^  (\S.*)$", text.split("\njobs:\n", 1)[1]) == ["build:", "publish:"]
    assert "secrets." not in text and text.count("id-token") == 1
    build = job(text, "build")
    assert "    permissions:\n      contents: read\n    steps:" in build and "persist-credentials: false" in build
    assert as_run(job(text, "publish")) == [
        "    needs: build",
        "    runs-on: ubuntu-latest",
        "    timeout-minutes: 10",
        "    environment: ${{ inputs.index }}",
        "    permissions:",
        "      id-token: write",
        "    steps:",
        "      - uses: actions/download-artifact@v8",
        "        with:",
        "          name: dist",
        "          path: dist/",
        "      - uses: pypa/gh-action-pypi-publish@7245906fb61fa33a13554f9d5fb856fe61758086",
        "        with:",
        "          repository-url: ${{ inputs.index == 'pypi' && 'https://upload.pypi.org/legacy/' "
        "|| 'https://test.pypi.org/legacy/' }}",
    ]


@pytest.mark.parametrize("index, ref, becomes", [
    ("pypi", "refs/tags/v{}", "{}"),
    ("pypi", "refs/heads/main", None),          # a branch, whatever it holds
    ("pypi", "refs/heads/v{}", None),           # a branch named like the tag
    ("pypi", "refs/tags/v0.0.1", None),         # another version's tag
    ("testpypi", "refs/heads/main", "{}.dev41"),
    ("testpypi", "refs/tags/v{}", "{}.dev41"),  # a rehearsal never uses up the version itself
])
def test_pypi_takes_only_the_tag_of_the_version_and_a_rehearsal_takes_its_own_number(tmp_path, index, ref, becomes):
    """The step itself, run on a copy of this pyproject.toml."""
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("no bash here")
    version = re.search(r'(?m)^version = "(.+)"$', (WORKFLOWS.parents[1] / "pyproject.toml").read_text()).group(1)
    shutil.copy(WORKFLOWS.parents[1] / "pyproject.toml", tmp_path / "pyproject.toml")
    lines = as_run(job(read("publish.yml"), "build"))
    at = lines.index("      - name: Settle the version")
    assert lines[at + 1:at + 4] == ["        env:", "          INDEX: ${{ inputs.index }}", "        run: |"]
    script = "\n".join(line[10:] for line in lines[at + 4:lines.index("      - name: Build")])
    run = subprocess.run([bash, "-e", "-c", script], cwd=tmp_path, capture_output=True, text=True,
                         env={"PATH": os.environ["PATH"], "INDEX": index, "GITHUB_REF": ref.format(version),
                              "GITHUB_RUN_NUMBER": "41"})
    now = re.findall(r'(?m)^version = "(.+)"$', (tmp_path / "pyproject.toml").read_text())
    assert (run.returncode == 0) is (becomes is not None), run.stdout + run.stderr
    assert now == [(becomes or "{}").format(version)]


def test_the_two_gates_are_these_lines_outside_their_scripts():
    """rule-1 and detection-quality are not pinned line for line as the two jobs above are:
    rule 1's script is read for its pattern, and the detection gate's is run (both further
    down). Every line outside their scripts is pinned here, so neither gate can be switched
    off beside its script by a key: an `if`, a `continue-on-error`, a `shell`, an `env`, a
    `defaults`, however the key is spelled. With the two pins above and the top level, no
    such key can be added anywhere in the workflow."""
    ci = read("ci.yml")
    assert outside_scripts(job(ci, "rule-1")) == [
        "    runs-on: ubuntu-latest",
        "    steps:",
        "      - uses: actions/checkout@v7",
        "      - name: No data or secret files are tracked",
        "        shell: bash",
        "        run: |",
    ]
    assert outside_scripts(job(ci, "detection-quality")) == [
        "    runs-on: ubuntu-latest",
        "    steps:",
        "      - uses: actions/checkout@v7",
        "      - uses: actions/setup-python@v7",
        "        with:",
        '          python-version: "3.12"',
        "          cache: pip",
        "      - name: Install",
        "        run: |",
        "      - name: Generate ledger and evaluate",
        "        run: |",
        "      - name: Assert detection has not regressed",
        "        run: |",
    ]


def test_ci_still_has_its_rule_1_job_and_claude_yml_its_mention_gate():
    assert re.search(r"(?m)^  rule-1:$", read("ci.yml"))
    claude = read("claude.yml")
    # one test per place a mention can arrive; the weekly Issue relies on the last two
    assert len(re.findall(r"contains\(github\.event\.[\w.]+, '@claude'\)", claude)) == 5
    assert "contains(github.event.issue.body, '@claude')" in claude
    assert "contains(github.event.issue.title, '@claude')" in claude


def test_the_rule_1_patterns_catch_a_controls_file_wherever_it_sits():
    """A company's controls file names its approvers, real people: git ignores it anywhere, and
    both copies of rule 1's pattern (CI's job and CLAUDE.md's command) refuse it, in any case."""
    from ledgerlens.connectors.tokens import repository_root

    root = Path(__file__).resolve().parents[1]
    ci = re.search(r"(?m)^ +pattern='([^']+)'$", read("ci.yml")).group(1)
    guide = re.search(r"LC_ALL=C grep -zaiE '([^']+)'", (root / "CLAUDE.md").read_text()).group(1)
    # Any case comes from grep's -i, not from the pattern: on Linux a name's case is its own.
    assert re.search(r'grep -zaiE -e "\$pattern"', read("ci.yml"))
    for pattern in (ci, guide):
        for path in ("books.controls.json", "tests/fixtures/x.controls.json", "Books.CONTROLS.JSON"):
            assert re.search(pattern, path, re.IGNORECASE), (pattern, path)
        assert not re.search(pattern, "src/ledgerlens/controls.py", re.IGNORECASE)
    if repository_root(root) is None:
        pytest.skip("not a git checkout: .gitignore cannot be asked")
    for path in ("books.controls.json", "tests/fixtures/x.controls.json", "data/qbo-ledger.controls.json"):
        # as a case-sensitive filesystem reads .gitignore, with nothing later negating the line
        asked = subprocess.run(["git", "-c", "core.ignorecase=false", "check-ignore", "--no-index",
                                "-q", path], cwd=root)
        assert asked.returncode == 0, path


def gate_script(ci):
    """The Python the detection gate hands `python -`, as the runner would. The step's script
    is that one command and its here-document: a line before it (an `exit 0`) or after it
    would run on the runner and not here."""
    first, *python, last = step_script(ci, "Assert detection has not regressed").rstrip("\n").split("\n")
    assert (first, last) == ("python - <<'PY'", "PY"), (first, last)
    return "\n".join(python) + "\n"


def test_the_gates_script_prints_the_caveat_before_the_figures_it_logs(tmp_path):
    """The detection gate's log is public, and so is the weekly run's: `test` and `score` print
    the caveat themselves (tests/test_cli.py); the gate's own script has to as well. Run, not
    read: a commented-out print, an `if False:` and a line that breaks the heredoc all kept
    the substring in the file."""
    script = gate_script(read("ci.yml"))
    assert "load_labels" in script and "sys.exit(1)" in script
    main(["generate", "--out-dir", str(tmp_path / "data")])  # what the step before it does
    run = subprocess.run([sys.executable, "-"], input=script, cwd=tmp_path,
                         capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    printed = " ".join(run.stdout.split())
    assert evaluate.DETECTION_CAVEAT in printed
    assert printed.index(evaluate.DETECTION_CAVEAT) < printed.index("Precision")
    assert printed.endswith("detection quality within expected bounds")
    # and the gate can fail: labels that mark no anomaly put recall at 0, under its floor
    labels = tmp_path / "data" / "labels.csv"
    labels.write_text(re.sub(r"(?m)^([^,\n]+),True,[^\n]*$", r"\1,False,", labels.read_text()))
    failing = subprocess.run([sys.executable, "-"], input=script, cwd=tmp_path,
                             capture_output=True, text=True)
    assert failing.returncode == 1 and "::error::recall 0.000 fell below floor 0.90" in failing.stdout


# --- the step that opens the Issue, run for real against a stand-in gh --------

GH_STUB = r"""#!/bin/bash
# Stands in for gh: records each call (the argument count, the repository it was aimed at,
# then every argument, each ended by a NUL so an empty one or one holding a newline is kept
# whole) and answers the four the step reads from or relies on.
printf '%s\0' "$#" "GH_REPO=${GH_REPO-}" "$@" >> "$GH_LOG"
case "$1 $2" in
  "label create") [ -z "${GH_FAIL_LABEL:-}" ] || exit 1 ;;
  "issue list") [ -z "${GH_FAIL_LIST:-}" ] || exit 1; for number in $GH_PREVIOUS; do echo "$number"; done ;;
  "issue create")
    [ -z "${GH_FAIL_CREATE:-}" ] || exit 1
    while [ $# -gt 1 ]; do [ "$1" != "--body-file" ] || cp "$2" "$GH_POSTED"; shift; done
    echo "https://github.com/example/repo/issues/13" ;;
  "issue close") [ -z "${GH_FAIL_CLOSE:-}" ] || exit 1 ;;
esac
"""


def issue_step(weekly):
    """The script of the "Open the Issue" step, as bash would be handed it."""
    return step_script(weekly, "Open the Issue")


def run_issue_step(weekly, tmp_path, previous="11 12", fail_create=False, fail_label=False,
                   fail_list=False, fail_close=False):
    """Run the step's script against the stand-in. Returns the run and the calls gh saw, each
    an argv list (so an unquoted "$title" shows as twelve arguments, not as one line)."""
    if not (shutil.which("bash") and shutil.which("jq")):
        pytest.skip("needs bash and jq, as the runner has")
    stub = tmp_path / "bin"
    if os.pathsep in str(stub):  # PATH would split there, and the real gh would be found first
        pytest.skip("the stand-in's folder cannot go on PATH: its path holds the separator")
    stub.mkdir()
    (stub / "gh").write_text(GH_STUB)
    (stub / "gh").chmod(0o755)
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "summary.md").write_text("THE SUMMARY\n\nits last line\n")
    (tmp_path / "out" / "summary.json").write_text('{"run_date": "2001-02-03", "flagged": 3, "entries": 7}')
    env = {
        "PATH": f"{stub}{os.pathsep}{os.environ['PATH']}",  # the stand-in is found first: no network
        "GH_TOKEN": "not-a-token", "GH_LOG": str(tmp_path / "gh.log"),
        "GH_POSTED": str(tmp_path / "posted.md"), "GH_PREVIOUS": previous,
        "GITHUB_REPOSITORY": "example/repo", "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_RUN_ID": "4242", "GITHUB_SHA": "0123abc",
    }
    for name, failing in (("CREATE", fail_create), ("LABEL", fail_label), ("LIST", fail_list),
                          ("CLOSE", fail_close)):
        if failing:
            env[f"GH_FAIL_{name}"] = "1"
    run = subprocess.run(["bash", "-c", issue_step(weekly)], cwd=tmp_path, env=env,
                         capture_output=True, text=True)
    return run, gh_calls(tmp_path / "gh.log")


def gh_calls(log_path):
    """The calls the stand-in recorded, each an argv list, every one aimed at this run's repository."""
    if not log_path.exists():
        return []
    fields = log_path.read_text().split("\0")[:-1]  # every field ends with a NUL
    calls, i = [], 0
    while i < len(fields):
        count, repo = int(fields[i]), fields[i + 1]
        assert repo == "GH_REPO=example/repo", repo
        calls.append(fields[i + 2:i + 2 + count])
        i += 2 + count
    return calls


def test_the_issue_step_posts_the_summary_then_closes_only_the_older_issues(weekly, tmp_path):
    run, calls = run_issue_step(weekly, tmp_path)
    assert run.returncode == 0, run.stderr
    new = "https://github.com/example/repo/issues/13"
    closing = ["--comment", f"Superseded by {new}. Closing is not a review of these numbers."]
    assert calls == [  # one argument per element: a title or a comment left unquoted would be many
        ["label", "create", "weekly-run", "--description", "Opened by the weekly synthetic run",
         "--color", "0E8A16", "--force"],
        ["issue", "list", "--label", "weekly-run", "--state", "open", "--limit", "100",
         "--json", "number", "--jq", ".[].number"],
        ["issue", "create", "--title",
         "Weekly synthetic run 2001-02-03: 3 of 7 entries flagged by the rule tier",
         "--label", "weekly-run", "--body-file", "out/summary.md"],
        ["issue", "close", "11", *closing],
        ["issue", "close", "12", *closing],
    ]
    posted = (tmp_path / "posted.md").read_text()
    # the summary itself, a blank line, then the run's own line: exactly that, so the line is
    # never part of the summary's last list item and never in place of anything
    assert posted == ("THE SUMMARY\n\nits last line\n"
                      "\nRun: https://github.com/example/repo/actions/runs/4242 at commit 0123abc\n")
    assert f"Opened {new}" in run.stdout
    assert "@" not in " ".join(" ".join(argv) for argv in calls) + posted


def test_the_issue_step_with_no_older_issue_closes_nothing(weekly, tmp_path):
    run, calls = run_issue_step(weekly, tmp_path, previous="")
    assert run.returncode == 0, run.stderr  # `set -u` and an empty list
    assert [argv[:2] for argv in calls] == [["label", "create"], ["issue", "list"], ["issue", "create"]]


def test_the_issue_step_closes_nothing_when_the_new_issue_could_not_be_opened(weekly, tmp_path):
    run, calls = run_issue_step(weekly, tmp_path, fail_create=True)
    assert run.returncode != 0
    assert not any(argv[:2] == ["issue", "close"] for argv in calls)  # the last run's Issue stays open


def test_the_issue_step_stops_at_the_first_call_that_fails(weekly, tmp_path):
    """A label that cannot be made is a token or permission problem: said there, not three calls on."""
    run, calls = run_issue_step(weekly, tmp_path, fail_label=True)
    assert run.returncode != 0
    assert [argv[:2] for argv in calls] == [["label", "create"]]


def test_the_issue_step_opens_nothing_when_the_older_issues_cannot_be_listed(weekly, tmp_path):
    """A list that failed quietly would open a new Issue and close nothing: two open at once."""
    run, calls = run_issue_step(weekly, tmp_path, fail_list=True)
    assert run.returncode != 0
    assert [argv[:2] for argv in calls] == [["label", "create"], ["issue", "list"]]


def test_the_issue_step_fails_when_an_older_issue_cannot_be_closed(weekly, tmp_path):
    """The new Issue exists by then; the run still fails, so an older one left open is seen."""
    run, calls = run_issue_step(weekly, tmp_path, fail_close=True)
    assert run.returncode != 0 and calls[-1][:2] == ["issue", "close"]
    assert (tmp_path / "posted.md").exists()


def test_the_issue_step_runs_in_bash_with_the_runs_token_and_nothing_else(weekly):
    """`shell: bash` (the script relies on it), the token as GH_TOKEN, and no `if:` or
    `continue-on-error:` that would let the step be skipped or its failure ignored."""
    step = weekly.split("      - name: Open the Issue\n", 1)[1].split("\n      - ", 1)[0]
    header = step.split("        run: |\n", 1)[0]
    assert [line.strip() for line in header.splitlines()] == [
        "shell: bash", "env:", "GH_TOKEN: ${{ github.token }}"]
    # a YAML key can follow the script as well as precede it: the step's keys, wherever they are
    keys = [line.strip() for line in step.splitlines()
            if line.startswith(" " * 8) and not line.startswith(" " * 9)]
    assert keys == ["shell: bash", "env:", "run: |"]


def test_the_stand_in_records_an_empty_argument_and_one_holding_a_newline(tmp_path):
    """One argument per line could not hold either: the record format is NUL-separated with
    the argument count first, so what the step hands gh is read back exactly."""
    stub = tmp_path / "gh"
    stub.write_text(GH_STUB)
    stub.chmod(0o755)
    env = {"PATH": os.environ["PATH"], "GH_LOG": str(tmp_path / "gh.log"), "GH_REPO": "example/repo"}
    subprocess.run([str(stub), "issue", "close", "11", "--comment", "", "two\nlines"], env=env, check=True)
    subprocess.run([str(stub), "issue", "list"], env=env, check=True)
    assert gh_calls(tmp_path / "gh.log") == [
        ["issue", "close", "11", "--comment", "", "two\nlines"], ["issue", "list"]]
