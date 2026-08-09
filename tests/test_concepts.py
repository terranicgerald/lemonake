"""The concept library is data, so its invariants are enforced here.

These tests fail CI on a bad concept file. That is the point: a concept is
easier to get wrong than the code that reads it, and a wrong concept produces a
confident false statement in front of a user.
"""

from __future__ import annotations

import re

import pytest

from lemonake.concepts import PRIORITY, TYPES, load_library
from lemonake.evidence import FACTS
from lemonake.patterns import compile_triggers

LIBRARY = load_library()
ALL = sorted(LIBRARY, key=lambda c: c.id)
IDS = [c.id for c in ALL]

# Every concept must refuse to invent figures. Invented benchmarks are the most
# likely way this tool says something false.
FABRICATION_GUARD = re.compile(
    r"\b(figure|number|benchmark|latency|percentage|count|rate|cost|"
    r"statistic|measurement)\b",
    re.IGNORECASE,
)

# Every lesson must refuse to narrate a decision nobody observed.
INTENT_GUARD = re.compile(
    r"\b(decided|considered|chose|avoided|intent)\b", re.IGNORECASE
)


def test_library_loads_and_validates():
    assert len(LIBRARY) >= 26
    assert set(c.type for c in ALL) == set(TYPES)


def test_every_trigger_compiles():
    triggers = compile_triggers(LIBRARY)
    # compile_triggers drops uncompilable patterns rather than raising, so
    # count them instead of trusting that it returned.
    expected = sum(
        len(c.triggers(p)) for c in ALL for p in c.polarities()
    )
    assert len(triggers) == expected


@pytest.mark.parametrize("concept", ALL, ids=IDS)
def test_fabrication_guard_present(concept):
    assert any(FABRICATION_GUARD.search(r) for r in concept.do_not_say), (
        f"{concept.id} has no do_not_say rule forbidding invented figures"
    )


@pytest.mark.parametrize("concept", ALL, ids=IDS)
def test_intent_prohibition_present(concept):
    """Mandatory everywhere, not only on `safe` blocks.

    A lesson asserting the agent avoided something claims knowledge of a
    counterfactual nothing in the system can verify.
    """
    assert any(INTENT_GUARD.search(r) for r in concept.do_not_say), (
        f"{concept.id} has no do_not_say rule forbidding decision narration"
    )


@pytest.mark.parametrize("concept", ALL, ids=IDS)
def test_id_matches_filename(concept):
    assert concept.path.stem == concept.id


@pytest.mark.parametrize("concept", ALL, ids=IDS)
def test_directory_matches_type(concept):
    assert concept.path.parent.name == concept.type


@pytest.mark.parametrize("concept", ALL, ids=IDS)
def test_priority_is_defined(concept):
    for polarity in concept.polarities():
        assert concept.priority(polarity) in PRIORITY.values()


@pytest.mark.parametrize(
    "concept", [c for c in ALL if c.type == "security"], ids=lambda c: c.id
)
def test_safe_blocks_carry_a_failure_condition(concept):
    """`safe` without `when_it_breaks` is praise, and praise teaches nothing."""
    safe = concept.raw.get("safe")
    if safe is None:
        return
    assert safe["when_it_breaks"].strip()
    assert any(
        "congratulat" in r.casefold() or "good job" in r.casefold()
        for r in concept.do_not_say
    ), f"{concept.id} allows congratulatory framing on a safe block"


@pytest.mark.parametrize(
    "concept", [c for c in ALL if c.type == "vision"], ids=lambda c: c.id
)
def test_vision_evidence_is_known_and_plural(concept):
    assert set(concept.raw["evidence"]) <= set(FACTS)
    # One fact is a coincidence. A threshold claim needs more than that.
    assert concept.raw["requires_evidence"] >= 2
    assert len(concept.raw["evidence"]) >= concept.raw["requires_evidence"]


@pytest.mark.parametrize(
    "concept", [c for c in ALL if c.type == "theorem"], ids=lambda c: c.id
)
def test_theorem_has_a_misstatement_and_checks(concept):
    assert concept.raw["canonical_misstatement"].strip()
    assert concept.raw["formal_statement"].strip()
    assert len(concept.raw["instance_check"]) >= 2


@pytest.mark.parametrize(
    "concept", [c for c in ALL if c.type == "decision"], ids=lambda c: c.id
)
def test_decision_alternative_is_real(concept):
    """A decision with no reason to pick the other option is not a decision."""
    alt = concept.raw["the_alternative"]
    assert alt["what"].strip()
    assert alt["why_not_always"].strip()


def test_no_em_dashes_anywhere_in_the_library():
    """The voice rails forbid them, and concept prose reaches the model."""
    for concept in ALL:
        text = concept.path.read_text(encoding="utf-8")
        assert "—" not in text, f"{concept.id} contains an em dash"


def test_no_emoji_in_concept_prose():
    """A known alignment bug. Never reintroduce it for decoration."""
    for concept in ALL:
        text = concept.path.read_text(encoding="utf-8")
        for ch in text:
            assert not (0x1F300 <= ord(ch) <= 0x1FAFF), (
                f"{concept.id} contains emoji {ch!r}"
            )
