"""A page changes rows, never aggregates over the filtered statistics population."""
import json
import re

import pytest

from conftest import _run_reveal_direct
from reveal.api import query
from reveal import mcp_server


@pytest.fixture
def project(tmp_path):
    for i in range(4):
        (tmp_path / f'f{i}.py').write_text(
            f'def f{i}(x):\n' + ''.join('    if x: x -= 1\n' for _ in range(i)) + '    return x\n', encoding='utf-8')
    return tmp_path


def ask(project, controls):
    """``limit=1&sort=-lines&lines>=3`` as the metrics noun's keywords; a comparison is a ``where`` term."""
    words, where = {}, []
    for part in controls.split('&'):
        name, has_value, value = part.partition('=')
        if name in ('limit', 'offset', 'sort', 'detail'):
            words[name] = value
        else:
            where.append(part)
    if where:
        words['where'] = where
    return query('metrics', project.as_posix(), **words)


def ask_uri(project, controls):
    return query(f'metrics://{project.as_posix()}?{controls}')


@pytest.mark.parametrize('controls', ['limit=1', 'limit=2', 'limit=2&offset=1', 'limit=0&offset=2',
                                     'limit=1&sort=-lines', 'limit=1&detail=summary'])
def test_paging_preserves_whole_summary(project, controls):
    whole = ask(project, 'limit=0')
    page = ask(project, controls)
    assert whole['summary']['total_files'] == 4
    assert whole['summary']['total_functions'] == 4
    assert page['summary'] == whole['summary']
    if 'detail=summary' in controls:
        assert 'files' not in page
    else:
        assert len(page['files']) < 4


@pytest.mark.parametrize('filter_', ['lines>=3', 'lines>2'])
def test_filters_change_population_before_aggregation(project, filter_):
    whole = ask(project, filter_ + '&limit=0')
    page = ask(project, filter_ + '&limit=1&offset=1&sort=-lines')
    assert whole['summary']['total_files'] == 3
    assert page['summary'] == whole['summary']
    assert len(page['files']) == 1
    assert page['population'] == {'summary': 'filtered_analyzed_files', 'analyzed_files': 4,
                                  'filtered_files': 3, 'displayed_files': 1}
    assert page['total_matches'] == 3 and page['displayed_results'] == 1


def test_cli_and_mcp_have_same_aggregates(project):
    expected = ask(project, 'limit=0')['summary']
    argv = ['metrics', str(project), '--limit', '1', '--format', 'json']
    result = _run_reveal_direct(*argv)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['summary'] == expected
    result = json.loads(mcp_server.reveal_run([*argv, '--provenance']))
    assert result['summary'] == expected


@pytest.mark.until_cut
def test_uri_generated_cli_and_mcp_have_same_aggregates(project):
    expected = ask_uri(project, 'limit=0')['summary']
    result = _run_reveal_direct(f'metrics://{project.as_posix()}?limit=1', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['summary'] == expected
    result = json.loads(mcp_server.reveal_query(f'metrics://{project.as_posix()}?limit=1', provenance=True))
    assert result['summary'] == expected


@pytest.mark.until_cut
def test_legacy_api_mixed_control_is_not_an_extra_file_filter(project):
    expected = ask_uri(project, 'min_lines=3&limit=0')['summary']
    assert ask_uri(project, 'code-only=false&lines>2&limit=1')['summary'] == expected


def test_summary_only_does_not_claim_to_display_a_file_page(project):
    answer = ask(project, 'limit=1&offset=1&detail=summary')
    assert answer['population']['displayed_files'] == 0 and 'files' not in answer
    assert 'displayed_results' not in answer
    assert not [w for w in answer.get('meta', {}).get('warnings', []) if w.get('field') == 'files']


@pytest.mark.parametrize('flags', [[], ['--limit', '2', '--offset', '1', '--sort=-lines'],
                                  ['--where', 'lines>=999'], ['--detail', 'summary']])
def test_text_display_claim_matches_rendered_file_rows(project, flags):
    """BACK-2628: a JSON page is not proof that its rows reached the text sink."""
    argv = ('metrics', str(project), *flags)
    text = _run_reveal_direct(*argv)
    machine = _run_reveal_direct(*argv, '--format', 'json')
    assert text.returncode == machine.returncode == 0, (text.stderr, machine.stderr)
    answer = json.loads(machine.stdout)
    claimed = re.search(r'(\d+) file rows displayed', text.stdout)
    assert claimed, text.stdout
    rendered = re.findall(r'^  (f\d\.py) \| lines=(\d+) \| complexity=([\d.]+)',
                          text.stdout, re.MULTILINE)
    assert int(claimed.group(1)) == len(rendered), text.stdout
    expected = [(row['file'], str(row['lines']['total']), f"{row['complexity']['average']:.2f}")
                for row in answer.get('files', [])]
    assert rendered == expected, text.stdout
    assert len(rendered) == answer['population']['displayed_files']
