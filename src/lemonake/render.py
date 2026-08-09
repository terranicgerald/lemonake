"""The box renderer.

Every user-visible output from lemonake goes through this module, and nothing
else in the codebase may write a box character. The invariant the whole design
rests on: every line of a rendered box measures exactly the same number of
display columns. If that holds, the box cannot break.
"""

from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass

from .width import display_width, pad_to_width, truncate_to_width, wrap_to_width

MAX_WIDTH = 72
MIN_WIDTH = 40
FALLBACK_TERMINAL_WIDTH = 80


@dataclass(frozen=True)
class Charset:
    name: str
    top_left: str
    horizontal: str
    top_right: str
    wall: str
    bottom_left: str
    bottom_right: str
    separator: str
    ellipsis: str


UNICODE = Charset("unicode", "┌", "─", "┐", "│", "└", "┘", "·", "…")
ASCII = Charset("ascii", "+", "-", "+", "|", "+", "+", "-", "...")

CHARSETS = {"unicode": UNICODE, "ascii": ASCII}


def resolve_width(width: int | None = None) -> int:
    """Resolve the box width, then clamp it.

    A box stretched across a 200-column terminal is unreadable and a box wider
    than the terminal wraps and looks broken, so the detected width is only a
    starting point. Never hardcode.
    """
    if width is not None:
        detected = width
    elif os.environ.get("LEMONAKE_WIDTH"):
        try:
            detected = int(os.environ["LEMONAKE_WIDTH"])
        except ValueError:
            detected = FALLBACK_TERMINAL_WIDTH
    else:
        try:
            detected = shutil.get_terminal_size(
                (FALLBACK_TERMINAL_WIDTH, 24)
            ).columns
        except OSError:
            detected = FALLBACK_TERMINAL_WIDTH
    return max(MIN_WIDTH, min(detected - 2, MAX_WIDTH))


def resolve_charset(charset: str | None = None) -> Charset:
    """Resolve the charset. Anything uncertain falls back to ASCII."""
    if charset is not None:
        try:
            return CHARSETS[charset]
        except KeyError:
            raise ValueError(f"unknown charset {charset!r}") from None
    if os.environ.get("LEMONAKE_ASCII") == "1":
        return ASCII
    if os.environ.get("NO_COLOR") is not None:
        return ASCII
    try:
        if not sys.stdout.isatty():
            return ASCII
    except (AttributeError, ValueError):
        return ASCII
    lang = os.environ.get("LC_ALL") or os.environ.get("LANG") or ""
    if "utf-8" not in lang.casefold().replace("utf8", "utf-8"):
        return ASCII
    return UNICODE


def _title_line(title: str, kind: str, box_width: int, cs: Charset) -> str:
    """`┌─ lemonake · kind · Title ────┐`, truncating the title if needed."""
    lead = f"{cs.top_left}{cs.horizontal} lemonake {cs.separator} {kind} {cs.separator} "
    # One trailing space after the title, at least one filler dash, one corner.
    fixed = display_width(lead) + 1 + 1 + display_width(cs.top_right)
    room = box_width - fixed
    if room < 1:
        # Degenerate width: drop the title entirely rather than overflow.
        line = lead.rstrip()
        fill = box_width - display_width(line) - display_width(cs.top_right)
        return line + cs.horizontal * max(0, fill) + cs.top_right
    shown = truncate_to_width(title, room, cs.ellipsis)
    line = f"{lead}{shown} "
    fill = box_width - display_width(line) - display_width(cs.top_right)
    return line + cs.horizontal * fill + cs.top_right


def _interior(text: str, box_width: int, cs: Charset) -> str:
    inner = box_width - 4
    return f"{cs.wall} {pad_to_width(text, inner)} {cs.wall}"


def render_box(
    title: str,
    kind: str,
    paragraphs: list[str],
    *,
    width: int | None = None,
    charset: str | None = None,
) -> str:
    """Render a lesson as a box. Returns the box; does not print it."""
    box_width = resolve_width(width)
    cs = resolve_charset(charset)
    inner = box_width - 4

    lines = [_title_line(title, kind, box_width, cs)]
    lines.append(_interior("", box_width, cs))

    for i, para in enumerate(paragraphs):
        if i:
            lines.append(_interior("", box_width, cs))
        wrapped = wrap_to_width(para, inner)
        if not wrapped:
            wrapped = [""]
        for wl in wrapped:
            lines.append(_interior(wl, box_width, cs))

    lines.append(_interior("", box_width, cs))
    fill = box_width - display_width(cs.bottom_left) - display_width(cs.bottom_right)
    lines.append(cs.bottom_left + cs.horizontal * fill + cs.bottom_right)
    return "\n".join(lines)


def body_line_count(
    paragraphs: list[str], *, width: int | None = None
) -> int:
    """Rendered body lines, excluding borders and blank separators.

    emit.py uses this to enforce the line ceiling before anything is shown.
    """
    inner = resolve_width(width) - 4
    return sum(len(wrap_to_width(p, inner)) or 1 for p in paragraphs)
