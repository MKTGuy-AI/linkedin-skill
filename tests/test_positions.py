"""Position bank and take finder (lib/positions.py, scripts/takes.py).

Pins what the docs promise: positions are written only on a plain yes and only
with a public source; ranking prefers fit, freshness, small threads and
prospects; the company's own, sponsored, sensitive and already-commented posts
are skipped; a position is not reused on the same author within 14 days.

Offline. Standard library only.
"""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"bundle_{name}", ROOT / "lib" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


memory = _load("memory")
P = _load("positions")
NOW = dt.datetime(2026, 12, 18, 15, 0, tzinfo=dt.timezone.utc)


class Bank(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, **kw):
        args = dict(stance="Test the ducts before replacing the equipment",
                    proof="Up to 30% of conditioned air is lost through duct leaks",
                    source="https://example.com/research", topics=["duct leakage", "hvac efficiency"],
                    author_reply="yes")
        args.update(kw)
        return P.add_position(self.root, **args)

    def test_written_on_yes_and_read_back(self):
        self.assertEqual(self.add(), "POV-001")
        self.assertEqual(self.add(stance="Airtightness is a design decision", topics=["airtightness"]), "POV-002")
        rows = P.positions(self.root)
        self.assertEqual([r["id"] for r in rows], ["POV-001", "POV-002"])
        self.assertEqual(rows[0]["_topics"], ["duct leakage", "hvac efficiency"])

    def test_refuses_without_a_plain_yes(self):
        for reply in ("", "looks good but", "maybe", "yes to most"):
            with self.assertRaises(ValueError):
                self.add(author_reply=reply)
        self.assertFalse((self.root / "positions.md").exists())

    def test_refuses_a_proof_without_a_public_source(self):
        for source in ("", "our sales deck", "internal dashboard"):
            with self.assertRaises(ValueError):
                self.add(source=source)
        self.assertEqual(self.add(source="post:https://www.linkedin.com/posts/x"), "POV-001")

    def test_retired_positions_are_not_used(self):
        self.add()
        path = self.root / "positions.md"
        path.write_text(path.read_text(encoding="utf-8").replace("· active", "· retired"), encoding="utf-8")
        self.assertEqual(P.positions(self.root), [])


