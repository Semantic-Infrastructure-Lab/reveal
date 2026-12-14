"""A parameter that names a target exits 2 when the target matches nothing (surface plan, rule 9; BACK-2161).

Driven from the declared parameter specs: every spec that says it names a file is run with a value
that matches nothing, in both spellings. imports://<dir>?importers=<name> used to resolve the name
against the requested directory only, so a name that missed fell through to the directory summary
and printed a clean zero with exit 0.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal.cli.invocation import COMMANDS, RETIREMENTS, param_scheme
from reveal.cli.routing.declared import declared_adapter_class

# Parameters that name a target by this project's own convention; each must declare what it names, so
# a new one cannot be added without joining the no-match check.
TARGET_PARAM_NAMES = frozenset({'importers', 'imports', 'callers', 'callees'})


def target_specs():
    for noun in sorted(COMMANDS):
        cls = declared_adapter_class(noun)
        for spec in getattr(cls, 'PARAM_SPECS', ()):
            yield noun, spec


NO_GITIGNORE = ['--respect-gitignore', 'off']


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    root = tmp_path / 'proj'
    (root / 'pkg').mkdir(parents=True)
    (root / 'pyproject.toml').write_text('[project]\nname = "proj"\n', encoding='utf-8')
    (root / 'pkg' / '__init__.py').write_text('', encoding='utf-8')
    (root / 'pkg' / 'a.py').write_text('X = 1\n', encoding='utf-8')
    (root / 'pkg' / 'b.py').write_text('from pkg import a\n', encoding='utf-8')
    (root / 'pkg' / 'c.py').write_text('from pkg import a\n', encoding='utf-8')
    return root


def test_every_target_naming_parameter_declares_what_it_names():
    # A boolean switch names nothing (Overview's imports on|off, BACK-2622), whatever its name.
    undeclared = [f'{noun}:{spec.name}' for noun, spec in target_specs()
                  if spec.name in TARGET_PARAM_NAMES and spec.names is None and spec.type != 'boolean']
    assert not undeclared, f'declare ParamSpec(names=...) on {undeclared}'


def _file_specs():
    declared = [(noun, spec) for noun, spec in target_specs() if spec.names == 'file']
    assert declared, 'no spec declares names="file"'
    return declared


def _assert_matched_no_file(bogus, argv):
    result = _run_reveal_direct(*argv, *NO_GITIGNORE, '--format', 'json')
    assert result.returncode == 2, (argv, result.stdout, result.stderr)
    assert bogus in result.stderr
    assert 'matched no file' in result.stderr


@pytest.mark.parametrize('bogus', ['nope.py', 'pkg/nope.py', 'pkg.a'])
def test_a_file_target_that_matches_nothing_exits_2(project, bogus):
    for noun, spec in _file_specs():
        _assert_matched_no_file(bogus, [noun, 'proj/pkg', f'--{spec.name}', bogus])


@pytest.mark.until_cut
@pytest.mark.parametrize('bogus', ['nope.py', 'pkg/nope.py', 'pkg.a'])
def test_a_query_string_file_target_that_matches_nothing_exits_2(project, bogus):
    for noun, spec in _file_specs():
        _assert_matched_no_file(bogus, [f'{noun}://proj/pkg?{spec.name}={bogus}'])


def _importers(*request):
    out = _run_reveal_direct(*request, *NO_GITIGNORE, '--format', 'json')
    assert out.returncode == 0, (out.stdout, out.stderr)
    return sorted(row['file'] for row in json.loads(out.stdout)['importers'])


SPELLINGS_OF_A = ('a.py', 'pkg/a.py', 'proj/pkg/a.py')


def test_all_spellings_of_one_file_give_the_same_importers(project):
    """Relative to the requested directory, and relative to the scan root: the same file, one answer."""
    answers = [_importers('imports', 'proj/pkg', '--importers', named) for named in SPELLINGS_OF_A]
    assert all(answer == answers[0] for answer in answers) and len(answers[0]) == 2


@pytest.mark.until_cut
def test_all_query_string_spellings_of_one_file_give_the_same_importers(project):
    answers = [_importers(f'imports://proj/pkg?importers={named}') for named in SPELLINGS_OF_A]
    assert all(answer == answers[0] for answer in answers) and len(answers[0]) == 2


def test_a_real_file_with_no_importers_is_still_a_zero(project):
    """Negative control: the file exists and nothing imports it, so the clean zero stays honest."""
    assert _importers('imports', 'proj/pkg', '--importers', 'b.py') == []


@pytest.mark.until_cut
def test_a_query_string_file_with_no_importers_is_still_a_zero(project):
    out = _run_reveal_direct('imports://proj/pkg?importers=b.py', *NO_GITIGNORE, '--format', 'json')
    assert out.returncode == 0
    assert json.loads(out.stdout)['importers'] == []


KNOWN_GAPS: dict = {}


def _symbol_rows():
    for noun, param in sorted({(n, s.name) for n, s in target_specs() if s.names == 'symbol'}):
        gap = KNOWN_GAPS.get((noun, param))
        yield pytest.param(noun, param, marks=pytest.mark.xfail(strict=True, reason=gap) if gap else ())


def _current_symbol_rows():
    """The rows whose parameter keeps a flag past the cut (calls ?root= does not)."""
    return [row for row in _symbol_rows()
            if f'param:{param_scheme(row.values[0])}.{row.values[1]}' not in RETIREMENTS]


@pytest.mark.parametrize('noun,param', _current_symbol_rows())
def test_a_symbol_target_that_matches_nothing_exits_2(project, noun, param):
    """The contract already held for calls; this pins it so the declaration cannot drift from it."""
    result = _run_reveal_direct(noun, 'proj', f'--{param}', 'no_such_symbol_zz', *NO_GITIGNORE, '--format', 'json')
    assert result.returncode == 2, (noun, param, result.stdout, result.stderr)
    assert 'no_such_symbol_zz' in result.stderr


@pytest.mark.until_cut
@pytest.mark.parametrize('noun,param', list(_symbol_rows()))
def test_a_query_string_symbol_target_that_matches_nothing_exits_2(project, noun, param):
    result = _run_reveal_direct(f'{noun}://proj?{param}=no_such_symbol_zz', *NO_GITIGNORE, '--format', 'json')
    assert result.returncode == 2, (noun, param, result.stdout, result.stderr)


def test_a_defined_function_with_no_callees_is_still_a_zero(project):
    """Negative control (BACK-2167): a walk from a defined name that calls nothing is a zero, not a miss."""
    (project / 'pkg' / 'leaf.py').write_text('def leaf():\n    return 1\n', encoding='utf-8')
    out = _run_reveal_direct('calls', 'proj', '--callees', 'leaf', '--depth', '2', *NO_GITIGNORE, '--format', 'json')
    assert out.returncode == 0, (out.stdout, out.stderr)
    document = json.loads(out.stdout)
    assert document['matches'] and not any(match.get('calls') for match in document['matches'])


@pytest.mark.until_cut
def test_a_defined_root_with_no_calls_is_still_a_zero(project):
    """Negative control (BACK-2167): the retired calls ?root= alias exits 2 only for an absent name."""
    (project / 'pkg' / 'leaf.py').write_text('def leaf():\n    return 1\n', encoding='utf-8')
    out = _run_reveal_direct('calls://proj?root=leaf', *NO_GITIGNORE, '--format', 'json')
    assert out.returncode == 0, (out.stdout, out.stderr)
    assert json.loads(out.stdout)['total_edges'] == 0


def _assert_importer_without_a_manifest(tmp_path, monkeypatch, argv):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'src').mkdir()
    (tmp_path / 'src/storage.py').write_text('VALUE = 1\n', encoding='utf-8')
    (tmp_path / 'src/app.py').write_text('import storage\n', encoding='utf-8')
    out = _run_reveal_direct(*argv, '--format', 'json')
    assert out.returncode == 0, (out.stdout, out.stderr)
    assert [r['file'] for r in json.loads(out.stdout)['importers']] == ['app.py']


@pytest.mark.parametrize('named', ['storage.py', 'src/storage.py'])
def test_cwd_and_requested_spellings_without_a_manifest(tmp_path, monkeypatch, named):
    _assert_importer_without_a_manifest(tmp_path, monkeypatch, ['imports', 'src', '--importers', named])


@pytest.mark.until_cut
@pytest.mark.parametrize('named', ['storage.py', 'src/storage.py'])
def test_cwd_and_requested_query_string_spellings_without_a_manifest(tmp_path, monkeypatch, named):
    _assert_importer_without_a_manifest(tmp_path, monkeypatch, [f'imports://src/?importers={named}'])


def _assert_importers_ambiguous(project, argv):
    (project / 'pkg/proj/pkg').mkdir(parents=True)
    (project / 'pkg/proj/pkg/a.py').write_text('X = 2\n', encoding='utf-8')
    out = _run_reveal_direct(*argv)
    assert out.returncode == 2, (out.stdout, out.stderr)
    assert 'ambiguous' in out.stderr
    assert 'proj/pkg/a.py and a.py' in out.stderr


def test_cwd_and_requested_candidates_are_ambiguous(project):
    _assert_importers_ambiguous(project, ['imports', 'proj/pkg', '--importers', 'proj/pkg/a.py'])


@pytest.mark.until_cut
def test_cwd_and_requested_query_string_candidates_are_ambiguous(project):
    _assert_importers_ambiguous(project, ['imports://proj/pkg?importers=proj/pkg/a.py'])


def test_cwd_candidate_outside_scan_root_does_not_shadow_target(project, tmp_path):
    (tmp_path / 'a.py').write_text('X = 2\n', encoding='utf-8')
    out = _run_reveal_direct('imports', 'proj/pkg', '--importers', 'a.py', '--format', 'json')
    assert out.returncode == 0, (out.stdout, out.stderr)
    assert len(json.loads(out.stdout)['importers']) == 2


def test_missing_target_error_names_requested_directory(project):
    out = _run_reveal_direct('imports', 'proj/pkg', '--importers', 'absent.py')
    assert out.returncode == 2
    assert 'requested directory (proj/pkg)' in out.stderr


@pytest.mark.parametrize('named', ['leaf.py', 'pkg/leaf.py', 'proj/pkg/leaf.py'])
def test_calls_file_qualified_symbol_accepts_each_spelling(project, named):
    (project / 'pkg/leaf.py').write_text('def leaf():\n    return print(1)\n', encoding='utf-8')
    out = _run_reveal_direct('calls', 'proj/pkg', '--callees', f'{named}:leaf', '--format', 'json')
    assert out.returncode == 0, (out.stdout, out.stderr)
    assert len(json.loads(out.stdout)['matches']) == 1


def _assert_backlink(project, argv):
    (project / 'pkg/target.md').write_text('# Target\n', encoding='utf-8')
    (project / 'pkg/source.md').write_text('[Target](target.md)\n', encoding='utf-8')
    out = _run_reveal_direct(*argv, '--format', 'json')
    assert out.returncode == 0, (out.stdout, out.stderr)
    assert json.loads(out.stdout)['linked_by'] == ['pkg/source.md']


BACKLINK_SPELLINGS = ['target.md', 'pkg/target.md', 'proj/pkg/target.md']


@pytest.mark.parametrize('named', BACKLINK_SPELLINGS)
def test_markdown_backlinks_accepts_each_spelling(project, named):
    _assert_backlink(project, ['markdown', 'proj', '--backlinks', named])


@pytest.mark.until_cut
@pytest.mark.parametrize('named', BACKLINK_SPELLINGS)
def test_markdown_query_string_backlinks_accepts_each_spelling(project, named):
    _assert_backlink(project, [f'markdown://proj/?backlinks={named}'])


def _assert_two_candidates_rejected(project, noun, argv):
    (project / 'pkg/proj/pkg').mkdir(parents=True)
    if noun.startswith('calls'):
        for name in ('pkg/leaf.py', 'pkg/proj/pkg/leaf.py'):
            (project / name).write_text('def leaf():\n    return print(1)\n', encoding='utf-8')
    else:
        for name in ('pkg/target.md', 'pkg/proj/pkg/target.md'):
            (project / name).write_text('# Target\n', encoding='utf-8')
    out = _run_reveal_direct(*argv)
    assert out.returncode == 2, (out.stdout, out.stderr)
    assert 'ambiguous' in out.stderr
    assert 'proj/pkg/' in out.stderr and ' and ' in out.stderr


@pytest.mark.parametrize('noun,argv', [
    ('calls', ['calls', 'proj/pkg', '--callees', 'proj/pkg/leaf.py:leaf']),
    ('markdown', ['markdown', 'proj/pkg', '--backlinks', 'proj/pkg/target.md']),
], ids=['calls', 'markdown'])
def test_file_qualified_controls_reject_two_distinct_path_candidates(project, noun, argv):
    _assert_two_candidates_rejected(project, noun, argv)


@pytest.mark.until_cut
@pytest.mark.parametrize('noun,argv', [
    ('calls-root', ['calls://proj/pkg?root=proj/pkg/leaf.py:leaf']),
    ('markdown', ['markdown://proj/pkg?backlinks=proj/pkg/target.md']),
], ids=['calls-root', 'markdown'])
def test_file_qualified_query_strings_reject_two_distinct_path_candidates(project, noun, argv):
    _assert_two_candidates_rejected(project, noun, argv)
