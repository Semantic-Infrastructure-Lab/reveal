"""BACK-422 Tier 1 cross-language conformance matrix.

Runs the same set of generic, language-agnostic reveal paths (calls,
imports, --varflow, effects, name/signature extraction, and the
check/hotspots bounded-scan guard) against a hand-written fixture in each
supported language and asserts against tests/fixtures/conformance/expected.yaml.

Ships regression-proofing for exactly the class of bug the dogfood sweep found
one at a time (BACK-410/411/413/414/415/416/418/420): reveal was built
Python-first, and Python-shaped assumptions leak into code paths that are
supposed to be language-agnostic. Full Tier 1 language set (python, c, cpp,
csharp, go, java, javascript, rust, typescript), BACK-422.
"""

import inspect
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from conftest import _run_reveal_direct

# BACK-1149: cross-language conformance/smoke coverage
pytestmark = pytest.mark.conformance

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "conformance"
EXPECTED = yaml.safe_load((FIXTURES_DIR / "expected.yaml").read_text(encoding="utf-8"))

EXTENSIONS = {
    "python": "py", "c": "c", "cpp": "cpp", "csharp": "cs", "go": "go",
    "java": "java", "javascript": "js", "rust": "rs", "typescript": "ts",
    "kotlin": "kt", "swift": "swift", "ruby": "rb", "php": "php", "lua": "lua", "dart": "dart", "scala": "scala", "gdscript": "gd", "zig": "zig",
}

LANGUAGES = sorted(EXPECTED.keys())


def _run(*args: str) -> str:
    result = _run_reveal_direct(*args)
    return result.stdout


def _sample_path(lang: str) -> Path:
    return FIXTURES_DIR / lang / f"sample.{EXTENSIONS[lang]}"


def _lang_dir(lang: str) -> Path:
    return FIXTURES_DIR / lang


def _xfail_reason(language, test_name):
    failures = EXPECTED[language].get("xfails", {})
    for name, reason in failures.items():
        test = globals().get(name)
        if (not name.startswith("test_") or not callable(test)
                or "lang" not in inspect.signature(test).parameters or not reason):
            raise ValueError(f"{language}: invalid conformance xfail {name!r}")
    return failures.get(test_name)


@pytest.fixture(params=LANGUAGES)
def lang(request) -> str:
    language = request.param
    reason = _xfail_reason(language, request.node.originalname)
    if reason:
        request.applymarker(pytest.mark.xfail(strict=True, reason=reason, raises=AssertionError))
    return language


# ─────────────────────────── name/signature extraction ───────────────────────

def test_outline_lists_all_functions(lang):
    """--outline must list every function in the fixture, for every language."""
    out = _run(str(_sample_path(lang)), "--outline")
    # Class-bearing languages (java, csharp) nest methods under the class with
    # tree-drawing prefixes (`├─ `/`└─ `); flat-function languages don't.
    # Signature trailer varies by language: most (rust/go/c#/...) render
    # `name(args) [N lines...`, but Kotlin/Swift keep the arrow return type and
    # opening brace (`name(args) -> Type { [N lines...`) — match anything
    # between the args and the `[N lines` marker rather than assuming either
    # shape (found via BACK-477-successor fixture work, Kotlin/Swift matrix).
    # Zig's outline omits the line-count trailer and ends at its source
    # location; accept that established form while retaining function identity.
    found = set(re.findall(
        r"^(?:[│├└─\s]*)(\w+)\([^)]*\)(?:[^\[\n]*\[\d+ lines?| \([^\n]+:\d+\)$)",
        out, re.MULTILINE))
    expected_functions = set(EXPECTED[lang]["outline_functions"])
    assert expected_functions <= found, (
        f"{lang}: expected functions {expected_functions} not all found in outline: {found}\n{out}"
    )


# ─────────────────────────────────── calls ────────────────────────────────────

def _validate_callers(lang):
    target = EXPECTED[lang].get("validate_function", "validate")
    out = _run("calls", str(_lang_dir(lang)), "--callers", target, "--format", "json")
    return [c for level in json.loads(out)["levels"] for c in level["callers"]]


def test_calls_finds_cross_function_callers(lang):
    """calls --callers validate must find the in-file caller, for every language: the caller's
    definition line and the line of its call (BACK-2714)."""
    callers = [
        {"caller_def_line": c.get("caller_def_line"), "call_lines": c.get("call_lines"), "function": c["caller"]}
        for c in _validate_callers(lang)
    ]
    assert callers == EXPECTED[lang]["calls_validate_callers"], (
        f"{lang}: calls caller mismatch"
    )


def test_calls_finds_the_cross_function_caller_names(lang):
    """The caller names alone, the part of the answer BACK-2714 left unchanged."""
    assert [c["caller"] for c in _validate_callers(lang)] == \
        [row["function"] for row in EXPECTED[lang]["calls_validate_callers"]]


# ────────────────────────────────── imports ───────────────────────────────────

def test_imports_unused_detection(lang):
    """imports --unused must flag the deliberately-unused import — or, where the
    language genuinely lacks unused-import support, must not silently claim a
    false clean pass (BACK-398 precedent: silent 0 read as "clean" is worse
    than an honest gap)."""
    out = _run("imports", str(_lang_dir(lang)), "--unused", "--scope", "path", "--format", "json")
    data = json.loads(out)
    unused_names = [entry["module"] for entry in data["unused"]]
    expected = EXPECTED[lang]["imports_unused"]
    if isinstance(expected, dict) and expected.get("not_supported"):
        # Documented gap, not a regression target — just confirm it doesn't crash
        # and hasn't silently started reporting wrong results either way.
        assert data["count"] == 0, (
            f"{lang}: expected documented not-supported (count 0), got {data['unused']}"
        )
    else:
        assert unused_names == expected, f"{lang}: imports unused mismatch"


