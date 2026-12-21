"""Recall-gate controls: tiny real git corpora, each independent oracle, and the comparison."""
import ast
import importlib.util
import json
import os
import re
import subprocess
import textwrap
import shutil
import sys
from pathlib import Path

import pytest
import yaml

from reveal.analyzers.imports.views import ImportView

from reveal.adapters.imports import ImportsAdapter
from reveal.analyzers.imports.resolution import ProjectResolver
from reveal.analyzers.imports.types import ImportGraph

pytestmark = pytest.mark.component
SCRIPTS = Path(__file__).resolve().parent.parent / 'scripts'


def _load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


oracles = _load('recall_oracles')  # the gate imports it by name, as when run from scripts/
gate = _load('recall_gate')
needs_gcc = pytest.mark.skipif(sys.platform == 'win32' or not shutil.which('gcc'),
                               reason='optional GCC oracle requires a qualified POSIX compiler host')
needs_cargo = pytest.mark.skipif(not shutil.which('cargo'), reason='the Rust oracle reads cargo metadata')


def _repo(root: Path, files: dict, recall: dict) -> tuple[Path, dict]:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding='utf-8')
    subprocess.run(['git', 'init', '-q', str(root)], check=True, timeout=30)
    subprocess.run(['git', '-C', str(root), 'add', '.'], check=True, timeout=30)
    subprocess.run(['git', '-C', str(root), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                    'commit', '-qm', 'fixture'], check=True, timeout=30)
    sha = subprocess.run(['git', '-C', str(root), 'rev-parse', 'HEAD'], check=True, timeout=30,
                         capture_output=True, text=True, encoding='utf-8').stdout.strip()
    return root.resolve(), {'sha': sha, 'recall': recall}


def _build(root: Path, entry: dict):
    config = entry['recall']
    oracle = oracles.ORACLES[config['oracle']]
    importers = oracles.tracked_files(root, config['importer_dirs'], oracle.suffixes)
    return oracle.build(oracles.Scope(root, (root / config.get('scan_root', '.')).resolve(), importers, config))


@pytest.fixture
def corpus(tmp_path):
    return _repo(tmp_path, {
        'src/target.h': 'int probe(void);\n',
        'src/clean.c': '#include "target.h"\nint probe(void) { return 1; }\n',
        'src/partial.c': '#include "target.h"\nint broken( {{{\n',
    }, {'oracle': 'gcc-c', 'importer_dirs': ['src'], 'include_dirs': ['src']})


PYTHON = {
    'pyproject.toml': '[project]\nname = "pkg"\n',
    'pkg/__init__.py': 'VALUE = 1\n',
    'pkg/a.py': 'from . import b, VALUE\nfrom .sub.c import thing\n',
    'pkg/b.py': ('import pkg.a\nfrom typing import TYPE_CHECKING\n'
                 'if TYPE_CHECKING:\n    from pkg import sub\n'),
    'pkg/sub/__init__.py': '',
    'pkg/sub/c.py': 'thing = 1\n',
}


@pytest.fixture
def python_corpus(tmp_path):
    return _repo(tmp_path, PYTHON, {'oracle': 'python-ast', 'importer_dirs': ['.']})


@needs_gcc
def test_independent_oracle_sees_partial_source_and_measurement(corpus):
    root, entry = corpus
    oracle, coverage = _build(root, entry)
    assert oracle == {'src/target.h': ['src/clean.c', 'src/partial.c']}
    assert coverage['files'] == 3 and coverage['directives'] == 2
    measured = gate.measure(entry, root)
    assert measured['hit_edges'] == 2 and measured['recall'] == measured['precision'] == 1
    assert measured['partial_files'] == 1 and measured['oracle'] == 'gcc-c'


@needs_gcc
def test_cpp_oracle_uses_the_cpp_population_and_language(tmp_path):
    root, entry = _repo(tmp_path, {
        'code/target.hpp': 'struct Probe {};\n',
        'code/use.cpp': '#include "target.hpp"\nProbe p;\n',
        'code/skip.c': '#include "target.hpp"\n',  # a C file is outside the C++ population
    }, {'oracle': 'gcc-cpp', 'importer_dirs': ['code'], 'include_dirs': ['code']})
    assert _build(root, entry)[0] == {'code/target.hpp': ['code/use.cpp']}
    measured = gate.measure(entry, root)
    assert measured['recall'] == measured['precision'] == 1


def test_python_oracle_resolves_like_the_interpreter_and_skips_type_checking(python_corpus):
    root, entry = python_corpus
    edges, coverage = _build(root, entry)
    assert edges == {
        'pkg/__init__.py': ['pkg/a.py'],   # VALUE is a symbol of the package
        'pkg/a.py': ['pkg/b.py'],
        'pkg/b.py': ['pkg/a.py'],          # from . import b: sibling submodule
        'pkg/sub/c.py': ['pkg/a.py'],      # multi-segment relative import
    }
    assert coverage['type_checking_skipped'] == 1 and coverage['files'] == 5
    measured = gate.measure(entry, root)
    assert measured['recall'] == measured['precision'] == 1 and measured['oracle_edges'] == 4


PYTHON_LAZY = {
    'pyproject.toml': '[project]\nname = "pkg"\n',
    'pkg/__init__.py': '',
    'pkg/a.py': 'VALUE = 1\n',
    'pkg/lazy_only.py': 'def f():\n    import pkg.a\n',                      # every import of a.py here is function-level
    'pkg/mixed.py': 'import pkg.a\n\n\ndef g():\n    import pkg.a\n',         # one load-time import makes the edge load-time
    'pkg/klass.py': 'class K:\n    import pkg.a\n',                          # a class body at module level runs at load time
    'pkg/nested.py': 'def h():\n    class K:\n        import pkg.a\n',        # a class body inside a function does not
}


@pytest.fixture
def lazy_corpus(tmp_path):
    return _repo(tmp_path, PYTHON_LAZY, {'oracle': 'python-ast', 'importer_dirs': ['.']})


def test_python_oracle_splits_edges_by_the_nearest_function_ancestor(lazy_corpus):
    root, entry = lazy_corpus
    oracle = oracles.ORACLES['python-ast']
    scope = oracles.Scope(root, root, oracles.tracked_files(root, ['.'], oracle.suffixes), entry['recall'])
    edges, _ = oracle.build(scope)
    assert edges['pkg/a.py'] == ['pkg/klass.py', 'pkg/lazy_only.py', 'pkg/mixed.py', 'pkg/nested.py']
    assert oracle.lazy_only(scope) == {'pkg/a.py': ['pkg/lazy_only.py', 'pkg/nested.py']}


def test_each_lazy_mode_is_scored_as_rendered_and_a_mislabelled_edge_is_seen(lazy_corpus, monkeypatch):
    root, entry = lazy_corpus
    baseline = gate.measure(entry, root)
    modes = baseline['lazy']
    assert modes['exclude']['oracle_edges'] == 2 and modes['only']['oracle_edges'] == 2
    assert all(m['recall'] == m['precision'] == 1 for m in modes.values())
    assert modes['only']['edge_rule']['lazy'] == 'only' and modes['exclude']['edge_rule']['lazy'] == 'exclude'
    # Negative control: the engine files the mixed edge under &lazy=only. The all-edges row stays perfect,
    # which is why the per-mode rows exist.
    real = ImportGraph.is_lazy_edge
    monkeypatch.setattr(ImportGraph, 'is_lazy_edge',
                        lambda self, src, dst: real(self, src, dst) or src.name == 'mixed.py')
    measured = gate.measure(entry, root)
    assert measured['recall'] == measured['precision'] == 1
    assert measured['lazy']['only']['differences'] == [{'target': 'pkg/a.py', 'missed': [], 'extra': ['pkg/mixed.py']}]
    assert measured['lazy']['exclude']['differences'] == [{'target': 'pkg/a.py', 'missed': ['pkg/mixed.py'], 'extra': []}]
    failures = gate.regressions({'py': measured}, {'py': baseline})
    assert any('lazy=exclude recall dropped' in f for f in failures)
    assert any('lazy=only extra-edge population changed' in f for f in failures)


def test_a_new_lazy_row_needs_a_baseline_review(lazy_corpus):
    root, entry = lazy_corpus
    measured = gate.measure(entry, root)
    without = {k: v for k, v in measured.items() if k != 'lazy'}
    assert gate.regressions({'py': measured}, {'py': without}) == [
        'py: lazy=exclude baseline missing; review required', 'py: lazy=only baseline missing; review required']
    assert gate.regressions({'py': without}, {'py': measured}) == [
        'py: lazy=exclude measurement missing', 'py: lazy=only measurement missing']


@pytest.fixture
def test_import_corpus(tmp_path):
    return _repo(tmp_path, {
        'pyproject.toml': '[project]\nname = "pkg"\n',
        'pkg/__init__.py': '',
        'pkg/shared.py': '',
        'pkg/test_only_target.py': '',
        'pkg/use.py': 'import pkg.shared\nimport tests.helper\n',
        'tests/__init__.py': '',
        'tests/helper.py': 'import pkg.shared\nimport pkg.test_only_target\n',
        'empty_suite/__init__.py': '',
    }, {'oracle': 'python-ast', 'importer_dirs': ['.'], 'test_importer_dirs': ['tests']})


