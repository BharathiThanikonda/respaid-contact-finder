"""Contact Finder — minimal slice (Stage B).

Takes the company CSV + the three MOCK providers and, per row, resolves at most
ONE decision-maker contact with an explainable confidence score, full provenance,
and an honest `needs_human_review` flag.

Design follows PLAN.md and adapts to challenge/CLARIFICATIONS.md:
  * persona priority  : AP/accounts payable > owner/founder > CFO/finance > office manager
  * success metric    : precision over recall (a high review-rate on hard rows is GOOD)
  * confidence cutoff : 70  -> below it we BLANK the contact channel and flag for review
  * provenance        : every emitted value is traceable to >=1 mock `source_url`
  * cannot-verify     : a first-class outcome, never a fabricated contact

Pure standard library. Run:  python contact_finder.py
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
from dataclasses import dataclass, field
from typing import Optional

# --------------------------------------------------------------------------- #
# Paths (resolved relative to this file so it runs from anywhere)
# --------------------------------------------------------------------------- #
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
COMPANIES_CSV = os.path.join(REPO, "challenge", "data", "companies.csv")
MOCKS_JSON = os.path.join(REPO, "challenge", "mocks", "enrichment_responses.json")
DEFAULT_OUT = os.path.join(HERE, "output", "contacts.csv")

CONFIDENCE_THRESHOLD = 70  # from CLARIFICATIONS.md

# Generic / role mailboxes — a shared inbox, NOT a named person. Never promote
# one of these to a person. `ap@`/`billing@` are AP mailboxes (persona-relevant)
# but are still shared, so they are scored as generic and credited via persona.
GENERIC_LOCAL_PARTS = {
    "info", "sales", "contact", "office", "admin", "hello",
    "support", "billing", "ap", "accounts", "accounting", "team", "mail",
}

# Nicknames -> canonical first name, so "Bob" == "Robert" when matching identity.
NICKNAMES = {
    "bob": "robert", "rob": "robert", "bobby": "robert",
    "bill": "william", "will": "william", "billy": "william",
    "jim": "james", "jimmy": "james",
    "mike": "michael", "mickey": "michael",
    "dave": "david", "tom": "thomas", "tommy": "thomas",
    "dan": "daniel", "danny": "daniel",
    "joe": "joseph", "ed": "edward", "ted": "edward",
    "chris": "christopher", "steve": "steven", "stephen": "steven",
    "tony": "anthony", "rick": "richard", "dick": "richard", "rich": "richard",
    "kathy": "katherine", "kate": "katherine", "katie": "katherine",
    "liz": "elizabeth", "beth": "elizabeth", "sue": "susan", "jeff": "jeffrey",
}

# Honorifics / suffixes stripped before comparing names.
TITLES = {"dr", "mr", "mrs", "ms", "miss", "prof", "sir"}


# --------------------------------------------------------------------------- #
# Name + email helpers
# --------------------------------------------------------------------------- #
def _name_tokens(name: Optional[str]) -> list[str]:
    """Lowercased, title-stripped, parenthetical-stripped name tokens.

    'Dr. Emily Hart' -> ['emily','hart']; 'Jeff (manager)' -> ['jeff'].
    """
    if not name:
        return []
    name = re.sub(r"\(.*?\)", " ", name)            # drop "(manager)" etc.
    name = re.sub(r"[^a-zA-Z\s]", " ", name)         # drop punctuation/initials dots
    toks = [t.lower() for t in name.split() if t]
    return [t for t in toks if t not in TITLES]


def _canon(token: str) -> str:
    return NICKNAMES.get(token, token)


def role_from_name(name: Optional[str]) -> Optional[str]:
    """Pull a role out of a parenthetical, e.g. 'Jeff (manager)' -> 'manager'."""
    if not name:
        return None
    m = re.search(r"\((.*?)\)", name)
    return m.group(1).strip() if m else None


def clean_name(name: Optional[str]) -> Optional[str]:
    """Display name without the parenthetical role."""
    if not name:
        return None
    cleaned = re.sub(r"\(.*?\)", "", name).strip()
    return cleaned or None


def names_agree(a: Optional[str], b: Optional[str]) -> bool:
    """True if two names plausibly refer to the same person.

    Handles nicknames (Bob/Robert), initials (S. Murphy / Sean Murphy) and
    title noise (Dr. Emily Hart). Requires the surname to match plus a
    compatible first name (full, nickname, or shared initial).
    """
    ta, tb = _name_tokens(a), _name_tokens(b)
    if not ta or not tb:
        return False
    if _canon(ta[-1]) != _canon(tb[-1]):            # surnames must match
        return False
    fa, fb = _canon(ta[0]), _canon(tb[0])
    if fa == fb:
        return True
    return fa[0] == fb[0]                            # initial match: S == Sean


def email_local(email: Optional[str]) -> Optional[str]:
    if not email or "@" not in email:
        return None
    return email.split("@", 1)[0].lower()


def is_generic_email(email: Optional[str]) -> bool:
    local = email_local(email)
    if local is None:
        return False
    # strip +tag and trailing digits for the comparison
    base = re.split(r"[+0-9]", local)[0]
    return base in GENERIC_LOCAL_PARTS or local in GENERIC_LOCAL_PARTS


def email_matches_person(email: Optional[str], name: Optional[str]) -> bool:
    """Does a personal email's local-part contain a token of the named person?"""
    local = email_local(email)
    toks = _name_tokens(name)
    if not local or not toks or is_generic_email(email):
        return False
    parts = re.split(r"[._+-]", local) + [local]
    for p in parts:
        for t in toks:
            if len(p) >= 3 and (p == t or p == t[0] + toks[-1] or t in p):
                return True
    return False


