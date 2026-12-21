"""Tests for reveal surface subcommand."""

import json
import os
import sys
import tempfile
import textwrap
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import pytest

from reveal.adapters.ast.nav_surface import (
    _get_open_mode,
    _is_env_access,
    _is_fs_write,
    _is_http_route,
    _is_mock_patch_decorator,
)
from functools import partial
from reveal.cli.routing.declared import create_declared_parser, run_declared_command
from reveal.adapters.surface import (
    _SURFACE_SCANNERS,
    _is_test_file,
    _scan_surface,
    _supported_coverage_languages,
)
from reveal.registry import language_for_extension
from reveal.rendering.adapters.surface import surface_text
create_surface_parser = partial(create_declared_parser, 'surface')
run_surface = partial(run_declared_command, 'surface')

# BACK-1149: component-layer test -- calls a reveal.cli.* handler function directly, not through reveal.main
pytestmark = pytest.mark.component


def _write(directory: str, filename: str, content: str) -> str:
    path = os.path.join(directory, filename)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write(textwrap.dedent(content))
    return path


class TestIsTestFile(unittest.TestCase):
    """BACK-1244/BACK-1252: _is_test_file backs the http-surface
    test_origin field -- 3 of _SURFACE_SCANNERS' 11 languages (PHP, Swift,
    Kotlin) had NO test-file detection at all before this ticket
    consolidated onto the shared, now-PascalCase-aware is_test_filename()."""

    def test_every_scanner_language_has_some_test_detection(self):
        # Regression guard for the exact gap this ticket closed: a scanner
        # language with zero recognized test-filename shape anywhere would
        # make test_origin silently always False for that language.
        samples = {
            '.py': 'test_user.py', '.ts': 'user.test.ts', '.tsx': 'user.test.tsx',
            '.js': 'user.test.js', '.jsx': 'user.test.jsx', '.mjs': 'user.test.mjs',
            '.cjs': 'user.test.cjs', '.mts': 'user.test.mts', '.cts': 'user.test.cts',
            '.java': 'UserTest.java',
            '.cs': 'UserTests.cs', '.php': 'UserTest.php', '.swift': 'UserTests.swift',
            '.kt': 'UserTest.kt', '.kts': 'UserTest.kts', '.rb': 'user_spec.rb',
            '.rake': 'user_test.rake', '.gemspec': 'user_test.gemspec', '.ru': 'user_test.ru',
            '.go': 'user_test.go', '.rs': 'user_test.rs',
            '.cpp': 'user_test.cpp', '.hpp': 'user_tests.hpp',
            '.cc': 'user_tests.cc', '.cxx': 'user_tests.cxx',
            '.hxx': 'user_tests.hxx', '.hh': 'user_tests.hh', '.h++': 'user_tests.h++',
        }
        covered_extensions = {ext for spec in _SURFACE_SCANNERS for ext in spec.extensions}
        for ext in covered_extensions:
            self.assertIn(ext, samples, f'{ext} has no sample in this test -- add one')
            self.assertTrue(
                _is_test_file(Path(samples[ext])),
                f'{ext}: {samples[ext]} not recognized as a test file',
            )

    def test_php_swift_kotlin_not_false_positive_on_real_files(self):
        self.assertFalse(_is_test_file(Path('UserController.php')))
        self.assertFalse(_is_test_file(Path('NetworkClient.swift')))
        self.assertFalse(_is_test_file(Path('UserRepository.kt')))


class TestSupportedCoverageLanguages(unittest.TestCase):
    """BACK-888: the coverage census's supported-language set must derive from
    _SURFACE_SCANNERS, not a hand-maintained literal that can silently drift
    from it (design doc BACK884_COVERAGE_CENSUS_UNIFICATION finding #3)."""

    def test_covers_every_scanner_extension(self):
        got = _supported_coverage_languages()
        for spec in _SURFACE_SCANNERS:
            for ext in spec.extensions:
                lang = language_for_extension(ext)
                if lang:
                    self.assertIn(lang, got, f'{ext} -> {lang} missing from coverage set')

    def test_no_extra_languages_beyond_scanners(self):
        # Every returned language key must be reachable from some scanner's
        # extensions — guards against a stale entry left in after a scanner
        # is removed.
        got = _supported_coverage_languages()
        reachable = {
            language_for_extension(ext)
            for spec in _SURFACE_SCANNERS
            for ext in spec.extensions
        }
        reachable.discard(None)
        self.assertEqual(got, reachable)


class TestCreateSurfaceParser(unittest.TestCase):

    def test_parser_exists(self):
        parser = create_surface_parser()
        self.assertIsNotNone(parser)

    def test_defaults(self):
        parser = create_surface_parser()
        args = parser.parse_args([])
        self.assertEqual(args.path, '.')
        self.assertFalse(hasattr(args, 'type'))
        self.assertFalse(hasattr(args, 'top'))

    def test_type_flag(self):
        parser = create_surface_parser()
        args = parser.parse_args(['--type', 'env'])
        self.assertEqual(args.kind, 'env')  # --type is kind's legacy flag (BACK-2623)

    def test_top_flag(self):
        parser = create_surface_parser()
        args = parser.parse_args(['--top', '20'])
        self.assertEqual(args.top, '20')


class TestClassifiers(unittest.TestCase):

    def test_is_http_route_flask(self):
        self.assertTrue(_is_http_route("app.route('/path')"))

    def test_is_http_route_fastapi_get(self):
        self.assertTrue(_is_http_route("router.get('/items')"))

    def test_is_http_route_post(self):
        self.assertTrue(_is_http_route("app.post('/create')"))

    def test_is_http_route_false(self):
        self.assertFalse(_is_http_route("app.command('deploy')"))

    def test_is_http_route_mock_patch_not_route(self):
        self.assertFalse(_is_http_route("mock.patch('payment.tasks.send_email')"))

    def test_is_http_route_mocker_patch_not_route(self):
        self.assertFalse(_is_http_route("mocker.patch('some.module.Class')"))

    def test_is_http_route_unittest_mock_patch_not_route(self):
        self.assertFalse(_is_http_route("unittest.mock.patch('package.module')"))

    def test_is_http_route_real_patch_endpoint(self):
        self.assertTrue(_is_http_route("app.patch('/items/{id}')"))

    def test_is_mock_patch_decorator_mock(self):
        self.assertTrue(_is_mock_patch_decorator("mock.patch('module.Class')"))

    def test_is_mock_patch_decorator_mocker(self):
        self.assertTrue(_is_mock_patch_decorator("mocker.patch('module.func')"))

    def test_is_mock_patch_decorator_unittest(self):
        self.assertTrue(_is_mock_patch_decorator("unittest.mock.patch('mod.fn')"))

    def test_is_mock_patch_decorator_bare_patch(self):
        self.assertTrue(_is_mock_patch_decorator("patch('module.func')"))

    def test_is_mock_patch_decorator_real_route_false(self):
        self.assertFalse(_is_mock_patch_decorator("app.patch('/endpoint')"))

    # CLI-command and MCP-tool classification are both provenance-based
    # (BACK-534, BACK-786), not a string heuristic — covered by
    # TestCliCommandProvenance / TestMcpToolProvenance below.

    def test_is_env_access_os_getenv(self):
        self.assertTrue(_is_env_access("os.getenv"))

    def test_is_env_access_os_environ_get(self):
        self.assertTrue(_is_env_access("os.environ.get"))

    def test_is_env_access_environ_get(self):
        self.assertTrue(_is_env_access("environ.get"))

    def test_is_env_access_getenv(self):
        self.assertTrue(_is_env_access("getenv"))

    def test_is_env_access_dunder_getitem(self):
        self.assertTrue(_is_env_access("os.environ.__getitem__"))

    def test_is_env_access_false_os_path_join(self):
        self.assertFalse(_is_env_access("os.path.join"))

    def test_is_env_access_false_dict_get(self):
        self.assertFalse(_is_env_access("trade.get"))

    def test_is_env_access_false_md_get(self):
        self.assertFalse(_is_env_access("md.get"))

    def test_is_env_access_false_regime_get(self):
        self.assertFalse(_is_env_access("REGIME_SIZE_MULT.get"))

    def test_is_env_access_false_bare_get(self):
        self.assertFalse(_is_env_access("get"))


