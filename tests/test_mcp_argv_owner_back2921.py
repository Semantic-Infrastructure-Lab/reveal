"""BACK-2921: Surviving MCP tools (reveal_pack, reveal_check, reveal_health, reveal_grep)
route through the single CLI argv owner (_run_command), matching reveal_run byte-for-byte."""
from reveal.mcp_server import (
    reveal_check,
    reveal_grep,
    reveal_health,
    reveal_pack,
    reveal_run,
)


def test_surviving_mcp_tools_match_reveal_run_cli_argv_owner(tmp_path):
    app = tmp_path / 'app.py'
    app.write_text('def greet(name):\n    return f"hello {name}"\n', encoding='utf-8')

    assert reveal_pack(str(tmp_path), budget=2000, content=False) == reveal_run(
        ['pack', str(tmp_path), '--budget', '2000', '--format', 'text']
    )
    assert reveal_check(str(app), select='E501') == reveal_run(['check', str(app), '--select', 'E501'])
    assert reveal_health(str(tmp_path)) == reveal_run(['health', str(tmp_path)])
    assert reveal_grep(str(app), 'greet') == reveal_run(
        ['--format', 'text', '--grep', 'greet', '--', str(app)]
    )


def test_api_query_declared_uri_routes_through_cli_owner(tmp_path):
    from reveal import api
    app = tmp_path / 'app.py'
    app.write_text('def greet(name):\n    return f"hello {name}"\n', encoding='utf-8')
    uri_doc = api.query(f'ast://{app}', kind='function')
    noun_doc = api.query('ast', str(app), kind='function')
    assert uri_doc['type'] == noun_doc['type']
    assert [e['name'] for e in uri_doc['results']] == [e['name'] for e in noun_doc['results']] == ['greet']
