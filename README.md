# lemonake

Your coding agent writes a lot of code very fast. lemonake reads it as it lands
and tells you when it shipped something exploitable.

```
$ lemonake security

┌─ lemonake · security · Security Scan ────────────────────────────────┐
│                                                                      │
│ 5 findings across 1 scanned file(s).                                 │
│                                                                      │
│ HIGH Hardcoded Secret api.py:5 sk-live-4eC39HqLyjWDarjtT1zdp7dc      │
│                                                                      │
│ HIGH Token Randomness api.py:10 def make_token(): return             │
│ str(random.randint(                                                  │
│                                                                      │
│ HIGH SQL Injection api.py:16 .execute(f"                             │
│                                                                      │
│ HIGH Password Storage api.py:7 def hash_password(p): return          │
│ hashlib.md5(                                                         │
│                                                                      │
│ MEDIUM Debug Mode api.py:4 DEBUG"] = True                            │
│                                                                      │
└──────────────────────────────────────────────────────────────────────┘
```

It scans the files changed in this session against eight classes of
vulnerability: SQL injection, hardcoded credentials, missing authorization on
writes, debug mode in deployable config, permissive CORS with credentials,
unvalidated input reaching a path or a shell, fast hashes on passwords, and
predictable tokens.

It reports what matched and where. It does not tell you the code is safe when
nothing matches, because that is not what a fixed list of patterns can know.

Python, JavaScript and TypeScript.

## The other half

While you work, lemonake watches what the agent does and occasionally explains
one thing it just did:

```
┌─ lemonake · security · SQL Injection ────────────────────────────────┐
│                                                                      │
│ The query in api.py:16 is built with an f-string, so whatever        │
│ arrives in q becomes part of the SQL text itself. A value of         │
│ ' OR 1=1 -- returns every row in posts.                              │
│                                                                      │
│ Pass q as a parameter instead. The driver sends the value on a       │
│ separate channel and the database never parses it as query           │
│ structure.                                                           │
│                                                                      │
└──────────────────────────────────────────────────────────────────────┘
```

Four kinds of thing get explained:

| | fires when |
|---|---|
| **security** | the agent shipped something exploitable, or used the safe construct where the unsafe one is common |
| **decision** | the agent made a choice that had a real alternative |
| **theorem** | a named result in computer science actually constrains the code |
| **vision** | the project structure crossed a threshold |

Six lessons per session, by default. Security findings are exempt from that
budget; everything else competes for it. Theorems are capped at two, and the
project-level observations at one.

The budget is the feature. A tool that explains everything gets ignored within a
day, and then it cannot tell you the one thing that mattered. If a lesson is not
worth spending one of six slots on, you should not see it.

## Install

**One command**, no clone, no manual pip install:

```bash
npx github:terranicgerald/lemonake
```

This creates a private virtualenv at `~/.local/share/lemonake/venv` (most
distros mark the system Python externally-managed and refuse a bare `pip
install`), installs lemonake into it, writes the plugin bundle to
`~/.claude/plugins/lemonake`, and links a `lemonake` command into
`~/.local/bin`. Nothing is written outside those three locations, and no shell
profile is edited. Restart Claude Code afterward. Requires Node 16+ (for the
installer itself) and Python 3.11+.

**Through the plugin marketplace**, if you would rather use Claude Code's own
mechanism and skip the Python install:

```
/plugin marketplace add terranicgerald/lemonake
/plugin install lemonake
```

This registers the hook and the skill. The `lemonake` CLI itself still needs
`pip install`, since the skill shells out to it to render lessons — either run
the `npx` command above once, or `pip install -e ~/.claude/plugins/lemonake`
after a manual clone.

**As a plugin, cloned by hand**:

```bash
git clone https://github.com/terranicgerald/lemonake ~/.claude/plugins/lemonake
pip install -e ~/.claude/plugins/lemonake
```

The plugin bundle registers the `PostToolUse` hook and the `/lemonake` skill.
Restart Claude Code.

**Manually**, if you would rather not use a plugin. Clone and install as above,
then add to `~/.claude/settings.json`:

```json
{
  "hooks": {
    "PostToolUse": [
      {
        "matcher": "Edit|Write|MultiEdit|NotebookEdit|Bash",
        "hooks": [
          {
            "type": "command",
            "command": "python3 /path/to/lemonake/hooks/post_tool_use.py",
            "timeout": 5
          }
        ]
      }
    ]
  }
}
```

and link the skill so Claude Code can find it:

```bash
ln -s /path/to/lemonake/skills/lemonake ~/.claude/skills/lemonake
```

Requires Python 3.11 or newer.

## Commands

| | |
|---|---|
| `/lemonake` | budget, caps, what has been taught this session |
| `/lemonake security` | scan changed files, report every finding |
| `/lemonake why` | go deeper on the last lesson |
| `/lemonake explain <topic>` | ask for a specific concept |
| `/lemonake off` | silence for the rest of the session |
| `/lemonake on` | explain everything, budget raised to 15 |
| `/lemonake auto` | back to normal |
| `/lemonake reset` | clear session state |

## How it works

Three phases, and the split between them is the whole design.

**1. The gate.** A `PostToolUse` hook runs after every edit. It is pure Python
with no model in the loop: tool in scope, real change, file in scope, pattern
match, not already taught, past the cooldown, within budget. Almost everything
stops here. When something does get through, the hook injects a request for a
lesson into the agent's context.

**2. The model writes the lesson.** It gets the concept's constraints, the code
that matched, and two lists: claims it may assert freely, and things it must not
say. It returns a title and two or three paragraphs as JSON. It can also decline,
and it is told to decline freely, because the pattern that fired is a regex and
regexes do not understand code.

**3. The renderer draws the box.** The model never produces a box-drawing
character. It produces JSON. `render.py` is the only module in the codebase
allowed to emit one, and it measures every line in display columns rather than
characters, so CJK text, emoji in a filename and combining marks all stay
aligned.

Between phases 2 and 3 sits the validator, which rejects the lesson rather than
rendering it if it is too long, if it lacks grounding in a specific file and
line, if it contains a figure the concept forbids, or if it narrates a decision
nobody observed. A rejected lesson shows nothing at all.

### Concepts are data

Each of the 28 concepts is a YAML file holding constraints, not prose:

```yaml
must_be_true:
  - String interpolation puts user input into the query text itself.
  - Parameters keep query structure and values on separate channels.
do_not_say:
  - Any specific figure about attack frequency, breach cost, or record counts.
  - Any claim about what the agent decided, considered, chose, or avoided.
  - That an ORM makes injection impossible.
```

`must_be_true` is the accuracy floor and `do_not_say` is the ceiling. The model
writes to the actual code in between. Adding a concept means adding a file.

## Two things it will not do

**It will not invent a number.** No latencies, no benchmarks, no percentages, no
breach statistics. Every concept carries a rule forbidding them, and the
validator drops any lesson containing a figure where the concept forbids one.

**It will not tell you the agent made a good decision.** Nothing in the system
observes anyone deciding anything; the gate saw code. A lesson claiming the
agent avoided a mistake is asserting a counterfactual it cannot check, so words
like "chose", "avoided" and "correctly" are rejected outright. Lessons describe
what the code does and what would break it.

## Development

```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest
```

`LEMONAKE_DEBUG=1` prints the reason for every drop and every rejected lesson,
which is the fastest way to understand why you are not seeing a box.

`LEMONAKE_WIDTH`, `LEMONAKE_ASCII=1` and `LEMONAKE_DISABLE=1` control rendering
width, charset and whether the hook runs at all. `LEMONAKE_STATE_DIR` moves the
session state; `LEMONAKE_PACKAGING_TESTS=1` enables the wheel install test,
which builds and installs a real wheel and takes a few seconds.

Nothing leaves your machine. Session state lives in
`~/.local/state/lemonake/`, never in your project, and records counters and the
paths changed this session. `lemonake reset` clears it.

[CONTRIBUTING.md](CONTRIBUTING.md) covers adding a concept, which is the
extension point: a YAML file, a firing fixture, and the near-miss that proves it
stays quiet. [DECISIONS.md](DECISIONS.md) records what was built differently
from the spec and why, including what is still open.

MIT licensed.
