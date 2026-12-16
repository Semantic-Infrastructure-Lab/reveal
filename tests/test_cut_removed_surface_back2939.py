"""The MCP tools reveal_query, reveal_trace and reveal_review, the review subcommand and api.element's element_type
keyword are deleted at the 1.0 cut (BACK-2939): the code that only served them goes, and a caller of the old spelling
meets the RETIREMENTS row's text (the migration table keeps the rows, ``removed``)."""
import pytest

pytest.importorskip('mcp')

from conftest import _run_reveal_in  # noqa: E402
from reveal import api  # noqa: E402
from reveal.cli.invocation import COMMANDS, RETIREMENTS  # noqa: E402
from reveal.errors import UnsupportedOverrideError  # noqa: E402
from reveal import mcp_server  # noqa: E402

pytestmark = pytest.mark.component

# The MCP server's whole tool list. A tool added or removed is a decision: change this set with it.
CURRENT_TOOLS = {'reveal_structure', 'reveal_element', 'reveal_nav', 'reveal_run', 'reveal_pack', 'reveal_check',
                 'reveal_health', 'reveal_grep'}
REMOVED_TOOLS = ('reveal_query', 'reveal_trace', 'reveal_review')
APP = 'def helper():\n    return 1\n\n\ndef main():\n    return helper()\n'


def test_the_server_lists_exactly_the_current_tools():
    assert set(mcp_server.mcp._tool_manager._tools) == CURRENT_TOOLS


@pytest.mark.parametrize('tool', REMOVED_TOOLS)
def test_a_removed_tool_is_not_a_module_attribute(tool):
    assert not hasattr(mcp_server, tool)


@pytest.mark.parametrize('tool', REMOVED_TOOLS)
def test_a_removed_tools_row_is_removed_and_names_reveal_run(tool):
    row = RETIREMENTS[f'mcp:{tool}']
    assert row.removed and row.stage == 'error'
    assert row.text.startswith(f'{tool} was removed; use reveal_run(')


def test_the_server_instructions_name_no_removed_tool():
    named = [line for line in mcp_server.mcp.instructions.splitlines() if any(tool in line for tool in REMOVED_TOOLS)]
    assert not named, named


@pytest.mark.parametrize('tool', sorted(CURRENT_TOOLS))
def test_no_current_tool_description_teaches_a_removed_tool(tool):
    description = mcp_server.mcp._tool_manager._tools[tool].description
    assert not [name for name in REMOVED_TOOLS if name in description], description


def test_the_trace_absence_helper_went_with_its_tool():
    assert not hasattr(mcp_server, '_trace_absence_compatibility')


@pytest.mark.expects_refusal
def test_reveal_review_exits_2_naming_its_replacement(tmp_path):
    (tmp_path / 'app.py').write_text(APP, encoding='utf-8')
    row = RETIREMENTS['subcommand:review']
    assert row.removed
    result = _run_reveal_in(tmp_path, 'review', 'x')
    assert result.returncode == 2, result.stdout[:300]
    assert result.stderr.splitlines()[-1] == f'error: {row.text}', result.stderr
    assert 'reveal review was removed; use reveal check' in result.stderr
    assert result.stdout == ''
    assert 'review' not in COMMANDS


def test_control_check_still_answers(tmp_path):
    (tmp_path / 'app.py').write_text(APP, encoding='utf-8')
    result = _run_reveal_in(tmp_path, 'check', '.')
    assert result.returncode in (0, 1), result.stderr


@pytest.mark.expects_refusal
@pytest.mark.parametrize('kind', ['function', 'class'])
def test_api_element_refuses_element_type_with_the_rows_text(tmp_path, kind):
    (tmp_path / 'app.py').write_text(APP, encoding='utf-8')
    row = RETIREMENTS['python:element.element_type']
    assert row.removed
    with pytest.raises(UnsupportedOverrideError, match='element_type') as caught:
        api.element(str(tmp_path / 'app.py'), 'main', element_type=kind)
    assert row.text in str(caught.value)
    assert isinstance(caught.value, TypeError)


def test_control_api_element_by_name_answers(tmp_path):
    (tmp_path / 'app.py').write_text(APP, encoding='utf-8')
    document = api.element(str(tmp_path / 'app.py'), 'main')
    assert document['name'] == 'main' and 'helper()' in document['content']


def test_the_api_element_signature_and_docstring_name_no_element_type():
    import inspect
    assert 'element_type' not in inspect.signature(api.element).parameters
    assert 'element_type' not in api.element.__doc__
