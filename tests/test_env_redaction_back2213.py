"""env:// redaction covers plural names and URL credentials (BACK-2213)."""
import pytest

from reveal.adapters.env import EnvAdapter


@pytest.fixture
def adapter(monkeypatch):
    for k in list(__import__('os').environ):
        monkeypatch.delenv(k)
    monkeypatch.setenv('DATABASE_URL', 'postgres://user:hunter2@db:5432/app')
    monkeypatch.setenv('AWS_CREDENTIALS', 'abc123')
    monkeypatch.setenv('DB_CREDENTIALS', 'abc123')
    monkeypatch.setenv('CACHE_ENDPOINT', 'redis://u:pw@cache:6379/0')
    monkeypatch.setenv('PLAIN_URL', 'https://example.com/path')
    return EnvAdapter()


@pytest.mark.parametrize('name', ['DATABASE_URL', 'AWS_CREDENTIALS', 'DB_CREDENTIALS', 'CACHE_ENDPOINT'])
def test_secret_values_redacted(adapter, name):
    result = adapter.get_element(name)
    assert result['value'] == '***'
    assert result['sensitive'] is True


def test_plain_url_not_redacted(adapter):
    result = adapter.get_element('PLAIN_URL')
    assert result['value'] == 'https://example.com/path'
    assert result['sensitive'] is False


@pytest.fixture
def env(monkeypatch):
    def make(**values):
        for key in list(__import__('os').environ):
            monkeypatch.delenv(key)
        for key, value in values.items():
            monkeypatch.setenv(key, value)
        return EnvAdapter()
    return make


@pytest.mark.parametrize('name,value', [
    ('PGPASSWORD', 'hunter2'),
    ('MYSQL_PWD', 'hunter2'),
    ('PASSWD', 'hunter2'),
    ('DB_PWD', 'hunter2'),
    ('SQLSERVER_CONNECTION_STRING', 'Server=x;User Id=u;Password=p;'),
    ('PLAIN_NAME_A', 'Server=x;User Id=u;Password=p;'),
    ('PLAIN_NAME_B', 'Server=x;Pwd=p'),
    ('PLAIN_NAME_C', 'postgres://u@h/db?password=x'),
    ('PLAIN_NAME_D', 'https://h/p?a=1&passwd=x'),
    ('PLAIN_NAME_E', '"postgres://u:pw@h/db"'),
    ('PLAIN_NAME_F', ' postgres://u:pw@h'),
    ('PLAIN_NAME_G', 'jdbc:mysql://u:p@h/db'),
])
def test_more_secret_shapes_are_redacted(env, name, value):
    result = env(**{name: value}).get_element(name)
    assert result['value'] == '***' and result['sensitive'] is True


@pytest.mark.parametrize('name,value', [
    ('PWD', '/home/user'),
    ('KEYBOARD', 'us'),
    ('MONKEY', 'see'),
    ('AUTHOR', 'me'),
    ('SOME_URL', 'https://example.com/path?page=2&sort=asc'),
    ('NOTE', 'password rotation is monthly'),
])
def test_ordinary_variables_are_not_redacted(env, name, value):
    result = env(**{name: value}).get_element(name)
    assert result['value'] == value and result['sensitive'] is False


def test_structure_and_metadata_agree_with_the_element_path(env):
    adapter = env(PGPASSWORD='x', PLAIN='postgres://u:p@h/db', HARMLESS='1')
    rows = {r['name']: r for cat in adapter.get_structure()['categories'].values() for r in cat}
    assert rows['PGPASSWORD']['value'] == '***' and rows['PLAIN']['value'] == '***'
    assert rows['HARMLESS']['value'] == '1'
    assert adapter.get_metadata()['sensitive_variables'] == 2


