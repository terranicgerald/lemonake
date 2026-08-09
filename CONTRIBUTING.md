# Contributing

The most useful contribution is a concept file. That is the extension point the
whole design is built around: concepts are data, and adding one means adding a
YAML file and two fixtures, not touching Python.

```bash
git clone https://github.com/terranicgerald/lemonake
cd lemonake
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest
```

## Adding a concept

A concept file lives in `concepts/<type>/<id>.yaml`, where the directory and the
declared `type` must agree and the filename must match the `id`. The four types
are `security`, `decision`, `theorem` and `vision`.

Two fields carry the weight:

- **`must_be_true`** is the accuracy floor: claims the model may assert without
  checking anything.
- **`do_not_say`** is the ceiling. It is not a style guide. Every concept must
  forbid invented figures and must forbid claims about what the agent decided,
  and `tests/test_concepts.py` fails the build if either is missing.

Why the second one: nothing in lemonake observes anyone deciding anything. The
gate saw code. A lesson saying the agent *avoided* a mistake asserts a
counterfactual no part of the system can check, so `chose`, `avoided`,
`correctly` and their neighbours are rejected outright by the validator.

`security` concepts carry a polarity. `found` fires on the vulnerable pattern;
`safe` fires on the protective construct. Both live in the same file, because
the warning and the explanation are one concept. **Omit the `safe` block if you
cannot write a trigger whose match genuinely implies the protection holds** — a
`safe` trigger satisfiable by still-vulnerable code tells the reader they are
protected when they are not, which is worse than saying nothing.
`missing-authorization` and `unvalidated-input-sink` ship without one for
exactly this reason.

## Every new trigger needs both directions

Precision over recall, always. A missed lesson is invisible; a wrong one is
permanent, because a user who sees two bad boxes stops reading all of them.

So a pull request adding a trigger must add:

1. A **firing fixture** in `tests/fixtures/diffs/firing_*.<ext>` and its entry in
   `EXPECTED` in `tests/test_gate.py`, proving the pattern catches the thing.
2. **Silence evidence** — either an `ordinary_*` fixture of realistic code in the
   same language, or an entry in `JS_MUST_STAY_SILENT` at the bottom of
   `tests/test_gate.py`. Write the near-miss that worries you most: the ordinary
   code that looks like the vulnerable shape without being it.

Before opening the PR, run the library over real code you did not write, then
over lemonake's own source. Every precision bug found so far was found that way
and none of them were found by reading the regex.

If a pattern cannot be made precise, do not ship it. Twenty-two concepts that
are right beat twenty-six with four noisy ones, and `DECISIONS.md` is where the
omission gets recorded.

## Voice

Lessons are written by the model, but the constraints you write shape them.
Explain the decision, not the definition. Name the tradeoff. Use the real term.
No invented numbers, no em dashes, no emoji, no box-drawing characters anywhere
outside `render.py`.

## Running everything

```bash
.venv/bin/python -m pytest                                    # 380 tests, under 2s
LEMONAKE_PACKAGING_TESTS=1 .venv/bin/python -m pytest tests/test_packaging.py
LEMONAKE_DEBUG=1 lemonake security path/to/file.py            # why something did or did not fire
```

`LEMONAKE_DEBUG=1` prints the reason for every gate drop and every rejected
lesson. It is the fastest way to understand a pattern's behaviour, and the log
it produces is what Stage 5 of the roadmap needs: real data on which concepts
fire noisily in practice.
