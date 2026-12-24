"""What is published under rio-ledger-lens: its name and metadata, its page on PyPI, and the check
that CI and publish.yml run on the files themselves (.github/check_package.py)."""

import importlib.util
import io
import re
import shlex
import sys
import tarfile
import types
import zipfile
from pathlib import Path

import pytest

import ledgerlens
from ledgerlens import cli, jets

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
PAGE = (ROOT / "docs" / "pypi.md").read_text(encoding="utf-8")


def extra(name):
    return re.search(rf"(?m)^{name} = \[(.*)\]", PYPROJECT).group(1)


def test_the_name_on_pypi_is_ours_and_the_command_keeps_its_own():
    assert re.search(r'(?m)^name = "rio-ledger-lens"$', PYPROJECT)
    assert re.search(r'(?m)^readme = "docs/pypi\.md"', PYPROJECT)
    assert re.search(r'(?m)^license = "MIT"$', PYPROJECT) and "License ::" not in PYPROJECT  # one or the other
    assert re.search(r'(?m)^ledgerlens = "ledgerlens\.cli:main"\nledgerlens-mcp = "ledgerlens\.cli:mcp_main"$', PYPROJECT)


def test_the_pythons_it_names_are_the_ones_ci_runs(capsys):
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    ran = re.search(r'python-version: \["3\.9", (.+)\]', ci).group(0)
    assert re.findall(r"Python :: (3\.\d+)", PYPROJECT) == re.findall(r"3\.\d+", ran)
    with pytest.raises(SystemExit) as done:
        cli.main(["--version"])
    assert done.value.code == 0 and capsys.readouterr().out == f"rio-ledger-lens {ledgerlens.__version__}\n"


@pytest.mark.parametrize("mcp", [None, types.ModuleType("mcp")], ids=["no SDK", "one without its v2 server"])
def test_what_an_install_without_an_extra_is_told_to_add_is_what_the_extra_adds(monkeypatch, capsys, mcp):
    """Named by the package, not by the extra: true in a checkout and in an installed copy."""
    source = {name: (ROOT / "src" / "ledgerlens" / f"{name}.py").read_text(encoding="utf-8") for name in ("cli", "narrate")}
    assert f"pip install '{extra('app').strip(chr(34))}'" in source["cli"]
    assert f"pip install '{extra('llm').strip(chr(34))}'" in source["narrate"]
    for name in [name for name in sys.modules if name == "ledgerlens.mcp_server" or name.split(".")[0] == "mcp"]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setitem(sys.modules, "mcp", mcp)
    assert cli.mcp_main() == 2
    said = capsys.readouterr()
    assert said.out == "" and f"pip install '{extra('mcp').strip(chr(34)).split(';')[0]}'" in said.err


def test_the_mcp_command_serves_when_the_sdk_is_there(monkeypatch):
    pytest.importorskip("mcp")
    from ledgerlens import mcp_server

    monkeypatch.setattr(mcp_server, "main", lambda: 7)
    assert cli.mcp_main() == 7


def test_the_page_on_pypi_can_be_followed_from_there():
    """A relative link, an image or a Mermaid block works on GitHub and not on PyPI."""
    links = re.findall(r"\]\(([^)]+)\)", PAGE)
    assert links and all(link.startswith("https://github.com/JasonIIVI/Rio-Ledger-Lens") for link in links)
    readme = (ROOT / "README.md").read_text(encoding="utf-8").lower()
    for link in links:
        path, _, section = link.partition("#")
        if "/blob/main/" in path:
            assert (ROOT / path.split("/blob/main/")[1]).is_file(), link
        elif section != "readme":
            assert re.sub(r"[^a-z0-9 ]", "", section.replace("-", " ")) in re.sub(r"[^a-z0-9 #\n]", "", readme), link
    assert "mermaid" not in PAGE and "](docs/" not in PAGE and "<" not in PAGE


def test_the_page_names_everything_that_sends_a_ledgers_text_out():
    """The extras that talk to a service, and the connector: a new one is added to the page on purpose."""
    leaves = PAGE.split("## What leaves your computer")[1].split("## ")[0]
    assert "Three features" in leaves
    for named in ("Claude note", "QuickBooks Online pull", "Claude Desktop"):
        assert named in leaves, named
    assert "OS Independent" not in PYPROJECT and "Windows" in PAGE  # CI runs Linux, the maintainer a Mac


