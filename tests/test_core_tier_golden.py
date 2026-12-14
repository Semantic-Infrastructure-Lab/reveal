"""Core-five tier: golden text output and text/JSON parity (BACK-1601).

Five operations carry about 90% of real reveal use: extract an element, extract
a markdown section, ``--grep``, outline a file, read a line range. Their text
output is what agents read, so it is pinned here byte for byte, across the
conformance fixture languages (the ``tests/fixtures/conformance`` samples) plus markdown.

Each golden file is a transcript: every command, its stdout, its stderr when
there is any, and its exit code. A diff is a change agents will see. To accept
an intended change, regenerate and review the diff like code::

    REVEAL_UPDATE_GOLDEN=1 pytest tests/test_core_tier_golden.py -n0

Views pinned:
- plain: what an agent gets by default. stdout is not a TTY, so breadcrumbs
  are off.
- crumbs-cold / crumbs-warm: breadcrumbs forced on in config. Cold is a first
  run (every show-once hint prints); warm is every later run, which is what a
  long-lived agent install sees.

The parity tests check that ``--format json`` carries the same items as the
text view for each operation, so neither view can drop something silently.
"""

import difflib
import json
import os
import re
import shlex
from pathlib import Path

import pytest
import yaml

from conftest import _run_reveal_direct

pytestmark = pytest.mark.conformance

TESTS_DIR = Path(__file__).parent
CONFORMANCE_DIR = TESTS_DIR / "fixtures" / "conformance"
CORE_DIR = TESTS_DIR / "fixtures" / "core_tier"
GOLDEN_DIR = CORE_DIR / "golden"
UPDATE = os.environ.get("REVEAL_UPDATE_GOLDEN") == "1"

EXPECTED = yaml.safe_load((CONFORMANCE_DIR / "expected.yaml").read_text(encoding="utf-8"))
LANGUAGES = sorted(EXPECTED)
EXTENSIONS = {
    "python": "py", "c": "c", "cpp": "cpp", "csharp": "cs", "go": "go",
    "java": "java", "javascript": "js", "rust": "rs", "typescript": "ts",
    "kotlin": "kt", "swift": "swift", "ruby": "rb", "php": "php", "lua": "lua", "dart": "dart", "scala": "scala", "gdscript": "gd", "zig": "zig",
}

DOC = "guide.md"
DOC_SECTIONS = ["Setup", "Fixed", "Release 1.0::Fixed", "2026", "Known gaps", "Order Service Guide"]


def _sample(lang: str) -> str:
    return f"{lang}/sample.{EXTENSIONS[lang]}"


def _language_commands(lang: str) -> list:
    """The five operations on one tier-1 sample, as argv lists."""
    exp = EXPECTED[lang]
    path = _sample(lang)
    def_line = exp["calls_validate_callers"][0]["caller_def_line"]
    return [
        [path],
        [path, "--outline"],
        [path, exp["entry_function"]],
        [path, exp["batch_element"]],
        [path, f":{def_line}-{def_line + 2}"],
        [path, f":{def_line}"],
        [path, "--grep", "result"],
    ]


def _doc_commands() -> list:
    return [
        [DOC],
        [DOC, "--outline"],
        *[[DOC, name] for name in DOC_SECTIONS],
        [DOC, "--section", "Usage"],
        [DOC, ":9-13"],
        [DOC, "--grep", "order"],
        # --head/--tail/--range count an extracted section's lines (BACK-1626)
        [DOC, "Order Service Guide", "--head", "5"],
        [DOC, "Setup", "--tail", "4"],
        [DOC, "Requirements|Batching", "--head", "6"],
        [DOC, "Usage", "--range", "50-60"],
    ]


# ── isolated runs ────────────────────────────────────────────────────────────

