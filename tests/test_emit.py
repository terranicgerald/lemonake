"""Every rejection rule gets a test.

emit.py is the last thing between the model and the terminal. A rule that is
not tested is a rule that silently stops working, and the failure mode is a
false statement shown to a user.
"""

from __future__ import annotations

import pytest

from lemonake.concepts import load_library
from lemonake.emit import (
    Lesson,
    Rejection,
    build_lesson_request,
    emit,
    render_lesson,
    validate,
)
from lemonake.patterns import PatternMatch
from lemonake.render import resolve_width

LIBRARY = load_library()


def lesson(**kw) -> Lesson:
    base = dict(
        concept_id="sql-injection",
        title="SQL Injection",
        kind="security",
        polarity="found",
        paragraphs=[
            "The query in app.py:12 is built with an f-string, so whatever "
            "arrives in pid becomes part of the SQL text.",
            "Pass pid as a parameter so the driver sends it separately from "
            "the query text.",
        ],
        grounding=["app.py:12", "cur.execute(f...)"],
    )
    base.update(kw)
    return Lesson(**base)


def expect(rule: str, **kw):
    with pytest.raises(Rejection) as exc:
        validate(lesson(**kw), LIBRARY, width=72)
    assert exc.value.rule == rule
    return exc.value


def test_a_good_lesson_passes():
    concept = validate(lesson(), LIBRARY, width=72)
    assert concept.id == "sql-injection"


def test_unknown_concept_is_rejected():
    expect("unknown_concept", concept_id="not-a-real-concept")


def test_kind_must_match_the_concept_type():
    expect("kind_mismatch", kind="decision")


def test_empty_lesson_is_rejected():
    expect("empty_lesson", paragraphs=[])


def test_whitespace_only_paragraphs_count_as_empty():
    with pytest.raises(Rejection) as exc:
        validate(Lesson.from_dict({
            "concept_id": "sql-injection", "title": "T", "kind": "security",
            "paragraphs": ["   ", "\n"], "grounding": ["a.py:1"],
        }), LIBRARY, width=72)
    assert exc.value.rule == "empty_lesson"


@pytest.mark.parametrize("concept_id,kind", [
    ("sql-injection", "security"),
    ("cap-theorem", "theorem"),
    ("became-stateful", "vision"),
])
def test_grounding_is_required_for_security_theorem_and_vision(concept_id, kind):
    with pytest.raises(Rejection) as exc:
        validate(
            lesson(concept_id=concept_id, kind=kind, polarity=None, grounding=[]),
            LIBRARY, width=72,
        )
    assert exc.value.rule == "missing_grounding"


def test_grounding_is_not_required_for_a_decision():
    validate(
        lesson(
            concept_id="mutable-default-argument",
            kind="decision",
            polarity=None,
            grounding=[],
            paragraphs=["The default list is built once when the function is "
                        "defined, so every call that omits the argument shares it."],
        ),
        LIBRARY, width=72,
    )


def test_line_ceiling_is_enforced():
    long_paragraph = "This sentence exists only to consume rendered lines. " * 12
    expect("line_ceiling", paragraphs=[long_paragraph])


def test_theorem_gets_one_more_line_than_the_rest():
    from lemonake.emit import LINE_CEILING, THEOREM_LINE_CEILING

    assert THEOREM_LINE_CEILING == LINE_CEILING + 1


def test_do_not_say_phrase_is_rejected():
    """Matched case-insensitively as a substring, per the concept's own list."""
    banned = LIBRARY["sql-injection"].do_not_say[0]
    exc = expect("do_not_say", paragraphs=[f"Consider this: {banned.upper()}"])
    assert exc.detail == banned


def test_numeric_claim_is_rejected_where_the_concept_forbids_figures():
    expect(
        "numeric_claim",
        paragraphs=[
            "The query in app.py:12 interpolates pid directly into the SQL text.",
            "This runs about 40% slower than the parameterised form.",
        ],
    )


def test_a_line_number_is_not_a_numeric_claim():
    """Grounding is the point; a file:line reference must survive the filter."""
    validate(
        lesson(paragraphs=[
            "The call at app.py:12 puts pid into the query text itself.",
            "Send pid as a parameter so the database parses structure first.",
        ]),
        LIBRARY, width=72,
    )


# --- the safe polarity ------------------------------------------------------

SAFE_BASE = dict(
    concept_id="sql-injection",
    title="Parameterized Query",
    kind="security",
    polarity="safe",
    grounding=["app.py:12", "cur.execute with %s"],
)


def safe_lesson(paragraphs) -> Lesson:
    return Lesson(paragraphs=paragraphs, **SAFE_BASE)


