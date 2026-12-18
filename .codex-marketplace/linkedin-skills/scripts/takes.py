#!/usr/bin/env python3
"""Find the posts where the company's positions make the best quick takes.

    python3 scripts/takes.py rank --posts posts.json --own "Acme, Acme Inc" --top 10
    python3 scripts/takes.py rank --posts posts.json --json
    python3 scripts/takes.py positions                       # the position bank
    python3 scripts/takes.py log --url <post url> --author "Jane Doe" --pov POV-002 --template "T8 Position Bridge" --by "Sam"
    python3 scripts/takes.py rank --posts posts.json --competitors "RivalCo, OtherCo"   # adds the competitor signal
    python3 scripts/takes.py leads --people replies.json     # who replied to our comments AND fits the ICP
    python3 scripts/takes.py result --url <post url> --author-replied yes --replies 3 --connection no
    python3 scripts/takes.py report --by pov                 # author-reply rate per position (or signal / by / template)
    python3 scripts/takes.py icp                             # the ICP the ranker and the leads use

`rank` reads a JSON list of candidate posts, each an object with `url`,
`author`, `text` and optionally `author_title`, `author_tier`
(prospect / aspirational / peer / other; otherwise worked out from
`author_title` / `author_company` against icp.md),
`age_hours` or `posted_at` (ISO), `comments`, `reactions`, `sponsored`. It
scores each against positions.md in the memory folder and prints the action
(comment / quick-take / react / skip), the matching position, a comment
template and a reaction. `log` records a comment that went out, so the same post
or the same position on the same author is not used again too soon.

Standard library only; loads lib/positions.py by path, so it runs before
`pip install`. Run it from the user's working folder, not inside the bundle.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):
    key = f"bundle_{name}"
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, ROOT / "lib" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[key] = mod
    spec.loader.exec_module(mod)
    return mod


def _root(memory, args, create: bool):
    if args.memory:
        root = Path(args.memory).expanduser()
        if not root.is_dir():
            raise SystemExit(f"--memory {args.memory}: no such folder")
        return root
    loc = memory.resolve(plugin_data=args.plugin_data)
    print(loc.banner(), file=sys.stderr)
    if not loc.exists:
        if not create:
            return None
        memory.init(loc.path)
    return loc.path


def main(argv=None) -> int:
    memory = _load("memory")
    positions = _load("positions")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("rank", "positions", "log", "leads", "result", "report", "icp"))
    ap.add_argument("--memory", help="memory folder (default: the documented lookup)")
    ap.add_argument("--plugin-data", default="", help="the CLAUDE_PLUGIN_DATA path the skill text shows")
    ap.add_argument("--posts", help="rank: JSON file of candidate posts, or - for stdin")
    ap.add_argument("--own", default="", help="rank: the company's own names/handles, comma separated (skipped)")
    ap.add_argument("--top", type=int, help="rank: show only the first N")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--url", help="log: the post commented on")
    ap.add_argument("--author", default="", help="log: the post's author")
    ap.add_argument("--pov", default="", help="log: position id used, e.g. POV-002")
    ap.add_argument("--template", default="", help="log: comment template used")
    ap.add_argument("--by", default="", help="log: who posted the comment (team member); report: pov, signal, by or template")
    ap.add_argument("--signal", default="", help="log: the buying signal the post carried, if any")
    ap.add_argument("--competitors", default="", help="rank: competitor names, comma separated (competitor signal)")
    ap.add_argument("--people", help="leads: JSON list of people who replied (name, title, company, text, url)")
    for flag in ("author-replied", "connection", "profile-visit"):
        ap.add_argument(f"--{flag}", choices=("yes", "no"), help=f"result: {flag.replace('-', ' ')}")
    ap.add_argument("--replies", type=int, help="result: replies the comment got")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass

    root = _root(memory, args, create=args.cmd in ("log", "result"))
    if args.cmd == "icp":
        icp = positions.load_icp(root) if root else None
        print(json.dumps(icp, indent=1) if args.json else
              ("no ICP on file: fill icp.md in the memory folder (titles, seniority, industries, keywords, exclude)"
               if not icp else "\n".join(f"{k}: {', '.join(v) or '-'}" for k, v in icp.items())))
        return 0
    if args.cmd == "report":
        rows = positions.report(root, by=args.by or "pov") if root else []
        if args.json:
            print(json.dumps(rows, indent=1, ensure_ascii=False))
        elif not rows:
            print("no comments logged yet")
        else:
            print(f"{'group':28} {'comments':>8} {'results':>7} {'reply rate':>10} {'connects':>8}")
            for g in rows:
                rate = "-" if g["author_reply_rate"] is None else f"{g['author_reply_rate']:.0%}"
                flag = "" if g["enough"] else "  too few to say"
                flag += "  consider retiring" if g["retire_hint"] else ""
                print(f"{g['group'][:28]:28} {g['comments']:>8} {g['with_results']:>7} {rate:>10} {g['connections']:>8}{flag}")
        return 0
    if args.cmd == "result":
        if not args.url:
            ap.error("result needs --url")
        yn = lambda v: None if v is None else v == "yes"
        try:
            kid = positions.log_result(root, args.url, author_replied=yn(args.author_replied), replies=args.replies,
                                       connection=yn(args.connection), profile_visit=yn(args.profile_visit))
        except KeyError as e:
            print(f"refused: {e}", file=sys.stderr)
            return 2
        print(f"recorded results on {kid}")
        return 0
    if args.cmd == "leads":
        if not args.people:
            ap.error("leads needs --people")
        raw = sys.stdin.buffer.read().decode("utf-8") if args.people == "-" else \
            Path(args.people).read_text(encoding="utf-8")
        out = positions.warm_leads(json.loads(raw), root=root)
        if args.json:
            print(json.dumps(out, indent=1, ensure_ascii=False))
        else:
            print(out["note"])
            for i, lead in enumerate(out["leads"], 1):
                print(f"{i}. {lead['name']} ({lead['title']}, {lead['company']}) -> {lead['next']}\n"
                      f"   why: {lead['why']}\n   their words: {lead['exchange']}\n   thread: {lead['url']}")
            print(f"held back (not ICP, or nothing said): {out['held']}")
        return 0
    if args.cmd == "positions":
        rows = positions.positions(root) if root else []
        if args.json:
            print(json.dumps([{k: v for k, v in r.items() if not k.startswith("_")} for r in rows], indent=1,
                             ensure_ascii=False))
        elif not rows:
            print("no active positions yet: build them with linkedin-comment-drafter --mode positions")
        else:
            for r in rows:
                print(f"{r['id']}: {r.get('stance', '')}\n   proof: {r.get('proof', '')}\n   "
                      f"source: {r.get('source', '')}\n   topics: {r.get('topics', '')}")
        return 0
    if args.cmd == "log":
        if not args.url:
            ap.error("log needs --url")
        kid = positions.log_comment(root, args.url, author=args.author, pov=args.pov,
                                    template=args.template, by=args.by, signal=args.signal)
        print(f"logged {kid} in {Path(root) / 'comment-log.md'}")
        return 0
    if not args.posts:
        ap.error("rank needs --posts")
    raw = sys.stdin.buffer.read().decode("utf-8") if args.posts == "-" else \
        Path(args.posts).read_text(encoding="utf-8")
    try:
        posts = json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"refused: --posts is not valid JSON ({e})", file=sys.stderr)
        return 2
    if isinstance(posts, dict):
        posts = posts.get("posts", [])
    if not isinstance(posts, list):
        print("refused: --posts must be a JSON list of post objects", file=sys.stderr)
        return 2
    if root is None or not positions.positions(root):
        print("note: no position bank yet, so nothing can match; build it with "
              "linkedin-comment-drafter --mode positions", file=sys.stderr)
    if root is None or not positions.load_icp(root):
        print("note: no ICP on file (icp.md), so authors are tiered only when the posts say so", file=sys.stderr)
    rows = positions.rank_posts(posts, root=root, own_names=args.own.split(","),
                                competitors=args.competitors.split(","))
    if args.top:
        rows = rows[:args.top]
    print(json.dumps(rows, indent=1, ensure_ascii=False) if args.json else positions.render(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
