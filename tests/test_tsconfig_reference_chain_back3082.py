"""BACK-3082: a tsconfig reached through `references` reads its extends chain as the leaf config does."""
import json

import pytest

from reveal.analyzers.imports.javascript import _get_tsconfig_aliases, _reset_manifest_caches


def write(root, **configs):
    for name, data in configs.items():
        path = root / 'web' / f'{name}.json' if name != 'tsconfig' else root / 'tsconfig.json'
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(data), encoding='utf-8')
    return root / 'tsconfig.json'


PATHS = {'@lib/*': ['lib/*']}
ROOT = {'files': [], 'references': [{'path': './web/app.json'}]}


@pytest.mark.parametrize('app,base', [
    ({'paths': PATHS}, {'baseUrl': './src'}),
    ({'baseUrl': './src'}, {'paths': PATHS}),
    ({'baseUrl': './src', 'paths': PATHS}, {}),
])
def test_base_url_and_paths_come_from_anywhere_in_the_reference_chain(tmp_path, app, base):
    leaf = write(tmp_path, tsconfig=ROOT, app={'extends': './base.json', 'compilerOptions': app},
                 base={'compilerOptions': base})
    expected = ((tmp_path / 'web' / 'src').resolve(), PATHS)
    assert _get_tsconfig_aliases(leaf)[:2] == expected
    assert _get_tsconfig_aliases(tmp_path / 'web' / 'app.json')[:2] == expected  # the direct route agrees


def test_paths_without_any_base_url_resolve_from_the_declaring_config(tmp_path):
    leaf = write(tmp_path, tsconfig=ROOT, app={'compilerOptions': {'paths': PATHS}})
    assert _get_tsconfig_aliases(leaf)[:2] == ((tmp_path / 'web').resolve(), PATHS)


def test_a_reference_without_paths_is_passed_over(tmp_path):
    root = {'references': [{'path': './web/none.json'}, {'path': './web/app.json'}]}
    leaf = write(tmp_path, tsconfig=root, none={'compilerOptions': {'baseUrl': './other'}},
                 app={'compilerOptions': {'paths': PATHS}})
    assert _get_tsconfig_aliases(leaf)[:2] == ((tmp_path / 'web').resolve(), PATHS)


def test_referenced_paths_resolve_from_their_own_base_url_not_the_root_one(tmp_path):
    """BACK-3091: `paths` belong to the config that declares them."""
    (tmp_path / 'web').mkdir()
    (tmp_path / 'tsconfig.json').write_text(
        '{"compilerOptions":{"baseUrl":"."},"files":[],"references":[{"path":"./web/app.json"}]}',
        encoding='utf-8')
    for base, expected in (('"baseUrl":"./src",', tmp_path / 'web' / 'src'), ('', tmp_path / 'web')):
        leaf = tmp_path / 'web' / 'app.json'
        leaf.write_text('{"compilerOptions":{%s"paths":{"@lib/*":["lib/*"]}}}' % base, encoding='utf-8')
        _reset_manifest_caches()
        assert _get_tsconfig_aliases(tmp_path / 'tsconfig.json')[0] == expected.resolve()
