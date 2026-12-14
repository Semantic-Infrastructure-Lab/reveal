"""BACK-1776: one file's provenance tag is spelled the same in every answer that carries it.

`metrics --view provenance` (and its summary keys) spelled first party `first_party`, while
`ast`, `pack` and `metrics --view hotspots` spelled it `null`: two JSON spellings of one fact,
and null reads as "not classified". Every answer now says `first_party`.
"""
import json

from conftest import _run_reveal_direct


def _json(*args):
    result = _run_reveal_direct(*args, '--format', 'json')
    assert result.returncode in (0, 1), result.stderr
    return json.loads(result.stdout)


def _tree(tmp_path):
    body = 'def f(x):\n' + ''.join(f'    if x > {i}:\n        x -= {i}\n' for i in range(12)) + '    return x\n'
    (tmp_path / 'app.py').write_text(body, encoding='utf-8')
    (tmp_path / 'tests').mkdir()
    (tmp_path / 'tests' / 'test_app.py').write_text(body.replace('def f', 'def test_f'), encoding='utf-8')
    return tmp_path


def test_every_answer_spells_first_party_the_same(tmp_path):
    root = _tree(tmp_path)
    view = {r['file']: r['provenance'] for r in _json('metrics', root, '--view', 'provenance')['files']}
    assert view == {'app.py': 'first_party', 'tests/test_app.py': 'test'}

    ast_rows = _json('ast', root, '--kind', 'function')['results']
    assert {r['name']: r['provenance'] for r in ast_rows} == {'f': 'first_party', 'test_f': 'test'}

    hotspots = _json('metrics', root, '--view', 'hotspots', '--limit', '0')['hotspots']
    assert {h['file'].replace('\\', '/').split('/')[-1]: h['provenance'] for h in hotspots} == {
        'app.py': 'first_party', 'test_app.py': 'test'}

    packed = _json('pack', root, '--budget', '5000')['files']
    assert {str(f.get('file') or f.get('path')).replace('\\', '/').split('/')[-1]: f['provenance']
            for f in packed} == {'app.py': 'first_party', 'test_app.py': 'test'}


def test_hotspot_text_tags_only_noise(tmp_path):
    """Text output appends a tag for test/vendor/minified files only, never `[first_party]`."""
    out = _run_reveal_direct('metrics', _tree(tmp_path), '--view', 'hotspots', '--limit', '0').stdout
    assert '[test]' in out
    assert '[first_party]' not in out
