"""Registry-wide, oracle-free import invariants (BACK-1096)."""
import pytest

from reveal.adapters.imports import ImportsAdapter
from reveal.analyzers.imports.base import _EXTRACTOR_REGISTRY, get_extractor
from reveal.registry import get_analyzer
from reveal.analyzers.imports.extraction import extract_one_file
from reveal.rules.imports.I002 import I002, _graph_cache

pytestmark = [pytest.mark.component, pytest.mark.disk_cache]

# At least one real syntax fixture for every registered extractor class, plus TS.
CASES = {
    '.py': ('import os\n', 'def broken(\n', '# comment\n'),
    '.js': ("import fs from 'fs';\n", 'function broken(\n', '// comment\n'),
    '.ts': ("import fs from 'fs';\n", 'function broken(\n', '// comment\n'),
    '.go': ('package demo\nimport "fmt"\n', 'func broken( { {{{\n', '// comment\n'),
    '.rs': ('use std::fmt;\n', 'fn broken(\n', '// comment\n'),
    '.zig': ('const std = @import("std");\n', 'pub fn broken(\n', '// comment\n'),
    '.c': ('#include "util.h"\n', 'int broken(\n', '// comment\n'),
    '.cpp': ('#include "util.h"\n', 'int broken(\n', '// comment\n'),
    '.java': ('import java.util.List;\n', 'class Broken { int x = + ; @@\n', '// comment\n'),
    '.cs': ('using System;\n', 'class Broken {\n', '// comment\n'),
    '.php': ("<?php\nrequire 'util.php';\n", 'function broken(\n', '// comment\n'),
    '.rb': ("require 'json'\n", 'def broken(\n', '# comment\n'),
    '.swift': ('import Foundation\n', 'func broken(\n', '// comment\n'),
    '.kt': ('import java.util.List\n', 'fun broken(\n', '// comment\n'),
    '.scala': ('import scala.util.Try\n', 'def broken(\n', '// comment\n'),
    '.dart': ("import 'dart:io';\n", 'void broken(\n', '// comment\n'),
    '.gd': ('extends "util.gd"\n', 'func broken(\n', '# comment\n'),
    '.lua': ('local util = require("util")\n', 'function broken(\n', '-- comment\n'),
}


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv('REVEAL_CACHE_DIR', str(tmp_path / 'cache'))
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '1')
    _graph_cache.clear()
    yield
    _graph_cache.clear()


def claims(imports):
    return [(s.line_number, s.module_name, s.imported_names, s.import_type) for s in imports]


def test_every_registered_extractor_has_an_invariant_fixture():
    covered = {_EXTRACTOR_REGISTRY[ext] for ext in CASES}
    assert covered == set(_EXTRACTOR_REGISTRY.values())


@pytest.mark.parametrize('suffix', CASES)
def test_imports_survive_unrelated_error_copy_and_comment(tmp_path, suffix):
    clean, broken, comment = CASES[suffix]
    prefix = tmp_path / ('clean' + suffix)
    prefix.write_text(clean, encoding='utf-8')
    extractor = get_extractor(prefix)
    imports = extractor.extract_imports(prefix)
    assert imports and not extractor.parse_failed, 'positive control must contain valid imports'
    expected = claims(imports)
    for name, source, partial in (('copy', clean, False), ('comment', clean + comment, False),
                                  ('partial', clean + broken, True)):
        path = tmp_path / (name + suffix)
        path.write_text(source, encoding='utf-8')
        extractor = get_extractor(path)
        recovered = extractor.extract_imports(path)
        assert claims(recovered) == expected, 'unrelated syntax must not erase recovered imports'
        assert extractor.parse_failed is partial
        # Citation integrity: every claimed module occurs on its claimed source line.
        lines = source.splitlines()
        for statement in recovered:
            assert statement.file_path == path
            assert statement.module_name in lines[statement.line_number - 1]
        analyzer = get_analyzer(str(path))(str(path))
        assert analyzer.tree and analyzer.has_parse_errors() is partial
        # The pool worker's unit, which imports:// and I002 both build through (BACK-2156).
        _fp, worker_imports, _symbols, _structure, extraction, _failure, _entry = extract_one_file(str(path), None)
        assert claims(worker_imports) == expected and extraction.parse_failed is partial
        assert extraction.read_error is None and extraction.transient_error is None
        adapter = ImportsAdapter(resource=str(path))
        adapter._build_graph(path)
        assert claims(adapter.analysis.graph.files[path]) == expected
        assert bool(adapter.analysis.files_failed) is partial