def test_the_commands_on_the_page_are_ones_the_package_has():
    script = re.search(r"(?s)```bash\n(.*?)```", PAGE).group(1).splitlines()
    argv = [shlex.split(line, comments=True) for line in script if line]
    assert argv[0] == ["pip", "install", "rio-ledger-lens[app]"] and len(argv) == 5
    for program, *args in argv[1:]:
        assert program == "ledgerlens" and cli.build_parser().parse_args(args).command
    assert "twelve journal-entry tests" in PAGE and len(jets.REGISTRY) == 12
    assert set(re.findall(r"(?m)^\| `(\w+)` \|", PAGE)) == {"app", "llm", "mcp"}


def test_the_page_quotes_no_detection_figure():
    """They are partly circular, and the README gives each with its caveat."""
    prose = re.sub(r"Python 3\.\d+", "Python", PAGE)
    assert not re.search(r"\d\.\d|\d ?%|precision|recall", prose) and "partly\ncircular" in PAGE


# --- the check on the files ---


@pytest.fixture(scope="module")
def check():
    spec = importlib.util.spec_from_file_location("check_package", ROOT / ".github" / "check_package.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def dist(tmp_path):
    """A wheel and a source archive with the names a real build gives them."""
    modules = [str(p.relative_to(ROOT / "src")) for p in sorted((ROOT / "src" / "ledgerlens").rglob("*.py"))]
    info = [f"rio_ledger_lens-1.dist-info/{n}" for n in ("METADATA", "WHEEL", "RECORD", "entry_points.txt", "top_level.txt", "licenses/LICENSE")]
    top = ["LICENSE", "MANIFEST.in", "PKG-INFO", "README.md", "docs/pypi.md", "pyproject.toml", "setup.cfg",
           "src/rio_ledger_lens.egg-info/SOURCES.txt", "src/rio_ledger_lens.egg-info/PKG-INFO"]

    def build(wheel=(), source=()):
        with zipfile.ZipFile(tmp_path / "rio_ledger_lens-1-py3-none-any.whl", "w") as archive:
            for name in [*modules, "ledgerlens/py.typed", *info, *wheel]:
                archive.writestr(name, "")
        with tarfile.open(tmp_path / "rio_ledger_lens-1.tar.gz", "w:gz") as archive:
            for name in [*top, "src/ledgerlens/py.typed", *(f"src/{m}" for m in modules), *source]:
                archive.addfile(tarfile.TarInfo(f"rio_ledger_lens-1/{name}"), io.BytesIO())
        return tmp_path
    return build


def test_the_package_as_it_is_built_passes(check, dist):
    assert check.strays(dist()) == []


@pytest.mark.parametrize("name", [
    "data/ledger.csv", "ledgerlens/ledger.csv", "ledgerlens/books.controls.json", "ledgerlens/.env", ".env",
    "ledgerlens/review.sqlite", "ledgerlens/dashboard/notes.md", "ledgerlens/x.py.csv", "tests/test_cli.py", "ledgerlens/x.py\n"])
def test_anything_else_in_either_file_stops_the_release(check, dist, name):
    for where in ({"wheel": [name]}, {"source": [name]}, {"source": [f"src/{name}"]}):
        found = check.strays(dist(**where))
        assert len(found) == 1 and ascii(name)[1:-1] in found[0], where


def test_a_missing_or_a_second_file_stops_the_release(check, dist, tmp_path, monkeypatch, capsys):
    folder = dist()
    (folder / "rio_ledger_lens-0-py3-none-any.whl").write_bytes(b"")
    assert "2 wheels and 1 source" in check.strays(folder)[0]
    monkeypatch.setattr(sys, "argv", ["check_package.py", str(folder)])
    monkeypatch.setattr(check, "use", lambda wheel: pytest.fail("a refused package was installed"))
    assert check.main() == 1 and "not for publication" in capsys.readouterr().out
