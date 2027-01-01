"""The directives of an nginx outline (``main_directives``, ``directives``, ``events_directives``) end at their ``;`` (BACK-3279).

They were read line by line: ``server_tokens off; gzip on;`` was ``server_tokens`` with the value ``off; gzip on``, a comment after the ``;`` was
part of the value, and an ``http`` whose ``{`` is on the next line had none.
"""
import json

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.cli

KEYS = ('main_directives', 'directives', 'events_directives')
SERVER = '  server { listen 80; gzip off; }\n'
CASES = {
    'one on a line': ('user nobody;\nevents {\n  multi_accept on;\n}\nhttp {\n  gzip on;\n' + SERVER + '}\n', ({'user': 'nobody'}, {'gzip': 'on'}, {'multi_accept': 'on'})),
    'two on a line': ('user nobody; pid /run/n.pid;\nhttp {\n  server_tokens off; gzip on;\n' + SERVER + '}\n',
                      ({'user': 'nobody', 'pid': '/run/n.pid'}, {'server_tokens': 'off', 'gzip': 'on'}, None)),
    'a comment after it': ('user nobody; # nobody;\nhttp {\n  gzip on; # not off;\n' + SERVER + '}\n', ({'user': 'nobody'}, {'gzip': 'on'}, None)),
    'a brace on the next line': ('events\n{\n  multi_accept on;\n}\nhttp\n{\n  gzip on;\n' + SERVER + '}\n', (None, {'gzip': 'on'}, {'multi_accept': 'on'})),
    'a block on one line': ('user nobody; events { multi_accept on; }\nhttp { gzip on; ' + SERVER.strip() + ' }\n',
                            ({'user': 'nobody'}, {'gzip': 'on'}, {'multi_accept': 'on'})),
    'a value over lines': ("http {\n  log_format main '$a; '  # first\n\n                  '$b {';\n  ssl_protocols\n    TLSv1.3;\n" + SERVER + '}\n',
                           (None, {'log_format': "main '$a; ' '$b {'", 'ssl_protocols': 'TLSv1.3'}, None)),
}


@pytest.mark.parametrize('case', CASES)
def test_a_directive_has_its_own_value(tmp_path, case):
    text, expected = CASES[case]
    path = tmp_path / 'nginx.conf'
    path.write_text(text, encoding='utf-8', newline='\n')
    result = run(path.as_posix(), '--format', 'json')
    assert result.returncode == 0, result.stderr
    structure = json.loads(result.stdout)['structure']
    assert tuple(structure.get(key) for key in KEYS) == expected