def test_renaming_python_package_preserves_cycle_count(tmp_path):
    counts = []
    for name in ('alpha', 'renamed'):
        root = tmp_path / name
        root.mkdir()
        (root / 'pyproject.toml').write_text('[project]\nname="probe"\n', encoding='utf-8')
        (root / 'a.py').write_text('import b\n', encoding='utf-8')
        (root / 'b.py').write_text('import a\n', encoding='utf-8')
        adapter = ImportsAdapter(resource=str(root))
        adapter._build_graph(root)
        rule_graph = I002()._build_import_graph(root)
        adapter_count = len(adapter.analysis.graph.find_cycle_groups())
        assert adapter_count == len(rule_graph.find_cycle_groups()) == 1
        counts.append(adapter_count)
    assert counts == [1, 1]


@pytest.mark.parametrize('suffix,body,used', [
    ('.py', 'print(os.getcwd())\n', 'os'),
    ('.js', "fs.readFile('x');\n", 'fs'),
    ('.go', 'func keep() { fmt.Println("x") }\n', 'fmt'),
    ('.rs', 'fn keep() { fmt::Error; }\n', 'fmt'),
])
def test_partial_parse_preserves_symbols_where_supported(tmp_path, suffix, body, used):
    clean, broken, _ = CASES[suffix]
    clean_path = tmp_path / ('symbols' + suffix)
    clean_path.write_text(clean + body, encoding='utf-8')
    extractor = get_extractor(clean_path)
    before = extractor.extract_symbols(clean_path)
    assert used in before and not extractor.parse_failed
    partial_path = tmp_path / ('partial_symbols' + suffix)
    partial_path.write_text(clean + body + broken, encoding='utf-8')
    extractor = get_extractor(partial_path)
    after = extractor.extract_symbols(partial_path)
    assert before <= after and extractor.parse_failed


MIDDLE_DAMAGE = {
    '.py': ('import os\ndef before(): return os.getcwd()\n', '@@@\n',
            'import json\ndef after(): return json.loads("{}")\n', {'os', 'json'}),
    '.js': ('import alpha from "alpha";\nfunction before(){ alpha(); }\n', 'const broken = ;\n',
            'import beta from "beta";\nfunction after(){ beta(); }\n', {'alpha', 'beta'}),
    '.ts': ('import alpha from "alpha";\nfunction before(){ alpha(); }\n', 'const broken = ;\n',
            'import beta from "beta";\nfunction after(){ beta(); }\n', {'alpha', 'beta'}),
    '.c': ('#include "alpha.h"\nint before(){ return 1; }\n', '@@@\n',
           '#include "beta.h"\nint after(){ return 2; }\n', {'alpha.h', 'beta.h'}),
}


def _assert_middle_damage_claims(path, expected):
    analyzer = get_analyzer(str(path))(str(path))
    structure = analyzer.get_structure()
    assert analyzer.has_parse_errors(), 'damaged source must not be classified clean'
    assert {'before', 'after'} <= {row['name'] for row in structure['functions']}
    extractor = get_extractor(path)
    assert {row.module_name for row in extractor.extract_imports(path)} == expected
    assert extractor.parse_failed


@pytest.mark.parametrize('suffix', MIDDLE_DAMAGE)
def test_middle_damage_retains_known_claims_and_discloses_at_result_boundary(tmp_path, suffix):
    import json
    from conftest import _run_reveal_direct
    before, broken, after, expected = MIDDLE_DAMAGE[suffix]
    path = tmp_path / ('middle' + suffix)
    path.write_text(before + after, encoding='utf-8')
    clean = get_extractor(path)
    assert {row.module_name for row in clean.extract_imports(path)} == expected and not clean.parse_failed
    path.write_text(before + broken + after, encoding='utf-8')
    _assert_middle_damage_claims(path, expected)
    result = ImportsAdapter(str(path)).get_structure()
    assert result['metadata']['files_failed_count'] == 1
    assert result['metadata']['extraction_diagnostics'][path.name]['parse']['status'] == 'partial'
    for fmt in ('json', 'text'):
        output = _run_reveal_direct('imports', str(path), '--format', fmt)
        if fmt == 'json':
            answer = json.loads(output.stdout)
            assert answer['metadata']['files_failed_count'] == 1
            assert {row['module'] for rows in answer['files'].values() for row in rows} == expected
        else:
            assert '1 file(s) parsed with errors' in output.stdout + output.stderr
            assert 'imports may be incomplete' in output.stdout + output.stderr


def test_middle_damage_guard_rejects_a_deliberately_lost_import(tmp_path, monkeypatch):
    path = tmp_path / 'broken.py'
    before, damage, after, expected = MIDDLE_DAMAGE['.py']
    path.write_text(before + damage + after, encoding='utf-8')
    extractor_class = type(get_extractor(path))
    original = extractor_class.extract_imports
    monkeypatch.setattr(extractor_class, 'extract_imports', lambda self, fp: original(self, fp)[:1])
    with pytest.raises(AssertionError):
        _assert_middle_damage_claims(path, expected)
