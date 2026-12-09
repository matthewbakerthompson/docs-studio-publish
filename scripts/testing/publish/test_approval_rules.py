"""One parser for the `approval:` block: the list form, the mapping form, and
the requirements parts."""

import unittest

from docs_studio_publish.governance.approval_rules import (
    DEFAULT_REQUIREMENTS, ApprovalRulesError, needed_kinds, parse_approval)
from docs_studio_publish.lifecycle import GovernancePolicy


class ParseApprovalTest(unittest.TestCase):
    def test_the_list_form_means_a_board_signoff(self):
        rules = parse_approval({"require": ["Adopted", "Deprecated"]})
        self.assertEqual(rules.kinds_for("Adopted"), ("board",))
        self.assertEqual(rules.kinds_for("deprecated"), ("board",))
        self.assertEqual(rules.kinds_for("Proposed"), ())

    def test_a_single_status_reads_like_a_list_of_one(self):
        self.assertEqual(parse_approval({"require": "Adopted"}).kinds_for("Adopted"), ("board",))

    def test_the_mapping_form_names_kinds_per_status(self):
        rules = parse_approval({"require": {"Proposed": ["editorial", "adoption_review"],
                                            "Adopted": ["editorial", "adoption_review", "board"]}})
        self.assertEqual(rules.kinds_for("Proposed"), ("editorial", "adoption_review"))
        self.assertEqual(rules.kinds_for("Adopted"), ("editorial", "adoption_review", "board"))

    def test_none_and_absent_require_nothing(self):
        for value in (None, "", {"require": "none"}, {"require": []}):
            self.assertEqual(dict(parse_approval(value).require), {})

    def test_an_unknown_kind_status_or_key_is_refused(self):
        for bad in ({"require": {"Adopted": ["chair"]}}, {"require": ["Approved-ish"]}, {"needs": ["Adopted"]}):
            with self.assertRaises(ApprovalRulesError):
                parse_approval(bad)

    def test_minor_is_not_a_kind_a_status_can_require(self):   # Ruling R11, B6
        for require in ({"Adopted": ["board", "minor"]}, {"Proposed": "minor"}):
            with self.subTest(require=require):
                with self.assertRaises(ApprovalRulesError) as caught:
                    parse_approval({"require": require})
                self.assertIn("minor", str(caught.exception))

    def test_empty_requirements_parts_are_no_parts(self):   # Ruling R11, B7
        for parts in ({"sections": [], "fields": []}, {}, None):
            with self.subTest(parts=parts):
                self.assertIsNone(parse_approval({"requirements": {"standard": parts}}).parts_for("standard"))

    def test_requirements_default_and_override_per_record_kind(self):
        rules = parse_approval(None)
        self.assertIn("Standard Statements", rules.parts_for("standard").sections)
        self.assertEqual(rules.parts_for("pattern").fields, ())
        self.assertIsNone(rules.parts_for("principle"))
        custom = parse_approval({"requirements": {"principle": {"sections": ["Statement"], "fields": []}}})
        self.assertEqual(custom.parts_for("principle").sections, ("Statement",))
        self.assertEqual(custom.parts_for("standard"), DEFAULT_REQUIREMENTS["standard"])

    def test_an_in_force_status_the_rules_do_not_name_needs_what_adopted_needs(self):   # Ruling R9
        listed = parse_approval({"require": ["Adopted"]})
        self.assertEqual(listed.needed_kinds("Deprecated"), ("board",))
        self.assertEqual(listed.needed_kinds("Adopted"), ("board",))
        self.assertEqual(listed.needed_kinds("Proposed"), ())
        self.assertEqual(listed.needed_kinds("Retired"), ())
        mapped = parse_approval({"require": {"Adopted": ["editorial", "board"], "Deprecated": ["board"]}})
        self.assertEqual(mapped.needed_kinds("Deprecated"), ("board",))   # named: its own kinds
        self.assertEqual(needed_kinds({"Adopted": ("board",)}, "deprecated"), ("board",))

    def test_the_policy_and_the_rules_agree_on_what_a_status_needs(self):   # Ruling R9
        for require in (["Adopted"], ["Adopted", "Deprecated"], {"Proposed": ["editorial"], "Adopted": ["board"]}):
            rules = parse_approval({"require": require})
            policy = GovernancePolicy(signoff_required=tuple(rules.require), signoff_kinds=dict(rules.require))
            for status in ("Draft", "Proposed", "Adopted", "Deferred", "Deprecated", "Retired"):
                with self.subTest(require=require, status=status):
                    self.assertEqual(policy.needed_kinds(status), rules.needed_kinds(status))

    def test_the_policy_keeps_reading_the_list_form(self):
        policy = GovernancePolicy(signoff_required=("Adopted",))
        self.assertEqual(policy.required_kinds("Adopted"), ("board",))
        mapped = GovernancePolicy(signoff_kinds={"Proposed": ("editorial", "adoption_review")})
        self.assertEqual(mapped.required_kinds("proposed"), ("editorial", "adoption_review"))


if __name__ == "__main__":
    unittest.main()
