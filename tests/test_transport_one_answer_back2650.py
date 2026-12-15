"""One answer on every transport (BACK-2650, BACK-2657, BACK-2325 note #17).

A directory holding one good file, one Python syntax error and one invalid notebook is a
partial-input answer (exit 3) on every noun below. The CLI's JSON is the answer: MCP returns
exactly that JSON (never with stderr appended after it), every diagnostic the CLI prints on
stderr is already in that JSON, the JSON itself says the answer is incomplete (MCP has no exit
code; file sinks and batches lose it too), and a ``--stdin`` batch exits with the most severe
outcome of its requests instead of 0.
"""
import asyncio
import json
import os
import subprocess
import sys

import pytest

from tests.conftest import _run_reveal_in, without_request_notes

pytestmark = [pytest.mark.cli]

NOUNS = [
    ('ast', ('--where', 'complexity>0')),
    ('metrics', ()),
    ('calls', ('--callers', 'target')),
    ('imports', ()),
]
# BACK-2657's request: a retired spelling, whose replaced-by note rides in meta.warnings, not as text.
RETIRED_MCP_URI = ('calls', '?rank=callers')
FIXTURE_FILES = ('b.py', 'bad.ipynb')


@pytest.fixture(scope='module')
def degraded(tmp_path_factory):
    root = tmp_path_factory.mktemp('degraded')
    (root / 'a.py').write_text('def target():\n    return 1\n\n\ndef caller():\n    return target()\n',
                               encoding='utf-8')
    (root / 'b.py').write_text('from a import target\n\n\ndef c():\n    return target()\n\n\n'
                               'def broken(:\n    pass\n\n\ndef d():\n    return target()\n', encoding='utf-8')
    (root / 'bad.ipynb').write_text('{not json', encoding='utf-8')
    return root


def _uri(noun, query, root):
    return f'{noun}://{root.as_posix()}{query}'


def _argv(noun, flags, root):
    return [noun, root.as_posix(), *flags]


def _line(noun, flags, root):
    """The request as one ``--stdin`` command line."""
    return ' '.join(_argv(noun, flags, root))


def _cli(*argv, stdin=None):
    """The real process: stderr as a terminal shows it, logging handlers included."""
    env = {**os.environ, 'REVEAL_DISK_CACHE': '0'}
    return subprocess.run([sys.executable, '-m', 'reveal', *argv], capture_output=True, text=True,
                          encoding='utf-8', input=stdin, env=env)


def _answer(document):
    """The answer without the per-invocation provenance manifest and the URI request's note (each differs by transport:
    the command line, and the request spelled in the transport's own form, BACK-2716)."""
    return {key: value for key, value in without_request_notes(document).items() if key != 'execution'}


@pytest.mark.mcp
@pytest.mark.parametrize('noun,flags', NOUNS)
def test_mcp_json_is_exactly_the_cli_json(degraded, noun, flags):
    from reveal import mcp_server
    argv = [*_argv(noun, flags, degraded), '--format', 'json', '--provenance']
    cli = _cli(*argv)
    assert cli.returncode == 3, cli.stderr
    tool_text = mcp_server.reveal_run(argv)
    assert '[stderr:' not in tool_text and '[note:' not in tool_text
    assert _answer(json.loads(tool_text)) == _answer(json.loads(cli.stdout))


@pytest.mark.mcp
@pytest.mark.until_cut  # calls:// and ?rank= retire, and reveal_query with them
def test_mcp_json_is_exactly_the_cli_json_for_a_retired_spelling(degraded):
    from reveal import mcp_server
    uri = _uri(*RETIRED_MCP_URI, degraded)
    cli = _cli(uri, '--format', 'json', '--provenance')
    assert cli.returncode == 3, cli.stderr
    tool_text = mcp_server.reveal_query(uri, provenance=True)
    assert '[stderr:' not in tool_text and '[note:' not in tool_text
    assert _answer(json.loads(tool_text)) == _answer(json.loads(cli.stdout))


def _states_cause(cause, message):
    """A syntax error's wording differs between the two Python parsers metrics reads with (tree-sitter
    for statistics, ``ast`` inside its quality rules), so for a parse failure the JSON states the class."""
    if 'syntax' in cause.lower():
        return any(word in message for word in ('syntax', 'did not parse'))
    return cause[:20] in message