def _ast_record(lang, name, category):
    """Fetch a single ast record by name+category from the fixture file."""
    out = _run("ast", str(_sample_path(lang)), "--limit", "500", "--format", "json")
    data = json.loads(out)
    for record in data["results"]:
        if record["name"] == name and record["category"] == category:
            return record
    raise AssertionError(f"{lang}: no {category} record named {name!r} in ast output")


def test_decorators_extracted_for_annotated_construct(lang):
    """ast's `decorators` field must reflect real source annotations for
    every language that has annotation syntax, not just Python's -- or, where
    the language genuinely has no such construct, assert the documented
    not-supported shape (empty) rather than silently passing for the wrong
    reason (BACK-398 precedent, same as imports_unused above).

    Matrix finding D1 (2026-08-10 language
    consistency matrix): `ast://` emits a
    `decorators` field for every language but only Python's analyzer
    populates it. Confirmed-broken languages are xfail'd with a BACK-1087
    pointer rather than encoded as `not_supported` -- the construct is real
    in the source, reveal's extraction is what's missing, and xfail turns
    into a live regression check the moment each per-language fix lands."""
    spec = EXPECTED[lang]["decorators"]
    record = _ast_record(lang, spec["target"], spec["category"])
    if spec.get("not_supported"):
        assert record["decorators"] == [], (
            f"{lang}: expected no decorators (no such construct), got {record['decorators']}"
        )
        return
    if "xfail" in spec:
        if record["decorators"] == spec["expected"]:
            pytest.fail(
                f"{lang}: {spec['xfail']} appears resolved -- drop the xfail key "
                f"in expected.yaml and assert for real"
            )
        pytest.xfail(spec["xfail"])
    assert record["decorators"] == spec["expected"], f"{lang}: decorators mismatch"


def test_typescript_method_decorator_is_extracted():
    """ast's `decorators` field must also cover TypeScript method-level
    decorators (`class Foo { @Input() bar() {} }`), not just class-level ones.

    BACK-1087 Phase-2b remainder: tree-sitter emits a method decorator as a
    PRECEDING SIBLING of the method_definition node inside class_body, not a
    child of the method node -- a different shape from the class-level
    'decorator' child TypeScriptAnalyzer._extract_decorators already handled.
    Verified live via tree-sitter --show-ast before encoding. Reporter's
    `summarize` method carries `@Input()` in the fixture; the parametrized
    test above already pins Reporter's own class-level `@Component`."""
    record = _ast_record("typescript", "summarize", "functions")
    assert record["decorators"] == ["@Input()"], (
        f"typescript: method-level decorators mismatch, got {record['decorators']}"
    )


def test_bases_reflects_real_inheritance(lang):
    """ast's `bases` field must reflect real inheritance/mixins for every
    language, not just the `class X extends/inherits Y` forms that happen to
    already work -- or, where the language genuinely has no such construct,
    assert the documented not-supported shape.

    Matrix findings D2/D3/D6/D7 (same doc as above): Rust trait impls, Go
    struct embedding, C++ struct-based inheritance, and Ruby mixins are all
    silently dropped from `bases` even though the same field works for
    ordinary class inheritance. Confirmed-broken languages are xfail'd with
    a BACK-1088/BACK-1091 pointer for the same reason as decorators above."""
    spec = EXPECTED[lang]["bases"]
    record = _ast_record(lang, spec["target"], spec["category"])
    if spec.get("not_supported"):
        assert record["bases"] == [], (
            f"{lang}: expected no bases (no such construct), got {record['bases']}"
        )
        return
    if "xfail" in spec:
        if record["bases"] == spec["expected"]:
            pytest.fail(
                f"{lang}: {spec['xfail']} appears resolved -- drop the xfail key "
                f"in expected.yaml and assert for real"
            )
        pytest.xfail(spec["xfail"])
    assert record["bases"] == spec["expected"], f"{lang}: bases mismatch"


# ──────────────────────── reveal overview (fan-in/out) ─────────────────────────
#
# BACK-487/488: the retired architecture spelling shares Overview's map of
# file-level import→file edges. Before, only Python/JS/TS/Go/Rust produced a
# real fan-in/fan-out graph; Java/PHP/Ruby got listing-but-no-edges and
# Swift/Kotlin got nothing at all, so `architecture` returned a bare directory
# listing (no entry points, no core abstractions) for half the matrix. These
# tiny 2-file projects pin that every graph-backed language still resolves a
# same-project edge into canonical map fan-in and active-entrypoint rows.

# (importer_rel, importer_src, imported_rel, imported_src)
_EDGE_PROJECTS = {
    "java": (
        "com/app/Main.java", "package com.app;\nimport com.app.util.Helper;\npublic class Main { void run(){ new Helper(); } }\n",
        "com/app/util/Helper.java", "package com.app.util;\npublic class Helper {}\n",
    ),
    "php": (
        "src/Ctrl/Home.php", "<?php\nnamespace App\\Ctrl;\nuse App\\Models\\User;\nclass Home { function f(){ new User(); } }\n",
        "src/Models/User.php", "<?php\nnamespace App\\Models;\nclass User {}\n",
    ),
    "ruby": (
        "lib/main.rb", "require_relative 'helper'\nHelper.go\n",
        "lib/helper.rb", "module Helper\n  def self.go; end\nend\n",
    ),
    "kotlin": (
        "app/com/foo/Main.kt", "package com.foo\nimport com.foo.Bar\nfun main() { Bar() }\n",
        "app/com/foo/Bar.kt", "package com.foo\nclass Bar\n",
    ),
    "swift": (
        "Sources/Main.swift", "import Helper\nfunc run() { _ = Helper() }\n",
        "Sources/Helper/Helper.swift", "struct Helper {}\n",  # a module's sources sit under a folder of its name (BACK-3196)
    ),
    "c": (
        "main.c", "#include \"helper.h\"\nint main(){ return 0; }\n",
        "helper.h", "int helper(void);\n",
    ),
    "cpp": (
        "main.cpp", "#include \"engine.hpp\"\nint main(){ return 0; }\n",
        "engine.hpp", "struct Engine {};\n",
    ),
}

