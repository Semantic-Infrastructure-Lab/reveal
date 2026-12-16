"""BACK-2855: the unsupported-control refusal teaches the current spelling: flags, no retired control.

Rule 3's message (``unsupported_controls_message``) is what an agent meets whenever it guesses a flag. It listed every
declared name as a URI key (``respect_gitignore``, ``no_git``), counted note-stage retired controls as supported (calls
``uncalled``/``modules``/``external``/``root``, metrics ``hotspots``/``top``, overview ``top``), and said "Use
callers=NAME" and "bare or in where=": the query-string spelling D20 retires. It names each control by its flag, leaves
out every control a RETIREMENTS row retires (its own note teaches it), and spells filters and lookups as flags.
"""
import subprocess
import sys

import pytest

from reveal.errors import UnsupportedOverrideError


def _refusal(*args):
    proc = subprocess.run([sys.executable, '-m', 'reveal.main', *args, '--zz-bogus'],
                          capture_output=True, text=True, encoding='utf-8', cwd='.')
    assert proc.returncode == 2, proc.stderr
    return proc.stderr


@pytest.mark.parametrize('noun, current, retired', [
    ('calls', ['--callers', '--callees', '--depth', '--test-framework'], ['uncalled', 'modules', 'external', 'root']),
    ('metrics', ['--view', '--where', '--respect-gitignore', '--code-only'], ['hotspots', '--top']),
    ('overview', ['--limit', '--imports'], ['--top', '--no-git', '--tests']),
])
def test_refusal_lists_current_flags_only(tmp_path, noun, current, retired):
    (tmp_path / 'a.py').write_text("def f():\n    return 1\n", encoding='utf-8')
    err = _refusal(noun, str(tmp_path))
    listed = err.partition('supported controls: ')[2].partition(';')[0].partition('.')[0]
    names = [name.strip() for name in listed.split(',')]
    for flag in current:
        assert flag in names, (flag, names)
    for word in retired:
        assert word not in names and word.lstrip('-') not in names and f'--{word.lstrip("-")}' not in names, (word, names)
    assert 'respect_gitignore' not in err and 'no_git' not in err


def test_symbol_lookup_and_fields_are_flags(tmp_path):
    (tmp_path / 'a.py').write_text("def f():\n    return 1\n", encoding='utf-8')
    calls = _refusal('calls', str(tmp_path))
    assert '--callers NAME' in calls and 'callers=NAME' not in calls
    ast = _refusal('ast', str(tmp_path))
    assert "--where 'FIELD OP VALUE'" in ast and 'where=' not in ast and 'reveal-type=NAME' not in ast


def test_api_keyword_refusal_names_flags_too():
    from reveal import api
    with pytest.raises(UnsupportedOverrideError) as raised:
        api.query('calls', '.', invented_control=1)
    message = str(raised.value)
    assert "unsupported control 'invented_control'" in message
    assert '--callers' in message and 'uncalled' not in message
