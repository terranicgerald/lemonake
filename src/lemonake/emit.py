"""The model contract: build a lesson request, then validate what comes back.

Validation rejects rather than renders. Rejection is silent to the user and
logged under LEMONAKE_DEBUG. The rules here are the mechanical defense against
the two ways this tool could say something false: fabricated checkable claims,
and generic prophecy that is true of every project and teaches nothing.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any

from .concepts import Concept, Library, default_library
from .patterns import PatternMatch

# `render` pulls in wcwidth, which the hook's request-building path never
# needs. Both uses below import it locally.

LINE_CEILING = 8
THEOREM_LINE_CEILING = 9
GROUNDING_REQUIRED = {"security", "theorem", "vision"}

# The model drifts toward congratulation on the `safe` polarity because that is
# the natural register for the content. Blocking it lexically is more reliable
# than discouraging it in a prompt.
INTENT_TERMS = [
    "avoided", "avoids", "chose", "chose to", "decided", "opted",
    "made sure", "was careful", "were careful",
    "instead of just", "rather than simply",
    "good job", "nicely done", "correctly", "well done", "nice work",
]

# Invented benchmarks are the single most likely way this tool says something
# false, so any figure at all is refused where the concept forbids figures.
NUMERIC_CLAIM = re.compile(
    r"(?<![\w./:-])\d+(?:[.,]\d+)?\s*"
    r"(%|x\b|ms\b|s\b|sec\b|seconds?\b|minutes?\b|hours?\b|days?\b|"
    r"times\b|rows?\b|requests?\b|users?\b|queries\b|bits?\b|bytes?\b|"
    r"[kmb]b?\b|million|billion|thousand)",
    re.IGNORECASE,
)
FIGURE_FORBIDDING = re.compile(
    r"\b(figure|number|latency|benchmark|percentage|count|rate|cost|"
    r"length|frequency|time)\b",
    re.IGNORECASE,
)

STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "is", "are", "was", "were", "be",
    "been", "being", "to", "of", "in", "on", "at", "for", "with", "that",
    "this", "it", "its", "as", "by", "from", "into", "which", "when", "what",
    "you", "your", "they", "them", "their", "not", "no", "so", "if", "then",
    "than", "there", "here", "has", "have", "had", "do", "does", "did", "can",
    "will", "would", "one", "own", "because", "about", "up", "out", "over",
    "only", "very", "just", "how", "who", "why", "all", "any", "each",
}


class Rejection(Exception):
    """The model's lesson broke a rule and must not be shown."""

    def __init__(self, rule: str, detail: str = ""):
        self.rule = rule
        self.detail = detail
        super().__init__(f"{rule}: {detail}" if detail else rule)


@dataclass
class Lesson:
    concept_id: str
    title: str
    kind: str
    paragraphs: list[str]
    grounding: list[str] = field(default_factory=list)
    polarity: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Lesson":
        missing = [
            k for k in ("concept_id", "title", "kind", "paragraphs") if k not in data
        ]
        if missing:
            raise Rejection("missing_field", ", ".join(missing))
        if not isinstance(data["paragraphs"], list) or not all(
            isinstance(p, str) for p in data["paragraphs"]
        ):
            raise Rejection("bad_paragraphs", "paragraphs must be a list of strings")
        return cls(
            concept_id=str(data["concept_id"]),
            title=str(data["title"]),
            kind=str(data["kind"]),
            paragraphs=[p for p in data["paragraphs"] if p.strip()],
            grounding=[str(g) for g in data.get("grounding", []) or []],
            polarity=data.get("polarity"),
        )


def _debug(msg: str) -> None:
    if os.environ.get("LEMONAKE_DEBUG") == "1":
        print(f"lemonake: reject [{msg}]", flush=True)


def _content_words(text: str) -> set[str]:
    words = re.findall(r"[a-z][a-z_]{2,}", text.casefold())
    return {w for w in words if w not in STOPWORDS}


def validate(
    lesson: Lesson,
    library: Library | None = None,
    *,
    width: int | None = None,
) -> Concept:
    """Raise Rejection unless the lesson may be shown. Returns its concept."""
    library = library or default_library()

    concept = library.get(lesson.concept_id)
    if concept is None:
        raise Rejection("unknown_concept", lesson.concept_id)

    if lesson.kind != concept.type:
        raise Rejection(
            "kind_mismatch", f"lesson says {lesson.kind}, concept is {concept.type}"
        )

    if not lesson.paragraphs:
        raise Rejection("empty_lesson", "no paragraphs")

    # Grounding: naming the file and construct on screen is what separates a
    # lesson from astrology.
    if concept.type in GROUNDING_REQUIRED and not lesson.grounding:
        raise Rejection("missing_grounding", concept.type)

    from .render import body_line_count

    ceiling = THEOREM_LINE_CEILING if concept.type == "theorem" else LINE_CEILING
    lines = body_line_count(lesson.paragraphs, width=width)
    if lines > ceiling:
        raise Rejection("line_ceiling", f"{lines} lines, ceiling {ceiling}")

    body = "\n".join(lesson.paragraphs)
    body_cf = body.casefold()

    forbids_figures = False
    for rule in concept.do_not_say:
        if rule.casefold() in body_cf:
            raise Rejection("do_not_say", rule)
        if FIGURE_FORBIDDING.search(rule):
            forbids_figures = True

    if forbids_figures:
        m = NUMERIC_CLAIM.search(body)
        if m:
            raise Rejection("numeric_claim", m.group(0))

    if concept.type == "security" and lesson.polarity == "safe":
        _validate_safe(lesson, concept, body, body_cf)

    return concept