class _Runner:
    """Runs reveal in-process with nothing from the developer's machine leaking in.

    No user or project config, no disk cache, and a private XDG data dir, which
    holds the show-once hint state. ``crumbs`` turns breadcrumbs on through a
    REVEAL_CONFIG file (REVEAL_NO_CONFIG would also drop REVEAL_BREADCRUMBS).
    """

    def __init__(self, tmp_path: Path, monkeypatch):
        self.tmp = tmp_path
        self.mp = monkeypatch
        for key in list(os.environ):
            if key.startswith("REVEAL_") and key != "REVEAL_MAX_WORKERS":
                monkeypatch.delenv(key)
        # XDG_CACHE_HOME stays: it holds the downloaded tree-sitter grammars.
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg_config"))
        monkeypatch.setenv("REVEAL_DISK_CACHE", "0")
        self.crumbs_config = tmp_path / "crumbs.yaml"
        self.crumbs_config.write_text("display:\n  breadcrumbs: true\n", encoding="utf-8")
        self.fresh_hint_state()

    def fresh_hint_state(self):
        data = self.tmp / f"xdg_data_{len(list(self.tmp.glob('xdg_data_*')))}"
        data.mkdir()
        self.mp.setenv("XDG_DATA_HOME", str(data))

    def run(self, cwd: Path, argv: list, *, crumbs: bool = False):
        from reveal import config as reveal_config
        if crumbs:
            self.mp.delenv("REVEAL_NO_CONFIG", raising=False)
            self.mp.setenv("REVEAL_CONFIG", str(self.crumbs_config))
        else:
            self.mp.delenv("REVEAL_CONFIG", raising=False)
            self.mp.setenv("REVEAL_NO_CONFIG", "1")
        saved = os.getcwd()
        os.chdir(cwd)
        reveal_config.RevealConfig._cache.clear()
        reveal_config._config = None
        try:
            return _run_reveal_direct(*argv)
        finally:
            os.chdir(saved)
            reveal_config.RevealConfig._cache.clear()
            reveal_config._config = None

    def json(self, cwd: Path, argv: list):
        result = self.run(cwd, [*argv, "--format", "json"])
        assert result.returncode == 0, f"reveal {' '.join(argv)} --format json: {result.stderr}"
        return json.loads(result.stdout)


@pytest.fixture
def runner(tmp_path, monkeypatch):
    return _Runner(tmp_path, monkeypatch)


# ── golden transcripts ───────────────────────────────────────────────────────

def _transcript(runner: _Runner, cwd: Path, commands: list, view: str) -> str:
    crumbs = view != "plain"
    if view == "crumbs-warm":
        for argv in commands:
            runner.run(cwd, argv, crumbs=True)
    parts = []
    for argv in commands:
        if view == "crumbs-cold":
            runner.fresh_hint_state()
        result = runner.run(cwd, argv, crumbs=crumbs)
        block = f"$ reveal {' '.join(_quote(a) for a in argv)}\n{result.stdout}"
        if result.stderr:
            block += f"[stderr]\n{result.stderr}"
        parts.append(f"{block}[exit {result.returncode}]\n")
    return "\n".join(parts)


def _quote(arg: str) -> str:
    return shlex.quote(arg)


def _check_golden(name: str, actual: str):
    path = GOLDEN_DIR / f"{name}.txt"
    if UPDATE:
        path.write_text(actual, encoding="utf-8", newline="\n")
        return
    assert path.exists(), f"missing golden {path.name}: run with REVEAL_UPDATE_GOLDEN=1"
    expected = path.read_text(encoding="utf-8")
    if actual != expected:
        diff = "".join(difflib.unified_diff(
            expected.splitlines(keepends=True), actual.splitlines(keepends=True),
            fromfile=f"golden/{path.name}", tofile="actual"))
        pytest.fail(f"core-tier text output changed (accept with REVEAL_UPDATE_GOLDEN=1):\n{diff}")


@pytest.mark.parametrize("lang", LANGUAGES)
def test_language_golden(runner, lang):
    _check_golden(lang, _transcript(runner, CONFORMANCE_DIR, _language_commands(lang), "plain"))


def test_markdown_golden(runner):
    _check_golden("markdown", _transcript(runner, CORE_DIR, _doc_commands(), "plain"))