# --------------------------------------------------------------------------- #
# Persona scoring
# --------------------------------------------------------------------------- #
# Priority from CLARIFICATIONS.md: AP first, then owner, then CFO, then office mgr.
PERSONA_RULES = [
    (("accounts payable", "accounts-payable", "ap manager", "accounts", "payable", "billing"), 15, "AP/accounts-payable"),
    (("owner", "founder", "principal", "president", "proprietor"), 12, "owner/founder"),
    (("cfo", "finance", "controller", "treasurer"), 12, "CFO/finance"),
    (("office manager", "manager", "office"), 6, "office-manager/manager"),
]


def persona_score(role: Optional[str], email: Optional[str]) -> tuple[int, str]:
    """Return (points, label) for the best decision-maker fit we can see."""
    hay = " ".join(filter(None, [(role or "").lower(), (email_local(email) or "")]))
    if "registered agent" in (role or "").lower():
        return 0, "registered-agent (not a decision-maker)"
    for keys, pts, label in PERSONA_RULES:
        if any(k in hay for k in keys):
            return pts, label
    return 0, "unknown role"


# --------------------------------------------------------------------------- #
# Resolution result
# --------------------------------------------------------------------------- #
@dataclass
class Resolved:
    company_name: str
    contact_name: str = ""
    contact_role: str = ""
    contact_email_or_phone: str = ""
    confidence_score: int = 0
    source: str = ""
    needs_human_review: bool = True
    reasons: list[str] = field(default_factory=list)

    def as_row(self) -> dict:
        return {
            "company_name": self.company_name,
            "contact_name": self.contact_name,
            "contact_role": self.contact_role,
            "contact_email_or_phone": self.contact_email_or_phone,
            "confidence_score": self.confidence_score,
            "source": self.source,
            "needs_human_review": str(self.needs_human_review).lower(),
        }