EDGE_LANGUAGES = sorted(_EDGE_PROJECTS)


@pytest.mark.parametrize("edge_lang", EDGE_LANGUAGES)
def test_architecture_resolves_same_project_edge(edge_lang, tmp_path):
    """Overview's map must preserve importer fan-out and target fan-in across languages."""
    importer_rel, importer_src, imported_rel, imported_src = _EDGE_PROJECTS[edge_lang]
    for rel, src in ((importer_rel, importer_src), (imported_rel, imported_src)):
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src, encoding="utf-8")

    response = _run_reveal_direct("overview", str(tmp_path), "--format", "json")
    assert response.returncode == 0, (response.stdout, response.stderr)
    out = response.stdout
    answer = json.loads(out)
    assert answer["type"] == "overview" and answer["map_status"] == "complete"
    facts = answer["map"]

    importer_name = Path(importer_rel).name
    imported_name = Path(imported_rel).name

    entry_points = {Path(e["file"]).name: e for e in facts["entrypoints"]["rows"]}
    core = {Path(e["file"]).name: e for e in facts["fan_in"]["rows"]}

    assert importer_name in entry_points, (
        f"{edge_lang}: importer {importer_name} not an entry point — edge unresolved\n{out}"
    )
    assert entry_points[importer_name]["fan_out"] >= 1
    assert imported_name in core, (
        f"{edge_lang}: imported {imported_name} not a core abstraction — edge unresolved\n{out}"
    )
    assert core[imported_name]["fan_in"] >= 1


# ──────────────────────────────────── --varflow ───────────────────────────────

def test_varflow_declaration_is_write_not_read(lang):
    """--varflow must classify a declaration-with-initializer as WRITE (BACK-411),
    for every language — this is the exact bug class the matrix exists to catch.

    Most languages spell the fixture's variable as bare `result`; PHP always
    requires the `$` sigil in both source and query (`expected.yaml`'s
    `varflow_var` overrides the default for it) — querying bare `result` for
    PHP is a correct non-match, not a bug (see BACK-477 progress log)."""
    entry_fn = EXPECTED[lang]["entry_function"]
    var = EXPECTED[lang].get("varflow_var", "result")
    out = _run(str(_sample_path(lang)), entry_fn, "--varflow", var, "--format", "json")
    data = json.loads(out)
    findings = [{"kind": f["kind"], "line": f["line"]} for f in data["findings"]]
    expected = EXPECTED[lang]["varflow_result"]
    assert findings == expected, f"{lang}: varflow mismatch\n{out}"


# ─────────────────────────────────── --sideeffects ────────────────────────────

def test_sideeffects_classifies_file_write(lang):
    """--sideeffects must classify the fixture's file-open call as `file`, for
    every language (BACK-401/416 precedent: taxonomy was PHP/Python-only)."""
    entry_fn = EXPECTED[lang]["entry_function"]
    out = _run(str(_sample_path(lang)), entry_fn, "--view", "effects", "--format", "json")
    data = json.loads(out)
    findings = [{"line": f["line"], "kind": f["kind"]} for f in data["findings"]]
    assert findings == EXPECTED[lang]["sideeffects"], f"{lang}: sideeffects mismatch\n{out}"


# ─────────────────────────────────── --exits ──────────────────────────────────

def test_exits_finds_all_returns(lang):
    """--exits must list every return/exit node in entry_function, for every
    language — Tier 2 (BACK-422). Ground truth reflects *current* behavior,
    including two documented, un-fixed gaps found by this test on first
    contact: cpp's macro-hidden return (BACK-421 part 3) and rust's implicit
    `?`/tail-expression returns (BACK-428) are deliberately absent from the
    expected list, not silently passed over."""
    entry_fn = EXPECTED[lang]["entry_function"]
    out = _run(str(_sample_path(lang)), entry_fn, "--view", "exits", "--format", "json")
    data = json.loads(out)
    findings = [{"kind": f["kind"], "line": f["line"]} for f in data["findings"]]
    assert findings == EXPECTED[lang]["exits"], f"{lang}: exits mismatch\n{out}"


# ─────────────────────────────────── --returns ─────────────────────────────────

def test_returns_finds_gate_chains(lang):
    """--returns must list every return with its enclosing if-condition gate
    chain, for every language — Tier 2 (BACK-422). Handler returns carry an
    exception-context gate; the try body and trailing returns do not inherit it."""
    entry_fn = EXPECTED[lang]["entry_function"]
    out = _run(str(_sample_path(lang)), entry_fn, "--view", "exits", "--format", "json")
    data = json.loads(out)
    findings = [
        {"line": f["line"], "gate_lines": [g["line"] for g in f["gates"]]}
        for f in data["findings"]
    ]
    assert findings == EXPECTED[lang]["returns"], f"{lang}: returns mismatch\n{out}"


# ──────────────────────────────────── --deps ───────────────────────────────────