def test_outline_order_golden(runner):
    """Decorated and plain members list in line order in both outline views."""
    commands = [["ordering.py"], ["ordering.py", "--outline"],
                ["ordering.py", "Account", "--head", "4"], ["ordering.py", "Account", "--range", "2-3"],
                ["ordering.py", "Account", "--tail", "2", "--format", "grep"]]
    _check_golden("ordering", _transcript(runner, CORE_DIR, commands, "plain"))


def test_directory_grep_golden(runner):
    commands = [[".", "--grep", "= validate"], ["python", "--grep", "result"]]
    _check_golden("directory-grep", _transcript(runner, CONFORMANCE_DIR, commands, "plain"))


CRUMB_COMMANDS = {
    "python": (CONFORMANCE_DIR, [["python/sample.py"], ["python/sample.py", "--outline"],
                                 ["python/sample.py", "process_order"], ["python/sample.py", ":12-14"],
                                 ["python/sample.py", "--grep", "result"]]),
    "markdown": (CORE_DIR, [[DOC], [DOC, "--outline"], [DOC, "Setup"]]),
}


@pytest.mark.parametrize("view", ["crumbs-cold", "crumbs-warm"])
@pytest.mark.parametrize("kind", sorted(CRUMB_COMMANDS))
def test_breadcrumbs_golden(runner, kind, view):
    cwd, commands = CRUMB_COMMANDS[kind]
    _check_golden(f"{kind}.{view}", _transcript(runner, cwd, commands, view))


# ── text/JSON parity ─────────────────────────────────────────────────────────

_CATEGORY_RE = re.compile(r"^(\w[\w ]*) \((\d+)\):$")
_ITEM_RE = re.compile(r"^\s+:(\d+)\s+(.*)$")
_OUTLINE_LINE_RE = re.compile(r"\((?:[^():]+:|line )(\d+)[,)]")
_EXTRACT_HEADER_RE = re.compile(r"^(.+):(\d+)-(\d+) \| (.+)$")
_EXTRACT_BODY_RE = re.compile(r"^ *(\d+)(?:  (.*))?$")
# "  name()      lines 13, 14 … 24 (5 hits)"; a hit outside any element is "  line 4".
_GREP_HIT_RE = re.compile(r"^ {2,}(\d+): (.*)$")


def _text(runner, cwd, argv) -> str:
    result = runner.run(cwd, argv)
    assert result.returncode == 0, f"reveal {' '.join(argv)}: {result.stderr}"
    return result.stdout


def _structure_items(data: dict) -> dict:
    return {key: [item["line"] for item in items]
            for key, items in data["structure"].items() if isinstance(items, list) and items}


def _assert_structure_parity(text: str, data: dict):
    sections, current = {}, None
    for line in text.splitlines():
        if m := _CATEGORY_RE.match(line):
            current = m.group(1).lower().replace(" ", "_")
            sections[current] = {"count": int(m.group(2)), "lines": []}
        elif current and (m := _ITEM_RE.match(line)):
            sections[current]["lines"].append(int(m.group(1)))
    json_items = _structure_items(data)
    assert set(sections) == set(json_items), (sections, json_items)
    for key, lines in json_items.items():
        assert sections[key]["count"] == len(lines), key
        assert sections[key]["lines"] == lines, key


def _assert_outline_parity(text: str, data: dict):
    text_lines = sorted(int(n) for n in _OUTLINE_LINE_RE.findall(text))
    json_lines = sorted(line for lines in _structure_items(data).values() for line in lines)
    assert text_lines == json_lines


def _assert_extract_parity(text: str, data: dict):
    lines = text.splitlines()
    header = next(line for line in lines if _EXTRACT_HEADER_RE.match(line))
    _, start, end, name = _EXTRACT_HEADER_RE.match(header).groups()
    # A markdown section is labelled with its heading path (BACK-2838), code with its name.
    label = data.get("heading_path", data["name"])
    assert (int(start), int(end), name) == (data["line_start"], data["line_end"], label)
    body = [m for line in lines[lines.index(header) + 1:] if (m := _EXTRACT_BODY_RE.match(line))]
    assert [int(m.group(1)) for m in body] == list(range(int(start), int(end) + 1))
    text_source = [m.group(2) or "" for m in body]
    json_source = data["content"].split("\n")
    if json_source and json_source[-1] == "" and len(json_source) == len(text_source) + 1:
        json_source.pop()
    assert text_source == [line.rstrip() if not line.strip() else line for line in json_source]


