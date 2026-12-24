"""claude settings masks secrets as claude config and codex config do (BACK-3137)."""
import json

import pytest

from reveal.adapters.claude.handlers.system import get_settings

SECRET = 'sk-ant-api03-abcdefghij1234567890'


@pytest.fixture
def home(tmp_path):
    (tmp_path / 'settings.json').write_text(json.dumps({
        'model': 'opus',
        'env': {'ANTHROPIC_API_KEY': SECRET, 'DB_PASS': 'hunter2', 'EDITOR': 'vim'},
        'hooks': {'Stop': [{'command': f'curl -H "x-api-key: {SECRET}" https://example.com'}]},
    }), encoding='utf-8')
    return tmp_path


@pytest.mark.parametrize('key', ['', 'env', 'env.ANTHROPIC_API_KEY', 'env.DB_PASS', 'hooks'])
def test_no_view_of_settings_prints_a_secret(home, key):
    printed = json.dumps(get_settings(home, {'key': key} if key else {}))
    assert SECRET not in printed and 'hunter2' not in printed


def test_ordinary_settings_are_still_answered(home):
    assert get_settings(home, {'key': 'model'})['value'] == 'opus'
    assert get_settings(home, {})['settings']['env']['EDITOR'] == 'vim'