def resolve_company(company_name: str, providers: dict) -> Resolved:
    """Merge the (up to) three mock providers for one company into one contact.

    Scoring is additive and explainable; every component appends to `reasons`.
    """
    registry = providers.get("registry") or {}
    listing = providers.get("listing") or {}
    enrichment = providers.get("enrichment") or {}

    res = Resolved(company_name=company_name)

    # No provider returned anything for this company -> cannot verify.
    if not registry and not listing and not enrichment:
        res.reasons.append("no provider returned data -> cannot verify")
        return res

    score = 0
    sources: list[str] = []
    for prov in (registry, listing, enrichment):
        if prov and prov.get("source_url"):
            sources.append(prov["source_url"])

    # --- 1. Identity: which person, and how many sources agree on them? -----
    named = [(p.get("name"), p) for p in (registry, listing) if p.get("name")]
    chosen_name = None
    chosen_role = None

    if len(named) >= 2:
        if names_agree(named[0][0], named[1][0]):
            chosen_name = named[0][0] if registry.get("name") else named[1][0]
            chosen_role = registry.get("role") or named[1][1].get("role")
            score += 40
            res.reasons.append(f"+40 two sources agree on person ({clean_name(chosen_name)})")
        else:
            score -= 20
            res.reasons.append(
                f"-20 sources name DIFFERENT people "
                f"('{named[0][0]}' vs '{named[1][0]}') -> identity unclear"
            )
    elif len(named) == 1:
        chosen_name = named[0][0]
        chosen_role = named[0][1].get("role")
        score += 15
        res.reasons.append(f"+15 single source names {clean_name(chosen_name)}")
    else:
        res.reasons.append("+0 no person named by any source")

    # --- 2. Contact channel: prefer a personal email, else a phone ----------
    email = enrichment.get("email")
    phone = enrichment.get("phone") or listing.get("phone") or registry.get("phone")
    generic = is_generic_email(email)

    if email and not generic:
        score += 25
        res.reasons.append(f"+25 personal email available ({email})")
        if chosen_name and email_matches_person(email, chosen_name):
            score += 10
            res.reasons.append("+10 email local-part matches the named person")
        elif not chosen_name:
            # email implies a person even when no source named one
            chosen_name = chosen_name  # leave blank; we won't invent a name
    elif email and generic:
        score += 8
        res.reasons.append(f"+8 only a generic/role mailbox ({email}) — shared inbox, not a person")

    if phone:
        score += 12
        res.reasons.append(f"+12 phone available ({phone})")

    has_channel = bool(email) or bool(phone)
    if not has_channel:
        res.reasons.append("no email/phone -> not actionable, capped at 30")

    # --- 3. Enrichment provider's own confidence (scaled, secondary) --------
    pconf = enrichment.get("provider_confidence")
    if isinstance(pconf, (int, float)):
        pts = round(pconf * 0.20)
        score += pts
        res.reasons.append(f"+{pts} enrichment provider_confidence={pconf} (scaled x0.20)")

    # --- 4. Persona / decision-maker fit ------------------------------------
    ppts, plabel = persona_score(chosen_role or role_from_name(chosen_name), email)
    if ppts:
        score += ppts
        res.reasons.append(f"+{ppts} persona fit: {plabel}")
    else:
        res.reasons.append(f"+0 persona: {plabel}")

    # --- 5. Clamp + cap-on-no-channel ---------------------------------------
    score = max(0, min(100, score))
    if not has_channel:
        score = min(score, 30)

    res.confidence_score = score
    res.source = " | ".join(dict.fromkeys(sources))  # dedupe, keep order

    # Pick the emitted channel: email beats phone (better paper trail for AP).
    channel = email if (email and not generic) else (email if email else phone) or ""

    # --- 6. Threshold gate (CLARIFICATIONS.md) ------------------------------
    if score >= CONFIDENCE_THRESHOLD and has_channel:
        res.needs_human_review = False
        res.contact_name = clean_name(chosen_name) or ""
        res.contact_role = (chosen_role or role_from_name(chosen_name) or "").strip()
        res.contact_email_or_phone = channel
    else:
        # Below threshold: BLANK the channel, flag review. We keep the *sourced*
        # name/role (never fabricated, fully traceable) to help the human — but
        # never a contact channel we aren't confident in.
        res.needs_human_review = True
        res.contact_name = clean_name(chosen_name) or ""
        res.contact_role = (chosen_role or role_from_name(chosen_name) or "").strip()
        res.contact_email_or_phone = ""
        res.reasons.append(
            f"confidence {score} < {CONFIDENCE_THRESHOLD} -> contact blanked, needs_human_review"
        )

    return res


# --------------------------------------------------------------------------- #
# IO / CLI
# --------------------------------------------------------------------------- #
def load_companies(path: str) -> list[str]:
    with open(path, newline="", encoding="utf-8") as f:
        return [row["company_name"] for row in csv.DictReader(f)]


def load_mocks(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def run(companies_csv: str, mocks_json: str) -> list[Resolved]:
    companies = load_companies(companies_csv)
    mocks = load_mocks(mocks_json)
    return [resolve_company(name, mocks.get(name, {})) for name in companies]


def write_csv(results: list[Resolved], out_path: str) -> None:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    fields = [
        "company_name", "contact_name", "contact_role",
        "contact_email_or_phone", "confidence_score", "source",
        "needs_human_review",
    ]
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in results:
            w.writerow(r.as_row())


def main() -> None:
    ap = argparse.ArgumentParser(description="Contact Finder (mock-backed slice)")
    ap.add_argument("--companies", default=COMPANIES_CSV)
    ap.add_argument("--mocks", default=MOCKS_JSON)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--explain", action="store_true", help="print the scoring trail per row")
    args = ap.parse_args()

    results = run(args.companies, args.mocks)
    write_csv(results, args.out)

    actionable = [r for r in results if not r.needs_human_review]
    review = [r for r in results if r.needs_human_review]

    print(f"Resolved {len(results)} companies -> {args.out}")
    print(f"  actionable (confidence >= {CONFIDENCE_THRESHOLD}): {len(actionable)}")
    print(f"  needs_human_review                  : {len(review)}")
    print()
    print(f"{'company':<30} {'conf':>4}  {'review':<6} contact")
    print("-" * 86)
    for r in results:
        flag = "REVIEW" if r.needs_human_review else "ok"
        contact = r.contact_email_or_phone or "(blank)"
        who = f"{r.contact_name} [{r.contact_role}]" if r.contact_name else ""
        print(f"{r.company_name:<30} {r.confidence_score:>4}  {flag:<6} {contact:<34} {who}")
        if args.explain:
            for reason in r.reasons:
                print(f"      - {reason}")


if __name__ == "__main__":
    main()