class Ranking(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        P.add_position(self.root, "Test the ducts before replacing the equipment",
                       "Up to 30% of conditioned air is lost through duct leaks",
                       "https://example.com/research", ["duct leakage", "duct leaks", "hvac"], "yes")

    def tearDown(self):
        self.tmp.cleanup()

    def post(self, **kw):
        p = dict(url="https://www.linkedin.com/posts/a", author="Dana Lee",
                 text="Homeowners keep replacing the HVAC when the real problem is duct leakage in the attic.",
                 age_hours=1, comments=4)
        p.update(kw)
        return p

    def rank(self, posts, **kw):
        return P.rank_posts(posts, root=self.root, now=NOW, **kw)

    def test_a_fresh_on_topic_post_gets_a_comment(self):
        row = self.rank([self.post(author_tier="prospect")])[0]
        self.assertEqual(row["action"], "comment")
        self.assertEqual(row["pov"], "POV-001")
        self.assertTrue(row["template"])
        self.assertEqual(row["reaction"], "INTEREST")

    def test_fresh_small_thread_prospect_ranks_above_stale_crowded_other(self):
        good = self.post(url="u1", author="A", author_tier="prospect", age_hours=0.5, comments=2)
        weak = self.post(url="u2", author="B", author_tier="other", age_hours=60, comments=400)
        rows = self.rank([weak, good])
        self.assertEqual(rows[0]["url"], "u1")
        self.assertGreater(rows[0]["score"], rows[1]["score"])

    def test_off_topic_post_by_a_prospect_is_react_only(self):
        row = self.rank([self.post(text="Great offsite with the team in Denver this week.", author_tier="prospect")])[0]
        self.assertEqual(row["action"], "react")

    def test_off_topic_post_by_an_unknown_author_is_skipped(self):
        self.assertEqual(self.rank([self.post(text="Our quarterly planning offsite in Denver.")])[0]["action"], "skip")

    def test_skips_own_sponsored_sensitive_and_already_commented(self):
        P.log_comment(self.root, "https://done", author="X", pov="POV-001")
        rows = self.rank([
            self.post(url="https://own", author="Acme Air"),
            self.post(url="https://ad", sponsored=True),
            self.post(url="https://sad", text="My father passed away last week. He taught me HVAC and duct leakage."),
            self.post(url="https://done"),
        ], own_names=["Acme Air"])
        self.assertTrue(all(r["action"] == "skip" for r in rows), [(r["url"], r["action"]) for r in rows])

    def test_same_position_on_same_author_is_not_reused_within_14_days(self):
        first = self.rank([self.post(url="u9", author="Dana Lee")])[0]
        P.log_comment(self.root, "u-older", author="Dana Lee", pov="POV-001")
        again = self.rank([self.post(url="u9", author="Dana Lee")])[0]
        self.assertLess(again["score"], first["score"])

    def test_closing_question_picks_the_answer_template(self):
        row = self.rank([self.post(text="Duct leakage keeps showing up on our audits. Is anyone testing before replacing?")])[0]
        self.assertTrue(row["template"].startswith("T2"))

    def test_ranking_is_deterministic(self):
        posts = [self.post(url=f"u{i}", author=f"A{i}", age_hours=i, comments=i * 7) for i in range(6)]
        self.assertEqual(self.rank(posts), self.rank(posts))
        scores = {r["url"]: r["score"] for r in self.rank(posts)}
        self.assertEqual(scores, {r["url"]: r["score"] for r in self.rank(list(reversed(posts)))})

    def test_cli_rank_and_log(self):
        cli = [sys.executable, str(ROOT / "scripts" / "takes.py")]
        posts = json.dumps([self.post(url="https://p1"), self.post(url="https://p2", text="Nice weather today.")])
        run = subprocess.run(cli + ["rank", "--memory", str(self.root), "--posts", "-", "--json"],
                             input=posts.encode("utf-8"), capture_output=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr.decode("utf-8", "replace"))
        rows = json.loads(run.stdout.decode("utf-8"))
        self.assertEqual(rows[0]["url"], "https://p1")
        run = subprocess.run(cli + ["log", "--memory", str(self.root), "--url", "https://p1", "--pov", "POV-001"],
                             capture_output=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr.decode("utf-8", "replace"))
        self.assertEqual(P.comment_log(self.root)[0]["url"], "https://p1")


ICP_TEXT = """# ICP
- filled: yes
- titles: facilities manager, energy manager, hvac contractor
- seniority: director, vp
- industries:
- keywords: building performance
- exclude: student, recruiter
"""


class SignalsIcpTeam(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        P.add_position(self.root, "Test the ducts before replacing the equipment",
                       "Up to 30% of conditioned air is lost through duct leaks",
                       "https://example.com/research", ["duct leakage", "duct leaks", "hvac"], "yes")
        (self.root / "icp.md").write_text(ICP_TEXT, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def rank(self, posts, **kw):
        return P.rank_posts(posts, root=self.root, now=NOW, **kw)

    def test_signals_are_detected(self):
        names = lambda text, **kw: {s["signal"] for s in P.detect_signals(text, **kw)}
        self.assertIn("recommendation-request", names("Any recommendations for a duct sealing contractor in Ohio?"))
        self.assertIn("evaluation", names("We are evaluating alternatives to our current HVAC vendor."))
        self.assertIn("problem-statement", names("Struggling with comfort complaints on the third floor."))
        self.assertIn("competitor", names("Just met the RivalCo team.", competitors=["RivalCo"]))
        self.assertEqual(names("Lovely sunset over the lake."), set())

    def test_live_signal_outranks_the_same_fit_without_one(self):
        base = dict(author="A", age_hours=1, comments=5, reactions=10)
        plain = dict(base, url="plain", text="Duct leakage is underrated in older buildings.")
        ask = dict(base, url="ask", author="B",
                   text="Any recommendations for a contractor who handles duct leakage in older buildings?")
        rows = {r["url"]: r for r in self.rank([plain, ask])}
        self.assertEqual(rows["ask"]["signal"], "recommendation-request")
        self.assertTrue(rows["ask"]["signal_live"])
        self.assertGreater(rows["ask"]["score"], rows["plain"]["score"])
        self.assertEqual(rows["ask"]["action"], "comment")

    def test_closed_window_keeps_only_a_remainder(self):
        text = "Any recommendations for a contractor who handles duct leakage?"
        live = self.rank([dict(url="l", author="A", text=text, age_hours=1)])[0]
        late = self.rank([dict(url="l", author="A", text=text, age_hours=30)])[0]
        self.assertFalse(late["signal_live"])
        self.assertLess(late["score"], live["score"])

    def test_signal_lowers_the_fit_needed(self):
        text = "Any recommendations for a contractor? Our HVAC bills doubled."
        row = self.rank([dict(url="s", author="A", text=text, age_hours=1)])[0]
        self.assertIn(row["action"], ("comment", "quick-take"))

    def test_velocity(self):
        self.assertGreater(P.velocity({"reactions": 200}, 2), P.velocity({"reactions": 4}, 10))
        self.assertEqual(P.velocity({}, 3), 0.5)

    def test_icp_tiers(self):
        icp = P.load_icp(self.root)
        self.assertEqual(P.icp_tier({"title": "Facilities Manager at Mercy Health"}, icp)[0], "prospect")
        self.assertEqual(P.icp_tier({"title": "VP Marketing"}, icp)[0], "aspirational")
        self.assertEqual(P.icp_tier({"title": "Recruiter, facilities manager roles"}, icp)[0], "other")
        self.assertEqual(P.icp_tier({"title": "Barista"}, icp)[0], "other")
        self.assertEqual(P.icp_tier({"title": "Facilities Manager"}, None)[0], "unknown")
        self.assertEqual(P.icp_tier({}, icp)[0], "unknown")

    def test_outside_the_icp_is_a_quick_take_at_most(self):
        row = self.rank([dict(url="x", author="Lou", author_title="Student", age_hours=1, comments=2,
                              text="Duct leakage and HVAC energy bills came up in class.")])[0]
        self.assertEqual(row["action"], "quick-take")

    def test_blank_template_is_no_icp(self):
        blank = (ROOT / "memory.example" / "icp.md").read_text(encoding="utf-8")
        (self.root / "icp.md").write_text(blank, encoding="utf-8")
        self.assertIsNone(P.load_icp(self.root))

    def test_ranker_tiers_authors_from_the_icp(self):
        row = self.rank([dict(url="t", author="Kim", author_title="Energy Manager", age_hours=1,
                              text="Duct leakage again on our audit.")])[0]
        self.assertEqual(row["author_tier"], "prospect")

    def test_one_company_comment_per_author_per_day(self):
        P.log_comment(self.root, "https://other-post", author="Dana Lee", pov="POV-001", by="Sam")
        rows = self.rank([dict(url="https://new", author="Dana Lee", text="Duct leakage again.", age_hours=1)])
        self.assertEqual(rows[0]["action"], "skip")
        self.assertIn("Sam", rows[0]["reasons"][0])

    def test_warm_leads_need_the_icp(self):
        people = [dict(name="Kim", title="Energy Manager", company="Mercy Health", text="We saw the same on 4 sites.",
                       url="https://thread"),
                  dict(name="Lou", title="Student", company="State U", text="Great insight", url="https://thread")]
        out = P.warm_leads(people, root=self.root)
        self.assertEqual([l["name"] for l in out["leads"]], ["Kim"])
        self.assertEqual(out["leads"][0]["next"], "connection note")
        (self.root / "icp.md").unlink()
        self.assertEqual(P.warm_leads(people, root=self.root)["leads"], [])

    def test_results_roll_up_per_position(self):
        for i in range(6):
            P.log_comment(self.root, f"https://p{i}", author=f"A{i}", pov="POV-001", signal="problem-statement")
            P.log_result(self.root, f"https://p{i}", author_replied=i < 3, replies=i, connection=i == 0)
        P.log_comment(self.root, "https://q", author="Z", pov="POV-002")
        rep = {g["group"]: g for g in P.report(self.root)}
        self.assertEqual(rep["POV-001"]["with_results"], 6)
        self.assertEqual(rep["POV-001"]["author_reply_rate"], 0.5)
        self.assertTrue(rep["POV-001"]["enough"])
        self.assertFalse(rep["POV-002"]["enough"])
        self.assertEqual(P.report(self.root, by="signal")[0]["group"], "problem-statement")
        P.log_result(self.root, "https://p0", author_replied=False)
        self.assertEqual({g["group"]: g for g in P.report(self.root)}["POV-001"]["author_replies"], 2)
        with self.assertRaises(KeyError):
            P.log_result(self.root, "https://never", author_replied=True)

    def test_retire_hint_after_ten_silent_comments(self):
        for i in range(10):
            P.log_comment(self.root, f"https://s{i}", author=f"S{i}", pov="POV-001")
            P.log_result(self.root, f"https://s{i}", author_replied=False, connection=False)
        self.assertTrue(P.report(self.root)[0]["retire_hint"])

    def test_taxonomy_doc_names_every_signal(self):
        doc = (ROOT / "references" / "buying-signals.md").read_text(encoding="utf-8")
        for name, *_ in P.SIGNALS:
            self.assertIn(f"`{name}`", doc)


class Templates(unittest.TestCase):

    def test_brand_story_ships_blank_and_is_guarded(self):
        text = (ROOT / "memory.example" / "brand-story.md").read_text(encoding="utf-8")
        self.assertIn("- filled: no", text)
        self.assertIn("brand-story", (ROOT / "scripts" / "check_no_secrets.py").read_text(encoding="utf-8"))

    def test_docs_name_the_tools(self):
        drafter = (ROOT / "skills" / "linkedin-comment-drafter" / "SKILL.md").read_text(encoding="utf-8")
        for needle in ("--mode position", "--mode positions", "scripts/takes.py", "add_position"):
            self.assertIn(needle, drafter)
        templates = (ROOT / "skills" / "linkedin-comment-drafter" / "references" / "comment-templates.md")
        self.assertIn("T8", templates.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