def test_test_exclusion_scores_importers_not_targets_and_detects_ignored_parameter(test_import_corpus, monkeypatch):
    root, entry = test_import_corpus
    baseline = gate.measure(entry, root)
    row = baseline['tests']['exclude']
    assert row['oracle_edges'] == row['hit_edges'] == 2
    assert row['recall'] == row['precision'] == 1
    assert row['edge_rule']['tests'] == 'importers_not_counted'
    assert row['test_population'] == {'directories': ['tests'], 'files': 2, 'edges': 2}
    # A target under tests/ remains valid: exclusion selects importers, not targets.
    assert row['targets'] == 2
    monkeypatch.setattr(ImportGraph, 'without_test_importers', lambda self, test_layout: self)
    measured = gate.measure(entry, root)
    assert measured['recall'] == measured['precision'] == 1
    assert measured['lazy'] == baseline['lazy']
    assert measured['tests']['exclude']['differences'] == [
        {'target': 'pkg/shared.py', 'missed': [], 'extra': ['tests/helper.py']},
        {'target': 'pkg/test_only_target.py', 'missed': [], 'extra': ['tests/helper.py']},
    ]
    assert any('tests=exclude extra-edge population changed' in failure
               for failure in gate.regressions({'py': measured}, {'py': baseline}))


def test_test_exclusion_detects_wrongly_classified_production_importer(test_import_corpus, monkeypatch):
    from reveal.utils import path_utils

    root, entry = test_import_corpus
    baseline = gate.measure(entry, root)
    real = path_utils.is_test_path
    monkeypatch.setattr(path_utils, 'is_test_path', lambda path: real(path) or Path(path).name == 'use.py')
    with pytest.raises(RuntimeError, match='tests=exclude.*zero oracle edges'):
        gate.measure(entry, root)
    assert baseline['tests']['exclude']['hit_edges'] == 2


def test_test_exclusion_zero_truth_is_unavailable_recall_and_still_scores_extras(test_import_corpus, monkeypatch):
    root, entry = test_import_corpus
    entry['recall']['importer_dirs'] = ['tests']
    measured = gate.measure(entry, root)
    row = measured['tests']['exclude']
    assert row['oracle_edges'] == row['hit_edges'] == row['extra_edges'] == 0
    assert row['recall'] is row['precision'] is None
    monkeypatch.setattr(ImportGraph, 'without_test_importers', lambda self, test_layout: self)
    broken = gate.measure(entry, root)['tests']['exclude']
    assert broken['recall'] is None and broken['precision'] == 0
    assert broken['extra_edges'] == 2


def test_test_exclusion_requires_reviewed_nonvacuous_population(test_import_corpus):
    root, entry = test_import_corpus
    measured = gate.measure(entry, root)
    without = {key: value for key, value in measured.items() if key != 'tests'}
    assert gate.regressions({'py': measured}, {'py': without}) == [
        'py: tests=exclude baseline missing; review required']
    assert gate.regressions({'py': without}, {'py': measured}) == ['py: tests=exclude measurement missing']
    changed = json.loads(json.dumps(measured))
    changed['tests']['exclude']['test_population']['directories'] = ['another-reviewed-layout']
    assert any('test_population' in failure for failure in gate.regressions({'py': changed}, {'py': measured}))
    changed = json.loads(json.dumps(measured))
    changed['tests']['exclude']['partial_files'] += 1
    assert any('tests=exclude: partial_files rose' in failure
               for failure in gate.regressions({'py': changed}, {'py': measured}))
    for directories in ([], ['missing'], ['../escape'], ['/absolute'], ['pkg/shared.py']):
        entry['recall']['test_importer_dirs'] = directories
        with pytest.raises(RuntimeError, match='test_importer_dirs'):
            gate.measure(entry, root)
    entry['recall']['test_importer_dirs'] = ['empty_suite']
    with pytest.raises(RuntimeError, match='test population has zero oracle edges'):
        gate.measure(entry, root)
    entry['recall']['test_importer_dirs'] = ['tests']
    entry['recall']['importer_dirs'] = ['pkg']
    with pytest.raises(RuntimeError, match='test.*population|test.*edges'):
        gate.measure(entry, root)


def test_test_exclusion_discloses_unrecognized_corpus_test_helpers(tmp_path):
    root, entry = _repo(tmp_path, {
        'pyproject.toml': '[project]\nname = "pkg"\n',
        'pkg/__init__.py': '',
        'pkg/target.py': '',
        'pkg/use.py': 'import pkg.target\n',
        't/unit/test_target.py': 'import pkg.target\n',
        't/unit/helper.py': 'import pkg.target\n',
    }, {'oracle': 'python-ast', 'importer_dirs': ['.'], 'test_importer_dirs': ['t/unit']})
    measured = gate.measure(entry, root)
    assert measured['recall'] == measured['precision'] == 1
    row = measured['tests']['exclude']
    assert row['test_population']['edges'] == 2
    assert row['oracle_edges'] == row['hit_edges'] == row['extra_edges'] == 1
    assert row['recall'] == 1 and row['precision'] == 0.5
    assert row['differences'] == [{'target': 'pkg/target.py', 'missed': [], 'extra': ['t/unit/helper.py']}]


def test_python_file_the_oracle_cannot_parse_is_a_failure_not_a_smaller_truth(tmp_path):
    root, entry = _repo(tmp_path, {**PYTHON, 'pkg/bad.py': 'def broken(:\n'},
                        {'oracle': 'python-ast', 'importer_dirs': ['.']})
    with pytest.raises(RuntimeError, match='could not parse 1 file'):
        _build(root, entry)


RUST = {
    'Cargo.toml': '[package]\nname = "fixture"\nversion = "0.1.0"\nedition = "2021"\n',
    'src/main.rs': 'mod a;\nmod d;\nuse crate::{a::{b, c}, d::Thing};\nfn main() {}\n',
    'src/a.rs': 'pub mod b;\npub mod c;\n',
    'src/a/b.rs': 'use super::c::Item;\n',
    'src/a/c.rs': 'pub struct Item;\n',
    'src/d.rs': 'pub struct Thing;\n',
}


@needs_cargo
def test_rust_oracle_expands_nested_groups_and_super_paths(tmp_path):
    root, entry = _repo(tmp_path, RUST, {'oracle': 'rust-cargo', 'importer_dirs': ['.']})
    assert _build(root, entry)[0] == {
        'src/a/b.rs': ['src/main.rs'],
        'src/a/c.rs': ['src/a/b.rs', 'src/main.rs'],
        'src/d.rs': ['src/main.rs'],
    }
    assert oracles.rust_use_paths('crate::x::{self, y::{z, w as v}}') == ['crate::x', 'crate::x::y::z', 'crate::x::y::w']
    measured = gate.measure(entry, root)
    assert measured['recall'] == measured['precision'] == 1


@needs_cargo
def test_rust_aliased_use_list_item_is_an_edge(tmp_path):
    root, entry = _repo(tmp_path, {**RUST, 'src/main.rs': 'mod a;\nmod d;\nuse crate::{d::Thing as T};\nfn main() {}\n'},
                        {'oracle': 'rust-cargo', 'importer_dirs': ['.']})
    assert _build(root, entry)[0]['src/d.rs'] == ['src/main.rs']
    assert gate.measure(entry, root)['recall'] == 1


# BACK-2549: crate roots and in-tree crate names come from cargo metadata, files from rustc's module tree.
@needs_cargo
def test_rust_oracle_reads_every_cargo_shape_and_reveal_agrees(tmp_path):
    """[[bin]]/[[test]] roots outside src/, a workspace-inherited and a renamed path dependency, the own
    library from an integration test: the edges the engine test fixes, scored end to end."""
    from test_rust_package_model_back2549 import EXPECTED, WORKSPACE
    files = {rel: textwrap.dedent(text).lstrip() for rel, text in WORKSPACE.items()}
    root, entry = _repo(tmp_path, files, {'oracle': 'rust-cargo', 'importer_dirs': ['.']})
    edges, coverage = _build(root, entry)
    by_importer = {}
    for target, importers in edges.items():
        for importer in importers:
            by_importer.setdefault(importer, set()).add(target)
    assert by_importer == EXPECTED
    assert coverage['packages'] == 4 and coverage['manifests_failed'] == 0 and coverage['unscored_importers'] == 0
    measured = gate.measure(entry, root)
    assert measured['recall'] == measured['precision'] == 1


RUST_TREE = {
    'Cargo.toml': '[package]\nname = "tree"\nversion = "0.1.0"\nedition = "2021"\n',
    'src/lib.rs': ('mod a;\nmod b;\nmod c;\n// mod commented;\n/* mod /* nested */ hidden; */\n'
                   'const S: &str = r#"mod fake;"#;\n#[cfg(unix)]\n#[path = "os/unix.rs"]\nmod os;\n'
                   '#[cfg(windows)]\n#[path = "os/windows.rs"]\nmod os;\nfn f() { mod in_fn; }\n'
                   'pub struct Root;\n#[cfg(test)]\nmod tests {\n    pub struct TempDir;\n}\n'),
    'src/a.rs': 'pub mod helpers;\n',
    'src/a/helpers.rs': 'pub struct H;\n',
    'src/b.rs': 'mod x;\nuse crate::a::helpers;\n',
    'src/b/x.rs': 'use super::helpers::H;\nuse crate::Root;\nuse crate::tests::TempDir;\n',
    'src/c.rs': 'mod y;\nuse crate::a::*;\n',
    'src/c/y.rs': 'use super::helpers::H;\nuse crate::os::Thing;\n',
    'src/os/unix.rs': 'pub struct Thing;\n',
    'src/os/windows.rs': 'pub struct Thing;\n',
    'src/commented.rs': 'use crate::a::helpers::H;\n',
    'src/hidden.rs': 'pub struct Never;\n',
    'src/fake.rs': 'pub struct Never;\n',
    'src/in_fn.rs': 'pub struct Never;\n',
}


