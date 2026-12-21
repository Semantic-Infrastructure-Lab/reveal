#!/usr/bin/env python3
"""Release sweep (BACK-2934): ask an installed reveal for what users get wrong, and report crashes, masked errors
and accepted nonsense. ``release_replay.py`` replays what the last release taught; this covers what nobody wrote down.

    python scripts/release_sweep.py HEAD                 # build the ref, install it in a throwaway venv, run all
    python scripts/release_sweep.py HEAD --only values   # one part: fuzz, values or mcp
    python scripts/release_sweep.py --venv DIR           # an environment that already has reveal-cli[all]

Three parts, each on small fixtures of its own:

* ``fuzz``: every file type with hostile bodies (empty, binary, NUL, UTF-16, 5,000 nested brackets, ...), as text and
  JSON, and every directory noun over each kind of body.
* ``values``: every option a noun declares (``help://schemas/NOUN``) given bad values.
* ``mcp``: requests that fail or half-fail, through MCP ``reveal_run`` and the CLI: the tool must say what the CLI says.

Failures (exit 1): a traceback, an exit code outside 0-3, a hang, a JSON answer that does not parse, a Python error
text in an answer, an exit 3 a bad value caused, and an MCP error that hides the CLI's reason. Rows marked ``read`` are
not failures: a bad value that was accepted is right for a free-text option and a silent drop for the rest, which only
a reader can tell. A built-in control (a stand-in that prints a traceback) must be flagged, or the run exits 2.

Each child gets a fresh HOME and XDG config/data directory (documented commands write settings there) and keeps the
real XDG_CACHE_HOME, which holds the grammars. A run takes a few minutes; run it by hand before a release (RELEASING.md).
"""
import argparse
import concurrent.futures as cf
import json
import os
import random
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PARTS = ("fuzz", "values", "mcp")
FAILURES = ("traceback", "exit-code", "hang", "bad-json", "python-error", "exit-3", "masked")
PYTHON_ERRORS = ("object has no attribute", "list index out of range", "'NoneType'", "KeyError:", "TypeError:",
                 "maximum recursion", "UnboundLocalError")

EXTENSIONS = (".py .js .ts .tsx .rs .go .java .kt .scala .c .cpp .h .cs .rb .php .swift .lua .zig .dart .ex .sh .bat "
              ".ps1 .sql .md .json .jsonl .yaml .toml .xml .html .csv .ini .conf .ipynb .tf .proto .graphql .css .gd "
              ".r .m .vue .svelte .xlsx .docx .pptx .odt .db").split()
NAMES = ("Dockerfile", "Makefile", "nginx.conf", "package.json", "pyproject.toml", "go.mod", "Cargo.toml", ".env")
BODIES = {
    "empty": b"", "binary": bytes(random.Random(7).randrange(256) for _ in range(2000)), "nul": b"a\x00b\x00\n" * 20,
    "bom": b"\xef\xbb\xbf{ }\n", "utf16": "x = 1\n".encode("utf-16"), "braces": b"{" * 3000,
    "nest": b"[" * 5000 + b"]" * 5000, "longline": b"a" * 300000, "crlf": b"\r\r\r\n\r", "scalar": b"42\n",
    "nulljson": b"null\n", "list": b"[1,2]\n", "unterminated": b'"""\n/*\n<!--\n```\n---\n',
    "badfront": b"---\n: [\n---\n# t\n", "dashes": b"- - - -\n" * 50,
}
DIRECTORY_REQUESTS = ("check {}", "metrics {}", "ast {}", "imports {}", "surface {}", "contracts {}", "overview {}",
                      "pack {}", "markdown {}", "patches {}", "calls {} --rank callers")
# One or more ordinary requests per noun, each of which every declared option is then added to.
VALUE_TARGETS = {
    "calls": ("src --callers g", "src --callees f", "src --sort=-callers"), "ast": ("src",),
    "imports": ("src", "src --sort=-fan-in"), "metrics": ("src", "src --view hotspots"), "overview": (".",),
    "surface": ("src",), "contracts": ("src",), "pack": ("src",), "patches": ("tests", "tests --view pressure"),
    "markdown": (".",), "git": (".", ". --view history"), "json": ("j.json/a",), "sqlite": ("db.sqlite",),
    "diff": ("src/a.py src/b.py",), "claude": ("sessions --base-path nosessions",), "codex": ("sessions",), "env": ("",),
}
NUMERIC = ("integer", "int", "number")
MCP_TARGETS = ("onlybroken", "src", "tests", "onlybroken/b.py", "bin.py", "nofile.py")
MCP_FORMS = ("calls {} --callers zz", "calls {} --callees f", "calls {} --sort=-callers", "imports {}",
             "imports {} --unused", "imports {} --sort=-fan-in", "ast {}", "metrics {}", "metrics {} --view hotspots",
             "surface {}", "contracts {}", "overview {}", "pack {}", "patches {}", "patches {} --view pressure",
             "markdown {}", "check {}", "{}", "{} --grep zz", "{} nosuchelement")
