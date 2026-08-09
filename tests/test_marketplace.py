"""`.claude-plugin/marketplace.json` shape.

Claude Code ships no schema file for this format the way concepts have
`concept.schema.json`, so nothing catches a malformed marketplace entry until
a real `/plugin install` is attempted against the published repo. That is how
the `author` bug in DECISIONS.md #22 was found: a plain string passed local
review because nothing parsed the file at all. These are the shape rules
learned from that failure, enforced here so they cannot regress silently.
"""

from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MARKETPLACE = json.loads(
    (REPO / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8")
)


def test_owner_is_an_object_with_a_name():
    owner = MARKETPLACE["owner"]
    assert isinstance(owner, dict)
    assert isinstance(owner["name"], str) and owner["name"]


def test_every_plugin_entry_has_object_shaped_author():
    for plugin in MARKETPLACE["plugins"]:
        author = plugin.get("author")
        assert isinstance(author, dict), (
            f"{plugin['name']}: author must be an object, not {type(author).__name__}"
        )
        assert isinstance(author.get("name"), str) and author["name"]


def test_every_plugin_source_resolves_inside_the_repo():
    for plugin in MARKETPLACE["plugins"]:
        source = plugin["source"]
        assert isinstance(source, str), "only relative-path sources are used here"
        assert (REPO / source).resolve() == REPO.resolve() or (REPO / source).is_dir()


def test_lemonake_plugin_is_listed():
    names = {p["name"] for p in MARKETPLACE["plugins"]}
    assert "lemonake" in names
