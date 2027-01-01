"""An answer that failed before its options were read says nothing about them (BACK-3573).

``reveal json BAD.json --view schema`` on a file that does not parse also printed "--view has no effect on 'reveal json' --
this subcommand does not use it", which is false. The JSON document already left the note out.
"""
import json

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.cli

OPTIONS = [('--view', 'schema'), ('--sort', 'a', '--limit', '2'), ('--where', 'a=1')]


@pytest.fixture(autouse=True)
def files(tmp_path, monkeypatch):
    (tmp_path / 'bad.json').write_text('{"a": ', encoding='utf-8')
    (tmp_path / 'good.json').write_text('[{"a": 1}]', encoding='utf-8')
    monkeypatch.chdir(tmp_path)


@pytest.mark.parametrize('form', [(), ('--format', 'json')], ids=['text', 'json'])
@pytest.mark.parametrize('target', [('json', 'bad.json'), ('json://bad.json',)], ids=['noun', 'uri'])
@pytest.mark.parametrize('options', OPTIONS, ids=lambda options: options[0])
def test_a_file_that_does_not_parse_is_the_only_thing_said(target, options, form):
    result = run(*target, *options, *form)
    assert (result.returncode, 'is not valid JSON' in result.stderr) == (3, True)
    assert 'has no effect' not in result.stderr
    if form:
        assert json.loads(result.stdout)['meta']['warnings'] == []


def test_control_an_option_an_answer_did_not_read_is_still_named():
    (result, document) = (run('json', 'good.json/0/a', '--limit', '2', *form) for form in ((), ('--format', 'json')))
    assert (result.returncode, 'has no effect' in result.stdout + result.stderr) == (0, True)
    assert 'has no effect' in json.loads(document.stdout)['meta']['warnings'][0]['message']
