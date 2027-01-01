"""nginx_conf.directives / own_body: directives by grammar, not by line start (BACK-2246)."""
from reveal.utils.nginx_conf import conf_blocks, directives, own_body


def read(text):
    return [(found.line, found.depth, found.name, found.args) for found in directives(text)]


def test_directives_reads_inside_a_one_line_block():
    assert read('location /x/ { root /srv/a; proxy_pass http://b; }') == [(0, 1, 'root', '/srv/a'), (0, 1, 'proxy_pass', 'http://b')]


def test_directives_plain_directive_and_controls():
    assert read('    root /srv/a;') == [(0, 0, 'root', '/srv/a')]
    assert read('location /x/ {') == []                 # a header is not a directive
    assert read('    root /srv/a;  # root /srv/b;') == [(0, 0, 'root', '/srv/a')]
    assert read('    return 200 "a;b";') == [(0, 0, 'return', '200 "a;b"')]
    assert read('    root /srv/a') == []                # not terminated


def test_a_one_line_block_stops_at_its_close():
    block, = conf_blocks('location /x/ { root /srv/a; }\nroot /srv/next;')
    assert read(block.body) == [(0, 0, 'root', '/srv/a')]


def test_directives_over_lines_with_depths():
    assert read('server\n{\n  root\n    /srv/a;\n  location / {\n    index a\n      b;\n  }\n}') == [(2, 1, 'root', '/srv/a'), (5, 2, 'index', 'a b')]


def test_what_a_location_holds_itself_keeps_its_lines():
    block, _ = conf_blocks('location / {\n  location /in {\n    root /srv/in;\n  }\n  root /srv/a;\n}')
    assert read(own_body(block)) == [(4, 0, 'root', '/srv/a')]


def test_an_empty_block_holds_nothing():
    block, = conf_blocks('location /x/ { }\nroot /srv/next;')
    assert (read(block.body), read(own_body(block))) == ([], [])
