"""BACK-3101: three literals S001 called hardcoded secrets, and the secrets beside them it must keep."""
import pytest

from reveal.rules.security.S001 import S001

NOT_SECRETS = [
    # A GitHub Actions cache key is computed from an expression.
    ('ci.yml', '          key: v1-go${{ matrix.go_version }}\n'),
    # A Maven coordinate in a Gradle version catalog.
    ('libs.versions.toml', 'appauth = "net.openid:appauth:0.11.1"\n'),
    # An error message held in a constant named after what it reports.
    ('a.py', 'E_NO_SUCH_CASSANDRA_AUTH_PROVIDER = """\nCASSANDRA_AUTH_PROVIDER you provided is not a valid '
             'auth_provider class.\nSee https://datastax.github.io/python-driver/api/cassandra/auth.html.\n"""\n'),
]

SECRETS = [
    ('ci.yml', '          key: q8Zr2LmP0xVb\n'),
    ('ci.yml', '          api_key: ghp_1234567890abcdef${{ matrix.go_version }}\n'),
    ('a.toml', 'appauth = "s3cr3t:Pa55:w0rd9"\n'),
    ('a.py', 'DB_PASSWORD = "correct horse battery staple"\n'),
    ('a.py', 'API_TOKEN = "Zx9 qq81"\n'),
]


def _detections(name, content):
    return S001().check(name, None, content)


@pytest.mark.parametrize('name, content', NOT_SECRETS)
def test_is_not_a_secret(name, content):
    assert _detections(name, content) == []


@pytest.mark.parametrize('name, content', SECRETS)
def test_is_still_a_secret(name, content):
    assert len(_detections(name, content)) == 1