def test_deps_finds_parameter_flowing_in(lang):
    """--deps must list every variable whose first event in entry_function is
    a READ (i.e. it flows in from outside) — every fixture's `order` parameter
    qualifies in every language, since it's read before ever being written.

    PHP always spells its parameter `$order` (the same `$`-sigil rule that
    motivates `varflow_var` — see BACK-477 progress log)."""
    entry_fn = EXPECTED[lang]["entry_function"]
    order_var = EXPECTED[lang].get("deps_var", "order")
    out = _run(str(_sample_path(lang)), entry_fn, "--inputs", "--format", "json")
    data = json.loads(out)
    dep_vars = {f["var"] for f in data["findings"]}
    assert order_var in dep_vars, f"{lang}: '{order_var}' param not found as a dep\n{out}"


# ─────────────────────────────────── --flowto ──────────────────────────────────

def test_flowto_reachability_verdict(lang):
    """--flowto reports exit nodes reachable within a line range — feeding it
    a range ending exactly on a known exit line must surface that exit
    (BLOCKED-equivalent); a range ending before any exit must be empty
    (CLEAR-equivalent). Reuses the exits ground truth as the range boundary,
    since flowto's JSON findings are exits-within-range, and the text-mode
    verdict is a rendering of exactly that."""
    entry_fn = EXPECTED[lang]["entry_function"]
    first_exit_line = EXPECTED[lang]["exits"][0]["line"]
    out = _run(
        str(_sample_path(lang)), entry_fn, "--view", "exits",
        "--range", f"1-{first_exit_line}", "--format", "json",
    )
    data = json.loads(out)
    lines_found = [f["line"] for f in data["findings"]]
    assert first_exit_line in lines_found, (
        f"{lang}: flowto range ending on exit line {first_exit_line} found no exit\n{out}"
    )


# ─────────────────────────────── --cross-calls (BACK-429) ─────────────────────

def test_cross_calls_varflow_json_does_not_crash(lang):
    """--varflow VAR --cross-calls --format json must not crash (BACK-429:
    cross_var_flow's frame events carried a raw tree-sitter Node object that
    was never stripped before JSON serialization, unlike the plain --varflow
    path — every language crashed with `TypeError: Object of type Node is not
    JSON serializable`). The root frame's events must match the plain
    --varflow result exactly."""
    entry_fn = EXPECTED[lang]["entry_function"]
    var = EXPECTED[lang].get("varflow_var", "result")
    out = _run(
        str(_sample_path(lang)), entry_fn, "--varflow", var,
        "--cross-calls", "--format", "json",
    )
    data = json.loads(out)  # raises if BACK-429 regresses
    root_frame = data["findings"][0]
    events = [{"kind": e["kind"], "line": e["line"]} for e in root_frame["events"]]
    assert events == EXPECTED[lang]["varflow_result"], f"{lang}: cross-calls root frame mismatch\n{out}"


# ─────────────────────────────────── --ifmap ──────────────────────────────────

def test_ifmap_finds_if_branches(lang):
    """--ifmap must list every if/elif/else branch in entry_function — or,
    where the fixture's entry_function genuinely has no bare if (it uses
    try/catch instead), assert the documented not-supported shape rather than
    silently passing on an empty list (BACK-398 precedent)."""
    entry_fn = EXPECTED[lang]["entry_function"]
    out = _run(str(_sample_path(lang)), entry_fn, "--view", "flow", "--kind", "if", "--format", "json")
    data = json.loads(out)
    expected = EXPECTED[lang]["ifmap"]
    if isinstance(expected, dict) and expected.get("not_supported"):
        assert data["findings"] == [], (
            f"{lang}: expected no bare-if branches, got {data['findings']}"
        )
    else:
        findings = [{"keyword": f["keyword"], "line_start": f["line_start"]} for f in data["findings"]]
        assert findings == expected, f"{lang}: ifmap mismatch\n{out}"


# ────────────────────────────────── --catchmap ─────────────────────────────────

def test_catchmap_finds_try_catch(lang):
    """--catchmap must list every try/catch/except branch in entry_function —
    or, where the language genuinely has no try/catch construct (c/cpp/go/
    rust use return-code or Result-based error handling), assert the
    documented not-supported shape."""
    entry_fn = EXPECTED[lang]["entry_function"]
    out = _run(str(_sample_path(lang)), entry_fn, "--view", "flow", "--kind", "try", "--format", "json")
    data = json.loads(out)
    expected = EXPECTED[lang]["catchmap"]
    if isinstance(expected, dict) and expected.get("not_supported"):
        assert data["findings"] == [], (
            f"{lang}: expected no try/catch branches, got {data['findings']}"
        )
    else:
        findings = [{"keyword": f["keyword"], "line_start": f["line_start"]} for f in data["findings"]]
        assert findings == expected, f"{lang}: catchmap mismatch\n{out}"


# ────────────────────────────────── --mutations ────────────────────────────────

def test_mutations_finds_read_after_write(lang):
    """--mutations is range-scoped: it flags a variable written inside the
    given range and read after the range ends (a potential return value).
    Passing a whole function is always empty by design (nothing is "after"
    the function) — so this probes a single-line range at the fixture's
    `result = validate(...)` write and checks the flagged next-read line."""
    probe = EXPECTED[lang]["mutations_probe"]
    out = _run(str(_sample_path(lang)), f":{probe['range']}", "--outputs", "--format", "json")
    data = json.loads(out)
    match = next((m for m in data["findings"] if m["var"] == probe["var"]), None)
    assert match is not None, f"{lang}: no mutation found for {probe['var']}\n{out}"
    assert match["next_read_line"] == probe["next_read_line"], (
        f"{lang}: mutations next_read_line mismatch\n{out}"
    )


