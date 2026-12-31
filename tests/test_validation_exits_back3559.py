"""A front matter validation exits with the four codes of ``reveal check``: 0 clean, 1 findings, 2 a request that names nothing
to validate, 3 a file that was not validated in full, which outranks findings (BACK-3559; BACK-3554 point 51)."""

import json
import os
import sys

import pytest

from conftest import _run_reveal_in

VALID = '---\ntitle: x\ndate: 2026-01-01\n---\n# x\n'
INVALID = '---\ntitle: x\ndate: nope\n---\n# x\n'
FORMATS = ('json', 'text', 'grep')
LISTED = pytest.mark.parametrize('listed', [False, True], ids=['file', 'list'])
AS_FORMAT = pytest.mark.parametrize('fmt', FORMATS)


@pytest.fixture
def posts(tmp_path):
    (tmp_path / 'good.md').write_text(VALID, encoding='utf-8')
    (tmp_path / 'bad.md').write_text(INVALID, encoding='utf-8')
    (tmp_path / 'code.py').write_text('x = 1\n', encoding='utf-8')
    (tmp_path / 'folder').mkdir()
    return tmp_path


@pytest.fixture
def crashing_rule(monkeypatch):
    from reveal.rules import RuleRegistry
    RuleRegistry.discover()
    rule = next(rule for rule in RuleRegistry._rules if rule.code == 'F003')

    def crash(self, *args, **kwargs):
        raise RuntimeError('INJECTED FAULT')
    monkeypatch.setattr(rule, 'check', crash)


def _validate(root, fmt, *names, listed=True, options=()):
    """The exit of a validation; a JSON answer that has ``summary.exit_code`` says the same one."""
    args, stdin = (['--stdin'], ''.join(f'{name}\n' for name in names)) if listed else ([*names], None)
    result = _run_reveal_in(root, *args, '--validate-schema', 'hugo', *options, '--format', fmt, stdin=stdin)
    if fmt == 'json' and not listed:
        assert json.loads(result.stdout)['summary']['exit_code'] == result.returncode
    return result.returncode


@AS_FORMAT
@LISTED
def test_a_file_a_rule_crashed_on_is_lost_evidence(posts, listed, fmt, crashing_rule):
    assert _validate(posts, fmt, 'good.md', listed=listed) == 3


@AS_FORMAT
@LISTED
def test_lost_evidence_outranks_the_findings_beside_it(posts, listed, fmt, crashing_rule):
    result = _run_reveal_in(posts, 'bad.md', '--validate-schema', 'hugo', '--format', 'grep')
    assert ':F005:' in result.stdout, 'the case has findings as well as a crashed rule'
    assert _validate(posts, fmt, 'bad.md', listed=listed) == 3


@AS_FORMAT
@LISTED
def test_a_file_that_did_not_parse_cleanly_is_lost_evidence(posts, listed, fmt, monkeypatch):
    monkeypatch.setattr('reveal.checks.structure_parse_degraded', lambda structure: True)
    assert _validate(posts, fmt, 'good.md', listed=listed) == 3


@AS_FORMAT
@pytest.mark.parametrize('name', ['gone.md', 'code.py', 'folder'])
def test_a_listed_input_that_was_not_validated_is_lost_evidence(posts, name, fmt):
    assert _validate(posts, fmt, 'good.md', 'bad.md', name) == 3


@pytest.mark.skipif(sys.platform == 'win32' or not hasattr(os, 'geteuid') or os.geteuid() == 0,
                    reason='needs a file its reader may not read')
@AS_FORMAT
def test_a_listed_file_that_cannot_be_read_exits_as_the_named_one_does(posts, fmt):
    (posts / 'good.md').chmod(0)
    try:
        named = _run_reveal_in(posts, 'good.md', '--validate-schema', 'hugo', '--format', fmt).returncode
        listed = _validate(posts, fmt, 'good.md')
    finally:
        (posts / 'good.md').chmod(0o600)
    assert (named, listed) == (3, 3)


@AS_FORMAT
@pytest.mark.parametrize('names, options', [((), ()), (('', ' '), ()), (('good.md',), ('--ext', 'txt'))],
                         ids=['nothing', 'blank lines', 'all filtered out'])
def test_a_list_that_names_no_file_is_an_invalid_request(posts, names, options, fmt):
    assert _validate(posts, fmt, *names, options=options) == 2


@AS_FORMAT
@LISTED
@pytest.mark.parametrize('name, code', [('good.md', 0), ('bad.md', 1)])
def test_a_validation_that_ran_in_full_exits_by_its_findings(posts, listed, name, code, fmt):
    """The control."""
    assert _validate(posts, fmt, name, listed=listed) == code


def test_one_invalid_file_of_a_list_exits_1(posts):
    """The control."""
    assert _validate(posts, 'text', 'good.md', 'bad.md', 'good.md') == 1
