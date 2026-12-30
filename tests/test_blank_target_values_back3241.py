"""A blank value is refused as blank, before anything is looked up under that name (BACK-3241).

``reveal imports . --importers " "`` exited 2 on Linux only because no file is called ``" "``. Windows drops a trailing
space from a path, so there ``" "`` is the current folder and the command answered for it, exit 0. The ``tree`` fixture
puts a folder called ``" "`` where the commands run, so Linux and macOS find something under the name as Windows does.
"""
import json
import sys
from urllib.parse import quote

import pytest

from conftest import _run_reveal_in

from reveal.adapters.base import get_adapter_class
from reveal.adapters.registry import BUILTIN_SCHEMES
from reveal.utils.query_binding import bind_declared_params

NAME = 'Zz'
BLANKS = ['', ' ', '\t', ' \n ']


def _listed(spec):
    return spec.repeatable or spec.uri_codec == 'comma-percent'


def _read(spec, value):
    """What *spec* makes of *value* (one item, for a list control), or None when it refuses it."""
    try:
        return spec.validate([value] if _listed(spec) else value)
    except ValueError:
        return None


def _takes_text(spec):
    """Whether any text reaches the control as typed: a name, a path or a pattern, not a number, a switch or a choice."""
    return _read(spec, NAME) in (NAME, [NAME], (NAME,))


def _empty_is_the_bare_flag(spec):
    """An xlsx view's ``--powerquery=`` is ``--powerquery``: its value is optional, and empty is its default mode."""
    return spec.cli is not None and spec.cli.nargs == '?' and None is not _read(spec, '') == _read(spec, True)


SWITCHES = {('metrics', 'respect_gitignore')}  # on or off, taken off the request before its controls bind
NOUNS = {scheme: getattr(get_adapter_class(scheme), 'PARAM_SPECS', ()) for scheme in sorted(BUILTIN_SCHEMES)}
TEXT_CONTROLS = [(owner, spec) for owner, specs in NOUNS.items() for spec in specs
                 if _takes_text(spec) and (owner, spec.name) not in SWITCHES]


@pytest.mark.parametrize('blank', BLANKS, ids=repr)
@pytest.mark.parametrize('spec', [pytest.param(spec, id=f'{owner}-{spec.name}') for owner, spec in TEXT_CONTROLS])
def test_every_control_that_takes_text_refuses_a_blank(spec, blank):
    """The binding refuses it, which the command line, the Python API and MCP share and which looks nothing up. The options no
    noun declares (``--config``, ``--varflow``) are their parser's, which refuses it (test_option_values_back3241.py)."""
    if blank == '' and _empty_is_the_bare_flag(spec):
        pytest.skip('an empty value is the bare flag here')
    with pytest.raises(ValueError, match=spec.name):
        bind_declared_params((spec,), {spec.name: [blank] if _listed(spec) else blank}, transport='typed')


@pytest.mark.parametrize('spec', [pytest.param(spec, id=f'{owner}-{spec.name}') for owner, spec in TEXT_CONTROLS
                                  if not spec.flag_only and not _empty_is_the_bare_flag(spec)])
def test_a_query_string_is_refused_it_too(spec):
    blank = ' ' if spec.uri_codec == 'raw' else quote(' ')
    with pytest.raises(ValueError, match=spec.name):
        bind_declared_params((spec,), f'{spec.name}={blank}', transport='uri')


def test_the_controls_that_name_a_file_or_a_folder_are_among_them():
    found = {(owner, spec.name) for owner, spec in TEXT_CONTROLS}
    assert {('imports', 'importers'), ('imports', 'root'), ('patches', 'test-paths'), ('markdown', 'backlinks'),
            ('claude', 'project'), ('codex', 'key')} <= found