# ─────────────────────────────────── --loopmap ─────────────────────────────────

def test_loopmap_finds_loop(lang):
    """--loopmap must find the fixture's Batch loop, for every language.

    Uses a dedicated `Batch` type added standalone to each fixture (BACK-439b/c
    conformance-matrix pass), not the shared entry_function — same precedent
    as Rust's count_down (BACK-427/430): a loop + field write + call effect
    that doesn't disturb any existing line-numbered assertion. Named
    Class.method extraction still fails for cpp (BACK-451, Go RESOLVED
    jiwasobi-0712); its batch_element is a :LINE-RANGE workaround instead."""
    element = EXPECTED[lang]["batch_element"]
    out = _run(str(_sample_path(lang)), element, "--view", "flow", "--kind", "loop", "--format", "json")
    data = json.loads(out)
    findings = [{"keyword": f["keyword"], "line_start": f["line_start"]} for f in data["findings"]]
    assert findings == EXPECTED[lang]["loopmap"], f"{lang}: loopmap mismatch\n{out}"


# ─────────────────────────────────── --fanout ──────────────────────────────────

def test_fanout_classifies_effect_inside_loop(lang):
    """--fanout must pair the Batch loop with its classified `cache.set(...)`
    call effect, for every language."""
    element = EXPECTED[lang]["batch_element"]
    out = _run(str(_sample_path(lang)), element, "--view", "effects", "--in-loops", "--format", "json")
    data = json.loads(out)
    assert len(data["findings"]) == 1, f"{lang}: expected exactly one loop\n{out}"
    effects = [{"line": e["line"], "kind": e["kind"]} for e in data["findings"][0]["effects"]]
    assert effects == EXPECTED[lang]["fanout_effects"], f"{lang}: fanout mismatch\n{out}"


# ───────────────────────────────── --statewrites ───────────────────────────────

def test_statewrites_classifies_field_and_call(lang):
    """--statewrites must find the Batch field write (self/this/pointer-receiver,
    a distinct tree-sitter node kind per language — BACK-439c) plus the merged
    call-based cache write, for every language."""
    element = EXPECTED[lang]["batch_element"]
    out = _run(str(_sample_path(lang)), element, "--view", "effects", "--state", "--format", "json")
    data = json.loads(out)
    findings = [{"kind": f["kind"], "line": f["line"]} for f in data["findings"]]
    assert findings == EXPECTED[lang]["statewrites"], f"{lang}: statewrites mismatch\n{out}"


# ─────────────────── BACK-450: C++ for_range_loop --varflow dispatch ──────────

def test_cpp_for_range_loop_classifies_declarator_as_write():
    """--varflow must classify a C++ range-based for loop's declarator
    (`for (int item : items)`) as WRITE, not READ.

    `for_range_loop`'s field shape (declarator=loop var, right=iterable) was
    added to node_taxonomy.py's SCOPE_NODES/GATE_NODES/KEYWORD_LABEL during
    the BACK-439b/c conformance-matrix pass, but nav_varflow.py's dispatch
    table had no branch for it — the loop var fell through to the generic
    child walk and was misread as a bare READ. Confirmed to fail pre-fix
    (line 42 reported as READ instead of WRITE)."""
    element = EXPECTED["cpp"]["batch_element"]
    out = _run(str(_sample_path("cpp")), element, "--varflow", "item", "--format", "json")
    data = json.loads(out)
    findings = [{"kind": f["kind"], "line": f["line"]} for f in data["findings"]]
    assert findings == [
        {"kind": "write", "line": 42},
        {"kind": "read", "line": 43},
        {"kind": "read", "line": 44},
    ], f"cpp: for_range_loop varflow mismatch\n{out}"


def test_kotlin_throw_is_detected_by_exits():
    """--exits must detect Kotlin's `throw` as a THROW exit.

    Kotlin wraps both `throw` and `return` in a `jump_expression` node; the
    only distinguishing child is the bare `throw`/`return` keyword node. bare
    `return` was already in RETURN_NODES so returns worked, but THROW_NODES
    carried only `throw_statement`/`throw_expression` (Java/Scala shapes) — the
    bare `throw` keyword kind was missing, so `--exits`/`--returns` were blind
    to every Kotlin throw (BACK-427 class). Found via tivi deep-conformance
    dogfooding; the entry_function processOrder has no throw, so this pins
    `validate` (throw at L6) directly. Confirmed to report only the L8 return
    pre-fix."""
    out = _run(str(_sample_path("kotlin")), "validate", "--view", "exits", "--format", "json")
    data = json.loads(out)
    findings = [{"kind": f["kind"], "line": f["line"]} for f in data["findings"]]
    assert findings == [
        {"kind": "throw", "line": 6},
        {"kind": "return", "line": 8},
    ], f"kotlin: validate exits mismatch (throw at L6 must be detected)\n{out}"


def test_swift_throw_is_detected_by_exits():
    """--exits must detect Swift's `throw` as a THROW exit.

    Swift wraps throw in a `control_transfer_statement` whose keyword child is
    `throw_keyword` (its return sibling is the bare `return` kind, already
    recognized — which is why returns worked but throws didn't). THROW_NODES
    carried only throw_statement/throw_expression + Kotlin's bare `throw`
    (BACK-497), not `throw_keyword`, so Swift throws were invisible to
    --exits/--returns. Same BACK-427 class, distinct node kind. Found via
    ios-oss deep-conformance dogfooding; entry_function processOrder has no
    throw, so this pins `validate` (guard-else throw at L6). Confirmed to report
    only the L8 return pre-fix."""
    out = _run(str(_sample_path("swift")), "validate", "--view", "exits", "--format", "json")
    data = json.loads(out)
    findings = [{"kind": f["kind"], "line": f["line"]} for f in data["findings"]]
    assert findings == [
        {"kind": "throw", "line": 6},
        {"kind": "return", "line": 8},
    ], f"swift: validate exits mismatch (guard-else throw at L6 must be detected)\n{out}"


