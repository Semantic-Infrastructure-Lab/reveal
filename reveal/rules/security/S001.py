"""S001: Hardcoded secrets detector.

Detects string literals that look like real secrets assigned to
secret-like variable names. Covers Python, .env, YAML, and TOML files.
"""

import ast
import re
import logging
from typing import List, Dict, Any, Optional

from ..base import BaseRule, Detection, RulePrefix, Severity, RuleScope
from ..base_mixins import ASTParsingMixin
from ...utils.secrets import KNOWN_SECRET_PREFIXES, is_secret_name
from reveal.utils.lines import split_lines

logger = logging.getLogger(__name__)

# Value prefixes that are unambiguously real secrets (one list, shared with redaction)
_KNOWN_SECRET_PREFIXES = KNOWN_SECRET_PREFIXES

# Values that are clearly not real secrets
_SAFE_VALUE_RE = re.compile(
    r'^('
    r'<[^>]*>'              # <placeholder>, <YOUR_KEY>, etc.
    r'|\$\{\{?[^}]*\}\}?'   # ${ENV_VAR} or GitHub Actions ${{ secrets.X }}
    r'|\$[A-Z_]+'           # $ENV_VAR
    r'|%\([^)]*\)s'         # %(env_var)s
    r'|your[-_]'            # your-secret, your_token
    r'|\*+$'                # *** or ****
    r')$',
    re.IGNORECASE,
)

# A value string is a URL, not a credential — e.g. API_KEY_URL = "https://..."
_URL_VALUE_RE = re.compile(r'^[a-z][a-z0-9+.-]*://', re.IGNORECASE)

# Letters/underscores only, no digits or other punctuation — an enum tag or
# label ("normal", "long_lived_access_token"), not a credential. Real secrets
# have structure (digits, mixed segments, symbols); a clean identifier-shaped
# string doesn't.
_LABEL_VALUE_RE = re.compile(r'^[a-zA-Z_]+$')

# A dependency-manifest version specifier — "0.12.0", "^1.2.3", "~=1.4",
# ">=2.0,<3.0" (Cargo/npm/PEP 440 style). BACK-1105: a package whose name
# happens to contain "token" (tiktoken-rs, jsonwebtoken, tokenizers) pinned
# to a version like this is not a secret — purely numeric/comparator
# structure with at most a short prerelease/build suffix, never real
# credential entropy.
_VERSION_SPEC_RE = re.compile(
    r'^(?:[\^~]|>=|<=|==|!=|~=|[<>=])?\s*\d+(?:\.\d+){0,3}(?:[-+][0-9A-Za-z.]+)?'
    r'(?:\s*,\s*(?:[\^~]|>=|<=|==|!=|~=|[<>=])?\s*\d+(?:\.\d+){0,3}(?:[-+][0-9A-Za-z.]+)?)*$'
)

# The same, in several words: "dagster/data_time", "external run url" (BACK-3108).
# One case per word: `xKqLmZpRtVwY` is no word. A password may be words, so its name decides.
_WORDS_VALUE_RE = re.compile(r'^(?:[A-Z]?[a-z_]+|[A-Z_]+)(?:[./: ](?:[A-Z]?[a-z_]+|[A-Z_]+))+$')

# A Kubernetes label or taint key: "node.kubernetes.io/not-ready" (BACK-3112).
_QUALIFIED_NAME_RE = re.compile(r'^[a-z][a-z-]*(?:\.[a-z][a-z-]*)+/[a-z][a-z-]*$')

# A public key is published on purpose, and a key's prefix or name is not the key; nor is a login's
# user name or address (BACK-3112). `Name$` is the camel-case form (Kubernetes `secretName`).
_PUBLIC_NAME_RE = re.compile(r'pub(?:lic)?[_-]?key|[_-](?:prefix|suffix|name|user[_-]?name|e?mail)$|(?-i:[a-z]Name)$',
                             re.IGNORECASE)

# A pattern that finds tokens, not a token.
_REGEX_VALUE_RE = re.compile(r'\\[dswDSWb]|\.[*+]|\[\^')

_SAFE_VALUE_WORDS = frozenset({
    'test', 'example', 'placeholder', 'dummy', 'fake', 'sample',
    'none', 'null', 'todo', 'fixme', 'changeme', 'replace_me',
    'replace-me', 'insert_here', 'insert-here', 'notset', 'not-set',
    'not_set', 'development', 'undefined',
})

