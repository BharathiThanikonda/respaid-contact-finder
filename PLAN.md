# PLAN.md — Contact Finder

> Stage A. Written and committed **before** reading `CLARIFICATIONS.md` or any mock.
> Input per row is only `company_name` + `mailing_address`. Goal: reach the right
> decision-maker (owner / CFO / AP manager / office manager) to drive payment.

## Architecture

A batch pipeline of small, independently-testable stages. Each company flows through:

```
companies.csv
  → 1. Ingest & Normalize       (parse rows, clean names, standardize address)
  → 2. Entity Resolution        (build a stable key; is this THE business at THAT address?)
  → 3. Provider Fan-out         (query N enrichment sources in parallel, per company)
  → 4. Candidate Merge & Dedupe (collapse contacts across providers into people)
  → 5. Score & Select Persona   (confidence + decision-maker fit → one best contact)
  → 6. Emit                     (row + contact_name/role/channel/confidence/source/needs_human_review)
```

Design properties:
- **Provider interface is uniform.** Every source implements `lookup(company) -> [Candidate]`,
  so adding/removing a source is a config change, not a rewrite. In Stage B these are the mocks.
- **Each `Candidate` carries its own raw fields + the provider id + a fetch timestamp** so
  provenance survives all the way to output (stage 6 never invents a field with no origin).
- **Idempotent & cacheable** by entity key — re-running 1,000 rows shouldn't re-hit providers.
- **In production** stages 3–5 run as queued, rate-limited jobs; here a sequential/parallel
  batch runner is enough. The *shape* matters more than the runtime.

## Sources & strategy

No single source is sufficient; the **signal is cross-source agreement**, so I'd combine
sources that fail in *different* ways:

| Source kind | Gives | How it fails |
|---|---|---|
| Business registry / Sec. of State filing | Legal owner, registered agent | Often no email/phone; can be stale (sold business) |
| B2B enrichment API (Clearbit/ZoomInfo-style) | Email, phone, title | Weak on micro-businesses; sometimes returns generic `info@` or guesses |
| Company website / Google Business Profile | Role, generic mailbox, phone | Mailbox is generic, not a person; may be a marketing agency's contact |
| Professional network (LinkedIn-style) | Person + accurate title | Often no reachable channel attached |
| Email/phone verification service | Deliverability of a channel | Verifies the channel, not that it's the right person |

Strategy: registries/networks anchor **who** the decision-maker is; enrichment/website give a
**channel**; verification + entity-match decide whether I *believe* it. A named person confirmed
by two independent sources at the matching address beats a single slick API hit every time.

## Quality

- **Dedupe.** Normalize before comparing: email → lowercase + strip `+tag`; phone → E.164;
  name → casefold + nickname map. Cluster candidates by normalized channel and by
  (person, company-entity); merge clusters, keeping all provenance.
- **Confidence score (0–100), my logic.** Weighted sum, then capped:
  1. **Source agreement** — # of *independent* sources corroborating the value (biggest factor).
  2. **Source reliability prior** — registry/verified > enrichment > raw website scrape.
  3. **Channel verification** — verified-deliverable email/phone > unverified.
  4. **Persona fit** — owner/CFO/AP manager > office manager > generic role.
  5. **Entity-match strength** — name **and** address corroborated > name-only.
  Penalties: generic mailbox (`info@`, `sales@`) capped well below a named person; a single
  low-reliability source is hard-capped so it can never look "confident."
- **Provenance.** Every emitted value records which provider(s) + raw record + timestamp.
  No value ships without a traceable origin.
- **"Cannot verify" is a first-class outcome,** not a blank. If nothing clears entity-match,
  or only a generic mailbox exists, or the best candidate is below threshold → emit the row
  with `needs_human_review = true` and **do not fabricate a specific person**.
- **False-positive risk.** The worst outcome is a real-looking contact attached to the *wrong*
  person/company (in collections that's a compliance incident, not just noise). Mitigations:
  require address corroboration for high confidence, prefer agreement, never promote a generic
  mailbox to a named person, keep the threshold conservative.

## Privacy / compliance

- **Will:** use legitimately-sourced **business** contact data in a B2B context; respect each
  provider's ToS / `robots.txt`; honor suppression & opt-out lists; store provenance + purpose;
  prefer official business channels; assume debt-collection constraints apply (e.g. FDCPA-style:
  no disclosure of the debt to third parties, time-of-contact limits).
- **Will NOT:** scrape sources that forbid it; harvest personal/home contact info; **guess or
  pattern-generate emails** and present them as found/verified; use personal channels when a
  business channel exists; retain data beyond its purpose.

## Clarifying questions

1. **Who counts as the "right" decision-maker, and is there a fallback order — and is a
   role-specific shared mailbox (e.g. `ap@company.com`) an acceptable hit or only a named person?**
   - *Why it matters:* defines persona scoring and what even counts as a success.
   - *Default if unanswered:* rank owner > CFO > AP manager > office manager; accept a
     *role-specific* shared mailbox (not `info@`) at reduced confidence over a named non-decision-maker.
   - *What changes:* the persona weighting in scoring and whether shared mailboxes pass at all.

2. **What's the confidence threshold for "auto-actionable" vs "needs human review," and how
   asymmetric is the cost of a false positive vs a miss?**
   - *Why it matters:* sets the threshold and the entire conservative-vs-aggressive posture.
   - *Default if unanswered:* threshold 70/100; treat a false positive (wrong person, in
     collections) as far costlier than a miss → bias conservative, no single-weak-source passes.
   - *What changes:* the numeric threshold, whether single-source hits are allowed, generic-mailbox policy.

3. **Which channels can we actually action, and what compliance regime applies (debt-collection
   rules, email vs phone, may we use an AP shared mailbox)?**
   - *Why it matters:* a contact we can't legally or operationally use is worthless, however confident.
   - *Default if unanswered:* email-first, business channels only, assume FDCPA-style limits
     (no third-party debt disclosure).
   - *What changes:* which channel type I prioritize/verify and what I put in `contact_email_or_phone`.

4. **Is the goal maximum coverage of the ~1,000 accounts, or maximum precision on the subset we
   *can* confidently reach?**
   - *Why it matters:* trades off recall against false-positive rate and shapes the threshold.
   - *Default if unanswered:* precision over coverage — a smaller, trustworthy list beats a
     large list that burns goodwill/compliance on wrong contacts.
   - *What changes:* the threshold and how aggressively I accept low-corroboration candidates.