def test_kotlin_throw_text_is_full_expression():
    """--exits' `text` for a Kotlin throw must be the full expression, not just
    the bare keyword. THROW_NODES matches on the bare 'throw' keyword-token
    node (the only node distinguishing throw from return inside a shared
    jump_expression), so a naive get_text(matched_node) renders just the word
    "throw" — kind/line/gate were already correct (BACK-497), only the display
    text was truncated. Cosmetic follow-on found alongside BACK-497, fixed by
    rendering the parent jump_expression's text for this one bare kind."""
    out = _run(str(_sample_path("kotlin")), "validate", "--view", "exits", "--format", "json")
    data = json.loads(out)
    throw = next(f for f in data["findings"] if f["kind"] == "throw")
    assert throw["text"] == 'throw IllegalArgumentException("empty order")', out


def test_swift_throw_text_is_full_expression():
    """Same cosmetic follow-on as the Kotlin case, for Swift's bare
    throw_keyword (child of control_transfer_statement)."""
    out = _run(str(_sample_path("swift")), "validate", "--view", "exits", "--format", "json")
    data = json.loads(out)
    throw = next(f for f in data["findings"] if f["kind"] == "throw")
    assert throw["text"] == "throw ValidationError.empty", out


def test_ruby_case_when_is_mapped_by_ifmap():
    """--ifmap must map Ruby `case`/`when`. Ruby's case-expression node kind is
    bare `case` and its arm is bare `when` — neither was in SWITCH_NODES/
    CASE_NODES (which carried only wrapper-suffixed shapes + Kotlin's
    when_entry), so Ruby's case/when was entirely invisible to --ifmap (only a
    trailing `else` showed). Safe bare-kind add: the outline collector skips
    anonymous nodes, and Ruby's case/when expressions are named while the
    keyword tokens are not. Found via discourse deep-conformance dogfooding."""
    out = _run(str(_sample_path("ruby")), "classify", "--view", "flow", "--kind", "if", "--format", "json")
    data = json.loads(out)
    findings = [{"keyword": f["keyword"], "line_start": f["line_start"]} for f in data["findings"]]
    assert findings == [
        {"keyword": "switch", "line_start": 44},
        {"keyword": "case", "line_start": 45},
        {"keyword": "case", "line_start": 46},
        {"keyword": "else", "line_start": 47},
    ], f"ruby: case/when ifmap mismatch\n{out}"


def test_ruby_modifier_gate_is_captured():
    """--returns/--exits must capture the gate on a Ruby statement modifier.
    `raise ArgumentError if order.nil?` was reported as an unconditional exit —
    if_modifier/unless_modifier were absent from IF_NODES/GATE_NODES, so the
    gate condition was lost (a correctness bug: a conditional raise read as
    always-raised, BACK-500). The fixture's validate uses exactly this shape."""
    out = _run(str(_sample_path("ruby")), "validate", "--view", "exits", "--format", "json")
    data = json.loads(out)
    exit_finding = data["findings"][0]
    gates = [g["text"] for g in exit_finding.get("gates", [])]
    assert gates == ["order.nil?"], (
        f"ruby: modifier gate must be captured, got {gates}\n{out}"
    )


def test_ruby_raise_is_an_exit():
    """--exits must treat Ruby `raise` as a hard exit. Ruby has no raise keyword
    node — `raise ArgumentError` is a plain method call — so it must be caught
    via _EXIT_CALL_NAMES the way die/exit are. Was invisible pre-fix (validate
    reported no exits). Found via discourse deep-conformance dogfooding."""
    out = _run(str(_sample_path("ruby")), "validate", "--view", "exits", "--format", "json")
    data = json.loads(out)
    findings = [{"kind": f["kind"], "line": f["line"]} for f in data["findings"]]
    # BACK-1482: the method's last expression (`order`, line 6) is its implicit RETURN.
    assert findings == [{"kind": "exit", "line": 5}, {"kind": "return", "line": 6}], (
        f"ruby: raise must be detected as an exit\n{out}"
    )


def test_ruby_compound_ivar_is_a_statewrite():
    """--statewrites must catch Ruby compound ivar assignment (`@sum ||= 0`,
    `@sum += x`) — node kind `operator_assignment`, which was absent from
    _ASSIGNMENT_NODES (it carried `augmented_assignment` but not Ruby's kind), so
    simple `@sum = 0` worked but compound writes were invisible. Found via
    discourse deep-conformance dogfooding."""
    out = _run(str(_sample_path("ruby")), "add", "--view", "effects", "--state", "--format", "json")
    data = json.loads(out)
    findings = [{"kind": f["kind"], "line": f["line"]} for f in data["findings"]]
    assert findings == [
        {"kind": "field", "line": 53},
        {"kind": "field", "line": 54},
    ], f"ruby: compound ivar statewrite mismatch\n{out}"


# ───────────────────── BACK-427 (remaining): Rust loop/match ──────────────────

