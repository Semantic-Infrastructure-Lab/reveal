"""High-severity rules on real repositories: what each flagged wrongly, and what it must keep.

BACK-3108: B001, B004, B005, M103 and S001, found by reading `check` over 19 pinned corpora.
"""
import os
import pytest

from reveal.rules.bugs.B001 import B001
from reveal.rules.bugs.B004 import B004
from reveal.rules.bugs.B005 import B005
from reveal.rules.maintainability.M103 import M103
from reveal.rules.security.S001 import S001
from reveal.registry import get_analyzer


def _hits(rule, path, text=None):
    if text is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    structure = get_analyzer(str(path))(str(path)).get_structure()
    return rule().check(str(path), structure, path.read_text(encoding='utf-8'))


# --- B001: a handler that rethrows swallows nothing

@pytest.mark.parametrize('body, count', [
    ('delete p;\n  throw;', 0),
    ('if (x) { throw; }', 1),          # another path swallows
    ('return 0;', 1),
    ('throw std::runtime_error("x");', 0),
    ('auto f = [] { throw; };', 1),    # inside a function that may never run
])
def test_b001_cpp(tmp_path, body, count):
    assert len(_hits(B001, tmp_path / 'a.cpp', f'int f() {{ try {{ g(); }} catch (...) {{\n  {body}\n }} return 1; }}\n')) == count


@pytest.mark.parametrize('body, count', [('Clean(); throw;', 0), ('return 0;', 1)])
def test_b001_csharp(tmp_path, body, count):
    assert len(_hits(B001, tmp_path / 'a.cs', f'class A {{ int F() {{ try {{ G(); }} catch {{ {body} }} return 1; }} }}\n')) == count


def test_b001_python_rethrow(tmp_path):
    assert _hits(B001, tmp_path / 'a.py', 'try:\n    f()\nexcept:\n    clean()\n    raise\n') == []
    assert len(_hits(B001, tmp_path / 'b.py', 'try:\n    f()\nexcept:\n    pass\n')) == 1


# --- B004: read from the syntax tree, not from text with the strings cut out

@pytest.mark.parametrize('body, count', [
    ("# django's zone\n        return self.first('timezone')", 0),
    ('yield 1', 0),
    ('raise NotImplementedError', 0),
    ('...', 0),
    ('self.x = 1', 1),
    ('def inner():\n            return 1\n        self.f = inner', 1),
    ('return', 1),
])
def test_b004(tmp_path, body, count):
    assert len(_hits(B004, tmp_path / 'a.py', f'class A:\n    @property\n    def p(self):\n        {body}\n')) == count


@pytest.mark.parametrize('decorator', ['@abc.abstractmethod', '@abstractmethod'])
def test_b004_abstract(tmp_path, decorator):
    assert _hits(B004, tmp_path / 'a.py', f'class A:\n    @property\n    {decorator}\n    def p(self):\n        """Doc."""\n') == []


def test_b004_a_documented_none(tmp_path):
    source = 'class A:\n    @property\n    def p(self) -> {}:\n        """None unless a subclass has one."""\n'
    assert _hits(B004, tmp_path / 'a.py', source.format('str | None')) == []
    assert _hits(B004, tmp_path / 'b.py', source.format('Optional[str]')) == []
    assert len(_hits(B004, tmp_path / 'c.py', source.format('str'))) == 1


# --- B005: absence is provable only for a path the runtime reads as one

@pytest.mark.parametrize('source', [
    'define("ace/a", ["require"], function(require, exports, module) {\n  var b = require("./b");\n});\n',
    '(function e(t,n,r){})({1:[function(require,module,exports){ require("./b"); },{}]});\n',
    '(function (mod) {\n  if (typeof exports == "object" && typeof module == "object")\n    mod(require("../lib/cm"));\n'
    '  else mod(CodeMirror);\n})(f);\n',
    'import type { Route } from "./+types/home";\n',
])
def test_b005_not_a_missing_file(tmp_path, source):
    assert _hits(B005, tmp_path / 'a.ts' if 'import type' in source else tmp_path / 'a.js', source) == []


def test_b005_bundler_query_names_the_file_before_it(tmp_path):
    (tmp_path / 'print.css').write_text('', encoding='utf-8')
    assert _hits(B005, tmp_path / 'a.ts', 'import u from "./print.css?url";\n') == []
    assert len(_hits(B005, tmp_path / 'b.ts', 'import u from "./gone.css?url";\n')) == 1


def test_b005_a_name_windows_cannot_hold_is_missing_not_an_error(tmp_path, monkeypatch):
    """Windows answers stat('gone.css?url') with ERROR_INVALID_NAME (123), not 'not found' (BACK-3108)."""
    real = os.stat

    def windows_stat(path, *args, **kwargs):
        if '?' in str(path):
            error = OSError(22, 'The filename, directory name, or volume label syntax is incorrect', str(path))
            error.winerror = 123
            raise error
        return real(path, *args, **kwargs)

    monkeypatch.setattr(os, 'stat', windows_stat)
    assert len(_hits(B005, tmp_path / 'b.ts', 'import u from "./gone.css?url";\n')) == 1