MCP_REQUESTS = (
    "json bad.json", "json bad.json/a", "json src/app.py", "sqlite bad.db", "sqlite nope.db", "xlsx bad.xlsx",
    "xlsx nope.xlsx", "git . --ref nosuchref", "git . --view history --ref nosuchref", "git src/app.py@nosuchref",
    "git src/a.py --view blame --element zz", "diff onlybroken src", "diff src/app.py nope.py",
    "overview . --against nosuchref", "pack . --since nosuchref", "check --changed nosuchref..HEAD",
    "claude sessions --base-path nodir", "claude session/zz", "codex nosuch", "env NOPE_VAR_X", "help://nosuch",
    "imports . --importers nope.py", "src/broken.py broken", "d.md zz", "overview --nosuchflag", "nosuchnoun src",
)
MCP_CLIENT = """
import asyncio, json, sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
async def main():
    server, env, cwd, requests = json.load(sys.stdin)
    answers = []
    async with stdio_client(StdioServerParameters(command=server, env=env, cwd=cwd)) as (r, w):
        async with ClientSession(r, w) as session:
            await session.initialize()
            for args in requests:
                result = await session.call_tool('reveal_run', {'args': args})
                answers.append([bool(result.is_error), ''.join(getattr(c, 'text', '') for c in result.content)])
    print(json.dumps(answers))
asyncio.run(main())
"""


def child_environment(home):
    keep = {k: os.environ[k] for k in ("PATH", "LANG", "SYSTEMROOT", "TMPDIR") if k in os.environ}
    return {**keep, "HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_DATA_HOME": str(home / ".local" / "share"),
            "XDG_CACHE_HOME": os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache")),
            "PYTHONIOENCODING": "utf-8", "REVEAL_DISK_CACHE": "0", "REVEAL_NO_UPDATE_CHECK": "1"}


def run(reveal, args, cwd, timeout=60):
    """One CLI request in a fresh HOME: {'rc', 'out', 'err'}; rc is 'hang' past the timeout."""
    with tempfile.TemporaryDirectory(prefix="reveal-sweep-home-") as home:
        try:
            p = subprocess.run([*reveal, *args], cwd=cwd, env=child_environment(Path(home)), capture_output=True,
                               timeout=timeout, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return {"rc": "hang", "out": "", "err": ""}
    return {"rc": p.returncode, "out": p.stdout.decode("utf-8", "replace"), "err": p.stderr.decode("utf-8", "replace")}


def judge(args, answer):
    """What is wrong with *answer* whatever was asked, or None. Exits 0-3 are the contract; 3 is an honest loss."""
    text = answer["out"] + answer["err"]
    if answer["rc"] == "hang":
        return "hang"
    if "Traceback (most recent" in text:
        return "traceback"
    if answer["rc"] not in (0, 1, 2, 3):
        return "exit-code"
    if args[-1:] == ["json"] and "--format" in args and answer["rc"] != 2:
        try:
            json.loads(answer["out"])
        except ValueError:
            return "bad-json"
    return "python-error" if any(e in text for e in PYTHON_ERRORS) else None


def judge_value(kind, value, answer, plain):
    """``judge``, then what a bad *value* of a *kind* option did to an answer that is fine without it."""
    if answer["rc"] == 3 and plain["rc"] != 3:
        return "exit-3"
    if answer["rc"] not in (0, 1):
        return None
    if kind in NUMERIC:
        return None if value == "999999999999999999999" else "read: accepted as a number"
    return "read: accepted an empty value" if value == "" else "read: accepted"


def judge_mcp(cli, is_error, message):
    """The MCP answer must fail when the CLI does, and give the CLI's reason rather than a stand-in for it."""
    if "Internal error" in message or "{'type'" in message:
        return "masked"
    if cli["rc"] == 2 and not is_error:
        return "masked"
    return None


def pool(work, jobs):
    with cf.ThreadPoolExecutor(min(8, (os.cpu_count() or 2))) as executor:
        return list(executor.map(work, jobs))


def row(part, args, verdict, answer):
    lines = (answer["err"].strip() or answer["out"].strip()).splitlines()
    return {"part": part, "cmd": shlex.join(["reveal", *args]), "verdict": verdict, "rc": answer["rc"],
            "says": lines[-1][:200] if lines else "", "tail": (answer["err"] or answer["out"])[-800:]}


# --- fixtures ----------------------------------------------------------------------------------

def put(root, name, body):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body if isinstance(body, bytes) else body.encode("utf-8"))


