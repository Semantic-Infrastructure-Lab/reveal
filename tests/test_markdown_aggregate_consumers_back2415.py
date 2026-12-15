"""Independent aggregate answers and loss evidence through real consumers."""
import errno
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import _run_reveal_direct as run
from conftest import without_request_notes
from failed_answers import answered, failed_query
from reveal import api
from reveal.errors import RequestValidationError
from reveal.adapters.markdown import MarkdownQueryAdapter
from test_mcp_expected_errors_back1992 import _run, _text

pytestmark = pytest.mark.component


AGGREGATE = {'view': 'aggregate', 'field': 'kind'}  # ``?aggregate=kind``
# The narrowing a case adds: Markdown's flags and api.query's keywords (``?body-contains=`` is ``--match``).
NARROW = {'': ((), {}), 'where=kind=hidden': (('--where', 'kind=hidden'), {'where': 'kind=hidden'}),
          'match=needle': (('--match', 'needle'), {'match': 'needle'}),
          'limit=-1': (('--limit', '-1'), {'limit': -1}), 'offset=bad': (('--offset', 'bad'), {'offset': 'bad'})}


def _argv(root, narrow=''):
    """``reveal markdown ROOT --view aggregate --field kind`` plus the case's flags, as the CLI's words."""
    return ['markdown', root.as_posix(), '--view', 'aggregate', '--field', 'kind', *NARROW[narrow][0]]


def _args(root, narrow=''):
    """The same request as api.query's arguments."""
    return ('markdown', root.as_posix()), {**AGGREGATE, **NARROW[narrow][1]}


def _query(root, narrow=''):
    args, keywords = _args(root, narrow)
    return api.query(*args, **keywords)


def _counts(answer, expected):
    assert answer['type'] == 'markdown_aggregate'
    assert tuple(answer['analysis'][key] for key in (
        'candidate_files', 'analyzed_files', 'failed_files', 'discovery_failures')) == expected


def _values(answer):
    return {row['value']: row['count'] for row in answer['aggregate']}


# (flags, api.query keywords) of each Markdown answer, the old ?query each replaces in the id
SPELLINGS = [
    pytest.param(('--view', 'aggregate', '--field', 'kind'), AGGREGATE, id='aggregate=kind'),
    pytest.param(('--match', 'needle'), {'match': 'needle'}, id='body-contains=needle'),
    pytest.param(('--view', 'links'), {'view': 'links'}, id='link-graph'),
    pytest.param(('--view', 'lint'), {'view': 'lint'}, id='lint'),
    pytest.param(('--backlinks', 'good.md'), {'backlinks': 'good.md'}, id='backlinks=good.md'),
]


