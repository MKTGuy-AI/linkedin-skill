"""Deterministic AI-tell scanner: the mechanical half of the humanizer and the audit.

The humanizer's rules live in `skills/linkedin-humanizer/references/scrub-rules.md`
as Python-in-markdown, and the audit checklist lives in
`skills/linkedin-humanizer/sub-skills/post-audit.md`. Before this module both were
applied by the model reading them, which means a count ("3+ markers in this
paragraph", "em dashes over the cap") could be miscounted on one run and right on
the next. This module runs the countable part as code, so the same draft always gets
the same findings:

- invisible and look-alike characters (zero-width, bidi controls, Unicode tag
  characters, stray variation selectors, odd spaces): pure leakage, fixed safely
- forensic markers, cutoff disclaimers, template blanks, outline closers
- per-paragraph marker density with the scrub-rules action (LEAVE / REPLACE_WEAKEST
  / REPLACE / REWRITE_PARAGRAPH), reveal bridges and negative parallelism on one hit
- post-level counts: em dash excess, triads (hollow or over density), fragments,
  staccato, hashtags, links, length, the fold, emoji, passive share

What it does not do: judge taste. "Is there a first-person sensory detail", "does
this read like the author", "is this contradiction real" stay with the skill and the
judge. A clean scan is a floor, not a pass, and it is never a detector score.

`fix_safe()` changes only what carries no meaning: invisible characters, odd spaces,
curly quotes. Words, dashes and structure are left to the rewrite pass, which needs
judgement (scrub-rules.md: "always flag for user review").

Standard library only. Loadable by path, so it runs before any `pip install`.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field, asdict
from statistics import mean
from typing import Optional

KINDS = ("post", "comment", "reply", "connect", "dm")

# --------------------------------------------------------------- invisible ---
# Each class: name -> (predicate over a code point, why it matters).
_INVISIBLE_CLASSES = [
    ("zero-width", lambda c: c in (0x200B, 0x200C, 0x2060, 0xFEFF, 0x180E),
     "zero-width space / non-joiner / word joiner / BOM"),
    ("zero-width-joiner", lambda c: c == 0x200D, "ZWJ outside an emoji sequence"),
    ("bidi-control", lambda c: c in (0x200E, 0x200F, 0x061C) or 0x202A <= c <= 0x202E
     or 0x2066 <= c <= 0x2069, "bidirectional override / mark"),
    ("tag-character", lambda c: 0xE0000 <= c <= 0xE007F,
     "Unicode tag characters (hidden text / watermark channel)"),
    ("variation-selector", lambda c: 0xFE00 <= c <= 0xFE0F or 0xE0100 <= c <= 0xE01EF,
     "variation selector not attached to an emoji"),
    ("soft-hyphen", lambda c: c == 0x00AD, "soft hyphen"),
    ("annotation", lambda c: 0xFFF9 <= c <= 0xFFFB or c == 0x034F,
     "interlinear annotation / combining grapheme joiner"),
    ("blank-lookalike", lambda c: c in (0x3164, 0x2800, 0x115F, 0x1160, 0xFFA0),
     "Hangul filler / Braille blank that renders as nothing"),
    ("odd-space", lambda c: c in (0x00A0, 0x202F, 0x205F, 0x3000) or 0x2000 <= c <= 0x200A,
     "non-breaking or typographic space"),
]


def _pictographic(ch: str) -> bool:
    c = ord(ch)
    return (c >= 0x1F000 and c < 0xE0000) or 0x2600 <= c <= 0x27BF or 0x2B00 <= c <= 0x2BFF \
        or c in (0x00A9, 0x00AE, 0x203C, 0x2049, 0x2122, 0x2139, 0x2194, 0x2195, 0x231A, 0x231B,
                 0x2328, 0x23CF, 0x24C2, 0x25B6, 0x25C0, 0x2934, 0x2935, 0x3030, 0x303D, 0x3297, 0x3299) \
        or 0x23E9 <= c <= 0x23FA or 0x25AA <= c <= 0x25FE


def _legit_in_emoji(text: str, i: int) -> bool:
    """True for a format character that is part of a real emoji sequence:
    ZWJ between pictographs (family, profession emoji), VS15/VS16 after a
    pictograph or keycap base, tag characters inside a subdivision flag."""
    c = ord(text[i])
    prev = text[i - 1] if i > 0 else ""
    nxt = text[i + 1] if i + 1 < len(text) else ""
    if c == 0x200D:
        prev_ok = prev and (_pictographic(prev) or ord(prev) in (0xFE0F,) or 0x1F3FB <= ord(prev) <= 0x1F3FF)
        return bool(prev_ok and nxt and _pictographic(nxt))
    if c in (0xFE0E, 0xFE0F):
        return bool(prev) and (_pictographic(prev) or prev in "0123456789#*")
    if 0xE0020 <= c <= 0xE007F:
        j = i
        while j > 0 and 0xE0020 <= ord(text[j - 1]) <= 0xE007F:
            j -= 1
        return j > 0 and ord(text[j - 1]) == 0x1F3F4
    return False


def invisible_chars(text: str) -> list[dict]:
    """Every invisible or look-alike character that is not part of a real emoji."""
    found = []
    for i, ch in enumerate(text):
        c = ord(ch)
        for name, pred, why in _INVISIBLE_CLASSES:
            if pred(c):
                if _legit_in_emoji(text, i):
                    break
                found.append({"index": i, "codepoint": f"U+{c:04X}", "class": name,
                              "name": unicodedata.name(ch, "?"), "why": why})
                break
    return found


_QUOTES = {"\u201C": '"', "\u201D": '"', "\u201E": '"', "\u2018": "'", "\u2019": "'", "\u201A": "'"}


def fix_safe(text: str) -> tuple[str, list[str]]:
    """Remove what carries no meaning. Returns (fixed text, list of changes).

    Removes invisible characters (keeping real emoji sequences), turns odd
    spaces into plain spaces, curly quotes into straight ones (scrub-rules
    STRICT_PUNCT). Touches no word, dash or line break."""
    hits = {h["index"]: h for h in invisible_chars(text)}
    out, counts = [], {}
    for i, ch in enumerate(text):
        h = hits.get(i)
        if h:
            counts[h["class"]] = counts.get(h["class"], 0) + 1
            if h["class"] == "odd-space":
                out.append(" ")
            continue
        if ch in _QUOTES:
            counts["curly-quote"] = counts.get("curly-quote", 0) + 1
            out.append(_QUOTES[ch])
            continue
        out.append(ch)
    changes = [f"{n} x {cls}" for cls, n in sorted(counts.items())]
    return "".join(out), changes


# ---------------------------------------------------- patterns (scrub-rules) ---
# Kept in the same groups and order as references/scrub-rules.md, so a change
# there has an obvious place to land here. tests/test_tells.py checks the two
# files name the same groups.
FORENSIC_MARKERS = [
    r"\boaicite\b", r"\bcontentReference\b", r"\bturn\d+search\d+\b", r"\battached_file\b",
    r"\bgrok_card\b", r"\boai_citation\b",
]
CUTOFF_DISCLAIMERS = [
    r"As of my (last update|knowledge cutoff|training cutoff)[^.]*\.",
    r"Based on (information|data) (available|up to) [^.]*\.",
    r"My (knowledge|training data) (cuts off|extends to) [^.]*\.",
    r"I cannot provide (real-time|current|up-to-date) [^.]*\.",
]
PHRASAL_TEMPLATES = [
    r"\[Your Name\]", r"\[Your Company\]", r"\[Describe [^\]]+\]", r"\[Insert [^\]]+\]",
    r"202\d-XX-XX", r"\[NAME\]|\[DATE\]|\[TOPIC\]",
]
OUTLINE_CLOSERS = [
    r"Despite (its|the) [^,]+, faces (challenges|obstacles)[^.]*\.",
    r"Looking ahead, [^.]+ (will|must|should)[^.]*\.",
    r"In conclusion, [^.]+\.", r"To summarize,[^.]+\.", r"In summary,[^.]+\.",
]

STRICT_VOCAB_2026 = [
    "significant", "crucial", "notably", "particularly", "comprehensive", "insights?", "robust",
    "leverag(?:e|es|ed|ing)", "foster(?:s|ed|ing)?", "landscape", "nuanced", "multifaceted", "holistic",
    "streamlin(?:e|es|ed|ing)", "elevat(?:e|es|ed|ing)", "empower(?:s|ed|ing)?",
    "utiliz(?:e|es|ed|ing)", "facilitat(?:e|es|ed|ing)", "harness(?:es|ed|ing)?", "unlock(?:s|ed|ing)?",
    "navigat(?:e|es|ed|ing)", "seamless", "ecosystem",
]
STRICT_ADVERB_FILLER = [
    "fundamentally", "essentially", "ultimately", "crucially", "notably",
    "arguably", "certainly", "definitely", "undoubtedly", "particularly",
]
# Counted as one marker each at strict (decaying 2023-24 set); replaced only at aesthetic.
AESTHETIC_VOCAB_COUNTED = ["delve", "delving", "tapestry", "realm", "intricate", "intricacies", "paradigm"]

GRAMMAR_MARKERS = {
    "ing_opener": r"(?m)^[\s>*\-]*[A-Z][a-z]+ing\b[^.\n]{0,60},",
    "nominalisation": r"\bthe (\w+(?:tion|sion|ment|ance|ence|ization|isation)) of\b",
    "abstract_stack": r"\b(alignment|transformation|optimization|innovation|efficiency|scalability|synergy)\b"
                      r".{0,40}\b(alignment|transformation|optimization|innovation|efficiency|scalability|synergy)\b",
}
LINKEDIN_LAYER_2026 = [
    r"\bquietly\b", r"\b\w+ matters\b", r"\bcompound(s|ing)?\b", r"\ba signal\b|\bthe signal\b",
    r"\bthe work\b", r"\bbuilt different\b", r"\bload-bearing\b", r"\bdoing the heavy lifting\b",
    r"\blet that sink in\b", r"\bthat's the real story\b",
]
REVEAL_BRIDGES = [
    r"(?m)^\s*The (result|outcome|answer|lesson|catch|kicker|truth)\?",
    r"(?i)\bit'?s not \w[^,.\n]{0,40}, it'?s \b",
    r"(?im)^\s*stop \w[^,.\n]{0,40}[.,] start \b",
    r"(?im)^\s*here'?s (what|how|why|the thing)\b[^:.\n]{0,40}[:.]",
    r"(?im)^\s*(plot twist|spoiler|the twist)[:?]",
]
NEG_PARALLEL_PATTERNS = [
    r"It's not just (\w+(?:\s+\w+){0,5}), it's (\w+(?:\s+\w+){0,5})",
    r"(\w+(?:\s+\w+){0,3}) isn't (\w+(?:\s+\w+){0,5}), it's (\w+(?:\s+\w+){0,5})",
    r"\bNot (\w+(?:\s+\w+){0,5}), but (\w+(?:\s+\w+){0,5})",
    r"It's not about (\w+(?:\s+\w+){0,5}), it's about (\w+(?:\s+\w+){0,5})",
    r"The question isn't (\w+(?:\s+\w+){0,5}), it's (\w+(?:\s+\w+){0,5})",
    r"This isn't (\w+(?:\s+\w+){0,5})\. This is (\w+(?:\s+\w+){0,5})",
    r"The real (\w+) isn't (\w+(?:\s+\w+){0,5}), it's (\w+(?:\s+\w+){0,5})",
]
SINCERITY_MARKERS = [
    r"(?im)^\s*(let me be (honest|real|direct|clear)|i'?ll be (honest|real|direct)|honestly\?|"
    r"honest (caveat|version|answer)|the honest (version|answer|truth) is|to be (direct|honest|fair|transparent)|"
    r"real talk|full transparency|can i be (honest|vulnerable)|i'?ll say the quiet part|not gonna lie|ngl|"
    r"unpopular opinion)\b",
]
HEDGES = [r"(?i)\b(i (might|may|could) be wrong,? but|it seems (to me )?that|in my humble opinion|"
          r"i think it'?s fair to say)\b"]
STRICT_PHRASES = [
    r"\bIn today's fast-paced world\b", r"\bin the age of AI\b", r"\bat the end of the day\b",
    r"\bgame-changer\b", r"\bdeep dive\b", r"\bneedle-moving\b", r"\bmove the needle\b",
    r"\bparadigm shift\b", r"\bpivotal moment\b", r"\btestament to\b", r"\btapestry of\b",
    r"\bin a world where\b", r"\bthe (harsh|hard|uncomfortable) (truth|reality) is\b",
]
STACCATO_TELLS = [
    r"(?m)^\s*\w+\.\s*$",
    r"(?m)^\s*(\w+\. ){2,}\w+\.\s*$",
    r"(?i)\bno \w+\. no \w+\. (just|only) \w+",
    r"(?i)\ball (of )?the \w+\. none of the \w+",
    r"(?i)\b(why|how|what happened)\? (because|simple|easy)\b",
    r"(?im)\b(that's it|that's all|that's the post|full stop)\.\s*$",
]
OPENER_TELLS = [
    r"^In today's ", r"^Have you ever ", r"^Most people don't realize ", r"^Here's a hard truth",
    r"^Let me tell you about ", r"^Here's (what|how|why) ", r"^(Stop|Quit) \w+ing\b.*\b(start|try)\b",
    r"^I'm (excited|thrilled|delighted|honored|humbled) to (announce|share)", r"^(Honored|Delighted|Thrilled) to be ",
]
# Audit blocker 5 names these three; the rest of CLOSER_TELLS are warnings.
CLOSER_BLOCKERS = [r"What do you think\?\s*$", r"Thoughts\?\s*$", r"Let that sink in\.?\s*$"]
CLOSER_TELLS = [
    r"Agree or disagree\?\s*$", r"Let me know in the comments", r"Tag someone who needs this",
    r"Smash the like button", r"That's the real story\.?\s*$",
]
COMMENT_OPENERS = [
    r"^(great|love|amazing|awesome|fantastic|brilliant) (post|insight|share|point|take)",
    r"^love this", r"^so true", r"^this\.", r"^100%", r"^couldn't agree more", r"^well said",
    r"^thanks for sharing", r"^spot on",
]
REPLY_FORBIDDEN = [r"^(great point|thanks|thank you|100%|well said|so true|exactly|agreed)[!.]*\s*$"]
# Outreach (connection notes and first DMs to warm leads). The pitch is earned:
# nothing here may ask for a meeting, offer a demo or quote a price before the
# person has replied to a message. Public comments that read as dunking on the
# author are flagged for comment and reply alike.
PITCH = [r"\b(book|schedule|grab|hop on) (?:a|some) (?:call|meeting|demo|time)\b", r"\b(?:free )?demo\b",
         r"\bpricing\b", r"\bdiscount\b", r"\bour (?:product|solution|platform|service)s?\b",
         r"\b15 minutes\b", r"\bquick call\b", r"\blet me know if you'?re interested\b", r"\bcalendly\b"]
CONNECT_FILLER = [r"^(?:hi|hey|hello)[^.!?\n]{0,30}[,!.]?\s*(?:i'?d love to|i would love to) connect\b",
                  r"\bexpand (?:my|our) network\b", r"\bi came across your profile\b"]
DUNK = [r"\byou'?re wrong\b", r"\bthis is wrong\b", r"\bnonsense\b", r"\b(?:terrible|bad) take\b",
        r"\bclearly you\b", r"\bwith all due respect\b", r"\brespectfully,? no\b",
        r"\b(?:doesn'?t|don'?t) understand\b", r"\bhave no idea\b", r"\bactually, no\b"]
PASSIVE_TARGETS = [r"\bwas (\w+ed) by\b", r"\bis being (\w+ed)\b", r"\bhas been (\w+ed)\b",
                   r"\bwill be (\w+ed)\b", r"\bwere (\w+ed) by\b"]

NO_NO_JUST = r"\b(no \w+)[,.] (no \w+)[,.] ((?:just|only) \w+)"
TRIAD_PATTERNS = [
    r"\b(\w+), (\w+),? and (\w+)\b",
    r"\b(\w+ \w+), (\w+ \w+),? and (\w+ \w+)\b",
    r"(?m)^\s*(\w+)\. (\w+)\. (\w+)\.\s*$",
    NO_NO_JUST,
]
HOLLOW_ADJECTIVES = {"dynamic", "vibrant", "innovative", "faster", "cheaper", "better", "simple",
                     "effective", "easy", "bold", "clear", "focused", "scalable", "powerful", "aesthetic"}
ABSTRACT_NOUNS = {"growth", "impact", "value", "alignment", "innovation", "efficiency", "results", "success",
                  "clarity", "freedom", "scale", "momentum", "consistency", "mindset", "strategy", "vision"}

ALWAYS_SCRUB = ("reveal_bridge", "neg_parallel", "sincerity_marker")


def _vocab_re(words: list[str]) -> str:
    return r"\b(" + "|".join(words) + r")\b"


DENSITY_MARKERS: dict[str, list[str]] = {
    "vocab": [_vocab_re(STRICT_VOCAB_2026 + AESTHETIC_VOCAB_COUNTED)],
    "adverb_filler": [_vocab_re(STRICT_ADVERB_FILLER)],
    "grammar": list(GRAMMAR_MARKERS.values()),
    "linkedin_layer": LINKEDIN_LAYER_2026,
    "phrase": STRICT_PHRASES,
    "reveal_bridge": REVEAL_BRIDGES,
    "neg_parallel": NEG_PARALLEL_PATTERNS,
    "sincerity_marker": SINCERITY_MARKERS,
}


# ------------------------------------------------------------------- report ---
@dataclass
class Finding:
    level: str          # blocker | warning | info
    check: str          # short id
    message: str
    evidence: list[str] = field(default_factory=list)
    fix: str = ""


@dataclass
class Report:
    kind: str
    verdict: str
    stats: dict
    paragraphs: list[dict]
    findings: list[Finding]
    invisible: list[dict]
    note: str = ("Mechanical checks only: counts the rules in scrub-rules.md and post-audit.md. "
                 "Not a detector score. A clean scan is a floor; voice, sensory detail and "
                 "whether a fact is real stay with the skill and the judge.")

    def to_dict(self) -> dict:
        d = asdict(self)
        return d


# ------------------------------------------------------------------ helpers ---
def paragraphs(text: str) -> list[str]:
    """Blocks split on blank lines. A post with no blank lines is split per line,
    since one-idea-per-line is LinkedIn's layout and each line is its own unit."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text.strip()) if b.strip()]
    if len(blocks) == 1 and "\n" in blocks[0]:
        blocks = [ln.strip() for ln in blocks[0].splitlines() if ln.strip()]
    return blocks