def build_project(root, broken=True):
    """A small git project. ``mcp`` wants its *broken* files; ``values`` does without the ones that do not parse, so
    an exit 3 there is the value's doing."""
    files = {
        "src/a.py": "import os\n\ndef f():\n    return g()\n\ndef g():\n    return os.sep\n",
        "src/b.py": "from a import f\n\ndef h(x):\n    return f()\n",
        "src/app.py": "from a import f\n\ndef main():\n    return f()\n",
        "src/broken.py": "def broken(:\n    pass\n",
        "tests/test_a.py": "from unittest.mock import patch\n\n@patch('a.g')\ndef test_f(m):\n    pass\n",
        "onlybroken/b.py": "def broken(:\n", "bin.py": b"\x00\x01\x02\xff" * 50, "d.md": "# T\n\ntext [x](nope.md)\n",
        "j.json": '{"a": [1, 2]}\n', "bad.json": "{oops", "bad.db": "not a database\n", "bad.xlsx": "not a zip\n",
    }
    for name, body in files.items():
        if broken or "broken" not in name:
            put(root, name, body)
    (root / "nosessions").mkdir()
    con = sqlite3.connect(root / "db.sqlite")
    con.execute("create table t(a)")
    con.commit()
    con.close()
    git = ["git", "-C", str(root), "-c", "user.email=t@example.com", "-c", "user.name=t"]
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "init"]):
        subprocess.run([*git, *args], check=True)


# --- the three parts ---------------------------------------------------------------------------

def fuzz(venv, work):
    root = work / "fuzz"
    jobs = []
    for body, data in BODIES.items():
        for name in [f"f{ext}" for ext in EXTENSIONS] + list(NAMES):
            put(root, f"{body}/{name}", data)
            jobs += [[f"{body}/{name}"], [f"{body}/{name}", "--format", "json"]]
        jobs += [[*shlex.split(form.format(body)), "--format", "json"] for form in DIRECTORY_REQUESTS]
    answers = pool(lambda args: run(venv["reveal"], args, root), jobs)
    return len(jobs), [row("fuzz", a, v, r) for a, r in zip(jobs, answers) if (v := judge(a, r))]


def option_values(reveal, noun, root):
    """(flag, type, bad values) of each option the noun's schema gives a CLI flag that takes a value."""
    answer = run(reveal, [f"help://schemas/{noun}", "--format", "json"], root)
    for spec in json.loads(answer["out"]).get("query_params", {}).values():
        cli, kind = spec.get("cli") or {}, spec.get("type")
        if not cli.get("flags") or kind in ("boolean", "flag") or cli.get("action") in ("store_true", "store_false"):
            continue
        yield cli["flags"][0], kind, (("-1", "abc", "1.5", "999999999999999999999", "") if kind in NUMERIC
                                      else ("zzz_bogus", "", "-1"))


def values(venv, work):
    root = work / "values"
    build_project(root, broken=False)
    jobs = [([noun, *shlex.split(target)], flag, kind, value)
            for noun, targets in VALUE_TARGETS.items() for flag, kind, bad in option_values(venv["reveal"], noun, root)
            for target in targets for value in bad]
    bases = sorted({shlex.join(base) for base, *_ in jobs})
    plain = dict(zip(bases, pool(lambda b: run(venv["reveal"], shlex.split(b), root), bases)))
    answers = pool(lambda job: run(venv["reveal"], [*job[0], f"{job[1]}={job[3]}"], root), jobs)
    rows = []
    for (base, flag, kind, value), answer in zip(jobs, answers):
        args = [*base, f"{flag}={value}"]
        verdict = judge(args, answer) or judge_value(kind, value, answer, plain[shlex.join(base)])
        if verdict:
            rows.append(row("values", args, verdict, answer))
    return len(jobs), rows


