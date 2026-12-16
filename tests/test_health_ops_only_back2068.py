"""``reveal health`` on a code path is check's job: it is refused naming `reveal check` (BACK-2068 slice 3c, P3-1).

health stays the ops entry point (ssl://, domain://, mysql://, sqlite://, nginx .conf). A local code
target is refused (D5) with a message naming ``reveal check``; ops targets print none.
"""


from conftest import _run_reveal_direct as run
from reveal.cli.invocation import RETIREMENTS

KEY = 'target:health.code'


def test_the_row_names_check_and_the_ops_targets():
    entry = RETIREMENTS[KEY]
    assert 'reveal check <path>' in entry.replacement
    assert 'ssl://' in entry.replacement


def test_an_nginx_conf_is_an_ops_target_and_prints_no_note(tmp_path):
    conf = tmp_path / 'site.conf'
    conf.write_text('server {\n  listen 80;\n}\n', encoding='utf-8')
    result = run('health', str(conf))
    assert 'deprecated' not in result.stderr, result.stderr


def test_a_missing_path_prints_no_note(tmp_path):
    result = run('health', str(tmp_path / 'nope'))
    assert 'deprecated' not in result.stderr, result.stderr