def sentences(par: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", par.strip())
    return [p.strip() for p in parts if p and re.search(r"\w", p)]


def words(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9$%][\w'$%.,-]*", text)


def _finditer(patterns: list[str], text: str, flags: int = re.I):
    for p in patterns:
        yield from re.finditer(p, text, flags)


def _snip(m: re.Match) -> str:
    return re.sub(r"\s+", " ", m.group(0)).strip()[:80]


def score_paragraph(par: str) -> dict:
    """scrub-rules.md score_paragraph(): marker hits per paragraph and the action.
    Overlapping hits on the same span count once (notably is in two lists)."""
    hits, spans = [], []
    for name, pats in DENSITY_MARKERS.items():
        for m in _finditer(pats, par):
            span = (m.start(), m.end())
            if any(s < span[1] and span[0] < e for s, e in spans):
                # The same words already counted. A reveal bridge or negative
                # parallelism still counts as its own kind: it changes the action.
                if name not in ALWAYS_SCRUB or any(h[0] == name for h in hits):
                    continue
            spans.append(span)
            hits.append((name, _snip(m)))
    n = len(hits)
    always = [h for h in hits if h[0] in ALWAYS_SCRUB]
    if n >= 3:
        action = "REWRITE_PARAGRAPH"
    elif always:
        action = "REPLACE"
    elif n == 2:
        action = "REPLACE_WEAKEST"
    else:
        action = "LEAVE"
    return {"hits": hits, "count": n, "action": action}


def em_dash_excess(text: str) -> int:
    n_words = len(text.split())
    cap = max(1, min(2, round(n_words / 100)))
    return max(0, text.count("\u2014") - cap)


def _opens_sentence(text: str, pos: int) -> bool:
    return re.search(r"(?:^|[.!?\n])\s*$", text[:pos]) is not None


def _hollow(m: re.Match, text: str) -> bool:
    for g in range(1, (m.lastindex or 0) + 1):
        pos = m.start(g)
        for w in m.group(g).split():
            if re.search(r"[0-9$%]", w):
                return False
            if w[:1].isupper() and not _opens_sentence(text, pos):
                return False
            pos += len(w) + 1
    items = [x for x in m.groups() if x]
    return all(x.lower().strip() in HOLLOW_ADJECTIVES or x.lower().strip() in ABSTRACT_NOUNS
               or x.lower().split()[-1] in ABSTRACT_NOUNS for x in items)


def triads(text: str) -> list[dict]:
    out, spans = [], []
    for p in TRIAD_PATTERNS:
        for m in re.finditer(p, text, re.I):
            span = (m.start(), m.end())
            if any(s < span[1] and span[0] < e for s, e in spans):
                continue
            spans.append(span)
            out.append({"text": _snip(m), "staged": p == NO_NO_JUST, "hollow": _hollow(m, text),
                        "start": m.start()})
    out.sort(key=lambda t: t["start"])
    over = len(out) >= 3
    kept = False
    for t in out:
        if t["hollow"] or t["staged"] or (over and kept):
            t["action"] = "REWRITE_AS_TWO_OR_FOUR"
        else:
            t["action"] = "LEAVE"
            kept = True
    return out


_EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\U0001F000-\U0001F2FF]")
_LINK = re.compile(r"https?://\S+|\bwww\.\S+|\blnkd\.in/\S+", re.I)
_HASHTAG = re.compile(r"(?<![\w&])#[A-Za-z]\w*")
_NAME = re.compile(r"\b[A-Z][a-zA-Z0-9]+")


def _has_named_entity(text: str) -> bool:
    for m in _NAME.finditer(text):
        if not _opens_sentence(text, m.start()) and m.group(0) not in ("I", "I'm", "I've", "I'd", "I'll"):
            return True
    return False


# --------------------------------------------------------------------- scan ---
def scan(text: str, kind: str = "post") -> Report:
    """Run every mechanical check. `kind` is post, comment or reply."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    raw = text
    inv = invisible_chars(raw)
    text = fix_safe(raw)[0].strip()   # scan what the reader sees
    F: list[Finding] = []

    def add(level, check, message, evidence=None, fix=""):
        F.append(Finding(level, check, message, list(evidence or []), fix))

    # Invisible characters: leakage, fixable without judgement.
    if inv:
        by = {}
        for h in inv:
            by[h["class"]] = by.get(h["class"], 0) + 1
        level = "warning" if set(by) <= {"odd-space"} else "blocker"
        add(level, "invisible-chars", "Invisible or look-alike characters: "
            + ", ".join(f"{n} {c}" for c, n in sorted(by.items())),
            [f"{h['codepoint']} {h['name']} at {h['index']}" for h in inv[:8]],
            "run scripts/tells.py --fix (changes no word)")

    # Forensic tier: one hit is enough.
    for group, pats in (("forensic-marker", FORENSIC_MARKERS), ("cutoff-disclaimer", CUTOFF_DISCLAIMERS),
                        ("template-blank", PHRASAL_TEMPLATES), ("outline-closer", OUTLINE_CLOSERS)):
        ev = [_snip(m) for m in _finditer(pats, text)]
        if ev:
            add("blocker", group, f"Forensic {group.replace('-', ' ')}: model leakage no human writes",
                ev, "delete it" if group != "template-blank" else "ask the author to fill it; never auto-fill")

    # Dashes (audit blocker 1).
    excess = em_dash_excess(text)
    if excess:
        add("blocker", "em-dash-density", f"{text.count(chr(0x2014))} em dashes, {excess} over the cap "
            "(about 1 per 100 words, 1-2 per post)", fix="keep the one doing most work; comma, colon or "
            "parentheses for the rest, never a period")
    en = re.findall(r"\w \u2013 \w|\w\u2013 \w|\w \u2013\w", text)
    dd = re.findall(r"\w\s*--\s*\w", text)
    if en or dd:
        add("blocker", "en-or-double-dash", f"{len(en)} en dash(es) and {len(dd)} double dash(es) between clauses",
            fix="comma or rewrite; number ranges like 7-9 stay")

    # Paragraph density (audit blocker 6).
    pars = paragraphs(text)
    par_report = []
    for i, p in enumerate(pars, 1):
        s = score_paragraph(p)
        par_report.append({"n": i, "count": s["count"], "action": s["action"],
                           "hits": [f"{k}: {v}" for k, v in s["hits"]]})
        if s["action"] == "REWRITE_PARAGRAPH":
            add("blocker", "marker-density", f"Paragraph {i}: {s['count']} markers (3+ = rewrite the paragraph "
                "in the author's register)", [f"{k}: {v}" for k, v in s["hits"]])
        elif s["action"] == "REPLACE":
            for k, v in s["hits"]:
                if k in ALWAYS_SCRUB and k != "sincerity_marker":
                    add("blocker", k.replace("_", "-"), f"Paragraph {i}: {k.replace('_', ' ')} (scrubbed on one hit)",
                        [v], "delete the bridge and let the next sentence stand" if k == "reveal_bridge"
                        else "rewrite as paired declaratives; flag for the author")
                elif k == "sincerity_marker":
                    add("warning", "sincerity-marker", f"Paragraph {i}: sincerity announcement", [v],
                        "delete it; keep the flat fact that follows, or ask for one")
        elif s["action"] == "REPLACE_WEAKEST":
            add("info", "marker-pair", f"Paragraph {i}: 2 markers (replace the weaker, leave the other)",
                [f"{k}: {v}" for k, v in s["hits"]])

    # Hedges (audit warning 18b).
    hedges = [_snip(m) for m in _finditer(HEDGES, text)]
    if hedges:
        add("warning", "hedge", "Hedges: keep only if the author wrote them", hedges)

    # Opener / closer.
    first_line = text.splitlines()[0] if text else ""
    opener = [_snip(m) for m in _finditer(OPENER_TELLS, first_line)]
    if opener:
        add("blocker" if kind == "post" else "warning", "opener-tell", "Cliche or announcement opener", opener,
            "open on the concrete moment instead")
    # The close is the last paragraph that is not just hashtags.
    body_pars = [p for p in paragraphs(text) if not re.fullmatch(r"(?:\s*#\w+)+\s*", p)]
    ending = body_pars[-1] if body_pars else ""
    closer_b = [_snip(m) for m in _finditer(CLOSER_BLOCKERS, ending, re.I | re.M)]
    if closer_b:
        add("blocker" if kind == "post" else "warning", "dead-closer", "Dead closing prompt", closer_b,
            "end with a specific question or a clean landing")
    closer_w = [_snip(m) for m in _finditer(CLOSER_TELLS, text, re.I | re.M)]
    if closer_w:
        add("warning", "cliche-closer", "Cliche closer", closer_w)

    # Rhythm (audit 18a).
    stacc = [_snip(m) for m in _finditer(STACCATO_TELLS, text)]
    if stacc:
        add("warning", "staccato", "Staccato / staged rhythm", stacc,
            "merge back into full sentences; never alternate long/short as a tactic")
    sents = [s for p in pars for s in sentences(p)]
    frags = [s for s in sents if len(s.split()) < 4 and not s.startswith("#")]
    if len(frags) > 2:
        add("warning", "fragments", f"{len(frags)} standalone fragments (cap 2 per post)", frags[:6],
            "fold the extras into a neighbouring sentence with a comma or colon")
    for i, p in enumerate(pars, 1):
        ss = sentences(p)
        lens = [len(s.split()) for s in ss]
        if len(ss) >= 4 and all(abs(n - mean(lens)) <= 3 for n in lens) \
                and not any(re.search(r"\b(because|which|when|after|although|while|since|unless)\b", s, re.I)
                            for s in ss):
            add("warning", "machine-flat", f"Paragraph {i} reads machine-flat ({len(ss)} sentences, all "
                f"{min(lens)}-{max(lens)} words, no working clause)", fix="edit one sentence, not the paragraph")

    # Triads (audit 14).
    tri = triads(text)
    bad = [t for t in tri if t["action"] != "LEAVE"]
    if bad:
        add("warning", "triad", f"{len(tri)} triad(s); {len(bad)} to rewrite (hollow, staged or over density)",
            [t["text"] + (" [hollow]" if t["hollow"] else "") + (" [staged]" if t["staged"] else "") for t in bad],
            "2 items, or 4 with one that breaks the pattern")

    # Passive (audit 18).
    passive = sum(1 for s in sents if any(re.search(p, s, re.I) for p in PASSIVE_TARGETS))
    if sents and passive / len(sents) > 0.10 and passive >= 2:
        add("warning", "passive", f"Passive voice in {passive} of {len(sents)} sentences (over 10%)")

    # Format.
    chars = len(text)
    n_words = len(text.split())
    links = _LINK.findall(text)
    tags = _HASHTAG.findall(text)
    emoji = _EMOJI.findall(text)
    if kind == "post":
        if links:
            add("blocker", "link-in-body", "External link in the body", links, "move it to the first comment")
        if chars > 3000:
            add("blocker", "too-long", f"{chars} characters: over LinkedIn's 3,000 limit")
        elif not (900 <= chars <= 1300 or 1500 <= chars <= 1900):
            add("warning", "length", f"{chars} characters: outside 900-1,300 (1,500-1,900 is fine for "
                "long-form with breaks)")
        if len(first_line) > 210:
            add("warning", "fold", f"First line is {len(first_line)} chars: the hook should land before "
                "'...see more' (210)")
        lines = text.splitlines()
        if len(lines) > 1 and lines[1].strip():
            add("warning", "no-break-after-hook", "No blank line after the hook")
        if len(tags) > 2:
            add("warning", "hashtags", f"{len(tags)} hashtags (more than 2)", tags)
        if len(emoji) > 3:
            add("warning", "emoji", f"{len(emoji)} emoji in prose (more than 2-3)", emoji[:8],
                "see sub-skills/emoji-detector.md")
        if n_words >= 200 and "\u2014" not in text and not tri and not re.search(r"[!?]", text):
            add("warning", "over-scrubbed", "Long post with zero em dashes, zero triads and no reaction: "
                "reads scrubbed flat", fix="restore what the author had")
        if not re.search(r"\d", text):
            add("warning", "no-number", "No number anywhere (the real check is an odd-precision number with "
                "a named referent; this is only its floor)")
        if not _has_named_entity(text):
            add("warning", "no-named-entity", "No named person, company, tool, place or date")
    elif kind in ("connect", "dm"):
        cap = 300 if kind == "connect" else 600
        if chars > cap:
            add("blocker" if kind == "connect" else "warning", "length",
                f"{chars} characters: a {'connection note is capped at 300' if kind == 'connect' else 'first DM over 600 reads like a pitch deck'}")
        pitch = [_snip(m) for m in _finditer(PITCH, text)]
        if pitch:
            add("blocker", "pitch-too-early", "Asks for time, a demo or money before they have replied", pitch,
                "earn the pitch: reference the exchange, add one useful thing, ask one easy question")
        if links:
            add("blocker", "link", f"Link in a {'connection note' if kind == 'connect' else 'first DM'}", links)
        filler = [_snip(m) for m in _finditer(CONNECT_FILLER, text)]
        if filler:
            add("warning", "generic-outreach", "Generic outreach line: cite the comment exchange instead", filler)
        if text.count("?") > 1:
            add("warning", "questions", f"{text.count('?')} questions: one easy question is enough")
        if len(emoji) > 1:
            add("warning", "emoji", f"{len(emoji)} emoji in outreach", emoji)
    else:
        lo, hi = (200, 350) if kind == "comment" else (0, 350)
        if kind == "comment" and not (lo <= chars <= hi):
            add("warning", "length", f"{chars} characters: comments land at 200-350")
        if kind == "reply" and chars > hi:
            add("warning", "length", f"{chars} characters: a reply over 350 reads like a second post")
        if kind == "comment" and n_words < 12:
            add("warning", "too-short", f"{n_words} words: under 12 gets near-zero ranking weight")
        opener_c = [_snip(m) for m in _finditer(COMMENT_OPENERS, first_line)]
        if opener_c:
            add("blocker", "generic-praise", "Generic-praise opener", opener_c, "open on the insight")
        if kind == "reply":
            if any(re.search(p, text, re.I) for p in REPLY_FORBIDDEN):
                add("blocker", "empty-reply", "Empty author reply (downranks the thread)",
                    fix="add a new detail, a name, or a follow-up question")
            elif not (re.search(r"\d|\?", text) or _has_named_entity(text)):
                add("warning", "reply-substance", "No new detail, name or question")
        if links:
            add("warning", "link", "Link in a comment", links)
        if len(emoji) > 1:
            add("warning", "emoji", f"{len(emoji)} emoji in a {kind}", emoji)
        if re.match(r"^\s*[\U0001F300-\U0001FAFF\u2600-\u27BF]", text):
            add("warning", "emoji-opener", "Opens with an emoji")
        dunk = [_snip(m) for m in _finditer(DUNK, text)]
        if dunk:
            add("warning", "dunk", "Reads as dunking on the author: disagree with the idea, never the person", dunk,
                "concede what is right first, then add the fact that changes the picture (T5)")

    order = {"blocker": 0, "warning": 1, "info": 2}
    F.sort(key=lambda f: order[f.level])
    verdict = "FAIL" if any(f.level == "blocker" for f in F) else \
        "REVIEW" if any(f.level == "warning" for f in F) else "CLEAN"
    stats = {"chars": chars, "words": n_words, "paragraphs": len(pars), "sentences": len(sents),
             "em_dashes": text.count("\u2014"), "triads": len(tri), "fragments": len(frags),
             "hashtags": len(tags), "emoji": len(emoji), "links": len(links),
             "max_paragraph_markers": max((p["count"] for p in par_report), default=0)}
    return Report(kind, verdict, stats, par_report, F, inv)


def render(rep: Report) -> str:
    icon = {"blocker": "BLOCKER", "warning": "warning", "info": "info"}
    out = [f"{rep.verdict}  ({rep.kind}: {rep.stats['chars']} chars, {rep.stats['words']} words, "
           f"{rep.stats['paragraphs']} paragraphs, max {rep.stats['max_paragraph_markers']} markers/paragraph)"]
    if not rep.findings:
        out.append("  no mechanical tells found")
    for f in rep.findings:
        out.append(f"  [{icon[f.level]}] {f.check}: {f.message}")
        for e in f.evidence[:6]:
            out.append(f"      - {e}")
        if f.fix:
            out.append(f"      fix: {f.fix}")
    dense = [p for p in rep.paragraphs if p["count"]]
    if dense:
        out.append("  paragraph density:")
        for p in dense:
            out.append(f"    P{p['n']}: {p['count']} -> {p['action']}  ({'; '.join(p['hits'][:5])})")
    out.append(f"  note: {rep.note}")
    return "\n".join(out)