class TestScopeKey(unittest.TestCase):
    """BACK-884: _scan_surface's 'scope' key (broader per-language census,
    not gated to surface's supported set like 'coverage') is additive and
    doesn't disturb the existing coverage block."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def test_scope_present_alongside_coverage(self):
        _write(self.tmp, 'app.py', 'x = 1\n')
        _write(self.tmp, 'mod.lua', 'x = 1\n')
        report = _scan_surface(Path(self.tmp))
        self.assertIn('coverage', report)
        self.assertIn('scope', report)
        langs = {e['language']: e['files'] for e in report['scope']['languages']}
        self.assertEqual(langs, {'Python': 1, 'Lua': 1})
        self.assertEqual(report['scope']['total_code_files'], 2)

    def test_scope_includes_capability_tier(self):
        _write(self.tmp, 'app.py', 'x = 1\n')
        report = _scan_surface(Path(self.tmp))
        entry = report['scope']['languages'][0]
        self.assertEqual(entry['language'], 'Python')
        self.assertIn('capability_tier', entry)


class TestScanSurface(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def test_finds_env_vars(self):
        _write(self.tmp, 'app.py', '''\
            import os
            DB_URL = os.getenv('DATABASE_URL')
            SECRET = os.environ.get('SECRET_KEY')
        ''')
        report = _scan_surface(Path(self.tmp))
        env = report['surfaces']['env']
        names = [e['name'] for e in env]
        self.assertIn('DATABASE_URL', names)
        self.assertIn('SECRET_KEY', names)

    def test_finds_network_imports(self):
        _write(self.tmp, 'client.py', '''\
            import requests
            import httpx
        ''')
        report = _scan_surface(Path(self.tmp))
        net = report['surfaces']['network']
        names = [e['name'] for e in net]
        self.assertIn('requests', names)
        self.assertIn('httpx', names)

    def test_finds_db_imports(self):
        _write(self.tmp, 'db.py', '''\
            import psycopg2
            import redis
        ''')
        report = _scan_surface(Path(self.tmp))
        db = report['surfaces']['db']
        names = [e['name'] for e in db]
        self.assertIn('psycopg2', names)
        self.assertIn('redis', names)

    def test_finds_sdk_imports(self):
        _write(self.tmp, 'ai.py', '''\
            import anthropic
            import openai
        ''')
        report = _scan_surface(Path(self.tmp))
        sdk = report['surfaces']['sdk']
        names = [e['name'] for e in sdk]
        self.assertIn('anthropic', names)
        self.assertIn('openai', names)

    def test_boto3_classified_sdk_not_db(self):
        _write(self.tmp, 'aws.py', '''\
            import boto3
            import botocore
        ''')
        report = _scan_surface(Path(self.tmp))
        sdk_names = [e['name'] for e in report['surfaces']['sdk']]
        db_names = [e['name'] for e in report['surfaces']['db']]
        self.assertIn('boto3', sdk_names)
        self.assertIn('botocore', sdk_names)
        self.assertNotIn('boto3', db_names)
        self.assertNotIn('botocore', db_names)

    def test_finds_additional_sdk_imports(self):
        _write(self.tmp, 'llm.py', '''\
            import litellm
            import anthropic_bedrock
        ''')
        report = _scan_surface(Path(self.tmp))
        names = [e['name'] for e in report['surfaces']['sdk']]
        self.assertIn('litellm', names)
        self.assertIn('anthropic_bedrock', names)

    def test_finds_additional_db_imports(self):
        _write(self.tmp, 'stores.py', '''\
            import clickhouse_driver
            import confluent_kafka
            import supabase
            import minio
        ''')
        report = _scan_surface(Path(self.tmp))
        names = [e['name'] for e in report['surfaces']['db']]
        self.assertIn('clickhouse_driver', names)
        self.assertIn('confluent_kafka', names)
        self.assertIn('supabase', names)
        self.assertIn('minio', names)

    def test_httpcore_classified_network(self):
        _write(self.tmp, 'transport.py', 'import httpcore\n')
        report = _scan_surface(Path(self.tmp))
        names = [e['name'] for e in report['surfaces']['network']]
        self.assertIn('httpcore', names)

    def test_finds_http_routes(self):
        _write(self.tmp, 'routes.py', '''\
            from flask import Flask
            app = Flask(__name__)
            @app.route('/health', methods=['GET'])
            def health():
                return 'ok'
            @app.post('/create')
            def create():
                pass
        ''')
        report = _scan_surface(Path(self.tmp))
        http = report['surfaces']['http']
        self.assertGreater(len(http), 0)
        paths = [e.get('path', '') for e in http]
        self.assertIn('/health', paths)

    def test_finds_cli_arguments(self):
        _write(self.tmp, 'cli.py', '''\
            import argparse
            parser = argparse.ArgumentParser()
            parser.add_argument('--verbose', action='store_true')
            parser.add_argument('--output', type=str)
        ''')
        report = _scan_surface(Path(self.tmp))
        cli = report['surfaces']['cli']
        names = [e['name'] for e in cli]
        self.assertIn('--verbose', names)
        self.assertIn('--output', names)

    def test_bare_name_decorator_matching_command_is_not_a_cli_surface(self):
        # BACK-533: must not crash on a bare @command decorator.
        # BACK-534: a locally-defined (non-click/typer) @command is NOT a CLI
        # surface — name-only matching used to report it (the 39%-FP class).
        _write(self.tmp, 'entity.py', '''\
            def command(func):
                return func

            class Thing:
                @property
                @command
                def value(self):
                    return 1
        ''')
        report = _scan_surface(Path(self.tmp))
        cli = report['surfaces']['cli']
        names = [e['name'] for e in cli]
        self.assertNotIn('value', names)

    def test_finds_fs_writes(self):
        _write(self.tmp, 'writer.py', '''\
            def save(path, data):
                with open(path, 'w') as f:
                    f.write(data)
        ''')
        report = _scan_surface(Path(self.tmp))
        fs = report['surfaces']['fs']
        self.assertGreater(len(fs), 0)

    def test_finds_env_subscript_forms(self):
        # BACK-777: os.environ['X'] read/write is ast.Subscript, not ast.Call —
        # structurally invisible to the old ast.Call-only dispatch.
        _write(self.tmp, 'app.py', '''\
            import os
            READ = os.environ['DATABASE_URL']
            os.environ['SECRET_KEY'] = 'x'
            os.environ.setdefault('DEFAULT_KEY', '1')
            os.environ.pop('REMOVE_KEY', None)
            os.putenv('PUTENV_KEY', '2')
        ''')
        report = _scan_surface(Path(self.tmp))
        names = [e['name'] for e in report['surfaces']['env']]
        self.assertIn('DATABASE_URL', names)
        self.assertIn('SECRET_KEY', names)
        self.assertIn('DEFAULT_KEY', names)
        self.assertIn('REMOVE_KEY', names)
        self.assertIn('PUTENV_KEY', names)

    def test_fs_write_excludes_non_file_receivers(self):
        # BACK-778: a bare tail-match on .write/.writelines fired on any
        # receiver, including sys.stdout and io.StringIO() — neither touches
        # the filesystem.
        _write(self.tmp, 'app.py', '''\
            import sys
            import io
            def f():
                sys.stdout.write("hello")
                io.StringIO().write("world")
        ''')
        report = _scan_surface(Path(self.tmp))
        fs = report['surfaces']['fs']
        self.assertEqual(fs, [])

    def test_fs_write_chained_open_not_double_counted(self):
        # BACK-778: open(path, 'w').write(data) used to report twice — once
        # for the open() call (correct target=path) and once for the chained
        # .write() call (target=data, the wrong thing entirely).
        _write(self.tmp, 'app.py', '''\
            def f():
                open('/tmp/real.txt', 'w').write('data')
        ''')
        report = _scan_surface(Path(self.tmp))
        fs = report['surfaces']['fs']
        self.assertEqual(len(fs), 1)
        self.assertEqual(fs[0]['name'], 'open')
        self.assertEqual(fs[0]['target'], '/tmp/real.txt')  # noqa: win-path (target string, never a Path)

    def test_type_filter(self):
        _write(self.tmp, 'app.py', '''\
            import os
            import requests
            DB = os.getenv('DB_URL')
        ''')
        report = _scan_surface(Path(self.tmp), type_filter='env')
        self.assertIn('env', report['surfaces'])
        self.assertNotIn('network', report['surfaces'])

    def test_empty_directory_returns_zero(self):
        report = _scan_surface(Path(self.tmp))
        self.assertEqual(report['total'], 0)

    def test_total_sum_matches_surfaces(self):
        _write(self.tmp, 'app.py', '''\
            import os, requests
            X = os.getenv('KEY')
        ''')
        report = _scan_surface(Path(self.tmp))
        counted = sum(len(v) for v in report['surfaces'].values())
        self.assertEqual(report['total'], counted)

    def test_syntax_error_file_skipped(self):
        _write(self.tmp, 'bad.py', 'def broken(\n')
        report = _scan_surface(Path(self.tmp))
        self.assertEqual(report['total'], 0)

    def test_mock_patch_decorator_not_counted_as_http_route(self):
        _write(self.tmp, 'test_tasks.py', '''\
            import unittest
            from unittest.mock import patch
            class TestPayment(unittest.TestCase):
                @patch('payment.tasks.send_email')
                @patch('payment.gateway.charge')
                def test_process(self, mock_charge, mock_email):
                    pass
                @patch('payment.tasks.refund')
                def test_refund(self, mock_refund):
                    pass
        ''')
        report = _scan_surface(Path(self.tmp))
        http = report['surfaces']['http']
        self.assertEqual(http, [], f"Expected no HTTP routes but got: {http}")

    def test_vendor_dir_excluded_from_surface(self):
        _write(self.tmp, 'app.py', 'import os\nDB = os.getenv("REAL_KEY")\n')
        _write(self.tmp, 'venv/lib/site-packages/some_lib/client.py',
               'import os\nX = os.getenv("VENV_KEY")\n')
        _write(self.tmp, 'site-packages/dep/utils.py',
               'import os\nY = os.getenv("SITE_PACKAGES_KEY")\n')
        report = _scan_surface(Path(self.tmp))
        env_names = [e['name'] for e in report['surfaces']['env']]
        self.assertIn('REAL_KEY', env_names)
        self.assertNotIn('VENV_KEY', env_names)
        self.assertNotIn('SITE_PACKAGES_KEY', env_names)

    def test_header_only_cpp_class_reaches_surface_scan(self):
        """BACK-630: a .h with no sibling .cpp (Godot-style) must not be invisible."""
        _write(self.tmp, 'cfg.h', '''\
            class Config {
            public:
                void load() { auto k = std::getenv("PORT"); }
            };
        ''')
        report = _scan_surface(Path(self.tmp))
        self.assertIn('PORT', [e['name'] for e in report['surfaces']['env']])

    def test_plain_c_header_excluded_from_cpp_surface_scan(self):
        """A genuine C header (no C++-only markers) must not enter cpp mode."""
        _write(self.tmp, 'widget.h', '''\
            struct Widget { int value; };
            int widget_compute(struct Widget *w);
        ''')
        report = _scan_surface(Path(self.tmp))
        self.assertEqual(report['total'], 0)

    def test_http_route_from_request_spec_tagged_test_origin(self):
        """BACK-1244: a route-shaped call inside an RSpec request spec is
        AST-identical to a real route declaration -- surface:// can't tell
        them apart at the call-shape level, so it must at least disclose
        which entries came from a test file rather than presenting a mixed
        route table as undifferentiated."""
        _write(self.tmp, 'config/routes.rb', '''\
            Rails.application.routes.draw do
              resources :admin_users
            end
        ''')
        _write(self.tmp, 'spec/requests/admin_spec.rb', '''\
            RSpec.describe "Admin", type: :request do
              it "lists users" do
                get '/admin/users'
              end
            end
        ''')
        report = _scan_surface(Path(self.tmp))
        entries = report['surfaces']['http']
        # resources :admin_users is its 7 routes (BACK-1417), none test-sourced
        by_origin = {e['path']: e['test_origin'] for e in entries}
        self.assertEqual(len(entries), 8)
        self.assertTrue(by_origin['/admin/users'])
        self.assertFalse(by_origin['/admin_users/:id'])
        self.assertTrue(
            any('test files' in limit for limit in report['meta']['known_limits'])
        )

    def test_http_route_from_real_route_file_not_tagged_test_origin(self):
        """A route declared in config/routes.rb (not a test path) must not
        be flagged test_origin, and no test-origin known_limits entry
        should appear when nothing came from a test file."""
        _write(self.tmp, 'config/routes.rb', '''\
            Rails.application.routes.draw do
              get "/health", to: "health#index"
            end
        ''')
        report = _scan_surface(Path(self.tmp))
        entries = report['surfaces']['http']
        self.assertEqual(len(entries), 1)
        self.assertFalse(entries[0]['test_origin'])
        self.assertFalse(
            any('test files' in limit for limit in report['meta']['known_limits'])
        )


class TestCliCommandProvenance(unittest.TestCase):
    """BACK-534: @command is a CLI surface only with click/typer provenance."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def _cli_names(self):
        report = _scan_surface(Path(self.tmp))
        return [e['name'] for e in report['surfaces']['cli'] if e.get('type') == 'command']

    def test_click_and_typer_and_subgroups_detected(self):
        _write(self.tmp, 'app.py', '''\
            import click
            import typer

            app = typer.Typer()

            @click.group()
            def cli():
                pass

            @cli.command()
            def deploy():
                pass

            @cli.group()
            def db():
                pass

            @db.command()
            def migrate():
                pass

            @app.command()
            def serve():
                pass
        ''')
        names = self._cli_names()
        self.assertIn('deploy', names)
        self.assertIn('migrate', names)   # sub-group command
        self.assertIn('serve', names)     # typer

    def test_unrelated_command_decorator_excluded(self):
        # An entity-style @command from a non-CLI framework (the home-assistant
        # 39%-false-positive case) must not be reported as a CLI surface.
        _write(self.tmp, 'entity.py', '''\
            from homeassistant.core import command

            class Light:
                @command
                def turn_on(self):
                    pass

                @command
                def turn_off(self):
                    pass
        ''')
        self.assertEqual(self._cli_names(), [])

    def test_command_on_unknown_object_excluded(self):
        # `.command()` on an object of unresolved provenance is not a CLI surface.
        _write(self.tmp, 'thing.py', '''\
            class Registry:
                def command(self, fn):
                    return fn

            reg = Registry()

            @reg.command()
            def handle():
                pass
        ''')
        self.assertEqual(self._cli_names(), [])

    def test_aliased_click_import_detected(self):
        _write(self.tmp, 'aliased.py', '''\
            from click import command as ccmd

            @ccmd()
            def run():
                pass
        ''')
        self.assertIn('run', self._cli_names())