@needs_cargo
def test_rust_module_tree_follows_mod_declarations_bindings_and_cfg_alternatives(tmp_path):
    root, entry = _repo(tmp_path, RUST_TREE, {'oracle': 'rust-cargo', 'importer_dirs': ['.']})
    edges, coverage = _build(root, entry)
    assert edges == {
        'src/a.rs': ['src/c.rs'],                                       # a glob depends on its module
        'src/a/helpers.rs': ['src/b.rs', 'src/b/x.rs', 'src/c/y.rs'],   # a `use` binding and a glob, followed
        'src/lib.rs': ['src/b/x.rs'],                                   # an inline module lives in its file
        'src/os/unix.rs': ['src/c/y.rs'],                               # both #[cfg] alternatives
        'src/os/windows.rs': ['src/c/y.rs'],
    }
    # commented-out, comment-hidden, string-only and fn-local modules are no part of the crate
    assert coverage['unscored_importers'] == 4
    assert coverage['anchor_item_paths'] == 1   # crate::Root: an item of the anchor module itself
    assert oracles.rust_unscored_importers(oracles.Scope(root, root, oracles.tracked_files(
        root, ['.'], frozenset({'.rs'})), {})) == {root / f'src/{n}.rs' for n in ('commented', 'hidden', 'fake', 'in_fn')}


def test_rust_tokens_skip_comments_strings_and_chars_and_keep_path_attributes():
    text = ("// mod a;\n/* /* mod b; */ mod c; */\nlet s = \"mod d;\"; let r = r##\"mod e;\"##;\n"
            "let ch = '{'; let l: &'static str = x;\n#[path = \"p.rs\"]\nmod f;\nmod g { mod h; use crate::k; }\n"
            "fn z() { use super::q; mod i; }\n")
    declarations, uses = oracles.rust_file_items(text)
    assert declarations == [((), 'f', 'p.rs', False), ((), 'g', None, True), (('g',), 'h', None, False)]
    assert uses == [(('g',), 'crate::k', True), ((), 'super::q', False)]


@needs_cargo
def test_an_unscored_importer_is_out_of_the_population_on_both_sides(tmp_path):
    """A file no crate compiles has no true edges; the engine's edges from it are not extras either."""
    root, entry = _repo(tmp_path, {**RUST, 'src/dead.rs': 'use crate::d::Thing;\n'},
                        {'oracle': 'rust-cargo', 'importer_dirs': ['.']})
    measured = gate.measure(entry, root)
    assert measured['coverage']['unscored_importers'] == 1
    assert measured['extra_edges'] == 0 and measured['recall'] == 1


def test_rust_oracle_labels_only_function_body_uses_local():
    _declarations, uses = oracles.rust_file_items(
        "use crate::a::T;\nmod inner { use crate::b::T; }\nfn f() { use crate::c::T; if x { use crate::d::T; } }\n"
        "impl S { fn m(&self) { use crate::e::T; } }\nuse crate::g::T; // fn no() { use crate::h::T; }\n")
    assert [(body.split("::")[1], top) for _module, body, top in uses] == [
        ("a", True), ("b", True), ("c", False), ("d", False), ("e", False), ("g", True)]
    assert oracles.ORACLES["rust-cargo"].lazy_only is oracles.rust_lazy_only_edges


def test_rust_oracle_requires_cargo(tmp_path, monkeypatch):
    root, entry = _repo(tmp_path, RUST, {'oracle': 'rust-cargo', 'importer_dirs': ['.']})
    monkeypatch.setattr(oracles.shutil, 'which', lambda name: None)
    with pytest.raises(RuntimeError, match='cargo is required'):
        _build(root, entry)


JAVA = {
    'lib/pom.xml': '<project/>\n',
    'lib/src/com/ex/A.java': ('package com.ex;\nimport com.ex.util.B;\nimport static com.ex.util.C.helper;\n'
                              'import com.ex.util.C.Inner;\npublic class A {}\n'),
    'lib/src/com/ex/E.java': 'package com.ex;\nimport com.ex.util.C.Inner.Deep;\npublic class E {}\n',
    'lib/src/com/ex/util/B.java': 'package com.ex.util;\nimport com.ex.A;\npublic class B {}\n',
    'lib/src/com/ex/util/C.java': ('package com.ex.util;\npublic class C {\n  public static void helper() {}\n'
                                   '  public static class Inner { public static class Deep {} }\n}\n'),
}


def test_java_oracle_handles_static_nested_and_wildcard_imports(tmp_path):
    root, entry = _repo(tmp_path, {**JAVA, 'mirror/src/com/ex/A.java': 'package com.ex;\npublic class A {}\n'},
                        {'oracle': 'java-jls', 'scan_root': 'lib', 'importer_dirs': ['lib/src']})
    assert _build(root, entry)[0] == {
        'lib/src/com/ex/A.java': ['lib/src/com/ex/util/B.java'],
        'lib/src/com/ex/util/B.java': ['lib/src/com/ex/A.java'],
        'lib/src/com/ex/util/C.java': ['lib/src/com/ex/A.java', 'lib/src/com/ex/E.java'],  # E: two nesting levels
    }
    measured = gate.measure(entry, root)  # the mirror outside scan_root is invisible to both sides
    assert measured['recall'] == measured['precision'] == 1


def _java_wildcard(tmp_path):
    return _repo(tmp_path, {**JAVA, 'lib/src/com/ex/util/B.java': 'package com.ex.util;\nimport com.ex.*;\npublic class B {}\n',
                            'lib/src/com/ex/D.java': 'package com.ex;\npublic class D {}\n'},
                 {'oracle': 'java-jls', 'scan_root': 'lib', 'importer_dirs': ['lib/src']})


def test_java_oracle_counts_a_package_wildcard_and_scores_no_edge(tmp_path):
    """One rule with Kotlin and Scala (BACK-1711 D-W1/D-W2): a package wildcard names no file."""
    edges, coverage = _build(*_java_wildcard(tmp_path))
    assert not any('lib/src/com/ex/util/B.java' in importers for importers in edges.values())
    assert edges  # the fixture's explicit imports still score, so the empty result is not a dead oracle
    assert coverage['in_tree_package_wildcards'] == 1 and coverage['type_member_wildcards'] == 0


def test_java_package_wildcard_agrees_with_reveal_and_the_gate_is_exact(tmp_path):
    root, entry = _java_wildcard(tmp_path)
    measured = gate.measure(entry, root)
    assert measured['recall'] == measured['precision'] == 1 and measured['extra_edges'] == 0


def _java_member_wildcards(tmp_path):
    files = {**JAVA, 'lib/src/com/ex/F.java': ('package com.ex;\nimport com.ex.util.C.*;\n'
                                                'import static com.ex.util.C.*;\npublic class F {}\n')}
    return _repo(tmp_path, files, {'oracle': 'java-jls', 'scan_root': 'lib', 'importer_dirs': ['lib/src']})


def test_java_oracle_type_member_wildcards_name_the_file_declaring_the_type(tmp_path):
    edges, coverage = _build(*_java_member_wildcards(tmp_path))
    assert 'lib/src/com/ex/F.java' in edges['lib/src/com/ex/util/C.java']
    assert coverage['type_member_wildcards'] == 2 and coverage['in_tree_package_wildcards'] == 0


def test_java_type_member_wildcards_are_edges_in_reveal(tmp_path):
    root, entry = _java_member_wildcards(tmp_path)
    measured = gate.measure(entry, root)
    assert measured['recall'] == measured['precision'] == 1


def test_java_duplicate_types_in_scope_are_ambiguous_not_guessed(tmp_path):
    """Without a pom.xml nothing says which copy an importer builds with: the measurement is unavailable."""
    files = {path: text for path, text in JAVA.items() if path != 'lib/pom.xml'}
    root, entry = _repo(tmp_path, {**files, 'lib/src2/com/ex/A.java': 'package com.ex;\npublic class A {}\n'},
                        {'oracle': 'java-jls', 'scan_root': 'lib', 'importer_dirs': ['lib/src']})
    with pytest.raises(RuntimeError, match='duplicate type'):
        _build(root, entry)


def _maven_pom(artifact, *, version=None, parent=None, modules=(), deps=()):
    head = (f'<parent><groupId>com.ex</groupId><artifactId>{parent[0]}</artifactId><version>{parent[1]}</version>'
            f'</parent>' if parent else '<groupId>com.ex</groupId>')
    return (f'<project xmlns="http://maven.apache.org/POM/4.0.0">{head}<artifactId>{artifact}</artifactId>'
            + (f'<version>{version}</version>' if version else '')
            + '<modules>' + ''.join(f'<module>{m}</module>' for m in modules) + '</modules><dependencies>'
            + ''.join(f'<dependency><groupId>com.ex</groupId><artifactId>{d}</artifactId>'
                      f'<version>${{project.version}}</version></dependency>' for d in deps)
            + '</dependencies></project>')


