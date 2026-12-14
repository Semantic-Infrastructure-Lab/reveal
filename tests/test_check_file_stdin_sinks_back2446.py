"""File and stdin check sinks render each requested view from one analysis."""
import io
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct as run
from reveal.rules import RuleRegistry

pytestmark = pytest.mark.component
BARE = 'def f():\n    try:\n        return 1\n    except:\n        pass\n'


@pytest.fixture
def project(tmp_path):
    (tmp_path / 'a.py').write_text(BARE + BARE.replace('def f', 'def g'), encoding='utf-8')
    (tmp_path / 'b.py').write_text('def healthy():\n    return 1\n', encoding='utf-8')
    return tmp_path


@pytest.fixture
def scans(monkeypatch):
    calls = []
    real = RuleRegistry.check_file
    def check(*args, **kwargs):
        calls.append(args[0])
        return real(*args, **kwargs)
    monkeypatch.setattr(RuleRegistry, 'check_file', check)
    return calls


def _stdin(project, monkeypatch, fmt, *extra):
    monkeypatch.setattr('sys.stdin', io.StringIO(f'{project / "b.py"}\n{project / "a.py"}\n'))
    return run('--stdin', '--check', '--select', 'B001', '--format', fmt, *extra)


@pytest.mark.parametrize('primary', ['text', 'grep', 'json'])
@pytest.mark.parametrize('sink_format', ['text', 'grep'])
def test_single_file_sink_equals_independent_primary_without_rescanning(project, tmp_path, scans, primary, sink_format):
    source = project / 'a.py'
    separate = run('check', str(source), '--select', 'B001', '--format', sink_format, '--max-items', '1')
    scans.clear()
    destination = tmp_path / 'report.out'
    result = run('check', str(source), '--select', 'B001', '--format', primary, '--max-items', '1',
                 '--output', f'{sink_format}={destination}')
    assert result.returncode == 1, result.stderr
    assert len(scans) == 1
    assert destination.read_text(encoding='utf-8') == separate.stdout
    if sink_format == 'grep':
        assert len(destination.read_text(encoding='utf-8').splitlines()) == 2


@pytest.mark.parametrize('primary', ['text', 'grep', 'json'])
def test_stdin_text_and_grep_sinks_preserve_complete_input_order(project, tmp_path, monkeypatch, scans, primary):
    expected = {fmt: _stdin(project, monkeypatch, fmt).stdout for fmt in ('text', 'grep')}
    scans.clear()
    text, grep, aggregate = (tmp_path / name for name in ('out.txt', 'out.grep', 'out.json'))
    result = _stdin(project, monkeypatch, primary, '--output', f'text={text}',
                    '--output', f'grep={grep}', '--output', f'json={aggregate}')
    assert result.returncode == 1, result.stderr
    assert len(scans) == 2
    assert text.read_text(encoding='utf-8') == expected['text']
    assert grep.read_text(encoding='utf-8') == expected['grep']
    payload = json.loads(aggregate.read_text(encoding='utf-8'))
    assert [Path(row['file']).name for row in payload['files']] == ['b.py', 'a.py']
    assert payload['summary']['total_issues'] == 2


@pytest.mark.parametrize('stdin', [False, True])
def test_failed_text_sink_keeps_other_sink_and_primary(project, tmp_path, monkeypatch, stdin):
    good, bad = tmp_path / 'ok.grep', tmp_path / 'missing' / 'bad.txt'
    options = ([] if stdin else ['--exit-zero']) + [
        '--output', f'text={bad}', '--output', f'grep={good}']
    result = (_stdin(project, monkeypatch, 'json', *options) if stdin else
              run('check', str(project / 'a.py'), '--select', 'B001', '--format', 'json', *options))
    assert result.returncode == 3, result.stderr
    assert good.read_text(encoding='utf-8').count('B001') == 2
    assert result.stderr.count('text output sink failed') == 1
    assert 'Traceback' not in result.stderr
    assert result.stdout.strip()


def test_no_sink_retains_findings_and_uncapped_grep_control(project):
    result = run('check', str(project / 'a.py'), '--select', 'B001', '--format', 'grep', '--max-items', '1')
    assert result.returncode == 1
    assert len(result.stdout.splitlines()) == 2


@pytest.mark.parametrize('uri_first', [True, False])
def test_stdin_uri_targets_with_file_sinks_are_rejected_before_analysis(project, tmp_path, monkeypatch, scans, uri_first):
    uri = f'ast://{project / "a.py"}'
    lines = [uri] if uri_first else [str(project / 'a.py'), uri]
    monkeypatch.setattr('sys.stdin', io.StringIO('\n'.join(lines) + '\n'))
    destination = tmp_path / 'out.json'
    result = run('--stdin', '--check', '--output', f'json={destination}')
    assert result.returncode == 2
    assert 'file paths only' in result.stderr
    assert result.stdout == '' and not destination.exists()
    assert scans == []


