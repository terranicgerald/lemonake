"""The gate, including the silence test.

Precision over recall. A missed lesson is invisible; a wrong one is permanent,
because a user who sees two bad boxes stops reading all of them. The fixtures
under fixtures/diffs are the standing evidence for that: ordinary edits must
produce nothing at all.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from lemonake.concepts import load_library
from lemonake.gate import ToolEvent, build_event, should_teach
from lemonake.patterns import compile_triggers, match_all
from lemonake.state import COOLDOWN_TOOL_CALLS, SAFE_CAP, SessionState

LIBRARY = load_library()
TRIGGERS = compile_triggers(LIBRARY)
FIXTURES = Path(__file__).parent / "fixtures" / "diffs"

ORDINARY = sorted(FIXTURES.glob("ordinary_*"))
FIRING = sorted(FIXTURES.glob("firing_*"))

# What each firing fixture is expected to match. A fixture that starts matching
# something else has either found a new bug or lost precision somewhere.
EXPECTED = {
    "firing_sql_injection.py": ("sql-injection", "found"),
    "firing_safe_parameterized.py": ("sql-injection", "safe"),
    "firing_hardcoded_secret.py": ("hardcoded-secret", "found"),
    "firing_missing_authorization.py": ("missing-authorization", "found"),
    "firing_mutable_default.py": ("mutable-default-argument", None),
    "firing_n_plus_one.py": ("n-plus-one-query", None),
    "firing_js_sql_injection.js": ("sql-injection", "found"),
    "firing_js_permissive_cors.js": ("permissive-cors", "found"),
    "firing_ts_predictable_token.ts": ("predictable-token", "found"),
}


def _ready_state(**kw) -> SessionState:
    """A state that is not blocking on cooldown, so caps are what is tested."""
    st = SessionState(tool_calls_since_lesson=COOLDOWN_TOOL_CALLS, tool_call_count=50)
    for k, v in kw.items():
        setattr(st, k, v)
    return st


def _event(path: Path) -> ToolEvent:
    text = path.read_text(encoding="utf-8")
    return ToolEvent(tool_name="Edit", file_path=str(path), added_text=text)


# --- the silence test -------------------------------------------------------

@pytest.mark.parametrize("path", ORDINARY, ids=lambda p: p.name)
def test_ordinary_edits_teach_nothing(path):
    result = should_teach(_event(path), _ready_state(), LIBRARY, TRIGGERS)
    assert not result.teach, f"{path.name} fired {result.concept_id}"


@pytest.mark.parametrize("path", FIRING, ids=lambda p: p.name)
def test_firing_fixtures_fire_on_the_right_concept(path):
    result = should_teach(_event(path), _ready_state(), LIBRARY, TRIGGERS)
    assert result.teach, f"{path.name} produced nothing ({result.reason})"
    expected_id, expected_polarity = EXPECTED[path.name]
    assert result.chosen.concept_id == expected_id
    assert result.chosen.polarity == expected_polarity


# --- scope ------------------------------------------------------------------

def test_read_tool_is_out_of_scope():
    ev = ToolEvent(tool_name="Read", file_path="a.py", added_text="x = 1")
    assert should_teach(ev, _ready_state(), LIBRARY, TRIGGERS).reason == "tool_out_of_scope"


def test_ordinary_bash_is_out_of_scope():
    ev = ToolEvent(tool_name="Bash", command="ls -la && git status")
    assert should_teach(ev, _ready_state(), LIBRARY, TRIGGERS).reason == "bash_out_of_scope"


def test_install_bash_is_in_scope():
    ev = ToolEvent(tool_name="Bash", command="pip install celery")
    # In scope means it reaches pattern matching, not that it must teach.
    assert should_teach(ev, _ready_state(), LIBRARY, TRIGGERS).reason != "bash_out_of_scope"


@pytest.mark.parametrize(
    "path",
    ["node_modules/pkg/index.js", "dist/bundle.js", ".venv/lib/x.py",
     "package-lock.json", "app.min.js", "poetry.lock"],
)
def test_generated_and_vendored_files_are_skipped(path):
    ev = ToolEvent(
        tool_name="Write",
        file_path=path,
        added_text='cur.execute(f"SELECT * FROM t WHERE id = {x}")',
    )
    assert should_teach(ev, _ready_state(), LIBRARY, TRIGGERS).reason == "file_out_of_scope"


@pytest.mark.parametrize(
    "added",
    ["", "\n\n   \n", "# just a comment\n# another one",
     "import os\nfrom pathlib import Path", "}\n)\n"],
)
def test_non_substantive_edits_are_skipped(added):
    ev = ToolEvent(tool_name="Edit", file_path="a.py", added_text=added)
    result = should_teach(ev, _ready_state(), LIBRARY, TRIGGERS)
    assert result.reason == "no_substantive_change"


# --- budget, cooldown, caps -------------------------------------------------

VULNERABLE = 'cur.execute(f"SELECT * FROM posts WHERE id = {pid}")'
SAFE_SQL = 'cur.execute("SELECT * FROM posts WHERE id = %s", (pid,))'


def _sql_event(text=VULNERABLE) -> ToolEvent:
    return ToolEvent(tool_name="Edit", file_path="app.py", added_text=text)


def test_security_finding_bypasses_cooldown_and_budget():
    st = _ready_state(tool_calls_since_lesson=0, budget_used=99)
    result = should_teach(_sql_event(), st, LIBRARY, TRIGGERS)
    assert result.teach and result.chosen.polarity == "found"


def test_safe_lesson_respects_cooldown():
    st = _ready_state(tool_calls_since_lesson=0)
    result = should_teach(_sql_event(SAFE_SQL), st, LIBRARY, TRIGGERS)
    assert not result.teach and result.reason == "cooldown"


def test_safe_lesson_respects_its_own_cap():
    st = _ready_state(safe_used=SAFE_CAP)
    result = should_teach(_sql_event(SAFE_SQL), st, LIBRARY, TRIGGERS)
    assert not result.teach and result.reason == "safe_cap_reached"


def test_safe_lesson_respects_the_decision_budget():
    st = _ready_state(budget_used=99)
    result = should_teach(_sql_event(SAFE_SQL), st, LIBRARY, TRIGGERS)
    assert not result.teach and result.reason == "budget_exhausted"


def test_decision_respects_budget():
    ev = ToolEvent(
        tool_name="Edit", file_path="a.py", added_text="def f(items=[]):\n    return items"
    )
    st = _ready_state(budget_used=99)
    assert should_teach(ev, st, LIBRARY, TRIGGERS).reason == "budget_exhausted"


def test_already_taught_concept_does_not_repeat():
    st = _ready_state(taught=["sql-injection"])
    assert should_teach(_sql_event(), st, LIBRARY, TRIGGERS).reason == "already_taught"


def test_mode_off_silences_everything_including_findings():
    st = _ready_state(mode="off")
    assert should_teach(_sql_event(), st, LIBRARY, TRIGGERS).reason == "mode_off"


def test_mode_on_overrides_budget_and_cooldown():
    st = _ready_state(mode="on", budget_used=99, tool_calls_since_lesson=0)
    ev = ToolEvent(
        tool_name="Edit", file_path="a.py", added_text="def f(items=[]):\n    return items"
    )
    assert should_teach(ev, st, LIBRARY, TRIGGERS).teach


# --- suppression ------------------------------------------------------------

def test_a_finding_suppresses_safe_matches_in_the_same_event():
    """Never explain a protection and report a hole in the same breath."""
    both = VULNERABLE + "\n" + SAFE_SQL
    matches = match_all(file_path="app.py", added_text=both, triggers=TRIGGERS, library=LIBRARY)
    assert {m.polarity for m in matches} == {"found", "safe"}

    result = should_teach(_sql_event(both), _ready_state(), LIBRARY, TRIGGERS)
    assert result.teach
    assert result.chosen.polarity == "found"
    assert all(m.polarity != "safe" for m in result.matches)


# --- payload normalisation --------------------------------------------------

def test_build_event_reads_added_text_per_tool():
    cases = [
        ({"tool_name": "Write", "tool_input": {"file_path": "a.py", "content": "X"}}, "X"),
        ({"tool_name": "Edit", "tool_input": {"file_path": "a.py", "new_string": "X"}}, "X"),
        (
            {"tool_name": "MultiEdit",
             "tool_input": {"file_path": "a.py",
                            "edits": [{"new_string": "X"}, {"new_string": "Y"}]}},
            "X\nY",
        ),
        (
            {"tool_name": "NotebookEdit",
             "tool_input": {"notebook_path": "a.ipynb", "new_source": "X"}},
            "X",
        ),
    ]
    for payload, expected in cases:
        assert build_event(payload).added_text == expected


def test_build_event_ignores_removed_code():
    """A lesson about deleted code teaches about something no longer there."""
    payload = {
        "tool_name": "Edit",
        "tool_input": {
            "file_path": "a.py",
            "old_string": VULNERABLE,
            "new_string": SAFE_SQL,
        },
    }
    event = build_event(payload)
    assert VULNERABLE not in event.added_text


# --- JavaScript and TypeScript near-misses ----------------------------------

# Every one of these was written by a pattern that had just been widened for
# JS/TS coverage, and every one of them fired before it was tightened. They are
# the standing evidence that the JS triggers earn their recall honestly.
JS_MUST_STAY_SILENT = [
    ("tagged_template.ts", "const rows = await sql`SELECT * FROM users WHERE id = ${id}`;"),
    ("log_line.js", "logger.info(`SELECT finished in ${ms}ms`);"),
    ("prose.js", "const help = `Select a row FROM the list ${name}`;"),
    ("shuffle.js", "const secretSanta = pairs.sort(() => Math.random() - 0.5);"),
    ("design_tokens.ts", "const tokenScale = { sm: 4 };\nconst jitter = Math.random();"),
    ("copy.tsx", "const label = `Update ${n} rows`;"),
]

JS_MUST_FIRE = [
    ("assigned_query.js", "const q = `SELECT * FROM users WHERE email = '${email}'`;", "sql-injection"),
    ("update_query.js", "const s = `UPDATE posts SET title = '${t}' WHERE id = 1`;", "sql-injection"),
    ("insert_query.ts", "const s = `INSERT INTO logs (msg) VALUES ('${msg}')`;", "sql-injection"),
    ("token_fn.ts", "export function newResetToken() {\n  return Math.random().toString(36);\n}", "predictable-token"),
    ("session_id.js", 'let sessionId = "s-" + Math.random().toString(36);', "predictable-token"),
]


@pytest.mark.parametrize(
    "name,code", JS_MUST_STAY_SILENT, ids=[c[0] for c in JS_MUST_STAY_SILENT]
)
def test_ordinary_javascript_stays_silent(name, code):
    matches = match_all(file_path=name, added_text=code, full_text=code, library=LIBRARY)
    assert not matches, f"{name} fired: {[m.concept_id for m in matches]}"


@pytest.mark.parametrize(
    "name,code,concept", JS_MUST_FIRE, ids=[c[0] for c in JS_MUST_FIRE]
)
def test_vulnerable_javascript_fires(name, code, concept):
    matches = match_all(file_path=name, added_text=code, full_text=code, library=LIBRARY)
    assert concept in {m.concept_id for m in matches}, f"{name} produced nothing"