def _maven_reactor(prefix, flavor, modules):
    parent = ('parent', f'1-{flavor}')
    files = {f'{prefix}pom.xml': _maven_pom('parent', version=f'1-{flavor}', modules=modules),
             f'{prefix}core/pom.xml': _maven_pom('core', parent=parent),
             f'{prefix}core/src/com/ex/Pre.java': 'package com.ex;\npublic class Pre {}\n',
             f'{prefix}tests/pom.xml': _maven_pom('tests', parent=parent, deps=['core']),
             f'{prefix}tests/test/com/ex/t/PreTest.java': 'package com.ex.t;\nimport com.ex.Pre;\npublic class PreTest {}\n'}
    return files


# BACK-2552: Guava's shape. Two reactors (pom.xml, android/pom.xml) declare com.ex.Pre; a GWT module carries
# its own super-source copy.
MAVEN_REACTORS = {
    **_maven_reactor('', 'jre', ['core', 'tests', 'gwt']),
    **_maven_reactor('android/', 'android', ['core', 'tests']),
    'gwt/pom.xml': _maven_pom('gwt', parent=('parent', '1-jre'), deps=['core']),
    'gwt/super/com/ex/Pre.java': 'package com.ex;\npublic class Pre {}\n',
    'gwt/src/com/ex/g/G.java': 'package com.ex.g;\nimport com.ex.Pre;\npublic class G {}\n',
}


def test_java_oracle_scores_a_duplicate_type_against_the_copy_on_the_maven_build_path(tmp_path):
    edges, coverage = _build(*_repo(tmp_path, MAVEN_REACTORS, {'oracle': 'java-jls', 'importer_dirs': ['.']}))
    assert edges == {'core/src/com/ex/Pre.java': ['tests/test/com/ex/t/PreTest.java'],
                     'android/core/src/com/ex/Pre.java': ['android/tests/test/com/ex/t/PreTest.java'],
                     'gwt/super/com/ex/Pre.java': ['gwt/src/com/ex/g/G.java']}
    # com.ex.Pre (four copies) and com.ex.t.PreTest (one per reactor)
    assert coverage['duplicate_types'] == 2 and coverage['duplicate_type_imports_undecided'] == 0


def test_java_oracle_leaves_what_the_build_path_cannot_decide_unscored(tmp_path):
    """Two copies in the importer's own module, and two modules of one reactor sharing groupId:artifactId (the
    oracle reads no versions): undecided and counted, never guessed."""
    files = {**MAVEN_REACTORS, 'gwt/super2/com/ex/Pre.java': 'package com.ex;\npublic class Pre {}\n',
             'android/pom.xml': _maven_pom('parent', version='1-android', modules=['core', 'tests', 'core2']),
             'android/core2/pom.xml': _maven_pom('core', version='2-android')}
    edges, coverage = _build(*_repo(tmp_path, files, {'oracle': 'java-jls', 'importer_dirs': ['.']}))
    assert edges == {'core/src/com/ex/Pre.java': ['tests/test/com/ex/t/PreTest.java']}
    assert coverage['duplicate_type_imports_undecided'] == 2


def test_java_maven_reactors_agree_with_reveal_and_the_gate_is_exact(tmp_path):
    root, entry = _repo(tmp_path, MAVEN_REACTORS, {'oracle': 'java-jls', 'importer_dirs': ['.']})
    measured = gate.measure(entry, root)
    assert measured['oracle_edges'] == 3
    assert measured['recall'] == measured['precision'] == 1 and measured['extra_edges'] == 0


@pytest.mark.disk_cache
def test_a_reveal_side_loss_is_measured_and_fails_the_gate(python_corpus, monkeypatch, tmp_path):
    # CI runs with the disk cache ON; the second measure() below must not be served the first one's graph
    # (the gate measures the engine uncached), or the injected loss goes unseen. ci-local exports
    # REVEAL_DISK_CACHE=0, so this marker is what makes the local gate see the CI condition.
    monkeypatch.setenv('REVEAL_CACHE_DIR', str(tmp_path / 'cache'))
    # Negative control: the comparison is not vacuous. Drop every edge reveal resolves from
    # pkg/b.py and the gate must see the miss; drop all of them and it must refuse a zero.
    root, entry = python_corpus
    baseline = gate.measure(entry, root)
    real = ProjectResolver._resolve_statement_edges

    def lossy(self, stmt, file_path, *args, **kwargs):
        return None if file_path.name == 'b.py' else real(self, stmt, file_path, *args, **kwargs)

    monkeypatch.setattr(ProjectResolver, '_resolve_statement_edges', lossy)
    measured = gate.measure(entry, root)
    assert measured['recall'] == 0.75
    assert measured['differences'] == [{'target': 'pkg/a.py', 'missed': ['pkg/b.py'], 'extra': []}]
    # The fixture has no function-level import, so every edge is in the exclude view and the loss shows there too.
    assert gate.regressions({'py': measured}, {'py': baseline}) == [
        'py: recall dropped 100.000000% -> 75.000000%', 'py: lazy=exclude recall dropped 100.000000% -> 75.000000%']
    monkeypatch.setattr(ProjectResolver, '_resolve_statement_edges', lambda *args, **kwargs: None)
    with pytest.raises(RuntimeError, match='zero oracle edges'):
        gate.measure(entry, root)


def test_the_gate_scores_what_imports_renders_not_the_private_graph(python_corpus, monkeypatch):
    # BACK-2062: the gate once read adapter._graph.reverse_deps, so it stayed green while the
    # rendered answer lost an importer. Drop pkg/b.py from the rendered summary only; the graph keeps it.
    root, entry = python_corpus
    real = ImportsAdapter._format_importers

    def render_without_b(self, importers):
        result = real(self, importers)
        for module in result['entries']:
            module['importers'] = [d for d in module['importers'] if not d.replace('\\', '/').endswith('pkg/b.py')]  # absolute here, native separators; relativized after
            module['fan_in'] = len(module['importers'])
        return result

    monkeypatch.setattr(ImportsAdapter, '_format_importers', render_without_b)
    measured = gate.measure(entry, root)
    assert measured['recall'] == 0.75
    assert measured['differences'] == [{'target': 'pkg/a.py', 'missed': ['pkg/b.py'], 'extra': []}]


def test_a_truncated_rendered_summary_is_a_failure_not_a_smaller_answer(python_corpus, monkeypatch):
    # The rendered entry list may be cut; the gate must see total > len(entries) and refuse.
    root, entry = python_corpus
    real = ImportsAdapter._format_importers

    def cut(self, importers):
        result = real(self, importers)
        result['entries'] = result['entries'][:1]  # total still says what the full answer held
        return result

    monkeypatch.setattr(ImportsAdapter, '_format_importers', cut)
    with pytest.raises(RuntimeError, match='truncated'):
        gate.measure(entry, root)


def test_go_package_rows_fan_out_to_each_file_of_the_package_minus_itself(tmp_path):
    # Go's directory summary keys a package's importers by its directory; the gate gives each file of the
    # package that row, less the file itself (the oracle's fan-out), and leaves a file-keyed row as it is.
    pkg, other = tmp_path / 'pkg', tmp_path / 'other'
    a, b, user, lone = pkg / 'a.go', pkg / 'b.go', other / 'user.go', tmp_path / 'lone.go'
    graph = {'by_target': {pkg: {a, user}, lone: {user}}, 'partial_files': 0, 'edge_rule': {'k': 'v'}}
    fanned = gate.package_files(graph, [a, b, user])
    assert fanned['by_target'] == {a: {user}, b: {a, user}, lone: {user}}
    assert fanned['partial_files'] == 0 and fanned['edge_rule'] == {'k': 'v'}


def test_the_gate_scores_one_stated_rule_and_refuses_another(python_corpus, monkeypatch):
    # BACK-2062: the oracles' truth is every edge, function-level included, tests included,
    # TYPE_CHECKING excluded. The gate records the rule imports:// printed and refuses an answer
    # computed under any other rule, instead of scoring it against the wrong truth.
    root, entry = python_corpus
    measured = gate.measure(entry, root)
    assert measured['edge_rule']['lazy'] == 'include' and measured['edge_rule']['tests'] == 'included'
    real = ImportView._edge_rule

    def load_time_only(self, *args, **kwargs):
        return {**real(self, *args, **kwargs), 'lazy': 'exclude'}

    monkeypatch.setattr(ImportView, '_edge_rule', load_time_only)
    with pytest.raises(RuntimeError, match="rule lazy='exclude'"):
        gate.measure(entry, root)


def test_the_report_names_each_combination_it_declines(tmp_path, monkeypatch):
    # Every other parameter combination is listed with its reason, never left as 'runs, unmeasured'.
    monkeypatch.setattr(gate, '_selected', lambda manifest, wanted, signal='imports': ([], []))
    output = tmp_path / 'report.json'
    gate.main(['--corpus-root', str(tmp_path), '--output', str(output), '--baseline', str(tmp_path / 'none')])
    report = json.loads(output.read_text(encoding='utf-8'))
    declined = {row['combination']: row['reason'] for row in report['declined']}
    assert set(declined) == {'lazy=exclude', 'lazy=only', 'tests=exclude', 'tests=exclude with lazy=exclude/only'}
    assert all(declined.values())
    assert 'python-ast' in declined['lazy=exclude'] and 'typescript-compiler' in declined['lazy=exclude']
    assert 'test_importer_dirs' in declined['tests=exclude']
    assert 'no engine parameter' not in declined['tests=exclude']
    assert report['scored'] == {'lazy': 'include', 'tests': 'included', 'type_checking': 'excluded'}