def test_no_sink_stdin_uri_keeps_its_existing_answer(project, monkeypatch):
    # A URI that stays a URI after the cut: an ast:// line retires, and a stdin line cannot spell a subcommand.
    (project / 'd.json').write_text('{"k": 1}', encoding='utf-8')
    monkeypatch.setattr('sys.stdin', io.StringIO(f'json://{project / "d.json"}\n'))
    result = run('--stdin', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['type'] == 'json_value'


def test_empty_stdin_writes_empty_streams_and_existing_empty_aggregate(tmp_path, monkeypatch, scans):
    monkeypatch.setattr('sys.stdin', io.StringIO(''))
    destinations = {fmt: tmp_path / ('empty.' + fmt) for fmt in ('text', 'grep', 'json')}
    result = run('--stdin', '--check', '--format', 'json',
                 *(value for fmt, path in destinations.items() for value in ('--output', f'{fmt}={path}')))
    assert result.returncode == 0 and result.stdout == ''
    assert scans == []
    assert destinations['text'].read_text(encoding='utf-8') == ''
    assert destinations['grep'].read_text(encoding='utf-8') == ''
    aggregate = json.loads(destinations['json'].read_text(encoding='utf-8'))
    assert aggregate['files'] == [] and aggregate['summary']['files_checked'] == 0


def _assert_provenance_mirrored(project, tmp_path, source_kind, sink_flags):
    target = project / 'a.py' if source_kind == 'file' else project
    destination = tmp_path / 'mirror.json'
    result = run('check', str(target), '--format', 'json', '--provenance', *sink_flags(destination))
    assert result.returncode == 1, result.stderr
    payload = json.loads(result.stdout)
    assert 'execution' in payload
    assert json.loads(destination.read_text(encoding='utf-8')) == payload


@pytest.mark.parametrize('source_kind', ['file', 'directory'])
def test_native_json_provenance_is_identical_in_primary_and_mirror(project, tmp_path, source_kind):
    _assert_provenance_mirrored(project, tmp_path, source_kind, lambda path: ['--output', f'json={path}'])


@pytest.mark.until_cut
@pytest.mark.parametrize('source_kind', ['file', 'directory'])
def test_also_json_mirrors_native_provenance(project, tmp_path, source_kind):
    _assert_provenance_mirrored(project, tmp_path, source_kind, lambda path: ['--also-json', str(path)])


def test_stdin_provenance_aggregate_is_frozen_once_without_per_file_schema_changes(project, tmp_path, monkeypatch):
    import reveal.checks as checks
    calls = []
    real = checks.stdin_check_artifact
    def aggregate(rows):
        calls.append(rows)
        return real(rows)
    monkeypatch.setattr(checks, 'stdin_check_artifact', aggregate)
    first, second = tmp_path / 'first.json', tmp_path / 'second.json'
    result = _stdin(project, monkeypatch, 'json', '--provenance', '--output', f'json={first}',
                    '--output', f'json={second}')
    assert result.returncode == 1, result.stderr
    assert first.read_bytes() == second.read_bytes()
    payload = json.loads(first.read_text(encoding='utf-8'))
    assert 'execution' in payload
    assert all('execution' not in row for row in payload['files'])
    assert len(calls) == 1


@pytest.mark.parametrize('content, options', [
    ('# Generated by a code generator\n' + BARE, ['--select', 'B001']),
    (BARE + BARE.replace('def f', 'def g'), ['--select', 'B001', '--max-items', '1', '--snippets', 'off']),
    (BARE, ['--select', 'B001', '--severity', 'critical']),
    ('x = (\n', ['--select', 'B001']),
])
def test_file_views_preserve_generation_cuts_severity_and_source_disclosures(project, tmp_path, scans, content, options):
    source = project / 'a.py'
    source.write_text(content, encoding='utf-8')
    separate = {fmt: run('check', str(source), '--format', fmt, *options) for fmt in ('text', 'grep', 'json')}
    scans.clear()
    destinations = {fmt: tmp_path / ('view.' + fmt) for fmt in separate}
    result = run('check', str(source), '--format', 'json', *options,
                 *(value for fmt, path in destinations.items() for value in ('--output', f'{fmt}={path}')))
    assert len(scans) == 1
    assert result.returncode == separate['json'].returncode
    assert result.stderr == separate['json'].stderr
    assert all(path.read_text(encoding='utf-8') == separate[fmt].stdout for fmt, path in destinations.items())


def test_each_stdin_destination_is_written_once_and_all_failures_are_disclosed(project, tmp_path, monkeypatch):
    import reveal.checks as checks
    calls = []
    real = checks.write_text_artifact
    def write(path, body):
        calls.append(path)
        return real(path, body)
    monkeypatch.setattr(checks, 'write_text_artifact', write)
    bad_text, bad_json, good = tmp_path / 'missing' / 'text', tmp_path / 'missing' / 'json', tmp_path / 'ok.grep'
    result = _stdin(project, monkeypatch, 'json', '--output', f'text={bad_text}',
                    '--output', f'json={bad_json}', '--output', f'grep={good}')
    assert result.returncode == 3
    assert calls == [str(bad_text), str(bad_json), str(good)]
    assert result.stderr.count('text output sink failed') == 1
    assert result.stderr.count('Requested JSON artifact failed') == 1
    assert good.read_text(encoding='utf-8').count('B001') == 2
    frames = json.JSONDecoder()
    remaining = result.stdout.strip()
    for _ in range(2):
        payload, offset = frames.raw_decode(remaining)
        assert 'output_errors' not in payload.get('meta', {})
        remaining = remaining[offset:].strip()
    assert not remaining
