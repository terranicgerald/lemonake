import pytest

from lemonake.width import (
    UnprintableError,
    display_width,
    truncate_to_width,
    wrap_to_width,
)


def test_ascii_width_is_length():
    assert display_width("hello world") == 11


def test_cjk_counts_two_columns():
    assert display_width("日本語") == 6
    assert display_width("a日b") == 4


def test_emoji_counts_two_columns():
    assert display_width("🔥") == 2


def test_combining_mark_counts_zero():
    # "e" + combining acute accent renders as one column.
    assert display_width("é") == 1


def test_zero_width_joiner_counts_zero():
    assert display_width("‍") == 0


def test_tab_is_rejected():
    with pytest.raises(UnprintableError):
        display_width("a\tb")


def test_unprintable_is_rejected_not_coerced():
    with pytest.raises(UnprintableError):
        display_width("\x07")


def test_wrap_respects_display_width_for_cjk():
    # Ten CJK chars are twenty columns, so a width of 10 fits five per line.
    text = " ".join("日本語日本" for _ in range(3))
    for line in wrap_to_width(text, 12):
        assert display_width(line) <= 12


def test_wrap_hard_breaks_oversized_token():
    token = "x" * 90
    lines = wrap_to_width(token, 20)
    assert all(display_width(l) <= 20 for l in lines)
    assert "".join(lines) == token


def test_hard_break_never_straddles_a_wide_char():
    # An odd width must not split a two-column character across lines.
    token = "日" * 20
    lines = wrap_to_width(token, 7)
    assert all(display_width(l) <= 7 for l in lines)
    assert "".join(lines) == token


def test_wrap_empty_text():
    assert wrap_to_width("", 40) == []
    assert wrap_to_width("   ", 40) == []


def test_wrap_expands_tabs_rather_than_failing():
    assert wrap_to_width("a\tb", 40) == ["a b"]


def test_truncate_marks_the_cut():
    out = truncate_to_width("abcdefghij", 5)
    assert display_width(out) <= 5
    assert out.endswith("…")


def test_truncate_leaves_short_text_alone():
    assert truncate_to_width("abc", 10) == "abc"


def test_truncate_wide_chars_stays_within_budget():
    out = truncate_to_width("日本語日本語", 5)
    assert display_width(out) <= 5
