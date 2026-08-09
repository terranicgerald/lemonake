"""The install path a stranger actually takes.

Everything else in this suite runs from the source tree with `src` on the
path, which hides the one bug that breaks a real install: `concepts/` lives at
the repo root, so a wheel that does not carry it produces a lemonake that loads
zero concepts and reports no findings. Slow, so it is opt-in.
"""

from __future__ import annotations

import os
import subprocess
import sys
import venv
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

pytestmark = pytest.mark.skipif(
    not os.environ.get("LEMONAKE_PACKAGING_TESTS"),
    reason="set LEMONAKE_PACKAGING_TESTS=1 to run the wheel install tests",
)


@pytest.fixture(scope="module")
def installed(tmp_path_factory):
    """Build a wheel and install it, non-editably, into a fresh venv."""
    work = tmp_path_factory.mktemp("install")
    env_dir = work / "venv"
    venv.create(env_dir, with_pip=True)
    python = env_dir / "bin" / "python"

    subprocess.run(
        [str(python), "-m", "pip", "install", "--quiet", str(REPO)],
        check=True,
        capture_output=True,
    )
    return env_dir


def test_the_installed_binary_loads_the_whole_library(installed, tmp_path):
    lemonake = installed / "bin" / "lemonake"
    assert lemonake.exists(), "console script was not installed"

    out = subprocess.run(
        [str(lemonake), "--project-dir", str(tmp_path), "--charset", "ascii", "status"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "28 concepts loaded" in out


def test_the_installed_copy_never_reads_the_repo(installed, tmp_path):
    """Resolution must come from inside the package, not from a sibling checkout."""
    python = installed / "bin" / "python"
    out = subprocess.run(
        [str(python), "-c",
         "from lemonake.concepts import CONCEPTS_DIR, SCHEMA_PATH;"
         "print(CONCEPTS_DIR); print(SCHEMA_PATH)"],
        capture_output=True,
        text=True,
        check=True,
        cwd=str(tmp_path),
    ).stdout.split()
    for path in out:
        assert str(REPO) not in path, f"installed copy reaches back into the repo: {path}"
        assert Path(path).exists()


def test_the_installed_scanner_still_finds_a_planted_vulnerability(installed, tmp_path):
    target = tmp_path / "api.py"
    target.write_text(
        'STRIPE_KEY = "sk-live-4eC39HqLyjWDarjtT1zdp7dc"\n', encoding="utf-8"
    )
    result = subprocess.run(
        [str(installed / "bin" / "lemonake"), "--project-dir", str(tmp_path),
         "--width", "100", "--charset", "ascii", "security", str(target)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "Hardcoded Secret" in result.stdout


def test_a_library_with_no_concepts_is_an_error_not_an_empty_scan(installed, tmp_path):
    """The failure this test exists for: silence that reads as safety."""
    python = installed / "bin" / "python"
    empty = tmp_path / "empty-concepts"
    empty.mkdir()
    script = (
        "import sys; from pathlib import Path;"
        "from lemonake.concepts import load_library, ConceptError\n"
        "for d in (Path(sys.argv[1]), Path(sys.argv[1]) / 'missing'):\n"
        "    try:\n"
        "        load_library(d); print('LOADED')\n"
        "    except ConceptError as exc: print('RAISED', exc)\n"
    )
    out = subprocess.run(
        [str(python), "-c", script, str(empty)],
        capture_output=True, text=True, check=True,
    ).stdout
    assert out.count("RAISED") == 2
    assert "LOADED" not in out


def test_the_wheel_carries_the_concept_files(tmp_path):
    """Guards the force-include directly, without needing an install."""
    subprocess.run(
        [sys.executable, "-m", "pip", "wheel", "--no-deps", "--quiet",
         "--wheel-dir", str(tmp_path), str(REPO)],
        check=True, capture_output=True,
    )
    wheels = list(tmp_path.glob("lemonake-*.whl"))
    assert wheels, "no wheel was built"
    names = zipfile.ZipFile(wheels[0]).namelist()
    yamls = [n for n in names if n.endswith(".yaml")]
    assert len(yamls) == 28, f"wheel carries {len(yamls)} concept files"
    assert any(n.endswith("concept.schema.json") for n in names)
    assert all(n.startswith("lemonake/") for n in yamls), (
        "concept files must land inside the package, not at the wheel root"
    )
