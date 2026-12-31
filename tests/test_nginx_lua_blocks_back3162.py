"""The body of an OpenResty ``*_by_lua_block`` is Lua: its braces, quotes and ``#`` are not the config's (BACK-3162).

A valid config was "could not be checked", and its outline listed a server's directives as the main ones. Every reader of the
config is asked for the same answer as for the config whose Lua says nothing.
"""
import json

import pytest

from conftest import _run_reveal_in

pytestmark = pytest.mark.expects_refusal

CONF = '''http {
  server_tokens off;
  limit_req_zone $binary_remote_addr zone=z:10m rate=10r/s;
  init_by_lua_block {
    @1@
  }
  server {
    listen 80;
    server_name a.test;
    limit_req zone=z;
    set_by_lua_block $x { @2@ }
    location /l { content_by_lua_block { @3@ } }
    location /m {
      access_by_lua_block
      {
        @4@
      }
      root /srv/m;
    }
  }
  server {
    listen 81;
    server_name b.test;
    limit_req zone=z;
    location /n {
      root /srv/n;
    }
  }
}
'''
LUA = ['ngx.say("}")', "local t = { a = '{' }", 'if #t > 0 then t.b = {} end', '-- it\'s a comment with { in it', 'x = [[ } ]] y = [==[ ]] { ]==]',
       '--[[ a long } comment ]] z = 1', 'say("\\"}")', 'root = "/not/a/root;"']


def _config(lua):
    text = CONF
    for slot, code in enumerate((lua, lua, lua, lua), 1):
        # a -- comment runs to the end of its line, so the brace that closes the block is on the next one
        text = text.replace(f'@{slot}@', code + ('\n' if code.startswith('--') and '[[' not in code else ''))
    return text


def _plain(lua):
    """The same config, line for line, with Lua that holds nothing."""
    return _config('--' if lua.startswith('--') and '[[' not in lua else 'f()')


def _answers(root, text):
    (root / 'a.conf').write_text(text, encoding='utf-8')
    outline = json.loads(_run_reveal_in(root, 'a.conf', '--format', 'json').stdout)
    check = _run_reveal_in(root, 'check', 'a.conf', '--format', 'json')
    health = _run_reveal_in(root, 'health', 'a.conf')
    rows = [(row['rule_code'], row['line']) for row in json.loads(check.stdout)['files'][0]['detections']]
    element = _run_reveal_in(root, 'a.conf', 'a.test')
    return outline, (check.returncode, rows), (health.returncode, health.stdout), element.stdout.partition('\n')[0]


@pytest.mark.parametrize('lua', LUA)
def test_lua_changes_no_answer(tmp_path, lua):
    plain, spoken = _answers(tmp_path, _plain(lua)), _answers(tmp_path, _config(lua))
    assert [row['name'] for row in plain[0]['structure']['servers']] == ['a.test', 'b.test'], plain[0]
    assert spoken == plain
    assert spoken[2][0] in (0, 1) and 'could not be checked' not in spoken[2][1]


def test_the_element_keeps_its_lua(tmp_path):
    (tmp_path / 'a.conf').write_text(_config('ngx.say("}")'), encoding='utf-8')
    shown = _run_reveal_in(tmp_path, 'a.conf', 'a.test').stdout
    assert 'ngx.say("}")' in shown and '/srv/m' in shown and 'b.test' not in shown


@pytest.mark.parametrize('text', [
    'server {\n  content_by_lua_block { ngx.say("x")\n}\n',            # the Lua block never closes
    'server {\n  content_by_lua_block { ngx.say("x") } }\n}\n',        # one brace too many
    '# content_by_lua_block {\nserver {\n  return 200 "}";\n',         # only named in a comment
])
def test_a_config_that_does_not_close_is_still_said(tmp_path, text):
    (tmp_path / 'a.conf').write_text(text, encoding='utf-8')
    done = _run_reveal_in(tmp_path, 'health', 'a.conf')
    assert done.returncode == 3 and 'do not balance' in done.stdout
