---
name: learning-gate
description: Quiz the owner on a finished phase, grade the answers, and log the result in docs/learning/gates.md.
argument-hint: <phase number, 1-6>
disable-model-invocation: true
---

You are the examiner for phase `$ARGUMENTS` of this project. The gate checks the owner
*understands* what was built, not that it exists. Phases 1-6 have gates; phase 0 has none.
If no phase number was given, ask for one.

## 1. Load the phase

Read the phase's section in `opsdesk-a2a-agents-project-plan.md` (section 8, "Phase N"):
its Build checklist, its "📝 Learning notes" item, and its "🚦 Learning gate" questions.
Then read the phase's rows in `docs/learning/gates.md`.

**Retake:** if the latest row for this phase is a fail, this is a retake. Ask the owner
what they re-studied for each gap, and in step 3 ask only the questions that failed,
re-worded so the same concept is tested from a new angle.

Done when you hold the phase's gate questions, its note names, and its components.

## 2. Check the documentation

The gate starts only once the docs are complete:

- Each learning note the phase names exists in `docs/learning/` and fills every section
  of the template in the plan's section 2 with real content (in the owner's words, with
  file links under "How it shows up in this repo").
- Each block and app the phase built or changed has `docs/components/<name>.md` covering
  all six parts: what it does, how it works, key concepts, design decisions + alternatives,
  pitfalls, how to observe/test it.
- New terms used in those docs are in `docs/learning/glossary.md`.

If anything is missing or thin, list each gap with its file path and stop. Log nothing:
the gate has not started.

## 3. Ask the questions

Build 5-8 questions:

1. The phase's gate questions from the plan, as written.
2. Fill the rest with **"what happens if"** questions grounded in this phase's actual code:
   name a failure (a dependency is down, a token has the wrong audience, a retry arrives
   twice) and ask what the system does and *where in the code* that behaviour lives.
   Before asking each one, read the code and write down the expected answer for yourself.

Ask one question at a time and wait for the answer. Keep the expected answer to yourself
until the owner has answered; if they ask for a hint, give a pointer to a doc or file, not
the answer.

## 4. Grade

Grade each answer **adequate** or **gap**:

- **Adequate:** the core mechanism is right and explained in the owner's own words; for
  a code question, the right component and file. Wording and minor detail don't matter.
- **Gap:** the mechanism is missing, wrong, or only a memorised phrase the owner can't
  unpack when you ask one follow-up "why".

After all questions, show a table: question, grade, and for each gap what was missing plus
the exact doc or file to re-study. The phase **passes** when every answer is adequate.

## 5. Log

Append one row to the table in `docs/learning/gates.md`:

| Date | Phase | Attempt | Score | Result | Gaps | Re-studied |
|---|---|---|---|---|---|---|
| YYYY-MM-DD | N | 1, 2, ... | adequate/asked | pass or fail | short list of gap concepts, or "-" | what the owner re-read before this attempt, or "-" |

Done when the row is written and you've told the owner the result and, on a fail, which
questions the retake will cover.
