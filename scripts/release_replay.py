#!/usr/bin/env python3
"""Release replay (BACK-2856): run every ``reveal ...`` line the previous tag taught, on that tag and on a
candidate ref, in one fixture tree, and report commands that worked on the tag and now fail or lose output.

    python scripts/release_replay.py v0.136.0 HEAD --out ~/.cache/reveal-replay/0136-head

Sources: the OLD tag's shipped docs (extracted by this repo's scripts/doc_examples.py) plus the ``reveal ...``
lines of its --agent-help, help://quick and help://examples/<task> output. Fixture: the OLD tag's
tests/doc_command_fixture.py tree (the files its docs name), with its recorded Claude/Codex homes. Both sides
run in that one tree from a ``git archive`` of each ref, with a scrubbed environment, a fresh HOME, the real
XDG_CACHE_HOME (grammar cache) and no network (``unshare -rn``: Linux only). The working tree is not read.

Verdicts per command: ``ok``; ``tag-did-not-work`` (exit outside 0/1 on the tag, not a regression);
``now-fails`` (0/1 on the tag, another exit now); ``exit-0-1-changed``; ``output-gone``; ``output-shrank``
(under 60% of the tag's output). Rows that ran on both sides record what the tag printed that the candidate
lacks (``lost``: JSON key paths, else text lines). A built-in control appends an unknown flag on the candidate
side of one working command and must come back ``now-fails``, so a clean run is not a blind one.

Exit: 0 clean, 1 when any row is now-fails, exit-0-1-changed or output-gone, 2 when the control did not
register. Read the ``output-shrank`` rows and ``lost`` by hand: a renamed field or a shorter caveat is often
intended, and the CHANGELOG's Behavior changes should name it.
"""
import argparse
import concurrent.futures as cf
import json
import re
import shlex
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LIVE = ("ssl", "domain", "mysql", "cpanel", "autossl", "letsencrypt")  # live-host schemes
REGRESSIONS = ("now-fails", "exit-0-1-changed", "output-gone")
# Not --version: argparse prints the version and exits 0 before it reads a later unknown flag, so the
# "broken" side still worked (the first run of this harness caught exactly that).
CONTROL_ARGS = ["help://quick"]
CONTROL_BREAK = "--release-replay-control-unknown-flag"
BOOT = """
import os, sys
from pathlib import Path
tree = sys.argv[1]
sys.path[:] = [p for p in sys.path if p not in ("", os.getcwd())]
sys.path.insert(0, tree)
import reveal
if not Path(reveal.__file__).resolve().is_relative_to(Path(tree).resolve()):
    sys.exit(f"WRONGTREE {reveal.__file__}")
from reveal.main import main
sys.argv = ["reveal"] + sys.argv[2:]
main()
"""
DISCLOSURE = re.compile(r"^\s*(Rules?\b[^:]*:|⚠|ℹ|note:)")


def export(ref, out):
    sha = subprocess.check_output(["git", "-C", str(REPO), "rev-parse", f"{ref}^{{commit}}"], text=True, encoding="utf-8").strip()
    dest = out / "trees" / sha[:12]
    if not dest.exists():
        dest.mkdir(parents=True)
        data = subprocess.check_output(["git", "-C", str(REPO), "archive", sha])
        subprocess.run(["tar", "-x", "-C", str(dest)], input=data, check=True)
    return sha, dest


def build_fixture(tree, out):
    root = out / "fixture"
    shutil.rmtree(root, ignore_errors=True)
    code = ("import sys; sys.path[:0]=[sys.argv[1], sys.argv[1]+'/tests']\n"
            "from pathlib import Path\n"
            "from doc_command_fixture import *\n"
            "from claude_session_fixture import build_claude_home\n"
            "from codex_session_fixture import build_codex_home\n"
            "r=build_doc_command_tree(Path(sys.argv[2]))\n"
            "build_claude_home(r/'home', extra_sessions=CLAUDE_SESSIONS); build_codex_home(r/'home'); build_session_extras(r/'home')\n")
    subprocess.run([sys.executable, "-I", "-c", code, str(tree), str(root)], check=True)
    return root


