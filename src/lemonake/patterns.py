"""Trigger pattern compilation and matching.

Regex on diffs is imprecise, and that is acceptable: the gate is a filter, not
a decider. The model sees the actual code afterward and may decline.

A catastrophically backtracking regex in a concept file must never hang the
hook, so matching is bounded twice: the searched text is truncated, and each
match runs under a wall-clock alarm where the platform allows one.
"""

from __future__ import annotations

import os
import re
import signal
import threading
from dataclasses import dataclass
from typing import Any, Iterable

from .concepts import Concept, Library, default_library

# Bounds. A pattern that needs more than this to decide is too loose anyway.
MAX_SEARCH_CHARS = 64_000
MATCH_TIMEOUT_SECONDS = 0.05

EXTENSIONS = {
    "python": {".py", ".pyi"},
    "javascript": {".js", ".jsx", ".mjs", ".cjs"},
    "typescript": {".ts", ".tsx"},
    "go": {".go"},
    "ruby": {".rb"},
    "java": {".java"},
    "php": {".php"},
    "rust": {".rs"},
    "csharp": {".cs"},
    "sql": {".sql"},
    "config": {
        ".env", ".ini", ".cfg", ".toml", ".yaml", ".yml", ".json",
        ".conf", ".properties",
    },
}

CONFIG_FILENAMES = {
    "dockerfile", "docker-compose.yml", "docker-compose.yaml",
    "settings.py", "config.py", ".env", "makefile",
}


class PatternTimeout(Exception):
    """A single regex match exceeded its time budget."""


@dataclass(frozen=True)
class Trigger:
    concept_id: str
    polarity: str | None
    regex: re.Pattern[str]
    languages: frozenset[str]
    scope: str
    source: str

    def applies_to(self, file_path: str) -> bool:
        if "any" in self.languages or not self.languages:
            return True
        name = os.path.basename(file_path).casefold()
        ext = os.path.splitext(name)[1]
        for lang in self.languages:
            if ext in EXTENSIONS.get(lang, ()):
                return True
            if lang == "config" and name in CONFIG_FILENAMES:
                return True
        return False


@dataclass(frozen=True)
class PatternMatch:
    concept_id: str
    polarity: str | None
    file_path: str
    line_no: int | None
    snippet: str
    priority: int


def _debug(msg: str) -> None:
    if os.environ.get("LEMONAKE_DEBUG") == "1":
        print(f"lemonake: {msg}", flush=True)


def _search(regex: re.Pattern[str], text: str) -> re.Match[str] | None:
    """Run one match under a wall-clock alarm where the platform allows it."""
    text = text[:MAX_SEARCH_CHARS]
    can_alarm = (
        hasattr(signal, "setitimer")
        and threading.current_thread() is threading.main_thread()
    )
    if not can_alarm:
        return regex.search(text)

    def _fire(signum, frame):
        raise PatternTimeout

    previous = signal.signal(signal.SIGALRM, _fire)
    signal.setitimer(signal.ITIMER_REAL, MATCH_TIMEOUT_SECONDS)
    try:
        return regex.search(text)
    except PatternTimeout:
        _debug(f"pattern timed out, dropped: {regex.pattern!r}")
        return None
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def compile_triggers(library: Library | None = None) -> list[Trigger]:
    """Compile every trigger once. A bad pattern is dropped, never fatal."""
    library = library or default_library()
    out: list[Trigger] = []
    for concept in library:
        for polarity in concept.polarities():
            for trig in concept.triggers(polarity):
                try:
                    regex = re.compile(trig["pattern"], re.MULTILINE)
                except re.error as exc:
                    _debug(
                        f"{concept.id}: uncompilable pattern dropped "
                        f"({exc}): {trig['pattern']!r}"
                    )
                    continue
                out.append(
                    Trigger(
                        concept_id=concept.id,
                        polarity=polarity,
                        regex=regex,
                        languages=frozenset(trig.get("languages", ["any"])),
                        scope=trig.get("scope", "added_lines"),
                        source=trig["pattern"],
                    )
                )
    return out


_COMPILED: list[Trigger] | None = None


def default_triggers() -> list[Trigger]:
    global _COMPILED
    if _COMPILED is None:
        _COMPILED = compile_triggers()
    return _COMPILED


def match_all(
    *,
    file_path: str,
    added_text: str,
    full_text: str = "",
    triggers: Iterable[Trigger] | None = None,
    library: Library | None = None,
) -> list[PatternMatch]:
    """Every trigger that fires on this file, sorted by lesson priority."""
    library = library or default_library()
    triggers = triggers if triggers is not None else default_triggers()
    results: list[PatternMatch] = []

    for trig in triggers:
        if not trig.applies_to(file_path):
            continue
        if trig.scope == "added_lines":
            haystack = added_text
        elif trig.scope == "full_file":
            haystack = full_text or added_text
        else:
            haystack = file_path
        if not haystack:
            continue

        m = _search(trig.regex, haystack)
        if m is None:
            continue

        concept = library.get(trig.concept_id)
        if concept is None:
            continue
        line_no = haystack.count("\n", 0, m.start()) + 1 if trig.scope != "file_path" else None
        results.append(
            PatternMatch(
                concept_id=trig.concept_id,
                polarity=trig.polarity,
                file_path=file_path,
                line_no=line_no,
                snippet=m.group(0).strip()[:160],
                priority=concept.priority(trig.polarity),
            )
        )

    results.sort(key=lambda r: (r.priority, r.concept_id))
    return results
