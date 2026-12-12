"""BACK-2907: pack must not promote test-support or deeply nested app.py/main.py
files as project entry points ahead of real core modules."""

import json
from pathlib import Path

from conftest import _run_reveal_direct
from reveal.adapters.pack import _compute_priority


def _write_sized(path: Path, body: str, min_bytes: int = 2500) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pad = '# ' + ('x' * max(0, min_bytes - len(body))) + '\n'
    path.write_text(body + '\n' + pad, encoding='utf-8')
    return path


def test_contrib_testing_app_does_not_claim_entrypoint_bonus(tmp_path):
    """Celery-shaped layout: contrib/testing/app.py must score 0 and never outrank
    app/base.py (even with --architecture fan-in) or root app.py."""
    testing_app = _write_sized(tmp_path / 'contrib' / 'testing' / 'app.py', 'class TestApp:\n    pass\n')
    core_base = _write_sized(tmp_path / 'app' / 'base.py', 'class Celery:\n    pass\n')
    root_app = _write_sized(tmp_path / 'app.py', 'def main():\n    pass\n')

    testing_score = _compute_priority(testing_app, Path('contrib/testing/app.py'), None)
    base_score = _compute_priority(core_base, Path('app/base.py'), None, fan_in=15)
    root_score = _compute_priority(root_app, Path('app.py'), None)

    assert testing_score == 0.0
    assert base_score > testing_score
    assert root_score == 10.0


def test_tests_dir_app_and_deep_submodule_app_do_not_outrank_high_fan_in_core(tmp_path):
    tests_app = _write_sized(tmp_path / 'tests' / 'app.py', 'def test_app():\n    pass\n')
    deep_app = _write_sized(tmp_path / 'pkg' / 'sub' / 'app.py', 'class SubApp:\n    pass\n')
    core_mod = _write_sized(tmp_path / 'pkg' / 'core' / 'engine.py', 'class Engine:\n    pass\n')

    assert _compute_priority(tests_app, Path('tests/app.py'), None) == 0.0
    assert _compute_priority(deep_app, Path('pkg/sub/app.py'), None) <= 1.0
    assert _compute_priority(core_mod, Path('pkg/core/engine.py'), None, fan_in=5) > _compute_priority(
        deep_app, Path('pkg/sub/app.py'), None
    )


def test_pack_architecture_selects_core_base_over_contrib_testing_app(tmp_path):
    _write_sized(tmp_path / 'contrib' / 'testing' / 'app.py', 'class TestApp:\n    pass\n')
    _write_sized(tmp_path / 'app' / 'base.py', 'class Celery:\n    pass\n')
    for i in range(6):
        (tmp_path / f'worker_{i}.py').write_text('from app.base import Celery\n', encoding='utf-8')

    res = _run_reveal_direct('pack', tmp_path, '--budget', '1200', '--architecture', '--format', 'json')
    assert res.returncode == 0, res.stderr
    result = json.loads(res.stdout)
    selected = [f['relative'] for f in result['files']]
    assert 'app/base.py' in selected
    assert 'contrib/testing/app.py' not in selected
