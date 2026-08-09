"""Session state.

One JSON file per project, keyed on the session id the hook receives. It lives
under the user's state directory, never inside the project. The file records
which files changed this session, and a plugin user's own repository has no
gitignore entry protecting a stray `.lemonake/` directory, so writing there
would eventually commit one project's file list into another project's history.

`LEMONAKE_STATE_DIR` overrides the root, which is what the tests use.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

STATE_FILENAME = "session.json"
_SLUG = re.compile(r"[^a-zA-Z0-9._-]+")

DEFAULT_BUDGET = 6
FORCED_BUDGET = 15
SAFE_CAP = 2
THEOREM_CAP = 2
VISION_CAP = 1
COOLDOWN_TOOL_CALLS = 3
THEOREM_SEPARATION = 15

MODES = ("auto", "on", "off")


@dataclass
class SessionState:
    session_id: str = "unknown"
    started_at: str = ""
    taught: list[str] = field(default_factory=list)
    budget_used: int = 0
    safe_used: int = 0
    theorem_used: int = 0
    vision_used: int = 0
    last_theorem_at: int | None = None
    last_theorem_id: str | None = None
    tool_calls_since_lesson: int = COOLDOWN_TOOL_CALLS
    tool_call_count: int = 0
    evidence: list[str] = field(default_factory=list)
    changed_files: list[str] = field(default_factory=list)
    mode: str = "auto"
    pending: dict | None = None
    last_lesson: dict | None = None

    @property
    def budget(self) -> int:
        return FORCED_BUDGET if self.mode == "on" else DEFAULT_BUDGET

    @property
    def budget_remaining(self) -> int:
        return max(0, self.budget - self.budget_used)

    def record_lesson(self, concept_id: str, type_: str, polarity: str | None) -> None:
        """Charge a lesson against the right counter.

        security/found is exempt from the budget entirely; security/safe draws
        from the decision budget and its own separate cap.
        """
        if concept_id not in self.taught:
            self.taught.append(concept_id)
        self.tool_calls_since_lesson = 0

        if type_ == "security":
            if polarity == "safe":
                self.safe_used += 1
                self.budget_used += 1
        elif type_ == "decision":
            self.budget_used += 1
        elif type_ == "theorem":
            self.theorem_used += 1
            self.last_theorem_at = self.tool_call_count
            self.last_theorem_id = concept_id
        elif type_ == "vision":
            self.vision_used += 1

    def add_evidence(self, fact: str) -> None:
        if fact not in self.evidence:
            self.evidence.append(fact)

    def note_file(self, path: str) -> None:
        if path and path not in self.changed_files:
            self.changed_files.append(path)


def state_dir(project_dir: Path | str | None = None) -> Path:
    """The directory holding every project's state file.

    Takes `project_dir` so callers do not have to care where state lives, but
    ignores it: nothing is written inside the project.
    """
    override = os.environ.get("LEMONAKE_STATE_DIR")
    if override:
        return Path(override)
    xdg = os.environ.get("XDG_STATE_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "state"
    return base / "lemonake"


def project_key(project_dir: Path | str | None = None) -> str:
    """A filename identifying one project.

    The readable half is for a human listing the directory; the hash is what
    actually keeps two projects apart, since basenames collide constantly.
    """
    base = Path(project_dir or os.environ.get("LEMONAKE_PROJECT_DIR") or Path.cwd())
    try:
        resolved = base.resolve()
    except OSError:
        resolved = base
    digest = hashlib.sha256(str(resolved).encode("utf-8")).hexdigest()[:12]
    name = _SLUG.sub("-", resolved.name).strip("-") or "project"
    return f"{name[:40]}-{digest}.json"


def state_path(project_dir: Path | str | None = None) -> Path:
    return state_dir(project_dir) / project_key(project_dir)


def load(
    project_dir: Path | str | None = None, session_id: str | None = None
) -> SessionState:
    """Load state, starting fresh when the session id has changed."""
    path = state_path(project_dir)
    now = datetime.now(timezone.utc).isoformat()
    if not path.exists():
        return SessionState(
            session_id=session_id or "unknown", started_at=now
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        # A corrupt state file must not break the hook; start over silently.
        return SessionState(session_id=session_id or "unknown", started_at=now)

    known = {f for f in SessionState.__dataclass_fields__}
    state = SessionState(**{k: v for k, v in data.items() if k in known})

    if session_id and state.session_id != session_id:
        return SessionState(session_id=session_id, started_at=now)
    return state


def save(state: SessionState, project_dir: Path | str | None = None) -> Path:
    """Write atomically so a killed hook cannot leave a half-written file."""
    import tempfile  # not on the read path the hook takes first

    path = state_path(project_dir)
    directory = path.parent
    directory.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".session-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(asdict(state), fh, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def reset(project_dir: Path | str | None = None, session_id: str | None = None) -> SessionState:
    fresh = SessionState(
        session_id=session_id or "unknown",
        started_at=datetime.now(timezone.utc).isoformat(),
    )
    save(fresh, project_dir)
    return fresh
