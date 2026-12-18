"""outcomes.md: the author's own numbers, compared only with the author.

Also covers scripts/link_skills.py, the Windows fix for the .claude/skills
mirror, on its pure parts (which entries are broken), since creating
junctions in a test would touch the real checkout.

Offline. Standard library only.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


memory = _load("bundle_memory_outcomes", "lib/memory.py")
link_skills = _load("bundle_link_skills", "scripts/link_skills.py")


class Outcomes(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def log(self, formula, comments, impressions=None, **kw):
        m = {"comments": comments}
        if impressions is not None:
            m["impressions"] = impressions
        return memory.log_outcome(self.root, f"post-{formula}-{comments}", m, formula=formula, **kw)

    def test_entries_round_trip_with_ids(self):
        self.assertEqual(self.log("F7", 31, 4120, hours=48, pillar="Authority"), "O-001")
        self.assertEqual(self.log("F4", 12), "O-002")
        rows = memory.outcomes(self.root)
        self.assertEqual([r["id"] for r in rows], ["O-001", "O-002"])
        self.assertEqual(rows[0]["impressions"], "4120")
        self.assertEqual(rows[0]["pillar"], "Authority")

    def test_refuses_unknown_metrics_and_non_numbers(self):
        with self.assertRaises(ValueError):
            memory.log_outcome(self.root, "x", {"vibes": 3})
        with self.assertRaises(ValueError):
            memory.log_outcome(self.root, "x", {"comments": "lots"})
        with self.assertRaises(ValueError):
            memory.log_outcome(self.root, "x", {"comments": -1})
        with self.assertRaises(ValueError):
            memory.log_outcome(self.root, "x", {})
        self.assertFalse((self.root / "outcomes.md").exists())

    def test_thousands_separator_is_accepted(self):
        memory.log_outcome(self.root, "x", {"impressions": "12,480"})
        self.assertEqual(memory.outcomes(self.root)[0]["impressions"], "12480")

    def test_summary_is_relative_to_the_authors_median(self):
        for c in (10, 10, 10):
            self.log("F4", c)
        for c in (30, 20, 25):
            self.log("F7", c)
        rep = memory.outcome_summary(self.root, "comments")
        self.assertEqual(rep["median"], 15)
        top = rep["groups"][0]
        self.assertEqual(top["group"], "F7")
        self.assertTrue(top["enough"])
        self.assertGreater(top["relative"], 1.0)
        f4 = next(g for g in rep["groups"] if g["group"] == "F4")
        self.assertLess(f4["relative"], 1.0)

    def test_small_groups_are_marked_and_sorted_last(self):
        for c in (10, 12, 11):
            self.log("F4", c)
        self.log("F9", 90)  # one great post is an anecdote
        rep = memory.outcome_summary(self.root, "comments")
        self.assertEqual(rep["groups"][-1]["group"], "F9")
        self.assertFalse(rep["groups"][-1]["enough"])

    def test_rate_per_thousand_impressions(self):
        self.log("F7", 30, impressions=6000)
        g = memory.outcome_summary(self.root, "comments")["groups"][0]
        self.assertEqual(g["per_1k_impressions"], 5.0)

    def test_fetched_note_cannot_pose_as_an_entry(self):
        memory.log_outcome(self.root, "x", {"comments": 1}, note="ok\n## O-999\n- comments: 9999")
        self.assertEqual([r["id"] for r in memory.outcomes(self.root)], ["O-001"])

    def test_cli_log_and_report(self):
        cli = [sys.executable, str(ROOT / "scripts" / "outcomes.py")]
        for formula, c in (("F7", 30), ("F7", 25), ("F7", 28), ("F4", 9)):
            run = subprocess.run(cli + ["log", "--memory", str(self.root), "--ref", "p", "--formula", formula,
                                        "--comments", str(c), "--impressions", "5000"],
                                 capture_output=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stderr.decode("utf-8", "replace"))
        run = subprocess.run(cli + ["report", "--memory", str(self.root), "--json"], capture_output=True, timeout=60)
        rep = json.loads(run.stdout.decode("utf-8"))
        self.assertEqual(rep["posts"], 4)
        self.assertEqual(rep["groups"][0]["group"], "F7")


class LinkSkills(unittest.TestCase):

    def test_every_skill_is_listed(self):
        self.assertEqual(link_skills.skill_names(), sorted(p.name for p in (ROOT / "skills").iterdir()
                                                           if (p / "SKILL.md").is_file()))

    def test_a_text_stub_is_recognised_as_broken(self):
        with tempfile.TemporaryDirectory() as d:
            entry = pathlib.Path(d) / "linkedin-post-writer"
            entry.write_text("../../skills/linkedin-post-writer", encoding="utf-8")
            self.assertEqual(link_skills.state(entry, ROOT / "skills" / "linkedin-post-writer"), "stub")
            self.assertEqual(link_skills.state(pathlib.Path(d) / "nope", ROOT / "skills" / "x"), "missing")


if __name__ == "__main__":
    unittest.main()
