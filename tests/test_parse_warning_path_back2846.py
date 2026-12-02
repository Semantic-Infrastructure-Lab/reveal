"""BACK-2846: the Python parse-failure warning names the file relative to where reveal runs, not by its host path.

``reveal metrics bad.py`` on a file with a syntax error printed ``WARNING: AST parse failed (syntax error) for
/abs/.../bad.py: ...`` on stderr while the answer spelled the file ``bad.py`` (the BACK-2249 class, through a log line).
"""
import logging

from conftest import _run_reveal_direct


def test_the_parse_warning_spells_the_file_as_the_answer_does(tmp_path, monkeypatch, caplog):
    (tmp_path / 'bad.py').write_text('def f(:\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    with caplog.at_level(logging.WARNING, logger='reveal.rules.base_mixins'):
        _run_reveal_direct('metrics', 'bad.py')
    lines = [record.getMessage() for record in caplog.records if 'AST parse failed' in record.getMessage()]
    assert lines  # positive control: the warning is still said in text mode
    assert all(str(tmp_path) not in line and tmp_path.as_posix() not in line for line in lines), lines
    assert 'for bad.py:' in lines[0], lines[0]