class TestMcpToolProvenance(unittest.TestCase):
    """BACK-786: @x.tool() is an MCP surface only with mcp/fastmcp provenance —
    same shape as BACK-534's CLI-command fix."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def _mcp_names(self):
        report = _scan_surface(Path(self.tmp))
        return [e['name'] for e in report['surfaces']['mcp']]

    def test_fastmcp_instance_tool_detected(self):
        _write(self.tmp, 'server.py', '''\
            from mcp.server.fastmcp import FastMCP

            mcp = FastMCP("demo")

            @mcp.tool()
            def add(x: int, y: int) -> int:
                return x + y
        ''')
        self.assertIn('add', self._mcp_names())

    def test_aliased_fastmcp_constructor_detected(self):
        _write(self.tmp, 'server.py', '''\
            from fastmcp import FastMCP as MCPServer

            server = MCPServer("demo")

            @server.tool()
            def ping() -> str:
                return "pong"
        ''')
        self.assertIn('ping', self._mcp_names())

    def test_bare_tool_import_detected(self):
        _write(self.tmp, 'server.py', '''\
            from mcp.server.fastmcp import tool

            @tool
            def echo(x: str) -> str:
                return x
        ''')
        self.assertIn('echo', self._mcp_names())

    def test_unrelated_tool_decorator_excluded(self):
        # LangChain's @tool is a different concept entirely, not MCP — same
        # bare decorator name, no mcp/fastmcp provenance.
        _write(self.tmp, 'agent.py', '''\
            from langchain.tools import tool

            @tool
            def search(query: str) -> str:
                """Look something up."""
                return query
        ''')
        self.assertEqual(self._mcp_names(), [])

    def test_tool_on_unknown_object_excluded(self):
        _write(self.tmp, 'toolbox.py', '''\
            class Toolbox:
                def tool(self, fn):
                    return fn

            tb = Toolbox()

            @tb.tool()
            def hammer():
                pass
        ''')
        self.assertEqual(self._mcp_names(), [])


class TestHttpRouteProvenance(unittest.TestCase):
    """BACK-790: @x.route()/@x.get()/etc is an HTTP surface only with
    Flask/FastAPI provenance — same shape as BACK-534's CLI-command fix."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def _http_paths(self):
        report = _scan_surface(Path(self.tmp))
        return [e['path'] for e in report['surfaces']['http']]

    def test_flask_app_and_blueprint_detected(self):
        _write(self.tmp, 'app.py', '''\
            from flask import Flask, Blueprint

            app = Flask(__name__)
            bp = Blueprint('admin', __name__)

            @app.route('/health')
            def health():
                pass

            @bp.get('/admin/users')
            def users():
                pass
        ''')
        paths = self._http_paths()
        self.assertIn('/health', paths)
        self.assertIn('/admin/users', paths)

    def test_fastapi_app_and_router_detected(self):
        _write(self.tmp, 'app.py', '''\
            from fastapi import FastAPI, APIRouter

            app = FastAPI()
            router = APIRouter()

            @app.get('/items')
            def items():
                pass

            @router.post('/items')
            def create_item():
                pass
        ''')
        paths = self._http_paths()
        self.assertIn('/items', paths)

    def test_route_on_unknown_object_excluded(self):
        # An arbitrary class with a same-named .get()/.route() method (e.g. a
        # cache or dict-like wrapper) is not an HTTP surface (BACK-790).
        _write(self.tmp, 'cache.py', '''\
            class Cache:
                def route(self, path):
                    def deco(fn):
                        return fn
                    return deco

                def get(self, path):
                    def deco(fn):
                        return fn
                    return deco

            cache = Cache()

            @cache.route('/not/a/route')
            def handler():
                pass

            @cache.get('/also/not/a/route')
            def getter():
                pass
        ''')
        self.assertEqual(self._http_paths(), [])

    def test_fastapi_webhooks_subrouter_detected(self):
        # @app.webhooks.post(...) — FastAPI's webhooks sub-router reached as
        # an attribute chain off `app`, not a separately assigned variable.
        _write(self.tmp, 'app.py', '''\
            from fastapi import FastAPI

            app = FastAPI()

            @app.webhooks.post('new-subscription')
            def new_subscription():
                pass
        ''')
        self.assertIn('new_subscription', [
            e['name'] for e in _scan_surface(Path(self.tmp))['surfaces']['http']
        ])

    def test_aliased_flask_import_detected(self):
        _write(self.tmp, 'app.py', '''\
            from flask import Flask as F

            app = F(__name__)

            @app.route('/status')
            def status():
                pass
        ''')
        self.assertIn('/status', self._http_paths())


class TestRenderReport(unittest.TestCase):

    def _capture(self, report, **kwargs):
        return surface_text(report, **kwargs)

    def _empty_report(self, **kwargs):
        base = {
            'path': '/proj',
            'total': 0,
            'surfaces': {k: [] for k in ('cli', 'http', 'mcp', 'env', 'network', 'db', 'sdk', 'fs')},
        }
        base.update(kwargs)
        return base

    def _report_with_env(self, n: int):
        surfs = {k: [] for k in ('cli', 'http', 'mcp', 'network', 'db', 'sdk', 'fs')}
        surfs['env'] = [
            {'type': 'env_var', 'name': f'KEY_{i}', 'expr': 'os.getenv', 'file': 'app.py', 'line': i}
            for i in range(n)
        ]
        return self._empty_report(total=n, surfaces=surfs)

    def test_no_surfaces_shows_message(self):
        out = self._capture(self._empty_report())
        self.assertIn('No external surfaces', out)

    def test_coverage_warning_shown_with_results(self):
        # BACK-518: total>0 but built from a supported-language minority.
        rep = self._report_with_env(3)
        rep['coverage'] = {'warning': '⚠ Analyzed 15 of 1,384 source files. '
                           "Dominant language 'Lua' (1,305 files) is not "
                           'supported by `surface` — the rest of the tree was '
                           'not analyzed.'}
        out = self._capture(rep)
        self.assertIn('⚠ Analyzed 15 of 1,384', out)
        self.assertIn('Lua', out)

    def test_coverage_warning_shown_on_false_clean(self):
        # BACK-518: total==0 that is a false-clean (stray supported files in a
        # mostly-unsupported tree), not a real "no surfaces" verdict. The
        # warning replaces the legacy "No external surfaces" line.
        rep = self._empty_report(coverage={'warning': '⚠ Analyzed 15 of 1,384 '
                                 "source files. Dominant language 'Lua' is not "
                                 'supported by `surface` — the rest of the tree '
                                 'was not analyzed.'})
        out = self._capture(rep)
        self.assertIn('⚠ Analyzed 15 of 1,384', out)
        self.assertNotIn('No external surfaces', out)

    def test_no_warning_when_coverage_clean(self):
        # A supported-majority (or empty coverage) report renders unchanged.
        rep = self._empty_report(coverage={'warning': ''})
        out = self._capture(rep)
        self.assertNotIn('⚠', out)
        self.assertIn('No external surfaces', out)

    def test_shows_path(self):
        out = self._capture(self._empty_report(path='/myproject'))
        self.assertIn('/myproject', out)

    def test_env_section_shown(self):
        surfs = {k: [] for k in ('cli', 'http', 'mcp', 'network', 'db', 'sdk', 'fs')}
        surfs['env'] = [{'type': 'env_var', 'name': 'API_KEY', 'expr': 'os.getenv', 'file': 'app.py', 'line': 5}]
        report = self._empty_report(total=1, surfaces=surfs)
        out = self._capture(report)
        self.assertIn('API_KEY', out)
        self.assertIn('Environment variables', out)

    def test_top_limits_entries_shown(self):
        out = self._capture(self._report_with_env(10), top=3)
        # Only first 3 should appear
        self.assertIn('KEY_0', out)
        self.assertIn('KEY_2', out)
        self.assertNotIn('KEY_3', out)

    def test_top_shows_truncation_hint(self):
        out = self._capture(self._report_with_env(10), top=3)
        self.assertIn('7 more', out)
        self.assertIn('omit --top to see all', out)  # --top is legacy: the hint names no retiring spelling (BACK-2623)

    def test_top_none_shows_all(self):
        out = self._capture(self._report_with_env(10))
        self.assertIn('KEY_9', out)
        self.assertNotIn('more', out)

    def test_top_header_shown_when_limited(self):
        out = self._capture(self._report_with_env(5), top=2)
        self.assertIn('Showing top 2', out)

    def test_top_no_header_when_unlimited(self):
        out = self._capture(self._report_with_env(5))
        self.assertNotIn('Showing top', out)

    def test_top_larger_than_count_shows_all(self):
        out = self._capture(self._report_with_env(3), top=100)
        self.assertIn('KEY_2', out)
        self.assertNotIn('more', out)


class TestRunSurface(unittest.TestCase):

    def test_nonexistent_path_exits_2(self):
        parser = create_surface_parser()
        args = parser.parse_args(['/nonexistent/path'])
        args.format = 'text'
        with self.assertRaises(SystemExit) as cm:
            run_surface(args)
        self.assertEqual(cm.exception.code, 2)

    def test_json_format(self):
        with tempfile.TemporaryDirectory() as d:
            _write(d, 'app.py', 'import os\nX = os.getenv("KEY")\n')
            parser = create_surface_parser()
            args = parser.parse_args([d])
            args.format = 'json'
            buf = StringIO()
            with patch('sys.stdout', buf):
                run_surface(args)
            data = json.loads(buf.getvalue())
            self.assertIn('surfaces', data)
            self.assertIn('env', data['surfaces'])

    def test_json_format_does_not_leak_absolute_scan_root(self):
        """BACK-1215: every surfaces[<category>][].file came straight from the
        per-language scanner's absolute invocation path, never relativized --
        same confidentiality gap as BACK-1212/BACK-1213/BACK-1194."""
        with tempfile.TemporaryDirectory() as d:
            root = str(Path(d).resolve())
            _write(d, 'app.py', 'import os\nX = os.getenv("KEY")\n')
            parser = create_surface_parser()
            args = parser.parse_args([d])
            args.format = 'json'
            buf = StringIO()
            with patch('sys.stdout', buf):
                run_surface(args)
            data = json.loads(buf.getvalue())

        env_entries = data['surfaces']['env']
        self.assertTrue(env_entries)
        for entry in env_entries:
            self.assertFalse(entry['file'].startswith(root), entry['file'])
        self.assertEqual(env_entries[0]['file'], 'app.py')


