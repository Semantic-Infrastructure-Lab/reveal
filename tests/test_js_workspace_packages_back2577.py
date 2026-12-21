"""BACK-2577: a workspace package named by package.json, with no ``exports`` map, resolves as Node resolves it.

``import { x } from '@acme/lib/utils/x'`` in an npm or pnpm workspace is a file of the member package. reveal read
only packages with an ``exports`` map, so every such import was an unresolved miss: 48% of the edges between
Documenso's packages.
"""

import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct
from test_recall_gate import _build, _repo, compiler_oracle, gate  # noqa: F401 -- compiler_oracle is a fixture

pytestmark = pytest.mark.component

FILES = {
    'package.json': '{"name": "root", "private": true, "workspaces": ["packages/*"]}',
    'packages/lib/package.json': '{"name": "@acme/lib", "main": "./main.ts"}',
    'packages/lib/main.ts': 'export const m = 1;\n',
    'packages/lib/utils/x.ts': 'export const x = 1;\n',
    'packages/lib/ui/index.tsx': 'export const u = 1;\n',
    'packages/built/package.json': '{"name": "built", "main": "./dist/index.js", "types": "./src/index.ts"}',
    'packages/built/src/index.ts': 'export const b = 1;\n',
    'packages/bare/package.json': '{"name": "bare"}',
    'packages/bare/index.ts': 'export const i = 1;\n',
    'packages/sealed/package.json': '{"name": "sealed", "exports": {".": "./src/index.ts"}}',
    'packages/sealed/src/index.ts': 'export const s = 1;\n',
    'packages/sealed/inner.ts': 'export const n = 1;\n',
    'packages/app/package.json': '{"name": "app"}',
    'packages/app/use.ts': (
        "import { m } from '@acme/lib';\nimport { x } from '@acme/lib/utils/x';\nimport { u } from '@acme/lib/ui';\n"
        "import { b } from 'built';\nimport { i } from 'bare';\nimport { s } from 'sealed';\n"
        "import { n } from 'sealed/inner';\nimport { z } from 'zod';\nimport { g } from '@acme/lib/gone';\n"),
}
REACHED = ['packages/bare/index.ts', 'packages/built/src/index.ts', 'packages/lib/main.ts',
           'packages/lib/ui/index.tsx', 'packages/lib/utils/x.ts', 'packages/sealed/src/index.ts']
ORACLE = {'oracle': 'typescript-compiler', 'importer_dirs': ['packages'], 'typescript_version': '5.9.3',
          'exclude_importer_suffixes': ['.d.ts', '.d.mts', '.d.cts'], 'node_version': '22.14.0',
          'compiler_options': {'module': 'ESNext', 'moduleResolution': 'Bundler', 'jsx': 'preserve'},
          'workspace_links': ['packages/*']}


@pytest.mark.parametrize('declared', ['npm', 'pnpm'])
def test_members_without_an_exports_map_are_reached_by_name(tmp_path, declared):
    files = dict(FILES)
    if declared == 'pnpm':
        files.update({'package.json': '{"name": "root"}', 'pnpm-workspace.yaml': "packages:\n  - 'packages/*'\n"})
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding='utf-8')
    out = _run_reveal_direct('imports', str(tmp_path), '--sort=-fan-in', '--format', 'json')
    assert out.returncode == 0, out.stderr
    reached = {Path(row['file']).as_posix() for row in json.loads(out.stdout)['entries'] if row['fan_in']}
    assert sorted(path[path.index('packages/'):] for path in reached) == REACHED, \
        'sealed/inner is not exported, zod is not here and gone does not exist'


def test_the_compiler_agrees_once_it_sees_the_workspace_links(tmp_path, compiler_oracle):  # noqa: F811
    root, entry = _repo(tmp_path, FILES, ORACLE)
    edges, coverage = _build(root, entry)
    assert sorted(edges) == REACHED
    assert coverage['unresolved_directives'] == 3
    measured = gate.measure(entry, root)
    assert (measured['recall'], measured['precision']) == (1, 1)


def test_the_links_are_what_resolves_them(tmp_path, compiler_oracle):  # noqa: F811
    """Control: without `workspace_links` the compiler finds none, as in a checkout with nothing installed."""
    root, entry = _repo(tmp_path, FILES, {key: value for key, value in ORACLE.items() if key != 'workspace_links'})
    assert _build(root, entry)[0] == {}
