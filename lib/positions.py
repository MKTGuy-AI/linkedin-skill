"""Position bank and take finder: where a company's view makes the best comment.

A B2B company's strongest LinkedIn surface is often not its own posts but the
comments it leaves on other people's: early, specific, and on the posts its
buyers already read. This module does the countable half of that:

- **positions.md** (memory): the company's points of view. Each has a stance,
  the reasoning, one proof, the *public source* of that proof (website page or
  the company's own post), topics, and the committee role it serves. Written
  only through `add_position(...)` with the author's explicit yes, the same
  rule as rubric.md.
- **comment-log.md** (memory): which post got which position, so the company
  never comments twice on one post and never drops the same position on the
  same author twice in two weeks.
- `rank_posts(posts)`: scores candidate posts by fit with a position (topic
  match), freshness (early comments are seen), saturation (a 300-comment thread
  buries you), velocity (reactions per hour), author tier (ICP fit from
  **icp.md**, prospects first) and live buying signals
  (`references/buying-signals.md`), skips sensitive and sponsored posts and
  authors a colleague already commented on today, and suggests the action
  (comment / quick-take / react / skip), the comment template and a reaction.
- `warm_leads(people)`: people who replied to a position comment, kept only
  when they fit the ICP; `log_result` / `report`: what each comment earned,
  rolled up per position, signal or team member.

The words of the comment stay with `linkedin-comment-drafter --mode position`.
Ranking is a deterministic aid, not taste: the same posts always rank the same.
Standard library only; loadable by path.
"""
from __future__ import annotations

import datetime as _dt
import importlib.util
import re
import sys
from pathlib import Path
from typing import Iterable, Optional

_HERE = Path(__file__).resolve().parent