def test_unknown_oracle_and_escaping_scan_root_fail(python_corpus):
    root, entry = python_corpus
    with pytest.raises(RuntimeError, match="Unknown recall oracle 'nope'"):
        gate.measure({**entry, 'recall': {**entry['recall'], 'oracle': 'nope'}}, root)
    with pytest.raises(RuntimeError, match='scan_root'):
        gate.measure({**entry, 'recall': {**entry['recall'], 'scan_root': '..'}}, root)


@needs_gcc
def test_population_and_metric_regressions_bite(corpus):
    root, entry = corpus
    baseline = gate.measure(entry, root)
    assert not gate.regressions({'c': baseline}, {'c': baseline})
    for field, value in [('recall', 0), ('precision', 0), ('targets', 0), ('sha', 'wrong'), ('oracle', 'gcc-cpp')]:
        assert gate.regressions({'c': {**baseline, field: value}}, {'c': baseline})
    assert gate.regressions({}, {'c': baseline})
    assert gate.regressions({'c': baseline}, {}) == ['c: baseline missing; review required']
    assert gate.regressions({}, {}) == ['Baseline is empty; measurement unavailable']
    assert gate.regressions({'c': baseline, 'other': baseline}, {'c': baseline})


def test_missing_pin_empty_oracle_and_zero_hits_fail(corpus, monkeypatch):
    root, entry = corpus
    with pytest.raises(RuntimeError, match='pin mismatch'):
        gate.measure({**entry, 'sha': 'wrong'}, root)
    fake = oracles.Oracle(oracles.C_SUFFIXES, lambda scope: ({}, {'files': 0}))
    monkeypatch.setitem(gate.ORACLES, 'gcc-c', fake)
    with pytest.raises(RuntimeError, match='zero rows'):
        gate.measure(entry, root)
    fake = oracles.Oracle(oracles.C_SUFFIXES, lambda scope: ({'src/target.h': ['src/nonexistent.c']},
                                                             {'files': 3, 'directives': 1}))
    monkeypatch.setitem(gate.ORACLES, 'gcc-c', fake)
    with pytest.raises(RuntimeError, match='zero oracle edges'):
        gate.measure(entry, root)


def test_gcc_unavailable_is_not_an_empty_oracle(corpus, monkeypatch):
    root, entry = corpus
    monkeypatch.setattr(oracles.shutil, 'which', lambda name: None)
    with pytest.raises(RuntimeError, match='prerequisite unavailable'):
        _build(root, entry)


def test_unqualified_windows_probe_is_not_an_empty_oracle(corpus, monkeypatch):
    root, entry = corpus
    monkeypatch.setattr(oracles.sys, 'platform', 'win32')
    with pytest.raises(RuntimeError, match='Windows probe not qualified'):
        _build(root, entry)


def test_missing_baseline_leaves_a_failure_report(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, 'measure', lambda *args: {'recall': 1, 'precision': 1, 'hit_edges': 1,
                                                        'oracle_edges': 1})
    output = tmp_path / 'report.json'
    assert gate.main(['--corpus-root', str(tmp_path), '--output', str(output),
                      '--baseline', str(tmp_path / 'missing')]) == 1
    report = json.loads(output.read_text(encoding='utf-8'))
    assert report['failures'] and report['measured_at']


def test_a_partial_run_compares_only_its_corpora_and_rejects_unknown_ids(tmp_path, monkeypatch):
    manifest = tmp_path / 'manifest.yaml'
    manifest.write_text('corpora:\n'
                        '  - {id: one, language: c, recall: {oracle: gcc-c}}\n'
                        '  - {id: two, language: c, recall: {oracle: gcc-c}}\n'
                        '  - {language: go}\n', encoding='utf-8')
    row = {'oracle': 'gcc-c', 'sha': 's', 'targets': 1, 'oracle_edges': 1, 'hit_edges': 1, 'coverage': {},
           'recall': 1, 'precision': 1}
    baseline = tmp_path / 'baseline.json'
    baseline.write_text(json.dumps({'one': row, 'two': row}), encoding='utf-8')
    monkeypatch.setattr(gate, 'MANIFEST', manifest)
    measured = []
    monkeypatch.setattr(gate, 'measure', lambda entry, root: measured.append(entry['id']) or row)
    args = ['--corpus-root', str(tmp_path), '--output', str(tmp_path / 'r.json'), '--baseline', str(baseline)]
    assert gate.main([*args, '--corpus', 'two']) == 0 and measured == ['two']
    assert gate.main([*args, '--corpus', 'go']) == 1
    assert 'go: no recall entry' in json.loads((tmp_path / 'r.json').read_text(encoding='utf-8'))['failures'][0]
    measured.clear()
    assert gate.main(args) == 0 and measured == ['one', 'two']
    assert gate.main([*args, '--corpus', 'one', '--write-baseline']) == 0
    assert set(json.loads(baseline.read_text(encoding='utf-8'))) == {'one', 'two'}  # merged, not replaced


@pytest.mark.skipif(sys.platform == 'win32',
                    reason='the GCC oracle refuses before probing on Windows (BACK-1674)')
def test_slow_probe_gets_the_larger_budget_and_a_timeout_is_a_disclosed_failure(corpus, monkeypatch):
    # BACK-1678: a cold macOS runner blew the old 15 s budget on a one-line probe. The budget is now
    # a named 60 s constant, and a probe that still times out is a named measurement failure, not a
    # raw TimeoutExpired and never an empty/"unresolved" oracle row.
    root, entry = corpus
    seen = []

    def hang(cmd, **kwargs):
        seen.append(kwargs.get('timeout'))
        raise subprocess.TimeoutExpired(cmd, kwargs.get('timeout'))

    monkeypatch.setattr(oracles.shutil, 'which', lambda name: '/usr/bin/gcc')
    real_run = subprocess.run
    monkeypatch.setattr(oracles.subprocess, 'run', lambda cmd, **kw: hang(cmd, **kw) if cmd[0] == 'gcc'
                        else real_run(cmd, **kw))
    with pytest.raises(RuntimeError, match=r'timed out after 60s.*target\.h'):
        _build(root, entry)
    assert seen == [oracles.ORACLE_PROBE_TIMEOUT] and oracles.ORACLE_PROBE_TIMEOUT >= 60


@needs_gcc
def test_a_fast_probe_is_unaffected_by_the_timeout_handling(corpus):
    root, entry = corpus
    oracle, _ = _build(root, entry)
    assert oracle == {'src/target.h': ['src/clean.c', 'src/partial.c']}


def _ts_config(**extra):
    return {'oracle': 'typescript-compiler', 'importer_dirs': ['src'],
            'exclude_importer_suffixes': ['.d.ts', '.d.mts', '.d.cts'],
            'typescript_version': '5.9.3', 'node_version': '22.14.0', 'tsconfig': 'tsconfig.json', **extra}


DEFAULT_TS_ORACLE_MODULE = SCRIPTS / 'oracles/node_modules/typescript'


def _compiler_oracle_module():
    """The TypeScript module the compiler oracle runs, or a skip naming why there is none.

    CI never installs TypeScript, so with no REVEAL_TS_ORACLE_MODULE and no default copy the probe
    is skipped before node starts: a Windows runner once timed out in this optional probe and
    reported a setup ERROR (BACK-1801). A probe that times out also skips with its reason."""
    if not shutil.which('node'):
        pytest.skip('optional Node/TypeScript compiler oracle not installed')
    module = os.environ.get('REVEAL_TS_ORACLE_MODULE')
    if module is None:
        if not DEFAULT_TS_ORACLE_MODULE.is_dir():
            pytest.skip(f'optional TypeScript oracle dependency not installed ({DEFAULT_TS_ORACLE_MODULE.name} '
                        'absent under scripts/oracles/node_modules; set REVEAL_TS_ORACLE_MODULE)')
        module = str(DEFAULT_TS_ORACLE_MODULE)
    try:
        probe = subprocess.run(['node', '-e', 'console.log(require(process.argv[1]).version)', module],
                               capture_output=True, text=True, encoding='utf-8', timeout=120)
    except subprocess.TimeoutExpired:
        pytest.skip('optional TypeScript oracle probe timed out after 120 s (node -e require(typescript))')
    if probe.returncode:
        pytest.skip('optional TypeScript oracle dependency not installed')
    assert probe.stdout.strip() == '5.9.3'
    return module


@pytest.fixture
def compiler_oracle():
    return _compiler_oracle_module()


def test_compiler_oracle_probe_skips_without_spawning_node_when_typescript_is_absent(monkeypatch, tmp_path):
    monkeypatch.delenv('REVEAL_TS_ORACLE_MODULE', raising=False)
    monkeypatch.setattr(sys.modules[__name__], 'DEFAULT_TS_ORACLE_MODULE', tmp_path / 'typescript')
    monkeypatch.setattr(shutil, 'which', lambda name: '/usr/bin/node')
    spawned = []
    monkeypatch.setattr(subprocess, 'run', lambda *a, **k: spawned.append(a) or pytest.fail('node was spawned'))
    with pytest.raises(pytest.skip.Exception, match='absent under scripts/oracles/node_modules'):
        _compiler_oracle_module()
    assert spawned == []


