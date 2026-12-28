"""Recognizing secret values, for views that print a user's configuration.

``KNOWN_SECRET_PREFIXES`` is the one list of credential formats: the S001 rule flags them in
code, and :func:`redact_secrets` masks them in configuration an adapter prints (codex://config).

Masking only by key name let a credential through wherever its key looked innocent. Measured on
a codex config with eight fake secrets, four printed in full: a token passed as an MCP server
argument (``args = ["--token", "ghp_..."]`` and ``"--api-key=sk-..."``), ``ANTHROPIC_KEY``, and
the password inside ``DATABASE_URL``.
"""

import re
from typing import Any, Set, Tuple

# Value prefixes that are unambiguously real secrets
KNOWN_SECRET_PREFIXES = (
    'sk-proj-', 'sk-ant-', 'sk-',   # Anthropic / OpenAI
    'ghp_', 'ghs_', 'gho_', 'ghu_', 'ghr_', 'github_pat_',  # GitHub tokens
    'AKIA', 'ASIA',                   # AWS access keys
    'xoxb-', 'xoxp-', 'xoxa-', 'xapp-',  # Slack tokens
    'sk_live_', 'rk_live_',           # Stripe live keys
    'AIza',                           # Google API keys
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

# Names that only sound secret: where a key is kept, how many tokens, which column is the key (BACK-3148).
_NOT_THE_SECRET = re.compile(
    r'[_\-.](?:file|path|dir|count|limit|budget)$|^(?:sort|primary|foreign|partition)[_\-.]?key$|^max.*tokens$',
    re.IGNORECASE,
)

# Of those names, the ones whose value also says where to connect.
_LOCATOR_NAME = re.compile(r'(?:^|[_\-.])(?:dsn|database.?url|connection.?string|connstr)s?(?:$|[_\-.])', re.IGNORECASE)

# A known-format token anywhere in a string, as a whole token (not the 'sk-' in 'task-list').
_TOKEN_IN_TEXT = re.compile(
    r'(?<![A-Za-z0-9])(?:' + '|'.join(re.escape(p) for p in KNOWN_SECRET_PREFIXES) +
    r')[A-Za-z0-9_\-./+=]{6,}'
    r'|(?<![A-Za-z0-9])hf_[A-Za-z0-9]{12,}'  # Hugging Face; its length tells it from a name (hf_hub_download)
)

# The password of URL credentials: scheme://user:PASSWORD@host (the user may be empty, as in redis://:PASSWORD@host).
# It ends at the last '@' before the host's own '/', '?' or '#', as the parsers read it, so one that holds an unescaped
# '@' is masked whole; up to its first '@' it may hold any of them. A user may hold an '@' too (bob@corp).
# A single letter before ':/' is a Windows drive (git://C:/work/file.py@HEAD).
# One slash too few or too many is a slip, and the password is one all the same.
# Every part is bounded, so a long unbroken string costs its length, not its square (BACK-3148).
_URL_PASSWORD = re.compile(
    r'(?P<head>(?<![a-z0-9+.\-])[a-z][a-z0-9+.\-]{0,30}:/{1,3}'
    r'(?![a-z]:[/\\])(?P<login>[^:/@\s]{0,200}:|[^:/?#\s"\']{1,200}:(?=[^@/?#\s"\']{1,300}@)))'
    r'(?P<password>[^@\s]{1,300}(?:@[^@/?#\s"\']{0,300}(?=@)){0,20})(?=@)', re.IGNORECASE)

# An address that is its own credential, whatever key it sits under: the chat and automation webhooks.
_WEBHOOK_URL = re.compile(
    r'(?P<head>https://(?:hooks\.slack\.com/(?:services|workflows|triggers)/|(?:\w+\.)?discord(?:app)?\.com/api/webhooks/'
    r'|hooks\.zapier\.com/hooks/|[\w\-]+\.webhook\.office\.com/))[^\s"\']+', re.IGNORECASE)

# Passwords given by a short option: curl -u USER:PASSWORD (its space is optional; docker's -u UID:GID and an address
# hold none), mysql's -pPASSWORD (no space) and sshpass -p PASSWORD.
_USER_PASSWORD = re.compile(
    r'(?P<head>(?<!\S)(?:-u(?:\s+|=)?|--(?:proxy-)?user(?:\s+|=))["\']?(?!\d+:\d+(?:[\s"\']|$))[^\s:"\']{1,200}:(?!//))[^\s"\']+')
_NO_PASSWORD = re.compile(r'\d+:\d+$|[^:]*://')
_SSHPASS_PASSWORD = re.compile(r'(?P<head>\bsshpass\s{1,8}(?:-[a-oq-z]\s{1,8})?-p\s{0,8})(?:"[^"]*"|\'[^\']*\'|[^\s"\']+)')
_MYSQL_PASSWORD = re.compile(
    r'(?P<head>\b(?:mysql\w*|mariadb[\w\-]*|sshpass)\b[^|;&\n]{0,300}?\s-p)(?P<value>"[^"]*"|\'[^\']*\'|[^\s"\']+)')
_MYSQL_PROGRAM = re.compile(r'(?:^|[/\\])(?:mysql\w*|mariadb[\w\-]*|sshpass)(?:\.exe)?$', re.IGNORECASE)
_SSHPASS = re.compile(r'sshpass(?:\.exe)?$', re.IGNORECASE)
_USER_FLAGS = frozenset({'-u', '--user', '--proxy-user'})

# A mapping whose values nobody but their reader has named: a value there is judged by its look too. ``set`` is
# codex's [shell_environment_policy.set] (BACK-3331).
_VALUES_BY_LOOK = re.compile(r'^(?:env|environment|set|(?:http.?|request.?|extra.?)?headers)$', re.IGNORECASE)
_SEGMENT = re.compile(r'[A-Za-z0-9+/=]{12,}')

# A secret named inside a longer text: a header (Authorization: Bearer X, X-Api-Key: X), an assignment or
# parameter (DB_PASS=X, --token=X, ?api_key=X, Password=X;) or a long flag and its value (--password X).
# Names are bounded, so a long unbroken string (a cached blob) is read once, not once per character.
_VALUE = r'(?P<value>"[^"]*"|\'[^\']*\'|[^\s&;,"\']+)'
_NAMED_IN_TEXT = (
    # Authorization: ApiKey X. Which of the two words is the secret depends on the scheme, so both go.
    re.compile(r'(?P<head>(?<![\w\-])(?P<name>(?:proxy-)?authorization)\s*:\s*)(?!(?:bearer|basic|token)\s)'
               r'(?P<value>[^\s"\'\\]{1,300}\s+[^\s"\'\\]+)', re.IGNORECASE),
    re.compile(r'(?P<head>(?<![\w\-])(?P<name>(?:proxy-)?authorization|cookie|[a-z]\w{0,40}(?:-\w{1,40}){1,6})\s*:\s*(?:(?:bearer|basic|token)\s+)?)'
               + _VALUE, re.IGNORECASE),
    re.compile(r'(?P<head>(?<![\w.])(?P<name>[a-z_][\w.\-]{0,80})\s*=\s*)' + _VALUE, re.IGNORECASE),
    re.compile(r'(?P<head>(?<!\S)--(?P<name>[a-z][\w\-]{0,80})\s+)(?!-)' + _VALUE, re.IGNORECASE),
    # password: X, and "password": "X" in JSON, its quotes escaped or not (BACK-3148)
    re.compile(r'(?P<head>(?<![\w\-./])(?P<name>[a-z_]\w{0,80})\\?["\']?\s*:\s*\\?(?!//)(?!(?:bearer|basic|token)\s))' + _VALUE,
               re.IGNORECASE),
)

_FLAG = re.compile(r'^--?(?P<name>[A-Za-z0-9_\-]+)(?:=(?P<value>.*))?$', re.DOTALL)


def is_secret_name(name: str) -> bool:
    """True when a name in source code says it holds a secret (the S001 rule's test)."""
    return bool(_SECRET_NAME.search(name))


def hides_value(name: str) -> bool:
    """True when a view that prints a user's environment or settings masks the value under ``name``."""
    return not _NOT_THE_SECRET.search(name) and (is_secret_name(name) or bool(_CONFIG_SECRET_NAME.search(name)))


def _hides_table(name: str) -> bool:
    """True when every value of a mapping under ``name`` is a secret: ``tokens: {prod: X}``. An ``auth`` or
    ``oauthAccount`` mapping also holds who and where, so its entries are judged by their own names."""
    return hides_value(name) and hides_value(re.sub(r'(?i)o?auth(?!orization)', '', name))


def _looks_secret(value: str) -> bool:
    """A long run of mixed letters and digits, as a generated credential is and a word, version, path or address is not."""
    if '://' in value or value.startswith(('/', '~', '.')) or re.match(r'[A-Za-z]:\\', value) or ' ' in value:
        return False
    return any(re.search('[A-Za-z]', run) and re.search('[0-9]', run) and '/' not in run.strip('/')
               for run in _SEGMENT.findall(value))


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


def url_logins(text: str) -> Set[str]:
    """Each ``user:password`` that an address in *text* gives before its ``@``, one address inside another too."""
    found, match = set(), _URL_PASSWORD.search(text)
    while match:
        found.add(match.group('login') + match.group('password'))
        match = _URL_PASSWORD.search(text, match.start('login'))
    return found


def mask_url_passwords(text: str) -> str:
    """*text* with the password of each address in it masked, and nothing else: for a command line, whose other words
    are the request."""
    return _URL_PASSWORD.sub(lambda m: m.group('head') + '***', text)


def _redact_text(text: str) -> str:
    text = _TOKEN_IN_TEXT.sub(lambda m: mask(m.group(0)), text)
    text = mask_url_passwords(text)
    text = _WEBHOOK_URL.sub(lambda m: m.group('head') + '***', text)
    text = _USER_PASSWORD.sub(lambda m: m.group('head') + '***', text)
    text = _MYSQL_PASSWORD.sub(lambda m: m.group('head') + '***', text)
    text = _SSHPASS_PASSWORD.sub(lambda m: m.group('head') + '***', text)
    for pattern in _NAMED_IN_TEXT:
        text = pattern.sub(_mask_named, text)
    return text


def _mask_named(match: 're.Match[str]') -> str:
    name = match.group('name')
    # Pwd= in a connection string is a password, though a variable called PWD is the working directory.
    if hides_value(name) or name.lower() == 'pwd':
        return match.group('head') + mask(match.group('value'))
    return match.group(0)


def _redact_argument(item: str, before: Any, program: str) -> Tuple[str, bool]:
    """One argument masked for what it or the flag *before* it says, and whether the next one is the secret."""
    if before in _USER_FLAGS and ':' in item and not _NO_PASSWORD.match(item):  # -u USER:PASSWORD
        return item.split(':', 1)[0] + ':***', False
    if program and re.match(r'-p.', item):
        return '-p***', False
    if item == '-p' and _SSHPASS.search(program):
        return item, True
    flag = _FLAG.match(item)
    if flag and hides_value(flag.group('name')):
        value = flag.group('value')
        if value is None:  # --token VALUE
            return item, True
        return item[:len(item) - len(value)] + mask(value), False  # --token=VALUE
    return _redact_text(item), False


def _redact_list(items: list, command: Any = None) -> list:
    """A list of arguments masked; *command* is the program they are given to, when it is named beside the list."""
    out: list = []
    program = next((item for item in [command, *items] if isinstance(item, str) and _MYSQL_PROGRAM.search(item)), '')
    secret_next, before = False, None
    for item in items:
        if not isinstance(item, str):
            out.append(redact_secrets(item))
            secret_next = False
        elif secret_next:
            out.append(mask(item))
            secret_next = False
        else:
            shown, secret_next = _redact_argument(item, before, program)
            out.append(shown)
        before = item
    return out


def _redact_entry(name: str, value: Any) -> Any:
    """The value of one mapping entry, judged by its name and its kind."""
    if isinstance(value, dict):
        if _hides_table(name):
            return _mask_all(value)
        shown = redact_secrets(value)
        if _VALUES_BY_LOOK.search(name):
            return {key: mask(entry) if isinstance(entry, str) and _looks_secret(entry) else shown[key]
                    for key, entry in value.items()}
        return shown
    if hides_value(name):
        if isinstance(value, str):
            return _mask_under(name, value)
        if isinstance(value, list):
            return [mask(item) if isinstance(item, str) else redact_secrets(item) for item in value]
    return redact_secrets(value)


def _mask_all(obj: Any) -> Any:
    """Every string in *obj* masked, its keys and its other values kept."""
    if isinstance(obj, dict):
        return {key: _mask_all(value) for key, value in obj.items()}
    if isinstance(obj, list):
        return [_mask_all(item) for item in obj]
    return mask(obj) if isinstance(obj, str) else obj


def redact_secrets(obj: Any) -> Any:
    """*obj* (parsed config) with every recognizable secret masked, at any depth.

    A string, or each string of a list, is masked whole when its key names a secret (a connection string
    keeps what is not its password). Any other string has
    the known-format tokens, URL passwords and named secrets (``API_KEY=X``) inside it masked. In a list, the value after a secret-named flag
    (``--token X``, ``--api-key=X``) is masked too. A mapping under a secret name is masked throughout, and under
    ``env`` or ``headers`` a value that looks generated is masked whatever its name.
    """
    if isinstance(obj, dict):
        shown = {key: _redact_entry(str(key), value) for key, value in obj.items()}
        if isinstance(obj.get('args'), list) and isinstance(obj.get('command'), str):  # an MCP server's entry
            shown['args'] = _redact_list(obj['args'], obj['command'])
        return shown
    if isinstance(obj, list):
        return _redact_list(obj)
    if isinstance(obj, str):
        return _redact_text(obj)
    return obj
