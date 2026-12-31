"""``reveal check --stdin`` that refused a line and also lost part of the check says both in ``meta.errors`` (BACK-3558): the
refusals replaced what was there."""

import json

import pytest

from conftest import _run_reveal_in

CODE = '"""Doc."""\n\nVALUE = 1\n'


def _errors(root, *lines):
    (root / 'a.py').write_text(CODE, encoding='utf-8')
    result = _run_reveal_in(root, 'check', '--stdin', '--format', 'json', stdin=''.join(f'{line}\n' for line in lines))
    return result.returncode, [(error['code'], error.get('type')) for error in json.loads(result.stdout)['meta']['errors']]


@pytest.fixture
def crashing_rule(monkeypatch):
    from reveal.rules import RuleRegistry
    RuleRegistry.discover()
    rule = next(rule for rule in RuleRegistry._rules if rule.code == 'B001')

    def crash(self, *args, **kwargs):
        raise RuntimeError('INJECTED FAULT')
    monkeypatch.setattr(rule, 'check', crash)


def test_a_refused_line_does_not_hide_what_the_check_lost(tmp_path, crashing_rule):
    assert _errors(tmp_path, 'a.py', 'git://a.py@HEAD') == (
        3, [('analysis', 'check_rules_failed'), ('invalid_request', None)])


def test_each_alone_is_one_error(tmp_path, crashing_rule):
    """The control."""
    assert _errors(tmp_path, 'a.py') == (3, [('analysis', 'check_rules_failed')])
    assert _errors(tmp_path, 'git://a.py@HEAD') == (2, [('invalid_request', None)])
