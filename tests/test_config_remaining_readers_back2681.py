"""BACK-2681: Configuration failures for remaining readers (stats-quality.yaml,
health.targets, profiles, display.breadcrumbs, and keys nothing reads)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from reveal.adapters.stats.queries import QUALITY_DEFAULTS, get_quality_config
from reveal.errors import ConfigLoadError, ConfigValidationError


def _cli(root: Path, *argv: str, cwd: Path | None = None, extra_env: dict[str, str] | None = None):
    env = {k: v for k, v in os.environ.items() if not k.startswith('REVEAL_')}
    env.update(REVEAL_DISK_CACHE='0', XDG_CONFIG_HOME=str(root.parent / 'xdg'))
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, '-m', 'reveal', *argv],
        capture_output=True, text=True, encoding='utf-8', env=env,
        cwd=cwd or root, timeout=180,
    )


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / 'proj'
    root.mkdir()
    (root / 'ok.py').write_text('def ok():\n    return 1\n', encoding='utf-8')
    (root / '.reveal.yaml').write_text('root: true\n', encoding='utf-8')
    (tmp_path / 'xdg').mkdir()
    return root


def test_stats_quality_yaml_syntax_error_exits_3_and_respects_no_config(project: Path):
    quality = project / '.reveal' / 'stats-quality.yaml'
    quality.parent.mkdir(parents=True, exist_ok=True)
    quality.write_text('thresholds: [unclosed\n', encoding='utf-8')
    with pytest.raises(ConfigLoadError, match='stats-quality.yaml'):
        get_quality_config(project)
    res = _cli(project, 'metrics', str(project / 'ok.py'), '--format', 'json')
    assert res.returncode == 3, res.stderr
    res_bypass = _cli(project, 'metrics', str(project / 'ok.py'), '--format', 'json', extra_env={'REVEAL_NO_CONFIG': '1'})
    assert res_bypass.returncode == 0, res_bypass.stderr


@pytest.mark.parametrize('content', [
    'just-a-string\n',
    'thresholds: 5\n',
    'thresholds:\n  function_length: -1\n',
    'thresholds:\n  function_length: "bad"\n',
    'penalties:\n  complexity: 5\n',
    'penalties:\n  complexity:\n    high: true\n',
])
def test_stats_quality_yaml_invalid_shape_exits_2(project: Path, content: str):
    quality = project / '.reveal' / 'stats-quality.yaml'
    quality.parent.mkdir(parents=True, exist_ok=True)
    quality.write_text(content, encoding='utf-8')
    with pytest.raises(ConfigValidationError, match='stats-quality.yaml'):
        get_quality_config(project)
    res = _cli(project, 'metrics', str(project), '--format', 'json')
    assert res.returncode == 2, res.stderr


def test_stats_quality_yaml_allows_zero_threshold(project: Path):
    quality = project / '.reveal' / 'stats-quality.yaml'
    quality.parent.mkdir(parents=True, exist_ok=True)
    quality.write_text('thresholds:\n  function_length: 0\n', encoding='utf-8')
    cfg = get_quality_config(project)
    assert cfg['thresholds']['function_length'] == 0
    assert cfg['penalties'] == QUALITY_DEFAULTS['penalties']


@pytest.mark.cli
@pytest.mark.parametrize('section', ['health:\n  targets: 5\n', 'health: 5\n'])
def test_invalid_health_targets_fails_health_all_with_exit_2(project: Path, section: str):
    (project / '.reveal.yaml').write_text('root: true\n' + section, encoding='utf-8')
    res = _cli(project, 'health', '--all', '--format', 'json', cwd=project)
    assert res.returncode == 2, res.stderr
    assert 'health' in (res.stderr + res.stdout)


@pytest.mark.cli
def test_invalid_profiles_fails_check_profile_with_exit_2(project: Path):
    (project / '.reveal.yaml').write_text('root: true\nprofiles: 5\n', encoding='utf-8')
    res = _cli(project, 'check', str(project / 'ok.py'), '--profile', 'strict', cwd=project)
    assert res.returncode == 2, res.stderr
    assert 'profiles' in (res.stderr + res.stdout)


@pytest.mark.cli
def test_invalid_display_breadcrumbs_fails_file_read_with_exit_2(project: Path):
    (project / '.reveal.yaml').write_text('root: true\ndisplay:\n  breadcrumbs: "not-a-bool"\n', encoding='utf-8')
    res = _cli(project, str(project / 'ok.py'), cwd=project)
    assert res.returncode == 2, res.stderr
    assert 'display.breadcrumbs' in (res.stderr + res.stdout)


@pytest.mark.cli
def test_a_key_nothing_reads_warns_whatever_its_type_and_never_says_default_used(project: Path):
    (project / '.reveal.yaml').write_text('root: true\ncache: "bad"\n', encoding='utf-8')
    res = _cli(project, 'ast', str(project / 'ok.py'), '--format', 'json', cwd=project)
    assert res.returncode == 0, res.stderr
    warnings = [w for w in json.loads(res.stdout)['meta']['warnings'] if w.get('type') == 'config_warning']
    assert len(warnings) == 1
    assert 'cache: not a setting reveal reads, so it was ignored' in warnings[0]['message']
    assert 'its default used' not in warnings[0]['message']