def environment(root):
    home = root / "home"
    return {"HOME": str(home), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8",
            "XDG_CACHE_HOME": str(Path.home() / ".cache"), "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_DATA_HOME": str(home / ".local/share"), "REVEAL_DISK_CACHE": "0", "PYTHONHASHSEED": "0",
            "REVEAL_NO_UPDATE_CHECK": "1", "DATABASE_URL": "postgres://fixture", "VIRTUAL_ENV": "/fixture/venv",
            "PYTHONPATH": "/fixture/pythonpath"}


def run(tree, root, args):
    cmd = ["unshare", "-rn", sys.executable, "-c", BOOT, str(tree), *args]
    try:
        p = subprocess.run(cmd, cwd=root, env=environment(root), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return {"rc": "timeout", "out": "", "err": ""}
    if "WRONGTREE" in p.stderr:
        sys.exit(p.stderr)
    return {"rc": p.returncode, "out": p.stdout, "err": p.stderr}


def collect(old_tree, root):
    sys.path.insert(0, str(REPO / "scripts"))
    from doc_examples import documented_commands, shell_reveal_commands
    found = {}  # command text -> (source, tokens, doc shows it failing)
    for source, _line, tokens, failing in documented_commands(old_tree / "reveal" / "docs"):
        found.setdefault(shlex.join(tokens), (source, tokens, failing))
    doc_count = len(found)
    helps = [["--agent-help"], ["help://quick"], ["help://examples"]]
    tasks = run(old_tree, root, ["help://examples"])["out"]
    helps += [[u] for u in sorted(set(re.findall(r"help://examples/[\w-]+", tasks)))]
    for args in helps:
        for line in run(old_tree, root, args)["out"].splitlines():
            line = line.strip().lstrip("$ ").strip()
            if line.startswith("reveal "):
                line = re.split(r"\s{2,}#|\s{3,}", line)[0]
                try:
                    for _t, tokens in shell_reveal_commands(line):
                        if len(tokens) > 1:
                            found.setdefault(shlex.join(tokens), ("help:" + args[0], tokens, False))
                except AssertionError:
                    pass
    print(f"commands: {doc_count} from docs, {len(found) - doc_count} more from help")
    return found


def skip_reason(tokens):
    args = tokens[1:]
    if "|" in args:
        args = args[:args.index("|")]
    if not args:
        return "empty", args
    if any(t in (">", ">>", "||", "&&", ";", "2>&1", "&") or t.startswith((">", "2>", "$")) or "$(" in t for t in args):
        return "shell syntax", args
    if any(re.search(r"<(?!module>)[A-Za-z_ -]+>", t) for t in args):
        return "placeholder", args
    if args[0] in ("offline", "dev", "scaffold") or any(a in ("--fix", "--copy", "--stdin") for a in args):
        return "writes, downloads or reads stdin", args
    if any(a.startswith(tuple(s + "://" for s in LIVE)) for a in args) or args[0] in LIVE:
        return "needs a live host", args
    if "://" not in args[0] and re.search(r"[*?]", args[0]):
        return "shell glob", args
    return None, args


def verdict(old, new):
    errored = old["rc"] == 1 and not old["out"].strip() and re.search(r"(?m)^Error\b", old["err"])
    if old["rc"] not in (0, 1) or errored:
        return "tag-did-not-work"
    if new["rc"] != old["rc"]:
        if new["rc"] in (0, 1):
            return "exit-0-1-changed"
        return "now-fails"
    o, n = len(old["out"].strip()), len(new["out"].strip())
    if o and not n:
        return "output-gone"
    if o > 200 and n < o * 0.6:
        return "output-shrank"
    return "ok"


def keys(value, prefix=""):
    """Every JSON key path of a document; list items share one path."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield prefix + k
            yield from keys(v, prefix + k + ".")
    elif isinstance(value, list):
        for v in value:
            yield from keys(v, prefix + "[].")


def lost(old, new):
    """What the tag's stdout had that the candidate's lacks: JSON key paths, else text lines
    (rule and caveat lines left out, whitespace collapsed)."""
    try:
        a, b = json.loads(old), json.loads(new)
    except ValueError:
        def lines(text):
            return [" ".join(line.split()) for line in text.splitlines() if line.strip() and not DISCLOSURE.match(line)]
        have = set(lines(new))
        return "text", [line for line in lines(old) if line not in have]
    return "json", sorted(set(keys(a)) - set(keys(b)))


def control(old_tree, new_tree, root):
    """A command that works on the tag, broken on purpose on the candidate side: the harness must see it."""
    return verdict(run(old_tree, root, CONTROL_ARGS), run(new_tree, root, CONTROL_ARGS + [CONTROL_BREAK]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("old", help="the previous release tag, e.g. v0.136.0")
    parser.add_argument("new", help="the candidate ref, e.g. HEAD")
    parser.add_argument("--out", type=Path, default=Path.home() / ".cache" / "reveal-replay" / "latest",
                        help="work and report directory (trees, fixture, results.json)")
    args = parser.parse_args(argv)
    out = args.out.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    old_sha, old_tree = export(args.old, out)
    new_sha, new_tree = export(args.new, out)
    root = build_fixture(old_tree, out)
    commands = collect(old_tree, root)
    todo, skipped = [], []
    for text, (source, tokens, failing) in commands.items():
        reason, cmd_args = skip_reason(tokens)
        if reason or failing:
            skipped.append({"cmd": text, "source": source, "why": reason or "doc shows it failing"})
        else:
            todo.append((text, source, cmd_args))
    print(f"running {len(todo)}, skipping {len(skipped)}")
    results = {}
    clean = ["git", "-C", str(root), "clean", "-fdq"]  # a documented --output must not feed the other side
    for side, tree in (("old", old_tree), ("new", new_tree)):
        subprocess.run(clean, check=True)
        with cf.ThreadPoolExecutor(6) as pool:
            results[side] = list(pool.map(lambda t, tree=tree: run(tree, root, t[2]), todo))
    rows = [{"cmd": t[0], "source": t[1], "argv": t[2], "verdict": verdict(o, n),
             "old_rc": o["rc"], "new_rc": n["rc"], "old_len": len(o["out"]), "new_len": len(n["out"]),
             "old_err": o["err"][-600:], "new_err": n["err"][-900:],
             "lost": lost(o["out"], n["out"]) if o["rc"] in (0, 1) and n["rc"] in (0, 1) else None}
            for t, o, n in zip(todo, results["old"], results["new"])]
    control_verdict = control(old_tree, new_tree, root)
    dirty = subprocess.run(["git", "-C", str(root), "status", "--short"], capture_output=True, text=True,
                           encoding="utf-8").stdout
    (out / "results.json").write_text(json.dumps(
        {"old": [args.old, old_sha], "new": [args.new, new_sha], "rows": rows, "skipped": skipped,
         "control": control_verdict, "fixture_changes": dirty}, indent=1), encoding="utf-8")
    verdicts = Counter(r["verdict"] for r in rows)
    print(dict(verdicts))
    print(dict(Counter(s["why"] for s in skipped)))
    print(f"rows that lost output (read by hand): {sum(1 for r in rows if r['lost'] and r['lost'][1])}")
    print(f"control (an unknown flag on the candidate side): {control_verdict}")
    print(f"report: {out / 'results.json'}")
    if control_verdict != "now-fails":
        print("FAIL: the control did not register as now-fails; this run proves nothing")
        return 2
    for row in rows:
        if row["verdict"] in REGRESSIONS:
            print(f"  {row['verdict']}: {row['cmd']}  ({row['old_rc']} -> {row['new_rc']})")
    return 1 if any(verdicts[v] for v in REGRESSIONS) else 0


if __name__ == "__main__":
    sys.exit(main())
