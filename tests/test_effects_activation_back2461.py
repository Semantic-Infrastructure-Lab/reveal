"""Approved effects modes preserve existing source-based answers and controls.

The legacy flags (--sideeffects, --fanout, --statewrites, --boundary) retire: each parity check against them (``_same``)
runs until the cut. What the parity was the only check on (the rows a selection route, the empty element and the TSX
smoke answer) is pinned on the current spelling, with the values the current spelling answers today.
"""
import json
from pathlib import PurePosixPath

import pytest

from conftest import _run_reveal_direct, invalid_request_document
from test_conformance_matrix import EXPECTED, LANGUAGES, _sample_path
from test_nav_traversal_consumer_back2025 import discovery_fault
from test_nav_traversal_loss_back2025 import fault
from test_transitive_walk_back2098 import twins

pytestmark = pytest.mark.component

MODES = [('--sideeffects', ()), ('--fanout', ('--in-loops',)), ('--statewrites', ('--state',))]


def _without_legacy_correction(answer, old):
    meta = answer['meta']
    notes = [w for w in meta.get('warnings', []) if w.get('type') == 'retired_spelling']
    assert len(notes) == 1 and notes[0]['field'] == 'flag:' + old
    meta['warnings'] = [w for w in meta['warnings'] if w not in notes]
    return answer


def _run(path, element, *flags):
    return _run_reveal_direct(path, *([element] if element else []), *flags)


def _same(path, element, old, new, extra=(), old_extra=None):
    # old_extra: the legacy request's own modifiers when they differ (--fanout --depth N is --nesting-depth N, D1).
    for fmt in ('json', 'text'):
        before = _run(path, element, old, *(extra if old_extra is None else old_extra), '--format', fmt)
        after = _run(path, element, '--view', 'effects', *new, *extra, '--format', fmt)
        assert before.returncode == after.returncode == 0, (before.stderr, after.stderr)
        if fmt == 'json':
            canonical = json.loads(after.stdout)
            assert not any(w.get('type') == 'retired_spelling' for w in canonical['meta'].get('warnings', []))
            assert _without_legacy_correction(json.loads(before.stdout), old) == canonical
        else:
            assert before.stdout == after.stdout
        from reveal.cli.invocation import RETIREMENTS
        correction = f"note: {RETIREMENTS['flag:' + old].text}\n"
        # Said once: in the JSON answer's meta.warnings, or on stderr after a text answer (BACK-2659).
        assert before.stderr.count(correction) == (0 if fmt == 'json' else 1)
        assert before.stderr.replace(correction, '', 1) == after.stderr
        assert 'deprecated' not in after.stderr


def _facts(path, element, new, extra=()):
    """(from_line, to_line, rows) of the current spelling's JSON answer, after both formats exit 0."""
    argv = ('--view', 'effects', *new, *extra)
    assert _run(path, element, *argv).returncode == 0
    result = _run(path, element, *argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)
    rows = [(row['line_start'], [(e['kind'], e['line']) for e in row['effects']]) if 'effects' in row
            else (row['kind'], row['line']) for row in answer['findings']]
    return answer['meta']['from_line'], answer['meta']['to_line'], rows


@pytest.mark.until_cut
@pytest.mark.parametrize('language', LANGUAGES)
@pytest.mark.parametrize('old,new', MODES)
def test_conformance_modes_preserve_complete_answers(language, old, new):
    expected = EXPECTED[language]
    element = expected['entry_function'] if old == '--sideeffects' else expected['batch_element']
    _same(_sample_path(language), element, old, new)


@pytest.mark.parametrize('language', LANGUAGES)
@pytest.mark.parametrize('old,new', MODES)
def test_conformance_modes_answer_the_independent_truth(language, old, new):
    expected = EXPECTED[language]
    element = expected['entry_function'] if old == '--sideeffects' else expected['batch_element']
    path = _sample_path(language)
    result = _run(path, element, '--view', 'effects', *new, '--format', 'json')
    assert result.returncode == 0, result.stderr
    rows = json.loads(result.stdout)['findings']
    if old == '--fanout':
        assert len(rows) == 1
        rows = rows[0]['effects']
    truth = expected[{'--sideeffects': 'sideeffects', '--fanout': 'fanout_effects', '--statewrites': 'statewrites'}[old]]
    assert [{'kind': row['kind'], 'line': row['line']} for row in rows] == truth


