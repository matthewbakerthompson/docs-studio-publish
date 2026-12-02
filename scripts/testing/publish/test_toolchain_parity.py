"""The two toolchains read the same governance the same way.

docs-studio-publish publishes the governance repository and terrane-governance
checks and indexes it, and terrane reads that index. If the two ever read a
document differently -- a different status, a different requirement id, a
different list of what a pattern satisfies -- an architect would see one
answer in terrane and an auditor another in the GRC tool, both from the same
commit. These tests read the real governance repository with both and require
the answers to agree.

terrane-governance is found as `TERRANE_GOVERNANCE_ROOT`, else a sibling
checkout; the governance repository as the corpus tests find it. With either
missing the tests skip and say why.
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

from docs_studio_publish.config import read_config_file
from docs_studio_publish.governance_repo import apply_manifest, load_manifest
from docs_studio_publish.lifecycle import CANONICAL_STATUSES, GovernancePolicy, resolve_entity_status
from docs_studio_publish.parsing import parse_individual_principles, parse_individual_standards, parse_patterns

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from governance_corpus import TOOLCHAIN_ROOT, source_root  # noqa: E402

TG_ENV = "TERRANE_GOVERNANCE_ROOT"


def _terrane_governance():
    given = os.environ.get(TG_ENV)
    for candidate in ([Path(given)] if given else []) + [TOOLCHAIN_ROOT.parent / "terrane-governance"]:
        if (candidate / "terrane_governance" / "__init__.py").is_file():
            if str(candidate) not in sys.path:
                sys.path.insert(0, str(candidate))
            import terrane_governance.content as content  # noqa: E402
            import terrane_governance.config as config  # noqa: E402
            import terrane_governance.lifecycle as lifecycle  # noqa: E402
            return content, config, lifecycle
    return None


TG = _terrane_governance()
ROOT = source_root()


@unittest.skipIf(TG is None, f"terrane-governance not found ({TG_ENV} or a sibling checkout)")
class LifecycleVocabularyParityTest(unittest.TestCase):
    WORDS = ("", "Draft", "WIP", "work in progress", "Proposed", "In review", "Under review", "review",
             "Candidate", "Active", "Approved", "Adopted", "Deferred", "On hold", "Not adopted",
             "Deprecated", "Sunset", "Retired", "Superseded", "Withdrawn", "Nonsense")

    def test_the_vocabularies_are_the_same_six_words(self):
        _, _, lifecycle = TG
        self.assertEqual(set(lifecycle.VOCABULARY), set(CANONICAL_STATUSES))

    def test_every_authored_word_reads_as_the_same_status(self):
        _, _, lifecycle = TG
        policy = GovernancePolicy()
        for word in self.WORDS:
            with self.subTest(word=word):
                self.assertEqual(policy.resolve(word).status, lifecycle.resolve(word).governed)

    def test_the_same_statuses_are_in_force(self):
        _, _, lifecycle = TG
        from docs_studio_publish.lifecycle import is_in_force

        for word in CANONICAL_STATUSES:
            with self.subTest(word=word):
                self.assertEqual(is_in_force({"status": word}), lifecycle.resolve(word).in_force)


@unittest.skipIf(TG is None, f"terrane-governance not found ({TG_ENV} or a sibling checkout)")
@unittest.skipIf(ROOT is None, "no governance repository to read")
class GovernanceRepositoryParityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        content, config, lifecycle = TG
        cls.tg_config = config.load_config(ROOT)
        cls.tg = content.read_corpus(cls.tg_config)
        cls.tg_resolve = staticmethod(lifecycle.resolve)

        manifest = load_manifest(ROOT)
        cfg = apply_manifest(read_config_file(manifest.publish_config), manifest)
        src = cfg["source_of_truth"]
        cls.policy = GovernancePolicy.from_mapping(cfg.get("governance"))
        cls.principles = {p["id"]: p for p in parse_individual_principles(src["principles_individual_glob"], root=ROOT)}
        cls.standards = {s["id"]: s for s in parse_individual_standards(src["standards_individual_glob"], root=ROOT)}
        cls.patterns = {p["id"]: p for p in parse_patterns(src["patterns_glob"], root=ROOT)}

    def tg_of(self, kind):
        return {r.id: r for r in self.tg.of(kind)}

    def test_both_find_the_same_records(self):
        for kind, ours in (("principle", self.principles), ("standard", self.standards), ("pattern", self.patterns)):
            with self.subTest(kind=kind):
                self.assertEqual(sorted(ours), sorted(self.tg_of(kind)))

    def test_every_record_has_the_same_governed_status(self):
        for kind, ours in (("principle", self.principles), ("standard", self.standards), ("pattern", self.patterns)):
            theirs = self.tg_of(kind)
            for rid, entity in ours.items():
                with self.subTest(record=rid):
                    mine = resolve_entity_status({"status": entity.get("status")}, self.policy).status
                    self.assertEqual(mine, self.tg_resolve(theirs[rid].status, self.tg_config.lifecycle).governed)

    def test_every_standard_has_the_same_requirements(self):
        theirs = self.tg_of("standard")
        for sid, standard in self.standards.items():
            with self.subTest(standard=sid):
                mine = [(r["id"], r["obligation"], r["text"].replace("`", "")) for r in standard["requirements"]]
                tg = [(r["id"], r["obligation"], r["text"].replace("`", "")) for r in theirs[sid].requirements]
                self.assertEqual(mine, tg)

    def test_every_standard_derives_from_the_same_principles(self):
        theirs = self.tg_of("standard")
        for sid, standard in self.standards.items():
            with self.subTest(standard=sid):
                self.assertEqual(sorted(standard["derived_principle_ids"]), sorted(theirs[sid].derived_from))

    def test_every_pattern_satisfies_the_same_standards(self):
        theirs = self.tg_of("pattern")
        for pid, pattern in self.patterns.items():
            with self.subTest(pattern=pid):
                self.assertEqual(sorted(pattern["satisfies_standard_ids"]), sorted(theirs[pid].satisfies))
                self.assertEqual(sorted(pattern["derived_principle_ids"]), sorted(theirs[pid].derived_from))


if __name__ == "__main__":
    unittest.main()