class TestNavSurfaceTS(unittest.TestCase):
    """Unit tests for the TypeScript surface scanner (nav_surface_ts)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def _scan_ts(self, filename: str, content: str):
        from reveal.adapters.ast.nav_surface_ts import scan_file_surface_ts
        path = _write(self.tmp, filename, content)
        return scan_file_surface_ts(path)

    def test_ts_network_import_axios(self):
        result = self._scan_ts('client.ts', 'import axios from "axios";\n')
        names = [e['name'] for e in result['network']]
        self.assertIn('axios', names)

    def test_ts_db_import_prisma(self):
        result = self._scan_ts('db.ts', 'import { PrismaClient } from "@prisma/client";\n')
        names = [e['name'] for e in result['db']]
        self.assertIn('@prisma/client', names)

    def test_ts_sdk_import_anthropic(self):
        result = self._scan_ts('ai.ts', 'import Anthropic from "@anthropic-ai/sdk";\n')
        names = [e['name'] for e in result['sdk']]
        self.assertIn('@anthropic-ai/sdk', names)

    def test_ts_env_member_expression(self):
        result = self._scan_ts('config.ts', 'const k = process.env.API_KEY;\n')
        names = [e['name'] for e in result['env']]
        self.assertIn('API_KEY', names)

    def test_ts_env_subscript_expression(self):
        result = self._scan_ts('config.ts', 'const k = process.env["SECRET"];\n')
        names = [e['name'] for e in result['env']]
        self.assertIn('SECRET', names)

    def test_ts_fs_write(self):
        result = self._scan_ts('writer.ts', 'fs.writeFile("out.txt", data);\n')
        names = [e['name'] for e in result['fs']]
        self.assertIn('fs.writeFile', names)

    def test_ts_fs_bun_write(self):
        result = self._scan_ts('writer.ts', 'Bun.write("out.txt", data);\n')
        names = [e['name'] for e in result['fs']]
        self.assertIn('Bun.write', names)

    def test_ts_http_route_get(self):
        result = self._scan_ts('routes.ts', '''\
import express from "express";
const app = express();
app.get("/health", handler);
''')
        entries = result['http']
        self.assertGreater(len(entries), 0)
        paths = [e['path'] for e in entries]
        self.assertIn('/health', paths)

    def test_ts_http_route_post(self):
        result = self._scan_ts('routes.ts', '''\
import { Router } from "express";
const router = Router();
router.post("/users", createUser);
''')
        entries = result['http']
        self.assertGreater(len(entries), 0)
        methods = [e['methods'] for e in entries]
        self.assertIn('POST', methods)

    def test_ts_subprocess_child_process(self):
        result = self._scan_ts('spawn.ts', 'child_process.exec("ls");\n')
        names = [e['name'] for e in result['subprocess']]
        self.assertIn('child_process.exec', names)

    def test_ts_subprocess_execa(self):
        result = self._scan_ts('spawn.ts', 'execa("git", ["status"]);\n')
        names = [e['name'] for e in result['subprocess']]
        self.assertIn('execa', names)

    def test_ts_cli_command(self):
        result = self._scan_ts('cli.ts', 'yargs.command("serve", "Start server");\n')
        names = [e['name'] for e in result['cli']]
        self.assertIn('serve', names)

    def test_ts_cli_option(self):
        result = self._scan_ts('cli.ts', 'yargs.option("port", { type: "number" });\n')
        names = [e['name'] for e in result['cli']]
        self.assertIn('port', names)

    def test_ts_tsx_file_scanned(self):
        result = self._scan_ts('app.tsx', 'import axios from "axios";\n')
        names = [e['name'] for e in result['network']]
        self.assertIn('axios', names)

    def test_ts_supertest_not_flagged_as_http_route(self):
        # request(app).get('/path') is a supertest assertion, not a route registration
        result = self._scan_ts('routes.test.ts', '''\
import express from "express";
const app = express();
request(app).get("/health");
''')
        self.assertEqual(result['http'], [], "supertest calls should not be detected as HTTP routes")

    def test_ts_invalid_file_returns_empty(self):
        from reveal.adapters.ast.nav_surface_ts import scan_file_surface_ts
        result = scan_file_surface_ts('/nonexistent/path/file.ts')
        self.assertEqual(result['network'], [])
        self.assertEqual(result['env'], [])

    def test_ts_sdk_import_openai(self):
        result = self._scan_ts('ai.ts', 'import OpenAI from "openai";\n')
        names = [e['name'] for e in result['sdk']]
        self.assertIn('openai', names)

    def test_ts_db_import_ioredis(self):
        result = self._scan_ts('cache.ts', 'import Redis from "ioredis";\n')
        names = [e['name'] for e in result['db']]
        self.assertIn('ioredis', names)

    def test_js_file_scanned(self):
        """BACK-631: plain .js parses fine under the TS grammar (a JS superset)."""
        result = self._scan_ts('client.js', 'import axios from "axios";\n')
        names = [e['name'] for e in result['network']]
        self.assertIn('axios', names)

    def test_jsx_file_scanned(self):
        """BACK-631: .jsx needs the JSX-aware 'tsx' grammar, not 'typescript'."""
        result = self._scan_ts('App.jsx', 'import axios from "axios";\nfunction App() { return <div />; }\n')
        names = [e['name'] for e in result['network']]
        self.assertIn('axios', names)


class TestHttpRouteProvenanceTS(unittest.TestCase):
    """BACK-790: obj.get()/.post()/etc is an HTTP surface only when obj
    resolves to an Express app/router — same shape as BACK-785's MCP fix."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def _scan_ts(self, filename: str, content: str):
        from reveal.adapters.ast.nav_surface_ts import scan_file_surface_ts
        path = _write(self.tmp, filename, content)
        return scan_file_surface_ts(path)

    def test_default_express_import_detected(self):
        result = self._scan_ts('app.ts', '''\
import express from "express";
const app = express();
app.get("/health", handler);
''')
        self.assertIn('/health', [e['path'] for e in result['http']])

    def test_express_dot_router_detected(self):
        result = self._scan_ts('routes.ts', '''\
import express from "express";
const router = express.Router();
router.post("/users", createUser);
''')
        self.assertIn('/users', [e['path'] for e in result['http']])

    def test_named_router_import_detected(self):
        # the node-express-realworld-example-app corpus shape: a bare
        # `Router()` bound to a named import, not the default `express` import.
        result = self._scan_ts('routes.ts', '''\
import { Router } from "express";
const router = Router();
router.get("/articles", getArticles);
''')
        self.assertIn('/articles', [e['path'] for e in result['http']])

    def test_router_typed_parameter_detected(self):
        result = self._scan_ts('controller.ts', '''\
import { Router } from "express";
function register(router: Router) {
  router.get("/tags", getTags);
}
''')
        self.assertIn('/tags', [e['path'] for e in result['http']])

    def test_route_on_unrelated_object_excluded(self):
        # a same-named .get() on an object with no Express provenance at all
        # (no express import anywhere in the file) is not an HTTP surface.
        result = self._scan_ts('cache.ts', '''\
class Cache {
  get(path) { return null; }
}
const cache = new Cache();
cache.get("/not/a/route");
''')
        self.assertEqual(result['http'], [])

    def test_qualified_typed_parameter_detected(self):
        # BACK-831 follow-up: `express.Application` (a namespace-qualified
        # type, not a destructured `Application` import) wasn't matched by
        # the plain, non-destructured typed-parameter case either.
        result = self._scan_ts('routes.ts', '''\
import express from "express";

export const setupRoutes = (app: express.Application) => {
  app.get("/y", handler);
};
''')
        self.assertIn('/y', [e['path'] for e in result['http']])

    def test_destructured_typed_parameter_detected(self):
        # BACK-831: real-world shape from santiq/bulletproof-nodejs's
        # loaders/express.ts — `app` arrives via object-destructuring with
        # an inline object-type annotation, not a direct `identifier:
        # TypeIdentifier` parameter. Both routes on `app` were silently
        # dropped before this fix.
        result = self._scan_ts('express.ts', '''\
import express from "express";

export default ({ app }: { app: express.Application }) => {
  app.get("/status", handler);
  app.head("/status", handler);
};
''')
        paths = [(e['path'], e['methods']) for e in result['http']]
        self.assertIn(('/status', 'GET'), paths)
        self.assertIn(('/status', 'HEAD'), paths)

    def test_destructured_renamed_typed_parameter_detected(self):
        # Renamed destructuring binding (`{ app: theApp }`) should resolve
        # against the local name, not the original property name.
        result = self._scan_ts('express.ts', '''\
import express from "express";

export default ({ app: theApp }: { app: express.Application }) => {
  theApp.get("/renamed", handler);
};
''')
        self.assertIn('/renamed', [e['path'] for e in result['http']])

    def test_destructured_unrelated_property_excluded(self):
        # Precision guard: a destructured property whose declared type is
        # not an Express instance type must not be treated as one.
        result = self._scan_ts('cache.ts', '''\
class Cache {
  get(path: string) { return null; }
}

export const setup = ({ cache }: { cache: Cache }) => {
  cache.get("/not/a/route");
};
''')
        self.assertEqual(result['http'], [])


class TestMcpToolProvenanceTS(unittest.TestCase):
    """BACK-785: TS's mcp category didn't exist at all — server.tool(...) is an
    MCP surface only when `server` was constructed from the official MCP TS
    SDK's McpServer (same provenance discipline as BACK-786 in Python)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def _scan_ts(self, filename: str, content: str):
        from reveal.adapters.ast.nav_surface_ts import scan_file_surface_ts
        path = _write(self.tmp, filename, content)
        return scan_file_surface_ts(path)

    def test_mcp_server_tool_detected(self):
        result = self._scan_ts('server.ts', '''\
            import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";

            const server = new McpServer({ name: "demo" });
            server.tool("add", schema, handler);
        ''')
        names = [e['name'] for e in result['mcp']]
        self.assertIn('add', names)

    def test_aliased_mcp_server_constructor_detected(self):
        result = self._scan_ts('server.ts', '''\
            import { McpServer as Server2 } from "@modelcontextprotocol/sdk/server/mcp.js";

            const s = new Server2({ name: "demo" });
            s.tool("ping", schema, handler);
        ''')
        names = [e['name'] for e in result['mcp']]
        self.assertIn('ping', names)

    def test_mcp_server_register_tool_detected(self):
        # BACK-785 follow-up: real MCP TS SDK usage has moved to registerTool
        # (v2 API) — the legacy .tool() form (still detected above) is being
        # migrated away from by the SDK's own v1-to-v2 codemod.
        result = self._scan_ts('server.ts', '''\
            import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";

            const server = new McpServer({ name: "demo" });
            server.registerTool("add", { description: "add two numbers" }, handler);
        ''')
        names = [e['name'] for e in result['mcp']]
        self.assertIn('add', names)

    def test_mcp_server_typed_arrow_param_detected(self):
        # BACK-785 follow-up: the dominant real-world shape — modular tool
        # files import McpServer only for the type, and register against a
        # function parameter typed `: McpServer`, never constructing it
        # locally (confirmed against the official reference-servers repo).
        result = self._scan_ts('echo.ts', '''\
            import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";

            export const registerEchoTool = (server: McpServer) => {
              server.registerTool("echo", config, handler);
            };
        ''')
        names = [e['name'] for e in result['mcp']]
        self.assertIn('echo', names)

    def test_mcp_server_typed_function_param_detected(self):
        result = self._scan_ts('tools.ts', '''\
            import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";

            function registerTools(server: McpServer) {
              server.tool("add", schema, handler);
            }
        ''')
        names = [e['name'] for e in result['mcp']]
        self.assertIn('add', names)

    def test_unrelated_tool_call_excluded(self):
        # Some other object with a `.tool()` method — no MCP SDK provenance.
        result = self._scan_ts('agent.ts', 'langchainTool.tool("search", schema, handler);\n')
        self.assertEqual(result['mcp'], [])

    def test_tool_on_unconstructed_object_excluded(self):
        # `server` never assigned from `new McpServer(...)` in this file.
        result = self._scan_ts('agent.ts', 'server.tool("add", schema, handler);\n')
        self.assertEqual(result['mcp'], [])


class TestScanSurfaceTS(unittest.TestCase):
    """Integration tests: _scan_surface picks up .ts/.tsx files."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def test_ts_files_included_in_scan(self):
        _write(self.tmp, 'server.ts', 'import axios from "axios";\n')
        report = _scan_surface(Path(self.tmp))
        names = [e['name'] for e in report['surfaces']['network']]
        self.assertIn('axios', names)

    def test_tsx_files_included_in_scan(self):
        _write(self.tmp, 'App.tsx', 'import axios from "axios";\n')
        report = _scan_surface(Path(self.tmp))
        names = [e['name'] for e in report['surfaces']['network']]
        self.assertIn('axios', names)

    def test_js_files_included_in_scan(self):
        """BACK-631: plain .js files must not be invisible to `reveal surface`."""
        _write(self.tmp, 'client.js', 'import axios from "axios";\n')
        report = _scan_surface(Path(self.tmp))
        names = [e['name'] for e in report['surfaces']['network']]
        self.assertIn('axios', names)

    def test_subprocess_category_present_in_report(self):
        _write(self.tmp, 'run.ts', 'child_process.exec("ls");\n')
        report = _scan_surface(Path(self.tmp))
        self.assertIn('subprocess', report['surfaces'])
        names = [e['name'] for e in report['surfaces']['subprocess']]
        self.assertIn('child_process.exec', names)

    def test_mixed_py_and_ts(self):
        _write(self.tmp, 'app.py', 'import requests\n')
        _write(self.tmp, 'client.ts', 'import axios from "axios";\n')
        report = _scan_surface(Path(self.tmp))
        net_names = [e['name'] for e in report['surfaces']['network']]
        self.assertIn('requests', net_names)
        self.assertIn('axios', net_names)

    def test_ts_env_vars_detected(self):
        _write(self.tmp, 'config.ts', 'const key = process.env.API_KEY;\n')
        report = _scan_surface(Path(self.tmp))
        env_names = [e['name'] for e in report['surfaces']['env']]
        self.assertIn('API_KEY', env_names)

    def test_subprocess_label_in_surface_labels(self):
        from reveal.adapters.surface import _SURFACE_LABELS
        self.assertIn('subprocess', _SURFACE_LABELS)


