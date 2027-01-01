"""BACK-1725: the nginx grammar both readers share -- comments, quoted strings, blocks."""
from reveal.utils.nginx_conf import conf_blocks, find_blocks, is_balanced, strip_comments

CONF = '''# server { not a server
server { listen 80; # listen 9999;
  location ~ "^/(a|b){2}$" { return 301 /x; }
  location /q { if ($a) { set $b "}"; } return 200; }
  add_header X "a # b";
}
'''


def test_strip_comments_keeps_lines_and_quoted_hash():
    out = strip_comments(CONF)
    assert out.count('\n') == CONF.count('\n')
    assert 'not a server' not in out and '9999' not in out
    assert '"a # b"' in out


def test_braces_in_comments_and_quotes_do_not_count():
    assert is_balanced('location /q { if ($a) { set $b "}"; } return 200; }')
    assert is_balanced('# server {')
    assert not is_balanced('server {')


def test_block_headers():
    def opened(text):
        return [(block.name, block.header) for block in conf_blocks(text)]
    assert opened('# server {') == []
    assert opened('server {') == [('server', '')]
    assert opened('location ~ "^/(a|b){2}$" { return 301 /x; }') == [('location', '~ "^/(a|b){2}$"')]
    assert opened('upstream_server {') == [('upstream_server', '')]


def test_find_blocks_nested_and_quoted():
    (_, body), = find_blocks(CONF, 'server')
    assert [h for h, _ in find_blocks(body, 'location')] == ['~ "^/(a|b){2}$"', '/q']
    assert len(find_blocks('server { a; } server { b; }', 'server')) == 2
    assert find_blocks('# server { a; }', 'server') == []
