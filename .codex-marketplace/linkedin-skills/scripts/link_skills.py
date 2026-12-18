#!/usr/bin/env python3
"""Make `.claude/skills/` point at `skills/`, on any OS, with no admin rights.

    python3 scripts/link_skills.py           # check, then repair what is broken
    python3 scripts/link_skills.py --check   # report only; exit 1 if a skill would not load
    python3 scripts/link_skills.py --undo    # remove the links, put git's stubs back

Claude Code finds a clone's skills through `.claude/skills/<name>`, a relative
symlink per skill. On Windows git checks those symlinks out as one-line text
files unless Developer Mode (or an elevated shell) and `core.symlinks=true` were
in place at clone time, and then not one skill loads. This script replaces each
broken entry with a directory junction on Windows (no admin needed) or a
relative symlink elsewhere. `skills/` stays the single source of truth: a
junction holds no content either, so nothing can drift.

In a git checkout the script also marks each repaired entry `skip-worktree`.
That is load-bearing, not cosmetic: without it, a `git reset --hard`, a branch
switch or a pull that rewrites `.claude/skills/` deletes files *through* the
junction, emptying `skills/` in the working tree (the commits are safe; `git
checkout -- skills` restores them). `assume-unchanged` does not prevent this;
`skip-worktree` does. Run `--undo` before deleting or renaming a skill.
Standard library only.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
MIRROR = ROOT / ".claude" / "skills"


def skill_names(root: Path = ROOT) -> list[str]:
    return sorted(p.name for p in (root / "skills").iterdir() if (p / "SKILL.md").is_file())


def state(entry: Path, target: Path) -> str:
    """ok | missing | stub (a text file standing in for a symlink) | wrong (points elsewhere)."""
    if not os.path.lexists(entry):
        return "missing"
    if entry.is_file() and not entry.is_symlink():
        return "stub"
    try:
        if entry.resolve() == target.resolve() and (entry / "SKILL.md").is_file():
            return "ok"
    except OSError:
        pass
    return "wrong"


def _remove(entry: Path) -> None:
    if entry.is_symlink() or entry.is_file():
        entry.unlink()
    elif entry.is_dir():
        # A junction or symlinked dir: rmdir removes the link, never the target's files.
        os.rmdir(entry)


def link(entry: Path, target: Path) -> str:
    if os.name == "nt":
        run = subprocess.run(["cmd", "/c", "mklink", "/J", str(entry), str(target)],
                             capture_output=True, text=True)
        if run.returncode != 0:
            raise OSError(run.stderr.strip() or run.stdout.strip() or "mklink /J failed")
        return "junction"
    os.symlink(os.path.relpath(target, entry.parent), entry, target_is_directory=True)
    return "symlink"


def _git(*args: str) -> bool:
    """Run git in the bundle root. False when git or the repo is not there."""
    if not (ROOT / ".git").exists():
        return False
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True).returncode == 0
    except OSError:
        return False


def undo(names: list[str]) -> int:
    paths = [f".claude/skills/{n}" for n in names]
    _git("update-index", "--no-skip-worktree", *paths)
    for name in names:
        entry = MIRROR / name
        if os.path.lexists(entry) and not (entry.is_file() and not entry.is_symlink()):
            _remove(entry)  # the link only; skills/ is untouched
    restored = _git("checkout", "--", *paths)
    print("links removed" + ("; git's entries restored" if restored else "; no git checkout to restore from"))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="report only, change nothing")
    ap.add_argument("--undo", action="store_true", help="remove the links and restore git's entries")
    args = ap.parse_args(argv)

    MIRROR.mkdir(parents=True, exist_ok=True)
    names = skill_names()
    if args.undo:
        return undo(names)
    broken = []
    for name in names:
        entry, target = MIRROR / name, SKILLS / name
        s = state(entry, target)
        if s != "ok":
            broken.append((name, s))
        print(f"{name:32} {s}")
    if not broken:
        print(f"all {len(names)} skills load from .claude/skills/")
        return 0
    if args.check:
        print(f"{len(broken)} of {len(names)} would not load: run without --check to repair")
        return 1
    made = set()
    for name, _ in broken:
        entry, target = MIRROR / name, SKILLS / name
        _remove(entry)
        made.add(link(entry, target))
        if state(entry, target) != "ok":
            print(f"{name}: still not loading after repair", file=sys.stderr)
            return 2
    print(f"repaired {len(broken)} ({', '.join(sorted(made))}); all {len(names)} skills load now")
    if _git("update-index", "--skip-worktree", *[f".claude/skills/{n}" for n, _ in broken]):
        print("marked skip-worktree: git will not rewrite (or delete through) these links")
    elif (ROOT / ".git").exists():
        print("WARNING: could not mark the links skip-worktree. Before any git reset, checkout or pull, run\n"
              "  python scripts/link_skills.py --undo\nor git may delete files in skills/ through the links.",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
