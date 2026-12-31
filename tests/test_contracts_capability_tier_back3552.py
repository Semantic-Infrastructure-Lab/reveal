"""BACK-3552: ``meta.capability_tier.by_language`` of ``contracts`` names every language the answer has contracts of.

It named the folder's most common language alone: ``{python: measured}`` for Python and TypeScript, where ``surface``,
``calls`` and ``imports`` name both.
"""

import json

import pytest

from conftest import _run_reveal_direct
from test_contracts_one_shape_back3496 import SAMPLES

LUA = 'local function f()\n    return 1\nend\n'


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def write(*languages, lua=0):
        for language in languages:
            name, text = SAMPLES[language]
            (tmp_path / name).write_text(text, encoding='utf-8')
        for number in range(lua):
            (tmp_path / f'z{number}.lua').write_text(LUA, encoding='utf-8')
    return write


def _answer(noun='contracts'):
    result = _run_reveal_direct(noun, '.', '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _tier(noun='contracts'):
    return _answer(noun)['meta']['capability_tier']


def test_two_languages_are_both_named(folder):
    folder('python', 'typescript')
    expected = {'python': 'measured', 'typescript': 'measured'}
    assert _tier() == {'capability': 'contracts', 'tier': 'measured', 'by_language': expected}
    assert _tier('surface')['by_language'] == expected


def test_every_language_contracts_reads_is_named_by_its_own_word(folder):
    languages = [name for name in SAMPLES if name != 'javascript']  # beside TypeScript it counts as TypeScript
    folder(*languages)
    answer = _answer()
    assert sorted(answer['languages']) == sorted(languages)
    assert answer['meta']['capability_tier']['by_language'] == dict.fromkeys(languages, 'measured')


def test_a_folder_mostly_in_a_language_it_cannot_read_names_both_and_claims_no_more(folder):
    """The Python rows are measured; the folder is not, and the tier is the weakest one in it."""
    folder('python', lua=2)
    assert _tier() == {'capability': 'contracts', 'tier': 'structure-only',
                       'by_language': {'lua': 'structure-only', 'python': 'measured'}}


@pytest.mark.parametrize('languages, lua, by_language', [
    (('python',), 0, {'python': 'measured'}),
    (('javascript',), 0, {'javascript': 'measured'}),
    ((), 1, {'lua': 'structure-only'}),
])
def test_control_one_language_says_what_it_said(folder, languages, lua, by_language):
    folder(*languages, lua=lua)
    assert _tier() == {'capability': 'contracts', 'tier': next(iter(by_language.values())), 'by_language': by_language}
