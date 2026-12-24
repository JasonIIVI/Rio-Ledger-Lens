"""Check what is about to be published: ``python .github/check_package.py dist``.

CI runs this on every pull request and publish.yml on the files it uploads. It looks at the
wheel and the source archive in the folder, installs the wheel into an environment of its own
in a folder with no checkout, and uses it there as a stranger would.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tarfile
import tempfile
import venv
import zipfile
from pathlib import Path

#: All that either file may hold, whole names. Anything else stops the check: a ledger, a review
#: database or a key that strayed into the package is on PyPI for good, deleted or not.
MODULE = r"ledgerlens/(?:[a-z_]+/)*[a-z_]+\.py|ledgerlens/py\.typed"
WHEEL = rf"{MODULE}|rio_ledger_lens-[^/]+\.dist-info/(?:licenses/LICENSE|METADATA|WHEEL|RECORD|entry_points\.txt|top_level\.txt)"
SOURCE = (rf"src/(?:{MODULE})|LICENSE|MANIFEST\.in|PKG-INFO|README\.md|docs/pypi\.md|pyproject\.toml|setup\.cfg"
          r"|src/rio_ledger_lens\.egg-info/[A-Za-z_-]+(?:\.txt)?")

#: Drawn as Streamlit draws it, from the script `ledgerlens dashboard` has it run.
DRAW = """
import sys
from pathlib import Path
import ledgerlens.dashboard
from streamlit.testing.v1 import AppTest
script = Path(ledgerlens.dashboard.__file__).with_name("app.py")
sys.argv = [str(script)]
page = AppTest.from_file(str(script), default_timeout=300).run()
assert not page.exception, page.exception
assert "Flagged" in [metric.label for metric in page.metric], "the page drew no queue"
print("the dashboard draws, from", script)
"""


def strays(dist: Path) -> list[str]:
    """What the wheel and the source archive hold that no release should, and what is missing."""
    wheels, sources = sorted(dist.glob("*.whl")), sorted(dist.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sources) != 1:
        return [f"{dist} holds {len(wheels)} wheels and {len(sources)} source archives, not one of each"]
    with zipfile.ZipFile(wheels[0]) as archive:
        found = [f"{wheels[0].name}: {name!a}" for name in archive.namelist() if not re.fullmatch(WHEEL, name)]
    with tarfile.open(sources[0]) as archive:
        for member in archive.getmembers():
            name = member.name.partition("/")[2]
            if not member.isdir() and not (member.isfile() and re.fullmatch(SOURCE, name)):
                found.append(f"{sources[0].name}: {member.name!a}")
    return found


def use(wheel: Path) -> None:
    """Install the wheel with the app extra where there is no checkout, and run it."""
    env = {name: value for name, value in os.environ.items() if name not in ("PYTHONPATH", "ANTHROPIC_API_KEY")}
    with tempfile.TemporaryDirectory() as folder:
        venv.create(Path(folder) / "env", with_pip=True)
        programs = Path(folder) / "env" / "bin"

        def run(program: str, *args: str, ends: int = 0) -> str:
            done = subprocess.run([str(programs / program), *args], cwd=folder, env=env, text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            print(f"$ {program} {' '.join(args) if program != 'python' else '...'}\n{done.stdout[-600:]}", flush=True)
            if done.returncode != ends:
                raise SystemExit(f"{program} exited {done.returncode}, not {ends}")
            return done.stdout

        run("pip", "install", "--quiet", "--disable-pip-version-check", f"{wheel.resolve()}[app]")
        run("ledgerlens", "--version")
        run("ledgerlens", "generate")
        run("ledgerlens", "test", "data/ledger.csv")  # no labels: a public log, and no figure without its caveat
        run("ledgerlens", "report", "data/ledger.csv", "--out", "workpaper.xlsx")
        run("python", "-c", DRAW)
        if "pip install 'mcp" not in run("ledgerlens-mcp", ends=2):
            raise SystemExit("ledgerlens-mcp does not say what it needs")


def main() -> int:
    dist = Path(sys.argv[1])
    found = strays(dist)
    if found:
        print("not for publication:", *found, sep="\n  ")
        return 1
    use(next(dist.glob("*.whl")))
    print("the package is what it should be, and works where there is no checkout")
    return 0


if __name__ == "__main__":
    sys.exit(main())
