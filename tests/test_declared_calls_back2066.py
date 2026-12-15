"""calls is a declared noun (BACK-2066 slice C1).

Typed parameters with no coercion, exactly one mode per request, D6 exits (0 complete, 2 rejected
before analysis, 3 required analysis or output failed) and a `reveal calls` subcommand generated
from the same declaration, answering like `calls://` through the one execution owner.

The ``calls://`` request and the legacy modes (``target``, ``root``, ``rank``/``top``, ``modules``) note until the cut
and are refused after it: their tests carry ``until_cut``; each fact that outlives them is checked on the current
spelling (``--callers``, ``--callees --depth``, ``--sort=-callers --limit``).
"""
import json
import os
from pathlib import Path

import pytest

from conftest import _run_reveal_direct as run
from conftest import subcommand_twin, twin_stderr, without_covered_notes, without_request_notes

APP = '''\
import os
from pkg.util import helper, fmt


def load(key):
    return os.getenv(key)


def serve(key):
    value = load(key)
    if value:
        return helper(fmt(value))
    return len(key)


def main():
    serve('HOME')
    serve('PATH')


def unused_thing():
    return 42
'''

UTIL = '''\
def helper(x):
    return fmt(x).strip()


def fmt(x):
    return str(x)


class Box:
    def open(self):
        return helper(self)

    def close(self):
        return 0
'''


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    root = tmp_path / 'proj'
    (root / 'pkg').mkdir(parents=True)
    (root / 'app.py').write_text(APP, encoding='utf-8')
    (root / 'pkg' / '__init__.py').write_text('', encoding='utf-8')
    (root / 'pkg' / 'util.py').write_text(UTIL, encoding='utf-8')
    return root


# mode -> (subcommand flags after `calls proj`, URI query after `calls://proj?`)
MODES = {
    'target': (['--target', 'helper'], 'target=helper'),
    'target_depth': (['--target', 'fmt', '--depth', '2'], 'target=fmt&depth=2'),
    'callees': (['--callees', 'serve'], 'callees=serve'),
    'callees_builtins': (['--callees', 'serve', '--builtins'], 'callees=serve&builtins=true'),
    'root': (['--root', 'main', '--depth', '3'], 'root=main&depth=3'),
    'rank': (['--rank', 'callers', '--top', '3'], 'rank=callers&top=3'),
    'modules': (['--modules'], 'modules'),
}


def spellings(flags, query, resource='proj'):
    return ['calls', resource, *flags], [f'calls://{resource}?{query}' if query else f'calls://{resource}']


def both(flags, query, *extra, resource='proj'):
    cli, uri = spellings(flags, query, resource)
    return run(*cli, *extra), run(*uri, *extra)


def uri_first(flags, query, *extra, resource='proj'):
    """Both spellings, the URI's answer first: its assertion is the one that fails on the old code."""
    cli, uri = both(flags, query, *extra, resource=resource)
    return uri, cli


def calls(*flags, resource='proj'):
    """``reveal calls RESOURCE FLAGS --format json``: (result, its JSON document)."""
    result = run('calls', resource, *flags, '--format', 'json')
    return result, json.loads(result.stdout)


def retired(answer):
    return [w for w in answer['meta']['warnings'] if w.get('type') == 'retired_spelling']


# mode -> its flags after `calls proj`, in the current spelling (``target`` is ``callers``, ``root`` a callees walk,
# ``rank``/``top`` the ranking's sort and limit; ``modules`` is ``reveal imports --importers``)
CANONICAL = {
    'callers': ['--callers', 'helper'],
    'callers_depth': ['--callers', 'fmt', '--depth', '2'],
    'callees': ['--callees', 'serve'],
    'callees_builtins': ['--callees', 'serve', '--builtins'],
    'callees_depth': ['--callees', 'main', '--depth', '3'],
    'ranking': ['--sort=-callers', '--limit', '3'],
}


@pytest.mark.parametrize('mode', sorted(CANONICAL))
@pytest.mark.parametrize('provenance', [False, True])
def test_each_mode_answers_json(project, mode, provenance):
    extra = ['--respect-gitignore=off'] + (['--provenance'] if provenance else [])
    result, answer = calls(*CANONICAL[mode], *extra)
    assert result.returncode == 0, result.stderr
    assert answer['type'].startswith('calls_') and not retired(answer)
    assert 'deprecated' not in result.stderr
    if provenance:
        assert answer['execution']['command'].startswith('reveal calls proj')


@pytest.mark.parametrize('mode', sorted(CANONICAL))
def test_each_mode_answers_text(project, mode):
    result = run('calls', 'proj', *CANONICAL[mode], '--respect-gitignore=off')
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() and 'deprecated' not in result.stderr


