"""A TypeScript type-only import is an edge in every count but closes no cycle, and each rule says so
(BACK-3095, BACK-3097): the compiler drops it, as Python never runs a TYPE_CHECKING import."""
import json

import pytest

from conftest import _run_reveal_direct as run

CLAUSE = 'TypeScript type-only imports included'
CYCLE_CLAUSE = 'TypeScript type-only imports excluded'
# b.ts closes each cycle; a.ts reaches back through one type-only spelling.
TYPE_ONLY = {
    'import-type': 'import type { B } from "./b";\nexport type A = B;\n',
    'inline-type': 'import { type B } from "./b";\nexport type A = B;\n',
    'export-type': 'export type { B } from "./b";\nexport type A = number;\n',
    'import-call-type': 'export type A = import("./b").B;\n',
    'import-type-namespace': 'import type * as n from "./b";\nexport type A = n.B;\n',
    'export-type-star': 'export type * from "./b";\nexport type A = number;\n',
    'inline-type-all': 'import { type B, type B as C } from "./b";\nexport type A = B | C;\n',
}
# Each loads b.ts: a value beside the type, a name spelled `type`, or a second runtime import.
RUNTIME = {
    'mixed-names': 'import { type B, b } from "./b";\nexport type A = B; b;\n',
    'default-and-type': 'import d, { type B } from "./b";\nexport type A = B; d;\n',
    'default-named-type': 'import type from "./b";\nexport type A = number; type;\n',
    'name-spelled-type': 'import { type as t } from "./b";\nexport type A = number; t;\n',
    'empty-braces': 'import {} from "./b";\nexport type A = number;\n',
    'side-effect': 'import "./b";\nexport type A = number;\n',
    'type-then-value': 'import type { B } from "./b";\nimport { b } from "./b";\nexport type A = B; b;\n',
    'value-then-type': 'import { b } from "./b";\nimport type { B } from "./b";\nexport type A = B; b;\n',
    're-export': 'export { b } from "./b";\nexport type A = number;\n',
}
RUNTIME_BACK = 'import "./a";\nexport const b = 1;\nexport type B = number;\nexport default b;\n'


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setenv('REVEAL_DISK_CACHE', '0')


def _project(tmp_path, files):
    root = tmp_path / 'p'
    root.mkdir()
    for name, text in files.items():
        (root / name).write_text(text, encoding='utf-8')
    return root.resolve()  # macOS tmp is /private/var


def _json(*args):
    out = run(*args, '--format', 'json')
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _overview_rules(root):
    rules = _json('overview', root)['map']['rules']
    return [rules['edge_rule']['text'], *(s['text'] for s in rules['edge_rule_sections'].values())]


@pytest.mark.parametrize('lazy', ['exclude', 'include'])
@pytest.mark.parametrize('spelling', sorted(TYPE_ONLY))
def test_a_type_only_import_closes_no_cycle(tmp_path, spelling, lazy):
    root = _project(tmp_path, {'a.ts': TYPE_ONLY[spelling], 'b.ts': RUNTIME_BACK})
    answer = _json('imports', root, '--circular', '--lazy', lazy)
    assert answer['count'] == 0
    assert CYCLE_CLAUSE in answer['edge_rule']['text'] and CLAUSE not in answer['edge_rule']['text']


@pytest.mark.parametrize('spelling', sorted(RUNTIME))
def test_an_import_that_loads_the_file_still_closes_one(tmp_path, spelling):
    root = _project(tmp_path, {'a.ts': RUNTIME[spelling], 'b.ts': RUNTIME_BACK})
    assert _json('imports', root, '--circular')['count'] == 1


@pytest.mark.parametrize('spelling', sorted(TYPE_ONLY))
def test_a_type_only_importer_is_still_an_importer(tmp_path, spelling):
    root = _project(tmp_path, {'a.ts': TYPE_ONLY[spelling], 'b.ts': 'export type B = number;\n'})
    answer = _json('imports', root, '--importers', 'b.ts')
    assert answer['count'] == 1
    assert CLAUSE in answer['edge_rule']['text']


def test_check_reports_no_cycle_through_types(tmp_path):
    root = _project(tmp_path, {'package.json': '{}', 'a.ts': TYPE_ONLY['import-type'], 'b.ts': RUNTIME_BACK})
    assert _json('check', root, '--select', 'I002')['summary']['total_issues'] == 0


def test_overview_states_each_count(tmp_path):
    root = _project(tmp_path, {'a.ts': TYPE_ONLY['import-type'], 'b.ts': 'export type B = number;\n'})
    rules = _overview_rules(root)
    assert all((CLAUSE in rule) != (CYCLE_CLAUSE in rule) for rule in rules)
    assert sum(CYCLE_CLAUSE in rule for rule in rules) == 1


@pytest.mark.parametrize('files', [
    {'a.js': 'import { b } from "./b";\n', 'b.js': 'export const b = 1;\n'},
    {'a.py': 'import b\n', 'b.py': 'X = 1\n'},
], ids=['javascript', 'python'])
def test_scans_without_typescript_do_not_mention_it(tmp_path, files):
    root = _project(tmp_path, files)
    rules = [_json('imports', root, '--circular')['edge_rule']['text'], *_overview_rules(root)]
    assert not any('TypeScript' in rule for rule in rules)
