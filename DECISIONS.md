# Decisions

Where the brief and reality disagreed, reality won and the disagreement is
recorded here. Judgment calls on SHOULD items are here too.

---

## 1. The hook API works as specified. No fallback was built.

The brief flagged this as the top risk: `additionalContext` might not be
supported on `PostToolUse`, with Fallback A (write to a file the skill reads)
and Fallback B (a `Stop` hook) held in reserve.

It is supported. The shape is:

```json
{"hookSpecificOutput": {"hookEventName": "PostToolUse",
  "additionalContext": "<lesson request>"}}
```

printed on stdout with exit 0. Neither fallback was built. If the API changes,
`cmd_gate` in `src/lemonake/cli.py` is the only place that writes the envelope.

## 2. Session identity needs no heuristic.

The brief listed "how a session is identified" as an open question. The
`PostToolUse` payload carries `session_id` directly, along with `cwd`,
`tool_name`, `tool_input`, `tool_response`, `transcript_path` and
`permission_mode`. State keys on `session_id`; a changed id starts fresh state.

## 3. `theorem` and `vision` hold independent caps.

Section 1 contradicted itself in consecutive lines: the caps are "independent"
and "do not share a slot", then "share a single slot: at most one of the two per
session, never both." Section 7's detailed state spec sides with independent.

Confirmed with the user: **independent**. `theorem_used` caps at 2,
`vision_used` at 1, tracked as separate fields. A session can show both.

## 4. The security library has eight concepts, not six.

Section 11 lists six `found` patterns and says four of them get `safe` blocks,
including "a modern password hash (bcrypt, argon2, scrypt)" and "a
cryptographically secure random source". Neither has a corresponding `found`
class among the six. Section 6.4 requires the warning and the explanation to
live in one file per vulnerability class, so those two `safe` blocks had nowhere
to go.

Added `weak-password-hash.yaml` and `predictable-token.yaml`, each with both
polarities. The library is **28 concepts**, not 26: 8 security, 12 decision,
6 theorem, 2 vision.

## 5. Two security concepts have no `safe` block, on purpose.

Section 11 permits omitting a `safe` trigger when its match would not genuinely
imply the protection holds.

- **`missing-authorization`**: no construct whose presence proves an
  authorization check is correct. A `safe` trigger here would match code that is
  still vulnerable and tell the reader they are protected.
- **`unvalidated-input-sink`**: path safety depends on the resolved value at run
  time, not on any construct visible in a diff. A `safe` match would be a guess.

## 6. Schema validation does not run on the hook path.

`jsonschema` costs more to import than the hook's entire 50ms budget, and it can
only fail when a concept file has changed. `default_library()` caches the parsed
library as JSON under the user cache directory, keyed on a signature of every
concept file's path, mtime and size. A miss re-parses and re-validates in full.

Validation still runs unconditionally in `tests/test_concepts.py`, so a bad
concept file fails CI. The cost moved from every tool call to authoring time.

## 7. The hook runs at about 57ms, not under 50ms.

Measured on this machine, firing payload, median of 15 runs:

| | median | min |
|---|---|---|
| bare Python interpreter, no lemonake | 17ms | 15ms |
| full hook, matching payload | 57ms | 45ms |

The gate's own work is 8.5ms of that: 1.7ms to load the cached library, 6.1ms
to compile 92 regexes, 0.7ms to build the event and run every check. The rest is
Python process startup and imports.

Getting under 50ms reliably means not paying interpreter startup per tool call,
which needs a resident process, not a faster gate. The three things that were
worth doing were done: `jsonschema`, `yaml` and `wcwidth` are all off the hook
path, which took it from 210ms to 57ms. Deferring the remaining stdlib imports
(`dataclasses`, `pathlib`, `re`) would mean giving up dataclasses across six
modules to save roughly 15ms, which is not a trade worth making for a hook that
already returns in well under a tenth of a second.

**Open item**: if this ever matters, the fix is a small resident daemon the hook
talks to over a unix socket, not further micro-optimisation.

## 8. Session state has moved out of the project. Closed.

It was `.lemonake/session.json` in the project directory during development,
gitignored here but not in anyone else's repository, and the file records the
paths changed this session. It now lives at
`$XDG_STATE_HOME/lemonake/<basename>-<hash>.json`, or
`~/.local/state/lemonake/` when `XDG_STATE_HOME` is unset.

The readable half of the filename is for a human listing the directory; the
sha256 of the resolved project path is what actually keeps two projects apart,
since basenames collide constantly. `LEMONAKE_STATE_DIR` overrides the root,
which is what `tests/conftest.py` sets so the suite never writes into the real
one. `tests/test_state.py` runs the hook binary against a scratch project and
asserts the directory is byte-identical afterwards.

