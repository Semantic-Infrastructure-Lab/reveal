"""MCP gives a failed analysis (the CLI's exit 3) as a tool error in reveal's own words (BACK-2786, ruling 3a).

``reveal ast bad.xml`` exits 3: its JSON carries one ``analysis_failed`` warning whose authored ``message`` names the
file and the class of its cause. Over a registered MCP call, ``reveal_run`` and ``reveal_query`` said "Internal error
executing tool": the answer has no authored public diagnostic, so the server masked it, and the text it logged (and a
direct Python call returned) was the Python repr of the warnings list. The tool error is now the text the Python API
raises for the same answer (``results.analysis_failure_text``), and in JSON mode the CLI's JSON document exactly
(COMMAND_MODEL "Transports").

Called through the registered tool functions (what a client reaches, ``_raise_if_tool_failure`` included). Controls:
the path read keeps its own public text (``reveal_structure``, the parser's reason, BACK-2762); a clean request
answers. Ruling 3a kept ``json://`` of a malformed file and ``metrics`` of one file masked; D23 made them public
(BACK-2831, which holds the masked-crash control).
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


@pytest.fixture
def fx(tmp_path, monkeypatch):
    (tmp_path / 'bad.xml').write_text('<root', encoding='utf-8')
    (tmp_path / 'broken.json').write_text('{bad', encoding='utf-8')
    (tmp_path / 'proj').mkdir()
    (tmp_path / 'proj' / 'app.py').write_text('def main():\n    return 1\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _registered(name):
    return mcp_server.mcp._tool_manager._tools[name].fn


def _cli_json(*argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    return run.returncode, json.loads(run.stdout)


def _tool_error(tool, **arguments):
    with pytest.raises(ToolError) as raised:
        _registered(tool)(**arguments)
    return str(raised.value)


def _assert_authored(text, document):
    expected = analysis_failure_text(document)
    assert expected, document
    assert 'Internal error' not in text
    assert text == PREFIX + expected
    assert '[{' not in text and "'type':" not in text


def _assert_tool_error_is_the_clis_sentence(tool, arguments, cli):
    code, document = _cli_json(*cli)
    assert code == 3
    _assert_authored(_tool_error(tool, **arguments), document)


def test_a_failed_analysis_is_a_tool_error_with_reveals_own_sentence(fx):
    _assert_tool_error_is_the_clis_sentence('reveal_run', {'args': ['ast', 'bad.xml']}, ('ast', 'bad.xml'))


def test_in_json_mode_the_tool_error_is_the_clis_json_document(fx):
    code, document = _cli_json('ast', 'bad.xml')
    assert code == 3
    text = _tool_error('reveal_run', args=['ast', 'bad.xml', '--format', 'json'])
    assert text.startswith(PREFIX), text
    assert json.loads(text[len(PREFIX):]) == document


@pytest.mark.skipif(sys.platform == 'win32', reason='chmod 000 does not deny reads on Windows')
def test_an_unreadable_file_names_its_cause_class_not_the_os_text(fx):
    if hasattr(os, 'geteuid') and os.geteuid() == 0:
        pytest.skip('root reads a chmod 000 file')
    locked = fx / 'proj' / 'locked.py'
    locked.write_text('def g():\n    return 2\n', encoding='utf-8')
    locked.chmod(0)
    try:
        code, document = _cli_json('calls', 'proj', '--callers', 'main')
        assert code == 3
        # app.py was read, so this is an incomplete answer, not a failure (COMMAND_MODEL 'Total loss', BACK-3019);
        # its warning names locked.py by its cause class, never the OS text with the absolute path.
        text = _registered('reveal_run')(args=['calls', 'proj', '--callers', 'main'])
        assert not isinstance(text, Exception) and 'Internal error' not in text
        assert 'locked.py' in text and 'PermissionError' in text and str(fx) not in text
        locked.unlink()
        (fx / 'proj' / 'app.py').chmod(0)
        code, document = _cli_json('calls', 'proj', '--callers', 'main')
        assert code == 3
        # Nothing readable: total loss, a tool error in reveal's own words (BACK-3020).
        failed = _tool_error('reveal_run', args=['calls', 'proj', '--callers', 'main'])
    finally:
        if locked.exists():
            locked.chmod(0o644)
        (fx / 'proj' / 'app.py').chmod(0o644)
    _assert_authored(failed, document)
    assert 'PermissionError' in failed and 'Permission denied' not in failed


def test_a_direct_call_returns_the_same_sentence_as_a_public_failure(fx):
    _, document = _cli_json('ast', 'bad.xml')
    result = mcp_server.reveal_run(['ast', 'bad.xml'])
    assert getattr(result, 'public', None) is True
    assert result == f'[{PREFIX}{analysis_failure_text(document)}]'


# --- controls ---------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('tool, arguments', [('reveal_structure', {'path': 'bad.xml'}),
                                             ('reveal_run', {'args': ['bad.xml']})], ids=['structure', 'run-path'])
def test_the_path_read_keeps_its_own_public_text(fx, tool, arguments):
    text = _tool_error(tool, **arguments)
    assert text.startswith(PREFIX + 'XML parse error: '), text


@pytest.mark.parametrize('args', [['json://broken.json'], ['metrics', 'bad.xml']], ids=['json-malformed', 'metrics-file'])
def test_a_parse_failure_of_a_named_file_is_public_since_d23(fx, args):
    # Ruling 3a masked these; D23 (BACK-2831) makes a named file's parse failure public in reveal's words. The control
    # that an unauthored failure stays masked is test_mcp_parse_failure_public_back2831.py's bare-ValueError case.
    text = _tool_error('reveal_run', args=args)
    assert text.startswith(PREFIX) and 'Internal error' not in text, text


def test_a_clean_request_answers(fx):
    assert 'main' in _registered('reveal_run')(args=['ast', 'proj'])
