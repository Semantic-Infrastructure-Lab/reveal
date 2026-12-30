"""BACK-3259: ``health`` of an nginx file runs the N rules, so a setting one of them cannot use fails it as it fails ``check``: exit 2
naming the file and key. It was a failed row, exit 3.
"""
import json

import pytest

from reveal.utils.request_cache import reset_request_caches

from conftest import _run_reveal_direct

SITE = 'server {\n    listen 80;\n    server_name a.example;\n    location / {\n        return 200;\n    }\n}\n'


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    for name in ('REVEAL_NO_CONFIG', 'REVEAL_CONFIG'):
        monkeypatch.delenv(name, raising=False)
    root = tmp_path / 'proj'
    root.mkdir()
    (root / 'site.conf').write_text(SITE, encoding='utf-8')
    monkeypatch.chdir(root)
    yield root
    reset_request_caches()


def _run(root, monkeypatch, rules, *argv, stdin='site.conf\n'):
    import io
    (root / '.reveal.yaml').write_text(json.dumps({'root': True, 'rules': rules, 'health': {'targets': ['site.conf']}}), encoding='utf-8')
    reset_request_caches()
    monkeypatch.setattr('sys.stdin', io.StringIO(stdin))
    run = _run_reveal_direct(*argv)
    assert 'Traceback' not in run.stderr, run.stderr[-900:]
    return run


ROUTES = [('health', 'site.conf'), ('health', 'site.conf', 'site.conf'), ('health', '--all'), ('health', '--stdin'),
          ('health', 'site.conf', '--format', 'json')]


@pytest.mark.parametrize('argv', ROUTES, ids=' '.join)
@pytest.mark.parametrize('rules,key', [({'N003': {'severity': 'x'}}, 'rules.N003.severity'), ({'N003': 5}, 'rules.N003')],
                         ids=['a setting', 'no settings at all'])
def test_a_bad_setting_of_an_nginx_rule_exits_2_as_check_does(site, monkeypatch, argv, rules, key):
    where = f"config {(site / '.reveal.yaml').as_posix()}: {key}: "
    for command in (('check', 'site.conf'), argv):
        run = _run(site, monkeypatch, rules, *command)
        assert run.returncode == 2 and where in run.stderr + run.stdout, (command, run.returncode, run.stdout[-300:], run.stderr[-300:])


# --- controls -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('rules', [{}, {'N003': {'severity': 'low'}}, {'C901': {'threshold': 'high'}}],
                         ids=['none', 'a good one', "another kind of rule's"])
def test_health_still_answers_beside_it(site, monkeypatch, rules):
    codes = {_run(site, monkeypatch, found, *ROUTES[0]).returncode for found in ({}, rules)}
    assert len(codes) == 1 and codes <= {0, 1}


def test_a_config_that_does_not_parse_is_still_a_failed_check(site, monkeypatch):
    _run(site, monkeypatch, {}, 'health', 'site.conf')
    (site / '.reveal.yaml').write_text('rules: [\n', encoding='utf-8')
    reset_request_caches()
    assert _run_reveal_direct('health', 'site.conf').returncode == 3