def _assert_cut_parity(text: str, data: dict):
    """A cut element: same lines as JSON, and the text footer is JSON's truncation message."""
    _assert_extract_parity(text, data)
    (warning,) = [w for w in data["meta"]["warnings"] if w["type"] == "truncated"]
    assert f"⚠ Truncated {warning['message']}" in text.splitlines()
    assert warning["shown"] == data["line_end"] - data["line_start"] + 1


def _assert_grep_groups(rows: list, groups: list):
    """Text rows and JSON groups name the same elements with the same hits: line and text."""
    assert len(rows) == len(groups), (rows, groups)
    for (label, hits), group in zip(rows, groups):
        assert (group["name"] or "") in label, (label, group)
        assert hits == [(h["line"], h["text"]) for h in group["hits"]], (label, group)
        assert group["lines"] == [h["line"] for h in group["hits"]], group


def _grep_rows(block: str) -> list:
    """(label, [(line, text)]) per group: a 2-space label, then its "N: text" hit rows.

    A flat file has no labels: its hit rows form one unlabelled group.
    """
    rows: list = []
    for line in block.splitlines():
        if m := _GREP_HIT_RE.match(line):
            if not rows:
                rows.append(("", []))
            rows[-1][1].append((int(m.group(1)), m.group(2)))
        elif line.startswith("  ") and not line.startswith("   "):
            rows.append((line.strip(), []))
    return rows


def _assert_file_grep_parity(text: str, data: dict):
    assert f"{data['total_hits']} hit" in text.splitlines()[1]
    _assert_grep_groups(_grep_rows(text), data["groups"])


def _assert_dir_grep_parity(text: str, data: dict):
    blocks = re.split(r"^File: ", text, flags=re.M)[1:]
    assert len(blocks) == len(data["files"])
    for block, entry in zip(blocks, data["files"]):
        assert entry["path"].endswith(block.splitlines()[0].strip())
        _assert_grep_groups(_grep_rows(block), entry["groups"])


def _parity_cases(lang: str) -> list:
    exp = EXPECTED[lang]
    path = _sample(lang)
    def_line = exp["calls_validate_callers"][0]["caller_def_line"]
    return [
        ([path], _assert_structure_parity),
        ([path, "--outline"], _assert_outline_parity),
        ([path, exp["entry_function"]], _assert_extract_parity),
        ([path, exp["batch_element"]], _assert_extract_parity),
        ([path, f":{def_line}-{def_line + 2}"], _assert_extract_parity),
        ([path, "--grep", "result"], _assert_file_grep_parity),
    ]


@pytest.mark.parametrize("lang", LANGUAGES)
def test_language_text_json_parity(runner, lang):
    for argv, check in _parity_cases(lang):
        check(_text(runner, CONFORMANCE_DIR, argv), runner.json(CONFORMANCE_DIR, argv))


@pytest.mark.parametrize("argv,check", [
    ([DOC], _assert_structure_parity),
    ([DOC, "--outline"], _assert_outline_parity),
    ([DOC, "Setup"], _assert_extract_parity),
    ([DOC, "2026"], _assert_extract_parity),
    ([DOC, "--section", "Usage"], _assert_extract_parity),
    ([DOC, ":9-13"], _assert_extract_parity),
    ([DOC, "--grep", "order"], _assert_file_grep_parity),
    (["ordering.py"], _assert_structure_parity),
    (["ordering.py", "--outline"], _assert_outline_parity),
    ([DOC, "Order Service Guide", "--head", "5"], _assert_cut_parity),
    (["ordering.py", "Account", "--range", "2-3"], _assert_cut_parity),
    (["ordering.py", "Account", "--tail", "3"], _assert_cut_parity),
], ids=lambda v: " ".join(v) if isinstance(v, list) else None)
def test_core_dir_text_json_parity(runner, argv, check):
    check(_text(runner, CORE_DIR, argv), runner.json(CORE_DIR, argv))


