"""``reveal check --rules`` and ``--explain`` note their ``help://`` pages until 1.0, and the page loses nothing the flag
showed (BACK-2874). Rule rows list their file patterns in one order on every run (BACK-2870).
"""
import json

import pytest

from conftest import _run_reveal_direct as run
from reveal.rules import RuleRegistry

pytestmark = pytest.mark.component


@pytest.mark.parametrize('flag,page', [(('--rules',), 'help://rules'), (('--explain', 'B001'), 'help://rules/B001')])
def test_the_flag_answers_with_one_note_naming_its_page(flag, page):
    answer = run('check', *flag)
    assert answer.returncode == 0, answer.stderr
    assert 'B001' in answer.stdout
    assert answer.stderr.count('is deprecated') == 1
    assert 'reveal help://rules' in answer.stderr
    quiet = run(page)
    assert quiet.returncode == 0 and 'deprecated' not in quiet.stderr, quiet.stderr


def test_a_json_answer_carries_the_note():
    answer = run('check', '--rules', '--format', 'json')
    assert answer.returncode == 0, answer.stderr
    warnings = json.loads(answer.stdout)['meta']['warnings']
    assert [w['field'] for w in warnings if w.get('type') == 'retired_spelling'] == ['flag:check.--rules']


def test_explain_prints_what_its_page_prints():
    assert run('check', '--explain', 'B001').stdout == run('help://rules/B001').stdout


def _detail_lines(text):
    return sorted(line.strip() for line in text.splitlines() if line.strip().startswith(('Files:', 'Verified:')))


def test_the_rules_page_shows_the_files_and_verified_lines_the_flag_shows():
    flag, page = run('check', '--rules').stdout, run('help://rules').stdout
    assert any(line.startswith('Verified:') for line in _detail_lines(flag))
    assert _detail_lines(page) == _detail_lines(flag)


def test_check_help_teaches_the_pages_not_the_flags():
    text = run('check', '--help').stdout
    assert 'reveal help://rules' in text
    assert '--rules' not in text.replace('--profile-rules', '') and '--explain' not in text


def test_every_rule_lists_its_file_patterns_in_one_order():
    rows = {r['code']: r['file_patterns'] for r in RuleRegistry.list_rules(include_internal=True)}
    for code in ('I001', 'I005'):  # built from a set of extractor extensions
        assert list(rows[code]) == sorted(rows[code]), code
