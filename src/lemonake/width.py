"""Display-width measurement and wrapping.

Terminal alignment is a display-width problem, not a string-length problem.
`len()` is wrong: CJK and most emoji occupy two columns, combining marks and
zero-width joiners occupy none. Everything that positions text inside a box
measures it through this module.
"""

from __future__ import annotations

from wcwidth import wcswidth, wcwidth as _wcwidth


class UnprintableError(ValueError):
    """The string contains a character with no defined terminal width."""


def display_width(s: str) -> int:
    """Columns this string occupies in a terminal.

    Raises UnprintableError on tabs (the caller must expand them first, since
    tab width depends on the column the tab lands in) and on any character
    wcswidth cannot measure. Silently coercing either one produces a box that
    is off by a column in a way nothing downstream can detect.
    """
    if "\t" in s:
        raise UnprintableError("tabs must be expanded before measuring")
    w = wcswidth(s)
    if w < 0:
        raise UnprintableError(f"unprintable character in {s!r}")
    return w


def char_width(ch: str) -> int:
    """Columns a single character occupies. Same error contract as above."""
    if ch == "\t":
        raise UnprintableError("tabs must be expanded before measuring")
    w = _wcwidth(ch)
    if w < 0:
        raise UnprintableError(f"unprintable character {ch!r}")
    return w


def _break_token(token: str, width: int) -> list[str]:
    """Hard-break a token that cannot fit on one line.

    Splits on display-column boundaries so a two-column character is never
    straddled by the break. Overflow past the wall is the one failure that
    visibly breaks the box, so a token wider than the interior is cut rather
    than allowed through.
    """
    pieces: list[str] = []
    cur = ""
    cur_w = 0
    for ch in token:
        cw = char_width(ch)
        if cur_w + cw > width and cur:
            pieces.append(cur)
            cur, cur_w = "", 0
        cur += ch
        cur_w += cw
    if cur:
        pieces.append(cur)
    return pieces


def wrap_to_width(text: str, width: int) -> list[str]:
    """Word-wrap by display width.

    textwrap counts characters, so it is unusable here. Tokens are accumulated
    by measured width; a token too wide to ever fit is hard-broken.
    """
    if width <= 0:
        raise ValueError("width must be positive")
    text = text.expandtabs(4)
    tokens = text.split()
    if not tokens:
        return []

    lines: list[str] = []
    cur: list[str] = []
    cur_w = 0

    for token in tokens:
        tw = display_width(token)
        if tw > width:
            # Flush what we have, then break the oversized token across lines.
            if cur:
                lines.append(" ".join(cur))
                cur, cur_w = [], 0
            pieces = _break_token(token, width)
            lines.extend(pieces[:-1])
            cur = [pieces[-1]]
            cur_w = display_width(pieces[-1])
            continue

        sep = 1 if cur else 0
        if cur_w + sep + tw > width:
            lines.append(" ".join(cur))
            cur, cur_w = [token], tw
        else:
            cur.append(token)
            cur_w += sep + tw

    if cur:
        lines.append(" ".join(cur))
    return lines


def truncate_to_width(text: str, width: int, ellipsis: str = "…") -> str:
    """Cut text to fit `width` columns, marking the cut with an ellipsis."""
    if display_width(text) <= width:
        return text
    ell_w = display_width(ellipsis)
    if width <= ell_w:
        return ellipsis[:width] if width > 0 else ""
    budget = width - ell_w
    out = ""
    out_w = 0
    for ch in text:
        cw = char_width(ch)
        if out_w + cw > budget:
            break
        out += ch
        out_w += cw
    return out + ellipsis


def pad_to_width(text: str, width: int) -> str:
    """Right-pad with spaces so the result measures exactly `width` columns."""
    w = display_width(text)
    if w > width:
        raise ValueError(f"text is {w} columns, wider than {width}")
    return text + " " * (width - w)