# BACK-1622: env:// asked its own name table, so names that utils.secrets (codex://config) and
# help://env both treat as secret printed in clear.
@pytest.mark.parametrize('name,value', [
    ('GITLAB_PAT', 'hunter2'),
    ('X_BEARER', 'hunter2'),
    ('MY_BEARER', 'hunter2'),
    ('NEUTRAL_A', 'glpat-abcdefghij1234567890'),
    ('NEUTRAL_B', 'ghp_abcdefghij1234567890'),
    ('NEUTRAL_C', 'sk-abcdefghij1234567890'),
    ('NEUTRAL_D', 'Bearer ghp_abcdefghij1234567890'),
])
def test_names_and_values_the_shared_owner_calls_secret_are_redacted(env, name, value):
    adapter = env(**{name: value})
    result = adapter.get_element(name)
    assert result['value'] == '***' and result['sensitive'] is True
    rows = {r['name']: r for cat in adapter.get_structure()['categories'].values() for r in cat}
    assert rows[name]['value'] == '***'


def test_one_name_test_feeds_env_and_the_shared_owner(env):
    from reveal.utils.secrets import is_secret_name
    names = ['GITLAB_PAT', 'X_BEARER', 'AUTH_TOKEN', 'AUTHORIZATION', 'MONKEY', 'AUTHOR', 'GIT_AUTHOR_NAME']
    adapter = env(**{n: 'v' for n in names})
    for n in names:
        assert adapter._is_sensitive(n) or not is_secret_name(n), n


def test_s001_asks_the_same_name_owner(tmp_path):
    """BACK-1622: S001 no longer keeps its own name table; a bearer/PAT name is a secret name there too."""
    from reveal.rules.security.S001 import S001
    f = tmp_path / 'cfg.py'
    f.write_text('GITLAB_PAT = "kJ8dhf72HsdkQp0xZ91wLmnb"\nAUTHOR = "kJ8dhf72HsdkQp0xZ91wLmnb"\n', encoding='utf-8')
    import ast
    src = f.read_text(encoding='utf-8')
    hits = S001().check(str(f), ast.parse(src), src)
    assert [h.message.split(': ')[-1] for h in hits] == ['GITLAB_PAT']


# BACK-3136: the usual short spellings of a password, token or webhook printed in clear.
@pytest.mark.parametrize('name', [
    'DB_PASS', 'DBPASS', 'PGPASS', 'SMTP_PASS', 'SSHPASS', 'STRIPE_SK', 'JWT', 'COOKIE',
    'SESSION_COOKIE', 'SLACK_WEBHOOK_URL', 'DISCORD_WEBHOOK',
])
def test_short_secret_spellings_are_redacted(env, name):
    result = env(**{name: 'hunter2'}).get_element(name)
    assert result['value'] == '***' and result['sensitive'] is True


@pytest.mark.parametrize('name', [
    'COMPASS', 'BYPASS_PROXY', 'SSH_ASKPASS', 'TASK', 'DISK_SIZE',
    'WEBHOOK_ENABLED', 'COOKIECUTTER_CONFIG',
])
def test_names_that_only_contain_a_short_spelling_are_left_alone(env, name):
    result = env(**{name: 'plain'}).get_element(name)
    assert result['value'] == 'plain' and result['sensitive'] is False


def test_agent_guide_promises_no_masking_outside_env():
    """BACK-3130: the guide showed ``reveal json://`` masking a password; the json noun prints the file's values."""
    from pathlib import Path
    import reveal
    guide = (Path(reveal.__file__).parent / 'docs' / 'AGENT_HELP.md').read_text(encoding='utf-8')
    section = guide[guide.index('### Task: "Navigate JSON'):]
    assert '"***"' not in section[:section.index('\n### ', 1)]


@pytest.mark.parametrize('name', ['WEBHOOK_URL', 'SUMMARY_PASS', 'IO_PASS_APC_ZONE', 'MOCK_USER_JWT'])
def test_masking_is_wider_than_the_hardcoded_secret_rule(name):
    """BACK-3136: these are masked in an environment, and are no S001 finding in source code."""
    from reveal.utils.secrets import hides_value, is_secret_name
    assert hides_value(name) and not is_secret_name(name)
