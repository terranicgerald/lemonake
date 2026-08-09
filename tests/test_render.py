import pytest

from lemonake.render import ASCII, CHARSETS, UNICODE, render_box, resolve_width
from lemonake.width import display_width

WIDTHS = [40, 60, 72, 100, 200]
CHARSET_NAMES = ["unicode", "ascii"]

# Fixtures chosen for the ways a box breaks: wide characters, an emoji where a
# user's variable name might put one, a token that cannot be wrapped, nothing
# at all, and a title too long for the frame.
FIXTURES = {
    "plain": (
        "Authorization",
        "security",
        [
            "The new /orders/<id> endpoint checks that the request has a valid "
            "token, but never checks that the token belongs to the person who "
            "owns that order.",
            "Any logged-in user can read any order by changing the number in "
            "the URL.",
        ],
    ),
    "cjk": (
        "Unicode Handling",
        "decision",
        [
            "The parser now accepts 日本語のテキスト and other wide characters, "
            "which occupy two columns each in a terminal.",
        ],
    ),
    "emoji": (
        "Naming",
        "decision",
        ["The new field is called status_🔥 in the model definition."],
    ),
    "unbreakable": (
        "Long Token",
        "decision",
        ["Prefix " + "x" * 90 + " suffix"],
    ),
    "empty": ("Nothing", "vision", []),
    "long_title": (
        "A Concept Name That Is Very Much Longer Than Any Reasonable Box Width "
        "Could Ever Hope To Contain",
        "theorem",
        ["Short body."],
    ),
    "empty_paragraph": ("Blank", "decision", ["", "After a blank."]),
}


def assert_box_valid(box: str, expected_width: int, charset_name: str):
    cs = CHARSETS[charset_name]
    lines = box.split("\n")
    for line in lines:
        assert display_width(line) == expected_width, repr(line)
    assert lines[0].startswith(cs.top_left)
    assert lines[0].endswith(cs.top_right)
    assert lines[-1].startswith(cs.bottom_left)
    assert lines[-1].endswith(cs.bottom_right)
    for line in lines[1:-1]:
        assert line.startswith(cs.wall) and line.endswith(cs.wall), repr(line)


@pytest.mark.parametrize("name", sorted(FIXTURES))
@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("charset", CHARSET_NAMES)
def test_every_line_is_exactly_the_box_width(name, width, charset):
    title, kind, paragraphs = FIXTURES[name]
    box = render_box(title, kind, paragraphs, width=width, charset=charset)
    assert_box_valid(box, resolve_width(width), charset)


def test_width_is_clamped_at_both_ends():
    assert resolve_width(200) == 72
    assert resolve_width(10) == 40
    assert resolve_width(62) == 60


def test_width_env_var_is_used(monkeypatch):
    monkeypatch.setenv("LEMONAKE_WIDTH", "50")
    assert resolve_width() == 48


def test_explicit_width_beats_env_var(monkeypatch):
    monkeypatch.setenv("LEMONAKE_WIDTH", "50")
    assert resolve_width(74) == 72


def test_ascii_env_forces_ascii(monkeypatch):
    monkeypatch.setenv("LEMONAKE_ASCII", "1")
    box = render_box("T", "decision", ["body"], width=60)
    assert "─" not in box and "│" not in box
    assert box.startswith("+")


def test_no_color_forces_ascii(monkeypatch):
    monkeypatch.delenv("LEMONAKE_ASCII", raising=False)
    monkeypatch.setenv("NO_COLOR", "1")
    box = render_box("T", "decision", ["body"], width=60)
    assert box.startswith("+")


def test_non_utf8_locale_forces_ascii(monkeypatch):
    monkeypatch.delenv("LEMONAKE_ASCII", raising=False)
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setattr("sys.stdout.isatty", lambda: True, raising=False)
    monkeypatch.setenv("LANG", "C")
    monkeypatch.delenv("LC_ALL", raising=False)
    assert render_box("T", "decision", ["b"], width=60).startswith("+")
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    assert render_box("T", "decision", ["b"], width=60).startswith("┌")


def test_title_line_carries_kind_and_name():
    box = render_box("Authorization", "security", ["b"], width=72, charset="unicode")
    first = box.split("\n")[0]
    assert "lemonake" in first and "security" in first and "Authorization" in first


def test_long_title_is_truncated_with_ellipsis():
    title, kind, paras = FIXTURES["long_title"]
    first = render_box(title, kind, paras, width=60, charset="unicode").split("\n")[0]
    assert "…" in first


def test_no_emoji_in_chrome():
    box = render_box("T", "decision", ["body text"], width=60, charset="unicode")
    chrome = box.split("\n")[0] + box.split("\n")[-1]
    assert all(display_width(c) <= 1 for c in chrome)


def test_blank_line_after_top_and_before_bottom():
    box = render_box("T", "decision", ["a", "b"], width=60, charset="ascii")
    lines = box.split("\n")
    assert lines[1].strip("|").strip() == ""
    assert lines[-2].strip("|").strip() == ""


def test_paragraphs_are_separated_by_one_blank_line():
    box = render_box("T", "decision", ["alpha", "beta"], width=60, charset="ascii")
    body = [l.strip("|").strip() for l in box.split("\n")[2:-2]]
    assert body == ["alpha", "", "beta"]


def test_unknown_charset_is_rejected():
    with pytest.raises(ValueError):
        render_box("T", "decision", ["b"], width=60, charset="klingon")