@pytest.fixture
def project(tmp_path):
    (tmp_path / 'root.py').write_text(
        'import logging\nimport left\nimport right\nstate = {}\n'
        'def entry(items):\n    logging.info("own")\n    state["x"] = 1\n'
        '    for item in items:\n        for other in items:\n            logging.info(item)\n'
        '    left.send()\n    right.send()\n'
        'def empty():\n    return 1\n', encoding='utf-8')
    (tmp_path / 'left.py').write_text('import requests\ndef send():\n    requests.get("same")\n    finish()\n'
                                      'def finish():\n    logging.info("deep")\n', encoding='utf-8')
    (tmp_path / 'right.py').write_text('import requests\ndef send():\n    requests.get("same")\n', encoding='utf-8')
    return tmp_path / 'root.py'


SELECTIONS = [('entry', ()), ('entry', ('--range', '6-10')), (':6-10', ()), (None, ())]
SELECTED_LINES = {('entry', ()): (5, 12), ('entry', ('--range', '6-10')): (6, 10), (':6-10', ()): (6, 10),
                  (None, ()): (1, 14)}
# The rows each mode answers on the project fixture, established by running the current spelling.
MODE_ROWS = {'--sideeffects': [('log', 6), ('log', 10)], '--fanout': [(8, [('log', 10)]), (9, [('log', 10)])],
             '--statewrites': [('global', 7)]}


@pytest.mark.until_cut
@pytest.mark.parametrize('old,new', MODES)
@pytest.mark.parametrize('element,extra', SELECTIONS)
def test_selection_routes_keep_complete_answer(project, old, new, element, extra):
    _same(project, element, old, new, extra)


@pytest.mark.parametrize('old,new', MODES)
@pytest.mark.parametrize('element,extra', SELECTIONS)
def test_selection_routes_answer_their_rows(project, old, new, element, extra):
    rows = MODE_ROWS[old]
    if old == '--statewrites' and element is None:
        rows = [('global', 4), *rows]  # the whole file: the module-level state = {} too
    assert _facts(project, element, new, extra) == (*SELECTED_LINES[element, extra], rows)


@pytest.mark.until_cut
@pytest.mark.parametrize('depth', [None, 1, 8])
def test_legacy_loop_depth_keeps_nested_groups_and_pruning(project, depth):
    legacy = () if depth is None else ('--depth', str(depth))
    extra = () if depth is None else ('--nesting-depth', str(depth))
    _same(project, 'entry', '--fanout', ('--in-loops',), extra, old_extra=legacy)


@pytest.mark.parametrize('depth', [None, 1, 8])
def test_loop_depth_keeps_nested_groups_and_pruning(project, depth):
    extra = () if depth is None else ('--nesting-depth', str(depth))
    result = _run(project, 'entry', '--view', 'effects', '--in-loops', *extra, '--format', 'json')
    data = json.loads(result.stdout)
    assert data['meta']['depth'] == (3 if depth is None else depth)
    assert len(data['findings']) == (1 if depth == 1 else 2)
    assert data['meta']['depth_limited'] == (depth == 1)


@pytest.mark.until_cut
@pytest.mark.parametrize('depth', [None, 1, 2, 5])
def test_legacy_transitive_preserves_sources_and_breadth_order(project, depth):
    _same(project, 'entry', '--sideeffects', (), ('--transitive',) + (() if depth is None else ('--depth', str(depth))))