def test_directory_grep_text_json_parity(runner):
    argv = [".", "--grep", "= validate"]
    _assert_dir_grep_parity(_text(runner, CONFORMANCE_DIR, argv), runner.json(CONFORMANCE_DIR, argv))


def test_dart_declaration_line_matches_named_function(runner):
    named = runner.json(CONFORMANCE_DIR, ['dart/sample.dart', 'processOrder'])
    positional = runner.json(CONFORMANCE_DIR, ['dart/sample.dart', ':12'])
    expected = (12, 22, 'processOrder')
    assert (named['line_start'], named['line_end'], named['name']) == expected
    assert (positional['line_start'], positional['line_end'], positional['name']) == expected


def test_zig_declaration_line_matches_named_function(runner):
    named = runner.json(CONFORMANCE_DIR, ['zig/sample.zig', 'processOrder'])
    positional = runner.json(CONFORMANCE_DIR, ['zig/sample.zig', ':12'])
    expected = (12, 25, 'processOrder')
    assert (named['line_start'], named['line_end'], named['name']) == expected
    assert (positional['line_start'], positional['line_end'], positional['name']) == expected


# --- BACK-2836 / COMMAND_MODEL rule 9: an element read is the whole unit -----
# Each file in core_tier/doc_reads holds a file-header comment, a blank line, then
# `documented` under a two-line doc comment (plus an attribute/decorator/export
# where the language has one): at the top level in doc.*, as the FIRST member of a
# class or container body in member.* (C, Go and Lua have no such body), and as a
# function value bound to a name in value.* (doc.ts is one too). The read
# starts at the doc comment, stops at the blank line, and reports the declaration
# line the outline names separately as decl_line.

DOC_READS_DIR = CORE_DIR / "doc_reads"
DOC_READ_FILES = sorted(p.name for p in DOC_READS_DIR.glob("doc.*"))
MEMBER_READ_FILES = sorted(p.name for p in DOC_READS_DIR.glob("member.*"))
# A function bound to a name (`const f = () => ...`, Lua `local f = function`): its read starts at the
# binding, and the by-line, ordinal and --scope routes find it as they find a declaration (BACK-2841).
VALUE_READ_FILES = sorted(p.name for p in DOC_READS_DIR.glob("value.*"))


def _line_of(lines: list, needle: str) -> int:
    return next(i for i, line in enumerate(lines, 1) if needle in line)