def test_b005_an_exported_path_may_be_a_build_product(tmp_path):
    for name, text in {'package.json': '{"workspaces": ["packages/*"]}',
                       'packages/lib/package.json': '{"name": "@o/lib", "exports": {"./css": "./dist/index.css"}}'}.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding='utf-8')
    assert _hits(B005, tmp_path / 'packages/app/a.ts', 'import "@o/lib/css";\n') == []


def _repo(tmp_path, files):
    for name, text in {'.git/HEAD': 'ref: refs/heads/main\n', **files}.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding='utf-8')


@pytest.mark.parametrize('name, source', [
    ('web/a.ts', 'import { T } from "../db/generated/types";\n'),
    ('web/a.ts', 'import v from "./version";\n'),
    ('web/a.ts', 'import { docs } from "mdx:collections/server";\n'),
    ('pkg/m.py', 'from pkg._version import version\n'),
    ('pkg/m.py', 'from ._version import version\n'),
])
def test_b005_a_gitignored_target_is_built_not_missing(tmp_path, name, source):
    """BACK-3112: git leaves the file out of every checkout, so its absence proves nothing."""
    _repo(tmp_path, {'.gitignore': '/web/version.ts\n_version.py\n.source\n', 'db/.gitignore': 'generated/\n',
                     'pkg/__init__.py': '',
                     'web/tsconfig.json': '{"compilerOptions": {"paths": {"mdx:collections/*": [".source/*"]}}}'})
    assert _hits(B005, tmp_path / name, source) == []


@pytest.mark.parametrize('name, source', [
    ('web/a.ts', 'import { T } from "../db/types";\n'),
    ('pkg/m.py', 'from pkg.gone import version\n'),
    ('pkg/m.py', 'from .gone import version\n'),
])
def test_b005_a_missing_target_git_tracks_is_still_reported(tmp_path, name, source):
    _repo(tmp_path, {'.gitignore': '_version.py\n', 'db/.gitignore': 'generated/\n', 'pkg/__init__.py': ''})
    assert len(_hits(B005, tmp_path / name, source)) == 1


def test_b005_still_reports_missing_files(tmp_path):
    assert len(_hits(B005, tmp_path / 'a.js', 'const b = require("./b");\nfunction f() { return require("./c"); }\n')) == 2
    assert len(_hits(B005, tmp_path / 'b.ts', 'import { x } from "./x";\nimport type { T } from "./t";\n')) == 2


# --- M103: a package inside the package has its own version

def test_m103_only_the_projects_own_package(tmp_path):
    (tmp_path / 'pyproject.toml').write_text('[project]\nname = "app"\nversion = "2.0.0"\n', encoding='utf-8')
    assert len(_hits(M103, tmp_path / 'app' / '__init__.py', '__version__ = "1.0.0"\n')) == 1
    assert _hits(M103, tmp_path / 'app' / '_vendor' / 'dateutil' / '__init__.py', '__version__ = "2.9.0"\n') == []


# --- S001: names and public keys are not secrets

@pytest.mark.parametrize('line', [
    'DATA_TIME_METADATA_KEY = "dagster/data_time"',
    'COMPONENTS_KEY_PREFIX = "dagster-app-managed-components"',
    'RUN_URL_KEY = "external run url"',
    'EXPORT_PUBLIC_KEY = "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8A"',
    'source_line_pat = r"^.*[/x](.*:)\\d+"',
    'AUTHENTICATE_USERNAME = "svc-user1"',
    'AUTH_USER_EMAIL = "testuser@mail.com"',
])
def test_s001_names(tmp_path, line):
    assert _hits(S001, tmp_path / 'a.py', line + '\n') == []


@pytest.mark.parametrize('line', [
    'DB_PASSWORD = "correct-horse-battery"',
    'API_KEY = "aGVsbG8/d29ybGRfaXM"',
    'SECRET_KEY = "xKqLmZpRtVwYbNcD"[0:] or "x"\nAPI_TOKEN = "q8Zr2LmP0xVb"',
    'PRIVATE_KEY = "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8A"',
])
def test_s001_secrets(tmp_path, line):
    assert len(_hits(S001, tmp_path / 'a.py', line + '\n')) == 1


@pytest.mark.parametrize('name, line', [
    ('.env.example', 'NEXTAUTH_SECRET="secret"'),
    ('.env', "ENCRYPTION_KEY='CAFEBABE'"),
    ('pod.yaml', '  key: node.kubernetes.io/not-ready'),
    ('pod.yaml', '  secretName: small-deployment-10'),
])
def test_s001_config_labels(tmp_path, name, line):
    assert _hits(S001, tmp_path / name, line + '\n') == []


@pytest.mark.parametrize('name, line', [
    ('.env', 'NEXTAUTH_SECRET="q8Zr2LmP0xVb"'),
    ('.env', 'SMTP_PASSWORD="hunter2-prod"'),
    ('.env', 'DB_PASSWORD="q8.*Zr2^Lm"'),
    ('pod.yaml', '  api_key: q8Zr2LmP0xVb'),
    ('pod.yaml', '  password: correct-horse-battery'),
    ('.env', 'API_KEY=sk-proj-abcdef0123456789'),
])
def test_s001_config_secrets(tmp_path, name, line):
    assert len(_hits(S001, tmp_path / name, line + '\n')) == 1