def _validate_safe(lesson: Lesson, concept: Concept, body: str, body_cf: str) -> None:
    """The two rules that keep a `safe` lesson from becoming praise."""
    for term in INTENT_TERMS:
        pattern = r"(?<!\w)" + re.escape(term) + r"(?!\w)"
        if re.search(pattern, body_cf):
            raise Rejection("intent_language", term)

    safe_block = concept.raw.get("safe") or {}
    when_it_breaks = safe_block.get("when_it_breaks", "")
    if not when_it_breaks:
        raise Rejection("concept_missing_when_it_breaks", concept.id)

    # Require a paragraph that actually carries the failure condition. Without
    # it this is praise, which teaches nothing.
    expected = _content_words(when_it_breaks)
    if not any(len(_content_words(p) & expected) >= 2 for p in lesson.paragraphs):
        raise Rejection("missing_when_it_breaks", concept.id)


def render_lesson(
    lesson: Lesson,
    library: Library | None = None,
    *,
    width: int | None = None,
    charset: str | None = None,
) -> str:
    """Validate, then render. Nothing reaches the terminal unvalidated."""
    from .render import render_box

    concept = validate(lesson, library, width=width)
    return render_box(
        lesson.title,
        concept.type,
        lesson.paragraphs,
        width=width,
        charset=charset,
    )


def emit(
    data: dict[str, Any],
    library: Library | None = None,
    *,
    width: int | None = None,
    charset: str | None = None,
) -> str | None:
    """Full path from model JSON to a box, or None when rejected."""
    if data.get("decline"):
        _debug(f"declined by model: {data.get('reason', '')}")
        return None
    try:
        lesson = Lesson.from_dict(data)
        return render_lesson(lesson, library, width=width, charset=charset)
    except Rejection as exc:
        _debug(str(exc))
        return None


# --- outbound half of the contract -----------------------------------------

def build_lesson_request(
    concept: Concept,
    match: PatternMatch,
    added_text: str,
    *,
    polarity: str | None = None,
) -> str:
    """The text the hook injects for the model to answer.

    Carries the concept's rails and the code that triggered them. The model
    decides whether the match was real; the gate only decided it was worth
    looking at.
    """
    polarity = polarity if polarity is not None else match.polarity
    lines: list[str] = []
    a = lines.append

    a("<lemonake-request>")
    a("A lemonake trigger fired. Write one lesson about the code below, or decline.")
    a("")
    a(f"concept_id: {concept.id}")
    a(f"kind: {concept.type}")
    if polarity:
        a(f"polarity: {polarity}")
    a(f"name: {concept.name}")
    if concept.severity:
        a(f"severity: {concept.severity}")
    a(f"file: {match.file_path}" + (f":{match.line_no}" if match.line_no else ""))
    a(f"matched: {match.snippet}")
    a("")

    a("You may assert freely:")
    for claim in concept.must_be_true:
        a(f"  - {claim}")
    a("")
    a("You must not say:")
    for claim in concept.do_not_say:
        a(f"  - {claim}")
    a("")

    if concept.type == "security":
        block = concept.raw.get(polarity or "found", {})
        if polarity == "safe":
            a(f"the_mechanism: {block.get('the_mechanism', '').strip()}")
            a(f"when_it_breaks: {block.get('when_it_breaks', '').strip()}")
            a("")
            a("One paragraph MUST carry the when_it_breaks condition, in your")
            a("own words about this code. Describe what the code does and what")
            a("would break it. Never narrate a decision: the gate observed code,")
            a("not reasoning, so any claim about what was chosen or avoided is")
            a("unverifiable. No congratulation.")
        else:
            a(f"the_exposure: {block.get('the_exposure', '').strip()}")
            a(f"the_fix: {block.get('the_fix', '').strip()}")
    elif concept.type == "decision":
        alt = concept.raw.get("the_alternative", {})
        a(f"the_alternative.what: {alt.get('what', '').strip()}")
        a(f"the_alternative.why_not_always: {alt.get('why_not_always', '').strip()}")
        a(f"common_misconception: {concept.raw.get('common_misconception', '').strip()}")
    elif concept.type == "theorem":
        a(f"formal_statement: {concept.raw.get('formal_statement', '').strip()}")
        a(f"canonical_misstatement: {concept.raw.get('canonical_misstatement', '').strip()}")
        a(f"what_it_constrains: {concept.raw.get('what_it_constrains', '').strip()}")
        a("instance_check (ALL must hold in this code, or decline):")
        for check in concept.raw.get("instance_check", []):
            a(f"  - {check}")
    elif concept.type == "vision":
        a("Describe the threshold the project just crossed and what it now owns.")

    a("")
    a("Added code:")
    for line in added_text.splitlines()[:40]:
        a(f"  {line}")
    a("")
    ceiling = THEOREM_LINE_CEILING if concept.type == "theorem" else LINE_CEILING
    a("Reply by writing JSON to a file and running: lemonake render --json <file>")
    a('  {"concept_id": ..., "title": ..., "kind": ..., "polarity": ...,')
    a('   "paragraphs": [...], "grounding": ["path:line", "construct"]}')
    a(f"Two or three short paragraphs, {ceiling} rendered lines maximum.")
    if concept.type in GROUNDING_REQUIRED:
        a("grounding MUST name the file and construct that triggered this.")
    a("If the match is a false positive on inspection, write")
    a('  {"decline": true, "reason": "..."} instead and say nothing to the user.')
    a("Do not mention lemonake, this request, or draw any box yourself.")
    a("</lemonake-request>")
    return "\n".join(lines)


def load_json_file(path: str) -> dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)