# A Maven/Gradle coordinate, "net.openid:appauth:0.11.1": dotted group, artifact, version.
_COORDINATE_RE = re.compile(r'^[A-Za-z][\w-]*(?:\.[\w-]+)+:[\w.-]+:\d[\w.+-]*$')

# A name that says its value is the credential itself, so a spaced value is a passphrase.
_PASSWORD_NAME_RE = re.compile(r'(?:pass(?:word|wd|phrase)?|pwd)[_-]?\d*$', re.IGNORECASE)
_PROSE_WORDS = 4

_MIN_VALUE_LENGTH = 6


class S001(BaseRule, ASTParsingMixin):
    """Detect hardcoded secrets in source files."""

    code = "S001"
    scope = RuleScope.FILE
    message = "Hardcoded secret — move to environment variable or secrets manager"
    category = RulePrefix.S
    severity = Severity.HIGH
    # '.env' matches bare `.env` (exact-name match in matches_target) and
    # `secrets.env`-style suffixes; '.env.*' additionally covers the common
    # `.env.local`/`.env.production`/... dotenv variants, which have neither
    # a matching pathlib suffix nor an exact name (BACK-1104).
    file_patterns = ['.py', '.env', '.env.*', '.yaml', '.yml', '.toml']
    version = "1.0.0"

    def check(self,
              file_path: str,
              structure: Optional[Dict[str, Any]],
              content: str) -> List[Detection]:
        ext = self._ext(file_path)
        if ext == '.py':
            return self._check_python(file_path, content)
        if ext in ('.yaml', '.yml'):
            return self._check_yaml(file_path, content)
        if ext == '.toml':
            return self._check_toml(file_path, content)
        if self._is_env_file(file_path):
            return self._check_env(file_path, content)
        return []

    # ------------------------------------------------------------------
    # Python: AST-based assignment detection
    # ------------------------------------------------------------------

    def _check_python(self, file_path: str, content: str) -> List[Detection]:
        tree, detections = self._parse_python_or_skip(content, file_path)
        if tree is None:
            return detections

        for node in self._ast_walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        det = self._check_name_value(
                            file_path, target.id, node.value,
                            node.lineno, node.col_offset + 1,
                        )
                        if det:
                            detections.append(det)
            elif isinstance(node, ast.AnnAssign):
                if isinstance(node.target, ast.Name) and node.value is not None:
                    det = self._check_name_value(
                        file_path, node.target.id, node.value,
                        node.lineno, node.col_offset + 1,
                    )
                    if det:
                        detections.append(det)

        return detections

    def _check_name_value(
        self,
        file_path: str,
        name: str,
        value_node: ast.expr,
        lineno: int,
        col: int,
    ) -> Optional[Detection]:
        if not is_secret_name(name):
            return None
        if not isinstance(value_node, ast.Constant) or not isinstance(value_node.value, str):
            return None
        value = value_node.value
        if not self._looks_like_secret(value, name):
            return None
        return self.create_detection(
            file_path=file_path,
            line=lineno,
            column=col,
            message=f"{self.message}: {name}",
            suggestion="Use os.environ.get('...') or a secrets manager",
            context=f"{name} = {self._redact(value)}",
        )

    # ------------------------------------------------------------------
    # Non-Python: line-by-line regex
    # ------------------------------------------------------------------

    _ENV_LINE_RE = re.compile(r'^([A-Z0-9_]+)\s*=\s*(.+)$')
    _YAML_LINE_RE = re.compile(r'^(\s*)([a-zA-Z0-9_.-]+)\s*:\s*["\']?([^#\n"\']+)["\']?\s*(?:#.*)?$')
    _TOML_LINE_RE = re.compile(r'^([a-zA-Z0-9_.-]+)\s*=\s*["\']([^"\']+)["\']')

    def _check_env(self, file_path: str, content: str) -> List[Detection]:
        detections = []
        for i, line in enumerate(split_lines(content), start=1):
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            m = self._ENV_LINE_RE.match(line)
            if m and is_secret_name(m.group(1)) and self._looks_like_secret(self._unquoted(m.group(2)), m.group(1)):
                detections.append(self.create_detection(
                    file_path=file_path, line=i, column=1,
                    message=f"{self.message}: {m.group(1)}",
                    suggestion="Reference via shell environment or secrets manager, not literal value",
                    context=f"{m.group(1)}={self._redact(self._unquoted(m.group(2)))}",
                ))
        return detections

    @staticmethod
    def _unquoted(value: str) -> str:
        """A dotenv value without its quotes, which are not part of it."""
        value = value.strip()
        return value[1:-1] if len(value) > 1 and value[0] == value[-1] and value[0] in '"\'' else value

    def _check_yaml(self, file_path: str, content: str) -> List[Detection]:
        detections = []
        for i, line in enumerate(split_lines(content), start=1):
            if not line.strip() or line.strip().startswith('#'):
                continue
            m = self._YAML_LINE_RE.match(line)
            if m and is_secret_name(m.group(2)) and self._looks_like_secret(m.group(3).strip(), m.group(2)):
                detections.append(self.create_detection(
                    file_path=file_path, line=i, column=len(m.group(1)) + 1,
                    message=f"{self.message}: {m.group(2)}",
                    suggestion="Use an environment variable reference or secrets injection",
                    context=f"{m.group(2)}: {self._redact(m.group(3).strip())}",
                ))
        return detections

    def _check_toml(self, file_path: str, content: str) -> List[Detection]:
        detections = []
        for i, line in enumerate(split_lines(content), start=1):
            if not line.strip() or line.strip().startswith('#'):
                continue
            m = self._TOML_LINE_RE.match(line.strip())
            if m and is_secret_name(m.group(1)) and self._looks_like_secret(m.group(2), m.group(1)):
                detections.append(self.create_detection(
                    file_path=file_path, line=i, column=1,
                    message=f"{self.message}: {m.group(1)}",
                    suggestion="Use an environment variable reference",
                    context=f"{m.group(1)} = {self._redact(m.group(2))}",
                ))
        return detections

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _looks_like_secret(self, value: str, name: str) -> bool:
        """Return True if value appears to be a real secret, not a placeholder."""
        # Always flag known-bad prefixes regardless of length
        if value.startswith(_KNOWN_SECRET_PREFIXES):
            return True
        # Skip clearly safe patterns
        if _SAFE_VALUE_RE.match(value):
            return False
        # A URL is not itself a hardcoded credential (BACK-1010, e.g.
        # API_KEY_URL = "https://provider.example/get-key" — the *name*
        # matches the secret pattern, the *value* is just where to go get one)
        if _URL_VALUE_RE.match(value):
            return False
        # Skip very short values (real secrets are at least 6 chars)
        if len(value) < _MIN_VALUE_LENGTH:
            return False
        # Skip known placeholder words
        if value.lower() in _SAFE_VALUE_WORDS:
            return False
        if any(word in value.lower() for word in ('example', 'placeholder', 'your_', 'your-', 'dummy', 'fake')):
            return False
        # A plain alphabetic/underscore label (no digits or other punctuation)
        # is almost never a real secret value -- it's a label/enum/field-name
        # constant whose *name* happens to match the secret pattern (BACK-1010,
        # e.g. CONF_SECRET = "secret", TOKEN_TYPE_NORMAL = "normal",
        # TOKEN_TYPE_LONG_LIVED_ACCESS_TOKEN = "long_lived_access_token"). Real
        # secrets have structure (digits, symbols, mixed segments); dictionary
        # words and snake_case tags don't.
        # NULs around a label mark a sentinel key no real input can collide with (BACK-3092).
        if _LABEL_VALUE_RE.match(value.strip('\x00')):
            return False
        # A version specifier (dependency-manifest pin) is not a secret
        # (BACK-1105).
        if _VERSION_SPEC_RE.match(value):
            return False
        # BACK-3101: a computed value (a GitHub Actions expression in a cache key), a package
        # coordinate, and a sentence (an error message named after what it reports).
        if '${{' in value or _COORDINATE_RE.match(value):
            return False
        return bool(_PASSWORD_NAME_RE.search(name)) or not self._is_words_or_public(value, name)

    @staticmethod
    def _is_words_or_public(value: str, name: str) -> bool:
        return bool(len(value.split()) >= _PROSE_WORDS or _WORDS_VALUE_RE.match(value) or _PUBLIC_NAME_RE.search(name)
                    or _REGEX_VALUE_RE.search(value) or _QUALIFIED_NAME_RE.match(value))

    def _redact(self, value: str) -> str:
        if len(value) <= 4:
            return '***'
        return value[:2] + '***' + value[-2:]

    @staticmethod
    def _ext(file_path: str) -> str:
        from pathlib import Path
        return Path(file_path).suffix.lower()

    @staticmethod
    def _is_env_file(file_path: str) -> bool:
        from pathlib import Path
        name = Path(file_path).name
        return name == '.env' or name.startswith('.env.') or name.endswith('.env')