@pytest.mark.parametrize('depth', ['abc', '1.5', 'true', ''])
def test_malformed_depth_is_usage_naming_depth(project, depth):
    result, answer = calls('--callers', 'helper', '--depth', depth)
    assert result.returncode == 2, result.stderr
    assert answer['type'] == 'calls_query'
    assert f'depth must be a whole number, got {depth!r}' in result.stderr
    assert 'Traceback' not in result.stderr


@pytest.mark.parametrize('depth', ['9', '-2', '0'])
def test_depth_outside_one_to_five_is_refused(project, depth):
    # it was clamped (9 walked five levels, 0 and -2 one); BACK-2793 refuses it
    result, _answer = calls('--callers', 'helper', '--depth', depth)
    assert result.returncode == 2 and f'depth must be 1..5, got {int(depth)}' in result.stderr, result.stderr


def test_a_signed_in_range_depth_answers(project):
    result, answer = calls('--callers', 'helper', '--depth', '+3')
    assert result.returncode == 0, result.stderr
    assert answer['depth'] == 3


def test_numeric_name_is_a_name_not_a_crash(project):
    # Nothing defines or calls `123`: an absent name exits 2 since slice C2 (decision d).
    result, answer = calls('--callers', '123')
    assert result.returncode == 2, result.stderr
    assert 'Traceback' not in result.stderr
    assert answer['type'] == 'calls_query'
    assert answer['target'] == '123'
    assert answer['total_callers'] == 0
    assert answer['error'] == "Function '123' not found in proj"


@pytest.mark.parametrize('flags,names,answer_type', [
    (['--callers', 'helper', '--callees', 'serve'], ('callers', 'callees'), 'calls_callees'),
    (['--callees', 'main', '--depth', '3', '--callers', 'helper'], ('callers', 'callees'), 'calls_callees'),
    (['--sort=-callers', '--callers', 'helper'], ('callers', 'sort'), 'calls_ranking'),
])
def test_two_modes_are_rejected_naming_both(project, flags, names, answer_type):
    result, answer = calls(*flags)
    assert result.returncode == 2, result.stderr
    assert answer['type'] == answer_type
    assert 'one answer per request' in answer['error']
    for name in names:
        assert name in answer['error'] and name in result.stderr


def test_missing_mode_is_usage(project):
    result = run('calls', 'proj')
    assert result.returncode == 2, result.stderr
    assert '--callers NAME' in result.stderr and 'target' not in result.stderr  # BACK-2896


@pytest.mark.parametrize('flag', ['--callers', '--callees'])
def test_an_empty_name_is_usage_naming_its_control(project, flag):
    result, _answer = calls(flag, '')
    assert result.returncode == 2, result.stderr
    assert f"{flag[2:]} must be a valid string, got ''" in result.stderr


@pytest.mark.parametrize('flags', [
    ['--sort=-callers', '--limit', '-1'],
    ['--sort=-callers', '--limit', 'abc'],
    ['--sort=often'],
    ['--callees', 'serve', '--builtins', 'maybe'],
    ['--callers', 'helper', '--format', 'xml'],
])
def test_malformed_values_are_usage(project, flags):
    result = run('calls', 'proj', *flags, '--format', 'json')
    assert result.returncode == 2, result.stderr
    assert json.loads(result.stdout)['error']


def test_shorthand_selects_callers(project):
    result, answer = calls(resource='proj/pkg/util.py:fmt')
    assert result.returncode == 0, result.stderr
    assert not retired(answer)
    assert answer['target'] == 'fmt' and answer['total_callers'] == 1
    assert answer['source'] == 'proj/pkg/util.py'
    explicit, callers = calls('--callers', 'fmt', resource='proj/pkg/util.py')
    assert explicit.returncode == 0 and callers == answer  # the shorthand is --callers NAME on the file


def test_shorthand_with_an_explicit_mode_is_two_modes(project):
    # It answered the explicit mode and ignored :fmt silently until BACK-2102.
    result, answer = calls('--callees', 'helper', resource='proj/pkg/util.py:fmt')
    assert result.returncode == 2, result.stderr
    assert answer['type'] == 'calls_callees'
    assert 'one mode per request' in answer['error']


def test_unread_depth_names_the_modes_that_walk(project):
    result = run('calls', 'proj', '--sort=-callers', '--depth', '3')
    assert result.returncode == 2, result.stderr  # refused (BACK-2656)
    assert 'depth is read by: calls_query, calls_callees, calls_callees_recursive' in result.stderr


