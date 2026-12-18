"""BACK-2748: overview's and metrics' legacy ``top`` is refused at error stage on every transport before analysis, so the
hand-written top-vs-limit conflict checks it once needed are gone: a request giving both answers the retirement, never a
conflict message, and no recorded hand-written exception remains (CUT_READINESS: zero recorded exceptions at the cut)."""

import os
import subprocess
import sys

import pytest

import reveal.api as api
from reveal.errors import RequestValidationError

_OVERVIEW_REPLACEMENT = 'use --limit N, which caps each map section; 0 is uncapped'
_METRICS_REPLACEMENT = 'use --limit N in --view hotspots; 0 is uncapped'


def _cli(cwd, *argv):
    env = {key: value for key, value in os.environ.items() if not key.startswith('REVEAL_')}
    env.update(REVEAL_DISK_CACHE='0', XDG_CONFIG_HOME=str(cwd / 'xdg'))
    return subprocess.run([sys.executable, '-m', 'reveal', *argv], capture_output=True, text=True,
                          encoding='utf-8', env=env, cwd=cwd, timeout=180)


@pytest.fixture
def project(tmp_path):
    root = tmp_path / 'proj'
    root.mkdir()
    (root / 'a.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    return root


@pytest.mark.cli
@pytest.mark.parametrize('argv, replacement', [
    (('overview', '{root}', '--top', '3', '--limit', '2'), _OVERVIEW_REPLACEMENT),
    (('overview://{root}?top=3&limit=2',), _OVERVIEW_REPLACEMENT),
    (('metrics', '{root}', '--view', 'hotspots', '--top', '3', '--limit', '2'), _METRICS_REPLACEMENT),
    (('metrics://{root}?view=hotspots&top=3&limit=2',), _METRICS_REPLACEMENT),
])
def test_top_with_limit_answers_the_retirement_on_the_cli(tmp_path, project, argv, replacement):
    result = _cli(tmp_path, *(word.format(root=project.as_posix()) for word in argv))
    assert result.returncode == 2, result.stderr
    assert replacement in result.stderr
    assert 'conflicts with limit' not in result.stderr


@pytest.mark.expects_refusal
@pytest.mark.parametrize('uri, overrides, replacement', [
    ('overview://{root}', {'top': 3, 'limit': 2}, _OVERVIEW_REPLACEMENT),
    ('overview://{root}?top=3&limit=2', {}, _OVERVIEW_REPLACEMENT),
    ('metrics://{root}?view=hotspots', {'top': 3, 'limit': 2}, _METRICS_REPLACEMENT),
    ('metrics://{root}?view=hotspots&top=3&limit=2', {}, _METRICS_REPLACEMENT),
])
def test_top_with_limit_answers_the_retirement_on_the_python_api(project, uri, overrides, replacement):
    with pytest.raises(RequestValidationError) as raised:
        api.query(uri.format(root=project.as_posix()), **overrides)
    assert replacement in str(raised.value)
    assert 'conflicts with limit' not in str(raised.value)


def test_no_hand_written_top_conflict_check_remains():
    from reveal.adapters import overview
    from reveal.adapters.stats import adapter as metrics
    assert not hasattr(overview, '_top_conflict')
    assert not hasattr(metrics, '_top_conflict')
