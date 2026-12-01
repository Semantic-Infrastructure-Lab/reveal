"""``reveal imports DIR --sort -fan-in`` answers as ``--sort=-fan-in`` does (BACK-2849).

The usage line prints ``[--sort -fan-in]`` and COMMAND_MODEL teaches ``--sort [-]FIELD``, but the space form exited 2
"argument --sort: expected one argument": the argv normalizer that joins ``--sort -field`` for argparse did not accept a
hyphen inside the field name.
"""
import json

from conftest import _run_reveal_direct


def test_the_space_form_answers_as_the_equals_form(tmp_path, monkeypatch):
    (tmp_path / 'pkg').mkdir()
    (tmp_path / 'pkg' / 'a.py').write_text('from pkg import b\n', encoding='utf-8')
    (tmp_path / 'pkg' / 'b.py').write_text('X = 1\n', encoding='utf-8')
    (tmp_path / 'pkg' / '__init__.py').write_text('', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    spaced = _run_reveal_direct('imports', 'pkg', '--sort', '-fan-in', '--format', 'json')
    joined = _run_reveal_direct('imports', 'pkg', '--sort=-fan-in', '--format', 'json')
    assert spaced.returncode == 0, spaced.stderr
    assert json.loads(spaced.stdout) == json.loads(joined.stdout)
