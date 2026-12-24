"""Recognizing secret values, for views that print a user's configuration.

``KNOWN_SECRET_PREFIXES`` is the one list of credential formats: the S001 rule flags them in
code, and :func:`redact_secrets` masks them in configuration an adapter prints (codex://config).

Masking only by key name let a credential through wherever its key looked innocent. Measured on
a codex config with eight fake secrets, four printed in full: a token passed as an MCP server
argument (``args = ["--token", "ghp_..."]`` and ``"--api-key=sk-..."``), ``ANTHROPIC_KEY``, and
the password inside ``DATABASE_URL``.
"""

import re
from typing import Any

# Value prefixes that are unambiguously real secrets
KNOWN_SECRET_PREFIXES = (
    'sk-proj-', 'sk-ant-', 'sk-',   # Anthropic / OpenAI
    'ghp_', 'ghs_', 'gho_',          # GitHub tokens
    'AKIA', 'ASIA',                   # AWS access keys
    'xoxb-', 'xoxp-', 'xoxa-',       # Slack tokens
    'eyJ',                            # JWT (base64 header)
    'glpat-',                         # GitLab PAT
    'npm_',                           # npm tokens
    'ya29.',                          # Google OAuth
)

# A key or flag name that holds a secret: a substring (api_key, x-auth-token, Authorization),
# ('auth' but not AUTHOR or AUTHORITY; AUTHORIZATION still counts),
# or KEY / PAT as a whole word (ANTHROPIC_KEY, X-Api-Key, GITLAB_PAT -- not 'keyboard').
_SECRET_NAME = re.compile(
    r'api.?key|secret|token|passw|credential|auth(?!or(?:$|[^i])|ority)|bearer|private.?key|access.?key'
    r'|(?:^|[_\-.])(?:key|pat)(?:$|[_\-.])',
    re.IGNORECASE,
)

# Spellings that are too common in source code to call a hardcoded secret (PASS as in an air-conditioning
# zone, a WEBHOOK_URL constant) but usually hold one in an environment or a settings file, where hiding too much
# costs little (BACK-3136): a whole word, plural too (PASS, JWT, DSN, DATABASE_URL), PASS glued to a service name
# (PGPASS -- not SSH_ASKPASS), PWD after another word (MYSQL_PWD -- a bare PWD is the working directory), or a
# name ending in a webhook, whose URL is its own credential (not WEBHOOK_ENABLED).
_CONFIG_SECRET_NAME = re.compile(
    r'(?:^|[_\-.])(?:pass|sk|jwt|cookie|key|private|dsn|database.?url|connection.?string|connstr)s?(?:$|[_\-.])'
    r'|passphrase|[_\-.]pwd(?:$|[_\-.])'
    r'|(?:db|pg|ssh|smtp|ftp|redis|root|admin|user|my)pass(?:$|[_\-.])'
    r'|webhook(?:.?url)?$',
    re.IGNORECASE,
)

# Of those names, the ones whose value also says where to connect.
_LOCATOR_NAME = re.compile(r'(?:^|[_\-.])(?:dsn|database.?url|connection.?string|connstr)s?(?:$|[_\-.])', re.IGNORECASE)

# A known-format token anywhere in a string, as a whole token (not the 'sk-' in 'task-list').
_TOKEN_IN_TEXT = re.compile(
    r'(?<![A-Za-z0-9])(?:' + '|'.join(re.escape(p) for p in KNOWN_SECRET_PREFIXES) +
    r')[A-Za-z0-9_\-./+=]{6,}'
)

# The password of URL credentials: scheme://user:PASSWORD@host (the user may be empty, as in redis://:PASSWORD@host)
_URL_PASSWORD = re.compile(r'(?P<head>[a-z][a-z0-9+.\-]{0,30}://[^:/@\s]*:)[^@\s]+(?=@)', re.IGNORECASE)

