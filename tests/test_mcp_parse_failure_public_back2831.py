"""A parse failure of a file the caller named is public on every transport, in reveal's own words (D23, BACK-2831).

``reveal json://broken.json`` exits 3 with reveal's sentence ("broken.json is not valid JSON. Parse error at line 1,
column 2: ..."), and ``reveal metrics bad.xml`` with "analysis failed: XML parse error: ...". Over MCP both were
"Internal error executing tool": json:// raised a bare ValueError, which MCP masks (BACK-1992, BACK-2361), and metrics
of one file built an error with no authored ``analysis_failed`` warning (BACK-2786 ruling 3a). Now json:// raises
``InputParseError`` (reveal's sentence, public like ``ConfigLoadError``) and a one-file metrics failure is disclosed
through the same ``analysis_failed`` warning a directory scan uses, which ``analysis_failure_text`` gives to MCP and
the Python API alike.

BACK-2777, landed with it because public text makes the leak visible: metrics of an unreadable file printed
``str(PermissionError)``, the absolute path, on the CLI, ``api.query`` and the MCP log. It now names the path as typed.

Controls: a bare ValueError an adapter raises stays masked (D23 makes no exception type public); a clean request answers.
"""
import json
import os
import sys

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from conftest import _run_reveal_direct
from reveal import mcp_server
from reveal.utils.results import analysis_failure_text

pytestmark = pytest.mark.mcp

PREFIX = 'reveal error: '
NO_ROOT = pytest.mark.skipif(sys.platform == 'win32' or (hasattr(os, 'geteuid') and os.geteuid() == 0),
                             reason='chmod 000 does not deny reads on Windows or to root')


@pytest.fixture
def fx(tmp_path, monkeypatch):
    (tmp_path / 'bad.xml').write_text('<root', encoding='utf-8')
    (tmp_path / 'broken.json').write_text('{bad', encoding='utf-8')
    (tmp_path / 'good.json').write_text('{"answer": 42}', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def locked(fx):
    path = fx / 'locked.py'
    path.write_text('def g():\n    return 2\n', encoding='utf-8')
    path.chmod(0)
    yield path
    path.chmod(0o644)


def _registered(name):
    return mcp_server.mcp._tool_manager._tools[name].fn


def _tool_error(tool, **arguments):
    with pytest.raises(ToolError) as raised:
        _registered(tool)(**arguments)
    return str(raised.value)


def _cli(*argv):
    return _run_reveal_direct(*argv)


def _cli_json(*argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    return run.returncode, json.loads(run.stdout)


def _public(text):
    assert text.startswith(PREFIX), text
    assert 'Internal error' not in text and 'Traceback' not in text
    return text[len(PREFIX):]


# --- json:// of a malformed file ----------------------------------------------------------------------------------

def test_json_parse_failure_is_reveals_sentence_on_mcp(fx):
    _assert_json_parse_failure_is_reveals_sentence('reveal_run', {'args': ['json://broken.json']})


@pytest.mark.until_cut
def test_json_parse_failure_is_reveals_sentence_on_the_replaced_tool(fx):
    _assert_json_parse_failure_is_reveals_sentence('reveal_query', {'uri': 'json://broken.json'})


def _assert_json_parse_failure_is_reveals_sentence(tool, arguments):
    cli = _cli('json://broken.json')
    assert cli.returncode == 3
    text = _public(_tool_error(tool, **arguments))
    assert text.startswith('broken.json is not valid JSON.'), text
    assert 'Parse error at line 1, column 2' in text
    assert text in cli.stderr, (text, cli.stderr)
    assert 'ValueError' not in text and 'JSONDecodeError' not in text


def test_json_parse_failure_in_json_mode_is_the_clis_document(fx):
    code, document = _cli_json('json://broken.json')
    assert code == 3
    text = _public(_tool_error('reveal_run', args=['json://broken.json', '--format', 'json']))
    assert json.loads(text) == document


# --- metrics of one file ------------------------------------------------------------------------------------------

def test_metrics_parse_failure_is_the_authored_analysis_failed_sentence(fx):
    _assert_metrics_parse_failure_is_authored('reveal_run', {'args': ['metrics', 'bad.xml']})


@pytest.mark.until_cut
def test_metrics_parse_failure_is_authored_on_the_replaced_tool(fx):
    _assert_metrics_parse_failure_is_authored('reveal_query', {'uri': 'metrics://bad.xml'})


def _assert_metrics_parse_failure_is_authored(tool, arguments):
    code, document = _cli_json('metrics', 'bad.xml')
    assert code == 3
    authored = analysis_failure_text(document)
    assert authored and 'bad.xml' in authored and 'XML parse error' in authored, document
    assert _public(_tool_error(tool, **arguments)) == authored
    [record] = [f for w in document['meta']['warnings'] if w.get('type') == 'analysis_failed' for f in w['failures']]
    assert record['path'] == 'bad.xml' and record['reason'].startswith('XML parse error: ')


def test_metrics_directory_failure_names_the_cause_class(fx):
    (fx / 'proj').mkdir()
    (fx / 'proj' / 'ok.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    (fx / 'proj' / 'bad.xml').write_text('<root', encoding='utf-8')
    code, document = _cli_json('metrics', 'proj')
    assert code == 3
    [warning] = [w for w in document['meta']['warnings'] if w.get('type') == 'analysis_failed']
    assert '(XML parse error)' in warning['message'] and 'bad.xml' in warning['message'], warning


# --- BACK-2777: an unreadable file's path is spelled as typed --------------------------------------------------------

@NO_ROOT
def test_unreadable_file_names_the_path_as_typed_on_cli_api_and_mcp(fx, locked):
    absolute = str(locked)
    run = _cli('metrics', 'locked.py', '--format', 'json')
    assert run.returncode == 3
    assert absolute not in run.stdout and absolute not in run.stderr, run.stdout + run.stderr
    document = json.loads(run.stdout)
    assert "Permission denied: 'locked.py'" in document['error'], document['error']

    from reveal import api
    from reveal.errors import AnalysisFailedError
    with pytest.raises(AnalysisFailedError) as raised:
        api.query('metrics', 'locked.py')
    assert absolute not in str(raised.value) and 'locked.py' in str(raised.value)

    text = _public(_tool_error('reveal_run', args=['metrics', 'locked.py']))
    assert absolute not in text
    assert 'locked.py' in text and 'PermissionError' in text and 'Permission denied' not in text, text


# --- controls -----------------------------------------------------------------------------------------------------

def test_control_a_bare_value_error_from_an_adapter_stays_masked(fx, monkeypatch):
    from reveal.adapters.json.adapter import JsonAdapter

    def crash(self, *args, **kwargs):
        raise ValueError('PRIVATE_VALUE_ERROR')
    monkeypatch.setattr(JsonAdapter, 'get_structure', crash)
    text = _tool_error('reveal_run', args=['json://good.json'])
    assert text.endswith('Internal error executing tool reveal_run'), text
    assert 'PRIVATE_VALUE_ERROR' not in text


def test_control_a_clean_request_answers(fx):
    assert '42' in _registered('reveal_run')(args=['json://good.json'])