def mcp(venv, work):
    root = work / "mcp"
    build_project(root)
    requests = [shlex.split(form.format(target)) for target in MCP_TARGETS for form in MCP_FORMS]
    requests += [shlex.split(request) for request in MCP_REQUESTS]
    shares = [requests[n::4] for n in range(4)]  # one stdio session answers one request at a time

    def session(share):
        with tempfile.TemporaryDirectory(prefix="reveal-sweep-home-") as home:
            request = json.dumps([venv["mcp"], child_environment(Path(home)), str(root), share])
            p = subprocess.run([venv["python"], "-c", MCP_CLIENT], input=request, capture_output=True, text=True,
                               encoding="utf-8", timeout=900)
        if p.returncode:
            sys.exit(f"the MCP session failed:\n{p.stderr[-2000:]}")
        return json.loads(p.stdout)

    told = [answer for answers in pool(session, shares) for answer in answers]
    asked = [args for share in shares for args in share]
    answers = pool(lambda args: run(venv["reveal"], args, root), asked)
    rows = []
    for args, answer, (is_error, message) in zip(asked, answers, told):
        verdict = judge(args, answer) or judge_mcp(answer, is_error, message)
        if verdict:
            rows.append({**row("mcp", args, verdict, answer), "mcp_says": message[:300], "mcp_error": is_error})
    return len(asked), rows


# --- the environment and the report ------------------------------------------------------------

def programs(venv):
    scripts = venv / ("Scripts" if os.name == "nt" else "bin")
    return {"python": str(scripts / "python"), "reveal": [str(scripts / "reveal")], "mcp": str(scripts / "reveal-mcp")}


def install(ref, work):
    """A venv holding *ref* as a user installs it: built from ``git archive``, so the working tree is not read."""
    tree, venv = work / "tree", work / "venv"
    tree.mkdir()
    data = subprocess.check_output(["git", "-C", str(REPO), "archive", ref])
    subprocess.run(["tar", "-x", "-C", str(tree)], input=data, check=True)
    subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}  # a set PYTHONPATH makes pip skip the install
    subprocess.run([programs(venv)["python"], "-m", "pip", "install", "-q", f"{tree}[all]"], check=True, env=env)
    shutil.rmtree(tree)
    return venv


def control(work):
    """A stand-in reveal that crashes: ``judge`` must flag it, or a clean report means nothing."""
    crash = [sys.executable, "-c", "raise SystemError('control')"]
    return judge([], run(crash, [], work))


def report(counts, rows, out):
    groups = defaultdict(list)
    for r in rows:
        groups[r["verdict"], r["says"] if not r["verdict"].startswith("read") else ""].append(r)
    for part, count in counts.items():
        failed = sum(1 for r in rows if r["part"] == part and r["verdict"] in FAILURES)
        to_read = sum(1 for r in rows if r["part"] == part) - failed
        print(f"{part}: {count} requests, {failed} failed, {to_read} to read")
    for (verdict, says), members in sorted(groups.items(), key=lambda g: (g[0][0].startswith("read"), -len(g[1]))):
        if verdict in FAILURES:
            print(f"\n[{len(members)}] {verdict}: {says}\n    e.g. {members[0]['cmd']}  (exit {members[0]['rc']})")
    out.write_text(json.dumps({"counts": counts, "rows": rows}, indent=1), encoding="utf-8")
    print(f"\nreport: {out}")
    return any(r["verdict"] in FAILURES for r in rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("ref", nargs="?", help="the candidate ref to build and install, e.g. HEAD")
    parser.add_argument("--venv", type=Path, help="use this environment instead; it needs reveal-cli[all]")
    parser.add_argument("--only", choices=PARTS, action="append", help="run this part (repeatable; default: all)")
    parser.add_argument("--out", type=Path, default=Path.home() / ".cache" / "reveal-sweep.json", help="the JSON report")
    args = parser.parse_args(argv)
    if bool(args.ref) == bool(args.venv):
        parser.error("name a ref to build, or --venv DIR")
    with tempfile.TemporaryDirectory(prefix="reveal-sweep-") as directory:
        work = Path(directory)
        venv = programs(args.venv.expanduser().resolve() if args.venv else install(args.ref, work))
        if control(work) != "traceback":
            print("FAIL: the control was not flagged; this run proves nothing")
            return 2
        counts, rows = {}, []
        for part in args.only or PARTS:
            counts[part], found = {"fuzz": fuzz, "values": values, "mcp": mcp}[part](venv, work)
            rows += found
            print(f"{part}: {counts[part]} requests done", flush=True)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        return int(report(counts, rows, args.out))


if __name__ == "__main__":
    sys.exit(main())