class TestSourceOnly(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def test_source_only_flag_in_parser(self):
        parser = create_surface_parser()
        args = parser.parse_args(['.', '--source-only'])
        self.assertTrue(args.source_only)

    def test_source_only_default_false(self):
        parser = create_surface_parser()
        args = parser.parse_args(['.'])
        self.assertFalse(hasattr(args, 'source_only'))

    def test_source_only_excludes_tests_dir(self):
        _write(self.tmp, 'app.py', 'import os\nDB = os.getenv("PROD_KEY")\n')
        _write(self.tmp, 'tests/test_app.py', 'import os\nX = os.getenv("TEST_KEY")\n')
        report = _scan_surface(Path(self.tmp), source_only=True)
        env_names = [e['name'] for e in report['surfaces']['env']]
        self.assertIn('PROD_KEY', env_names)
        self.assertNotIn('TEST_KEY', env_names)

    def test_source_only_excludes_test_prefix_file(self):
        _write(self.tmp, 'app.py', 'import os\nDB = os.getenv("PROD_KEY")\n')
        _write(self.tmp, 'test_app.py', 'import os\nX = os.getenv("TEST_KEY")\n')
        report = _scan_surface(Path(self.tmp), source_only=True)
        env_names = [e['name'] for e in report['surfaces']['env']]
        self.assertIn('PROD_KEY', env_names)
        self.assertNotIn('TEST_KEY', env_names)

    def test_source_only_excludes_test_suffix_file(self):
        _write(self.tmp, 'app.py', 'import os\nDB = os.getenv("PROD_KEY")\n')
        _write(self.tmp, 'app_test.py', 'import os\nX = os.getenv("TEST_KEY")\n')
        report = _scan_surface(Path(self.tmp), source_only=True)
        env_names = [e['name'] for e in report['surfaces']['env']]
        self.assertIn('PROD_KEY', env_names)
        self.assertNotIn('TEST_KEY', env_names)

    def test_source_only_excludes_conftest(self):
        _write(self.tmp, 'app.py', 'import os\nDB = os.getenv("PROD_KEY")\n')
        _write(self.tmp, 'conftest.py', 'import os\nX = os.getenv("CONFTEST_KEY")\n')
        report = _scan_surface(Path(self.tmp), source_only=True)
        env_names = [e['name'] for e in report['surfaces']['env']]
        self.assertNotIn('CONFTEST_KEY', env_names)

    def test_source_only_excludes_ts_test_file(self):
        _write(self.tmp, 'app.ts', 'const k = process.env.PROD_KEY;\n')
        _write(self.tmp, 'app.test.ts', 'const k = process.env.TEST_KEY;\n')
        report = _scan_surface(Path(self.tmp), source_only=True)
        env_names = [e['name'] for e in report['surfaces']['env']]
        self.assertIn('PROD_KEY', env_names)
        self.assertNotIn('TEST_KEY', env_names)

    def test_source_only_excludes_ts_spec_file(self):
        _write(self.tmp, 'app.ts', 'const k = process.env.PROD_KEY;\n')
        _write(self.tmp, 'app.spec.tsx', 'const k = process.env.SPEC_KEY;\n')
        report = _scan_surface(Path(self.tmp), source_only=True)
        env_names = [e['name'] for e in report['surfaces']['env']]
        self.assertNotIn('SPEC_KEY', env_names)

    def test_without_source_only_test_files_included(self):
        _write(self.tmp, 'app.py', 'import os\nDB = os.getenv("PROD_KEY")\n')
        _write(self.tmp, 'test_app.py', 'import os\nX = os.getenv("TEST_KEY")\n')
        report = _scan_surface(Path(self.tmp), source_only=False)
        env_names = [e['name'] for e in report['surfaces']['env']]
        self.assertIn('PROD_KEY', env_names)
        self.assertIn('TEST_KEY', env_names)

    def test_source_only_meta_limit_recorded(self):
        report = _scan_surface(Path(self.tmp), source_only=True)
        limits = report['meta']['known_limits']
        self.assertTrue(any('--tests exclude' in lim for lim in limits))

    def test_source_only_excludes_nested_tests_dir(self):
        _write(self.tmp, 'src/core.py', 'import os\nDB = os.getenv("CORE_KEY")\n')
        _write(self.tmp, 'src/tests/test_core.py', 'import os\nX = os.getenv("NESTED_TEST_KEY")\n')
        report = _scan_surface(Path(self.tmp), source_only=True)
        env_names = [e['name'] for e in report['surfaces']['env']]
        self.assertIn('CORE_KEY', env_names)
        self.assertNotIn('NESTED_TEST_KEY', env_names)

    def test_source_only_excludes_spec_dir(self):
        # BACK-1199: spec/ (RSpec/Jest convention) is part of the shared
        # canonical test-directory vocabulary, same as tests/.
        _write(self.tmp, 'app.py', 'import os\nDB = os.getenv("PROD_KEY")\n')
        _write(self.tmp, 'spec/app_spec.py', 'import os\nX = os.getenv("SPEC_KEY")\n')
        report = _scan_surface(Path(self.tmp), source_only=True)
        env_names = [e['name'] for e in report['surfaces']['env']]
        self.assertIn('PROD_KEY', env_names)
        self.assertNotIn('SPEC_KEY', env_names)


class TestNavSurfaceJava(unittest.TestCase):
    """Unit tests for the Java surface scanner (nav_surface_java, BACK-403 pt 2)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def _scan_java(self, filename: str, content: str):
        from reveal.adapters.ast.nav_surface_java import scan_file_surface_java
        path = _write(self.tmp, filename, content)
        return scan_file_surface_java(path)

    def test_java_network_import(self):
        result = self._scan_java('Client.java', 'import java.net.http.HttpClient;\n')
        names = [e['name'] for e in result['network']]
        self.assertIn('java.net.http.HttpClient', names)

    def test_java_db_import(self):
        result = self._scan_java('Db.java', 'import com.mongodb.client.MongoClient;\n')
        names = [e['name'] for e in result['db']]
        self.assertIn('com.mongodb.client.MongoClient', names)

    def test_java_sdk_import(self):
        result = self._scan_java('Pay.java', 'import com.stripe.Stripe;\n')
        names = [e['name'] for e in result['sdk']]
        self.assertIn('com.stripe.Stripe', names)

    def test_java_env_getenv(self):
        result = self._scan_java('Config.java', '''\
            class Config {
                void load() {
                    String k = System.getenv("API_KEY");
                }
            }
        ''')
        names = [e['name'] for e in result['env']]
        self.assertIn('API_KEY', names)

    def test_java_http_route_get_mapping(self):
        result = self._scan_java('Controller.java', '''\
            class UserController {
                @GetMapping("/users/{id}")
                public String getUser(String id) { return "x"; }
            }
        ''')
        entries = result['http']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['path'], '/users/{id}')
        self.assertEqual(entries[0]['methods'], 'GET')

    def test_java_http_route_post_mapping_value_kwarg(self):
        result = self._scan_java('Controller.java', '''\
            class UserController {
                @PostMapping(value = "/users")
                public void createUser() {}
            }
        ''')
        entries = result['http']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['path'], '/users')
        self.assertEqual(entries[0]['methods'], 'POST')

    def test_java_cli_main_entrypoint(self):
        result = self._scan_java('App.java', '''\
            class App {
                public static void main(String[] args) {}
            }
        ''')
        entries = result['cli']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['type'], 'main')

    def test_java_non_static_method_named_main_not_cli(self):
        """A non-static method happening to be named 'main' isn't a CLI entrypoint."""
        result = self._scan_java('NotEntry.java', '''\
            class Thing {
                public void main() {}
            }
        ''')
        self.assertEqual(len(result['cli']), 0)


class TestNavSurfaceCSharp(unittest.TestCase):
    """Unit tests for the C# surface scanner (nav_surface_csharp, BACK-403 pt 2)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def _scan_cs(self, filename: str, content: str):
        from reveal.adapters.ast.nav_surface_csharp import scan_file_surface_csharp
        path = _write(self.tmp, filename, content)
        return scan_file_surface_csharp(path)

    def test_csharp_network_using(self):
        result = self._scan_cs('Client.cs', 'using System.Net.Http;\n')
        names = [e['name'] for e in result['network']]
        self.assertIn('System.Net.Http', names)

    def test_csharp_db_using(self):
        result = self._scan_cs('Db.cs', 'using Npgsql;\n')
        names = [e['name'] for e in result['db']]
        self.assertIn('Npgsql', names)

    def test_csharp_sdk_using(self):
        result = self._scan_cs('Pay.cs', 'using Stripe;\n')
        names = [e['name'] for e in result['sdk']]
        self.assertIn('Stripe', names)

    def test_csharp_env_getenvironmentvariable(self):
        result = self._scan_cs('Config.cs', '''\
            class Config {
                void Load() {
                    string k = Environment.GetEnvironmentVariable("API_KEY");
                }
            }
        ''')
        names = [e['name'] for e in result['env']]
        self.assertIn('API_KEY', names)

    def test_csharp_http_route_get(self):
        result = self._scan_cs('Controller.cs', '''\
            class UserController {
                [HttpGet("/users/{id}")]
                public string GetUser(string id) { return "x"; }
            }
        ''')
        entries = result['http']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['path'], '/users/{id}')
        self.assertEqual(entries[0]['methods'], 'GET')

    def test_csharp_http_route_verb_and_route_merge_into_one_entry(self):
        """[HttpPost] + [Route(...)] on the same method is one endpoint, not two."""
        result = self._scan_cs('Controller.cs', '''\
            class UserController {
                [HttpPost]
                [Route("/users")]
                public void CreateUser() {}
            }
        ''')
        entries = result['http']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['path'], '/users')
        self.assertEqual(entries[0]['methods'], 'POST')

    def test_csharp_cli_main_entrypoint(self):
        result = self._scan_cs('Program.cs', '''\
            class Program {
                public static void Main(string[] args) {}
            }
        ''')
        entries = result['cli']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['type'], 'main')

    def test_csharp_non_static_method_named_main_not_cli(self):
        result = self._scan_cs('NotEntry.cs', '''\
            class Thing {
                public void Main() {}
            }
        ''')
        self.assertEqual(len(result['cli']), 0)

    def test_csharp_async_task_main_entrypoint(self):
        """BACK-797: `static Task Main(...)` (async Main, the standard modern
        .NET entrypoint shape) used to be invisible — `Task` is a bare
        `identifier` return type, not `predefined_type`, so the old
        first-identifier `_method_name` grabbed 'Task' instead of 'Main'."""
        result = self._scan_cs('Program.cs', '''\
            class Program {
                public static Task Main(string[] args) { return Task.CompletedTask; }
            }
        ''')
        entries = result['cli']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['name'], 'Main')

    def test_csharp_http_route_bare_return_type_name_not_swallowed(self):
        """BACK-797: `public ActionResult Foo()` — a bare (non-generic)
        return type is a second direct 'identifier' child sitting before the
        method's own name; taking the first identifier reported the route's
        name as the return type ('ActionResult') instead of the real method
        name. Confirmed live on samples/csharp (Jellyfin): 50/388 http routes
        misnamed this way before the fix."""
        result = self._scan_cs('Controller.cs', '''\
            class UserController {
                [HttpPost("/restart")]
                public ActionResult RestartApplication() { return null; }
            }
        ''')
        entries = result['http']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['name'], 'RestartApplication')


class TestNavSurfacePhp(unittest.TestCase):
    """Unit tests for the PHP surface scanner (nav_surface_php, BACK-403 pt 2)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def _scan_php(self, filename: str, content: str):
        from reveal.adapters.ast.nav_surface_php import scan_file_surface_php
        path = _write(self.tmp, filename, content)
        return scan_file_surface_php(path)

    def test_php_network_use(self):
        result = self._scan_php('Client.php', '<?php\nuse GuzzleHttp\\Client;\n')
        names = [e['name'] for e in result['network']]
        self.assertIn('GuzzleHttp\\Client', names)

    def test_php_db_use(self):
        result = self._scan_php('Db.php', '<?php\nuse Doctrine\\ORM\\EntityManager;\n')
        names = [e['name'] for e in result['db']]
        self.assertIn('Doctrine\\ORM\\EntityManager', names)

    def test_php_sdk_use(self):
        result = self._scan_php('Pay.php', '<?php\nuse Stripe\\StripeClient;\n')
        names = [e['name'] for e in result['sdk']]
        self.assertIn('Stripe\\StripeClient', names)

    def test_php_env_getenv(self):
        result = self._scan_php('c.php', "<?php\n$k = getenv('API_KEY');\n")
        self.assertIn('API_KEY', [e['name'] for e in result['env']])

    def test_php_env_superglobal(self):
        result = self._scan_php('c.php', "<?php\n$k = $_ENV['DB_HOST'];\n")
        self.assertIn('DB_HOST', [e['name'] for e in result['env']])

    def test_php_server_superglobal_excluded(self):
        """$_SERVER is a request superglobal, not env config — must not be surfaced."""
        result = self._scan_php('c.php', "<?php\n$h = $_SERVER['HTTP_HOST'];\n")
        self.assertEqual(len(result['env']), 0)

    def test_php_laravel_route(self):
        result = self._scan_php('routes.php', "<?php\nRoute::get('/users/{id}', 'C@show');\n")
        entries = result['http']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['path'], '/users/{id}')
        self.assertEqual(entries[0]['methods'], 'GET')

    def test_php_symfony_route_attribute(self):
        result = self._scan_php('Ctrl.php', '''\
            <?php
            class Ctrl {
                #[Route('/api/tasks', methods: ['GET', 'POST'])]
                public function list() {}
            }
        ''')
        entries = result['http']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['path'], '/api/tasks')
        self.assertEqual(entries[0]['methods'], 'GET|POST')

    def test_php_wordpress_rest_route(self):
        result = self._scan_php('plugin.php',
                                "<?php\nregister_rest_route('myplugin/v1', '/data', array());\n")
        entries = result['http']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['path'], '/myplugin/v1/data')

    # BACK-1417: WordPress builds routes from $this->namespace / $this->rest_base
    # (84 of core's 86 calls) -- every one used to be dropped.
    def _routes(self, content: str):
        return [(e['methods'], e['path']) for e in self._scan_php('ctrl.php', content)['http']]

    def test_wp_route_resolves_class_properties(self):
        self.assertEqual(self._routes('''<?php
            class Posts_Controller extends WP_REST_Controller {
                public function __construct() {
                    $this->namespace = 'wp/v2';
                    $this->rest_base = 'posts';
                }
                public function register_routes() {
                    register_rest_route($this->namespace, '/' . $this->rest_base . '/(?P<id>[\\d]+)', array(
                        array('methods' => WP_REST_Server::READABLE, 'callback' => 'a'),
                        array('methods' => WP_REST_Server::EDITABLE, 'callback' => 'b'),
                        array('methods' => WP_REST_Server::DELETABLE, 'callback' => 'c'),
                        'schema' => array($this, 'get_public_item_schema'),
                    ));
                }
            }
        '''), [('GET|POST|PUT|PATCH|DELETE', '/wp/v2/posts/(?P<id>[\\d]+)')])

    def test_wp_route_property_default_and_class_constant(self):
        self.assertEqual(self._routes('''<?php
            class Themes {
                const PATTERN = '[^/]+';
                protected $namespace = 'wp/v2';
                protected $rest_base = 'themes';
                public function register_routes() {
                    register_rest_route($this->namespace, sprintf('/%s/(?P<s>%s)', $this->rest_base, self::PATTERN),
                                        array('methods' => 'GET, POST', 'callback' => 'x'));
                }
            }
        '''), [('GET|POST', '/wp/v2/themes/(?P<s>[^/]+)')])

    def test_wp_route_unresolvable_part_is_a_placeholder_not_a_drop(self):
        """A ternary or conflicting values stay `{$expr}` -- never guessed, never dropped."""
        self.assertEqual(self._routes('''<?php
            class Terms {
                public function __construct($tax) {
                    $this->namespace = ! empty($tax->ns) ? $tax->ns : 'wp/v2';
                    $this->rest_base = 'a';
                    if ($tax) { $this->rest_base = 'b'; }
                }
                public function register_routes() {
                    register_rest_route($this->namespace, '/' . $this->rest_base, array('callback' => 'x'));
                    register_rest_route($ns, "/items/{$id}", array('callback' => 'x'));
                }
            }
        '''), [('GET', '/{$this->namespace}/{$this->rest_base}'), ('GET', '/{$ns}/items/{$id}')])

    def test_wp_route_methods(self):
        """Endpoint without 'methods' answers GET (the WP default); an array of
        verbs unions; an unknown expression is ANY."""
        routes = self._routes('''<?php
            register_rest_route('p/v1', '/a', array('callback' => 'x'));
            register_rest_route('p/v1', '/b', array(array('methods' => array('POST', 'PUT'))));
            register_rest_route('p/v1', '/c', array('methods' => $verbs, 'callback' => 'x'));
            register_rest_route('p/v1', '/d', $args);
        ''')
        self.assertEqual(routes, [('GET', '/p/v1/a'), ('POST|PUT', '/p/v1/b'),
                                  ('ANY', '/p/v1/c'), ('ANY', '/p/v1/d')])

    def test_wp_route_nested_class_this_is_not_the_outer_class(self):
        routes = self._routes('''<?php
            class Outer {
                protected $namespace = 'outer/v1';
                public function f() {
                    $x = new class { protected $namespace = 'inner/v1';
                        public function r() { register_rest_route($this->namespace, '/i'); } };
                    register_rest_route($this->namespace, '/o');
                }
            }
        ''')
        self.assertEqual(sorted(routes), [('ANY', '/inner/v1/i'), ('ANY', '/outer/v1/o')])

    def test_laravel_route_double_quoted_and_concatenated_path(self):
        routes = self._routes('<?php\nRoute::get("/users/{id}", "C@show");\n'
                              "Route::post($prefix . '/items', 'C@store');\n")
        self.assertEqual(routes, [('GET', '/users/{id}'), ('POST', '{$prefix}/items')])

    def test_symfony_class_route_is_a_prefix_not_a_route(self):
        routes = self._routes('''<?php
            #[Route('/blog', name: 'blog_')]
            class BlogController {
                #[Route('/{slug}', name: 'show', methods: ['GET'])]
                public function show() {}
                #[Route(name: 'index')]
                public function index() {}
                #[Route(name: 'feed', path: '/feed.xml')]
                public function feed() {}
            }
        ''')
        self.assertEqual(routes, [('GET', '/blog/{slug}'), ('ANY', '/blog'), ('ANY', '/blog/feed.xml')])

    def test_php_plain_static_call_not_a_route(self):
        """A non-Route static call must not be misclassified as an HTTP route."""
        result = self._scan_php('x.php', "<?php\nLogger::get('channel');\n")
        self.assertEqual(len(result['http']), 0)