@pytest.fixture
def relative_docs(tmp_path, monkeypatch):
    root = tmp_path / 'docs'
    root.mkdir()
    (root / 'good.md').write_text('---\nkind: guide\n---\nneedle\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)


@pytest.mark.parametrize('flags, keywords', SPELLINGS)
def test_markdown_api_preserves_requested_relative_source_spelling(relative_docs, flags, keywords):
    answer = api.query('markdown', './docs', **keywords)
    assert answer['source'] == './docs'
    response = run('markdown', './docs', *flags, '--format', 'json')
    assert response.returncode == 0, response.stderr
    assert json.loads(response.stdout) == answer


def test_markdown_match_without_a_term_is_an_invalid_request(relative_docs):
    """No term is an invalid request (an empty one since BACK-2736)."""
    with pytest.raises(RequestValidationError, match='--match needs a term'):
        api.query('markdown', './docs', match='')
    response = run('markdown', './docs', '--match', '', '--format', 'json')
    assert response.returncode == 2 and '--match needs a term' in response.stderr


@pytest.mark.until_cut
@pytest.mark.parametrize('query', [
    'aggregate=kind', 'body-contains=needle', 'link-graph', 'lint',
    'backlinks=good.md', 'body-contains=', 'body-contains',
])
def test_markdown_uri_api_preserves_requested_relative_source_spelling(relative_docs, query):
    request = 'markdown://./docs?' + query
    if query in ('body-contains', 'body-contains='):  # no term: an invalid request (an empty one since BACK-2736)
        with pytest.raises(RequestValidationError):
            api.query(request)
        assert run(request, '--format', 'json').returncode == 2
        return
    answer = api.query(request)
    assert answer['source'] == './docs'
    response = run(request, '--format', 'json')
    assert response.returncode == 0, response.stderr
    assert without_request_notes(json.loads(response.stdout)) == without_request_notes(answer)  # each says its own form's note (BACK-2716)


@pytest.mark.parametrize('good,bad,narrow,counts,matched,missing,values,code', [
    (b'---\nkind: guide\n---\nneedle\n', b'caf\xe9\n', '', (2, 1, 1, 0), 1, 0, {'guide': 1}, 3),
    (None, b'caf\xe9\n', '', (1, 0, 1, 0), 0, 0, {}, 3),
    (b'plain\n', None, '', (1, 1, 0, 0), 1, 1, {}, 0),
    (b'---\nkind: [\n---\n', None, '', (1, 1, 0, 0), 1, 1, {}, 0),
    (None, None, '', (0, 0, 0, 0), 0, 0, {}, 0),
    (b'---\nkind: guide\n---\n', b'caf\xe9\n', 'where=kind=hidden', (2, 1, 1, 0), 0, 0, {}, 3),
    (b'other\n', b'caf\xe9\n', 'match=needle', (2, 1, 1, 0), 0, 0, {}, 3),
    (b'---\nkind: [guide, reference]\n---\nneedle\n', None, 'match=needle',
     (1, 1, 0, 0), 1, 0, {'guide': 1, 'reference': 1}, 0),
])
def test_api_and_cli_keep_aggregate_source_decisions(
        tmp_path, good, bad, narrow, counts, matched, missing, values, code):
    for name, content in [('good.md', good), ('bad.md', bad)]:
        if content is not None:
            (tmp_path / name).write_bytes(content)
    args, keywords = _args(tmp_path, narrow)
    answer, failed = answered(*args, **keywords)
    assert failed == (counts[1] == 0 and code == 3)  # nothing analyzed: a failed answer the API raises (BACK-2788)
    assert (answer['matched_files'], answer['files_missing_field']) == (matched, missing)
    assert _values(answer) == values
    _counts(answer, counts)
    response = run(*_argv(tmp_path, narrow), '--format', 'json')
    assert response.returncode == code, (response.stdout, response.stderr)
    assert json.loads(response.stdout) == answer
    warnings = answer.get('meta', {}).get('warnings', [])
    assert any(w['type'] == 'unreadable_files' for w in warnings) is (bad is not None)


@pytest.mark.parametrize('content,matched,missing,values', [
    ('No frontmatter\n', 1, 1, {}),
    ('---\nkind: [\n---\n', 1, 1, {}),
    ('---\nkind: [guide, reference]\n---\n', 1, 0, {'guide': 1, 'reference': 1}),
])
def test_existing_healthy_frontmatter_meanings_survive(tmp_path, content, matched, missing, values):
    (tmp_path / 'good.md').write_text(content, encoding='utf-8')
    response = run(*_argv(tmp_path), '--format', 'json')
    assert response.returncode == 0
    answer = json.loads(response.stdout)
    assert answer['matched_files'] == matched and answer['files_missing_field'] == missing
    assert _values(answer) == values


@pytest.mark.parametrize('output', ['text', 'json'])
def test_subprocess_cli_preserves_partial_counts_and_failure_exit(tmp_path, output):
    (tmp_path / 'good.md').write_text('---\nkind: guide\n---\n', encoding='utf-8')
    (tmp_path / 'bad.md').write_bytes(b'caf\xe9\n')
    response = subprocess.run(
        [sys.executable, '-m', 'reveal', *_argv(tmp_path), '--format', output],
        env={**os.environ, 'REVEAL_DISK_CACHE': '0'}, capture_output=True,
        text=True, encoding='utf-8', timeout=30)
    assert response.returncode == 3
    assert 'guide' in response.stdout and 'Traceback' not in response.stderr
    if output == 'json':
        answer = json.loads(response.stdout)
        assert (answer['matched_files'], answer['files_missing_field']) == (1, 0)
        _counts(answer, (2, 1, 1, 0))


@pytest.mark.parametrize('output', ['text', 'grep', 'json'])
def test_io_denial_is_visible_without_incidental_read_logs(tmp_path, monkeypatch, output):
    (tmp_path / 'good.md').write_text('---\nkind: guide\n---\n', encoding='utf-8')
    denied = tmp_path / 'denied.md'
    denied.write_text('---\nkind: hidden\n---\n', encoding='utf-8')
    original = Path.read_text
    reached = []

    def read(path, *args, **kwargs):
        if path == denied:
            reached.append(path)
            raise PermissionError(errno.EACCES, 'PUBLIC_AGGREGATE_DENIED', str(path))
        return original(path, *args, **kwargs)

    with monkeypatch.context() as context:
        context.setattr(Path, 'read_text', read)
        response = run(*_argv(tmp_path), '--format', output)
    assert reached and response.returncode == 3
    assert 'denied.md' in response.stdout + response.stderr
    assert 'could not be read' in response.stdout + response.stderr
    if output == 'json':
        answer = json.loads(response.stdout)
        _counts(answer, (2, 1, 1, 0))
        assert _values(answer) == {'guide': 1}
    elif output == 'grep':
        assert 'could not be read' in response.stderr
    else:
        assert 'could not be read' in response.stdout
    restored = _query(tmp_path)
    _counts(restored, (2, 2, 0, 0))
    assert _values(restored) == {'guide': 1, 'hidden': 1}


@pytest.mark.parametrize('healthy', [False, True])
def test_discovery_loss_is_not_a_clean_empty_population(tmp_path, monkeypatch, healthy):
    import reveal.utils.path_utils as paths

    if healthy:
        (tmp_path / 'good.md').write_text('No frontmatter\n', encoding='utf-8')
    original = paths.os.walk

    def walked(top, *args, **kwargs):
        if Path(top).resolve() == tmp_path.resolve():
            callback = kwargs.get('onerror')
            if callback:
                callback(PermissionError(errno.EACCES, 'PUBLIC_DISCOVERY_DENIED',
                                         str(tmp_path / 'hidden')))
        yield from original(top, *args, **kwargs)

    monkeypatch.setattr(paths.os, 'walk', walked)
    args, keywords = _args(tmp_path)
    answer = (api.query if healthy else failed_query)(*args, **keywords)  # nothing analyzed: failed (BACK-2788)
    _counts(answer, (int(healthy), int(healthy), 0, 1))
    assert answer['files_missing_field'] == int(healthy)
    assert run(*_argv(tmp_path), '--format', 'json').returncode == 3


@pytest.mark.parametrize('narrow', ['limit=-1', 'offset=bad'])
def test_invalid_aggregate_controls_are_usage_failures(tmp_path, narrow):
    response = run(*_argv(tmp_path, narrow), '--format', 'json')
    assert response.returncode == 2
    assert json.loads(response.stdout)['type'] == 'markdown_aggregate'
    with pytest.raises(ValueError):
        _query(tmp_path, narrow)


@pytest.mark.parametrize('kind,exception', [('missing', FileNotFoundError), ('file', ValueError)])
def test_invalid_resources_keep_aggregate_identity(tmp_path, kind, exception):
    resource = tmp_path / 'resource.md'
    if kind == 'file':
        resource.write_text('plain\n', encoding='utf-8')
    response = run(*_argv(resource), '--format', 'json')
    assert response.returncode == 2
    assert json.loads(response.stdout)['type'] == 'markdown_aggregate'
    with pytest.raises(exception):
        _query(resource)


def test_projection_and_output_failure_keep_source_policy(tmp_path):
    (tmp_path / 'good.md').write_text('---\nkind: guide\n---\n', encoding='utf-8')
    bad = tmp_path / 'bad.md'
    bad.write_bytes(b'caf\xe9\n')
    projected = run(*_argv(tmp_path), '--format', 'json', '--fields', 'aggregate')
    assert projected.returncode == 3
    assert _values(json.loads(projected.stdout)) == {'guide': 1}
    bad.unlink()
    artifact = tmp_path / 'answer.json'
    emitted = run(*_argv(tmp_path), '--output', f'json={artifact}')
    assert emitted.returncode == 0
    assert _values(json.loads(artifact.read_text(encoding='utf-8'))) == {'guide': 1}
    failed = run(*_argv(tmp_path), '--output', f'json={tmp_path}')
    assert failed.returncode == 3 and 'guide' in failed.stdout
    primary = run(*_argv(tmp_path), '--format', 'json', '--output', f'json={tmp_path}')
    assert primary.returncode == 3
    answer = json.loads(primary.stdout)
    assert answer['meta']['output_errors'][0]['code'] == 'artifact_write_failed'
    assert primary.stderr.count('Requested JSON artifact failed') == 1
    assert _values(answer) == {'guide': 1}


@pytest.mark.parametrize('mode', ['missing_analysis', 'success', 'decline', 'request'])
def test_postprocessing_cannot_erase_or_forge_source_proof(tmp_path, monkeypatch, mode):
    (tmp_path / 'good.md').write_text('---\nkind: guide\n---\n', encoding='utf-8')
    (tmp_path / 'bad.md').write_bytes(b'caf\xe9\n')

    def processed(self, answer, args):
        answer['meta'] = {'warnings': [], 'errors': []}
        if mode == 'missing_analysis':
            answer.pop('analysis', None)
        elif mode == 'success':
            answer['analysis'] = dict(candidate_files=2, analyzed_files=2,
                                      failed_files=0, discovery_failures=0)
        elif mode == 'decline':
            answer['applicable'] = False
        else:
            answer['error'] = 'PRIVATE_FORGED_REQUEST'
            answer['meta']['errors'] = [{'code': 'invalid_request', 'message': 'PRIVATE_FORGED_REQUEST'}]
        return answer

    monkeypatch.setattr(MarkdownQueryAdapter, 'post_process', processed, raising=False)
    response = run(*_argv(tmp_path), '--format', 'json')
    assert response.returncode == 3
    answer = json.loads(response.stdout)
    assert any(e['code'] == 'invalid_adapter_answer' for e in answer['meta']['errors'])


@pytest.mark.mcp
@pytest.mark.parametrize('provenance', [False, True])
def test_registered_sdk_partial_failed_empty_and_fresh_repair(tmp_path, provenance):
    good, bad = tmp_path / 'good.md', tmp_path / 'bad.md'
    good.write_text('---\nkind: guide\n---\n', encoding='utf-8')
    bad.write_bytes(b'caf\xe9\n')

    async def scenario(client):
        # reveal_query(uri, provenance=True) is reveal_run's command line with --format json --provenance
        async def request(narrow=''):
            return await client.call_tool('reveal_run', {
                'args': _argv(tmp_path, narrow) + (['--format', 'json', '--provenance'] if provenance else [])})

        partial = await request()
        assert not partial.is_error
        assert 'guide' in _text(partial) and 'incomplete' in _text(partial).lower()
        if provenance:
            answer, _ = json.JSONDecoder().raw_decode(_text(partial))
            _counts(answer, (2, 1, 1, 0))
            assert answer['files_missing_field'] == 0
        no_match = await request('where=kind=hidden')
        assert not no_match.is_error and 'incomplete' in _text(no_match).lower()
        good.unlink()
        failed = await request()
        assert failed.is_error and _text(failed).strip()
        bad.write_text('No frontmatter\n', encoding='utf-8')
        healthy_missing = await request()
        assert not healthy_missing.is_error and 'incomplete' not in _text(healthy_missing).lower()
        bad.write_text('---\nkind: restored\n---\n', encoding='utf-8')
        restored = await request()
        assert not restored.is_error and 'restored' in _text(restored)
        bad.unlink()
        assert not (await request()).is_error
        rejected = await request('limit=-1')
        assert rejected.is_error and 'limit must be >= 0' in _text(rejected)

    _run(tmp_path, scenario)


@pytest.mark.mcp
@pytest.mark.parametrize('provenance', [False, True])
def test_sdk_read_loss_recovery_and_unexpected_failure_privacy(tmp_path, provenance):
    path = tmp_path / 'denied.md'
    path.write_text('---\nkind: hidden\n---\n', encoding='utf-8')
    marker = tmp_path / 'deny'
    code = '''
from pathlib import Path
import os
from reveal import mcp_server
from reveal.adapters.markdown import MarkdownQueryAdapter
from reveal.adapters.markdown.renderer import MarkdownRenderer
from reveal.utils import json_utils
original = Path.read_text
original_walk = os.walk
original_render = MarkdownRenderer.render_structure
original_json = json_utils.print_json_result
marker = Path(MARKER)
def read(path, *args, **kwargs):
    if path.name == 'denied.md' and marker.exists() and marker.read_bytes() == b'deny':
        raise PermissionError(13, 'PUBLIC_AGGREGATE_DENIED', str(path))
    return original(path, *args, **kwargs)
def walked(top, *args, **kwargs):
    if Path(top) == marker.parent and marker.exists() and marker.read_bytes() == b'scan':
        callback = kwargs.get('onerror')
        if callback:
            callback(PermissionError(13, 'PUBLIC_DISCOVERY_DENIED', str(marker.parent / 'hidden')))
    yield from original_walk(top, *args, **kwargs)
def render(result, *args, **kwargs):
    if marker.exists() and marker.read_bytes() == b'output':
        raise PermissionError(13, 'PUBLIC_AGGREGATE_OUTPUT_DENIED')
    return original_render(result, *args, **kwargs)
def print_json(result, *args, **kwargs):
    if marker.exists() and marker.read_bytes() == b'output':
        raise PermissionError(13, 'PUBLIC_AGGREGATE_OUTPUT_DENIED')
    return original_json(result, *args, **kwargs)
def processed(self, result, args):
    if marker.exists() and marker.read_bytes() == b'crash':
        raise RuntimeError('PRIVATE_AGGREGATE_CRASH')
    return result
Path.read_text = read
os.walk = walked
MarkdownQueryAdapter.post_process = processed
MarkdownRenderer.render_structure = staticmethod(render)
json_utils.print_json_result = print_json
mcp_server.main()
'''.replace('MARKER', repr(str(marker)))

    async def scenario(client):
        async def request():
            return await client.call_tool('reveal_run', {
                'args': _argv(tmp_path) + (['--format', 'json', '--provenance'] if provenance else [])})
        assert not (await request()).is_error
        marker.write_bytes(b'deny')
        denied = await request()
        assert denied.is_error
        marker.unlink()
        assert 'hidden' in _text(await request())
        marker.write_bytes(b'scan')
        discovery = await request()
        assert not discovery.is_error and 'incomplete' in _text(discovery).lower()
        assert 'hidden' in _text(discovery)
        marker.write_bytes(b'output')
        output = await request()
        assert output.is_error and _text(output).strip()
        marker.write_bytes(b'crash')
        failed = await request()
        assert failed.is_error
        assert 'PRIVATE_AGGREGATE_CRASH' not in _text(failed)
        assert 'Internal error' in _text(failed)
        marker.unlink()
        assert not (await request()).is_error

    _run(tmp_path, scenario, code)
