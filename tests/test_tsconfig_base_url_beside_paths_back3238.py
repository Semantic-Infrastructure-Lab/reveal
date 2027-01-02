"""tsconfig `baseUrl` beside `paths`: a specifier that matches no `paths` pattern is looked up under `baseUrl` (BACK-3238).

`import { B } from "components/b"` was called an external package once the config had any `paths`, so
`imports --importers src/components/b.ts` answered "No importers found." with no warning. The expected edges are those of
`tsc --traceResolution` 5.9.3 on the same trees: `paths` decides alone when a pattern matches, even when its file is
missing; `baseUrl` decides otherwise; and `paths` with no `baseUrl` gives no second place to look.
"""
import json

import pytest

from conftest import _run_reveal_direct

_LIB = {'@lib/*': ['lib/*']}


def _project(root, configs, files):
    (root / 'package.json').write_text('{"name": "x"}', encoding='utf-8')
    for name, options in configs.items():
        extends = {'extends': options['extends']} if 'extends' in options else {}
        compiler = {key: value for key, value in options.items() if key != 'extends'}
        _write(root / name, json.dumps({**extends, 'compilerOptions': compiler}))
    for name, text in files.items():
        _write(root / name, text)
    return root


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def _rows(root, importer):
    """specifier -> (resolved file, classification) of one importing file."""
    run = _run_reveal_direct('imports', root.as_posix(), '--format', 'json')
    assert run.returncode == 0, run.stdout + run.stderr
    files = json.loads(run.stdout)['files']
    return {row['module']: (row['resolved'], row['classification']) for row in files[importer]}


_BOTH = {'tsconfig.json': {'baseUrl': 'src', 'paths': _LIB}}
_FILES = {
    'src/components/b.ts': 'export const B = 1;\n', 'src/lib/l.ts': 'export const L = 1;\n',
    'src/widgets/index.ts': 'export const W = 1;\n', 'src/@lib/gone.ts': 'export const G = 1;\n',
}
_MAIN = ('import { B } from "components/b";\nimport { L } from "@lib/l";\nimport { W } from "widgets";\n'
         'import { G } from "@lib/gone";\nimport { R } from "react";\nconsole.log(B, L, W, G, R);\n')


@pytest.mark.parametrize('suffix', ['ts', 'tsx', 'js', 'jsx', 'mts'])
def test_a_specifier_no_pattern_matches_is_read_under_base_url(tmp_path, suffix):
    importer = f'src/main.{suffix}'
    rows = _rows(_project(tmp_path, _BOTH, {**_FILES, importer: _MAIN}), importer)
    assert rows['components/b'] == ('src/components/b.ts', 'intra_project')
    assert rows['widgets'] == ('src/widgets/index.ts', 'intra_project')
    assert rows['@lib/l'] == ('src/lib/l.ts', 'intra_project')       # the pattern that matches, as before
    assert rows['@lib/gone'] == (None, 'intra_project')              # it matches too, so src/@lib/gone.ts is not tried
    assert rows['react'] == (None, 'unresolved')


def test_the_importers_and_the_package_list_agree(tmp_path):
    root = _project(tmp_path, _BOTH, {**_FILES, 'src/main.ts': _MAIN})
    target = (root / 'src' / 'components' / 'b.ts').as_posix()
    run = _run_reveal_direct('imports', target, '--importers', '--format', 'json')
    assert json.loads(run.stdout)['count'] == 1, run.stdout
    run = _run_reveal_direct('imports', root.as_posix(), '--external', '--format', 'json')
    assert [row['package'] for row in json.loads(run.stdout)['external_packages']] == ['react']


@pytest.mark.parametrize('configs', [
    {'tsconfig.json': {'extends': './base.json', 'paths': {'@lib/*': ['src/lib/*']}}, 'base.json': {'baseUrl': 'src'}},
    {'tsconfig.json': {'extends': './base.json', 'baseUrl': 'src'}, 'base.json': {'paths': _LIB}},
], ids=['baseUrl inherited', 'paths inherited'])
def test_base_url_and_paths_from_two_configs_of_one_chain(tmp_path, configs):
    root = _project(tmp_path, configs, {**_FILES, 'src/main.ts': _MAIN})
    assert _rows(root, 'src/main.ts')['components/b'] == ('src/components/b.ts', 'intra_project')


def test_paths_without_a_base_url_give_no_second_place(tmp_path):
    """The folder of the config is where its `paths` start from; a bare specifier is not looked up there."""
    root = _project(tmp_path, {'src/tsconfig.json': {'paths': _LIB}}, {**_FILES, 'src/main.ts': _MAIN})
    rows = _rows(root, 'src/main.ts')
    assert rows['components/b'] == (None, 'unresolved')
    assert rows['@lib/l'] == ('src/lib/l.ts', 'intra_project')
