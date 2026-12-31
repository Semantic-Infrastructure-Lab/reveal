"""BACK-3089, BACK-3090: the shared nginx reader splits words as nginx does: a quote or ``#`` starts
a string or comment only where a word starts, ``${var}`` braces are not blocks, a block left open is
disclosed, and N010 does not read comments."""
import json
import subprocess
import sys

import pytest

from reveal.rules.infrastructure import nginx_server_blocks
from reveal.utils.nginx_conf import directives, strip_comments


@pytest.mark.parametrize('line', [
    "rewrite ^/it's$ /x;",
    'rewrite ^/say"cheese$ /x;',
    'rewrite ^/a#b /x;',
    'set $a ${host}x;',
])
def test_a_character_inside_a_word_does_not_hide_the_server(line):
    conf = f'server {{\n  listen 443 ssl;\n  {line} }}\nserver {{\n  listen 80;\n}}\n'
    assert len(nginx_server_blocks(conf)) == 2
    assert [d.name for d in directives(conf) if d.depth == 1] == ['listen', line.split()[0], 'listen']


def test_quotes_and_comments_at_a_word_start_still_count():
    conf = 'return 200 "a;#}";# tail\n# whole line\nadd_header X \'{\';\n'
    assert [d.name for d in directives(conf)] == ['return', 'add_header']
    assert 'tail' not in strip_comments(conf) and 'a;#}' in strip_comments(conf)


def test_variable_braces_keep_the_directive_whole():
    (found,) = [d for d in directives('location / { proxy_pass http://${backend}/x; }')
                if d.name == 'proxy_pass']
    assert found.args == 'http://${backend}/x'


def _check(tmp_path, text, *extra):
    conf = tmp_path / 'site.conf'
    conf.write_text(text, encoding='utf-8')
    return subprocess.run([sys.executable, '-m', 'reveal', 'check', str(conf), '--format', 'json', *extra],
                          capture_output=True, text=True, encoding='utf-8')


def test_an_unterminated_server_is_not_reported_clean(tmp_path):
    done = _check(tmp_path, 'server {\n  listen 443 ssl;\n  location / { return 200; }\n')
    assert done.returncode == 3, done.stdout
    assert json.loads(done.stdout)['files'][0]['status'] == 'warning'


def test_the_outline_says_what_is_wrong_in_nginx_terms(tmp_path):
    conf = tmp_path / 'site.conf'
    conf.write_text('server {\n  listen 80;\n', encoding='utf-8')
    done = subprocess.run([sys.executable, '-m', 'reveal', str(conf)], capture_output=True, text=True, encoding='utf-8')
    assert 'Braces do not balance' in done.stdout
    assert 'tree-sitter' not in done.stdout


def test_a_balanced_config_is_complete(tmp_path):
    done = _check(tmp_path, 'server {\n  listen 80;\n}\n')
    assert done.returncode == 0, done.stdout
    assert 'warning' not in json.loads(done.stdout)


@pytest.mark.parametrize('header,found', [
    ('# add_header X-XSS-Protection "1";', 0),
    ('add_header X-XSS-Protection "1";', 1),
    ('add_header X-XSS-Protection "1"; # reveal:allow-xss-protection', 0),
])
def test_n010_reads_live_directives_only(tmp_path, header, found):
    done = _check(tmp_path, f'server {{\n  listen 80;\n  {header}\n}}\n', '--select', 'N010', '--severity', 'low')
    assert len(json.loads(done.stdout)['files'][0]['detections']) == found


@pytest.mark.parametrize('text', [
    "server {\n  return 200 '{\n    \"a\": 1\n  }';\n}\n",   # one string over three lines
    'server {\n  return 200 "it\'s";\n}\n',                     # the other quote inside a string
    "server {\n  return 200 'a\\'b';\n}\n# it's fine",          # escaped quote; comment at the end
])
def test_a_valid_config_is_not_called_unfinished(tmp_path, text):
    done = _check(tmp_path, text)
    assert done.returncode == 0, done.stdout


@pytest.mark.parametrize('text', ['server {\n}\n}\n', 'server {\n  return 200 "open;\n}\n'])
def test_an_extra_brace_or_an_open_string_is(tmp_path, text):
    assert _check(tmp_path, text).returncode == 3
