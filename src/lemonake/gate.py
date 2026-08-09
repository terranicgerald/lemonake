"""The deterministic filter. No LLM, budget under 50ms.

Precision over recall. A missed lesson is invisible; a wrong lesson is
embarrassing and permanent, because the user stops reading all boxes after two
bad ones. When a check is ambiguous, drop.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .concepts import Library, default_library
from .patterns import PatternMatch, Trigger, match_all
from .state import (
    COOLDOWN_TOOL_CALLS,
    SAFE_CAP,
    THEOREM_CAP,
    THEOREM_SEPARATION,
    VISION_CAP,
    SessionState,
)

EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit", "Update"}
MAX_FILE_BYTES = 500 * 1024

# Bash is in scope only for installs and migrations, where the command itself
# is the structural event worth teaching about.
BASH_IN_SCOPE = re.compile(
    r"\b("
    r"pip\s+install|poetry\s+add|uv\s+(add|pip\s+install)|"
    r"npm\s+(i|install|add)|yarn\s+add|pnpm\s+add|"
    r"go\s+get|cargo\s+add|gem\s+install|composer\s+require|"
    r"alembic\s+(revision|upgrade)|"
    r"(python\s+)?manage\.py\s+(makemigrations|migrate)|"
    r"prisma\s+migrate|knex\s+migrate|"
    r"rails\s+(g|generate)\s+migration|"
    r"(npx\s+)?sequelize(-cli)?\s+db:migrate"
    r")\b",
    re.IGNORECASE,
)

SKIP_DIR_PARTS = {
    "node_modules", ".venv", "venv", "dist", "build", "vendor",
    "__pycache__", ".git", "site-packages", "target", ".next",
    "coverage", ".tox",
}

SKIP_FILENAMES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock",
    "uv.lock", "Cargo.lock", "Gemfile.lock", "composer.lock",
    "go.sum", "requirements.txt.lock",
}

SKIP_SUFFIXES = (".min.js", ".min.css", ".map", ".lock", ".snap")

COMMENT_PREFIXES = ("#", "//", "/*", "*", "*/", "--", '"""', "'''")
IMPORT_PREFIXES = ("import ", "from ", "require(", "const {", "use ", "using ")


@dataclass
class ToolEvent:
    """One tool call, normalised out of the hook payload."""

    tool_name: str
    file_path: str = ""
    added_text: str = ""
    full_text: str = ""
    command: str = ""
    session_id: str = "unknown"
    cwd: str = ""

    @property
    def is_bash(self) -> bool:
        return self.tool_name == "Bash"


@dataclass
class GateResult:
    teach: bool
    reason: str
    matches: list[PatternMatch] = field(default_factory=list)
    chosen: PatternMatch | None = None

    @property
    def concept_id(self) -> str | None:
        return self.chosen.concept_id if self.chosen else None


def _debug(reason: str, event: ToolEvent) -> None:
    if os.environ.get("LEMONAKE_DEBUG") == "1":
        target = event.file_path or event.command[:60] or event.tool_name
        print(f"lemonake: drop [{reason}] {target}", flush=True)


def _drop(reason: str, event: ToolEvent, matches: list[PatternMatch] | None = None) -> GateResult:
    _debug(reason, event)
    return GateResult(teach=False, reason=reason, matches=matches or [])


def build_event(payload: dict[str, Any]) -> ToolEvent:
    """Normalise a PostToolUse payload into a ToolEvent.

    Each edit tool describes its change differently; only the added text is
    interesting, since a pattern matching on deleted code would teach about
    something no longer present.
    """
    tool = payload.get("tool_name", "")
    ti = payload.get("tool_input") or {}
    event = ToolEvent(
        tool_name=tool,
        session_id=payload.get("session_id", "unknown"),
        cwd=payload.get("cwd", ""),
    )

    if tool == "Bash":
        event.command = ti.get("command", "") or ""
        return event

    event.file_path = ti.get("file_path", "") or ti.get("notebook_path", "") or ""

    if tool == "Write":
        event.added_text = ti.get("content", "") or ""
    elif tool == "NotebookEdit":
        event.added_text = ti.get("new_source", "") or ""
    elif tool == "MultiEdit":
        event.added_text = "\n".join(
            e.get("new_string", "") or "" for e in (ti.get("edits") or [])
        )
    else:  # Edit / Update
        event.added_text = ti.get("new_string", "") or ""

    if event.file_path:
        try:
            p = Path(event.file_path)
            if p.is_file() and p.stat().st_size <= MAX_FILE_BYTES:
                event.full_text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
    return event


