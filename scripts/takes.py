#!/usr/bin/env python3
"""Find the posts where the company's positions make the best quick takes.

    python3 scripts/takes.py rank --posts posts.json --own "Acme, Acme Inc" --top 10
    python3 scripts/takes.py rank --posts posts.json --json
    python3 scripts/takes.py positions                       # the position bank
    python3 scripts/takes.py log --url <post url> --author "Jane Doe" --pov POV-002 --template "T8 Position Bridge"

`rank` reads a JSON list of candidate posts, each an object with `url`,
`author`, `text` and optionally `author_title`, `author_tier`
(prospect / aspirational / peer / other, e.g. from linkedin-engager-analytics),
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
    ap.add_argument("cmd", choices=("rank", "positions", "log"))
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
    ap.add_argument("--by", default="", help="log: who posted the comment (team member)")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass

    root = _root(memory, args, create=args.cmd == "log")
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
                                    template=args.template, by=args.by)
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
    rows = positions.rank_posts(posts, root=root, own_names=args.own.split(","))
    if args.top:
        rows = rows[:args.top]
    print(json.dumps(rows, indent=1, ensure_ascii=False) if args.json else positions.render(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