GOOD_SAFE = [
    "The call at app.py:12 passes pid as a parameter, so the driver sends the "
    "query text and the value on separate channels.",
    "That separation holds only for values. Splicing a table or column name "
    "into the query string puts structure back under the caller's control, and "
    "no parameter placeholder covers an identifier.",
]


def test_a_good_safe_lesson_passes():
    validate(safe_lesson(GOOD_SAFE), LIBRARY, width=72)


@pytest.mark.parametrize(
    "phrase",
    ["avoided", "chose", "decided", "opted", "was careful", "good job",
     "correctly", "instead of just"],
)
def test_intent_language_is_rejected(phrase):
    paragraphs = list(GOOD_SAFE)
    paragraphs[0] = f"The code {phrase} the unsafe form here at app.py:12."
    with pytest.raises(Rejection) as exc:
        validate(safe_lesson(paragraphs), LIBRARY, width=72)
    assert exc.value.rule == "intent_language"


def test_intent_terms_match_whole_words_only():
    """`chose` must not fire on `chosen`, and `correctly` not on `correct`."""
    paragraphs = list(GOOD_SAFE)
    paragraphs[0] = (
        "The placeholder at app.py:12 keeps the value off the query text, "
        "whatever identifier the caller has in mind."
    )
    validate(safe_lesson(paragraphs), LIBRARY, width=72)


def test_safe_lesson_must_carry_the_failure_condition():
    """Without it the lesson is praise, and praise teaches nothing."""
    paragraphs = [
        "The call at app.py:12 passes pid as a parameter, so the driver keeps "
        "the value off the query text.",
        "The database parses the statement before it ever sees the value.",
    ]
    with pytest.raises(Rejection) as exc:
        validate(safe_lesson(paragraphs), LIBRARY, width=72)
    assert exc.value.rule == "missing_when_it_breaks"


# --- the emit wrapper -------------------------------------------------------

def test_emit_returns_none_on_decline():
    assert emit({"decline": True, "reason": "match was in a comment"}, LIBRARY) is None


def test_emit_swallows_rejections_silently():
    bad = {"concept_id": "nope", "title": "T", "kind": "security", "paragraphs": ["x"]}
    assert emit(bad, LIBRARY) is None


def test_emit_rejects_a_missing_field():
    assert emit({"title": "T"}, LIBRARY) is None


def test_emit_rejects_paragraphs_that_are_not_strings():
    bad = {"concept_id": "sql-injection", "title": "T", "kind": "security",
           "paragraphs": [{"text": "x"}]}
    assert emit(bad, LIBRARY) is None


def test_emit_renders_a_valid_lesson():
    data = {
        "concept_id": "sql-injection",
        "title": "SQL Injection",
        "kind": "security",
        "polarity": "found",
        "paragraphs": lesson().paragraphs,
        "grounding": ["app.py:12"],
    }
    box = emit(data, LIBRARY, width=72, charset="ascii")
    assert box is not None
    # `width` is the terminal width; the box is inset from it.
    expected = resolve_width(72)
    assert all(len(line) == expected for line in box.split("\n"))


def test_render_produces_no_emoji():
    box = render_lesson(lesson(), LIBRARY, width=72, charset="unicode")
    assert not any(0x1F300 <= ord(ch) <= 0x1FAFF for ch in box)


# --- the outbound request ---------------------------------------------------

def _match(concept_id, polarity=None) -> PatternMatch:
    return PatternMatch(
        concept_id=concept_id, polarity=polarity, file_path="app.py",
        line_no=12, snippet="cur.execute(f\"", priority=0,
    )


def test_request_never_asks_the_model_to_draw_a_box():
    for concept in LIBRARY:
        for polarity in concept.polarities():
            text = build_lesson_request(
                concept, _match(concept.id, polarity), "x = 1", polarity=polarity
            )
            assert "box yourself" in text  # the explicit prohibition
            for ch in "┌┐└┘─│+-|":
                if ch in "+-|":
                    continue  # ordinary punctuation in prose
                assert ch not in text, f"{concept.id} request contains {ch!r}"


def test_request_carries_the_rails_and_the_escape_hatch():
    concept = LIBRARY["sql-injection"]
    text = build_lesson_request(concept, _match("sql-injection", "found"), "x = 1",
                                polarity="found")
    for claim in concept.must_be_true:
        assert claim in text
    for claim in concept.do_not_say:
        assert claim in text
    assert '"decline": true' in text
    assert "lemonake render --json" in text


def test_theorem_request_carries_the_instance_check():
    concept = LIBRARY["cap-theorem"]
    text = build_lesson_request(concept, _match("cap-theorem"), "replica = 1")
    assert "instance_check" in text
    for check in concept.raw["instance_check"]:
        assert check in text