@pytest.mark.parametrize('gate,expected', [('none', 0), ('findings', 2)])
def test_fail_on_is_none_only(project, gate, expected):
    runs = [run('calls', 'proj', '--callers', 'helper', '--fail-on', gate),
            run('--fail-on', gate, 'calls', 'proj', '--callers', 'helper')]
    assert [r.returncode for r in runs] == [expected] * 2, [r.stderr for r in runs]
    if expected == 2:
        assert all('not supported' in r.stderr for r in runs)


def _lose_a_directory(project, monkeypatch):
    lost = project / 'lost'
    lost.mkdir()
    (lost / 'gone.py').write_text('def gone():\n    return helper(1)\n', encoding='utf-8')
    real = os.scandir

    def scandir(path='.'):
        if Path(path).resolve() == lost.resolve():
            raise PermissionError(13, 'denied for the test', str(path))
        return real(path)

    monkeypatch.setattr(os, 'scandir', scandir)


def test_known_loss_exits_three_and_keeps_the_answer(project, monkeypatch):
    _lose_a_directory(project, monkeypatch)
    result, answer = calls('--callers', 'helper')
    assert result.returncode == 3, result.stderr
    assert answer['total_callers'] == 2
    assert any(w.get('type') == 'analysis_incomplete' for w in answer['meta']['warnings'])


def test_mcp_usage_rejection_is_a_tool_error_naming_both(project):
    pytest.importorskip('mcp')
    from reveal.mcp_server import _ToolFailure, reveal_run
    response = reveal_run(['calls', project.as_posix(), '--callers', 'helper', '--callees', 'serve'])
    assert isinstance(response, _ToolFailure)
    assert 'callers' in str(response) and 'callees' in str(response)
    answer = reveal_run(['calls', project.as_posix(), '--callers', 'helper'])
    assert not isinstance(answer, _ToolFailure)
    assert 'Callers of: helper' in answer


# --- until the cut: the calls:// request and the legacy modes ----------------------------------------------------------


@pytest.mark.until_cut
@pytest.mark.parametrize('mode', sorted(MODES))
@pytest.mark.parametrize('provenance', [False, True])
def test_subcommand_and_uri_give_equal_json(project, mode, provenance):
    extra = ['--format', 'json', '--no-gitignore'] + (['--provenance'] if provenance else [])
    a, b = both(*MODES[mode], *extra)
    assert a.returncode == b.returncode == 0, (a.stderr, b.stderr)
    left, right = json.loads(a.stdout), json.loads(b.stdout)
    assert left['type'].startswith('calls_')
    if provenance:
        assert left['execution'].pop('command').startswith('reveal calls proj')
        assert right['execution'].pop('command').startswith('reveal calls://proj')
    assert subcommand_twin(left, right) == without_request_notes(right)  # the URI request's own note (BACK-2716)
    assert twin_stderr(a.stderr) == twin_stderr(b.stderr)


@pytest.mark.until_cut
@pytest.mark.parametrize('mode', sorted(MODES))
def test_subcommand_and_uri_give_equal_text(project, mode):
    a, b = both(*MODES[mode], '--no-gitignore')
    assert a.returncode == b.returncode == 0, (a.stderr, b.stderr)
    assert a.stdout.strip()
    assert a.stdout == b.stdout
    assert twin_stderr(a.stderr) == twin_stderr(b.stderr)


@pytest.mark.until_cut
@pytest.mark.parametrize('depth', ['abc', '1.5', 'true', ''])
def test_legacy_malformed_depth_is_usage_naming_depth(project, depth):
    for result in uri_first(['--target', 'helper', '--depth', depth], f'target=helper&depth={depth}', '--format', 'json'):
        assert result.returncode == 2, result.stderr
        assert json.loads(result.stdout)['type'] == 'calls_query'
        assert 'depth' in result.stderr
        assert 'Traceback' not in result.stderr


@pytest.mark.until_cut
@pytest.mark.parametrize('depth', ['9', '-2', '0'])
def test_legacy_depth_outside_one_to_five_is_refused(project, depth):
    # it was clamped (9 walked five levels, 0 and -2 one); BACK-2793 refuses it on both forms
    for result in uri_first(['--target', 'helper', '--depth', depth], f'target=helper&depth={depth}', '--format', 'json'):
        assert result.returncode == 2 and f'depth must be 1..5, got {int(depth)}' in result.stderr, result.stderr


@pytest.mark.until_cut
def test_legacy_a_signed_in_range_depth_answers(project):
    for result in uri_first(['--target', 'helper', '--depth', '+3'], 'target=helper&depth=+3', '--format', 'json'):
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)['depth'] == 3


