"""The tell scanner counts what scrub-rules.md and post-audit.md say to count.

lib/tells.py is the code half of the humanizer's Pass 1 and the audit's
mechanical checks. These tests pin the behaviours the docs promise: density
actions per paragraph, one-hit scrubs, the em dash cap, triad handling, the
invisible-character pass that keeps real emoji, and a fix that changes no word.

Offline. Standard library only.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import re
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRUB = ROOT / "skills" / "linkedin-humanizer" / "references" / "scrub-rules.md"


def _load():
    spec = importlib.util.spec_from_file_location("bundle_tells_test", ROOT / "lib" / "tells.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


T = _load()

CLEAN = ("We cut churn from 9.1% to 6.4% in Q3, and it wasn't the pricing page.\n\n"
         "It was a Slack message our CSM Priya sent every account on day 12, asking one question: "
         "what did you try to do this week that didn't work? 41 of 60 replied. Most answers named the "
         "same CSV import bug.\n\n"
         "We fixed it in four days. I had budgeted six weeks for a retention project, so that part "
         "still stings a little.\n\n"
         "If you run onboarding, which day do your quiet accounts go silent?")


def checks(rep, level=None):
    return {f.check for f in rep.findings if level is None or f.level == level}


class Density(unittest.TestCase):

    def test_three_markers_in_a_paragraph_is_a_rewrite(self):
        s = T.score_paragraph("We leverage robust insights to streamline onboarding.")
        self.assertGreaterEqual(s["count"], 3)
        self.assertEqual(s["action"], "REWRITE_PARAGRAPH")

    def test_one_common_marker_is_left_alone(self):
        self.assertEqual(T.score_paragraph("The test was robust to noise at n=400.")["action"], "LEAVE")

    def test_two_ordinary_markers_replace_the_weakest(self):
        self.assertEqual(T.score_paragraph("A significant and comprehensive rollout in March.")["action"],
                         "REPLACE_WEAKEST")

    def test_reveal_bridge_and_negative_parallelism_scrub_on_one_hit(self):
        self.assertEqual(T.score_paragraph("The result? We shipped in May.")["action"], "REPLACE")
        self.assertEqual(T.score_paragraph("It's not just a tool, it's a team.")["action"], "REPLACE")

    def test_a_word_in_two_lists_counts_once(self):
        s = T.score_paragraph("Notably, it shipped.")
        self.assertEqual(s["count"], 1)


class PostChecks(unittest.TestCase):

    def test_clean_human_draft_has_no_blockers(self):
        rep = T.scan(CLEAN)
        self.assertEqual(checks(rep, "blocker"), set())
        self.assertNotEqual(rep.verdict, "FAIL")

    def test_em_dash_cap_allows_one_and_flags_the_excess(self):
        one = "We shipped in May \u2014 late, but whole. " + "Word " * 60
        three = "A \u2014 b \u2014 c \u2014 d. " + "Word " * 60
        self.assertNotIn("em-dash-density", checks(T.scan(one)))
        self.assertIn("em-dash-density", checks(T.scan(three), "blocker"))
        self.assertEqual(T.em_dash_excess(three), 2)

    def test_dead_closer_is_found_above_trailing_hashtags(self):
        rep = T.scan(CLEAN.rsplit("\n\n", 1)[0] + "\n\nWhat do you think?\n\n#saas #churn")
        self.assertIn("dead-closer", checks(rep, "blocker"))

    def test_link_in_body_blocks_a_post(self):
        self.assertIn("link-in-body", checks(T.scan(CLEAN + "\n\nMore: https://example.com/x"), "blocker"))

    def test_hollow_triad_is_rewritten_and_concrete_one_kept(self):
        hollow = T.triads("It made us faster, cheaper, and better.")
        concrete = T.triads("We read Stripe invoices, Vercel logs, and GitHub alerts.")
        self.assertEqual(hollow[0]["action"], "REWRITE_AS_TWO_OR_FOUR")
        self.assertEqual(concrete[0]["action"], "LEAVE")

    def test_third_triad_over_density_is_flagged(self):
        text = ("We read Stripe invoices, Vercel logs, and GitHub alerts. "
                "Then Ana, Ben, and Cy met. Then Monday, Tuesday, and Friday went.")
        acts = [t["action"] for t in T.triads(text)]
        self.assertEqual(acts[0], "LEAVE")
        self.assertIn("REWRITE_AS_TWO_OR_FOUR", acts[1:])

    def test_staged_no_no_just_is_always_flagged(self):
        self.assertTrue(any(t["staged"] for t in T.triads("No meetings. No decks. Just code.")))

    def test_forensic_leakage_blocks(self):
        rep = T.scan("As of my last update, the market grew. See oaicite here. Signed, [Your Name]")
        self.assertTrue({"forensic-marker", "cutoff-disclaimer", "template-blank"} <= checks(rep, "blocker"))


class CommentChecks(unittest.TestCase):

    def test_generic_praise_opener_blocks_a_comment(self):
        self.assertIn("generic-praise", checks(T.scan("Great post! Agree.", kind="comment"), "blocker"))

    def test_empty_author_reply_blocks(self):
        self.assertIn("empty-reply", checks(T.scan("Thanks!", kind="reply"), "blocker"))

    def test_reply_with_a_detail_passes_substance(self):
        rep = T.scan("We saw the same at Ramp: 14 of 20 accounts churned in week two.", kind="reply")
        self.assertNotIn("reply-substance", checks(rep))
        self.assertNotIn("empty-reply", checks(rep))


class Invisible(unittest.TestCase):

    def test_zero_width_bidi_and_tags_are_found(self):
        text = "Hi\u200b there\u202e x\U000E0041\U000E0042 y\u00a0z"
        classes = {h["class"] for h in T.invisible_chars(text)}
        self.assertTrue({"zero-width", "bidi-control", "tag-character", "odd-space"} <= classes)

    def test_real_emoji_sequences_are_kept(self):
        family = "\U0001F468\u200d\U0001F469\u200d\U0001F467"          # ZWJ family
        heart = "\u2764\ufe0f"                                         # VS16 heart
        keycap = "1\ufe0f\u20e3"                                       # keycap one
        scotland = "\U0001F3F4\U000E0067\U000E0062\U000E0073\U000E0063\U000E0074\U000E007F"
        text = f"Team {family} {heart} {keycap} {scotland}"
        self.assertEqual(T.invisible_chars(text), [])
        self.assertEqual(T.fix_safe(text)[0], text)

    def test_fix_changes_no_word_dash_or_line_break(self):
        dirty = "We\u200b shipped \u201cv2\u201d \u2014 it\u2019s live.\n\nNext\u00a0week."
        fixed, changes = T.fix_safe(dirty)
        self.assertEqual(fixed, 'We shipped "v2" \u2014 it\'s live.\n\nNext week.')
        self.assertTrue(changes)
        strip = lambda s: re.sub(r"[^\w\u2014\n]", "", s)
        self.assertEqual(strip(fixed), strip(dirty.replace("\u200b", "")))

    def test_invisible_chars_block_and_odd_spaces_only_warn(self):
        self.assertIn("invisible-chars", checks(T.scan(CLEAN.replace("Q3", "Q3\u200b")), "blocker"))
        self.assertIn("invisible-chars", checks(T.scan(CLEAN.replace("Q3", "Q3\u00a0")), "warning"))


class Outreach(unittest.TestCase):

    def test_connection_note_with_a_pitch_or_link_fails(self):
        rep = T.scan("Hi Dana, can we book a call for a quick demo? https://x.co", kind="connect")
        self.assertTrue({"pitch-too-early", "link"} <= checks(rep, "blocker"))

    def test_connection_note_over_300_fails(self):
        self.assertIn("length", checks(T.scan("word " * 70, kind="connect"), "blocker"))

    def test_a_note_that_cites_the_exchange_passes(self):
        note = ("Dana, your point on return ducts in the attic matched what we logged on 41 jobs this fall. "
                "Would be good to stay connected.")
        self.assertEqual(checks(T.scan(note, kind="connect"), "blocker"), set())

    def test_dunking_is_flagged_on_comments(self):
        self.assertIn("dunk", checks(T.scan("With all due respect, you're wrong here.", kind="comment")))


class DocsAgree(unittest.TestCase):
    """The patterns are ported from scrub-rules.md. A group renamed or removed
    there should fail here, so the two files do not drift apart quietly."""

    GROUPS = ["FORENSIC_MARKERS", "CUTOFF_DISCLAIMERS", "PHRASAL_TEMPLATES", "OUTLINE_CLOSERS",
              "STRICT_VOCAB_2026", "STRICT_ADVERB_FILLER", "GRAMMAR_MARKERS", "LINKEDIN_LAYER_2026",
              "REVEAL_BRIDGES", "NEG_PARALLEL_PATTERNS", "STRICT_PHRASES", "STACCATO_TELLS",
              "SINCERITY_MARKERS", "OPENER_TELLS", "CLOSER_TELLS", "HOLLOW_ADJECTIVES", "ABSTRACT_NOUNS",
              "PASSIVE_TARGETS"]

    def test_every_ported_group_exists_in_both(self):
        doc = SCRUB.read_text(encoding="utf-8")
        for g in self.GROUPS:
            self.assertIn(g, doc, f"{g} is gone from scrub-rules.md; update lib/tells.py")
            self.assertTrue(hasattr(T, g), f"{g} missing from lib/tells.py")

    def test_humanizer_and_audit_point_at_the_script(self):
        for rel in ("skills/linkedin-humanizer/SKILL.md", "skills/linkedin-humanizer/sub-skills/post-audit.md"):
            self.assertIn("scripts/tells.py", (ROOT / rel).read_text(encoding="utf-8"), rel)


class Cli(unittest.TestCase):

    def run_cli(self, *args, stdin=None):
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "tells.py"), *args],
                              input=stdin, capture_output=True, timeout=60)

    def test_json_report_and_exit_code(self):
        run = self.run_cli("--file", "-", "--json", "--exit-code",
                           stdin="The result? We grew.\n\nWhat do you think?".encode("utf-8"))
        self.assertEqual(run.returncode, 1, run.stderr.decode("utf-8", "replace"))
        rep = json.loads(run.stdout.decode("utf-8"))
        self.assertEqual(rep["verdict"], "FAIL")

    def test_fix_reads_and_writes_utf8(self):
        run = self.run_cli("--file", "-", "--fix", stdin="Caf\u00e9\u200b \u201cok\u201d \U0001F680".encode("utf-8"))
        self.assertEqual(run.returncode, 0)
        self.assertEqual(run.stdout.decode("utf-8"), 'Caf\u00e9 "ok" \U0001F680')


if __name__ == "__main__":
    unittest.main()
