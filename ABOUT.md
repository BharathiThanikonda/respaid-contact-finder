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

## Your last project — multimodal RAG platform @ Texas Tech
A retrieval platform serving 10,000+ users across 4 enterprise knowledge bases.

- **One ambiguity I faced and how I resolved it:** It wasn't clear whether to build a
  single monolithic retrieval pipeline or separate agents per knowledge base. At 4 KBs
  and 10k+ users, the wrong call meant either bottlenecked throughput or an
  unmaintainable tangle of special-case logic. I resolved it by optimizing for
  independent scaling and failure isolation per domain rather than a single hot path.

- **One tradeoff I made and why:** I chose a LangGraph multi-agent architecture — a
  router agent classifies intent and delegates to specialized sub-agents — over a single
  chain. This added orchestration complexity up front but unlocked independent scaling
  per domain and cleaner failure isolation. The cost: more graph state to manage and
  harder local debugging.

- **One mistake I made and what I changed:** I skipped semantic caching at first,
  assuming pgvector embedding lookups were fast enough. Under load, the real bottleneck
  was LLM round-trips. Adding Redis with vector-similarity matching cut latency 55% and
  LLM cost 40%. The lesson: profile the actual bottleneck *before* scaling ingestion, not
  after.

- **One review comment that changed my mind:** A reviewer flagged that my ingestion
  pipeline wasn't idempotent — re-running it on unchanged documents would generate
  duplicate embeddings in pgvector. I'd treated ingestion as a one-shot process rather
  than an operational concern. I added document-hash dedup before upsert, which later
  saved us from a double-indexing incident during a scheduled re-crawl. It changed how I
  think about *every* pipeline now: idempotency is a first-class requirement, not a nice-to-have.

## Anything you'd improve about THIS challenge or your CLAUDE.md
- The repo ships on `master` with no commits, but `CLAUDE.md` says "primary branch is `main`."
  A one-line note (or shipping it on `main`) would remove a small ambiguity at the very start.
- `CLAUDE.md` is Laravel-specific while the live challenge is language-agnostic; a short banner
  saying "ignore the stack rules for the Contact Finder" would save candidates a double-take.
