"""BACK-2944: ``overview --against --limit 0`` printed the internal no-cap number as its centroid population."""
import json
import subprocess

from conftest import _run_reveal_direct


def _repo(root):
    git = ['git', '-C', str(root), '-c', 'user.email=t@example.com', '-c', 'user.name=t']
    (root / 'pyproject.toml').write_text('', encoding='utf-8')
    (root / 'a.py').write_text('def f(x):\n    return x\n', encoding='utf-8')
    for command in (['init', '-q'], ['add', '-A'], ['commit', '-qm', 'base']):
        subprocess.run(git + command, check=True, capture_output=True, timeout=60)
    (root / 'a.py').write_text('def f(x):\n    if x:\n        return x\n    return 0\n', encoding='utf-8')


def _centroid(root, *flags):
    out = _run_reveal_direct('overview', str(root), '--against', 'HEAD', *flags, '--format', 'json').stdout
    return json.loads(out)['deltas']['complexity_centroid']


def test_an_uncapped_population_is_zero_not_the_internal_sentinel(tmp_path):
    _repo(tmp_path)
    assert _centroid(tmp_path, '--limit', '0')['top_n'] == 0
    assert _centroid(tmp_path, '--limit', '3')['top_n'] == 12
    text = _run_reveal_direct('overview', str(tmp_path), '--against', 'HEAD', '--limit', '0').stdout
    assert 'Complexity centroid (all functions)' in text and '1000000000' not in text