@pytest.mark.until_cut
def test_legacy_numeric_name_is_a_name_not_a_crash(project):
    # Nothing defines or calls `123`: an absent name exits 2 since slice C2 (decision d).
    for result in uri_first(['--target', '123'], 'target=123', '--format', 'json'):
        assert result.returncode == 2, result.stderr
        assert 'Traceback' not in result.stderr
        answer = json.loads(result.stdout)
        assert answer['type'] == 'calls_query'
        assert answer['target'] == '123'
        assert answer['total_callers'] == 0
        assert answer['error'] == "Function '123' not found in proj"


@pytest.mark.until_cut
@pytest.mark.parametrize('flags,query,names', [
    (['--target', 'helper', '--callees', 'serve'], 'target=helper&callees=serve', ('target', 'callees')),
    (['--root', 'main', '--target', 'helper'], 'root=main&target=helper', ('root', 'target')),
    (['--rank', 'callers', '--modules'], 'rank=callers&modules', ('rank', 'modules')),
    (['--modules', '--callees', 'serve'], 'modules&callees=serve', ('callees', 'modules')),
])
def test_legacy_two_modes_are_rejected_naming_both(project, flags, query, names):
    results = uri_first(flags, query, '--format', 'json')
    for result in results:
        assert result.returncode == 2, result.stderr
        answer = json.loads(result.stdout)
        assert answer['type'].startswith('calls_')
        for name in names:
            assert name in answer['error'] and name in result.stderr
    assert (without_request_notes(json.loads(results[0].stdout))
            == without_covered_notes(json.loads(results[1].stdout)))


