# ABOUT

## Why this role
AI-native engineering is less about writing more code and more about judgment under
ambiguity — deciding what *not* to build, and being honest about what you can't verify.
This problem (reaching the right decision-maker from almost no data, where a wrong
contact is a compliance incident, not just noise) is exactly that kind of problem, and
the plan-first framing matches how I actually like to work.

## How you work with AI tools
I used Claude Code for this challenge. How I direct it:
- **I own the plan and the contract.** I wrote `PLAN.md` and the scoring model's intent
  myself, then had the model implement against it. I treated the clarifications as the
  source of truth and made it adapt the build (persona order, threshold) to match.
- **I trust the model on mechanics, override it on judgment.** Boilerplate (CSV/JSON IO,
  name-normalization, test scaffolding) — let it run. Anything touching confidence,
  provenance, or "should this row be auto-actioned" — I decided and kept explainable.
- **I verify, not assume.** Every scoring decision is printed by `--explain` and pinned
  by unit tests, so I could check the model's output against my hand-computed expectations
  for the trap rows (conflicting names, generic mailboxes, no-channel owners).

## Your last project (structured)
<!-- Swap in a real prior project if you prefer; below is grounded in THIS challenge. -->
- **One ambiguity I faced and how I resolved it:** what to do with a below-threshold row
  where a *real, sourced* owner name exists but no trustworthy channel (Harbor Light).
  I blanked the contact channel as required but kept the provenance-backed name for the
  human reviewer, and documented the call rather than silently picking one.
- **One tradeoff I made and why:** precision over recall — only 8/30 rows are auto-actionable.
  In collections, a confidently-wrong contact costs far more than a miss, so I tuned the
  model conservative and let the review pile be large on purpose.
- **One mistake I made and what I changed:** my Stage-A plan defaulted to *owner-first*
  persona ranking; the clarifications said *AP-first*. I changed the persona weights in the
  build instead of leaving the plan's assumption in place.
- **One review comment that made you change your mind:** <!-- TODO: a real one from your history -->

## Anything you'd improve about THIS challenge or our CLAUDE.md
- The repo ships on `master` with no commits, but `CLAUDE.md` says "primary branch is `main`."
  A one-line note (or shipping it on `main`) would remove a small ambiguity at the very start.
- `CLAUDE.md` is Laravel-specific while the live challenge is language-agnostic; a short banner
  saying "ignore the stack rules for the Contact Finder" would save candidates a double-take.