@pytest.mark.parametrize('noun,flags', NOUNS)
def test_every_stderr_diagnostic_is_in_the_json(degraded, noun, flags):
    """Dropping the stderr append is a fix only if nothing it carried is lost (BACK-1998): each diagnostic the text
    answer prints on stderr is in the JSON answer, whose own stderr is empty."""
    cli = _cli(*_argv(noun, flags, degraded), '--format', 'json')
    assert cli.returncode == 3
    assert not [line for line in cli.stderr.splitlines() if any(name in line for name in FIXTURE_FILES)], cli.stderr
    warnings = json.loads(cli.stdout)['meta']['warnings']
    text = _cli(*_argv(noun, flags, degraded))
    assert text.returncode == 3
    named = [line for line in text.stderr.splitlines() if any(name in line for name in FIXTURE_FILES)]
    assert bool(named) == (noun != 'imports'), text.stderr  # imports names its failed files in its answer only
    for line in named:
        name = next(name for name in FIXTURE_FILES if name in line)
        cause = line.rsplit(f'{name}: ', 1)[-1].strip()
        entries = [w for w in warnings if name in json.dumps(w)]
        assert entries, (line, warnings)
        assert any(_states_cause(cause, w['message']) for w in entries), (line, entries)


def test_metrics_json_names_the_failed_file_and_cause(degraded):
    """Metrics said only '2 file(s) did not parse cleanly'; which file, and why, reached stderr alone."""
    result = _run_reveal_in(degraded, 'metrics', degraded.as_posix(), '--format', 'json')
    assert result.returncode == 3
    entry = next(w for w in json.loads(result.stdout)['meta']['warnings'] if w['type'] == 'parse_recovered')
    assert 'b.py' in entry['files']
    assert 'b.py' in entry['message']


@pytest.mark.parametrize('noun,flags', NOUNS)
def test_an_incomplete_answer_says_so_in_its_json(degraded, noun, flags):
    result = _run_reveal_in(degraded, *_argv(noun, flags, degraded), '--format', 'json')
    assert result.returncode == 3
    kinds = [w['type'] for w in json.loads(result.stdout)['meta']['warnings']]
    assert kinds.count('analysis_incomplete') == 1, kinds


@pytest.mark.parametrize('noun,flags', NOUNS)
def test_stdin_batch_exits_like_the_direct_request(degraded, noun, flags):
    direct = _run_reveal_in(degraded, *_argv(noun, flags, degraded), '--format', 'json')
    piped = _run_reveal_in(degraded, '--stdin', '--format', 'json', stdin=_line(noun, flags, degraded) + '\n')
    assert direct.returncode == 3
    assert piped.returncode == direct.returncode, piped.stderr
    assert json.loads(piped.stdout) == json.loads(direct.stdout)


def test_stdin_batch_takes_the_most_severe_outcome(degraded, tmp_path):
    clean = tmp_path / 'clean'
    clean.mkdir()
    (clean / 'ok.py').write_text('def ok():\n    return 1\n', encoding='utf-8')
    first, last = _line('ast', (), clean), _line('ast', (), clean)
    assert _run_reveal_in(tmp_path, '--stdin', stdin=f'{first}\n{last}\n').returncode == 0  # control: clean alone
    lines = f'{first}\n{_line("ast", ("--where", "complexity>0"), degraded)}\n{last}\n'
    assert _run_reveal_in(tmp_path, '--stdin', stdin=lines).returncode == 3


@pytest.mark.until_cut  # --batch aggregates URIs only, and calls:// retires (claude:// keeps the incomplete case)
def test_stdin_aggregate_batch_counts_an_incomplete_answer(degraded):
    piped = _run_reveal_in(degraded, '--stdin', '--batch', '--format', 'json',
                           stdin=_uri('calls', '?callers=target', degraded) + '\n')
    assert piped.returncode == 3, piped.stdout
    assert json.loads(piped.stdout)['results'][0]['status'] == 'incomplete'