@pytest.mark.parametrize('depth', [None, 1, 2, 5])
def test_transitive_preserves_sources_and_breadth_order(project, depth):
    extra = ('--transitive',) + (() if depth is None else ('--depth', str(depth)))
    data = json.loads(_run(project, 'entry', '--view', 'effects', *extra, '--format', 'json').stdout)
    children = [row for row in data['findings'] if row.get('hop', 0) > 0]
    assert [(PurePosixPath(row['file']).name, row['line'], row['hop']) for row in children] == [
        ('left.py', 3, 1), ('right.py', 3, 1)] + ([] if depth == 1 else [('left.py', 6, 2)])
    assert all('file' not in row for row in data['findings'] if row['hop'] == 0)


# Since BACK-2627 the element declarations refuse these with the binder's messages, naming the controls (D2: no
# per-noun wording): a modifier the answer does not read, a requirement unmet, two values of the one view control.
@pytest.mark.parametrize('flags,diagnostic', [
    (('--in-loops',), 'effects'), (('--state',), 'effects'),
    (('--effects', '--in-loops', '--state'), 'state'),
    (('--effects', '--in-loops', '--transitive'), 'transitive'),
    (('--effects', '--state', '--transitive'), 'transitive'),
    (('--effects', '--depth', '1'), 'depth'),
    (('--effects', '--state', '--depth', '1'), 'depth'),
    *((('--effects', '--transitive', '--depth', value), 'depth') for value in ('0', '-1', '6', '1.5')),
    *((('--effects', '--in-loops', '--depth', value), 'depth') for value in ('0', '-1')),
    *((('--effects', flag), 'conflicting spellings') for flag in ('--boundary', '--flow')),
])
def test_invalid_requests_are_usage_errors_before_analysis(project, flags, diagnostic):
    result = _run(project, 'entry', *flags, '--format', 'json')
    assert result.returncode == 2
    assert invalid_request_document(result) is not None  # the refusal's document, no answer (BACK-2756)
    assert diagnostic in result.stderr


@pytest.mark.parametrize('old,new', MODES)
def test_empty_is_success(project, old, new):
    assert _facts(project, 'empty', new) == (13, 14, [])


@pytest.mark.until_cut
@pytest.mark.parametrize('old,new', MODES)
def test_empty_is_success_and_legacy_names_report_one_correction(project, old, new):
    _same(project, 'empty', old, new)
    result = _run(project, 'empty', old, '--format', 'json')
    notes = [w for w in json.loads(result.stdout)['meta']['warnings'] if w['type'] == 'retired_spelling']
    assert len(notes) == 1 and notes[0]['old'] == old
    assert '--view effects' in notes[0]['replacement']
    assert result.stderr.count('deprecated') == 0  # the JSON carries it (BACK-2659)