def test_compiler_oracle_probe_timeout_is_a_skip_with_its_reason(monkeypatch, tmp_path):
    (tmp_path / 'typescript').mkdir()
    monkeypatch.setenv('REVEAL_TS_ORACLE_MODULE', str(tmp_path / 'typescript'))
    monkeypatch.setattr(shutil, 'which', lambda name: '/usr/bin/node')

    def timed_out(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], 120)
    monkeypatch.setattr(subprocess, 'run', timed_out)
    with pytest.raises(pytest.skip.Exception, match='timed out after 120 s'):
        _compiler_oracle_module()


@pytest.fixture
def typescript_corpus(tmp_path, compiler_oracle):
    return _repo(tmp_path, {
        'package.json': '{"name":"oracle-fixture","private":true}',
        'tsconfig.json': '{"compilerOptions":{"baseUrl":".","paths":{"@lib/*":["src/lib/*"]},"allowJs":true,"module":"esnext","moduleResolution":"bundler","jsx":"react-jsx"}}',
        'src/lib/value.ts': 'export const value = 1;\n',
        'src/lib/index.ts': 'export { value } from "./value";\n',
        'src/use.tsx': 'import { value } from "@lib/value";\nexport const View = () => <div>{value}</div>;\n',
        'src/use.js': 'export { value } from "./lib";\n',
        'src/dynamic.ts': 'const mod = import("./lib/value");\n',
        'src/types.ts': 'export type T = typeof import("@lib/value");\n',
        'src/decl.d.ts': 'import { value } from "./lib/value";\n',
    }, _ts_config())


def test_compiler_oracle_resolves_aliases_barrels_dynamic_and_js(typescript_corpus):
    root, entry = typescript_corpus
    edges, coverage = _build(root, entry)
    assert edges == {'src/lib/index.ts': ['src/use.js'],
                     'src/lib/value.ts': ['src/dynamic.ts', 'src/lib/index.ts', 'src/types.ts', 'src/use.tsx']}
    assert coverage['files'] == 6 and coverage['declaration_files_skipped'] == 1
    assert coverage['typescript_version'] == '5.9.3' and coverage['population_digest']
    measured = gate.measure(entry, root)
    assert measured['recall'] == measured['precision'] == 1


def test_compiler_oracle_lost_edge_fails_the_existing_gate(typescript_corpus, monkeypatch):
    root, entry = typescript_corpus
    baseline = gate.measure(entry, root)
    real = ProjectResolver._resolve_statement_edges
    def lossy(self, stmt, file_path, *args, **kwargs):
        return None if file_path.name == 'use.tsx' else real(self, stmt, file_path, *args, **kwargs)
    monkeypatch.setattr(ProjectResolver, '_resolve_statement_edges', lossy)
    current = gate.measure(entry, root)
    assert current['recall'] == .8
    assert gate.regressions({'ts': current}, {'ts': baseline}) == [
        'ts: recall dropped 100.000000% -> 80.000000%',
        'ts: lazy=exclude recall dropped 100.000000% -> 80.000000%']


def test_compiler_oracle_wrong_toolchain_and_zero_population_fail(typescript_corpus):
    root, entry = typescript_corpus
    with pytest.raises(RuntimeError, match='toolchain mismatch'):
        _build(root, {'recall': {**entry['recall'], 'typescript_version': '0.0.0'}})
    with pytest.raises(RuntimeError, match='zero rows'):
        gate.measure({**entry, 'recall': {**entry['recall'], 'importer_dirs': ['absent']}}, root)


def test_compiler_oracle_missing_node_is_a_failure(python_corpus, monkeypatch):
    root, _ = python_corpus
    monkeypatch.setattr(oracles.shutil, 'which', lambda name: None)
    with pytest.raises(RuntimeError, match='prerequisite unavailable'):
        oracles.build_typescript_oracle(oracles.Scope(root, root, [], _ts_config()))


def _pinned_go_available():
    if not shutil.which('go'):
        return False
    try:
        result = subprocess.run(['go', 'version'], capture_output=True, text=True, env={**os.environ, 'GOTOOLCHAIN': 'local'},
                                encoding='utf-8', check=True, timeout=30)
        return result.stdout.split()[2] == oracles.GO_ORACLE_VERSION
    except (OSError, subprocess.SubprocessError, IndexError):
        return False


needs_go = pytest.mark.skipif(not _pinned_go_available(),
                             reason=f'optional {oracles.GO_ORACLE_VERSION} oracle toolchain unavailable')


@pytest.fixture
def go_corpus(tmp_path):
    return _repo(tmp_path, {
        'go.mod': 'module example.org/project\n\ngo 1.20\n',
        'target/target.go': 'package target\nfunc Run() {}\n',
        'use/use.go': 'package use\nimport alias "example.org/project/target"\nfunc Run() { alias.Run() }\n',
        'use/strings.go': 'package use\n// import "example.org/project/target"\nvar Text = `import "example.org/project/target"`\n',
    }, {'oracle': 'go-toolchain', 'importer_dirs': ['.'], 'go_version': oracles.GO_ORACLE_VERSION})


@needs_go
def test_go_native_parser_and_public_package_projection(go_corpus):
    root, entry = go_corpus
    edges, coverage = _build(root, entry)
    assert edges == {'target/target.go': ['use/use.go']}
    assert coverage['files'] == 3 and coverage['resolved_statements'] == 1
    measured = gate.measure(entry, root)
    assert measured['recall'] == measured['precision'] == 1


@needs_go
def test_go_lost_edge_fails_the_existing_gate(go_corpus, monkeypatch):
    root, entry = go_corpus
    before = gate.measure(entry, root)
    original = ImportsAdapter._format_importers
    def drop(self, importers):
        answer = original(self, importers)
        answer['entries'], answer['total'] = [], 0  # a consistent loss; a cut list fails as truncated
        return answer
    monkeypatch.setattr(ImportsAdapter, '_format_importers', drop)
    with pytest.raises(RuntimeError, match='zero oracle edges'):
        gate.measure(entry, root)
    assert gate.regressions({'go': {**before, 'recall': 0.5}}, {'go': before})


def test_the_go_oracle_pin_is_the_toolchain_recall_yml_installs_and_the_manifest_names():
    # Three places name the Go toolchain; if they disagree, every Go row fails in CI or in the push gate.
    trigger = _load('check_imports_gate')
    assert trigger.pinned_go(SCRIPTS.parent) == oracles.GO_ORACLE_VERSION
    manifest = yaml.safe_load((SCRIPTS.parent / 'tests/corpus/manifest.yaml').read_text(encoding='utf-8'))
    rows = [entry['recall'] for entry in manifest['corpora'] if entry.get('recall', {}).get('oracle') == 'go-toolchain']
    assert rows and {row.get('go_version', oracles.GO_ORACLE_VERSION) for row in rows} == {oracles.GO_ORACLE_VERSION}


@needs_go
def test_go_wrong_toolchain_is_unavailable(go_corpus):
    root, entry = go_corpus
    entry['recall']['go_version'] = 'go0.0.0'
    with pytest.raises(RuntimeError, match='requires go0.0.0'):
        _build(root, entry)


@needs_go
def test_go_pattern_that_matches_nothing_is_a_failure_not_a_smaller_population(go_corpus):
    # go list exits 0 with a warning for a pattern that matches no package (a workspace module's
    # directory named from another module does this); the oracle refuses instead of shrinking.
    root, entry = go_corpus
    (root / 'docs').mkdir()
    (root / 'docs/README').write_text('no Go here\n', encoding='utf-8')
    entry['recall']['importer_dirs'] = ['.', 'docs']
    with pytest.raises(RuntimeError, match='matched nothing'):
        _build(root, entry)


def test_python_call_oracle_handles_aliases_nested_scopes_and_negative_text(tmp_path):
    root, entry = _repo(tmp_path, {
        'pkg/a.py': 'from elsewhere import target as alias\ndef outer():\n alias()\n def inner():\n  helper()\n return inner\nclass API:\n def method(self):\n  self.target()\nTEXT = "target()"\n# target()\n',
    }, {})
    scope = oracles.Scope(root, root, [root / 'pkg/a.py'], {})
    edges, coverage = oracles.build_python_calls_oracle(scope)
    assert edges == {'target': ['pkg/a.py::method', 'pkg/a.py::outer'], 'helper': ['pkg/a.py::inner']}
    assert coverage['functions'] == 3


def test_python_call_loss_and_bad_population_fail(tmp_path, monkeypatch):
    root, entry = _repo(tmp_path, {
        'pkg/a.py': 'def caller():\n target()\n helper()\n',
        'pkg/b.py': 'def target(): pass\ndef helper(): pass\n',
    }, {})
    entry['call_recall'] = {'scan_root': 'pkg', 'importer_dirs': ['pkg']}
    before = gate.measure_calls(entry, root)
    assert before['recall'] == before['precision'] == 1
    from reveal.adapters.calls import adapter
    original = adapter.find_callers
    monkeypatch.setattr(adapter, 'find_callers', lambda path, target, **kw: (
        {**original(path, target, **kw), 'levels': [], 'total_callers': 0} if target == 'target'
        else original(path, target, **kw)))
    after = gate.measure_calls(entry, root)
    assert after['recall'] == 0.5 and gate.regressions({'calls': after}, {'calls': before})
    (root / 'pkg/a.py').write_text('def broken(:\n', encoding='utf-8')
    with pytest.raises(SyntaxError):
        gate.measure_calls(entry, root)