def _memory():
    if __package__:
        from importlib import import_module
        return import_module(".memory", __package__)
    if "bundle_memory" in sys.modules:
        return sys.modules["bundle_memory"]
    spec = importlib.util.spec_from_file_location("bundle_memory", _HERE / "memory.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["bundle_memory"] = mod
    spec.loader.exec_module(mod)
    return mod


ROLES = ("economic buyer", "technical evaluator", "practitioner", "procurement", "champion")
TIERS = {"prospect": 1.0, "aspirational": 0.9, "peer": 0.7, "other": 0.5}
UNKNOWN_TIER = 0.6
REPEAT_DAYS = 14
MIN_RESULTS = 5      # a position needs this many comments with results before its rate means anything

# Buying signals: references/buying-signals.md is the prose; this table is what runs.
# (name, level, window in hours, patterns). `competitor` is filled from --competitors.
SIGNALS = [
    ("recommendation-request", "high", 2, [
        r"\bany (?:recommendations?|suggestions?)\b", r"\bcan anyone recommend\b", r"\bwho do you (?:use|recommend)\b",
        r"\blooking for (?:a|an) (?:good |reliable |solid )?(?:vendor|partner|contractor|consultant|tool|platform|"
        r"provider|company|firm|solution)\b", r"\brecommend (?:a|an) (?:vendor|contractor|tool|company|firm)\b",
        r"\bneed (?:a|an) recommendation\b"]),
    ("evaluation", "high", 24, [
        r"\balternatives? to\b", r"\bswitching (?:from|to)\b", r"\breplacing our\b", r"\bevaluating\b",
        r"\bshortlist(?:ed|ing)?\b", r"\bcomparing\b", r"\b\w+ vs\.? \w+", r"\bwhich (?:one|option|vendor) (?:would|should)\b"]),
    ("problem-statement", "medium", 12, [
        r"\bstruggling (?:with|to)\b", r"\bkeeps? (?:failing|breaking|happening)\b", r"\bbiggest (?:headache|challenge|problem)\b",
        r"\bcan'?t (?:figure out|seem to|get)\b", r"\bcomplaints? about\b", r"\bfrustrat(?:ed|ing)\b",
        r"\bwhat are we missing\b", r"\bdoesn'?t work\b"]),
    ("initiative", "medium", 48, [
        r"\bkicking off\b", r"\bRFP\b", r"\brequest for proposals?\b", r"\bplanning (?:our|a|the) (?:next|new)\b",
        r"\bbudget(?:ing)? for\b", r"\bnext phase\b", r"\bbreaking ground\b", r"\bgroundbreaking\b", r"\bpilot(?:ing)?\b"]),
    ("competitor", "medium", 48, []),
    ("hiring", "low", 120, [
        r"#hiring\b", r"\bwe'?re hiring\b", r"\bhiring (?:a|an|our)\b", r"\bjoin our .{0,30}team\b", r"\bopen role\b"]),
    ("growth-event", "low", 168, [
        r"\braised \$?\d", r"\bseries [a-e]\b", r"\bexpanding (?:to|into)\b", r"\bnew (?:facility|office|location|plant|site)\b",
        r"\bacquired\b", r"\bacquisition\b", r"\bopened (?:our|a) new\b"]),
]
BOOST = {"high": 0.20, "medium": 0.12, "low": 0.06}
SENIOR = re.compile(r"(?i)\b(owner|founder|co-founder|president|ceo|coo|cfo|cto|chief|vp|vice president|"
                    r"head of|director|partner|principal|general manager|gm)\b")

SENSITIVE = re.compile(r"(?i)\b(passed away|rest in peace|in memoriam|condolences?|funeral|grief|grieving|"
                       r"laid off|lost my job|layoffs?|diagnos\w*|cancer|miscarriage|suicide|"
                       r"shooting|war in|tragedy|tragic)\b")
SELF_PROMO = re.compile(r"(?i)(#hiring\b|\bwe'?re hiring\b|\bjob opening\b|\bopen role\b|\bjoin our team\b)")
CELEBRATION = re.compile(r"(?i)\b(congrat\w*|proud to|award|milestone|anniversary|promoted|welcome to the team)\b")
STOP = set("""about after again also another because been before being between both could does doing during
each from have having here into just more most much other over same should some such than that their them
then there these they this those through under until very what when where which while will with would your
yours ours were what's it's that's they're we're you're don't doesn't""".split())


# -------------------------------------------------------------- positions ---
def positions(root, status: str = "active") -> list[dict]:
    path = Path(root) / "positions.md" if root else None
    if not path or not path.is_file():
        return []
    entries = _memory().parse_entries(path.read_text(encoding="utf-8"))
    out = [e for e in entries if e["id"].startswith("POV-") and (not status or e["status"] == status)]
    for e in out:
        e["_topics"] = [t.strip().lower() for t in e.get("topics", "").split(",") if t.strip()]
    return out


def add_position(root, stance: str, proof: str, source: str, topics: Iterable[str], author_reply: str,
                 why: str = "", audience: str = "", avoid: str = "") -> str:
    """Write one position, only on the author's explicit yes. The proof must
    carry a public source: a URL, or `post:` plus a link or id of the company's
    own post. A stance with no public proof is an opinion, and opinions are the
    author's to state in their own words, not the bank's."""
    memory = _memory()
    if not memory.is_explicit_yes(author_reply):
        raise ValueError(f"positions.md changes only on the author's explicit yes; got {author_reply!r}")
    stance, proof, source = (memory._one_line(x or "") for x in (stance, proof, source))
    if not stance or not proof:
        raise ValueError("a position needs a stance and a proof")
    if not re.match(r"(?i)^(https?://|www\.|post:)\S", source):
        raise ValueError("the proof needs a public source: a URL, or post:<link or id> for the company's own post")
    topics = [memory._one_line(t).lower() for t in topics if memory._one_line(t)]
    if not topics:
        raise ValueError("a position needs at least one topic, or nothing can match it")
    path = Path(root) / "positions.md"
    Path(root).mkdir(parents=True, exist_ok=True)
    body = path.read_text(encoding="utf-8") if path.is_file() else (
        "# Positions\n\nThe company's points of view, each with a proof and its public source. "
        "Written only on the author's yes. Edit or retire by hand: change `active` to `retired`.\n")
    pid = memory._next_id(body, "POV")
    lines = [f"## {pid} · active", f"- stance: {stance}"]
    if why:
        lines.append(f"- why: {memory._one_line(why)}")
    lines += [f"- proof: {proof}", f"- source: {source}", f"- topics: {', '.join(topics)}"]
    if audience:
        lines.append(f"- audience: {memory._one_line(audience)}")
    if avoid:
        lines.append(f"- avoid: {memory._one_line(avoid)}")
    lines.append(f"- date: {memory.today()}")
    path.write_text(body.rstrip() + "\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
    return pid


# ------------------------------------------------------------ comment log ---
def log_comment(root, url: str, author: str = "", pov: str = "", template: str = "", by: str = "",
                signal: str = "") -> str:
    memory = _memory()
    path = Path(root) / "comment-log.md"
    Path(root).mkdir(parents=True, exist_ok=True)
    body = path.read_text(encoding="utf-8") if path.is_file() else (
        "# Comment log\n\nWhich post got which position, so nothing repeats.\n")
    kid = memory._next_id(body, "K")
    lines = [f"## {kid}", f"- date: {memory.today()}", f"- url: {memory._one_line(url)}"]
    for key, value in (("author", author), ("pov", pov), ("template", template), ("by", by), ("signal", signal)):
        if value:
            lines.append(f"- {key}: {memory._one_line(value)}")
    path.write_text(body.rstrip() + "\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
    return kid


def comment_log(root) -> list[dict]:
    path = Path(root) / "comment-log.md" if root else None
    if not path or not path.is_file():
        return []
    return [e for e in _memory().parse_entries(path.read_text(encoding="utf-8")) if e["id"].startswith("K-")]


# ----------------------------------------------------------------- ranking ---
def _words(text: str) -> set[str]:
    return {w[:7] for w in re.findall(r"[a-z][a-z'-]{3,}", text.lower()) if w not in STOP}


def _age_hours(post: dict, now: _dt.datetime) -> Optional[float]:
    if post.get("age_hours") is not None:
        try:
            return float(post["age_hours"])
        except (TypeError, ValueError):
            return None
    raw = post.get("posted_at")
    if not raw:
        return None
    try:
        t = _dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=_dt.timezone.utc)
    return max(0.0, (now - t).total_seconds() / 3600)


def freshness(hours: Optional[float]) -> float:
    if hours is None:
        return 0.5
    for limit, score in ((1, 1.0), (3, 0.85), (8, 0.65), (24, 0.45), (72, 0.2)):
        if hours <= limit:
            return score
    return 0.05


def saturation(comments) -> float:
    try:
        n = int(comments)
    except (TypeError, ValueError):
        return 0.7
    for limit, score in ((10, 1.0), (30, 0.8), (100, 0.55)):
        if n < limit:
            return score
    return 0.3


def fit(text: str, pov: dict) -> tuple[float, list[str]]:
    """Topic phrases count 2 each; shared content words with the stance and
    proof count 0.5 each, capped at 2. Normalised so 4 points = full fit."""
    low = text.lower()
    hits = [t for t in pov["_topics"] if re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", low)]
    shared = _words(text) & _words(pov.get("stance", "") + " " + pov.get("proof", "") + " " + pov.get("why", ""))
    raw = 2 * len(hits) + min(2.0, 0.5 * len(shared))
    return min(1.0, raw / 4), hits + sorted(shared)[:6]


def _template(post_text: str, pov: dict, quick: bool) -> str:
    if quick:
        return "T9 Quick Take"
    last = [ln for ln in post_text.strip().splitlines() if ln.strip()][-1:] or [""]
    if last[0].rstrip().endswith("?"):
        return "T2 Answer-the-Closing-Question"
    if re.search(r"\d", pov.get("proof", "")) and not re.search(r"\d", post_text):
        return "T8 Position Bridge"
    if re.search(r"\d", post_text):
        return "T3 Data-First"
    return "T1 Missing-Piece"


# ---------------------------------------------------------------------- ICP ---
def _terms(value: str) -> list[str]:
    """Comma list. A value still in template brackets ("[e.g. ...]") is empty."""
    value = (value or "").strip()
    if not value or value.startswith("["):
        return []
    return [t.strip().lower() for t in value.split(",") if t.strip()]


def load_icp(root) -> Optional[dict]:
    """The ICP from icp.md in memory: titles, seniority, industries, keywords,
    exclude (comma lists). None until it names at least one title or keyword:
    no ICP means no prospect tier and no warm leads, never a guessed one."""
    path = Path(root) / "icp.md" if root else None
    if not path or not path.is_file():
        return None
    # Line by line: an empty "- industries:" must stay empty, not borrow the next line.
    f = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\s*[-*]\s+([a-z_ ]+):[ \t]*(.*)$", line)
        if m:
            f.setdefault(m.group(1).strip().replace(" ", "_"), m.group(2).strip())
    icp = {k: _terms(f.get(k, "")) for k in ("titles", "seniority", "industries", "keywords", "exclude")}
    return icp if (icp["titles"] or icp["keywords"]) else None


def _has(terms: list[str], text: str) -> list[str]:
    low = text.lower()
    return [t for t in terms if re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", low)]


def icp_tier(person: dict, icp: Optional[dict]) -> tuple[str, str]:
    """(tier, why) for a person dict with title / company / headline.
    prospect: an ICP title (or keyword) and, when the ICP lists industries,
    an industry match too. aspirational: senior, but not an ICP title.
    other: excluded or no match. unknown: no ICP on file."""
    if not icp:
        return "unknown", "no ICP on file (icp.md)"
    title = str(person.get("title") or person.get("author_title") or "")
    rest = " ".join(str(person.get(k) or "") for k in ("company", "author_company", "headline"))
    everything = f"{title} {rest}"
    if not everything.strip():
        return "unknown", "no title or company to match against the ICP"
    ex = _has(icp["exclude"], everything)
    if ex:
        return "other", f"excluded: {', '.join(ex)}"
    t = _has(icp["titles"], title) or _has(icp["keywords"], everything)
    if t:
        if icp["industries"]:
            ind = _has(icp["industries"], everything)
            if not ind:
                return "aspirational" if SENIOR.search(title) else "other", \
                    f"title fits ({', '.join(t)}) but no ICP industry named"
            return "prospect", f"title {', '.join(t)}; industry {', '.join(ind)}"
        return "prospect", f"title {', '.join(t)}"
    sen = _has(icp["seniority"], title)
    if sen or SENIOR.search(title):
        return "aspirational", "senior, not an ICP title"
    return "other", "no ICP match"


# ------------------------------------------------------------------ signals ---
def detect_signals(text: str, competitors: Iterable[str] = ()) -> list[dict]:
    out = []
    comp = [c.strip() for c in competitors if c and c.strip()]
    for name, level, window, pats in SIGNALS:
        pats = pats if name != "competitor" else [r"(?<!\w)" + re.escape(c) + r"(?!\w)" for c in comp]
        ev = [m.group(0) for p in pats for m in re.finditer(p, text, re.I)]
        if ev:
            out.append({"signal": name, "level": level, "window_hours": window, "evidence": sorted(set(ev))[:3]})
    return out


def velocity(post: dict, hours: Optional[float]) -> float:
    """Reactions per hour since posting, as a 0-1 score. Unknown is middling."""
    try:
        reactions = float(post.get("reactions"))
    except (TypeError, ValueError):
        return 0.5
    if hours is None:
        return 0.5
    rate = reactions / max(hours, 0.25)
    for limit, score in ((50, 1.0), (20, 0.8), (5, 0.6), (1, 0.4)):
        if rate >= limit:
            return score
    return 0.2


# ----------------------------------------------------------------- ranking ---
def rank_posts(posts: list[dict], root=None, own_names: Iterable[str] = (), now: Optional[_dt.datetime] = None,
               pov_list: Optional[list[dict]] = None, log: Optional[list[dict]] = None,
               competitors: Iterable[str] = (), icp: Optional[dict] = None) -> list[dict]:
    """Rank candidate posts. Each post: url, author, text, and optionally
    author_title, author_company, author_tier (overrides the ICP tiering),
    age_hours or posted_at (ISO), comments, reactions, sponsored. Returns one row
    per post, best first, with action, score, position, signal, template,
    reaction and reasons.

    Score = 0.35 fit + 0.15 freshness + 0.1 thread size + 0.3 author tier
    + 0.1 velocity, plus the strongest live buying signal's boost
    (references/buying-signals.md). Who the author is outweighs how well the
    words match: with an ICP on file, an author outside it gets at most a
    quick take."""
    now = now or _dt.datetime.now(_dt.timezone.utc)
    povs = pov_list if pov_list is not None else positions(root)
    log = log if log is not None else comment_log(root)
    icp = icp if icp is not None else load_icp(root)
    comps = list(competitors)
    own = {o.strip().lower() for o in own_names if o and o.strip()}
    done_urls = {e.get("url", "").strip() for e in log}
    recent, today_authors = set(), {}
    for e in log:
        try:
            d = _dt.date.fromisoformat(e.get("date", "")[:10])
        except ValueError:
            continue
        a = e.get("author", "").strip().lower()
        if (now.date() - d).days <= REPEAT_DAYS and a and e.get("pov"):
            recent.add((a, e["pov"].strip()))
        if d == now.date() and a:
            today_authors[a] = e.get("by") or "the team"
    rows = []
    for post in posts:
        text = str(post.get("text") or "")
        url = str(post.get("url") or "").strip()
        author = str(post.get("author") or "").strip()
        given = str(post.get("author_tier") or "").strip().lower()
        if given:
            tier_name, tier_why = given, "tier given"
        else:
            tier_name, tier_why = icp_tier({"title": post.get("author_title"), "company": post.get("author_company"),
                                            "headline": post.get("author_headline")}, icp)
        tier = TIERS.get(tier_name, UNKNOWN_TIER)
        hours = _age_hours(post, now)
        row = {"url": url, "author": author, "author_tier": tier_name, "tier_why": tier_why, "age_hours": hours,
               "comments": post.get("comments"), "score": 0.0, "action": "skip", "pov": "", "stance": "",
               "signal": "", "signal_live": False, "matched": [], "template": "", "reaction": "", "reasons": []}
        skip = None
        if not text.strip():
            skip = "no post text: fetch it or ask the user to paste it"
        elif url and url in done_urls:
            skip = "already commented on this post (comment-log.md)"
        elif author.lower() in own:
            skip = "the company's own post: replies belong to linkedin-reply-handler"
        elif post.get("sponsored") or re.search(r"(?i)\b(promoted|sponsored)\b", str(post.get("label", ""))):
            skip = "sponsored post"
        elif SENSITIVE.search(text):
            skip = "sensitive topic: no brand position here (a human, plain comment only, if any)"
        elif author.lower() in today_authors:
            skip = f"{today_authors[author.lower()]} already commented on {author} today: one company comment per author per day"
        if skip:
            row["reasons"].append(skip)
            rows.append(row)
            continue
        best, best_fit, best_hits = None, 0.0, []
        for p in povs:
            f, hits = fit(text, p)
            if (author.lower(), p["id"]) in recent:
                f *= 0.5
                hits = hits + [f"(used on {author} in the last {REPEAT_DAYS} days)"]
            if f > best_fit:
                best, best_fit, best_hits = p, f, hits
        sigs = detect_signals(text, comps)
        boost, sig = 0.0, None
        for s in sigs:
            live = hours is None or hours <= s["window_hours"]
            b = BOOST[s["level"]] * (1 if live else 0.25)
            if b > boost:
                boost, sig = b, dict(s, live=live)
        fresh, sat, vel = freshness(hours), saturation(post.get("comments")), velocity(post, hours)
        score = round(0.35 * best_fit + 0.15 * fresh + 0.1 * sat + 0.3 * tier + 0.1 * vel + boost, 3)
        row.update(score=score, matched=best_hits)
        if best:
            row.update(pov=best["id"], stance=best.get("stance", ""))
        if sig:
            row.update(signal=sig["signal"], signal_live=sig["live"])
            row["reasons"].append(f"signal {sig['signal']} ({'live' if sig['live'] else 'window closed'}, "
                                  f"{sig['window_hours']}h window: {', '.join(sig['evidence'])})")
        row["reasons"].append(f"fit {best_fit:.2f}" + (f" with {best['id']}" if best else " (no position matches)"))
        row["reasons"].append(f"fresh {fresh:.2f}" + ("" if hours is None else f" ({hours:.0f}h old)"))
        row["reasons"].append(f"thread {sat:.2f}" + ("" if post.get("comments") is None else f" ({post.get('comments')} comments)"))
        row["reasons"].append(f"velocity {vel:.2f}")
        row["reasons"].append(f"author {tier:.2f} ({tier_name}: {tier_why})")
        need = 0.25 if (sig and sig["live"]) else 0.5
        eligible = best is not None and best_fit >= need
        hiring_only = sig and sig["signal"] == "hiring"
        promo = bool(SELF_PROMO.search(text)) and not (sig and sig["signal"] != "hiring")
        if eligible and not promo and not hiring_only:
            quick = (score < 0.6 and not (sig and sig["live"] and sig["level"] == "high")) \
                or (icp is not None and tier_name == "other")
            if icp is not None and tier_name == "other":
                row["reasons"].append("outside the ICP: a quick take at most")
            row["action"] = "quick-take" if quick else "comment"
            row["template"] = "T2 Answer-the-Closing-Question" if sig and sig["signal"] == "recommendation-request" \
                else _template(text, best, quick)
            row["reaction"] = "PRAISE" if CELEBRATION.search(text) else "INTEREST"
        elif tier_name in ("prospect", "aspirational"):
            row["action"] = "react"
            row["reaction"] = "PRAISE" if CELEBRATION.search(text) else "LIKE"
            row["reasons"].append("no position fits well enough to comment; a reaction keeps you visible to this author")
        else:
            row["reasons"].append("hiring / self-promotion post" if (promo or hiring_only)
                                  else "nothing to add from the company's positions")
        rows.append(row)
    order = {"comment": 0, "quick-take": 1, "react": 2, "skip": 3}
    rows.sort(key=lambda r: (order[r["action"]], -r["score"]))
    return rows


# --------------------------------------------------------------- warm leads ---
def warm_leads(people: list[dict], root=None, icp: Optional[dict] = None) -> dict:
    """People who replied to the company's position comments, kept only when they
    fit the ICP. Each person: name, title, company, text (their reply), url (the
    thread), and optionally pov and connected (bool). Without an ICP on file the
    list is empty and says why: a guessed ICP turns into DMs to the wrong people."""
    icp = icp if icp is not None else load_icp(root)
    memory = _memory()
    if not icp:
        return {"leads": [], "held": len(people), "note": "no ICP on file (icp.md): no warm leads until it is filled"}
    leads, held = [], []
    for p in people:
        tier, why = icp_tier(p, icp)
        rec = {"name": p.get("name", ""), "title": p.get("title", ""), "company": p.get("company", ""),
               "url": p.get("url", ""), "pov": p.get("pov", ""), "tier": tier, "why": why,
               "exchange": memory.quote_untrusted(str(p.get("text") or ""), 200),
               "next": "first DM" if p.get("connected") else "connection note"}
        if tier == "prospect" and str(p.get("text") or "").strip():
            leads.append(rec)
        else:
            held.append(rec)
    return {"leads": leads, "held": len(held), "held_people": held,
            "note": "draft only for leads; held people get a reply in the thread, not a DM"}


# ------------------------------------------------------------ results / report ---
RESULT_KEYS = ("author_replied", "replies", "connection", "profile_visit")


def log_result(root, url: str, author_replied: Optional[bool] = None, replies: Optional[int] = None,
               connection: Optional[bool] = None, profile_visit: Optional[bool] = None) -> str:
    """Add what a logged comment earned (24-72h later) to its comment-log entry."""
    path = Path(root) / "comment-log.md"
    if not path.is_file():
        raise KeyError("no comment-log.md yet")
    body = path.read_text(encoding="utf-8")
    marks = list(re.finditer(r"^## (K-\d+)[ \t]*$", body, re.M))
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(body)
        block = body[m.start():end]
        if re.search(r"^- url: " + re.escape(url.strip()) + r"[ \t]*$", block, re.M):
            block = re.sub(r"^- (?:author_replied|replies|connection|profile_visit): .*\n?", "", block, flags=re.M)
            add = []
            for key, value in (("author_replied", author_replied), ("replies", replies),
                               ("connection", connection), ("profile_visit", profile_visit)):
                if value is not None:
                    add.append(f"- {key}: {('yes' if value else 'no') if isinstance(value, bool) else int(value)}")
            block = block.rstrip("\n") + ("\n" + "\n".join(add) if add else "") + "\n\n"
            path.write_text((body[:m.start()] + block + body[end:].lstrip("\n")).rstrip("\n") + "\n", encoding="utf-8")
            return m.group(1)
    raise KeyError(f"no logged comment for {url}")


def report(root, by: str = "pov", min_n: int = MIN_RESULTS) -> list[dict]:
    """Per position (or signal, or team member): comments, how many have
    results, author-reply rate, connections. Under `min_n` results is marked
    too few; 10+ results with no author reply is flagged for retirement."""
    if by not in ("pov", "signal", "by", "template"):
        raise ValueError("by must be pov, signal, by or template")
    groups: dict[str, dict] = {}
    for e in comment_log(root):
        g = groups.setdefault(e.get(by) or "(none)", {"group": e.get(by) or "(none)", "comments": 0, "with_results": 0,
                                                        "author_replies": 0, "replies": 0, "connections": 0,
                                                        "profile_visits": 0})
        g["comments"] += 1
        if any(k in e for k in RESULT_KEYS):
            g["with_results"] += 1
            g["author_replies"] += e.get("author_replied") == "yes"
            g["connections"] += e.get("connection") == "yes"
            g["profile_visits"] += e.get("profile_visit") == "yes"
            try:
                g["replies"] += int(e.get("replies", 0))
            except ValueError:
                pass
    out = []
    for g in groups.values():
        n = g["with_results"]
        g["author_reply_rate"] = round(g["author_replies"] / n, 2) if n else None
        g["enough"] = n >= min_n
        g["retire_hint"] = n >= 10 and g["author_replies"] == 0 and g["connections"] == 0
        out.append(g)
    out.sort(key=lambda g: (not g["enough"], -(g["author_reply_rate"] or 0), -g["comments"]))
    return out


def render(rows: list[dict], top: Optional[int] = None) -> str:
    out = []
    shown = rows if top is None else rows[:top]
    for i, r in enumerate(shown, 1):
        head = f"{i}. [{r['action'].upper()}] {r['score']:.2f}  {r['author'] or '(no author)'}  {r['url']}"
        out.append(head)
        if r.get("signal"):
            out.append(f"   SIGNAL {r['signal']} ({'live: respond now' if r.get('signal_live') else 'window closed'})")
        if r["pov"]:
            out.append(f"   position {r['pov']}: {r['stance'][:110]}")
        if r["template"] or r["reaction"]:
            out.append(f"   template: {r['template'] or '-'}  reaction: {r['reaction'] or '-'}")
        if r["matched"]:
            out.append(f"   matched: {', '.join(r['matched'][:8])}")
        out.append(f"   why: {'; '.join(r['reasons'])}")
    counts = {}
    for r in rows:
        counts[r["action"]] = counts.get(r["action"], 0) + 1
    out.append("total: " + ", ".join(f"{n} {a}" for a, n in sorted(counts.items())))
    return "\n".join(out)