class TestNavSurfaceSwift(unittest.TestCase):
    """Unit tests for the Swift surface scanner (nav_surface_swift, BACK-403 pt 2)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def _scan_swift(self, filename: str, content: str):
        from reveal.adapters.ast.nav_surface_swift import scan_file_surface_swift
        path = _write(self.tmp, filename, content)
        return scan_file_surface_swift(path)

    def test_swift_network_import(self):
        result = self._scan_swift('C.swift', 'import Alamofire\n')
        self.assertIn('Alamofire', [e['name'] for e in result['network']])

    def test_swift_db_import(self):
        result = self._scan_swift('D.swift', 'import FluentKit\n')
        self.assertIn('FluentKit', [e['name'] for e in result['db']])

    def test_swift_sdk_import(self):
        result = self._scan_swift('P.swift', 'import Stripe\n')
        self.assertIn('Stripe', [e['name'] for e in result['sdk']])

    def test_swift_foundation_not_network(self):
        """Foundation is imported ~everywhere — must not flood the network read."""
        result = self._scan_swift('F.swift', 'import Foundation\n')
        self.assertEqual(len(result['network']), 0)

    def test_swift_vapor_route(self):
        result = self._scan_swift('r.swift', 'app.get("users", ":id") { req in return "x" }\n')
        entries = result['http']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['path'], '/users/:id')
        self.assertEqual(entries[0]['methods'], 'GET')

    def test_swift_member_get_without_closure_not_a_route(self):
        """`someMap.get(0)` is an ordinary member call, not a Vapor route."""
        result = self._scan_swift('x.swift', 'let v = someMap.get(0)\n')
        self.assertEqual(len(result['http']), 0)

    def test_swift_env_environment_get(self):
        result = self._scan_swift('e.swift', 'let k = Environment.get("API_KEY")\n')
        self.assertIn('API_KEY', [e['name'] for e in result['env']])

    def test_swift_env_processinfo(self):
        result = self._scan_swift('e.swift',
                                  'let h = ProcessInfo.processInfo.environment["HOME"]\n')
        self.assertIn('HOME', [e['name'] for e in result['env']])

    def test_swift_main_attribute(self):
        result = self._scan_swift('App.swift', '@main\nstruct App { static func main() {} }\n')
        self.assertEqual(len(result['cli']), 1)
        self.assertEqual(result['cli'][0]['type'], 'main')


class TestNavSurfaceKotlin(unittest.TestCase):
    """Unit tests for the Kotlin surface scanner (nav_surface_kotlin, BACK-403 pt 2)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def _scan_kt(self, filename: str, content: str):
        from reveal.adapters.ast.nav_surface_kotlin import scan_file_surface_kotlin
        path = _write(self.tmp, filename, content)
        return scan_file_surface_kotlin(path)

    def test_kotlin_network_import(self):
        result = self._scan_kt('C.kt', 'import okhttp3.OkHttpClient\n')
        self.assertIn('okhttp3.OkHttpClient', [e['name'] for e in result['network']])

    def test_kotlin_db_import(self):
        result = self._scan_kt('D.kt', 'import org.jetbrains.exposed.sql.Database\n')
        self.assertIn('org.jetbrains.exposed.sql.Database', [e['name'] for e in result['db']])

    def test_kotlin_sdk_import(self):
        result = self._scan_kt('P.kt', 'import com.stripe.Stripe\n')
        self.assertIn('com.stripe.Stripe', [e['name'] for e in result['sdk']])

    def test_kotlin_ktor_route(self):
        result = self._scan_kt('r.kt', '''\
            fun Application.routes() {
                routing {
                    get("/users/{id}") { call.respond("x") }
                }
            }
        ''')
        entries = result['http']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['path'], '/users/{id}')
        self.assertEqual(entries[0]['methods'], 'GET')

    def test_kotlin_member_get_not_a_route(self):
        """`list.get(0)` is an ordinary member call, not a Ktor route."""
        result = self._scan_kt('x.kt', 'val v = list.get(0)\n')
        self.assertEqual(len(result['http']), 0)

    def test_kotlin_spring_annotation_route(self):
        result = self._scan_kt('Ctrl.kt', '''\
            class Ctrl {
                @GetMapping("/spring")
                fun handler() {}
            }
        ''')
        entries = result['http']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['path'], '/spring')
        self.assertEqual(entries[0]['methods'], 'GET')

    def test_kotlin_env_getenv(self):
        result = self._scan_kt('e.kt', 'val k = System.getenv("API_KEY")\n')
        self.assertIn('API_KEY', [e['name'] for e in result['env']])

    def test_kotlin_top_level_main_is_cli(self):
        result = self._scan_kt('App.kt', 'fun main(args: Array<String>) {}\n')
        self.assertEqual(len(result['cli']), 1)
        self.assertEqual(result['cli'][0]['type'], 'main')

    def test_kotlin_class_method_main_not_cli(self):
        """A class method named main is not the top-level entrypoint."""
        result = self._scan_kt('T.kt', 'class Thing { fun main() {} }\n')
        self.assertEqual(len(result['cli']), 0)


