"""Shared --tests include|exclude control on calls (BACK-2919)."""
import json
import subprocess
import sys


def _run_calls(*args):
    return subprocess.run(
        [sys.executable, '-m', 'reveal', 'calls', *args],
        capture_output=True, text=True, encoding='utf-8',
    )


def _make_project(tmp_path):
    (tmp_path / 'src').mkdir()
    (tmp_path / 'tests').mkdir()
    (tmp_path / 'src' / 'core.py').write_text(
        'def helper(x):\n    return x + 1\n\n\ndef prod_caller(x):\n    return helper(x)\n',
        encoding='utf-8',
    )
    (tmp_path / 'tests' / 'test_core.py').write_text(
        'from src.core import helper\n\n\ndef test_helper():\n    assert helper(1) == 2\n',
        encoding='utf-8',
    )
    return tmp_path


def test_callers_tests_include_and_exclude(tmp_path):
    proj = _make_project(tmp_path)

    inc = _run_calls(str(proj), '--callers', 'helper', '--format', 'json')
    assert inc.returncode == 0, inc.stderr
    inc_doc = json.loads(inc.stdout)
    assert inc_doc['total_callers'] == 2
    assert inc_doc['walk_rule']['tests'] == 'include'

    exc = _run_calls(str(proj), '--callers', 'helper', '--tests', 'exclude', '--format', 'json')
    assert exc.returncode == 0, exc.stderr
    exc_doc = json.loads(exc.stdout)
    assert exc_doc['total_callers'] == 1
    assert exc_doc['walk_rule']['tests'] == 'exclude'
    assert 'Test files excluded' in exc_doc['walk_rule']['text']
    callers = [c['caller'] for lvl in exc_doc['levels'] for c in lvl['callers']]
    assert callers == ['prod_caller']


def test_callers_all_in_tests_does_not_claim_missing(tmp_path):
    (tmp_path / 'src').mkdir()
    (tmp_path / 'tests').mkdir()
    (tmp_path / 'src' / 'only_tested.py').write_text('def tested_only():\n    return 1\n', encoding='utf-8')
    (tmp_path / 'tests' / 'test_only.py').write_text(
        'from src.only_tested import tested_only\n\n\ndef test_it():\n    tested_only()\n',
        encoding='utf-8',
    )
    res = _run_calls(str(tmp_path), '--callers', 'tested_only', '--tests', 'exclude', '--format', 'json')
    assert res.returncode == 0, res.stderr
    doc = json.loads(res.stdout)
    assert doc['total_callers'] == 0
    assert doc['levels'] == []


def test_callers_honors_test_layout_additional_paths(tmp_path):
    (tmp_path / 'src').mkdir()
    (tmp_path / 'qa').mkdir()
    (tmp_path / '.reveal.yaml').write_text('test_layout:\n  additional_paths:\n    - qa/\n', encoding='utf-8')
    (tmp_path / 'src' / 'core.py').write_text(
        'def target():\n    return 1\n\n\ndef prod():\n    return target()\n',
        encoding='utf-8',
    )
    (tmp_path / 'qa' / 'smoke.py').write_text(
        'from src.core import target\n\n\ndef smoke_check():\n    return target()\n',
        encoding='utf-8',
    )
    res = _run_calls(str(tmp_path), '--callers', 'target', '--tests', 'exclude', '--format', 'json')
    assert res.returncode == 0, res.stderr
    doc = json.loads(res.stdout)
    callers = [c['caller'] for lvl in doc['levels'] for c in lvl['callers']]
    assert callers == ['prod']


def test_callees_tests_exclude_filters_test_definitions(tmp_path):
    (tmp_path / 'src').mkdir()
    (tmp_path / 'tests').mkdir()
    (tmp_path / 'src' / 'core.py').write_text(
        'def work():\n    return 1\n\n\ndef run():\n    return work()\n',
        encoding='utf-8',
    )
    (tmp_path / 'tests' / 'test_core.py').write_text(
        'def run():\n    return 2\n',
        encoding='utf-8',
    )
    res = _run_calls(str(tmp_path), '--callees', 'run', '--tests', 'exclude', '--format', 'json')
    assert res.returncode == 0, res.stderr
    doc = json.loads(res.stdout)
    assert doc['walk_rule']['tests'] == 'exclude'
    assert len(doc['matches']) == 1
    assert doc['matches'][0]['file'].endswith('src/core.py')


def test_calls_tests_rejects_invalid_choice(tmp_path):
    proj = _make_project(tmp_path)
    bad = _run_calls(str(proj), '--callers', 'helper', '--tests', 'off', '--format', 'json')
    assert bad.returncode == 2
    assert 'include' in bad.stderr and 'exclude' in bad.stderr