def _call_corpus(tmp_path):
    root, entry = _repo(tmp_path, {
        'pkg/a.py': 'def caller():\n target()\n helper()\n',
        'pkg/b.py': 'def target(): pass\ndef helper(): pass\ndef other():\n target()\n',
    }, {})
    entry['call_recall'] = {'scan_root': 'pkg', 'importer_dirs': ['pkg']}
    return root, entry


def test_the_calls_gate_scores_what_calls_renders_not_the_index(tmp_path, monkeypatch):
    # BACK-2062: measure_calls read find_callers directly, so a caller lost between the index and the
    # rendered calls:// answer stayed green. Drop pkg/b.py::other from the adapter's answer only.
    root, entry = _call_corpus(tmp_path)
    assert gate.measure_calls(entry, root)['recall'] == 1
    from reveal.adapters.calls.adapter import CallsAdapter
    real = CallsAdapter._callers

    def without_other(self, name, query_format):
        result = real(self, name, query_format)
        for level in result['levels']:
            level['callers'] = [row for row in level['callers'] if row['caller'] != 'other']
        result['total_callers'] = sum(len(level['callers']) for level in result['levels'])
        return result

    monkeypatch.setattr(CallsAdapter, '_callers', without_other)
    measured = gate.measure_calls(entry, root)
    assert measured['differences'] == [{'target': 'target', 'missed': ['pkg/b.py::other'], 'extra': []}]
    assert measured['recall'] == 2 / 3


def test_a_cut_calls_answer_is_a_failure_not_a_smaller_answer(tmp_path, monkeypatch):
    root, entry = _call_corpus(tmp_path)
    from reveal.adapters.calls.adapter import CallsAdapter
    real = CallsAdapter._callers

    def cut(self, name, query_format):
        result = real(self, name, query_format)
        for level in result['levels']:
            level['callers'] = level['callers'][:1]  # total_callers still says what the full answer held
        return result

    monkeypatch.setattr(CallsAdapter, '_callers', cut)
    with pytest.raises(RuntimeError, match='truncated'):
        gate.measure_calls(entry, root)


# --- BACK-2658: calls:// exits 3 for a file tree-sitter read only through error recovery. The calls gate
# counts it as partial_files, as imports does, instead of refusing to measure; any other exit 3 still fails. ---

def test_a_recovered_file_beside_the_population_is_counted_not_refused(tmp_path):
    root, entry = _call_corpus(tmp_path)
    # Untracked, so outside the oracle's population, but under the scan root calls:// reads.
    scratch = root / 'pkg/scratch.py'
    scratch.write_text('def broken(:\n    pass\n', encoding='utf-8')
    measured = gate.measure_calls(entry, root)  # exit 3 on every target: refused before BACK-2658
    assert measured['partial_files'] == 1
    scratch.unlink()
    clean = gate.measure_calls(entry, root)
    assert clean['partial_files'] == 0
    assert {k: v for k, v in measured.items() if k != 'partial_files'} == {
        k: v for k, v in clean.items() if k != 'partial_files'}
    assert any('partial_files rose 0 -> 1' in failure
               for failure in gate.regressions({'calls': measured}, {'calls': clean}))


@pytest.mark.parametrize('warnings, expected', [
    ([], 0),
    ([{'type': 'parse_recovered', 'count': 7, 'files': ['a.c']}, {'type': 'analysis_incomplete', 'message': 'x'}], 7),
])
def test_exit_3_for_recovered_files_alone_is_qualified(warnings, expected):
    code = 3 if expected else 0
    assert gate._calls_partial_files({'meta': {'warnings': warnings}}, code, 't') == expected


@pytest.mark.parametrize('warnings', [
    [{'type': 'parse_recovered', 'count': 1}, {'type': 'analysis_failed', 'count': 1}],  # an unreadable file too
    [{'type': 'parse_recovered', 'count': 1}, {'type': 'worker_lost'}],
    [{'type': 'analysis_incomplete', 'count': 2, 'unit': 'directories'}],  # lost directories
    [{'type': 'analysis_incomplete', 'message': 'Required analysis is incomplete'}],  # incomplete, no recovered file
])
def test_exit_3_for_any_other_loss_still_refuses_the_measurement(warnings):
    with pytest.raises(RuntimeError, match='measurement unavailable'):
        gate._calls_partial_files({'meta': {'warnings': warnings}}, 3, 't')


def test_swapped_extra_and_improvement_require_reviewed_baseline():
    baseline = {'oracle': 'fixture', 'sha': 'pin', 'targets': 1, 'oracle_edges': 2,
                'coverage': {}, 'extra_edges': 1, 'recall': 1, 'precision': 2 / 3,
                'differences': [{'target': 'target.py', 'missed': [], 'extra': ['a.py']}]}
    swapped = {**baseline, 'differences': [{'target': 'target.py', 'extra': ['b.py']}]}
    assert 'extra-edge population changed' in gate.regressions({'x': swapped}, {'x': baseline})[0]
    improved = {**baseline, 'extra_edges': 0, 'precision': 1, 'differences': []}
    assert gate.regressions({'x': improved}, {'x': baseline})
    assert not gate.regressions({'x': improved}, {'x': improved})
    assert gate.regressions({'x': baseline}, {'x': improved})


# --- Oracle independence (BACK-1840 F9): the oracles must not depend on the resolver they measure. ---

REVEAL_NAMES = {'reveal', 'reveal-cli', 'reveal_cli'}  # the package, its PyPI name, and its module spelling
_QUOTED = r'''(['"`])([^'"`\n]+)\1'''
_COMMENTS = re.compile(r'/\*.*?\*/|(?:^|(?<=\s))//[^\n]*', re.S)
_JS_IMPORTS = [re.compile(r'\brequire\s*\(\s*' + _QUOTED), re.compile(r'\bimport\s*\(\s*' + _QUOTED),
               re.compile(r'\bimport\s+(?:[^\'"`;()]*?\bfrom\s+)?' + _QUOTED)]
_GO_IMPORT_BLOCK = re.compile(r'^\s*import\s*\((.*?)^\s*\)', re.S | re.M)
_GO_IMPORT_LINE = re.compile(r'^\s*import\s+(?:[\w.]+\s+)?"([^"\n]+)"', re.M)
_GO_IMPORT_SPEC = re.compile(r'^\s*(?:[\w.]+\s+)?"([^"\n]+)"', re.M)
_SHELL_JS = re.compile(r'''\b(?:spawn|spawnSync|execFile|execFileSync|fork)\s*\(\s*(['"`])reveal\1'''
                       r'''|\bexec(?:Sync)?\s*\(\s*['"`]reveal\b|['"`]-m['"`]\s*,\s*['"`]reveal['"`]''')
_SHELL_GO = re.compile(r'\bexec\.Command(?:Context)?\(\s*(?:\w+\s*,\s*)?"reveal"|"-m"\s*,\s*"reveal"')
_PY_PROCESS_CALLS = {'run', 'Popen', 'call', 'check_call', 'check_output', 'system', 'popen', 'spawnlp', 'spawnvp',
                     'execlp', 'execvp', 'import_module', '__import__'}


