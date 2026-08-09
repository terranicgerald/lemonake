#!/usr/bin/env python3
"""PostToolUse hook. Phase 1 of the runtime flow: no LLM, pure Python.

Everything here is deterministic. The only output is a lesson *request* that
Claude Code injects into the agent's context; the lesson itself is written by
the model afterward and rendered by `lemonake render --json`.

This process runs after every matching tool call, so it must be cheap and it
must never fail loudly. Any exception exits 0 with no output: a broken hook
that blocks the agent is far worse than a missed lesson.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Run from a checkout without installing the package.
_SRC = Path(__file__).resolve().parent.parent / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

# The npx installer creates a private venv (system Python is often
# externally-managed and refuses a bare `pip install`) but hooks.json invokes
# the plain `python3` on PATH, which knows nothing about that venv. Borrow its
# site-packages directly: same interpreter version that built the venv, so the
# ABI matches.
_VENV_SITE = Path.home() / ".local" / "share" / "lemonake" / "venv" / "lib"
if _VENV_SITE.is_dir():
    _tag = f"python{sys.version_info.major}.{sys.version_info.minor}"
    _site_packages = _VENV_SITE / _tag / "site-packages"
    if _site_packages.is_dir() and str(_site_packages) not in sys.path:
        sys.path.append(str(_site_packages))


def main() -> int:
    if os.environ.get("LEMONAKE_DISABLE") == "1":
        return 0
    try:
        from lemonake.cli import cmd_gate  # imported lazily; see docstring

        return cmd_gate(None)
    except Exception as exc:  # noqa: BLE001 - deliberate catch-all
        if os.environ.get("LEMONAKE_DEBUG") == "1":
            print(f"lemonake: hook error {exc!r}", file=sys.stderr, flush=True)
        return 0


if __name__ == "__main__":
    sys.exit(main())