def _outline_line(structure: dict, name: str) -> int:
    """The line the outline lists `name` at, wherever it nests."""
    found = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("name") in (name,) or str(node.get("name", "")).endswith("." + name):
                found.append(node["line"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(structure)
    assert len(found) == 1, f"outline lists {name} {len(found)} times"
    return found[0]


def test_doc_read_fixture_covers_every_core_tier_language():
    covered = {name.split(".", 1)[1] for name in DOC_READ_FILES}
    assert covered == set(EXTENSIONS.values())
    no_class_body = {"c", "go", "lua"}
    assert {name.split(".", 1)[1] for name in MEMBER_READ_FILES} == set(EXTENSIONS.values()) - no_class_body


@pytest.mark.parametrize("name", DOC_READ_FILES + MEMBER_READ_FILES + VALUE_READ_FILES)
def test_element_read_includes_leading_comment_block(runner, name):
    lines = (DOC_READS_DIR / name).read_text(encoding="utf-8").split("\n")
    first = _line_of(lines, "DOC1")
    decl = _outline_line(runner.json(DOC_READS_DIR, [name])["structure"], "documented")
    data = runner.json(DOC_READS_DIR, [name, "documented"])
    assert data["line_start"] == first, "the read must start at the first doc-comment line"
    assert data["decl_line"] == decl, "decl_line is the line the outline names"
    assert "HEADER" not in data["content"], "a comment above a blank line is not the doc"
    assert "DOC1" in data["content"].split("\n")[0] and "DOC2" in data["content"]
    assert data["line_end"] - data["line_start"] + 1 == len(data["content"].split("\n"))
    text = _text(runner, DOC_READS_DIR, [name, "documented"])
    assert f"{name}:{data['line_start']}-{data['line_end']} | documented" in text
    # Every route to the element returns the same unit: by line (on the comment or the
    # declaration) and, for a top-level function, by ordinal.
    routes = [f":{first}", f":{decl}"] + (["@1"] if not name.startswith("member.") else [])
    for route in routes:
        routed = runner.json(DOC_READS_DIR, [name, route])
        assert {k: routed[k] for k in ("line_start", "decl_line", "line_end", "content")} == {
            k: data[k] for k in ("line_start", "decl_line", "line_end", "content")}, route
    # `:N --scope` names the same unit, from a line on its doc comment or on its declaration.
    for line in (first, decl):
        innermost = runner.json(DOC_READS_DIR, [name, f":{line}", "--scope"])["findings"][-1]
        assert (innermost["line_start"], innermost["line_end"]) == (data["line_start"], data["line_end"]), line


# A markdown section's place is part of the unit (BACK-2838): the read names its heading path,
# `Parent::Child` selects it, and a repeated heading is addressed by that path, as `A.run` is in code.
PATHS_DOC = "paths.md"


# BACK-2933: a constructor is a whole unit too. Each ctor.* file holds class Box with a field, a
# documented constructor over three lines, then a method; CTOR_NAMES is the name the outline gives the
# constructor in that language. The outline lists it once under Box, and the `Box.NAME` read, both
# line reads and `:N --scope` return the same unit. Line reads and `Owner.member` reads used
# hand-typed kind lists that left out Java/C# constructor_declaration, Swift init_declaration and
# Kotlin secondary_constructor, so a line on a constructor returned the whole class.
CTOR_NAMES = {
    "java": "Box", "cs": "Box", "cpp": "Box", "dart": "Box", "swift": "init", "kt": "constructor",
    "ts": "constructor", "js": "constructor", "php": "__construct", "py": "__init__",
    "rb": "initialize", "scala": "this",
}
CTOR_READ_FILES = sorted(p.name for p in DOC_READS_DIR.glob("ctor.*"))


def _owned_line(structure: dict, owner: str, name: str) -> int:
    """The line the outline lists `owner`'s member `name` at, wherever it nests."""
    found = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("name") == f"{owner}.{name}" or (
                    node.get("name") == name and node.get("owner") == owner):
                found.append(node["line"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(structure)
    assert len(found) == 1, f"outline lists {owner}.{name} {len(found)} times"
    return found[0]


def test_ctor_fixture_covers_every_constructor_language():
    assert {name.split(".", 1)[1] for name in CTOR_READ_FILES} == set(CTOR_NAMES)


@pytest.mark.parametrize("name", CTOR_READ_FILES)
def test_constructor_read_is_the_constructor_on_every_route(runner, name):
    lines = (DOC_READS_DIR / name).read_text(encoding="utf-8").split("\n")
    first = _line_of(lines, "DOC1")
    ctor = CTOR_NAMES[name.split(".", 1)[1]]
    decl = _owned_line(runner.json(DOC_READS_DIR, [name])["structure"], "Box", ctor)
    data = runner.json(DOC_READS_DIR, [name, f"Box.{ctor}"])
    assert (data["line_start"], data["decl_line"]) == (first, decl)
    body = data["content"].split("\n")
    assert "DOC1" in body[0] and len(body) == data["line_end"] - data["line_start"] + 1
    assert data["line_end"] - decl == 2, "the read ends with the constructor's three-line body"
    assert "get" not in data["content"] and "HEADER" not in data["content"]
    for route in (f":{first}", f":{decl}", f":{decl + 1}"):
        routed = runner.json(DOC_READS_DIR, [name, route])
        assert {k: routed[k] for k in ("line_start", "decl_line", "line_end", "content")} == {
            k: data[k] for k in ("line_start", "decl_line", "line_end", "content")}, route
    for line in (first, decl):
        innermost = runner.json(DOC_READS_DIR, [name, f":{line}", "--scope"])["findings"][-1]
        assert (innermost["line_start"], innermost["line_end"]) == (data["line_start"], data["line_end"]), line


def _paths_line(needle: str, nth: int = 1) -> int:
    lines = (DOC_READS_DIR / PATHS_DOC).read_text(encoding="utf-8").split("\n")
    return [i for i, line in enumerate(lines, 1) if line == needle][nth - 1]


@pytest.mark.parametrize("selector, heading, nth, path", [
    ("Upgrade::Notes", "### Notes", 2, "Guide::Upgrade::Notes"),
    ("guide::upgrade::notes", "### Notes", 2, "Guide::Upgrade::Notes"),
    ("Notes::Notes", "#### Notes", 1, "Guide::Upgrade::Notes::Notes"),
    ("Guide::API::v2", "### v2", 1, "Guide::API::v2"),
    # An exact full heading wins before the selector is split on '::'.
    ("API::v2", "## API::v2", 1, "Guide::API::v2"),
])
def test_section_read_names_and_takes_its_heading_path(runner, selector, heading, nth, path):
    data = runner.json(DOC_READS_DIR, [PATHS_DOC, selector])
    assert data["line_start"] == _paths_line(heading, nth)
    assert data["heading_path"] == path
    assert "candidates" not in data, "a path that names one section is not ambiguous"
    text = _text(runner, DOC_READS_DIR, [PATHS_DOC, selector])
    assert f"{PATHS_DOC}:{data['line_start']}-{data['line_end']} | {path}\n" in text
    # Every route to the section names the same place: by a line inside it.
    routed = runner.json(DOC_READS_DIR, [PATHS_DOC, f":{data['line_start'] + 2}"])
    assert (routed["line_start"], routed["line_end"], routed["heading_path"]) == (
        data["line_start"], data["line_end"], path)


def test_section_path_keeps_its_subsections(runner):
    data = runner.json(DOC_READS_DIR, [PATHS_DOC, "Upgrade::Notes"])
    assert "upgrade notes" in data["content"] and "deep notes" in data["content"]
    assert "install notes" not in data["content"]


def test_repeated_heading_is_addressed_by_its_shortest_unique_path(runner):
    data = runner.json(DOC_READS_DIR, [PATHS_DOC, "Notes"])
    assert [c["address"] for c in data["candidates"]] == [
        "Install::Notes", "Upgrade::Notes", "Notes::Notes"]
    assert [c["heading_path"] for c in data["candidates"]] == [
        "Guide::Install::Notes", "Guide::Upgrade::Notes", "Guide::Upgrade::Notes::Notes"]
    note = runner.run(DOC_READS_DIR, [PATHS_DOC, "Notes"]).stderr
    assert f"reveal {PATHS_DOC} Install::Notes" in note
    assert f"reveal {PATHS_DOC} Notes::Notes" in note
    # Each address the note offers reads exactly that copy.
    for candidate in data["candidates"]:
        picked = runner.json(DOC_READS_DIR, [PATHS_DOC, candidate["address"]])
        assert picked["line_start"] == candidate["line_start"], candidate["address"]
        assert "candidates" not in picked


def test_repeated_heading_with_one_path_falls_back_to_a_line_range(runner):
    data = runner.json(DOC_READS_DIR, [PATHS_DOC, "FAQ"])
    first, second = _paths_line("## FAQ", 1), _paths_line("## FAQ", 2)
    assert [c["address"] for c in data["candidates"]] == [
        f":{first}-{second - 1}", f":{second}-{_paths_line('second copy')}"]
    assert [c["heading_path"] for c in data["candidates"]] == ["Guide::FAQ", "Guide::FAQ"]


def test_heading_path_that_matches_nothing_is_not_found(runner):
    result = runner.run(DOC_READS_DIR, [PATHS_DOC, "Install::Missing"])
    assert result.returncode == 2
    assert "Install::Missing" in result.stderr


# `:N --scope` on markdown names the sections enclosing the line, outermost first, each with
# its heading path; the innermost is the section a read by that line returns, and its address
# reads it (BACK-2839). The chain comes from the analyzer's heading index, so it is not code
# navigation and carries no untested-tier warning.
@pytest.mark.parametrize("needle, paths", [
    ("deep notes", ["Guide", "Guide::Upgrade", "Guide::Upgrade::Notes", "Guide::Upgrade::Notes::Notes"]),
    ("#### Notes", ["Guide", "Guide::Upgrade", "Guide::Upgrade::Notes", "Guide::Upgrade::Notes::Notes"]),
    ("install notes", ["Guide", "Guide::Install", "Guide::Install::Notes"]),
    ("# Guide", ["Guide"]),
    ("second copy", ["Guide", "Guide::FAQ"]),
])
def test_markdown_scope_names_the_enclosing_sections(runner, needle, paths):
    line = _paths_line(needle)
    data = runner.json(DOC_READS_DIR, [PATHS_DOC, f":{line}", "--scope"])
    findings = data["findings"]
    assert [f["heading_path"] for f in findings] == paths
    assert [f["depth"] for f in findings] == list(range(len(paths)))
    assert not [w for w in data["meta"]["warnings"] if w.get("code") == "navigation_untested"]
    read = runner.json(DOC_READS_DIR, [PATHS_DOC, f":{line}"])
    innermost = findings[-1]
    assert (innermost["line_start"], innermost["line_end"]) == (read["line_start"], read["line_end"])
    picked = runner.json(DOC_READS_DIR, [PATHS_DOC, *shlex.split(innermost["address"])])
    assert picked["line_start"] == read["line_start"], innermost["address"]
    text = runner.run(DOC_READS_DIR, [PATHS_DOC, f":{line}", "--scope"])
    assert text.returncode == 0 and "untested" not in text.stderr
    assert f"reveal {PATHS_DOC} {innermost['address']}" in text.stdout


def test_markdown_scope_above_every_heading_is_empty(runner):
    data = runner.json(CORE_DIR, [DOC, ":2", "--scope"])
    assert data["findings"] == []


# A function expression or closure is a scope as an arrow is: `:N --scope` on a line in its body
# names it, so the line -> enclosing unit move works on callbacks and CommonJS exports (BACK-2843).
# The kinds are FUNCTION_EXPRESSION_NODES: JS/TS function and generator expressions, Dart
# function expressions, PHP and Kotlin anonymous functions.
@pytest.mark.parametrize("name, source, body_line, span", [
    ("cb.js", "function outer() {\n  return [1].map(function (v) {\n    return v * 2;\n  });\n}\n", 3, (2, 4)),
    ("cb.ts", "export const g = function (y: number): number {\n  return y;\n};\n", 2, (1, 3)),
    ("cb.php", "<?php\nfunction outer() {\n    return array_map(function ($v) {\n        return $v * 2;\n    }, [1]);\n}\n", 4, (3, 5)),
    ("cb.kt", "fun outer(): Int {\n    val f = fun(x: Int): Int {\n        return x * 2\n    }\n    return f(1)\n}\n", 3, (2, 4)),
    ("cb.dart", "int outer() {\n  final f = (int x) {\n    return x * 2;\n  };\n  return f(1);\n}\n", 3, (2, 4)),
])
def test_scope_names_an_enclosing_function_expression(runner, tmp_path, name, source, body_line, span):
    (tmp_path / name).write_text(source, encoding="utf-8")
    chain = runner.json(tmp_path, [name, f":{body_line}", "--scope"])["findings"]
    assert chain, f"{name}: no scope encloses line {body_line}"
    assert (chain[-1]["line_start"], chain[-1]["line_end"]) == span, chain