@pytest.mark.mcp
def test_metrics_text_answer_over_mcp_names_the_failed_file(degraded):
    from reveal import mcp_server
    text = mcp_server.reveal_run(['metrics', degraded.as_posix()])
    assert 'b.py' in text and 'syntax the parser could not read' in text


@pytest.mark.mcp
@pytest.mark.component
def test_real_stdio_session_returns_parseable_json_per_noun(degraded, tmp_path):
    pytest.importorskip('mcp')
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    seen = {}

    async def exercise():
        params = StdioServerParameters(command=sys.executable, args=['-m', 'reveal.mcp_server'],
                                       env={**os.environ, 'REVEAL_DISK_CACHE': '0'})
        with (tmp_path / 'server-stderr.txt').open('w', encoding='utf-8') as errlog:
            async with stdio_client(params, errlog=errlog) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    for noun, flags in NOUNS:
                        result = await session.call_tool('reveal_run', {'args': [
                            *_argv(noun, flags, degraded), '--format', 'json', '--provenance']})
                        assert not result.is_error, noun
                        # The first block is the CLI's JSON exactly (and the only one, BACK-2659).
                        seen[noun] = json.loads(result.content[0].text)

    asyncio.run(asyncio.wait_for(exercise(), timeout=180))
    for noun, document in seen.items():
        assert 'analysis_incomplete' in [w['type'] for w in document['meta']['warnings']], noun


@pytest.mark.mcp
@pytest.mark.component
def test_real_stdio_session_answers_config_problems_in_one_block(tmp_path):
    """BACK-2659: a config warning that rode in the second block (stderr) is in the JSON, so the result is
    one block; a request with no config problem stays one block without it. A missing REVEAL_CONFIG file
    fails the request (BACK-2677): one error block naming the file, never a second stderr block."""
    pytest.importorskip('mcp')
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    clean = tmp_path / 'clean'
    clean.mkdir()
    (clean / 'ok.py').write_text('def ok():\n    return 1\n', encoding='utf-8')
    warned = tmp_path / 'warned'
    warned.mkdir()
    (warned / 'ok.py').write_text('def ok():\n    return 1\n', encoding='utf-8')
    (warned / '.reveal.yaml').write_text('root: true\nbogus_setting: 1\n', encoding='utf-8')
    seen = {}

    async def exercise(label, extra, root=clean):
        env = {key: value for key, value in os.environ.items() if not key.startswith('REVEAL_')}
        env.update(REVEAL_DISK_CACHE='0', XDG_CONFIG_HOME=str(tmp_path / 'xdg'), **extra)
        params = StdioServerParameters(command=sys.executable, args=['-m', 'reveal.mcp_server'], env=env)
        with (tmp_path / f'server-stderr-{label}.txt').open('w', encoding='utf-8') as errlog:
            async with stdio_client(params, errlog=errlog) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    for noun, flags in (('ast', ()), ('metrics', ()), ('calls', ('--callers', 'ok'))):
                        result = await session.call_tool('reveal_run', {'args': [
                            *_argv(noun, flags, root), '--format', 'json', '--provenance']})
                        assert result.is_error == (label == 'missing'), noun
                        seen[label, noun] = [block.text for block in result.content]

    asyncio.run(asyncio.wait_for(exercise('missing', {'REVEAL_CONFIG': str(tmp_path / 'nope.yaml')}), timeout=180))
    asyncio.run(asyncio.wait_for(exercise('warned', {}, warned), timeout=180))
    asyncio.run(asyncio.wait_for(exercise('valid', {}), timeout=180))
    for (label, noun), blocks in seen.items():
        assert len(blocks) == 1, (label, noun, blocks[1:])
        if label == 'missing':  # the JSON answer is the error document (Transports row)
            document = json.loads(blocks[0].partition('reveal error: ')[2])
            assert document['error'].startswith('REVEAL_CONFIG names'), (noun, document)
            assert document['error'].count('nope.yaml') == 1, (noun, document)
            continue
        codes = [w.get('code') for w in json.loads(blocks[0])['meta']['warnings'] if w.get('type') == 'config_warning']
        assert codes == (['config_schema_invalid'] if label == 'warned' else []), (label, noun)