def _mentions_reveal_command(node: ast.AST) -> bool:
    """A string under a process/import call that is or starts with a reveal invocation, or a '-m', 'reveal' pair."""
    for child in ast.walk(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            words = child.value.split()
            if words and words[0] in REVEAL_NAMES:
                return True
        if isinstance(child, (ast.List, ast.Tuple)):
            values = [e.value for e in child.elts if isinstance(e, ast.Constant)]
            if any(a == '-m' and b in REVEAL_NAMES for a, b in zip(values, values[1:])):
                return True
    return False


def oracle_imports(source: str, language: str) -> list[str]:
    """Names the oracle source imports, in the forms the predicate recognises."""
    names: list[str] = []
    if language == 'python':
        tree = ast.parse(source)
        names += [alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names]
        names += [node.module or '' for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    elif language == 'js':
        code = _COMMENTS.sub(' ', source)
        names += [m.group(2) for pattern in _JS_IMPORTS for m in pattern.finditer(code)]
    elif language == 'go':
        code = _COMMENTS.sub(' ', source)
        for block in _GO_IMPORT_BLOCK.findall(code):
            names += _GO_IMPORT_SPEC.findall(block)
        names += _GO_IMPORT_LINE.findall(code)
    return names


def _names_reveal(name: str) -> bool:
    """Any path or dotted segment spelled like Reveal; `revealjs` is a different package."""
    return any(part.lower() in REVEAL_NAMES for part in re.split(r'[/.]', name))


def shells_out_to_reveal(source: str, language: str) -> bool:
    if language == 'python':
        return any(isinstance(node, ast.Call) and _mentions_reveal_command(node)
                   and getattr(node.func, 'attr', getattr(node.func, 'id', '')) in _PY_PROCESS_CALLS
                   for node in ast.walk(ast.parse(source)))
    pattern = _SHELL_JS if language == 'js' else _SHELL_GO
    return bool(pattern.search(_COMMENTS.sub(' ', source)))


def depends_on_reveal(source: str, language: str) -> bool:
    """True when the oracle imports Reveal (any spelling) or runs it as a subprocess."""
    return (any(_names_reveal(name) for name in oracle_imports(source, language))
            or shells_out_to_reveal(source, language))


ORACLE_PLANTS = [
    # (id, language, source, must_catch)
    ('js-require', 'js', "const r = require('reveal');", True),
    ('js-require-relative', 'js', "const r = require('../reveal/x');", True),
    ('js-require-template', 'js', "const r = require(`reveal`);", True),
    ('js-require-pypi-name', 'js', "require('reveal-cli');", True),
    ('js-dynamic-import', 'js', "import('reveal');", True),
    ('js-spawnsync-python-m', 'js', "require('child_process').spawnSync('python', ['-m', 'reveal']);", True),
    ('js-spawn-reveal', 'js', "const { spawn } = require('child_process');\nspawn('reveal', ['depends://x']);", True),
    ('js-execfile-reveal', 'js', "execFile('reveal', ['x'], cb);", True),
    ('go-grouped', 'go', 'import (\n\t"os"\n\t"example.org/reveal"\n)\n', True),
    ('go-grouped-alias', 'go', 'import (\n\t"os"\n\tr "example.org/reveal/core"\n)\n', True),
    ('go-single-line', 'go', 'import "example.org/reveal"\nimport (\n\t"os"\n)\n', True),
    ('go-single-line-alias', 'go', 'import r "example.org/reveal"\n', True),
    ('go-exec-command', 'go', 'import (\n\t"os/exec"\n)\nfunc f() { exec.Command("reveal", "depends://x").Run() }\n', True),
    ('go-exec-python-m', 'go', 'func f() { exec.Command("python", "-m", "reveal").Run() }\n', True),
    ('py-import', 'python', 'import reveal.adapters\n', True),
    ('py-from-import', 'python', 'from reveal.adapters import depends\n', True),
    ('py-subprocess-run', 'python', "import subprocess\nsubprocess.run(['reveal', 'depends://x'])\n", True),
    ('py-subprocess-python-m', 'python', "import subprocess, sys\nsubprocess.run([sys.executable, '-m', 'reveal', 'x'])\n", True),
    ('py-subprocess-shell-string', 'python', "import subprocess\nsubprocess.check_output('reveal depends://x', shell=True)\n", True),
    # Negative controls: none of these depends on Reveal.
    ('js-comment-mentions-reveal', 'js', "// reveal is the resolver we measure; never require('reveal') here\nconst fs = require('fs');", False),
    ('js-unrelated-revealjs', 'js', "const r = require('revealjs');", False),
    ('js-string-mentions-reveal', 'js', "const fs = require('fs');\nconsole.log('reveal says hi');", False),
    ('go-comment-mentions-reveal', 'go', 'import (\n\t"os"\n)\n// reveal is the resolver we measure\n', False),
    ('go-unrelated-revealjs', 'go', 'import "example.org/revealjs"\n', False),
    ('go-exec-other-command', 'go', 'func f() { exec.Command("go", "list").Run() }\n', False),
    ('py-comment-mentions-reveal', 'python', "import os\n# reveal is the resolver we measure\n", False),
    ('py-unrelated-revealjs', 'python', 'import revealjs\n', False),
    ('py-subprocess-other', 'python', "import subprocess\nsubprocess.run(['go', 'list'])\n", False),
]


@pytest.mark.parametrize('language,source,must_catch',
                         [pytest.param(lang, src, catch, id=name) for name, lang, src, catch in ORACLE_PLANTS])
def test_oracle_independence_predicate_on_planted_snippets(language, source, must_catch):
    assert depends_on_reveal(source, language) is must_catch


@pytest.mark.parametrize('language,path', [
    ('python', 'recall_oracles.py'), ('python', 'oracles/python_build_paths.py'),
    ('js', 'ts_import_oracle.cjs'), ('go', 'oracles/go_import_oracle.go'),
])
def test_oracles_never_depend_on_reveal(language, path):
    # The oracle must stay independent of the resolver it measures, or a shared bug scores 100%.
    source = (SCRIPTS / path).read_text(encoding='utf-8')
    # Positive control per file: a file whose imports all go unrecognised must fail, not borrow another's.
    assert oracle_imports(source, language), f'{path}: the predicate recognised no import'
    assert not depends_on_reveal(source, language)


# --- partial_files is gated (BACK-1840 F10): more partially parsed files is a regression, fewer is not. ---

def _committed_baseline() -> dict:
    return json.loads((Path(__file__).resolve().parent / 'corpus' / 'recall_baseline.json').read_text(encoding='utf-8'))


# Perturbations are relative to the committed baseline, so a reviewed re-baseline of partial_files (BACK-2503)
# does not turn an increase into a decrease.
@pytest.mark.parametrize('key,rise', [('c', 6), ('go-client_golang', 5)])
def test_more_partial_files_than_baseline_is_a_regression(key, rise):
    baseline = _committed_baseline()
    raised = baseline[key]['partial_files'] + rise
    current = json.loads(json.dumps(baseline))
    assert gate.regressions(current, baseline) == []  # unperturbed control: the committed baseline passes
    current[key]['partial_files'] = raised
    failures = gate.regressions(current, baseline)
    assert any(f.startswith(f'{key}: partial_files') for f in failures), failures


@pytest.mark.parametrize('key,drop', [('c', None), ('c-curl', 1)])  # None: all the way to 0
def test_fewer_partial_files_than_baseline_is_not_a_regression(key, drop):
    baseline = _committed_baseline()
    lowered = 0 if drop is None else baseline[key]['partial_files'] - drop
    assert lowered < baseline[key]['partial_files']  # perturbation really is a decrease
    current = json.loads(json.dumps(baseline))
    current[key]['partial_files'] = lowered
    assert gate.regressions(current, baseline) == []


def test_missing_partial_files_is_disclosed_not_failed_or_crashed():
    baseline = _committed_baseline()
    old_baseline = json.loads(json.dumps(baseline))
    del old_baseline['c']['partial_files']  # a baseline written before the field existed
    current = json.loads(json.dumps(baseline))
    notes: list[str] = []
    assert gate.regressions(current, old_baseline, notes) == []
    assert notes == ['c: partial_files not compared (baseline has no partial_files)']
    lost = json.loads(json.dumps(baseline))
    del lost['c-curl']['partial_files']
    notes = []
    assert gate.regressions(lost, baseline, notes) == []
    assert notes == ['c-curl: partial_files not compared (measurement has no partial_files)']
    # Neither side carries the field (rows from before it existed): nothing to compare, nothing to disclose.
    notes = []
    calls = {'calls': {k: v for k, v in baseline['c'].items() if k != 'partial_files'}}
    assert gate.regressions(calls, calls, notes) == [] and notes == []


def test_partial_parse_is_counted_and_a_lost_file_is_refused():
    # BACK-2062: imports:// exits 3 for a file parsed with errors (a complete answer, an incomplete
    # analysis); the gate counts it as failed minus lost, as the CLI's own summary does. A file lost
    # to a dead worker or an unreadable path makes the answer smaller than the tree's: refuse it.
    assert gate._partial_files({'meta': {'files_failed_count': 3, 'files_lost_count': 0}}) == 3
    with pytest.raises(RuntimeError, match='lost 1 file'):
        gate._partial_files({'meta': {'files_failed_count': 3, 'files_lost_count': 1}})
    with pytest.raises(RuntimeError, match='cannot qualify'):
        gate._partial_files({'meta': {}})


# BACK-2079: the scala-declared oracle labels function-level imports from braces and indentation alone.
_SCALA_SCOPE_SOURCE = '''package app

import pkg.TMod

object Imp {
  def f(): Int = {
    import pkg.TFn
    TFn.v
  }
  val g = (y: Int) => {
    import pkg.TLambda
    TLambda.v
  }
  implicit def exec(fb: Int): Int =
    fb + 1

  "a spec block" should {
    import pkg.InSpecBlock
  }
  def start(
      implicit
      F: Int): Int = {
    import pkg.WrappedHeader
    F
  }
  def abs: Int
  object Inner {
    import pkg.NotLocal
  }
  def s3 =
    import pkg.Scala3Body
    1
  import pkg.AfterDedent
  def proc() {
    import pkg.Procedure
  }
  def withDefault(x: Int = 1): Int = x
  object After {
    import pkg.AfterDefault
  }
}
'''


def test_scala_oracle_labels_only_def_body_imports_local():
    clean = oracles.jvm_strip_noise(_SCALA_SCOPE_SOURCE)
    local = oracles._scala_def_body_lines(clean, _SCALA_SCOPE_SOURCE)
    lines = _SCALA_SCOPE_SOURCE.split('\n')
    scoped = {re.search(r'import pkg\.(\w+)', line).group(1): index in local
              for index, line in enumerate(lines) if 'import pkg.' in line}
    assert scoped == {'TMod': False, 'TFn': True, 'TLambda': False, 'InSpecBlock': False,
                      'WrappedHeader': True, 'NotLocal': False, 'Scala3Body': True, 'AfterDedent': False,
                      'Procedure': True, 'AfterDefault': False}


def test_scala_oracle_import_paths_carry_their_line():
    counts = {'wildcard_statements': 0, 'selector_lists': 0}
    clean = oracles.jvm_strip_noise('import a.B, c.D\nobject O {\n  import e.{F, G => H}\n}\n')
    assert oracles._jvm_import_paths(clean, 'scala', counts) == [
        ('a.B', False, 0), ('c.D', False, 0), ('e.F', False, 2), ('e.G', False, 2)]


def test_scala_declared_oracle_scores_the_lazy_views():
    assert oracles.ORACLES['scala-declared'].lazy_only is oracles.scala_lazy_only_edges
    assert oracles.ORACLES['kotlin-declared'].lazy_only is None  # Kotlin has no function-scope import