@pytest.mark.until_cut
def test_a_false_presence_mode_is_not_a_second_mode(project):
    result = run('calls://proj?target=helper&modules=false', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['type'] == 'calls_query'


@pytest.mark.until_cut
def test_legacy_missing_mode_is_usage(project):
    for result in uri_first([], ''):
        assert result.returncode == 2, result.stderr
        assert '--callers NAME' in result.stderr and 'target' not in result.stderr  # BACK-2896


@pytest.mark.until_cut
@pytest.mark.parametrize('query', ['callees', 'target', 'root', 'target=helper&callees'])
def test_bare_name_flag_is_usage_with_its_message(project, query):
    result = run(f'calls://proj?{query}', '--format', 'json')
    assert result.returncode == 2, result.stderr
    assert 'needs a function name' in result.stderr


@pytest.mark.until_cut
@pytest.mark.parametrize('flags,query', [
    (['--rank', 'callers', '--top', '-1'], 'rank=callers&top=-1'),
    (['--rank', 'callers', '--top', 'abc'], 'rank=callers&top=abc'),
    (['--rank', 'often'], 'rank=often'),
    ([], 'callees=serve&builtins=maybe'),
    ([], 'target=helper&format=xml'),
])
def test_legacy_malformed_values_are_usage(project, flags, query):
    results = uri_first(flags, query, '--format', 'json') if flags else (run(f'calls://proj?{query}', '--format', 'json'),)
    for result in results:
        assert result.returncode == 2, result.stderr
        assert json.loads(result.stdout)['error']


@pytest.mark.until_cut
def test_shorthand_selects_target_in_both_spellings(project):
    a, b = both([], '', '--format', 'json', resource='proj/pkg/util.py:fmt')
    assert a.returncode == b.returncode == 0, (a.stderr, b.stderr)
    left, right = json.loads(a.stdout), json.loads(b.stdout)
    assert without_covered_notes(left) == without_request_notes(right)
    assert left['target'] == 'fmt' and left['total_callers'] == 1
    assert left['source'] == 'proj/pkg/util.py'


@pytest.mark.until_cut
def test_legacy_shorthand_with_an_explicit_mode_is_two_modes(project):
    result = run('calls://proj/pkg/util.py:fmt?callees=helper', '--format', 'json')
    assert result.returncode == 2, result.stderr
    answer = json.loads(result.stdout)
    assert answer['type'] == 'calls_callees'
    assert 'one mode per request' in answer['error']


@pytest.mark.until_cut
def test_legacy_unread_depth_names_the_modes_that_walk(project):
    for result in uri_first(['--rank', 'callers', '--depth', '3'], 'rank=callers&depth=3'):
        assert result.returncode == 2, result.stderr  # refused on both forms (BACK-2656)
        assert 'depth is read by: calls_query, calls_callees, calls_callees_recursive' in result.stderr


@pytest.mark.until_cut
@pytest.mark.parametrize('gate,expected', [('none', 0), ('findings', 2)])
def test_legacy_fail_on_is_none_only(project, gate, expected):
    runs = [run('calls', 'proj', '--target', 'helper', '--fail-on', gate),
            run('--fail-on', gate, 'calls', 'proj', '--target', 'helper'),
            run('calls://proj?target=helper', '--fail-on', gate)]
    assert [r.returncode for r in runs] == [expected] * 3, [r.stderr for r in runs]
    if expected == 2:
        assert all('not supported' in r.stderr for r in runs)


@pytest.mark.until_cut
def test_legacy_known_loss_exits_three_and_keeps_the_answer(project, monkeypatch):
    _lose_a_directory(project, monkeypatch)
    for result in uri_first(['--target', 'helper'], 'target=helper', '--format', 'json'):
        assert result.returncode == 3, result.stderr
        answer = json.loads(result.stdout)
        assert answer['total_callers'] == 2
        assert any(w.get('type') == 'analysis_incomplete' for w in answer['meta']['warnings'])


def test_directory_named_calls_in_cwd(project):
    shadow = project.parent / 'calls'
    shadow.mkdir()
    (shadow / 'thing.py').write_text('def thing():\n    return 1\n', encoding='utf-8')
    verb = run('calls', '--sort=-callers', '--format', 'json', '--respect-gitignore=off')
    assert verb.returncode == 0, verb.stderr
    assert 'note: ./calls/ exists' in verb.stderr
    assert json.loads(verb.stdout)['type'] == 'calls_ranking'
    as_path = run('calls/', '--format', 'json')
    assert as_path.returncode == 0, as_path.stderr
    assert 'calls_' not in json.loads(as_path.stdout).get('type', '')


def test_generated_help_names_every_mode_and_its_exits():
    result = run('calls', '--help')
    assert result.returncode == 0, result.stderr
    for flag in ('--callers NAME', '--callees NAME', '--depth N', '--sort', '--limit N', '--builtins',
                 '--test-framework'):
        assert flag in result.stdout, flag
    # Moved (BACK-2755): the legacy modes and words have note-stage RETIREMENTS rows, so a declared noun's usage and
    # --help no longer list them as arguments; each still parses and answers with its note (conformance column 28).
    listed = [line.strip().split('  ')[0] for line in result.stdout.splitlines() if line.startswith('  -')]
    for flag in ('--target', '--root', '--rank', '--top', '--modules', '--external'):
        assert not [line for line in listed if flag in line.replace(',', ' ').split()], flag
    assert '1..5 levels to walk' in result.stdout
    assert 'Exit codes:' in result.stdout
    assert '\n  3  ' in result.stdout
    assert '\n  1  ' not in result.stdout, 'calls has no findings gate'


@pytest.mark.until_cut
def test_legacy_mcp_usage_rejection_is_a_tool_error_naming_both(project):
    pytest.importorskip('mcp')
    from reveal.mcp_server import _ToolFailure, reveal_query
    response = reveal_query(f'calls://{project.as_posix()}?target=helper&callees=serve')
    assert isinstance(response, _ToolFailure)
    assert 'target' in str(response) and 'callees' in str(response)
    answer = reveal_query(f'calls://{project.as_posix()}?target=helper')
    assert not isinstance(answer, _ToolFailure)
    assert 'Callers of: helper' in answer


# The shared ParamSpec owner gained three small pieces for this declaration.

def test_param_value_error_keeps_the_converters_message_and_others_stay_generic():
    from reveal.utils.query_parser import ParamSpec, ParamValueError

    def authored(value):
        raise ParamValueError("'x' needs a function name: x=<name>")

    def plain(value):
        raise ValueError('internal detail')

    with pytest.raises(ValueError, match="^'x' needs a function name"):
        ParamSpec('x', 'string', '', None, authored).validate(True)
    with pytest.raises(ValueError, match="^x must be a valid string, got 'v'$"):
        ParamSpec('x', 'string', '', None, plain).validate('v')


def test_an_absent_optional_choice_is_its_default_and_a_wrong_one_rejects():
    from reveal.utils.query_parser import ParamSpec, nonempty_scalar
    spec = ParamSpec('rank', 'string', '', None, nonempty_scalar, choices=('callers',))
    assert spec.validate(None) is None
    assert spec.validate('callers') == 'callers'
    with pytest.raises(ValueError, match='one of'):
        spec.validate('often')


@pytest.mark.parametrize('value', ['', '   ', 'a\x00b', True, 123, None])
def test_nonempty_scalar_rejects_non_names(value):
    from reveal.utils.query_parser import nonempty_scalar
    with pytest.raises(ValueError):
        nonempty_scalar(value)
