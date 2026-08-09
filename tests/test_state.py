"""Where state lives, and what must never appear in the user's project."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from lemonake import state as state_mod

HOOKS = Path(__file__).resolve().parent.parent / "hooks" / "post_tool_use.py"


def test_state_is_written_outside_the_project(tmp_path, isolated_state_dir):
    st = state_mod.load(tmp_path)
    path = state_mod.save(st, tmp_path)

    assert isolated_state_dir in path.parents
    assert tmp_path not in path.parents
    assert list(tmp_path.iterdir()) == []


def test_two_projects_do_not_share_state(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()

    st = state_mod.load(a)
    st.taught = ["sql-injection"]
    state_mod.save(st, a)

    assert state_mod.load(b).taught == []
    assert state_mod.load(a).taught == ["sql-injection"]


def test_two_projects_with_the_same_basename_stay_apart(tmp_path):
    """Basenames collide constantly; the hash is what keeps them apart."""
    a = tmp_path / "one" / "api"
    b = tmp_path / "two" / "api"
    a.mkdir(parents=True)
    b.mkdir(parents=True)

    assert state_mod.project_key(a) != state_mod.project_key(b)
    assert state_mod.project_key(a).startswith("api-")


def test_a_changed_session_id_starts_fresh(tmp_path):
    st = state_mod.load(tmp_path, "session-one")
    st.budget_used = 4
    state_mod.save(st, tmp_path)

    assert state_mod.load(tmp_path, "session-one").budget_used == 4
    assert state_mod.load(tmp_path, "session-two").budget_used == 0


@pytest.mark.parametrize("fixture", ["firing_sql_injection.py", "ordinary_helpers.py"])
def test_the_hook_writes_nothing_into_the_project(tmp_path, isolated_state_dir, fixture):
    """The whole reason state moved: a plugin user's repo has no gitignore for us."""
    source = Path(__file__).resolve().parent / "fixtures" / "diffs" / fixture
    target = tmp_path / "edited.py"
    target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    before = {p.name for p in tmp_path.iterdir()}

    payload = {
        "session_id": "s1",
        "cwd": str(tmp_path),
        "tool_name": "Write",
        "tool_input": {"file_path": str(target), "content": target.read_text()},
    }
    subprocess.run(
        [sys.executable, str(HOOKS)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
        env={
            "PATH": "/usr/bin:/bin",
            "PYTHONPATH": str(Path(__file__).resolve().parent.parent / "src"),
            "LEMONAKE_STATE_DIR": str(isolated_state_dir),
            "HOME": str(isolated_state_dir / "home"),
        },
    )

    assert {p.name for p in tmp_path.iterdir()} == before
    assert not (tmp_path / ".lemonake").exists()
