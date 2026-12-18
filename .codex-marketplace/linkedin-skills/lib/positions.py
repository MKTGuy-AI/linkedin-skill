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
  buries you) and author tier (prospects from `linkedin-engager-analytics`
  first), skips sensitive and sponsored posts, and suggests the action
  (comment / quick-take / react / skip), the comment template and a reaction.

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
def log_comment(root, url: str, author: str = "", pov: str = "", template: str = "", by: str = "") -> str:
    memory = _memory()
    path = Path(root) / "comment-log.md"
    Path(root).mkdir(parents=True, exist_ok=True)
    body = path.read_text(encoding="utf-8") if path.is_file() else (
        "# Comment log\n\nWhich post got which position, so nothing repeats.\n")
    kid = memory._next_id(body, "K")
    lines = [f"## {kid}", f"- date: {memory.today()}", f"- url: {memory._one_line(url)}"]
    for key, value in (("author", author), ("pov", pov), ("template", template), ("by", by)):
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


def rank_posts(posts: list[dict], root=None, own_names: Iterable[str] = (), now: Optional[_dt.datetime] = None,
               pov_list: Optional[list[dict]] = None, log: Optional[list[dict]] = None) -> list[dict]:
    """Rank candidate posts. Each post: url, author, text, and optionally
    author_title, author_tier (prospect/aspirational/peer/other), age_hours or
    posted_at (ISO), comments, reactions, sponsored. Returns one row per post,
    best first, with action, score, position, template, reaction and reasons."""
    now = now or _dt.datetime.now(_dt.timezone.utc)
    povs = pov_list if pov_list is not None else positions(root)
    log = log if log is not None else comment_log(root)
    own = {o.strip().lower() for o in own_names if o and o.strip()}
    done_urls = {e.get("url", "").strip() for e in log}
    recent = set()
    for e in log:
        try:
            d = _dt.date.fromisoformat(e.get("date", "")[:10])
        except ValueError:
            continue
        if (now.date() - d).days <= REPEAT_DAYS and e.get("author") and e.get("pov"):
            recent.add((e["author"].strip().lower(), e["pov"].strip()))
    rows = []
    for post in posts:
        text = str(post.get("text") or "")
        url = str(post.get("url") or "").strip()
        author = str(post.get("author") or "").strip()
        tier_name = str(post.get("author_tier") or "").strip().lower()
        tier = TIERS.get(tier_name, UNKNOWN_TIER)
        hours = _age_hours(post, now)
        row = {"url": url, "author": author, "author_tier": tier_name or "unknown", "age_hours": hours,
               "comments": post.get("comments"), "score": 0.0, "action": "skip", "pov": "", "stance": "",
               "matched": [], "template": "", "reaction": "", "reasons": []}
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
        eligible = best is not None and best_fit >= 0.5
        fresh, sat = freshness(hours), saturation(post.get("comments"))
        score = round(0.5 * best_fit + 0.2 * fresh + 0.15 * sat + 0.15 * tier, 3)
        row.update(score=score, matched=best_hits)
        if best:
            row.update(pov=best["id"], stance=best.get("stance", ""))
        row["reasons"].append(f"fit {best_fit:.2f}" + (f" with {best['id']}" if best else " (no position matches)"))
        row["reasons"].append(f"fresh {fresh:.2f}" + ("" if hours is None else f" ({hours:.0f}h old)"))
        row["reasons"].append(f"thread {sat:.2f}" + ("" if post.get("comments") is None else f" ({post.get('comments')} comments)"))
        row["reasons"].append(f"author {tier:.2f} ({row['author_tier']})")
        promo = bool(SELF_PROMO.search(text))
        if eligible and not promo:
            quick = score < 0.6
            row["action"] = "quick-take" if quick else "comment"
            row["template"] = _template(text, best, quick)
            row["reaction"] = "PRAISE" if CELEBRATION.search(text) else "INTEREST"
        elif tier_name in ("prospect", "aspirational"):
            row["action"] = "react"
            row["reaction"] = "PRAISE" if CELEBRATION.search(text) else "LIKE"
            row["reasons"].append("no position fits well enough to comment; a reaction keeps you visible to this author")
        else:
            row["reasons"].append("hiring / self-promotion post" if promo else "nothing to add from the company's positions")
        rows.append(row)
    order = {"comment": 0, "quick-take": 1, "react": 2, "skip": 3}
    rows.sort(key=lambda r: (order[r["action"]], -r["score"]))
    return rows


def render(rows: list[dict], top: Optional[int] = None) -> str:
    out = []
    shown = rows if top is None else rows[:top]
    for i, r in enumerate(shown, 1):
        head = f"{i}. [{r['action'].upper()}] {r['score']:.2f}  {r['author'] or '(no author)'}  {r['url']}"
        out.append(head)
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