def test_rust_outline_recognizes_expression_oriented_control_flow():
    """Not parametrized across `lang` — this closes the part of BACK-427 left
    open when `if_expression` was fixed: Rust's `while`/`for`/`match` are also
    `_expression` nodes (`while_expression`/`for_expression`/
    `match_expression`/`match_arm`), not `_statement`/`_clause`, and were
    completely invisible to --outline (a Rust function with a while/for/match
    showed nothing but its own signature). Uses a dedicated `count_down`
    function in the rust fixture rather than process_order, so the line
    numbers backing every other rust assertion in this file don't shift."""
    out = _run(str(_sample_path("rust")), "count_down", "--view", "flow", "--format", "json")
    data = json.loads(out)
    keywords = [f["keyword"] for f in data["findings"]]
    assert keywords == ["while", "for", "match", "case", "case"], (
        f"rust: count_down outline keywords mismatch\n{out}"
    )


# ─────────────────── BACK-430: Rust loop/match varflow + gates ────────────────

def test_rust_varflow_classifies_expression_loop_conditions_as_cond():
    """Regression-pin for BACK-430 bug 1: the matrix's --outline coverage of
    count_down's while/for/match (test above) does NOT exercise --varflow,
    which has its own separate node-kind dispatch (nav_varflow.py) and had
    drifted independently — `while_expression`'s condition classified as
    plain READ instead of READ/COND, and `for_expression`'s loop variable
    wasn't recognized as a WRITE at all (different field names than Go's
    for_statement: pattern/value, not left/right)."""
    out = _run(str(_sample_path("rust")), "count_down", "--varflow", "n", "--format", "json")
    data = json.loads(out)
    events = [(f["kind"], f["line"]) for f in data["findings"]]
    assert ("read/cond", 31) in events, f"rust: count_down `while n > 0` not READ/COND\n{out}"
    assert ("read", 37) in events, f"rust: count_down `match n` scrutinee not READ\n{out}"

    out_i = _run(str(_sample_path("rust")), "count_down", "--varflow", "i", "--format", "json")
    data_i = json.loads(out_i)
    events_i = [(f["kind"], f["line"]) for f in data_i["findings"]]
    assert ("write", 34) in events_i, f"rust: count_down `for i in 0..3` binding not WRITE\n{out_i}"


# ───────────────────────── check/hotspots bounded-scan guard ──────────────────

def test_check_and_hotspots_complete_quickly(lang, tmp_path):
    """`check`/`hotspots` must never hang or crash regardless of language (BACK-418/424
    class: an unbounded scan that only shows up on a real-sized tree). Fixture
    directories are tiny, so this is a smoke bound, not a scale repro -- the
    scale repro itself lives in test_rules.py's I002 ceiling tests.

    The fixture runs from a copy pinned as its own project (`.reveal.yaml`
    `root: true`). In place, the cross-file rules (D005, T006, I002) resolved the
    reveal checkout as the project root and indexed all of it: ~1,550 Python
    files, 4-8 s alone for `python`, and 31.7 s with 24 runs at once on 12 cores,
    past the timeout (BACK-2306; isolated: 0.3 s alone, 2.6 s under the same
    load). The time grew with the repo, not with anything this test is about.

    timeout=30 stays a hang guard, not a tight bound: under `-n auto` this
    subprocess competes with every other worker for CPU."""
    target = tmp_path / lang
    shutil.copytree(_lang_dir(lang), target)
    (target / ".reveal.yaml").write_text("root: true\n", encoding="utf-8")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).parents[1])
    # The hotspot ranking is `reveal metrics PATH --view hotspots` (BACK-2621); `PATH --hotspots` is a usage
    # error that never ranked anything.
    for argv in (["check", str(target)], ["metrics", str(target), "--view", "hotspots"]):
        flag = argv[-1] if argv[0] == "metrics" else argv[0]
        result = subprocess.run(
            [sys.executable, "-m", "reveal.main", *argv],
            capture_output=True, text=True, encoding='utf-8', timeout=30, env=env,
        )
        # rc 3 (scan incomplete, BACK-1824) would mean a cross-file scan escaped the
        # one-file project or was cut: neither may happen here.
        assert result.returncode in (0, 1), (
            f"{lang} {flag}: unexpected exit (rc={result.returncode}): {result.stderr}"
        )


