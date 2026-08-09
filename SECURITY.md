# Security

## What lemonake is and is not

lemonake matches a fixed list of regular expressions against code your agent
just wrote. It is not a security audit, and it does not attempt to be complete.

**A clean scan means no pattern fired. It does not mean the code is safe.** The
tool says so in its own output, and any wrapper around it should preserve that.
Do not use `lemonake security` as a release gate on the assumption that a zero
exit code means anything about code it has no pattern for.

## Reporting a vulnerability in lemonake itself

Email signleft66@gmail.com. Please do not open a public issue for anything
exploitable.

Things worth reporting:

- A regex in `concepts/` that can be made to backtrack catastrophically. There
  is a 50ms alarm guard in `patterns.py`, but it relies on `signal.setitimer`
  and does not exist on Windows, so a pathological pattern is a real denial of
  service there.
- Any path by which lemonake writes outside the user's state directory or reads
  a file the hook was not handed.
- Anything that causes a lesson to render content the validator was supposed to
  reject.

## What lemonake does with your code

Everything runs locally. There are no network calls, no telemetry, and no
uploads. The hook reads the tool payload Claude Code hands it and, for some
checks, the file that was just edited.

Session state is written to `$XDG_STATE_HOME/lemonake/` (or
`~/.local/state/lemonake/`), never inside your project. It records the session
id, counters, and the paths of files changed this session. Delete it freely; it
is scratch. `lemonake reset` clears it.

The parsed concept library is cached under `$XDG_CACHE_HOME/lemonake/`. It is
regenerated whenever any concept file changes.
