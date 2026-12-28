"""SECURITY.md names every module of reveal that can reach the network (BACK-3159)."""
import ast
from pathlib import Path

import pytest

import reveal

PACKAGE = Path(reveal.__file__).parent
POLICY = PACKAGE.parent / 'SECURITY.md'
NETWORK = {'socket', 'http.client', 'urllib.request', 'ftplib', 'smtplib', 'requests', 'httpx', 'aiohttp', 'pymysql',
           'dns', 'dns.resolver', 'whois', 'websockets', 'paramiko'}
# Where a network module is imported, and the words SECURITY.md names it by.
NAMED = {
    'adapters/ssl/': '`ssl://`', 'adapters/domain/': '`domain://`', 'adapters/nginx/': '`nginx`', 'adapters/cpanel/': '`cpanel://`',
    'adapters/mysql/': '`mysql://`', 'rules/links/L002.py': '`L002`', 'rules/validation/V032.py': '`V032`',
    'utils/updates.py': '**Version check**',
}


def importers():
    found = set()
    for path in PACKAGE.rglob('*.py'):
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            names = ([alias.name for alias in node.names] if isinstance(node, ast.Import) else
                     [node.module or ''] if isinstance(node, ast.ImportFrom) and not node.level else [])
            if NETWORK & set(names):
                found.add(path.relative_to(PACKAGE).as_posix())
    return found


@pytest.mark.skipif(not POLICY.exists(), reason='SECURITY.md ships in the repository, not in the wheel')
def test_every_network_module_is_named_in_the_policy():
    text = POLICY.read_text(encoding='utf-8').split('## Network Activity', 1)[1].split('\n## ', 1)[0]
    places = importers()
    assert len(places) >= 8  # the search finds them
    assert [place for place in sorted(places) if not any(place.startswith(prefix) for prefix in NAMED)] == []
    assert [words for words in [*NAMED.values(), '`reveal offline`', '`reveal-mcp`'] if words not in text] == []
