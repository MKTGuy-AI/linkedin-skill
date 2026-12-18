#!/usr/bin/env python3
"""Scan a draft for mechanical AI tells; optionally fix the meaning-free ones.

    python3 scripts/tells.py --file draft.md                  # post (default)
    python3 scripts/tells.py --text "Great post! ..." --kind comment
    python3 scripts/tells.py --file - --json < draft.md
    python3 scripts/tells.py --file draft.md --fix > clean.md  # invisible chars, odd spaces, curly quotes
    python3 scripts/tells.py --file draft.md --exit-code      # exit 1 when a blocker is found
    python3 scripts/tells.py --text "<note>" --kind connect   # connection note: 300 chars, no pitch, no link

The countable half of linkedin-humanizer Pass 1 and of the post audit, run as code
so the same draft always gets the same findings (rules: skills/linkedin-humanizer/
references/scrub-rules.md and sub-skills/post-audit.md). It is not a detector score
and a clean scan is not a pass: voice and taste stay with the skill and the judge.

`--fix` changes no word, dash or line break. Everything else it reports is for the
rewrite pass, which needs judgement. Standard library only; loads lib/tells.py by
path, so it runs before `pip install`.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _tells():
    spec = importlib.util.spec_from_file_location("bundle_tells", ROOT / "lib" / "tells.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclasses resolve the module by name
    spec.loader.exec_module(mod)
    return mod


def _utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--file", help="draft file, or - for stdin")
    src.add_argument("--text", help="draft text inline")
    ap.add_argument("--kind", choices=("post", "comment", "reply", "connect", "dm"), default="post")
    ap.add_argument("--json", action="store_true", help="machine-readable report")
    ap.add_argument("--fix", action="store_true",
                    help="print the text with invisible characters, odd spaces and curly quotes fixed")
    ap.add_argument("--exit-code", action="store_true", help="exit 1 when any blocker is found")
    args = ap.parse_args(argv)
    _utf8_stdio()

    if args.text is not None:
        text = args.text
    elif args.file == "-":
        text = sys.stdin.buffer.read().decode("utf-8")
    else:
        text = Path(args.file).read_text(encoding="utf-8")

    tells = _tells()
    if args.fix:
        fixed, changes = tells.fix_safe(text)
        sys.stdout.write(fixed)
        print("fixed: " + (", ".join(changes) if changes else "nothing to fix"), file=sys.stderr)
        return 0

    rep = tells.scan(text, kind=args.kind)
    if args.json:
        print(json.dumps(rep.to_dict(), indent=1, ensure_ascii=False))
    else:
        print(tells.render(rep))
    return 1 if args.exit_code and rep.verdict == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