## 9. Box padding follows section 4.2's arithmetic, not its picture.

The ASCII example shows two spaces of left padding. The stated arithmetic says
interior width is "box width minus 4 (two wall characters, two spaces of
padding)", which is one space per side. The arithmetic is authoritative, since
the invariant test is built on it.

## 10. "Unique keyword sets" reads as unique ids plus non-duplicated patterns.

Section 6.3 requires concepts to have "unique keyword sets" but no keyword field
exists anywhere else in the brief. Implemented as: ids are unique, and no two
concepts declare the same trigger pattern. Two concepts on one pattern would
race for the same action and make the winner arbitrary. `load_library` raises on
either.

## 11. `when_it_breaks` coverage is checked by word overlap.

Section 8 requires a `safe` lesson to carry the concept's `when_it_breaks`
condition. Nothing deterministic can verify that semantically. The check is: at
least one paragraph shares two or more non-stopword content words with the
concept's `when_it_breaks` text.

This is a floor, not a proof. It catches a lesson that never approaches the
failure condition, which is the case that turns a `safe` lesson into praise. It
would pass a lesson that mentions the right words in the wrong sense.

## 12. The budget is charged when the request is issued, not when the box renders.

If the model declines, the slot is still spent. The conservative direction: a
run of borderline matches would otherwise each get a free attempt, and the
budget exists to protect attention, which a stream of near-misses costs whether
or not any of them renders.

## 13. Precision fixes the silence test forced.

Both were caught by running the whole library over ordinary code, including
lemonake's own source.

- **`hardcoded-secret` / `safe`** fired on any `os.environ.get(...)`, including
  `os.environ.get("LEMONAKE_DEBUG")`. A lesson about secret handling triggered
  by a debug flag is exactly the wrong lesson that stops people reading boxes.
  Now the variable name must look like a credential.
- **`missing-authorization`** fired on any route with an id in the path,
  including `GET /posts/{post_id}` on a public blog. Now restricted to write
  methods with no ownership or permission check anywhere nearby. Reading a record
  by id is public far too often for the route shape alone to be evidence.

The same sweep also fixed a `found` pattern that was too narrow to work:
`sk-[A-Za-z0-9]{20,}` missed `sk-live-...` and `sk_test_...`, which is how the
real keys are actually shaped.

## 14. The skill lives at `skills/lemonake/SKILL.md`.

The plan said `skill/SKILL.md`. The plugin loader expects a `skills/` directory
with one directory per skill. A symlink would have worked and would have broken
on checkout.

## 15. Non-goals were not built.

No progression levels, XP or badges. No difficulty adaptation. No knowledge
graph or prerequisite traversal. No quizzes or spaced repetition. No
cross-session history. No support for agents other than Claude Code.

Nothing in building this suggested any of them are needed. The budget system
does the work that progression levels are usually reaching for, and it does it
without keeping a profile of the user.

## 16. Stage 5 is deferred and needs real usage data.

Cutting roughly a third of the library based on which concepts fire noisily in
practice cannot be done from an empty project. It needs `LEMONAKE_DEBUG=1` logs
from real sessions.

The instrumentation is in place: every gate drop records a reason string, and
every emit rejection records its rule. What is missing is the data. Until then
28 concepts stand, having been checked for false positives against ordinary code
but not against a real week of work.

## 17. The concept library ships inside the wheel, and an empty one is an error.

`concepts.py` resolved its data from the repo root, which exists for a checkout
and for `pip install -e` but not for a wheel. A non-editable install therefore
produced a lemonake with **zero concepts** — and `load_library` returned an
empty library rather than raising, so `lemonake security` scanned every file
against nothing and printed "No matches". Silence that reads as safety is the
exact failure this project exists to refuse.

Two changes. A hatch `force-include` copies `concepts/` and `schema/` into the
package, and `_data_path` prefers the packaged copy so an installed lemonake
never reaches back into a sibling checkout. And `load_library` now raises
`ConceptError` on a missing directory or an empty result. The hook already
catches everything, so it stays silent; only the user-facing commands surface
the error, which is the right split.

`tests/test_packaging.py` builds a real wheel, installs it non-editably into a
fresh venv, and asserts the binary reports 28 concepts and still finds a planted
secret. It is opt-in behind `LEMONAKE_PACKAGING_TESTS=1` because it takes seven
seconds, and it runs on every push in CI.

## 18. JavaScript and TypeScript were claimed but never tested.

26 of 94 triggers targeted JS/TS and not one fixture exercised them. Running the
library over real JS for the first time found:

- **`` const q = `SELECT ... ${email}`; db.query(q); `` was not detected.** The
  JS trigger required the interpolation inline in the call. The two-line form is
  how most Node code is written, so the flagship concept missed the flagship
  case in the language the target audience actually uses.
- **`predictable-token` had no function-name trigger for JS**, only for Python,
  so `function newResetToken() { return Math.random()... }` passed.

Both are fixed, and the fixes cost three rounds of tightening because the first
versions were noisy. What they fired on, and no longer do:

| ordinary code | why it fired |
|---|---|
| `` sql`SELECT * FROM users WHERE id = ${id}` `` | tagged templates parameterize; flagging them is the wrong lesson on correct code |
| `` logger.info(`SELECT finished in ${ms}ms`) `` | a SQL keyword in prose is not a query |
| `const secretSanta = pairs.sort(() => Math.random() - 0.5)` | `secret` as a prefix, not the whole noun |
| `const tokenList = ...` near a `Math.random()` | same |

The rules that came out of it: a SQL template literal must open on the verb and
carry its matching clause (`SELECT ... FROM`, `UPDATE ... SET`), a tagged
template is never a finding, and a name only counts as a token minter when it
*ends* on the noun. All ten near-misses are in `JS_MUST_STAY_SILENT` in
`tests/test_gate.py`, alongside three new firing fixtures and two ordinary ones
(Express, Next.js route handler, React hook).

One deliberate gap: the SQL triggers are case sensitive on the keyword, so a
query written `select * from users` is missed. Uppercase SQL inside a string is
a strong enough convention to lean on, and case-insensitivity put `Update
${count} items` back in the results.

## 19. Licensed MIT, and the repository metadata is real.

MIT, copyright terranicgerald. Before this the project had no license at all,
which made it legally unusable by anyone regardless of what the README said.
`pyproject.toml` and `.claude-plugin/plugin.json` now carry real author, URL and
license fields instead of placeholders.

## 20. CI runs the suite on 3.11, 3.12 and 3.13.

`pyproject.toml` claimed `>=3.11` and only 3.12 had ever run it. Three jobs: the
matrix suite, the wheel-install test, and a concepts job that runs
`test_concepts.py` and `test_gate.py` on their own, because a contributor's
first pull request is usually a new concept file and that job is what tells them
their `do_not_say` is missing the fabrication guard.

## 21. The npx installer uses a private venv, not `pip install --user`.

The first version shelled out to `pip install --user`. On this machine, like
most current distros, that failed outright: `error: externally-managed-
environment` (PEP 668). A public installer that fails on its first real test
is not an installer.

`scripts/install.js` now runs `python3 -m venv ~/.local/share/lemonake/venv`
and installs into that, which PEP 668 does not restrict. It links
`~/.local/bin/lemonake` to the venv's binary so the CLI works standalone, and
copies `.claude-plugin/`, `hooks/` and `skills/` into
`~/.claude/plugins/lemonake/` so the plugin loads without a separate clone.

`hooks.json` invokes the plain `python3` on PATH, which does not know the venv
exists. `hooks/post_tool_use.py` appends the venv's `site-packages` to
`sys.path` itself, after the existing checkout fallback, if it finds one at
that fixed path. Verified end to end: a bare system `python3` (no `pyyaml`
installed globally) ran the hook against a planted JS SQL-injection fixture
after only the venv existed, and it fired correctly.

Nothing is written outside the venv, the plugin directory and the one symlink;
no shell profile is edited. `npx github:terranicgerald/lemonake` needs no npm
registry publish, since `npx` runs directly from a git ref.

## 22. `.claude-plugin/marketplace.json` was added alongside `plugin.json`.

A single-plugin repo can carry both: `plugin.json` describes the plugin,
`marketplace.json` at the repo root lists it with `"source": "./"`. This is
what makes `/plugin marketplace add terranicgerald/lemonake` followed by
`/plugin install lemonake` work without a clone. It does not install the
Python package, only the hook and the skill; the CLI the skill shells out to
still needs the `npx` installer or a manual `pip install` (see §21).

The first published version failed `/plugin install` outright: `author:
Invalid input: expected object, received string`. The per-plugin `author`
field in `marketplace.json` is not the same shape as the top-level `owner`
field, and it is not the same shape as `plugin.json`'s own `author`, which is
already an object — a plain string author name, valid in some other plugin
manifest shape, is not valid here. Fixed to the `{name, email, url}` object.
This was only caught because a real `/plugin install` was attempted against
the pushed repo; nothing in the test suite parses `marketplace.json` at all,
since it has no schema file the way `concept.schema.json` does for concepts.