def _is_substantive(added: str) -> bool:
    """True when at least one added line is real code.

    Whitespace, comments and import shuffling are the bulk of agent edits and
    none of them change what the program does.
    """
    for raw in added.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith(COMMENT_PREFIXES):
            continue
        if line.startswith(IMPORT_PREFIXES):
            continue
        if len(line) < 3:
            continue
        return True
    return False


def _file_in_scope(path: str) -> bool:
    if not path:
        return False
    p = Path(path)
    if SKIP_DIR_PARTS & set(p.parts):
        return False
    if p.name in SKIP_FILENAMES:
        return False
    if p.name.endswith(SKIP_SUFFIXES):
        return False
    try:
        if p.is_file() and p.stat().st_size > MAX_FILE_BYTES:
            return False
    except OSError:
        pass
    return True


def _cap_blocks(match: PatternMatch, library: Library, state: SessionState) -> str | None:
    """Per-type caps. Returns a drop reason, or None when the match may fire."""
    concept = library[match.concept_id]

    if concept.type == "security" and match.polarity == "found":
        return None  # exempt from budget and cooldown

    if concept.type == "security" and match.polarity == "safe":
        if state.safe_used >= SAFE_CAP:
            return "safe_cap_reached"
        if state.budget_remaining <= 0:
            return "budget_exhausted"
        return None

    if concept.type == "decision":
        return "budget_exhausted" if state.budget_remaining <= 0 else None

    if concept.type == "theorem":
        if state.theorem_used >= THEOREM_CAP:
            return "theorem_cap_reached"
        if state.last_theorem_id == match.concept_id:
            return "theorem_repeat"
        if (
            state.last_theorem_at is not None
            and state.tool_call_count - state.last_theorem_at < THEOREM_SEPARATION
        ):
            # Drop without consuming the slot; it stays open for a later moment.
            return "theorem_too_soon"
        return None

    if concept.type == "vision":
        if state.vision_used >= VISION_CAP:
            return "vision_cap_reached"
        required = concept.raw.get("requires_evidence", 1)
        allowed = set(concept.raw.get("evidence", []))
        if len(allowed & set(state.evidence)) < required:
            return "insufficient_evidence"
        return None

    return None


def should_teach(
    event: ToolEvent,
    state: SessionState,
    library: Library | None = None,
    triggers: list[Trigger] | None = None,
) -> GateResult:
    """Cheapest checks first, short-circuiting on the first failure."""
    library = library or default_library()

    if state.mode == "off":
        return _drop("mode_off", event)

    # 1. Tool in scope.
    if event.is_bash:
        if not BASH_IN_SCOPE.search(event.command):
            return _drop("bash_out_of_scope", event)
    elif event.tool_name not in EDIT_TOOLS:
        return _drop("tool_out_of_scope", event)

    # 2. Real change.
    if not event.is_bash and not _is_substantive(event.added_text):
        return _drop("no_substantive_change", event)

    # 3. File in scope.
    if not event.is_bash and not _file_in_scope(event.file_path):
        return _drop("file_out_of_scope", event)

    # 4. Pattern match.
    matches = match_all(
        file_path=event.file_path or "command.sh",
        added_text=event.added_text or event.command,
        full_text=event.full_text,
        triggers=triggers,
        library=library,
    )
    if not matches:
        return _drop("no_pattern_match", event)

    # Never explain a protection and report a hole in the same breath.
    has_finding = any(m.polarity == "found" for m in matches)
    if has_finding:
        dropped = [m for m in matches if m.polarity == "safe"]
        if dropped and os.environ.get("LEMONAKE_DEBUG") == "1":
            for m in dropped:
                print(
                    f"lemonake: drop [suppressed_by_finding] {m.concept_id}",
                    flush=True,
                )
        matches = [m for m in matches if m.polarity != "safe"]

    forced = state.mode == "on"
    last_reason = "no_pattern_match"

    for match in matches:
        concept = library[match.concept_id]

        # 5. Not already taught.
        if match.concept_id in state.taught:
            last_reason = "already_taught"
            _debug(f"already_taught:{match.concept_id}", event)
            continue

        is_finding = concept.type == "security" and match.polarity == "found"

        # 6. Cooldown. Only security/found bypasses it.
        if not is_finding and not forced:
            if state.tool_calls_since_lesson < COOLDOWN_TOOL_CALLS:
                last_reason = "cooldown"
                _debug(f"cooldown:{match.concept_id}", event)
                continue

        # 7. Budget and per-type caps.
        blocked = _cap_blocks(match, library, state)
        if blocked and not (forced and blocked == "budget_exhausted"):
            last_reason = blocked
            _debug(f"{blocked}:{match.concept_id}", event)
            continue

        return GateResult(teach=True, reason="match", matches=matches, chosen=match)

    return GateResult(teach=False, reason=last_reason, matches=matches)
