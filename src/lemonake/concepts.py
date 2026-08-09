"""Concept file loading and validation.

Concept files store constraints, not prose. `must_be_true` is the accuracy
floor and `do_not_say` is the ceiling; the model writes to the actual code
between them.

Neither `yaml` nor `jsonschema` is imported at module scope. Between them they
cost more than the hook's entire 50ms budget, and the hook runs after every
tool call. The parsed library is cached as JSON and reloaded from that cache
whenever no concept file has changed, so the common path imports neither.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parent.parent


def _data_path(name: str) -> Path:
    """Locate a data tree that ships in the wheel but lives at the repo root.

    An installed wheel carries `concepts/` and `schema/` inside the package
    (see the force-include in pyproject.toml). A checkout keeps them at the
    repo root, where they are easier to browse and edit. Package first, so an
    installed copy never reaches outside itself.
    """
    packaged = PACKAGE_ROOT / name
    return packaged if packaged.exists() else REPO_ROOT / name


CONCEPTS_DIR = _data_path("concepts")
SCHEMA_PATH = _data_path("schema") / "concept.schema.json"

TYPES = ("security", "decision", "theorem", "vision")

# Priority order from the brief. Lower sorts first when two fire on one action.
PRIORITY = {
    ("security", "found"): 0,
    ("security", "safe"): 1,
    ("decision", None): 2,
    ("theorem", None): 3,
    ("vision", None): 4,
}


class ConceptError(ValueError):
    """A concept file is malformed or contradicts another."""


@dataclass(frozen=True)
class Concept:
    id: str
    name: str
    type: str
    raw: dict[str, Any]
    path: Path

    @property
    def severity(self) -> str | None:
        return self.raw.get("severity")

    @property
    def do_not_say(self) -> list[str]:
        return self.raw.get("do_not_say", [])

    @property
    def must_be_true(self) -> list[str]:
        return self.raw.get("must_be_true", [])

    def polarities(self) -> list[str | None]:
        """Which polarities this concept can fire in."""
        if self.type != "security":
            return [None]
        out: list[str | None] = ["found"]
        if "safe" in self.raw:
            out.append("safe")
        return out

    def triggers(self, polarity: str | None = None) -> list[dict[str, Any]]:
        if self.type == "security":
            block = self.raw.get(polarity or "found", {})
            return block.get("triggers", [])
        return self.raw.get("triggers", [])

    def priority(self, polarity: str | None = None) -> int:
        key = (self.type, polarity if self.type == "security" else None)
        return PRIORITY[key]


@dataclass
class Library:
    concepts: dict[str, Concept] = field(default_factory=dict)

    def __getitem__(self, concept_id: str) -> Concept:
        return self.concepts[concept_id]

    def get(self, concept_id: str) -> Concept | None:
        return self.concepts.get(concept_id)

    def __contains__(self, concept_id: str) -> bool:
        return concept_id in self.concepts

    def __len__(self) -> int:
        return len(self.concepts)

    def of_type(self, type_: str) -> list[Concept]:
        return [c for c in self.concepts.values() if c.type == type_]

    def __iter__(self):
        return iter(self.concepts.values())


@lru_cache(maxsize=1)
def _validator():
    from jsonschema import Draft7Validator  # slow import, validation path only

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return Draft7Validator(schema)


def load_concept_file(path: Path, validate: bool = True) -> Concept:
    import yaml  # slow import, cache-miss path only

    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConceptError(f"{path.name}: invalid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise ConceptError(f"{path.name}: top level must be a mapping")

    if validate:
        errors = sorted(_validator().iter_errors(data), key=lambda e: list(e.path))
        if errors:
            first = errors[0]
            where = "/".join(str(p) for p in first.path) or "<root>"
            raise ConceptError(f"{path.name}: {where}: {first.message}")
    elif not all(k in data for k in ("id", "name", "type")):
        raise ConceptError(f"{path.name}: missing id, name or type")

    # The directory a concept sits in must agree with its declared type, so a
    # misfiled concept fails loudly instead of quietly never firing.
    parent = path.parent.name
    if parent in TYPES and parent != data["type"]:
        raise ConceptError(
            f"{path.name}: type is {data['type']!r} but the file lives in {parent}/"
        )
    return Concept(
        id=data["id"], name=data["name"], type=data["type"], raw=data, path=path
    )


def load_library(directory: Path | None = None, validate: bool = True) -> Library:
    """Load and cross-validate every concept file under `directory`."""
    directory = directory or CONCEPTS_DIR
    if not directory.is_dir():
        raise ConceptError(f"no concept directory at {directory}")
    lib = Library()
    seen_patterns: dict[str, str] = {}

    for path in sorted(directory.rglob("*.yaml")):
        concept = load_concept_file(path, validate=validate)
        if concept.id in lib.concepts:
            other = lib.concepts[concept.id].path.name
            raise ConceptError(f"duplicate id {concept.id!r} in {path.name} and {other}")
        # Two concepts firing on the same pattern would race for the same
        # action and make the winner arbitrary.
        for polarity in concept.polarities():
            for trig in concept.triggers(polarity):
                key = trig["pattern"]
                if key in seen_patterns:
                    raise ConceptError(
                        f"{path.name}: trigger pattern duplicated from "
                        f"{seen_patterns[key]}: {key!r}"
                    )
                seen_patterns[key] = concept.id
        lib.concepts[concept.id] = concept

    # An empty library is the worst available outcome: every check passes,
    # `lemonake security` scans each file against nothing and reports no
    # matches, and the user reads that as safety. Refuse instead.
    if not lib.concepts:
        raise ConceptError(f"no concept files found under {directory}")
    return lib


CACHE_VERSION = 1


def _cache_path(directory: Path) -> Path:
    base = Path(
        os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")
    ) / "lemonake"
    digest = hashlib.sha256(str(directory.resolve()).encode()).hexdigest()[:16]
    return base / f"library-{digest}.json"


def _signature(directory: Path) -> list[list[Any]]:
    """Cheap fingerprint of the concept tree: 28 stat calls, no parsing."""
    return [
        [str(p.relative_to(directory)), p.stat().st_mtime_ns, p.stat().st_size]
        for p in sorted(directory.rglob("*.yaml"))
    ]


def _library_from_raw(raws: list[dict[str, Any]], directory: Path) -> Library:
    lib = Library()
    for raw in raws:
        lib.concepts[raw["id"]] = Concept(
            id=raw["id"],
            name=raw["name"],
            type=raw["type"],
            raw=raw,
            path=directory / raw["type"] / f"{raw['id']}.yaml",
        )
    return lib


@lru_cache(maxsize=1)
def default_library() -> Library:
    """The library as the hook sees it: cached, and validated only on a miss.

    Schema validation belongs to authoring time. Running it on every tool call
    would spend more of the budget than every other check combined, and it can
    only fail when a concept file changed, which the signature already detects.
    """
    directory = CONCEPTS_DIR
    cache = _cache_path(directory)
    signature = _signature(directory)

    try:
        blob = json.loads(cache.read_text(encoding="utf-8"))
        if (
            blob.get("version") == CACHE_VERSION
            and blob.get("signature") == signature
            and blob.get("concepts")  # an empty cached library is never valid
        ):
            return _library_from_raw(blob["concepts"], directory)
    except (OSError, json.JSONDecodeError, KeyError, TypeError):
        pass  # any doubt about the cache means rebuild it

    lib = load_library(directory, validate=True)
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(
            json.dumps(
                {
                    "version": CACHE_VERSION,
                    "signature": signature,
                    "concepts": [c.raw for c in lib],
                }
            ),
            encoding="utf-8",
        )
    except OSError:
        pass  # a read-only cache dir costs speed, never correctness
    return lib