class TestNavSurfaceRuby(unittest.TestCase):
    """Unit tests for the Ruby surface scanner (nav_surface_ruby, BACK-403 pt 2)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def _scan_rb(self, filename: str, content: str):
        from reveal.adapters.ast.nav_surface_ruby import scan_file_surface_ruby
        path = _write(self.tmp, filename, content)
        return scan_file_surface_ruby(path)

    def test_ruby_network_require(self):
        result = self._scan_rb('c.rb', "require 'net/http'\n")
        self.assertIn('net/http', [e['name'] for e in result['network']])

    def test_ruby_db_require(self):
        result = self._scan_rb('d.rb', "require 'pg'\n")
        self.assertIn('pg', [e['name'] for e in result['db']])

    def test_ruby_sdk_require(self):
        result = self._scan_rb('p.rb', "require 'aws-sdk-s3'\n")
        self.assertIn('aws-sdk-s3', [e['name'] for e in result['sdk']])

    def test_ruby_env_bracket(self):
        result = self._scan_rb('e.rb', "key = ENV['API_KEY']\n")
        self.assertIn('API_KEY', [e['name'] for e in result['env']])

    def test_ruby_env_fetch(self):
        result = self._scan_rb('e.rb', "key = ENV.fetch('API_KEY')\n")
        self.assertIn('API_KEY', [e['name'] for e in result['env']])

    def test_ruby_sinatra_route(self):
        result = self._scan_rb('app.rb', '''\
            class App < Sinatra::Base
              get "/users/:id" do
              end
            end
        ''')
        entries = result['http']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['path'], '/users/:id')
        self.assertEqual(entries[0]['methods'], 'GET')

    def test_ruby_rails_route(self):
        result = self._scan_rb('routes.rb', '''\
            Rails.application.routes.draw do
              get "/health", to: "health#index"
            end
        ''')
        entries = result['http']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['path'], '/health')
        self.assertEqual(entries[0]['methods'], 'GET')
        self.assertEqual(entries[0]['target'], 'health#index')

    def test_ruby_resources_expand_to_their_routes(self):
        """`resources :posts` is its 7 routes (BACK-1417; more cases in
        test_surface_rails_routes.py), not one wrong-path entry or none."""
        result = self._scan_rb('routes.rb', '''\
            Rails.application.routes.draw do
              resources :posts
            end
        ''')
        self.assertEqual(len(result['http']), 7)
        self.assertIn(('PATCH|PUT', '/posts/:id'),
                      [(e['methods'], e['path']) for e in result['http']])

    def test_ruby_member_get_not_a_route(self):
        """`http.get(url)` is a receiver call, not a bare DSL route invocation."""
        result = self._scan_rb('x.rb', "http.get(url)\n")
        self.assertEqual(len(result['http']), 0)

    def test_ruby_get_without_leading_slash_not_a_route(self):
        """A bare `get(key)` helper with a non-path string must not be misread
        as a route — the leading-`/` check is load-bearing here."""
        result = self._scan_rb('x.rb', "value = get('some_key')\n")
        self.assertEqual(len(result['http']), 0)


class TestNavSurfaceGo(unittest.TestCase):
    """Unit tests for the Go surface scanner (nav_surface_go, BACK-403 pt 2)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def _scan_go(self, filename: str, content: str):
        from reveal.adapters.ast.nav_surface_go import scan_file_surface_go
        path = _write(self.tmp, filename, content)
        return scan_file_surface_go(path)

    def test_go_network_import(self):
        result = self._scan_go('c.go', 'package p\nimport "net/http"\n')
        self.assertIn('net/http', [e['name'] for e in result['network']])

    def test_go_db_import(self):
        result = self._scan_go('d.go', 'package p\nimport "database/sql"\n')
        self.assertIn('database/sql', [e['name'] for e in result['db']])

    def test_go_sdk_import_versioned_prefix(self):
        """A versioned module path (`.../stripe-go/v72`) matches the SDK prefix."""
        result = self._scan_go('pay.go', 'package p\nimport "github.com/stripe/stripe-go/v72"\n')
        self.assertIn('github.com/stripe/stripe-go/v72', [e['name'] for e in result['sdk']])

    def test_go_env_getenv(self):
        result = self._scan_go('cfg.go', '''\
package main
func load() {
	k := os.Getenv("API_KEY")
	_ = k
}
''')
        self.assertIn('API_KEY', [e['name'] for e in result['env']])

    def test_go_env_lookupenv(self):
        result = self._scan_go('cfg.go', '''\
package main
func load() {
	v, ok := os.LookupEnv("DATABASE_URL")
	_, _ = v, ok
}
''')
        self.assertIn('DATABASE_URL', [e['name'] for e in result['env']])

    def test_go_fs_write(self):
        result = self._scan_go('w.go', '''\
package main
func save() {
	os.WriteFile("/tmp/x", nil, 0644)
}
''')
        self.assertIn('os.WriteFile', [e['name'] for e in result['fs']])

    def test_go_route_gin_upper_verb(self):
        result = self._scan_go('r.go', '''\
package main
func routes() {
	r.GET("/users/:id", getUser)
}
''')
        entries = result['http']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['path'], '/users/:id')
        self.assertEqual(entries[0]['methods'], 'GET')

    def test_go_route_chi_title_verb(self):
        result = self._scan_go('r.go', '''\
package main
func routes() {
	r.Post("/users", createUser)
}
''')
        entries = result['http']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['path'], '/users')
        self.assertEqual(entries[0]['methods'], 'POST')

    def test_go_route_handlefunc_any(self):
        result = self._scan_go('r.go', '''\
package main
func routes() {
	http.HandleFunc("/health", healthCheck)
}
''')
        entries = result['http']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['path'], '/health')
        self.assertEqual(entries[0]['methods'], 'ANY')

    def test_go_cli_main_in_package_main(self):
        result = self._scan_go('app.go', 'package main\nfunc main() {}\n')
        self.assertEqual(len(result['cli']), 1)
        self.assertEqual(result['cli'][0]['name'], 'main')

    def test_go_main_outside_package_main_not_cli(self):
        """`func main` is only the program entrypoint in `package main`; a
        same-named function in any other package is an ordinary function."""
        result = self._scan_go('lib.go', 'package worker\nfunc main() {}\n')
        self.assertEqual(len(result['cli']), 0)

    def test_go_receiver_method_main_not_cli(self):
        """A receiver method named `main` is a method_declaration, not the
        top-level entrypoint — must not be surfaced as CLI."""
        result = self._scan_go('s.go', '''\
package main
type Server struct{}
func (s *Server) main() {}
''')
        self.assertEqual(len(result['cli']), 0)

    def test_go_title_verb_without_leading_slash_not_a_route(self):
        """`cache.Get("key")` shares Chi's title-case `Get` verb but its arg is
        not a path — the leading-`/` guard is load-bearing here."""
        result = self._scan_go('x.go', '''\
package main
func f() {
	v := cache.Get("some_key")
	_ = v
}
''')
        self.assertEqual(len(result['http']), 0)


class TestNavSurfaceRust(unittest.TestCase):
    """Unit tests for the Rust surface scanner (nav_surface_rust, BACK-403 pt 2)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def _scan_rs(self, filename: str, content: str):
        from reveal.adapters.ast.nav_surface_rust import scan_file_surface_rust
        path = _write(self.tmp, filename, content)
        return scan_file_surface_rust(path)

    def test_rust_network_import(self):
        result = self._scan_rs('c.rs', 'use reqwest::Client;\n')
        self.assertIn('reqwest::Client', [e['name'] for e in result['network']])

    def test_rust_db_import(self):
        result = self._scan_rs('d.rs', 'use sqlx::PgPool;\n')
        self.assertIn('sqlx::PgPool', [e['name'] for e in result['db']])

    def test_rust_sdk_import_prefix(self):
        """`aws_sdk_*` crates match by prefix."""
        result = self._scan_rs('p.rs', 'use aws_sdk_s3::Client;\n')
        self.assertIn('aws_sdk_s3::Client', [e['name'] for e in result['sdk']])

    def test_rust_env_var(self):
        result = self._scan_rs('cfg.rs', 'fn f() { let k = env::var("API_KEY"); }\n')
        self.assertIn('API_KEY', [e['name'] for e in result['env']])

    def test_rust_env_var_fully_qualified(self):
        result = self._scan_rs('cfg.rs', 'fn f() { let k = std::env::var("PORT"); }\n')
        self.assertIn('PORT', [e['name'] for e in result['env']])

    def test_rust_fs_write(self):
        result = self._scan_rs('w.rs', 'fn f() { std::fs::write("/tmp/x", b"d"); }\n')
        self.assertIn('std::fs::write', [e['name'] for e in result['fs']])

    def test_rust_route_attribute_macro(self):
        result = self._scan_rs('h.rs', '#[get("/users/{id}")]\nasync fn get_user() {}\n')
        entries = result['http']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['path'], '/users/{id}')
        self.assertEqual(entries[0]['methods'], 'GET')

    def test_rust_route_axum_builder(self):
        result = self._scan_rs('r.rs', 'fn f() { let a = Router::new().route("/health", get(health)); }\n')
        entries = result['http']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['path'], '/health')
        self.assertEqual(entries[0]['methods'], 'GET')

    def test_rust_cli_top_level_main(self):
        result = self._scan_rs('main.rs', 'fn main() {}\n')
        self.assertEqual(len(result['cli']), 1)

    def test_rust_non_verb_attribute_not_a_route(self):
        """A non-HTTP attribute macro (e.g. `#[test]`) must not be a route."""
        result = self._scan_rs('t.rs', '#[test]\nfn it_works() {}\n')
        self.assertEqual(len(result['http']), 0)

    def test_rust_route_without_leading_slash_not_a_route(self):
        result = self._scan_rs('r.rs', 'fn f() { let a = x.route("relative", get(h)); }\n')
        self.assertEqual(len(result['http']), 0)

    def test_rust_actix_web_resource_route(self):
        result = self._scan_rs('r.rs', 'fn cfg() { s.service(web::resource("/tasks").route(web::get().to(list))); }\n')
        entries = [e for e in result['http'] if e['path'] == '/tasks']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['methods'], 'ANY')

    def test_rust_web_scope_route(self):
        result = self._scan_rs('r.rs', 'fn cfg() { s.service(web::scope("/api")); }\n')
        self.assertIn('/api', [e['path'] for e in result['http']])


class TestNavSurfaceCpp(unittest.TestCase):
    """Unit tests for the C++ surface scanner (nav_surface_cpp, BACK-403 pt 2)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def _scan_cpp(self, filename: str, content: str):
        from reveal.adapters.ast.nav_surface_cpp import scan_file_surface_cpp
        path = _write(self.tmp, filename, content)
        return scan_file_surface_cpp(path)

    def test_cpp_network_include(self):
        result = self._scan_cpp('c.cpp', '#include <curl/curl.h>\n')
        self.assertIn('curl/curl.h', [e['name'] for e in result['network']])

    def test_cpp_db_include(self):
        result = self._scan_cpp('d.cpp', '#include <pqxx/pqxx>\n')
        self.assertIn('pqxx/pqxx', [e['name'] for e in result['db']])

    def test_cpp_sdk_include(self):
        result = self._scan_cpp('a.cpp', '#include <aws/core/Aws.h>\n')
        self.assertIn('aws/core/Aws.h', [e['name'] for e in result['sdk']])

    def test_cpp_env_getenv(self):
        result = self._scan_cpp('cfg.cpp', 'void f() { auto k = getenv("API_KEY"); }\n')
        self.assertIn('API_KEY', [e['name'] for e in result['env']])

    def test_cpp_env_std_getenv(self):
        result = self._scan_cpp('cfg.cpp', 'void f() { auto k = std::getenv("PORT"); }\n')
        self.assertIn('PORT', [e['name'] for e in result['env']])

    def test_cpp_fs_ofstream(self):
        result = self._scan_cpp('w.cpp', 'void f() { std::ofstream out("/tmp/x"); }\n')
        self.assertIn('std::ofstream', [e['name'] for e in result['fs']])

    def test_cpp_route_cpphttplib(self):
        result = self._scan_cpp('h.cpp', 'void f() { svr.Get("/users", handler); }\n')
        entries = result['http']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['path'], '/users')
        self.assertEqual(entries[0]['methods'], 'GET')

    def test_cpp_route_crow_macro(self):
        result = self._scan_cpp('h.cpp', 'void f() { CROW_ROUTE(app, "/health")([](){ return 1; }); }\n')
        entries = [e for e in result['http'] if e['path'] == '/health']
        self.assertEqual(len(entries), 1)  # not double-counted by the nested call

    def test_cpp_cli_main(self):
        result = self._scan_cpp('m.cpp', 'int main() { return 0; }\n')
        self.assertEqual(len(result['cli']), 1)

    def test_cpp_lowercase_getter_not_a_route(self):
        """`cache.get("key")` uses a lowercase getter, not cpp-httplib's
        title-case `Get`, and its arg is not a path — must not be a route."""
        result = self._scan_cpp('x.cpp', 'void f() { auto v = cache.get("key"); }\n')
        self.assertEqual(len(result['http']), 0)