@pytest.fixture
def tree(tmp_path):
    (tmp_path / 'src').mkdir()
    (tmp_path / 'tests').mkdir()
    (tmp_path / 'src' / 'a.py').write_text('import b\n', encoding='utf-8')
    (tmp_path / 'src' / 'b.py').write_text('X = 1\n', encoding='utf-8')
    (tmp_path / 'tests' / 'test_a.py').write_text(
        "from unittest.mock import patch\n\n\n@patch('a.g')\ndef test_f(m):\n    pass\n", encoding='utf-8')
    if sys.platform != 'win32':  # there the name is the folder the command runs in
        (tmp_path / ' ').mkdir()
    return tmp_path


PRESSURE = ['patches', 'src', '--view', 'pressure', '--test-paths']
REQUESTS = [(['imports', '.', '--importers'], 'importers needs a value: --importers FILE', 'src/b.py'),
            (['imports', '.', '--root'], 'root needs a value: --root DIR', '.'),
            (PRESSURE, 'test-paths needs a value: --test-paths PATH', 'tests'),
            ([*PRESSURE, 'tests'], 'test-paths needs a value: --test-paths PATH', 'src')]


@pytest.mark.parametrize('words,refusal,named', REQUESTS, ids=lambda value: ' '.join(value) if isinstance(value, list) else None)
def test_a_blank_path_does_not_name_the_folder_it_resolves_to(tree, words, refusal, named):
    blank = _run_reveal_in(tree, *words, ' ')
    assert blank.returncode == 2 and refusal in blank.stderr, (blank.returncode, blank.stdout[:200], blank.stderr)
    assert _run_reveal_in(tree, *words, named).returncode == 0


@pytest.mark.parametrize('blank', ['', ' '])
def test_an_empty_name_and_a_space_are_refused_in_the_same_words(tree, blank):
    run = _run_reveal_in(tree, 'imports', '.', f'--importers={blank}', '--format', 'json')
    document = json.loads(run.stdout)
    assert run.returncode == 2 and [error['code'] for error in document['meta']['errors']] == ['invalid_request']
    assert 'importers needs a value: --importers FILE' in document['error']


def test_a_bare_flag_still_asks_for_every_module(tree):
    run = _run_reveal_in(tree, 'imports', '.', '--importers', '--format', 'json')
    assert run.returncode == 0 and json.loads(run.stdout)['type'] == 'importer_summary'


def test_the_python_api_and_mcp_refuse_it_too(tree, monkeypatch):
    from reveal import api, mcp_server
    from reveal.errors import RequestValidationError
    monkeypatch.chdir(tree)
    with pytest.raises(RequestValidationError, match='importers needs a value'):
        api.query('imports', '.', importers=' ')
    with pytest.raises(RequestValidationError, match='test-paths needs a value'):
        api.query('patches', 'src', view='pressure', test_paths=['tests', ' '])
    assert 'importers needs a value' in str(mcp_server.reveal_run(['imports', '.', '--importers', ' ']))
    assert api.query('imports', '.', importers='src/b.py')['type'] == 'module_importers'


def test_mcp_refuses_a_blank_exclude_as_the_command_does(tree, monkeypatch):
    from reveal import mcp_server
    monkeypatch.chdir(tree)
    assert '--exclude needs a value' in str(mcp_server.reveal_structure('src', exclude=' '))  # it listed the folder unfiltered
    listed = str(mcp_server.reveal_structure('src', exclude='a.py, '))
    assert 'b.py' in listed and 'a.py' not in listed


@pytest.mark.parametrize('blank', [' ', '\t'])
def test_an_output_file_named_blank_is_no_file(tmp_path, blank):
    """``--output json="$OUT "`` with OUT unset wrote the answer to a file called ``" "``."""
    (tmp_path / 'src').mkdir()
    (tmp_path / 'src' / 'b.py').write_text('X = 1\n', encoding='utf-8')
    run = _run_reveal_in(tmp_path, 'check', 'src', f'--output=json={blank}')
    assert run.returncode == 2 and 'names no PATH' in run.stderr, (run.returncode, run.stderr)
    assert [path.name for path in tmp_path.iterdir()] == ['src']
