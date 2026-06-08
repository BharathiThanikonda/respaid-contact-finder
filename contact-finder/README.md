# Contact Finder — Stage B slice

A minimal, dependency-free Python slice that takes `challenge/data/companies.csv`,
queries the three **mock** providers in `challenge/mocks/`, and emits one
decision-maker contact per company with an explainable confidence score, full
provenance, and an honest `needs_human_review` flag.

No real APIs, no scraping — only the canned fixtures, exactly as the challenge requires.

## Run

```bash
cd contact-finder
python contact_finder.py            # writes output/contacts.csv + prints a summary
python contact_finder.py --explain  # also prints the scoring trail per company
python -m unittest -v               # 14 tests
```

Output columns (per the spec): `company_name, contact_name, contact_role,
contact_email_or_phone, confidence_score, source, needs_human_review`.

## How this follows PLAN.md

The pipeline is the one from `PLAN.md`: **ingest → entity → provider fan-out →
merge/dedupe → score & select persona → emit**. Each mock is treated as an
*independently fallible* source and the core signal is **cross-source agreement**.

## How it adapted to CLARIFICATIONS.md

| Clarification | What changed in the build |
|---|---|
| Persona order: **AP → owner → CFO → office manager** | `PERSONA_RULES` ranks AP highest; my plan had defaulted owner-first. |
| **Precision over recall**; high review-rate is GOOD | Conservative scoring; only 8/30 pass — the other 22 (incl. 12 intentionally-absent rows) go to review. |
| **Threshold = 70**, `<70` → `contact_email_or_phone=""` + review | Exact gate in `resolve_company`; channel is blanked, never faked. |
| Confidence must be **explainable** | Additive model; `--explain` prints every `+pts` reason per row. |
| **Provenance** for every value | Every emitted contact carries the contributing `mock://…` `source_url`s; tests assert it. |

## Confidence model (0–100, explainable)

Additive, then clamped; capped at 30 when there is no email/phone (not actionable):

- **Identity** — +40 two sources agree on the person · +15 one source names them · **−20 sources name different people**.
- **Channel** — +25 personal email · +8 generic/role mailbox (shared inbox, never promoted to a person) · +12 phone.
- **Name↔email** — +10 when a personal email's local-part matches the named person.
- **Provider self-confidence** — `enrichment.provider_confidence × 0.20` (secondary signal only).
- **Persona fit** — AP +15 · owner/founder +12 · CFO/finance +12 · office manager +6 · *registered agent / unknown +0*.

## How the trap rows are handled

| Company | Outcome | Why |
|---|---|---|
| Cedar Ridge / Pioneer / Brookside / Ironclad | actionable, 100 | three sources agree + personal email + persona |
| Bayview / Greenfield / Tidewater | actionable, 88–90 | owner + matching personal email |
| Lakeside | actionable, 80 | listing name "Jeff" + matching `jeff@` email + phone |
| **Harbor Light** | **review (64)** | owner confirmed by 2 sources but **no email**, phone-only → below threshold |
| **Coastal Breeze** | **review (0)** | registry "Tina Alvarez" vs listing "Marcus Webb" → identity conflict |
| Sunbelt / Riverside / Summit / Anchor / Hometown | review | single / generic-mailbox / weak `provider_confidence` |
| Northgate | review (15) | name known but **registered agent** + **no contact channel** |
| Magnolia / Maple Leaf | review | single source, no verifiable channel for a decision-maker |
| 12 absent companies | review (0) | no provider returned data → **cannot verify** |

## A deliberate judgment call

For below-threshold rows I **blank `contact_email_or_phone`** (as required) but keep the
**sourced** `contact_name`/`contact_role` *with their `source_url`s* — e.g. Harbor Light's
"Sean Murphy [Owner]". That value is never fabricated and it gives the human reviewer a
head-start. The hard-reject is about inventing precise contacts with no provenance; this is
the opposite. If you'd rather blank the whole row, it's a one-line change in `resolve_company`.
