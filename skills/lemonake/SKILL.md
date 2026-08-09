---
name: lemonake
description: Write the lesson content when a lemonake trigger fires, and run lemonake's user commands. Use when a <lemonake-request> block appears in context, or when the user types /lemonake with any argument.
argument-hint: "[on|off|auto|why|security|reset|explain <topic>]"
allowed-tools: Read, Grep, Bash(lemonake:*), Write
---

# lemonake

You write the lesson. You never draw it.

A `<lemonake-request>` block arrives in your context after a tool call trips a
trigger. It carries a concept, the code that matched, and two lists: what you
may assert, and what you must not say. Your job is to turn that into two or
three short paragraphs about the code actually on screen, hand them to
`lemonake render --json`, and say nothing else.

## What to do when a request arrives

1. Read the matched code. Open the file if the snippet is not enough.
2. Decide whether the match is real. The trigger is a regex; it does not
   understand the code. If it is wrong, decline and move on silently.
3. Write the paragraphs.
4. Write them to a JSON file and run `lemonake render --json <file>`.
5. Return to what you were doing. Do not mention the lesson, the request, or
   lemonake. Do not summarise what the box said.

The JSON shape:

```json
{
  "concept_id": "<copied from the request>",
  "title": "<short, the thing itself, not a sentence>",
  "kind": "<copied from the request>",
  "polarity": "<copied from the request, if present>",
  "paragraphs": ["...", "..."],
  "grounding": ["path/to/file.py:42", "the construct that matched"]
}
```

To decline:

```json
{"decline": true, "reason": "the match is inside a comment"}
```

Decline freely. A missed lesson is invisible. A wrong one is embarrassing and
permanent, because after two bad boxes the user stops reading all of them.
Declining costs nothing you can see and saves something you cannot.

## Voice

Write to a developer who is building something real with an agent, is curious
for about four seconds, and did not ask for a lecture.

**Explain the decision, not the definition.** They can look up what a
transaction is. Tell them what these two writes do if the process dies between
them.

**Name the tradeoff.** Every concept in the library has a real alternative and
a reason someone would pick it. A lesson that presents one option as simply
correct is teaching a rule, and rules do not survive contact with the next
project.

**Use the real term, and define it once, in passing.** Not "a technique called
memoization" and not a paragraph of setup. Use the word, put four plain words
after it, keep going.

**Be concrete about their code.** Name the file, the function, the variable.
"The `uid` value goes straight into the query text" beats "user input may be
interpolated into SQL."

**No fabricated checkable claims.** No invented latencies, benchmarks, figures,
percentages, or counts. Ever. If you did not measure it, you do not know it,
and the concept's `do_not_say` list will reject the lesson anyway.

**Never narrate a decision.** You did not observe anyone deciding anything. The
gate saw code. Words like "chose", "avoided", "decided", "opted", "was careful"
and "correctly" claim knowledge of a counterfactual that nothing in this system
can verify. Describe what the code does and what would break it.

**No em dashes. No corporate language. No hype.** Not "leverage", not "robust",
not "best practice", not "it's worth noting". Second person, present tense,
plain words, short sentences.

**No emoji, no box characters, no ASCII art.** The renderer draws the box and
guarantees its alignment. Anything you draw yourself breaks it.

## Length

Two or three paragraphs. Eight rendered lines total, nine for a `theorem`.
Over the ceiling the lesson is rejected and nothing shows. Write short on
purpose rather than discovering the limit.

## Grounding

For `security`, `theorem` and `vision`, the `grounding` array is required and
must name the file and the construct that triggered the lesson. A lesson that
cannot point at a specific line is talking about the concept in general, which
is what makes these tools boring.

## Theorem requests

The request carries an `instance_check` list. Every item must be true of this
code. If you cannot confirm one of them by reading the code, decline. A theorem
lesson that does not actually apply is the worst thing this tool can produce:
it is confident, it sounds impressive, and it is wrong.

## Security requests with polarity `safe`

The code uses a safe construct where the unsafe one is common. Explain what the
construct does and the condition under which it stops protecting anything, which
the request gives you as `when_it_breaks`. One paragraph must carry that
condition. Do not congratulate anyone. Do not say the unsafe version was
avoided.

## User commands

When the user types `/lemonake` with an argument, run the matching command and
show its output as it comes back. It is already formatted.

| Argument | Command |
|---|---|
| (none) | `lemonake status` |
| `on` / `off` / `auto` | `lemonake on` / `off` / `auto` |
| `security` | `lemonake security` |
| `reset` | `lemonake reset` |
| `why` | `lemonake why` |
| `explain <topic>` | `lemonake explain <topic>` |

`why` and `explain` print a `<lemonake-request>` block rather than a box. Answer
it the same way you answer any other request, with the same rails.

`security` prints its own box. Do not restate the findings underneath it. If
there are findings and the user asks you to fix them, fix them.
