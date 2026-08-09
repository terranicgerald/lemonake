"""The command surface, including the security scan.

`lemonake security` is the command people run by hand, so it gets the most
attention here: it must find what is planted, report each problem once, and
never claim the code is safe.
"""

from __future__ import annotations

import json

import pytest

from lemonake import state as state_mod
from lemonake.cli import main
from lemonake.render import display_width

VULNERABLE = '''\
import hashlib, random
from flask import Flask
app = Flask(__name__)
app.config["DEBUG"] = True
STRIPE_KEY = "sk-live-4eC39HqLyjWDarjtT1zdp7dc"


def hash_password(p):
    return hashlib.md5(p.encode()).hexdigest()


def make_token():
    return str(random.randint(100000, 999999))


def search(q):
    cur.execute(f"SELECT * FROM posts WHERE title LIKE '%{q}%'")
'''

CLEAN = '''\
def slugify(title):
    cleaned = re.sub(r"[^\\w\\s-]", "", title.lower())
    return re.sub(r"[\\s_-]+", "-", cleaned).strip("-")
'''

PLANTED = [
    "Hardcoded Secret",
    "SQL Injection",
    "Password Storage",
    "Token Randomness",
    "Debug Mode",
]


@pytest.fixture()
def project(tmp_path):
    (tmp_path / "api.py").write_text(VULNERABLE, encoding="utf-8")
    (tmp_path / "util.py").write_text(CLEAN, encoding="utf-8")
    return tmp_path


def run(capsys, *argv) -> tuple[int, str]:
    code = main(list(argv))
    return code, capsys.readouterr().out


def test_security_finds_every_planted_problem(project, capsys):
    code, out = run(
        capsys, "--project-dir", str(project), "--width", "100", "--charset", "ascii",
        "security", str(project / "api.py"),
    )
    assert code == 1  # findings exist
    for name in PLANTED:
        assert name in out, f"{name} was not reported"


def test_security_reports_each_problem_once(project, capsys):
    """Several triggers of one concept can match a line. That is one problem."""
    _, out = run(
        capsys, "--project-dir", str(project), "--width", "100", "--charset", "ascii",
        "security", str(project / "api.py"),
    )
    assert out.count("Hardcoded Secret") == 1
    assert f"{len(PLANTED)} findings" in out


def test_security_never_claims_the_code_is_safe(project, capsys):
    code, out = run(
        capsys, "--project-dir", str(project), "--width", "100", "--charset", "ascii",
        "security", str(project / "util.py"),
    )
    assert code == 0
    assert "No matches" in out
    assert "not that the code is safe" in out


def test_security_output_keeps_the_box_invariant(project, capsys):
    _, out = run(
        capsys, "--project-dir", str(project), "--width", "80", "--charset", "unicode",
        "security", str(project / "api.py"),
    )
    lines = [ln for ln in out.split("\n") if ln]
    widths = {display_width(ln) for ln in lines}
    assert len(widths) == 1, f"box lines disagree on width: {widths}"


def test_security_uses_paths_relative_to_the_project(project, capsys):
    _, out = run(
        capsys, "--project-dir", str(project), "--width", "100", "--charset", "ascii",
        "security", str(project / "api.py"),
    )
    assert "api.py:" in out
    assert str(project) not in out  # the absolute path would not fit


# --- render -----------------------------------------------------------------

GOOD_LESSON = {
    "concept_id": "mutable-default-argument",
    "title": "Mutable Default Argument",
    "kind": "decision",
    "paragraphs": [
        "The empty list in tag(n, tags=[]) is built once, when Python defines "
        "the function, so every call that omits tags appends to the same list."
    ],
    "grounding": ["b.py:1", "tags=[]"],
}


def test_render_writes_a_box_and_records_the_lesson(tmp_path, project, capsys):
    path = tmp_path / "lesson.json"
    path.write_text(json.dumps(GOOD_LESSON), encoding="utf-8")
    code, out = run(
        capsys, "--project-dir", str(project), "--width", "80", "--charset", "ascii",
        "render", "--json", str(path),
    )
    assert code == 0
    assert "Mutable Default Argument" in out
    assert state_mod.load(project).last_lesson["concept_id"] == GOOD_LESSON["concept_id"]


def test_render_of_a_decline_prints_nothing(tmp_path, project, capsys):
    path = tmp_path / "decline.json"
    path.write_text(json.dumps({"decline": True, "reason": "in a docstring"}), "utf-8")
    code, out = run(capsys, "--project-dir", str(project), "render", "--json", str(path))
    assert code == 0
    assert out.strip() == ""


def test_render_of_a_rejected_lesson_prints_nothing(tmp_path, project, capsys):
    bad = dict(GOOD_LESSON, concept_id="no-such-concept")
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(bad), encoding="utf-8")
    code, out = run(capsys, "--project-dir", str(project), "render", "--json", str(path))
    assert code == 0
    assert out.strip() == ""


# --- modes and state --------------------------------------------------------

@pytest.mark.parametrize("mode", ["on", "off", "auto"])
def test_mode_commands_persist(project, capsys, mode):
    run(capsys, "--project-dir", str(project), "--width", "80", "--charset", "ascii", mode)
    assert state_mod.load(project).mode == mode


def test_on_raises_the_budget(project, capsys):
    run(capsys, "--project-dir", str(project), "--width", "80", "--charset", "ascii", "on")
    assert state_mod.load(project).budget == state_mod.FORCED_BUDGET


def test_reset_clears_taught_concepts(project, capsys):
    st = state_mod.load(project)
    st.taught = ["sql-injection"]
    st.budget_used = 4
    state_mod.save(st, project)

    run(capsys, "--project-dir", str(project), "--width", "80", "--charset", "ascii", "reset")
    fresh = state_mod.load(project)
    assert fresh.taught == [] and fresh.budget_used == 0


def test_status_reports_the_library_size(project, capsys):
    _, out = run(
        capsys, "--project-dir", str(project), "--width", "80", "--charset", "ascii", "status"
    )
    assert "concepts loaded" in out


# --- explain ----------------------------------------------------------------

def test_explain_emits_a_request_not_a_box(project, capsys):
    code, out = run(capsys, "--project-dir", str(project), "explain", "sql-injection")
    assert code == 0
    assert "<lemonake-request>" in out
    assert "┌" not in out


def test_explain_an_unknown_topic_fails_with_a_list(project, capsys):
    code, out = run(
        capsys, "--project-dir", str(project), "--width", "100", "--charset", "ascii",
        "explain", "quantum-teleportation",
    )
    assert code == 1
    assert "sql-injection" in out
