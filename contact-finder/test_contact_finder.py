"""Unit tests for the Contact Finder slice.

Run:  python -m unittest -v   (from this directory)
Covers the behaviours the challenge specifically asks us to handle:
  * agreement raises confidence; single weak source stays low
  * generic mailboxes are never promoted to a person
  * conflicting identities are distrusted
  * no channel / no provider -> cannot verify (not actionable)
  * below-threshold rows blank the channel and flag review (no fabrication)
  * every emitted contact is attributable to >=1 source_url (provenance)
"""

import unittest

import contact_finder as cf


class NameAndEmailHelpers(unittest.TestCase):
    def test_nickname_and_initial_agreement(self):
        self.assertTrue(cf.names_agree("Robert Kowalski", "Bob Kowalski"))
        self.assertTrue(cf.names_agree("Sean Murphy", "S. Murphy"))
        self.assertTrue(cf.names_agree("Dr. Emily Hart", "Emily Hart"))

    def test_different_people_do_not_agree(self):
        self.assertFalse(cf.names_agree("Tina Alvarez", "Marcus Webb"))
        self.assertFalse(cf.names_agree("Karen Liu", "Maria Gomez"))

    def test_generic_mailbox_detection(self):
        for g in ["info@x.com", "sales@x.co", "office@x.io", "billing@x.com"]:
            self.assertTrue(cf.is_generic_email(g), g)
        for p in ["d.ortega@x.com", "karen@x.com", "emily.hart@x.com"]:
            self.assertFalse(cf.is_generic_email(p), p)

    def test_email_matches_person(self):
        self.assertTrue(cf.email_matches_person("d.ortega@x.com", "Daniel Ortega"))
        self.assertTrue(cf.email_matches_person("karen@x.com", "Karen Liu"))
        self.assertFalse(cf.email_matches_person("info@x.com", "Daniel Ortega"))


class Resolution(unittest.TestCase):
    def test_three_sources_agree_is_actionable_and_traceable(self):
        r = cf.resolve_company("Pioneer", {
            "registry": {"name": "Maria Gomez", "role": "President", "source_url": "mock://r"},
            "listing": {"name": "Maria Gomez", "phone": "+1-208-555-0175", "source_url": "mock://l"},
            "enrichment": {"email": "maria@pioneer.com", "phone": "+1-208-555-0175",
                           "provider_confidence": 88, "source_url": "mock://e"},
        })
        self.assertFalse(r.needs_human_review)
        self.assertGreaterEqual(r.confidence_score, cf.CONFIDENCE_THRESHOLD)
        self.assertEqual(r.contact_email_or_phone, "maria@pioneer.com")
        self.assertEqual(r.contact_name, "Maria Gomez")
        # provenance: contact attributable to all three sources
        self.assertEqual(r.source.count("mock://"), 3)

    def test_single_weak_enrichment_guess_goes_to_review_blank(self):
        r = cf.resolve_company("Riverside", {
            "enrichment": {"email": "info@riverside.biz", "phone": None,
                           "provider_confidence": 41, "source_url": "mock://e"},
        })
        self.assertTrue(r.needs_human_review)
        self.assertLess(r.confidence_score, cf.CONFIDENCE_THRESHOLD)
        self.assertEqual(r.contact_email_or_phone, "")          # blanked, not fabricated

    def test_conflicting_names_are_distrusted(self):
        r = cf.resolve_company("Coastal", {
            "registry": {"name": "Tina Alvarez", "role": "Manager", "source_url": "mock://r"},
            "listing": {"name": "Marcus Webb", "phone": "+1-941-555-0146", "source_url": "mock://l"},
        })
        self.assertTrue(r.needs_human_review)
        self.assertEqual(r.contact_email_or_phone, "")

    def test_no_provider_is_cannot_verify(self):
        r = cf.resolve_company("Ghost Co", {})
        self.assertTrue(r.needs_human_review)
        self.assertEqual(r.confidence_score, 0)
        self.assertEqual(r.contact_name, "")
        self.assertEqual(r.contact_email_or_phone, "")
        self.assertEqual(r.source, "")

    def test_name_known_but_no_channel_is_not_actionable(self):
        # registry knows the registered agent but there is no email/phone to use
        r = cf.resolve_company("Northgate", {
            "registry": {"name": "Thomas Reed", "role": "Registered Agent", "source_url": "mock://r"},
        })
        self.assertTrue(r.needs_human_review)
        self.assertLessEqual(r.confidence_score, 30)
        self.assertEqual(r.contact_email_or_phone, "")

    def test_generic_mailbox_not_promoted_to_person(self):
        r = cf.resolve_company("Summit", {
            "enrichment": {"email": "contact@summit.io", "phone": None,
                           "provider_confidence": 38, "source_url": "mock://e"},
        })
        self.assertTrue(r.needs_human_review)
        self.assertEqual(r.contact_name, "")                    # no person invented


class EndToEndAgainstRealMocks(unittest.TestCase):
    """Run the actual fixtures and assert the invariants hold for every row."""

    @classmethod
    def setUpClass(cls):
        cls.results = cf.run(cf.COMPANIES_CSV, cf.MOCKS_JSON)

    def test_every_row_emitted(self):
        self.assertEqual(len(self.results), 30)

    def test_actionable_rows_have_traceable_contact(self):
        for r in self.results:
            if not r.needs_human_review:
                self.assertNotEqual(r.contact_email_or_phone, "", r.company_name)
                self.assertTrue(r.source.startswith("mock://"), r.company_name)
                self.assertGreaterEqual(r.confidence_score, cf.CONFIDENCE_THRESHOLD)

    def test_review_rows_never_emit_a_channel(self):
        for r in self.results:
            if r.needs_human_review:
                self.assertEqual(r.contact_email_or_phone, "", r.company_name)

    def test_precision_first_meaningful_review_rate(self):
        review = [r for r in self.results if r.needs_human_review]
        # 12 companies are intentionally absent + several weak/conflicting rows
        self.assertGreaterEqual(len(review), 12)


if __name__ == "__main__":
    unittest.main(verbosity=2)