# A secret named inside a longer text: a header (Authorization: Bearer X, X-Api-Key: X), an assignment or
# parameter (DB_PASS=X, --token=X, ?api_key=X, Password=X;) or a long flag and its value (--password X).
# Names are bounded, so a long unbroken string (a cached blob) is read once, not once per character.
_VALUE = r'(?P<value>"[^"]*"|\'[^\']*\'|[^\s&;,"\']+)'
_NAMED_IN_TEXT = (
    re.compile(r'(?P<head>(?<![\w\-])(?P<name>(?:proxy-)?authorization|cookie|[a-z]\w{0,40}(?:-\w{1,40}){1,6})\s*:\s*(?:(?:bearer|basic|token)\s+)?)'
               + _VALUE, re.IGNORECASE),
    re.compile(r'(?P<head>(?<![\w.])(?P<name>[a-z_][\w.\-]{0,80})\s*=\s*)' + _VALUE, re.IGNORECASE),
    re.compile(r'(?P<head>(?<!\S)--(?P<name>[a-z][\w\-]{0,80})\s+)(?!-)' + _VALUE, re.IGNORECASE),
)

_FLAG = re.compile(r'^--?(?P<name>[A-Za-z0-9_\-]+)(?:=(?P<value>.*))?$', re.DOTALL)


def is_secret_name(name: str) -> bool:
    """True when a name in source code says it holds a secret (the S001 rule's test)."""
    return bool(_SECRET_NAME.search(name))


def hides_value(name: str) -> bool:
    """True when a view that prints a user's environment or settings masks the value under ``name``."""
    return is_secret_name(name) or bool(_CONFIG_SECRET_NAME.search(name))


def has_secret_value(value: str) -> bool:
    """True when ``value`` holds a credential :func:`redact_secrets` masks, whatever the name it sits under."""
    return _redact_text(value) != value


def mask(value: str) -> str:
    """Keep a short prefix so the reader can tell which credential it is."""
    return value[:4] + '***' if len(value) > 8 else '***'


def _mask_under(name: str, value: str) -> str:
    """*value* masked for its secret *name*: whole, but only the password of a connection string that shows one."""
    if _LOCATOR_NAME.search(name) and not is_secret_name(name) and has_secret_value(value):
        return _redact_text(value)
    return mask(value)


def _redact_text(text: str) -> str:
    text = _TOKEN_IN_TEXT.sub(lambda m: mask(m.group(0)), text)
    text = _URL_PASSWORD.sub(lambda m: m.group('head') + '***', text)
    for pattern in _NAMED_IN_TEXT:
        text = pattern.sub(_mask_named, text)
    return text


def _mask_named(match: 're.Match[str]') -> str:
    name = match.group('name')
    # Pwd= in a connection string is a password, though a variable called PWD is the working directory.
    if hides_value(name) or name.lower() == 'pwd':
        return match.group('head') + mask(match.group('value'))
    return match.group(0)


def _redact_list(items: list) -> list:
    out: list = []
    mask_next = False
    for item in items:
        if mask_next and isinstance(item, str):
            out.append(mask(item))
            mask_next = False
            continue
        mask_next = False
        if isinstance(item, str):
            flag = _FLAG.match(item)
            if flag and hides_value(flag.group('name')):
                if flag.group('value') is None:
                    mask_next = True          # --token VALUE
                    out.append(item)
                else:                         # --token=VALUE
                    out.append(item[: len(item) - len(flag.group('value'))] + mask(flag.group('value')))
                continue
        out.append(redact_secrets(item))
    return out


def redact_secrets(obj: Any) -> Any:
    """*obj* (parsed config) with every recognizable secret masked, at any depth.

    A string, or each string of a list, is masked whole when its key names a secret (a connection string
    keeps what is not its password). Any other string has
    the known-format tokens, URL passwords and named secrets (``API_KEY=X``) inside it masked. In a list, the value after a secret-named flag
    (``--token X``, ``--api-key=X``) is masked too.
    """
    if isinstance(obj, dict):
        result: dict = {}
        for key, value in obj.items():
            if isinstance(value, str) and hides_value(str(key)):
                result[key] = _mask_under(str(key), value)
            elif isinstance(value, list) and hides_value(str(key)):
                result[key] = [mask(item) if isinstance(item, str) else redact_secrets(item) for item in value]
            else:
                result[key] = redact_secrets(value)
        return result
    if isinstance(obj, list):
        return _redact_list(obj)
    if isinstance(obj, str):
        return _redact_text(obj)
    return obj
