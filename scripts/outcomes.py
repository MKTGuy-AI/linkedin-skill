#!/usr/bin/env python3
"""Log what a published post did, and see which formulas work for this author.

    python3 scripts/outcomes.py log --ref C-004 --formula F7 --hours 48 \\
        --impressions 4120 --reactions 88 --comments 31 --plugin-data "${CLAUDE_PLUGIN_DATA}"
    python3 scripts/outcomes.py report --metric comments          # by formula
    python3 scripts/outcomes.py report --metric saves --by pillar --json

`log` appends one entry to outcomes.md in the author's memory folder (the
lookup in references/memory.md). `report` compares each formula with the
author's own median, so 1.0 means "a normal post for you". Groups under three
posts are shown and marked as too few: an anecdote is not a pattern.

Standard library only; loads lib/memory.py by path, so it runs before any
`pip install`. Run it from the user's working folder, not inside the bundle.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _memory():
    spec = importlib.util.spec_from_file_location("bundle_memory", ROOT / "lib" / "memory.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _root(memory, args) -> Path:
    if args.memory:
        root = Path(args.memory).expanduser()
        if not root.is_dir():
            raise SystemExit(f"--memory {args.memory}: no such folder")
        return root
    loc = memory.resolve(plugin_data=args.plugin_data)
    print(loc.banner(), file=sys.stderr)
    if not loc.exists:
        if args.cmd == "report":
            raise SystemExit("no memory folder yet: nothing has been logged")
        memory.init(loc.path)
    return loc.path


def render(rep: dict) -> str:
    if not rep["posts"]:
        return f"no outcomes with '{rep['metric']}' logged yet"
    lines = [f"{rep['metric']} by {rep['by']}: {rep['posts']} posts, your median {rep['median']:g}",
             f"  {'group':24} {'n':>3} {'vs you':>7} {'per 1k imp':>11}"]
    for g in rep["groups"]:
        rate = "-" if g["per_1k_impressions"] is None else f"{g['per_1k_impressions']:g}"
        flag = "" if g["enough"] else "   too few to say"
        lines.append(f"  {g['group'][:24]:24} {g['n']:>3} {g['relative']:>6.2f}x {rate:>11}{flag}")
    lines.append("  vs you = median of (this post / your median post). Evidence for planning, not a rule.")
    return "\n".join(lines)


def main(argv=None) -> int:
    memory = _memory()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("log", "report"))
    ap.add_argument("--memory", help="memory folder (default: the documented lookup)")
    ap.add_argument("--plugin-data", default="", help="the CLAUDE_PLUGIN_DATA path the skill text shows")
    ap.add_argument("--ref", help="log: post id, gold file, choices id (C-004) or URL")
    ap.add_argument("--formula", default="", help="log: hook formula id, e.g. F7")
    ap.add_argument("--pillar", default="", help="log: content pillar")
    ap.add_argument("--hours", type=int, help="log: hours after publishing the numbers were read")
    ap.add_argument("--source", default="pasted", help="log: where the numbers came from")
    ap.add_argument("--note", default="", help="log: one line of context")
    for m in memory.METRICS:
        ap.add_argument(f"--{m.replace('_', '-')}", dest=m, type=int, help=f"log: {m}")
    ap.add_argument("--metric", default="comments", choices=memory.METRICS, help="report: which number")
    ap.add_argument("--by", default="formula", choices=("formula", "pillar"), help="report: grouping")
    ap.add_argument("--json", action="store_true", help="report: machine-readable")
    args = ap.parse_args(argv)

    root = _root(memory, args)
    if args.cmd == "log":
        if not args.ref:
            ap.error("log needs --ref")
        metrics = {m: getattr(args, m) for m in memory.METRICS if getattr(args, m) is not None}
        try:
            oid = memory.log_outcome(root, args.ref, metrics, formula=args.formula, pillar=args.pillar,
                                     hours=args.hours, source=args.source, note=args.note)
        except ValueError as e:
            print(f"refused: {e}", file=sys.stderr)
            return 2
        print(f"logged {oid} in {root / 'outcomes.md'}")
        return 0
    rep = memory.outcome_summary(root, metric=args.metric, by=args.by)
    print(json.dumps(rep, indent=1) if args.json else render(rep))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