def test_lua_table_method_is_addressable():
    """A table-qualified definition must remain distinct from the top-level run."""
    result = _run_reveal_direct(str(_sample_path('lua')), 'Batch.run', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert 'Batch.total = Batch.total + item' in result.stdout


@pytest.mark.parametrize('name', ['test_unknown_conformance_case', 'test_lua_table_method_is_addressable'])
def test_conformance_xfail_metadata_rejects_unreached_names(monkeypatch, name):
    """A typo or a non-parametrized test cannot become an inert xfail entry."""
    monkeypatch.setitem(EXPECTED['lua'], 'xfails', {name: 'negative-control reason'})
    with pytest.raises(ValueError, match='invalid conformance xfail'):
        _xfail_reason('lua', 'test_statewrites_classifies_field_and_call')


def _assert_statewrite_controls(language, cases):
    for element, expected in cases:
        result = _run_reveal_direct(
            str(_sample_path(language)), element, '--view', 'effects', '--state', '--format', 'json')
        assert result.returncode == 0, result.stderr
        findings = json.loads(result.stdout)['findings']
        assert [{'kind': f['kind'], 'line': f['line']} for f in findings] == expected


def test_lua_statewrite_call_and_local_assignment_controls():
    """The missing table-field write must not hide call/local-write regressions."""
    _assert_statewrite_controls('lua', [(':30-30', [{'kind': 'cache', 'line': 30}]), (':18-18', [])])


def test_dart_statewrite_call_and_local_assignment_controls():
    """The missing Dart field write must not hide call/local-write regressions."""
    _assert_statewrite_controls('dart', [(':33-33', [{'kind': 'cache', 'line': 33}]), (':20-20', [])])


def test_dart_trailing_return_remains_unguarded():
    """The missing handler gate must not conceal a spurious post-try gate."""
    result = _run_reveal_direct(str(_sample_path('dart')), 'processOrder', '--view', 'exits', '--format', 'json')
    assert result.returncode == 0, result.stderr
    findings = json.loads(result.stdout)['findings']
    assert next(f for f in findings if f['line'] == 21)['gates'] == []


def _assert_fixture_has_no_parse_recovery(language):
    from reveal.core import get_tree, tree_root

    path = _sample_path(language)
    source = path.read_text(encoding='utf-8')
    root = tree_root(get_tree(language, source, filename=path))
    assert root.has_error is False, f'{language}: fixture requires parser recovery'


@pytest.mark.parametrize('language', ['dart', 'lua'])
def test_dart_and_lua_conformance_fixtures_parse_without_recovery(language):
    _assert_fixture_has_no_parse_recovery(language)


def test_scala_conformance_fixture_parses_without_recovery():
    _assert_fixture_has_no_parse_recovery('scala')


def test_scala_unannotated_class_has_no_decorators():
    assert _ast_record('scala', 'Batch', 'classes')['decorators'] == []


def test_gdscript_conformance_fixture_parses_without_recovery():
    _assert_fixture_has_no_parse_recovery('gdscript')


def test_gdscript_unannotated_function_and_unbased_class_controls():
    assert _ast_record('gdscript', 'validate', 'functions')['decorators'] == []
    assert _ast_record('gdscript', 'Batch', 'classes')['bases'] == []


def test_gdscript_assignment_mutation_has_later_read():
    result = _run_reveal_direct(
        str(_sample_path('gdscript')), ':18-18', '--outputs', '--format', 'json')
    assert result.returncode == 0, result.stderr
    findings = json.loads(result.stdout)['findings']
    assert [{'var': f['var'], 'line': f['line'], 'next_read_line': f['next_read_line']}
            for f in findings] == [{'var': 'result', 'line': 18, 'next_read_line': 19}]


@pytest.mark.parametrize('cross_calls', [False, True])
def test_gdscript_direct_call_varflow_control(tmp_path, cross_calls):
    """Missing method-call arguments must not hide bare-call/declaration reads."""
    path = tmp_path / 'control.gd'
    path.write_text('func control():\n    var result = 1\n    consume(result)\n    return result\n',
                    encoding='utf-8')
    args = [str(path), 'control', '--varflow', 'result', '--format', 'json']
    if cross_calls:
        args.append('--cross-calls')
    result = _run_reveal_direct(*args)
    assert result.returncode == 0, result.stderr
    findings = json.loads(result.stdout)['findings']
    if cross_calls:
        findings = findings[0]['events']
    assert [{'kind': f['kind'], 'line': f['line']} for f in findings] == [
        {'kind': 'write', 'line': 2}, {'kind': 'read', 'line': 3}, {'kind': 'read', 'line': 4}]


def test_zig_struct_method_is_addressable():
    result = _run_reveal_direct(str(_sample_path('zig')), 'Batch.run', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert 'self.total = self.total + item' in result.stdout


def test_zig_conformance_fixture_parses_without_recovery():
    _assert_fixture_has_no_parse_recovery('zig')


def test_zig_top_level_run_remains_distinct_from_struct_method():
    result = _run_reveal_direct(str(_sample_path('zig')), 'run', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert 'return processOrder(order)' in result.stdout
    assert 'self.total' not in result.stdout


def test_zig_statewrite_call_and_local_assignment_controls():
    _assert_statewrite_controls('zig', [(':36-36', [{'kind': 'cache', 'line': 36}]), (':23-23', [])])


def test_zig_trailing_return_and_catch_free_controls():
    path = str(_sample_path('zig'))
    result = _run_reveal_direct(path, 'processOrder', '--view', 'exits', '--format', 'json')
    assert result.returncode == 0, result.stderr
    findings = json.loads(result.stdout)['findings']
    assert next(f for f in findings if f['line'] == 24)['gates'] == []
    for flags in [('--view', 'flow', '--kind', 'try'), ('--view', 'flow', '--kind', 'loop'),
                  ('--view', 'effects', '--in-loops')]:
        result = _run_reveal_direct(path, 'run', *flags, '--format', 'json')
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)['findings'] == []


def test_zig_if_return_keeps_branch_gate():
    result = _run_reveal_direct(
        str(_sample_path('zig')), 'validate', '--view', 'exits', '--format', 'json')
    assert result.returncode == 0, result.stderr
    findings = json.loads(result.stdout)['findings']
    assert [{'line': f['line'], 'gate_lines': [g['line'] for g in f['gates']]}
            for f in findings] == [{'line': 7, 'gate_lines': [6]}, {'line': 9, 'gate_lines': []}]


@pytest.mark.parametrize('cross_calls', [False, True])
def test_zig_declaration_and_call_read_varflow_control(cross_calls):
    args = [str(_sample_path('zig')), ':12-22', '--varflow', 'result', '--format', 'json']
    if cross_calls:
        args.append('--cross-calls')
    result = _run_reveal_direct(*args)
    assert result.returncode == 0, result.stderr
    findings = json.loads(result.stdout)['findings']
    if cross_calls:
        findings = findings[0]['events']
    assert [{'kind': f['kind'], 'line': f['line']} for f in findings] == [
        {'kind': 'write', 'line': 13}, {'kind': 'read', 'line': 20}]