class TestPythonSurfacePrecision(unittest.TestCase):
    """BACK-1338 / BACK-1339: precision and recall gaps seen on reveal's own tree."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def _surfaces(self, source):
        _write(self.tmp, 'mod.py', source)
        return _scan_surface(Path(self.tmp))['surfaces']

    def test_urllib_parse_and_error_are_not_network(self):
        s = self._surfaces('''\
            import urllib.parse
            from urllib.parse import urlparse, parse_qs
            from urllib import parse
            import urllib.error
        ''')
        self.assertEqual(s['network'], [])

    def test_urllib_request_and_socket_still_network(self):
        s = self._surfaces('''\
            import urllib.request
            from urllib import request
            import socket
        ''')
        self.assertEqual({e['name'] for e in s['network']}, {'urllib.request', 'socket'})

    def test_delegating_write_method_is_not_fs(self):
        s = self._surfaces('''\
            class Tee:
                def write(self, data):
                    self.original.write(data)
                    self.capture.write(data)
                def writelines(self, lines):
                    self.original.writelines(lines)
        ''')
        self.assertEqual(s['fs'], [])

    def test_write_outside_a_write_method_still_fs(self):
        s = self._surfaces('''\
            def save(path, data):
                with open(path, 'w') as f:
                    f.write(data)
        ''')
        self.assertEqual({e['name'] for e in s['fs']}, {'open', 'f.write'})

    def test_long_write_target_truncated(self):
        # BACK-2268: a handle's write reports the path it was opened on, so the long expression
        # is that path; the open() row and the write row are cut the same way.
        s = self._surfaces('''\
            def save(data):
                with open(build_something_very_long(alpha_argument, beta_argument, gamma_argument), 'w') as f:
                    f.write(data)
        ''')
        for row in s['fs']:
            self.assertLessEqual(len(row['target']), 60)
            self.assertTrue(row['target'].endswith('…'))
        self.assertEqual(len({row['target'] for row in s['fs']}), 1)

    def test_mcpserver_constructor_detected(self):
        s = self._surfaces('''\
            from mcp.server import MCPServer

            server = MCPServer("demo")

            @server.tool()
            def ping() -> str:
                return "pong"
        ''')
        self.assertEqual([e['name'] for e in s['mcp']], ['ping'])

    def test_decorator_factory_registering_tools_detected(self):
        # reveal's own shape: @mcp_tool(...) wraps `mcp.tool(...)(wrapper)`.
        s = self._surfaces('''\
            from mcp.server import MCPServer

            mcp = MCPServer("demo")

            def mcp_tool(*, title=None):
                def decorator(fn):
                    def wrapper(*a, **k):
                        return fn(*a, **k)
                    mcp.tool(title=title)(wrapper)
                    return fn
                return decorator

            @mcp_tool(title="A")
            def alpha() -> str:
                return "a"

            @mcp_tool(title="B")
            def beta() -> str:
                return "b"
        ''')
        self.assertEqual([e['name'] for e in s['mcp']], ['alpha', 'beta'])

    def test_unrelated_decorator_factory_not_mcp(self):
        # Same factory shape, but it never touches an MCP instance.
        s = self._surfaces('''\
            from mcp.server import MCPServer

            mcp = MCPServer("demo")

            def logged(fn):
                def decorator(*a):
                    return fn(*a)
                return decorator

            @logged
            def helper():
                pass
        ''')
        self.assertEqual(s['mcp'], [])


class TestSurfaceByDir(unittest.TestCase):
    """BACK-1337: per-directory rollup answering "which layer touches which
    boundary kinds"."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        _write(self.tmp, 'app/db/repo.py', '''\
            import sqlite3
            import os
            KEY = os.environ.get('DB_URL')
        ''')
        _write(self.tmp, 'app/api/routes.py', '''\
            import os
            A = os.environ.get('A')
            B = os.environ.get('B')
            C = os.environ.get('C')
        ''')
        _write(self.tmp, 'app/api/util/run.py', '''\
            import subprocess
            def go():
                subprocess.run(['ls'])
        ''')
        _write(self.tmp, 'top.py', "import os\nX = os.environ.get('X')\n")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def _by_dir(self, query=''):
        from reveal.adapters.surface import SurfaceAdapter
        result = SurfaceAdapter(self.tmp, 'by=dir' + query).get_structure()
        return {r['dir']: r for r in result['by_dir']}, result

    def test_counts_per_directory_and_category(self):
        rows, _ = self._by_dir()
        self.assertEqual(rows['app/db']['counts'], {'db': 1, 'env': 1})
        self.assertEqual(rows['app/api']['counts'], {'env': 3})
        self.assertEqual(rows['app/api/util']['counts'], {'subprocess': 1})
        self.assertEqual(rows['.']['counts'], {'env': 1})
        self.assertEqual(rows['app/api']['total'], 3)

    def test_sorted_busiest_first_then_by_name(self):
        _, result = self._by_dir()
        totals = [(r['total'], r['dir']) for r in result['by_dir']]
        self.assertEqual(totals, sorted(totals, key=lambda t: (-t[0], t[1])))
        self.assertEqual(result['by_dir'][0]['dir'], 'app/api')

    def test_depth_rolls_subdirectories_up(self):
        rows, _ = self._by_dir('&depth=2')
        self.assertEqual(rows['app/api']['counts'], {'env': 3, 'subprocess': 1})
        self.assertNotIn('app/api/util', rows)

    def test_depth_one_survives_bool_coercion(self):
        # coerce_value() turns a literal 1 into True; depth=1 must still mean 1.
        rows, _ = self._by_dir('&depth=1')
        self.assertEqual(set(rows), {'app', '.'})
        self.assertEqual(rows['app']['total'], 6)

    def test_rollup_totals_match_flat_total(self):
        _, result = self._by_dir()
        self.assertEqual(sum(r['total'] for r in result['by_dir']), result['total'])

    def test_type_filter_respected(self):
        rows, result = self._by_dir('&type=subprocess')
        self.assertEqual(set(rows), {'app/api/util'})

    def test_absent_unless_requested(self):
        from reveal.adapters.surface import SurfaceAdapter
        self.assertNotIn('by_dir', SurfaceAdapter(self.tmp, '').get_structure())

    def test_invalid_by_and_depth_rejected(self):
        from reveal.adapters.surface import SurfaceAdapter
        for query in ('by=file', 'by=dir&depth=-1', 'by=dir&depth=abc'):
            with self.assertRaises(ValueError, msg=query):
                SurfaceAdapter(self.tmp, query).get_structure()

    def test_text_render_and_top(self):
        import contextlib
        _, result = self._by_dir()
        out = surface_text(result, top=2)
        self.assertIn('By directory (4):', out)
        self.assertIn('Showing top 2 directories', out)
        self.assertIn('env 3', out)
        self.assertIn('… 2 more directories', out)
        self.assertNotIn('Environment variables (', out)

    def test_cli_flags(self):
        args = create_surface_parser().parse_args(['x', '--by', 'dir', '--depth', '2'])
        self.assertEqual((args.view, args.dir_depth), ('dir', '2'))  # legacy flags of view and dir-depth (BACK-2623)
        with self.assertRaises(SystemExit):
            run_surface(create_surface_parser().parse_args(['x', '--by', 'file']))


if __name__ == '__main__':
    unittest.main()


@pytest.mark.parametrize('ext', ['.js', '.mjs', '.cjs', '.mts', '.cts'])
def test_every_js_ts_module_extension_is_scanned(tmp_path, ext):
    """BACK-1403: identical .mjs code produced 0 surface entries while coverage
    claimed the file was analyzed; .mts/.cts had no analyzer at all."""
    from reveal.adapters.surface import _scan_surface
    from reveal.adapters.contracts import _INTERFACE_FAMILY_EXTENSIONS
    from reveal.registry import get_analyzer
    (tmp_path / f"s{ext}").write_text(
        "const r = fetch('http://x');\nconst h = process.env.HOST;\n", encoding='utf-8')
    report = _scan_surface(tmp_path)
    assert [e['name'] for e in report['surfaces']['env']] == ['HOST']
    assert ext in _INTERFACE_FAMILY_EXTENSIONS
    assert get_analyzer(f"x{ext}", allow_fallback=False) is not None


# ---- BACK-1419: the text view says whether a network/db/sdk entry was found by an import or a call

def test_surface_text_says_call_for_a_call_found_entry():
    report = {'path': 'x', 'total': 2, 'surfaces': {
        'network': [{'type': 'import', 'name': 'requests', 'file': 'b.py', 'line': 1},
                    {'type': 'call', 'name': 'URLSession.shared.dataTask', 'file': 'a.swift', 'line': 4}]}}
    out = surface_text(report)
    assert '  import requests  b.py:1' in out
    assert '  call URLSession.shared.dataTask  a.swift:4' in out
    assert 'import URLSession' not in out
    assert 'Network I/O (imports and calls) (2):' in out


def test_surface_text_import_entries_without_a_type_still_read_as_imports():
    report = {'path': 'x', 'total': 1, 'surfaces': {
        'db': [{'name': 'sqlite3', 'file': 'b.py', 'line': 2}]}}
    assert '  import sqlite3  b.py:2' in surface_text(report)
