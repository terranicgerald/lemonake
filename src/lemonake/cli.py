"""Command surface. `lemonake <subcommand>`, driven by the skill."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from . import state as state_mod
from .state import MODES

MAX_SCAN_BYTES = 500 * 1024

# Imports below the gate path stay inside their functions. The hook pays for
# every import at module scope on every tool call, and only `gate` runs there.


def _project_dir(args) -> Path:
    return Path(getattr(args, "project_dir", None) or os.getcwd())


def _box(*args_, **kwargs):
    from .render import render_box

    return render_box(*args_, **kwargs)


# --- internal: the hook path ------------------------------------------------

def cmd_gate(args) -> int:
    """Read a PostToolUse payload on stdin, print a lesson request or nothing.

    Always exits 0. A hook that fails loudly on a malformed payload would put
    noise in front of the user for a problem they cannot act on.
    """
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0

    from .concepts import default_library
    from .emit import build_lesson_request
    from .evidence import collect_evidence
    from .gate import build_event, should_teach

    project = payload.get("cwd") or os.getcwd()
    session_id = payload.get("session_id", "unknown")
    st = state_mod.load(project, session_id)

    st.tool_call_count += 1
    st.tool_calls_since_lesson += 1

    event = build_event(payload)
    if event.file_path:
        st.note_file(event.file_path)

    for fact in collect_evidence(event):
        st.add_evidence(fact)

    result = should_teach(event, st)

    if not result.teach or result.chosen is None:
        state_mod.save(st, project)
        return 0

    concept = default_library()[result.chosen.concept_id]
    request = build_lesson_request(
        concept,
        result.chosen,
        event.added_text or event.command,
        polarity=result.chosen.polarity,
    )

    # Charged now rather than on render. If the model declines, the budget is
    # still spent, which is the conservative direction: it keeps a stream of
    # borderline matches from each getting a free attempt.
    st.record_lesson(concept.id, concept.type, result.chosen.polarity)
    st.pending = {
        "concept_id": concept.id,
        "polarity": result.chosen.polarity,
        "file": result.chosen.file_path,
        "line": result.chosen.line_no,
        "tool_call": st.tool_call_count,
    }
    state_mod.save(st, project)

    json.dump(
        {
            "hookSpecificOutput": {
                "hookEventName": "PostToolUse",
                "additionalContext": request,
            }
        },
        sys.stdout,
    )
    sys.stdout.write("\n")
    return 0


# --- internal: the render path ---------------------------------------------

def cmd_render(args) -> int:
    from .emit import emit, load_json_file

    data = load_json_file(args.json) if args.json else json.load(sys.stdin)
    project = _project_dir(args)
    box = emit(data, width=args.width, charset=args.charset)
    if box is None:
        return 0  # rejected or declined; silent by design
    print(box)

    st = state_mod.load(project)
    st.last_lesson = data
    st.pending = None
    state_mod.save(st, project)
    return 0


# --- user commands ----------------------------------------------------------

def cmd_status(args) -> int:
    from .concepts import default_library

    project = _project_dir(args)
    st = state_mod.load(project)
    lib = default_library()
    taught = ", ".join(st.taught) if st.taught else "nothing yet"
    paragraphs = [
        f"mode {st.mode}   budget {st.budget_used} of {st.budget}   "
        f"safe {st.safe_used} of {state_mod.SAFE_CAP}   "
        f"theorem {st.theorem_used} of {state_mod.THEOREM_CAP}   "
        f"vision {st.vision_used} of {state_mod.VISION_CAP}",
        f"Taught this session: {taught}",
        f"{len(lib)} concepts loaded. {st.tool_call_count} tool calls seen.",
    ]
    print(_box("Status", "decision", paragraphs, width=args.width,
                     charset=args.charset))
    return 0


def cmd_mode(args) -> int:
    project = _project_dir(args)
    st = state_mod.load(project)
    st.mode = args.mode
    state_mod.save(st, project)
    text = {
        "on": f"Every substantive action now gets a lesson. Budget raised to "
              f"{state_mod.FORCED_BUDGET}.",
        "off": "Silent for the rest of this session.",
        "auto": "Back to gated ambient behaviour.",
    }[args.mode]
    print(_box("Mode", "decision", [text], width=args.width,
                     charset=args.charset))
    return 0


def cmd_reset(args) -> int:
    project = _project_dir(args)
    state_mod.reset(project)
    print(_box("Reset", "decision", ["Session state cleared."],
                     width=args.width, charset=args.charset))
    return 0


def cmd_explain(args) -> int:
    """Emit a lesson request for a named concept, ignoring budget and taught."""
    from .concepts import default_library
    from .emit import build_lesson_request
    from .patterns import PatternMatch

    lib = default_library()
    topic = args.topic.strip().casefold()
    concept = lib.get(topic)
    if concept is None:
        for c in lib:
            if topic in c.name.casefold() or topic in c.id:
                concept = c
                break
    if concept is None:
        names = ", ".join(sorted(c.id for c in lib))
        print(
            _box(
                "Unknown Concept",
                "decision",
                [f"No concept matches {args.topic!r}.", f"Available: {names}"],
                width=args.width,
                charset=args.charset,
            )
        )
        return 1

    polarity = concept.polarities()[0]
    match = PatternMatch(
        concept_id=concept.id,
        polarity=polarity,
        file_path="(requested explicitly)",
        line_no=None,
        snippet="(no trigger; user asked for this concept)",
        priority=concept.priority(polarity),
    )
    print(build_lesson_request(concept, match, "", polarity=polarity))
    return 0


def cmd_why(args) -> int:
    project = _project_dir(args)
    from .concepts import default_library

    st = state_mod.load(project)
    if not st.last_lesson:
        print(_box("Nothing Yet", "decision",
                         ["No lesson has been shown this session."],
                         width=args.width, charset=args.charset))
        return 0
    lib = default_library()
    concept = lib.get(st.last_lesson.get("concept_id", ""))
    if concept is None:
        return 0
    print("<lemonake-request>")
    print(f"Go deeper on the last lesson: {concept.name} ({concept.id}).")
    print("Same rails as before. You may assert freely:")
    for claim in concept.must_be_true:
        print(f"  - {claim}")
    print("You must not say:")
    for claim in concept.do_not_say:
        print(f"  - {claim}")
    print("Previously shown paragraphs:")
    for p in st.last_lesson.get("paragraphs", []):
        print(f"  {p}")
    print("Answer with lemonake render --json <file>, same JSON shape, up to")
    print("12 rendered lines this time. Address the code, not the concept in")
    print("the abstract.")
    print("</lemonake-request>")
    return 0


def cmd_security(args) -> int:
    """Scan this session's changed files against security patterns only.

    Reports every finding, ignoring budget, cooldown and taught. This is the
    command people run by hand.
    """
    from .concepts import default_library
    from .patterns import match_all

    project = _project_dir(args)
    st = state_mod.load(project)
    lib = default_library()

    paths = [Path(p) for p in (args.paths or st.changed_files)]
    scanned = 0
    findings: list[tuple[str, object]] = []
    seen: set[tuple[str, str, int | None]] = set()

    for path in paths:
        try:
            if not path.is_file() or path.stat().st_size > MAX_SCAN_BYTES:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        scanned += 1
        try:
            shown = str(path.resolve().relative_to(Path(project).resolve()))
        except ValueError:
            shown = path.name  # outside the project; the full path would not fit
        for m in match_all(
            file_path=str(path), added_text=text, full_text=text, library=lib
        ):
            concept = lib[m.concept_id]
            if concept.type != "security" or m.polarity != "found":
                continue
            # Several triggers of one concept can match the same line. That is
            # one problem, so report it once.
            key = (shown, m.concept_id, m.line_no)
            if key in seen:
                continue
            seen.add(key)
            findings.append((shown, m))

    if not paths:
        body = ["No files changed this session yet. Pass paths to scan them "
                "directly: lemonake security <path> ..."]
    elif not findings:
        body = [
            f"Scanned {scanned} file(s) against {len(lib.of_type('security'))} "
            "security patterns. No matches.",
            "This means no pattern fired, not that the code is safe. The "
            "patterns cover a fixed list of classes and nothing else.",
        ]
    else:
        noun = "finding" if len(findings) == 1 else "findings"
        body = [f"{len(findings)} {noun} across {scanned} scanned file(s)."]
        # Severity first so the eye sorts on it, then location, then what matched.
        findings.sort(key=lambda f: (lib[f[1].concept_id].severity != "high", f[0]))
        for path, m in findings:
            concept = lib[m.concept_id]
            # One paragraph per finding: the renderer puts a blank line between
            # paragraphs, and a list that breathes that much stops being a list.
            body.append(
                f"{(concept.severity or 'high').upper()}  {concept.name}  "
                f"{path}:{m.line_no}  {m.snippet[:60]}"
            )

    print(_box("Security Scan", "security", body, width=args.width,
                     charset=args.charset))
    return 1 if findings else 0


def build_parser():
    import argparse  # not on the gate path

    p = argparse.ArgumentParser(prog="lemonake", description=__doc__)
    p.add_argument("--width", type=int, default=None)
    p.add_argument("--charset", choices=["unicode", "ascii"], default=None)
    p.add_argument("--project-dir", default=None)
    sub = p.add_subparsers(dest="command")

    sub.add_parser("status").set_defaults(func=cmd_status)
    for mode in MODES:
        sp = sub.add_parser(mode)
        sp.set_defaults(func=cmd_mode, mode=mode)
    sub.add_parser("reset").set_defaults(func=cmd_reset)
    sub.add_parser("why").set_defaults(func=cmd_why)

    ex = sub.add_parser("explain")
    ex.add_argument("topic")
    ex.set_defaults(func=cmd_explain)

    sec = sub.add_parser("security")
    sec.add_argument("paths", nargs="*")
    sec.set_defaults(func=cmd_security)

    sub.add_parser("gate").set_defaults(func=cmd_gate)

    rn = sub.add_parser("render")
    rn.add_argument("--json", default=None)
    rn.set_defaults(func=cmd_render)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not getattr(args, "func", None):
        return cmd_status(args)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