def test_boundary_depth_reaches_the_hop_it_names(project):
    result = _run(project, 'entry', '--view', 'boundary', '--transitive', '--depth', '2', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert any(row.get('hop') == 2 for row in json.loads(result.stdout)['findings'])
    refused = _run(project, 'entry', '--view', 'boundary', '--transitive', '--depth', '0', '--format', 'json')
    assert refused.returncode == 2 and json.loads(refused.stdout)['error'] == 'depth must be 1..5, got 0'


@pytest.mark.until_cut  # --boundary (flag:--boundary)
def test_legacy_boundary_depth_reaches_the_hop_it_names(project):
    # --depth 0 meant the default 2 on the legacy flag until BACK-2793; it exits 2 now, and 2 is spelled 2
    result = _run(project, 'entry', '--boundary', '--transitive', '--depth', '2', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert any(row.get('hop') == 2 for row in json.loads(result.stdout)['findings'])
    refused = _run(project, 'entry', '--boundary', '--transitive', '--depth', '0', '--format', 'json')
    assert refused.returncode == 2 and json.loads(refused.stdout)['error'] == 'depth must be 1..5, got 0'


def test_new_transitive_keeps_discovery_loss_warning(project, discovery_fault):
    blocked = project.parent / 'blocked'
    blocked.mkdir()
    (blocked / 'hidden.py').write_text('def hidden():\n    return 1\n', encoding='utf-8')
    discovery_fault['denied'][blocked] = blocked
    result = _run(project, 'entry', '--view', 'effects', '--transitive', '--format', 'json')
    assert any('directory enumeration(s) failed' in note for note in json.loads(result.stdout)['warnings'])


def _tsx(tmp_path):
    path = tmp_path / 'sample.tsx'
    path.write_text('function work(items) { for (const item of items) { console.log(item); } this.value = 1; }\n', encoding='utf-8')
    return path


@pytest.mark.until_cut
def test_tsx_is_only_a_mode_preservation_smoke(tmp_path):
    path = _tsx(tmp_path)
    for old, new in MODES:
        _same(path, 'work', old, new)


def test_tsx_modes_answer_their_rows(tmp_path):
    path = _tsx(tmp_path)
    rows = {'--sideeffects': [('log', 1)], '--fanout': [(1, [('log', 1)])], '--statewrites': [('field', 1)]}
    for old, new in MODES:
        assert _facts(path, 'work', new) == (1, 1, rows[old]), old


@pytest.mark.until_cut
def test_legacy_transitive_matches_under_discovery_loss_ambiguity_and_file_loss(project, discovery_fault, fault, twins):
    blocked = project.parent / 'blocked'
    blocked.mkdir()
    (blocked / 'hidden.py').write_text('def hidden():\n    return 1\n', encoding='utf-8')
    discovery_fault['denied'][blocked] = blocked
    unreadable = project.parent / 'unreadable.py'
    unreadable.write_text('def unrelated():\n    return 1\n', encoding='utf-8')
    fault['unreadable'] = unreadable.resolve()
    _same(project, 'entry', '--sideeffects', (), ('--transitive',))
    _same(twins / 'root_amb.py', 'run_amb', '--sideeffects', (), ('--transitive',))


def test_new_transitive_keeps_ambiguity_with_no_guessed_effects(twins):
    path = twins / 'root_amb.py'
    data = json.loads(_run(path, 'run_amb', '--view', 'effects', '--transitive', '--format', 'json').stdout)
    assert data['findings'] == []
    assert any('ambiguous' in note for note in data['warnings'])


def test_new_transitive_keeps_file_analysis_loss(project, fault):
    unreadable = project.parent / 'unreadable.py'
    unreadable.write_text('def unrelated():\n    return 1\n', encoding='utf-8')
    fault['unreadable'] = unreadable.resolve()
    data = json.loads(_run(project, 'entry', '--view', 'effects', '--transitive', '--format', 'json').stdout)
    assert any('could not be analyzed' in note for note in data['warnings'])


@pytest.mark.parametrize('extra', [('--meta',), ('--check',), ('--head', '1'), ('--tail', '0'),
                                  ('--grep', 'logging'), ('--name', 'entry'), ('--sort', 'name'), ('--type', 'function')])
def test_new_effects_reject_preempting_or_unused_views(project, extra):
    result = _run(project, None, '--effects', *extra, '--format', 'json')
    assert result.returncode == 2, (result.stdout, result.stderr)
    assert invalid_request_document(result) is not None  # the refusal's document, no answer (BACK-2756)
    assert extra[0].lstrip('-') in result.stderr  # named by the declarations' refusal (BACK-2627 D3/U1)
    if extra[0] in ('--head', '--tail'):
        assert 'range' in result.stderr  # the controls this answer reads


def test_new_effects_reject_directory_view_without_changing_legacy(project):
    rejected = _run(project.parent, None, '--effects', '--in-loops', '--format', 'json')
    assert rejected.returncode == 2, (rejected.stdout, rejected.stderr)
    assert invalid_request_document(rejected) is not None and 'file' in rejected.stderr  # BACK-2756
    legacy = _run(project.parent, None, '--fanout', '--format', 'json')
    assert legacy.returncode == 2  # BACK-2627 E13: a directory refuses every element view


def test_direct_handle_file_rejects_effects_when_show_meta_preempts(project):
    from reveal.cli.defaults import _default_args
    from reveal.errors import NavRequestValidationError
    from reveal.file_handler import handle_file

    with pytest.raises(NavRequestValidationError, match='--meta'):
        handle_file(str(project), 'entry', True, 'json', _default_args(effects=True))


@pytest.mark.parametrize('extra', [('--extract', 'domains'), ('--check-acl',), ('--validate-nginx-acme',),
                                  ('--global-audit',), ('--check-conflicts',), ('--cpanel-certs',), ('--diagnose',)])
def test_new_effects_reject_nginx_views_that_preempt_analysis(tmp_path, extra):
    path = tmp_path / 'nginx.conf'
    path.write_text('events {}\nhttp { server { listen 80; } }\n', encoding='utf-8')
    result = _run(path, None, '--effects', *extra)
    assert result.returncode == 2, (result.stdout, result.stderr)
    assert result.stdout == '' and extra[0] in result.stderr and 'unsupported control' in result.stderr


def test_new_effects_reject_frontmatter_schema_view(tmp_path):
    path, schema = tmp_path / 'guide.md', tmp_path / 'schema.json'
    path.write_text('---\ntitle: Example\n---\n# Example\n', encoding='utf-8')
    schema.write_text('{"name": "Example", "required_fields": ["title"]}', encoding='utf-8')
    result = _run(path, None, '--effects', '--validate-schema', str(schema), '--format', 'json')
    assert result.returncode == 2, (result.stdout, result.stderr)
    assert invalid_request_document(result) is not None and '--validate-schema' in result.stderr  # BACK-2756


@pytest.mark.parametrize('flag', ['--show-ast', pytest.param('--capabilities', marks=pytest.mark.until_cut),
                                  pytest.param('--explain-file', marks=pytest.mark.until_cut), '--decorator-stats'])
def test_new_effects_reject_early_special_modes(project, flag):
    result = _run(project, None, '--effects', flag)
    assert result.returncode == 2, (result.stdout, result.stderr)
    assert result.stdout == '' and '--effects' in result.stderr


@pytest.mark.parametrize('target', ['ast', 'help', 'list'])
def test_new_effects_require_a_file_target_instead_of_uri_or_batch(project, tmp_path, target):
    if target == 'ast':
        path = 'ast://' + str(project)
    elif target == 'help':
        path = 'help://quick'
    else:
        listing = tmp_path / 'targets.txt'
        listing.write_text(str(project) + '\n', encoding='utf-8')
        path = '@' + str(listing)
    result = _run(path, None, '--effects', '--format', 'json')
    assert result.returncode == 2, (result.stdout, result.stderr)
    if target in ('ast', 'help'):
        # After a declared URI the noun's parser reads the flags (BACK-2673; help is declared since BACK-2773): --effects
        # is not one of the noun's, so it is refused with the invalid-request document naming it, as
        # ``reveal ast PATH --effects`` is.
        assert "unsupported control '--effects'" in json.loads(result.stdout)['error']
        return
    assert result.stdout == '' and '--effects' in result.stderr


@pytest.mark.until_cut  # --languages (flag:--languages); help://languages refuses --effects as help://quick does
def test_new_effects_reject_pathless_discovery(project):
    discovery = _run_reveal_direct('--effects', '--languages', '--format', 'json')
    assert discovery.returncode == 2 and discovery.stdout == '' and '--effects' in discovery.stderr


def test_new_effects_reject_stdin(project):
    from conftest import _run_reveal_in

    batch = _run_reveal_in(project.parent, '--effects', '--stdin', stdin=str(project) + '\n')
    assert batch.returncode == 2 and batch.stdout == '' and '--effects' in batch.stderr


def test_new_effects_are_not_a_subcommand_analysis(project):
    result = _run_reveal_direct('check', str(project), '--effects', '--format', 'json')
    assert result.returncode == 2 and '--effects' in result.stderr
    assert '--effects' in json.loads(result.stdout)['error']  # the invalid-request document (BACK-2808)
