"""A counting rule over TypeScript files says that type-only imports are counted (BACK-3097)."""
import json

import pytest

from conftest import _run_reveal_direct as run

CLAUSE = 'TypeScript type-only imports included'
# b.ts closes each cycle; a.ts reaches back through one type-only spelling.
TYPE_ONLY = {
    'import-type': 'import type { B } from "./b";\nexport type A = B;\n',
    'inline-type': 'import { type B } from "./b";\nexport type A = B;\n',
    'export-type': 'export type { B } from "./b";\nexport type A = number;\n',
    'import-call-type': 'export type A = import("./b").B;\n',
}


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


@pytest.mark.parametrize('spelling', sorted(TYPE_ONLY))
def test_rule_states_what_the_cycle_counts(tmp_path, spelling):
    root = _project(tmp_path, {'a.ts': TYPE_ONLY[spelling],
                               'b.ts': 'import type { A } from "./a";\nexport type B = A;\n'})
    answer = _json('imports', root, '--circular')
    assert answer['count'] == 1
    assert CLAUSE in answer['edge_rule']['text']


def test_overview_states_it_in_every_rule(tmp_path):
    root = _project(tmp_path, {'a.ts': TYPE_ONLY['import-type'], 'b.ts': 'export type B = number;\n'})
    assert all(CLAUSE in rule for rule in _overview_rules(root))


@pytest.mark.parametrize('files', [
    {'a.js': 'import { b } from "./b";\n', 'b.js': 'export const b = 1;\n'},
    {'a.py': 'import b\n', 'b.py': 'X = 1\n'},
], ids=['javascript', 'python'])
def test_scans_without_typescript_do_not_mention_it(tmp_path, files):
    root = _project(tmp_path, files)
    rules = [_json('imports', root, '--circular')['edge_rule']['text'], *_overview_rules(root)]
    assert not any('TypeScript' in rule for rule in rules)
