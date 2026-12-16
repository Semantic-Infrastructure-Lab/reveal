"""BACK-2921: Surviving MCP tools (reveal_pack, reveal_check, reveal_health, reveal_grep)
route through the single CLI argv owner (_run_command), matching reveal_run byte-for-byte."""
import sqlite3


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
    database = tmp_path / 'data.db'
    connection = sqlite3.connect(database)
    connection.execute('create table t (id integer primary key)')
    connection.commit()
    connection.close()
    target = f'sqlite://{database.as_posix()}'
    health = reveal_health(target)
    assert 'data.db' in health and 'Health: PASS' in health
    assert health == reveal_run(['health', target])
    assert reveal_grep(str(app), 'greet') == reveal_run(
        ['--format', 'text', '--grep', 'greet', '--', str(app)]
    )


def test_api_query_declared_noun_answers(tmp_path):
    from reveal import api
    app = tmp_path / 'app.py'
    app.write_text('def greet(name):\n    return f"hello {name}"\n', encoding='utf-8')
    noun_doc = api.query('ast', str(app), kind='function')
    assert noun_doc['type'] == 'ast_query'
    assert [e['name'] for e in noun_doc['results']] == ['greet']
