"""Unit tests for reveal/cli/routing.py

These tests verify the CLI routing logic, particularly the generic_adapter_handler
which tries multiple initialization patterns for adapters.
"""

import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import Mock, MagicMock, patch
from argparse import Namespace

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import pytest

from reveal.cli.routing import generic_adapter_handler, handle_uri, handle_adapter, handle_file_or_directory
from reveal.cli.routing import _render_structure, _render_element, _handle_check_mode

# BACK-1149: component-layer test -- single module in isolation, no subprocess/CLI/MCP/network
pytestmark = pytest.mark.component


class MockRenderer:
    """Mock renderer for testing."""

    @staticmethod
    def render_structure(result, format='text'):
        pass

    @staticmethod
    def render_element(result, format='text'):
        pass


class TestGenericAdapterHandler(unittest.TestCase):
    """Tests for generic_adapter_handler function."""

    def setUp(self):
        """Set up test fixtures."""
        self.mock_renderer = MockRenderer
        self.mock_args = Namespace(
            format='text',
            check=False,
            select=None,
            ignore=None
        )

    def test_no_arg_adapter_with_type_error(self):
        """Verify TypeError is caught when trying no-arg initialization.

        After the reveal://config fix, when resource is provided, we try resource-arg
        patterns first, avoiding the no-arg TypeError entirely (more efficient).
        """
        attempts = []

        class NoArgAdapter:
            def __init__(self, *args, **kwargs):
                attempts.append(('init', args, kwargs))
                if not args and not kwargs:
                    raise TypeError("No-arg not supported")
                # Accept other patterns
                self.resource = args[0] if args else None

            def get_structure(self):
                return {'type': 'test'}

        # With resource provided, should succeed efficiently (fewer attempts)
        with patch('sys.stdout'), patch('sys.exit'):
            generic_adapter_handler(
                NoArgAdapter,
                self.mock_renderer,
                'test',
                'some_resource',
                None,
                self.mock_args
            )

        # Should have succeeded (possibly on first try with resource-arg pattern)
        self.assertGreaterEqual(len(attempts), 1, "Should try initialization patterns")
        # Verify it succeeded by checking that an adapter instance was created
        self.assertTrue(any(args or kwargs for _, args, kwargs in attempts),
                       "Should have tried patterns with arguments")

    def test_no_arg_adapter_with_value_error(self):
        """Verify ValueError is caught when trying no-arg initialization.

        This test was originally for error recovery, but after the reveal://config fix,
        when resource is provided, we try resource-arg patterns first, avoiding the
        no-arg ValueError entirely (more efficient behavior).
        """
        attempts = []

        class ValueErrorAdapter:
            def __init__(self, *args, **kwargs):
                attempts.append(('init', args, kwargs))
                if not args and not kwargs:
                    raise ValueError("Resource parameter required")
                # Accept resource argument
                self.resource = args[0] if args else None

            def get_structure(self):
                return {'type': 'test'}

        # With resource provided, should succeed efficiently
        with patch('sys.stdout'), patch('sys.exit'):
            generic_adapter_handler(
                ValueErrorAdapter,
                self.mock_renderer,
                'test',
                'some_resource',
                None,
                self.mock_args
            )

        # Should have succeeded (possibly on first try with resource-arg pattern)
        self.assertGreaterEqual(len(attempts), 1, "Should try initialization patterns")
        # Verify it got the resource by checking attempts had arguments
        self.assertTrue(any(args for _, args, _ in attempts),
                       "Should have tried patterns with resource argument")

    def test_resource_arg_adapter_succeeds(self):
        """Verify adapter succeeds when resource pattern matches."""
        init_called = []

        class ResourceAdapter:
            def __init__(self, resource):
                init_called.append(resource)
                self.resource = resource

            def get_structure(self):
                return {'type': 'test', 'resource': self.resource}

        with patch('sys.stdout') as mock_stdout:
            generic_adapter_handler(
                ResourceAdapter,
                self.mock_renderer,
                'test',
                'my_resource',
                None,
                self.mock_args
            )

        self.assertEqual(len(init_called), 1)
        self.assertEqual(init_called[0], 'my_resource')

    def test_query_parsing_adapter(self):
        """Verify adapter with query string gets parsed correctly."""
        init_called = []

        class QueryAdapter:
            def __init__(self, path, query):
                init_called.append((path, query))
                self.path = path
                self.query = query

            def get_structure(self):
                return {'type': 'test', 'path': self.path, 'query': self.query}

        with patch('sys.stdout'):
            generic_adapter_handler(
                QueryAdapter,
                self.mock_renderer,
                'test',
                'path/to/file?type=function',
                None,
                self.mock_args
            )

        self.assertEqual(len(init_called), 1)
        path, query = init_called[0]
        self.assertEqual(path, 'path/to/file')
        self.assertEqual(query, 'type=function')

    def test_keyword_arg_adapter(self):
        """Verify adapter with keyword args works."""
        init_called = []

        class KeywordAdapter:
            def __init__(self, base_path=None, query=None):
                # Reject no-arg initialization to force Try 3 (keyword args)
                if base_path is None and query is None:
                    raise TypeError("Requires at least one argument")
                init_called.append({'base_path': base_path, 'query': query})
                self.base_path = base_path
                self.query = query

            def get_structure(self):
                return {'type': 'test'}

        with patch('sys.stdout'):
            generic_adapter_handler(
                KeywordAdapter,
                self.mock_renderer,
                'test',
                'some/path',
                None,
                self.mock_args
            )

        self.assertGreaterEqual(len(init_called), 1)
        # Should eventually call with base_path='some/path'
        self.assertTrue(
            any(call['base_path'] == 'some/path' for call in init_called),
            f"Expected base_path='some/path', got: {init_called}"
        )

    def test_full_uri_adapter(self):
        """Verify adapter expecting full URI works."""
        init_called = []

        class URIAdapter:
            def __init__(self, uri):
                init_called.append(uri)
                if '://' not in uri:
                    raise ValueError("Expected full URI")
                self.uri = uri

            def get_structure(self):
                return {'type': 'test', 'uri': self.uri}

        with patch('sys.stdout'):
            generic_adapter_handler(
                URIAdapter,
                self.mock_renderer,
                'mysql',
                'localhost:3306/db',
                None,
                self.mock_args
            )

        # Should try patterns and eventually construct full URI
        self.assertTrue(any('mysql://' in str(call) for call in init_called))

    def test_exception_handling_consistency(self):
        """Verify all Try blocks catch both TypeError and ValueError.

        This test documents the bugfix: before the fix, only TypeError was caught
        in Try blocks 1, 3, and 4. Now all blocks catch both TypeError and ValueError
        consistently, so adapters that raise ValueError (like git adapter) work correctly.
        """
        # Create adapter that alternates between TypeError and ValueError
        attempt_count = [0]

        class InconsistentAdapter:
            def __init__(self, *args, **kwargs):
                attempt_count[0] += 1
                # Alternate between exception types to test both are caught
                if attempt_count[0] % 2 == 0:
                    raise ValueError(f"ValueError on attempt {attempt_count[0]}")
                else:
                    raise TypeError(f"TypeError on attempt {attempt_count[0]}")

            def get_structure(self):
                return {'type': 'test'}

        # Should try all patterns without crashing on ValueError
        with patch('sys.stdout'), patch('sys.stderr'):
            with patch('sys.exit', side_effect=SystemExit(1)) as mock_exit:
                with self.assertRaises(SystemExit):
                    generic_adapter_handler(
                        InconsistentAdapter,
                        self.mock_renderer,
                        'test',
                        'resource',
                        None,
                        self.mock_args
                    )

        # Should have tried multiple patterns despite alternating exceptions
        # Try 1 (no args), Try 3 (keyword args), Try 4 (resource arg + nested try),
        # and Try 5 (full URI) should all be attempted
        self.assertGreaterEqual(
            attempt_count[0], 4,
            f"Should try at least 4 patterns (got {attempt_count[0]}), "
            "demonstrating both TypeError and ValueError are caught consistently"
        )
        # Should eventually call sys.exit(1) after all patterns fail
        mock_exit.assert_called_once_with(1)

    def test_empty_resource_defaults_to_current_dir(self):
        """Verify empty resource defaults to '.' for path-based adapters.

        Tests Try 3 (keyword args) which defaults empty resource to '.'.
        routing.py line 117: path = resource.rstrip('/') if resource else '.'
        """
        init_called = []

        class PathAdapter:
            def __init__(self, base_path=None, query=None):
                # Reject no-arg to force Try 3 keyword pattern
                if base_path is None and query is None:
                    raise TypeError("At least one argument required")
                # Reject full URIs (would succeed in Try 5)
                if base_path and '://' in base_path:
                    raise ValueError("Expected path, not URI")
                init_called.append({'base_path': base_path, 'query': query})
                self.base_path = base_path

            def get_structure(self):
                return {'type': 'test', 'path': self.base_path}

        with patch('sys.stdout'):
            generic_adapter_handler(
                PathAdapter,
                self.mock_renderer,
                'test',
                '',  # Empty resource
                None,
                self.mock_args
            )

        # Should default empty path to '.' (routing.py line 117)
        self.assertGreaterEqual(len(init_called), 1, "Adapter should be initialized")
        self.assertTrue(
            any(call['base_path'] == '.' for call in init_called),
            f"Empty resource should default to '.', got: {init_called}"
        )

    def test_import_error_message_is_the_error(self):
        """A missing dependency (ImportError at construction) fails like any raise: its
        message, which carries the install hint, is printed once on stderr and exits 1.
        It used to go to renderer.render_error, which printed its own spelling (BACK-1553)."""
        class MissingDependencyAdapter:
            def __init__(self, *args, **kwargs):
                raise ImportError("test:// requires some-package\nInstall with: pip install some-package")

            def get_structure(self):
                return {'type': 'test'}

        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            with self.assertRaises(SystemExit) as exc:
                generic_adapter_handler(MissingDependencyAdapter, self.mock_renderer,
                                        'test', 'resource', None, self.mock_args)

        self.assertEqual(exc.exception.code, 1)
        self.assertEqual(out.getvalue(), '')
        self.assertEqual(err.getvalue().count('pip install some-package'), 1)
        self.assertTrue(err.getvalue().startswith('Error (test://): test:// requires some-package'))

    def test_element_parameter_appended_for_uri(self):
        """Verify element is appended to URI for URI-based adapters.

        Tests Try 5 in routing which constructs full URI with element appended.
        For sqlite://path/to/db.sqlite with element 'table_name', should
        construct 'sqlite://path/to/db.sqlite/table_name'.
        """
        init_called = []

        class URIAdapter:
            def __init__(self, uri):
                init_called.append(uri)
                if '://' not in uri:
                    raise ValueError("Expected full URI with scheme")
                self.uri = uri

            def get_structure(self):
                return {'type': 'test', 'uri': self.uri}

        # Use a structure-only renderer (no render_element)
        class StructureOnlyRenderer:
            @staticmethod
            def render_structure(result, format='text'):
                pass

        with patch('sys.stdout'):
            generic_adapter_handler(
                URIAdapter,
                StructureOnlyRenderer,
                'sqlite',
                'path/to/db.sqlite',
                'table_name',  # element
                self.mock_args
            )

        # Verify URI construction: sqlite://path/to/db.sqlite/table_name
        self.assertGreaterEqual(len(init_called), 1, "Adapter should be initialized")
        # Should construct URI with scheme and element appended
        final_uri = init_called[-1]  # Last attempt should be the successful one
        self.assertIn('sqlite://', final_uri, "Should include scheme")
        self.assertIn('table_name', final_uri, "Should append element to URI")


class TestHandleUri(unittest.TestCase):
    """Legacy-plugin dispatch still injects flags before calling handle_adapter.

    Builtin generated routing is exercised through real CLI fixtures below.
    """

    def setUp(self):
        route = patch('reveal.cli.routing.declared.declared_adapter_class', return_value=None)
        route.start()
        self.addCleanup(route.stop)

    def test_invalid_uri_format(self):
        """Verify error handling for URI without :// separator."""
        mock_args = Namespace(format='text')

        with patch('sys.stderr') as mock_stderr, \
             patch('sys.exit', side_effect=SystemExit(2)) as mock_exit:
            with self.assertRaises(SystemExit):
                handle_uri('invalid_uri', None, mock_args)

            mock_exit.assert_called_once_with(2)  # D6 invalid invocation (BACK-2532)

    def test_unsupported_uri_scheme(self):
        """Verify error handling for unsupported URI scheme."""
        mock_args = Namespace(format='text')

        with patch('sys.stderr') as mock_stderr, \
             patch('sys.exit', side_effect=SystemExit(2)) as mock_exit:
            with self.assertRaises(SystemExit):
                handle_uri('foobar://resource', None, mock_args)

            mock_exit.assert_called_once_with(2)  # D6 invalid invocation (BACK-2532)

    def test_sort_injection_skipped_when_uri_has_sort(self):
        """URI ?sort= takes precedence — --sort flag must NOT be injected when URI already has sort=."""
        captured = {}

        def capture_adapter(adapter_class, scheme, resource, element, args):
            captured['resource'] = resource

        mock_args = Namespace(format='text', sort='complexity', desc=False)
        with patch('reveal.cli.routing.uri.handle_adapter', side_effect=capture_adapter):
            with self.assertRaises(SystemExit) as rejected:  # BACK-2654 rule 1: it used to keep the URI's sort
                handle_uri('ast://src?sort=name', None, mock_args)
            self.assertEqual(rejected.exception.code, 2)
            handle_uri('ast://src?sort=name', None, Namespace(format='text', sort='name', desc=False))

        self.assertEqual(captured['resource'].count('sort='), 1)

    def test_sort_injection_applied_when_uri_has_no_sort(self):
        """--sort is injected into URI when URI has no sort= param."""
        captured = {}

        def capture_adapter(adapter_class, scheme, resource, element, args):
            captured['resource'] = resource

        mock_args = Namespace(format='text', sort='lines', desc=False)
        with patch('reveal.cli.routing.uri.handle_adapter', side_effect=capture_adapter):
            handle_uri('ast://src?complexity>10', None, mock_args)

        self.assertIn('sort=lines', captured['resource'])

    def test_sort_desc_prefix_applied(self):
        """--sort with --desc prepends '-' to sort field when injecting into URI."""
        captured = {}

        def capture_adapter(adapter_class, scheme, resource, element, args):
            captured['resource'] = resource

        mock_args = Namespace(format='text', sort='lines', desc=True)
        with patch('reveal.cli.routing.uri.handle_adapter', side_effect=capture_adapter):
            handle_uri('ast://src', None, mock_args)

        self.assertIn('sort=-lines', captured['resource'])

    def test_tilde_expanded_in_resource_path(self):
        """A leading ~/... in the resource is expanded before dispatch.

        Single-quoted 'scheme://~/dir?query' never reaches shell tilde expansion
        (the ? forces quoting), and only some adapters called expanduser()
        themselves — this is centralized in handle_uri() so every scheme behaves
        consistently.
        """
        captured = {}

        def capture_adapter(adapter_class, scheme, resource, element, args):
            captured['resource'] = resource

        mock_args = Namespace(format='text', sort=None, desc=False)
        with patch('reveal.cli.routing.uri.handle_adapter', side_effect=capture_adapter):
            handle_uri('markdown://~/notes?type=x', None, mock_args)

        expected_home = os.path.expanduser('~')
        self.assertTrue(captured['resource'].startswith(expected_home))
        self.assertNotIn('~', captured['resource'])
        self.assertTrue(captured['resource'].endswith('?type=x'))

    def test_tilde_in_query_value_left_untouched(self):
        """A literal ~ inside the query string (not the path) is not expanded."""
        captured = {}

        def capture_adapter(adapter_class, scheme, resource, element, args):
            captured['resource'] = resource

        mock_args = Namespace(format='text', sort=None, desc=False)
        with patch('reveal.cli.routing.uri.handle_adapter', side_effect=capture_adapter):
            handle_uri('ast://src?name=~foo', None, mock_args)

        self.assertIn('name=~foo', captured['resource'])

    def test_no_tilde_resource_unchanged(self):
        """A resource with no leading ~ is passed through unmodified."""
        captured = {}

        def capture_adapter(adapter_class, scheme, resource, element, args):
            captured['resource'] = resource

        mock_args = Namespace(format='text', sort=None, desc=False)
        with patch('reveal.cli.routing.uri.handle_adapter', side_effect=capture_adapter):
            handle_uri('ast://src?complexity>10', None, mock_args)

        self.assertEqual(captured['resource'], 'src?complexity>10')

    def test_limit_injected_when_explicitly_passed(self):
        """BACK-1108: --limit was parsed by argparse but never reached the
        adapter for any URI-scheme target -- only ?limit=N in the URI
        itself worked. Explicit --limit must now be injected into the
        query string, mirroring the existing --sort injection."""
        captured = {}

        def capture_adapter(adapter_class, scheme, resource, element, args):
            captured['resource'] = resource

        mock_args = Namespace(format='text', sort=None, desc=False, limit=5)
        with patch('sys.argv', ['reveal', 'ast://src', '--limit', '5']), \
             patch('reveal.cli.routing.uri.handle_adapter', side_effect=capture_adapter):
            handle_uri('ast://src', None, mock_args)

        self.assertIn('limit=5', captured['resource'])

    def test_limit_not_injected_when_flag_absent(self):
        """--limit's argparse default is None (the unrelated `check` text-output cap
        of 50 is applied by check itself), so an untyped --limit injects nothing --
        otherwise every unlimited-by-default resource query would silently cap."""
        captured = {}

        def capture_adapter(adapter_class, scheme, resource, element, args):
            captured['resource'] = resource

        mock_args = Namespace(format='text', sort=None, desc=False, limit=None)
        with patch('reveal.cli.routing.uri.handle_adapter', side_effect=capture_adapter):
            handle_uri('ast://src', None, mock_args)

        self.assertEqual(captured['resource'], 'src')

    def test_limit_injection_skipped_when_uri_has_limit(self):
        """URI ?limit= takes precedence -- --limit flag must NOT be injected
        when the URI already specifies a limit."""
        captured = {}

        def capture_adapter(adapter_class, scheme, resource, element, args):
            captured['resource'] = resource

        mock_args = Namespace(format='text', sort=None, desc=False, limit=1)
        with patch('sys.argv', ['reveal', 'ast://src?limit=3', '--limit', '1']), \
             patch('reveal.cli.routing.uri.handle_adapter', side_effect=capture_adapter):
            # BACK-2654 rule 1: a different --limit beside ?limit= is invalid (the URI used to win).
            with self.assertRaises(SystemExit) as rejected:
                handle_uri('ast://src?limit=3', None, mock_args)
            self.assertEqual(rejected.exception.code, 2)
            handle_uri('ast://src?limit=3', None, Namespace(format='text', sort=None, desc=False, limit=3))

        self.assertEqual(captured['resource'].count('limit='), 1)

    def test_limit_equals_form_detected(self):
        """--limit=N (equals form) is also recognized as explicit, not just
        the separate-argument --limit N form."""
        captured = {}

        def capture_adapter(adapter_class, scheme, resource, element, args):
            captured['resource'] = resource

        mock_args = Namespace(format='text', sort=None, desc=False, limit=2)
        with patch('sys.argv', ['reveal', 'ast://src', '--limit=2']), \
             patch('reveal.cli.routing.uri.handle_adapter', side_effect=capture_adapter):
            handle_uri('ast://src', None, mock_args)

        self.assertIn('limit=2', captured['resource'])


class TestHandleAdapter(unittest.TestCase):
    """Tests for handle_adapter function."""

    def test_renderer_not_found(self):
        """Verify error handling when no renderer is registered for scheme."""

        class TestAdapter:
            def __init__(self):
                pass

            def get_structure(self):
                return {'type': 'test'}

        mock_args = Namespace(format='text', check=False)

        with patch('reveal.adapters.base.get_renderer_class', return_value=None):
            with patch('sys.stderr') as mock_stderr, \
                 patch('sys.exit', side_effect=SystemExit(1)) as mock_exit:
                with self.assertRaises(SystemExit):
                    handle_adapter(TestAdapter, 'test', 'resource', None, mock_args)

                mock_exit.assert_called_once_with(1)


class TestGenericAdapterHandlerEdgeCases(unittest.TestCase):
    """Additional tests for generic_adapter_handler edge cases."""

    def test_check_flag_with_adapter_support(self):
        """Verify --check flag is processed when adapter supports it."""

        class CheckableAdapter:
            def __init__(self, resource=None):
                self.resource = resource

            def check(self):
                return {'status': 'ok', 'exit_code': 0}

            def get_structure(self):
                return {'type': 'test'}

        class CheckRenderer:
            @staticmethod
            def render_check(result, format='text', **kwargs):
                # Accept any kwargs for compatibility with SSL filter options
                pass

            @staticmethod
            def render_structure(result, format='text'):
                pass

        mock_args = Namespace(
            format='text',
            check=True,
            select=None,
            ignore=None,
            only_failures=False,
            summary=False,
            expiring_within=None
        )

        with patch('sys.stdout'), \
             patch('sys.exit', side_effect=SystemExit(0)) as mock_exit:
            with self.assertRaises(SystemExit):
                generic_adapter_handler(
                    CheckableAdapter,
                    CheckRenderer,
                    'test',
                    'resource',
                    None,
                    mock_args
                )

            mock_exit.assert_called_once_with(0)

    def test_check_with_select_parameter(self):
        """Verify --select parameter is split and passed to check()."""

        class SelectableAdapter:
            def __init__(self, resource=None):
                self.resource = resource

            def check(self, select=None):
                # Verify select is passed as list
                assert isinstance(select, list), f"select should be list, got {type(select)}"
                assert select == ['C901', 'C902'], f"Expected ['C901', 'C902'], got {select}"
                return {'status': 'ok', 'exit_code': 0}

            def get_structure(self):
                return {'type': 'test'}

        class CheckRenderer:
            @staticmethod
            def render_check(result, format='text', **kwargs):
                pass

        mock_args = Namespace(
            format='text',
            check=True,
            select='C901,C902',  # Comma-separated string
            ignore=None,
            only_failures=False,
            summary=False,
            expiring_within=None
        )

        with patch('sys.stdout'), \
             patch('sys.exit', side_effect=SystemExit(0)):
            with self.assertRaises(SystemExit):
                generic_adapter_handler(
                    SelectableAdapter,
                    CheckRenderer,
                    'test',
                    'resource',
                    None,
                    mock_args
                )

    def test_check_with_ignore_parameter(self):
        """Verify --ignore parameter is split and passed to check()."""

        class IgnorableAdapter:
            def __init__(self, resource=None):
                self.resource = resource

            def check(self, ignore=None):
                # Verify ignore is passed as list
                assert isinstance(ignore, list), f"ignore should be list, got {type(ignore)}"
                assert ignore == ['I001', 'I002'], f"Expected ['I001', 'I002'], got {ignore}"
                return {'status': 'ok', 'exit_code': 0}

            def get_structure(self):
                return {'type': 'test'}

        class CheckRenderer:
            @staticmethod
            def render_check(result, format='text', **kwargs):
                pass

        mock_args = Namespace(
            format='text',
            check=True,
            select=None,
            ignore='I001,I002',  # Comma-separated string
            only_failures=False,
            summary=False,
            expiring_within=None
        )

        with patch('sys.stdout'), \
             patch('sys.exit', side_effect=SystemExit(0)):
            with self.assertRaises(SystemExit):
                generic_adapter_handler(
                    IgnorableAdapter,
                    CheckRenderer,
                    'test',
                    'resource',
                    None,
                    mock_args
                )

    def test_check_with_both_select_and_ignore(self):
        """Verify both --select and --ignore work together."""

        class FilterableAdapter:
            def __init__(self, resource=None):
                self.resource = resource

            def check(self, select=None, ignore=None):
                # Verify both parameters are passed correctly
                assert select == ['C901'], f"Expected ['C901'], got {select}"
                assert ignore == ['I001', 'I002'], f"Expected ['I001', 'I002'], got {ignore}"
                return {'status': 'ok', 'exit_code': 0}

            def get_structure(self):
                return {'type': 'test'}

        class CheckRenderer:
            @staticmethod
            def render_check(result, format='text', **kwargs):
                pass

        mock_args = Namespace(
            format='text',
            check=True,
            select='C901',
            ignore='I001,I002',
            only_failures=False,
            summary=False,
            expiring_within=None
        )

        with patch('sys.stdout'), \
             patch('sys.exit', side_effect=SystemExit(0)):
            with self.assertRaises(SystemExit):
                generic_adapter_handler(
                    FilterableAdapter,
                    CheckRenderer,
                    'test',
                    'resource',
                    None,
                    mock_args
                )

    def test_check_without_filter_support(self):
        """Verify adapter.check() works even if it doesn't support select/ignore."""

        class BasicCheckAdapter:
            def __init__(self, resource=None):
                self.resource = resource

            def check(self):
                # No select/ignore parameters
                return {'status': 'ok', 'exit_code': 0}

            def get_structure(self):
                return {'type': 'test'}

        class CheckRenderer:
            @staticmethod
            def render_check(result, format='text', **kwargs):
                pass

        mock_args = Namespace(
            format='text',
            check=True,
            select='C901',
            ignore='I001',
            only_failures=False,
            summary=False,
            expiring_within=None
        )

        # Should not crash even though adapter doesn't support filters
        with patch('sys.stdout'), \
             patch('sys.exit', side_effect=SystemExit(0)):
            with self.assertRaises(SystemExit):
                generic_adapter_handler(
                    BasicCheckAdapter,
                    CheckRenderer,
                    'test',
                    'resource',
                    None,
                    mock_args
                )

    def test_element_not_found_error(self):
        """Verify error handling when requested element doesn't exist."""

        class ElementAdapter:
            ELEMENT_NAMESPACE_ADAPTER = True

            def __init__(self):
                # No-arg init for env-like adapter
                pass

            def get_element(self, name):
                # Simulate element not found
                return None

            def list_elements(self):
                return ['elem1', 'elem2']

            def get_structure(self):
                return {'type': 'test'}

        class ElementRenderer:
            @staticmethod
            def render_element(result, format='text'):
                pass

            @staticmethod
            def render_structure(result, format='text'):
                pass

        mock_args = Namespace(
            format='text',
            check=False
        )

        with patch('sys.stderr'), \
             patch('sys.exit', side_effect=SystemExit(2)) as mock_exit:
            with self.assertRaises(SystemExit):
                generic_adapter_handler(
                    ElementAdapter,
                    ElementRenderer,
                    'env',  # Use 'env' scheme which is in ELEMENT_NAMESPACE_ADAPTERS
                    'nonexistent_elem',  # This becomes the element when resource_is_element=True
                    None,
                    mock_args
                )

            mock_exit.assert_called_once_with(2)  # invalid request, BACK-2521

    def test_file_not_found_error_handling(self):
        """Verify FileNotFoundError is caught gracefully in adapter init.

        This tests the OSError family handling we just added.
        """
        attempts = []

        class FileErrorAdapter:
            def __init__(self, *args, **kwargs):
                attempts.append(('init', args, kwargs))
                # First few attempts raise FileNotFoundError
                if len(attempts) < 3:
                    raise FileNotFoundError("File not found")
                # Final attempt succeeds with full URI pattern
                if args and isinstance(args[0], str) and '://' in args[0]:
                    self.uri = args[0]
                else:
                    raise ValueError("Need URI")

            def get_structure(self):
                return {'type': 'test'}

        mock_renderer = MockRenderer
        mock_args = Namespace(format='text', check=False)

        with patch('sys.stdout'):
            generic_adapter_handler(
                FileErrorAdapter,
                mock_renderer,
                'test',
                'resource',
                None,
                mock_args
            )

        # Should have tried multiple times before succeeding
        self.assertGreaterEqual(len(attempts), 3, "Should try multiple patterns after FileNotFoundError")

    def test_is_a_directory_error_handling(self):
        """Verify IsADirectoryError is caught gracefully in adapter init."""
        attempts = []

        class DirErrorAdapter:
            def __init__(self, *args, **kwargs):
                attempts.append(('init', args, kwargs))
                # First few attempts raise IsADirectoryError
                if len(attempts) < 3:
                    raise IsADirectoryError("Is a directory")
                # Final attempt succeeds with full URI pattern
                if args and isinstance(args[0], str) and '://' in args[0]:
                    self.uri = args[0]
                else:
                    raise ValueError("Need URI")

            def get_structure(self):
                return {'type': 'test'}

        mock_renderer = MockRenderer
        mock_args = Namespace(format='text', check=False)

        with patch('sys.stdout'):
            generic_adapter_handler(
                DirErrorAdapter,
                mock_renderer,
                'test',
                'resource',
                None,
                mock_args
            )

        # Should have tried multiple times before succeeding
        self.assertGreaterEqual(len(attempts), 3, "Should try multiple patterns after IsADirectoryError")


class TestHandleFileOrDirectory(unittest.TestCase):
    """Tests for handle_file_or_directory function."""

    def test_hotspots_flag_error(self):
        """Verify --hotspots flag shows error with instructions."""
        import tempfile

        with tempfile.NamedTemporaryFile(delete=False) as f:
            temp_path = f.name

        try:
            mock_args = Namespace(
                hotspots=True,
                format='text'
            )

            with patch('sys.stderr'), \
                 patch('sys.exit', side_effect=SystemExit(1)) as mock_exit:
                with self.assertRaises(SystemExit):
                    handle_file_or_directory(temp_path, mock_args)

                mock_exit.assert_called_once_with(2)  # a usage error (D6), BACK-2621 decision 8
        finally:
            os.unlink(temp_path)

    def test_path_not_found_error(self):
        """Verify error when path doesn't exist."""
        mock_args = Namespace(
            hotspots=False,
            format='text'
        )

        with patch('sys.stderr'), \
             patch('sys.exit', side_effect=SystemExit(1)) as mock_exit:
            with self.assertRaises(SystemExit):
                handle_file_or_directory('/nonexistent/path', mock_args)

            mock_exit.assert_called_once_with(2)

    def test_directory_tree_view(self):
        """Verify directory shows tree view."""
        import tempfile

        with tempfile.TemporaryDirectory() as temp_dir:
            mock_args = Namespace(
                hotspots=False,
                recursive=False,
                check=False,
                depth=2,
                max_entries=100,
                fast=False,
                respect_gitignore=True,
                exclude=None
            )

            with patch('reveal.tree_view.show_directory_tree', return_value='tree output') as mock_tree:
                with patch('sys.stdout'):
                    handle_file_or_directory(temp_dir, mock_args)

                # Verify show_directory_tree was called
                mock_tree.assert_called_once()

    def test_directory_max_items_hint_not_applicable(self):
        """BACK-1203: --max-items/--max-snippet-chars have no analog on a
        directory tree (it already has --max-entries for that) -- hint on
        stderr instead of silently ignoring, like BACK-1202's precedent."""
        import tempfile
        from io import StringIO

        with tempfile.TemporaryDirectory() as temp_dir:
            mock_args = Namespace(
                hotspots=False,
                recursive=False,
                check=False,
                depth=2,
                max_entries=100,
                max_items=5,
                max_snippet_chars=None,
                fast=False,
                respect_gitignore=True,
                exclude=None
            )

            stderr = StringIO()
            with patch('reveal.tree_view.show_directory_tree', return_value='tree output'):
                with patch('sys.stdout'), patch('sys.stderr', stderr):
                    handle_file_or_directory(temp_dir, mock_args)

            assert '--max-items' in stderr.getvalue()
            assert '--max-entries' in stderr.getvalue()

    @pytest.mark.until_cut
    def test_directory_recursive_check(self):
        """Verify directory with --check delegates to run_check (canonical implementation)."""
        import tempfile

        with tempfile.TemporaryDirectory() as temp_dir:
            mock_args = Namespace(
                hotspots=False,
                recursive=True,
                check=True,
                format='text',
                select=None,
                ignore=None,
                no_breadcrumbs=False
            )

            with patch('reveal.cli.commands.check.run_check') as mock_run:
                handle_file_or_directory(temp_dir, mock_args)
                # run_check gets the same args, wrapped by the flag ledger (BACK-1606)
                mock_run.assert_called_once()
                passed = mock_run.call_args[0][0]
                for key, value in vars(mock_args).items():
                    self.assertEqual(getattr(passed, key), value)

    def test_file_calls_handle_file(self):
        """Verify file path calls handle_file."""
        import tempfile
        from pathlib import Path

        with tempfile.NamedTemporaryFile(delete=False, suffix='.txt') as f:
            temp_path = f.name
            f.write(b"test content")

        try:
            mock_args = Namespace(
                hotspots=False,
                element=None,
                meta=False,
                format='text'
            )

            # Patch handle_file where _handle_file_path binds it (routing.file submodule)
            from reveal.cli.routing import file as routing_file

            with patch.object(routing_file, 'handle_file') as mock_handle:
                handle_file_or_directory(temp_path, mock_args)

                # Verify handle_file was called
                mock_handle.assert_called_once()
                call_args = mock_handle.call_args.args
                assert call_args[:4] == (temp_path, None, False, 'text')
                # The view runs on a copy that records which flags it reads (BACK-1634).
                for name, value in vars(mock_args).items():
                    assert getattr(call_args[4], name) == value
        finally:
            os.unlink(temp_path)

    @pytest.mark.until_cut
    def test_recursive_check_json_format(self):
        """Verify --format=json is passed through when --check delegates to run_check."""
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmpdir:
            Path(tmpdir, "test.py").write_text("x = 1\n")

            mock_args = Namespace(
                recursive=True,
                check=True,
                format='json',
                select=None,
                ignore=None,
                hotspots=False
            )

            with patch('reveal.cli.commands.check.run_check') as mock_run:
                handle_file_or_directory(tmpdir, mock_args)
                mock_run.assert_called_once()
                # Verify args with json format were passed through
                self.assertEqual(mock_run.call_args[0][0].format, 'json')


class TestHandleFile(unittest.TestCase):
    """Tests for handle_file function."""

    def test_no_analyzer_found_error(self):
        """Verify error when no analyzer exists for file type."""
        import tempfile
        from pathlib import Path
        from reveal.cli.routing import handle_file

        # Create temp file with unsupported extension
        with tempfile.NamedTemporaryFile(delete=False, suffix='.xyz123') as f:
            temp_path = f.name
            f.write(b"test content")

        try:
            with patch('sys.stderr'), \
                 patch('sys.exit', side_effect=SystemExit(1)) as mock_exit:
                with self.assertRaises(SystemExit):
                    handle_file(temp_path, None, False, 'text', None)

                mock_exit.assert_called_once_with(2)
        finally:
            os.unlink(temp_path)

    def test_show_metadata_flag(self):
        """Verify show_meta=True calls show_metadata."""
        import tempfile
        from reveal.cli.routing import handle_file

        with tempfile.NamedTemporaryFile(delete=False, suffix='.py', mode='w') as f:
            f.write("x = 1\n")
            temp_path = f.name

        try:
            mock_args = Namespace()

            # Patch where it's imported from (reveal.display)
            with patch('reveal.display.show_metadata') as mock_show_meta:
                handle_file(temp_path, None, True, 'text', mock_args)
                mock_show_meta.assert_called_once()
        finally:
            os.unlink(temp_path)

    def test_validate_schema_flag(self):
        """Verify --validate-schema flag calls run_schema_validation."""
        import tempfile
        from reveal.file_handler import handle_file
        from reveal import checks

        with tempfile.NamedTemporaryFile(delete=False, suffix='.py', mode='w') as f:
            f.write("x = 1\n")
            temp_path = f.name

        try:
            mock_args = Namespace(
                validate_schema='schema.json',
                no_breadcrumbs=False,
                no_fallback=False,
                extract=None,
                check=False
            )

            with patch.object(checks, 'run_schema_validation') as mock_validate:
                handle_file(temp_path, None, False, 'text', mock_args)
                mock_validate.assert_called_once()
        finally:
            os.unlink(temp_path)

    def test_check_flag(self):
        """Verify reveal check <file> calls run_pattern_detection."""
        import tempfile
        from reveal.cli.commands.check import run_check
        from reveal import checks

        with tempfile.NamedTemporaryFile(delete=False, suffix='.py', mode='w') as f:
            f.write("x = 1\n")
            temp_path = f.name

        try:
            mock_args = Namespace(
                path=temp_path,
                rules=False,
                explain=None,
                no_fallback=False,
                select=None,
                ignore=None,
                format='text',
            )

            with patch.object(checks, 'run_pattern_detection', return_value=(0, False, False)) as mock_check:
                with patch('sys.exit'):
                    run_check(mock_args)
                mock_check.assert_called_once()
        finally:
            os.unlink(temp_path)

    def test_check_also_json_writes_the_same_report_format_json_prints(self):
        """BACK-1248: --also-json used to be wired only for the uri:// render
        paths, so `reveal check` accepted the flag and wrote nothing (later:
        warned and wrote nothing), forcing consumers to dispatch check twice
        over the same tree. It now writes the artifact, and the artifact is
        the same document `--format json` prints."""
        import json
        import tempfile
        import subprocess
        import sys as _sys
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outdir:
            proj = Path(tmp) / 'proj'
            proj.mkdir()
            (proj / 'sample.py').write_text("import os\n\n\ndef f(a):\n    return eval(a)\n", encoding='utf-8')
            # A file T006 can't read, so the run has a scan disclosure to carry:
            # an artifact that drops it says [] -- "the scan was complete".
            (proj / 'a.js').write_text("function g(x) { return x; }\n", encoding='utf-8')

            # Both targets: a single file and a directory render check's JSON
            # through different code paths and emit different (correct) shapes.
            # --also-json must follow whichever one the invocation used, from
            # both the text and the grep render. Targets are relative, as typed
            # (BACK-1366): an absolute one hid a resolved `source` everywhere
            # but macOS, whose temp dir is a symlink.
            # The artifact lives outside `tmp` so writing it doesn't add a file
            # to the very tree the directory case is scanning.
            for target in ('proj/sample.py', 'proj'):
                def run(*extra):
                    return subprocess.run(
                        [_sys.executable, '-m', 'reveal', 'check', target,
                         '--exit-zero', *extra],
                        capture_output=True, text=True, encoding='utf-8', cwd=tmp,
                    )

                printed = json.loads(run('--format', 'json').stdout)
                self.assertEqual(printed['source'], target)
                for render in ('text', 'grep'):
                    artifact = Path(outdir) / f'{render}.json'
                    rendered = run('--format', render, '--output', f'json={artifact}')
                    self.assertTrue(
                        artifact.exists(),
                        f"artifact not written for {target} ({render}): {rendered.stderr}",
                    )
                    written = json.loads(artifact.read_text(encoding='utf-8'))
                    self.assertEqual(written['type'], 'check')
                    self.assertEqual(
                        written, printed,
                        f"--also-json artifact ({render}) differs from --format json for {target}",
                    )
                if target == 'proj':
                    self.assertTrue(printed['summary']['scan_disclosures'], "fixture lost its disclosure")

    def test_check_also_json_artifact_ignores_the_text_only_limit_flag(self):
        """BACK-1248: --limit is a print-density cap on the human report. It
        must not truncate the machine artifact, or --also-json's content would
        depend on a flag that exists only to shorten terminal output."""
        import json
        import tempfile
        import subprocess
        import sys as _sys
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outdir:
            for i in range(5):
                (Path(tmp) / f'm{i}.py').write_text("def f(a):\n    return eval(a)\n")

            def artifact_files(*extra):
                out = Path(outdir) / 'a.json'  # outside the checked tree: a report inside it is checked too
                subprocess.run(
                    [_sys.executable, '-m', 'reveal', 'check', tmp, '--exit-zero',
                     '--output', f'json={out}', *extra],
                    capture_output=True, text=True, encoding='utf-8',
                )
                return json.loads(out.read_text())['files']

            self.assertEqual(artifact_files(), artifact_files('--limit', '1'))

    def test_element_extraction(self):
        """Verify element parameter calls extract_element."""
        import tempfile
        from reveal.cli.routing import handle_file

        with tempfile.NamedTemporaryFile(delete=False, suffix='.py', mode='w') as f:
            f.write("def foo(): pass\n")
            temp_path = f.name

        try:
            mock_args = Namespace(
                check=False,
                validate_schema=None,
                no_breadcrumbs=False
            )

            # Patch where it's imported from (reveal.display)
            with patch('reveal.display.extract_element') as mock_extract:
                handle_file(temp_path, 'foo', False, 'text', mock_args)
                mock_extract.assert_called_once()
        finally:
            os.unlink(temp_path)

    def test_default_show_structure(self):
        """Verify default case calls show_structure."""
        import tempfile
        from reveal.cli.routing import handle_file

        with tempfile.NamedTemporaryFile(delete=False, suffix='.py', mode='w') as f:
            f.write("x = 1\n")
            temp_path = f.name

        try:
            mock_args = Namespace(
                check=False,
                validate_schema=None,
                no_breadcrumbs=False
            )

            # Patch where it's imported from (reveal.display)
            with patch('reveal.display.show_structure') as mock_show:
                handle_file(temp_path, None, False, 'text', mock_args)
                mock_show.assert_called_once()
        finally:
            os.unlink(temp_path)

    def test_no_fallback_flag(self):
        """Verify --fallback off (legacy --no-fallback) prevents fallback analyzer."""
        import tempfile
        from reveal.cli.routing import handle_file
        from reveal import registry

        with tempfile.NamedTemporaryFile(delete=False, suffix='.txt') as f:
            f.write(b"test content")
            temp_path = f.name

        try:
            mock_args = Namespace(
                fallback=False,
                check=False,
                validate_schema=None
            )

            with patch.object(registry, 'get_analyzer', return_value=None) as mock_get:
                with patch('sys.stderr'), \
                     patch('sys.exit', side_effect=SystemExit(1)):
                    with self.assertRaises(SystemExit):
                        handle_file(temp_path, None, False, 'text', mock_args)

                # Verify get_analyzer was called with allow_fallback=False
                mock_get.assert_called_once()
                call_kwargs = mock_get.call_args[1]
                self.assertFalse(call_kwargs['allow_fallback'])
        finally:
            os.unlink(temp_path)


class TestAdapterParameters(unittest.TestCase):
    """Test parameter passing to adapter methods."""

    def test_hotspots_flag_passed_to_stats_adapter(self):
        """Verify --hotspots flag is passed to stats adapter get_structure()."""
        import inspect
        from unittest.mock import create_autospec

        # Create a mock get_structure method with proper signature
        def mock_get_structure(hotspots=False, **kwargs):
            return {'files': 5, 'hotspots': []}

        # Create mock adapter
        mock_adapter = Mock()
        mock_adapter.get_structure = create_autospec(mock_get_structure, return_value={'files': 5, 'hotspots': []})

        # Create args with hotspots=True
        mock_args = Namespace(
            format='text',
            check=False,
            hotspots=True,  # The flag we're testing
            select=None,
            ignore=None
        )

        # Mock renderer
        mock_renderer = Mock()
        mock_renderer.render_structure = Mock()
        mock_renderer.exit_code = Mock(return_value=0)  # a renderer's findings exit (BACK-916)
        mock_renderer.render_element = Mock()

        # Call generic_adapter_handler (simulating stats:// with --hotspots)
        generic_adapter_handler(
            adapter_class=Mock(return_value=mock_adapter),
            renderer_class=mock_renderer,
            scheme='stats',
            resource='.',
            element=None,
            args=mock_args
        )

        # Verify get_structure() was called with hotspots=True
        mock_adapter.get_structure.assert_called_once()
        call_kwargs = mock_adapter.get_structure.call_args[1]
        self.assertTrue(call_kwargs.get('hotspots', False),
                       "hotspots parameter should be True when --hotspots flag is set")

    def test_stats_filters_passed_to_adapter(self):
        """Verify stats filter parameters (min_lines, etc.) are passed to adapter."""
        from unittest.mock import create_autospec

        # Create a mock get_structure method with filter parameters in signature
        def mock_get_structure(hotspots=False, min_lines=None, max_lines=None,
                             min_complexity=None, max_complexity=None,
                             min_functions=None, **kwargs):
            return {'files': 5}

        # Create mock adapter
        mock_adapter = Mock()
        mock_adapter.get_structure = create_autospec(mock_get_structure, return_value={'files': 5})

        # Create args with filter parameters
        mock_args = Namespace(
            format='text',
            check=False,
            hotspots=False,
            min_lines=50,
            max_lines=500,
            min_complexity=5.0,
            select=None,
            ignore=None
        )

        # Mock renderer
        mock_renderer = Mock()
        mock_renderer.render_structure = Mock()
        mock_renderer.exit_code = Mock(return_value=0)  # a renderer's findings exit (BACK-916)

        # Call generic_adapter_handler
        generic_adapter_handler(
            adapter_class=Mock(return_value=mock_adapter),
            renderer_class=mock_renderer,
            scheme='stats',
            resource='.',
            element=None,
            args=mock_args
        )

        # Verify filter parameters were passed
        mock_adapter.get_structure.assert_called_once()
        call_kwargs = mock_adapter.get_structure.call_args[1]
        self.assertEqual(call_kwargs.get('min_lines'), 50)
        self.assertEqual(call_kwargs.get('max_lines'), 500)
        self.assertEqual(call_kwargs.get('min_complexity'), 5.0)

    def test_code_only_flag_passed_to_stats_adapter(self):
        """Verify --code-only flag is passed to stats adapter."""
        from unittest.mock import create_autospec

        # Create a mock get_structure method with code_only in signature
        def mock_get_structure(hotspots=False, code_only=False, **kwargs):
            return {'files': 10, 'filtered_count': 5 if code_only else 0}

        # Create mock adapter
        mock_adapter = Mock()
        mock_adapter.get_structure = create_autospec(mock_get_structure, return_value={'files': 5})

        # Create args with code_only=True
        mock_args = Namespace(
            format='text',
            check=False,
            hotspots=False,
            code_only=True,  # The flag we're testing
            select=None,
            ignore=None
        )

        # Mock renderer
        mock_renderer = Mock()
        mock_renderer.render_structure = Mock()
        mock_renderer.exit_code = Mock(return_value=0)  # a renderer's findings exit (BACK-916)

        # Call generic_adapter_handler
        generic_adapter_handler(
            adapter_class=Mock(return_value=mock_adapter),
            renderer_class=mock_renderer,
            scheme='stats',
            resource='.',
            element=None,
            args=mock_args
        )

        # Verify code_only parameter was passed
        mock_adapter.get_structure.assert_called_once()
        call_kwargs = mock_adapter.get_structure.call_args[1]
        self.assertTrue(call_kwargs.get('code_only', False),
                       "code_only parameter should be True when --code-only flag is set")


class TestBasePathQuoteStripping(unittest.TestCase):
    """Tests for --base-path quote stripping (Windows cmd.exe compat)."""

    def test_strip_path_quotes_single_quotes(self):
        """Single quotes around path are stripped."""
        from reveal.cli.parser import _strip_path_quotes
        assert _strip_path_quotes("'C:/Users/markf/.claude/projects'") == 'C:/Users/markf/.claude/projects'

    def test_strip_path_quotes_double_quotes(self):
        """Double quotes around path are stripped."""
        from reveal.cli.parser import _strip_path_quotes
        assert _strip_path_quotes('"C:/Users/markf/.claude/projects"') == 'C:/Users/markf/.claude/projects'

    def test_strip_path_quotes_unquoted_path_unchanged(self):
        """Unquoted paths pass through unchanged."""
        from reveal.cli.parser import _strip_path_quotes
        assert _strip_path_quotes('/home/user/.claude/projects') == '/home/user/.claude/projects'  # noqa: win-path (argv string, never a Path)

    def test_base_path_arg_strips_quotes_via_parser(self):
        """Parser strips surrounding quotes from --base-path value."""
        from reveal.cli.parser import create_argument_parser
        parser = create_argument_parser('0.0.0')
        args = parser.parse_args(['claude://', '--base-path', "'C:/Users/markf/.claude/projects'"])
        assert args.base_path == 'C:/Users/markf/.claude/projects'

    def test_base_path_arg_unquoted_via_parser(self):
        """Parser leaves unquoted --base-path value unchanged."""
        from reveal.cli.parser import create_argument_parser
        parser = create_argument_parser('0.0.0')
        args = parser.parse_args(['claude://', '--base-path', '/home/user/.claude/projects'])
        assert args.base_path == '/home/user/.claude/projects'  # noqa: win-path (argv string, never a Path)


class TestRoutingEdgeCases(unittest.TestCase):
    """Test edge cases and error handling."""

    def test_none_resource(self):
        """Verify None resource is handled gracefully."""
        # This tests a potential edge case in routing

    def test_special_characters_in_resource(self):
        """Verify special characters in resource don't break routing."""
        # Test with: spaces, unicode, special chars

    def test_very_long_resource(self):
        """Verify very long resource strings don't cause issues."""
        # Test with 10KB+ resource string


class TestAdapterErrorEnvelope(unittest.TestCase):
    """BACK-1209: an adapter that raises still gives --format json a valid envelope on
    stdout, not 0 bytes. BACK-1553: in text the error is printed once, on stderr, as for
    an error an adapter returns; stdout stays empty.
    """

    def test_construction_error_emits_json_envelope(self):
        """generic_adapter_handler: adapter __init__ raising must not leave
        stdout empty -- covers diff://'s 'Error initializing ... adapter' path.
        """
        class BrokenAdapter:
            def __init__(self, *args, **kwargs):
                raise ValueError("left:right format required")

        mock_args = Namespace(format='json', check=False)
        buf = io.StringIO()
        with redirect_stdout(buf):
            with self.assertRaises(SystemExit):
                generic_adapter_handler(
                    BrokenAdapter, MockRenderer, 'diff', 'src', None, mock_args
                )

        stdout = buf.getvalue()
        self.assertTrue(stdout.strip(), "stdout must not be empty on adapter construction error")
        envelope = json.loads(stdout)
        self.assertEqual(envelope['type'], 'diff')
        self.assertIn('left:right format required', envelope['meta']['errors'][0]['message'])

    def test_get_structure_error_emits_json_envelope(self):
        """_render_structure: get_structure() raising must not leave stdout
        empty -- covers testability://'s 'no tests found' / git://'s 'Not a
        git repository' paths.
        """
        class RaisingAdapter:
            def get_structure(self, **kwargs):
                raise ValueError("no tests found for src")

        mock_args = Namespace(format='json')
        buf = io.StringIO()
        with redirect_stdout(buf):
            with self.assertRaises(SystemExit):
                _render_structure(RaisingAdapter(), MockRenderer, mock_args, scheme='testability', resource='src')

        stdout = buf.getvalue()
        self.assertTrue(stdout.strip(), "stdout must not be empty on get_structure() error")
        envelope = json.loads(stdout)
        self.assertEqual(envelope['type'], 'testability')
        self.assertEqual(envelope['meta']['errors'][0]['message'], 'no tests found for src')

    def test_get_structure_error_prints_once_on_stderr(self):
        """--format text prints the error once, on stderr. BACK-1209 also printed a copy on
        stdout, so the same error read twice (BACK-1553)."""
        class RaisingAdapter:
            def get_structure(self, **kwargs):
                raise ValueError("Not a git repository: .")

        mock_args = Namespace(format='text')
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            with self.assertRaises(SystemExit) as exc:
                _render_structure(RaisingAdapter(), MockRenderer, mock_args, scheme='git', resource='src')

        self.assertEqual(exc.exception.code, 1)
        self.assertEqual(out.getvalue(), '')
        self.assertEqual(err.getvalue(), 'Error (git://): Not a git repository: .\n')


class TestNotApplicableEnvelope(unittest.TestCase):
    """BACK-1210: an adapter query that genuinely does not apply to the
    target (no tests, not a git repo) must be distinguishable from a
    genuine adapter failure -- exit 0 with meta.applicable=False, not the
    same exit 1 + empty-ish output a real crash produces."""

    def test_not_applicable_exits_zero_not_one(self):
        from reveal.errors import NotApplicableError

        class RaisingAdapter:
            def get_structure(self, **kwargs):
                raise NotApplicableError("no tests found for src")

        mock_args = Namespace(format='json')
        buf = io.StringIO()
        with redirect_stdout(buf):
            # Must NOT raise SystemExit -- distinguishes it from a real failure.
            _render_structure(RaisingAdapter(), MockRenderer, mock_args, scheme='testability', resource='src')

        envelope = json.loads(buf.getvalue())
        self.assertEqual(envelope['applicable'], False)
        self.assertEqual(envelope['reason'], 'no tests found for src')
        self.assertEqual(envelope['meta']['warnings'][0]['code'], 'not_applicable')

    def test_not_applicable_json_envelope_not_empty(self):
        from reveal.errors import NotApplicableError

        class RaisingAdapter:
            def get_structure(self, **kwargs):
                raise NotApplicableError("Not a git repository: .")

        mock_args = Namespace(format='json')
        buf = io.StringIO()
        with redirect_stdout(buf):
            _render_structure(RaisingAdapter(), MockRenderer, mock_args, scheme='git', resource='.')

        stdout = buf.getvalue()
        self.assertTrue(stdout.strip(), "stdout must not be empty for a not-applicable result")
        envelope = json.loads(stdout)
        self.assertEqual(envelope['type'], 'git')

    def test_not_applicable_text_line_not_empty(self):
        from reveal.errors import NotApplicableError

        class RaisingAdapter:
            def get_structure(self, **kwargs):
                raise NotApplicableError("no tests found for src")

        mock_args = Namespace(format='text')
        buf = io.StringIO()
        with redirect_stdout(buf):
            _render_structure(RaisingAdapter(), MockRenderer, mock_args, scheme='testability', resource='src')

        stdout = buf.getvalue()
        self.assertTrue(stdout.strip())
        self.assertIn('not applicable', stdout)
        self.assertIn('no tests found', stdout)

    def test_generic_error_still_exits_one_unaffected(self):
        """Sanity check: a real (non-NotApplicableError) exception must
        keep exiting 1 -- this fix is additive, not a behavior change for
        genuine failures."""
        class RaisingAdapter:
            def get_structure(self, **kwargs):
                raise ValueError("something genuinely broke")

        mock_args = Namespace(format='json')
        buf = io.StringIO()
        with redirect_stdout(buf):
            with self.assertRaises(SystemExit) as ctx:
                _render_structure(RaisingAdapter(), MockRenderer, mock_args, scheme='stats', resource='src')
        self.assertEqual(ctx.exception.code, 1)

    def test_not_applicable_in_post_process_also_exits_zero(self):
        from reveal.errors import NotApplicableError

        class OkAdapter:
            def get_structure(self, **kwargs):
                return {'type': 'x'}

            def post_process(self, result, args):
                raise NotApplicableError("nothing to post-process")

        mock_args = Namespace(format='json')
        buf = io.StringIO()
        with redirect_stdout(buf):
            _render_structure(OkAdapter(), MockRenderer, mock_args, scheme='testability', resource='src')

        envelope = json.loads(buf.getvalue())
        self.assertEqual(envelope['applicable'], False)


class TestAlsoJson(unittest.TestCase):
    """BACK-1184: --also-json writes the already-computed result to a file
    alongside whatever --format is rendering to stdout, for all three
    URI-adapter render paths (structure/element/check)."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.out_path = os.path.join(self.tmpdir, 'also.json')

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_render_structure_writes_also_json(self):
        class OkAdapter:
            def get_structure(self, **kwargs):
                return {'type': 'x', 'value': 1}

        args = Namespace(format='text', also_json=self.out_path)
        buf = io.StringIO()
        with redirect_stdout(buf):
            _render_structure(OkAdapter(), MockRenderer, args, scheme='stats', resource='src')

        with open(self.out_path) as f:
            self.assertEqual(json.load(f), {'type': 'x', 'value': 1})

    def test_render_element_writes_also_json(self):
        class OkAdapter:
            def get_element(self, name, **kwargs):
                return {'type': 'element', 'name': name}

        args = Namespace(format='text', also_json=self.out_path)
        buf = io.StringIO()
        with redirect_stdout(buf):
            _render_element(OkAdapter(), MockRenderer, 'foo', 'foo', args)

        # The router wraps the adapter's fields in the envelope (BACK-1591).
        with open(self.out_path) as f:
            written = json.load(f)
        self.assertEqual(written['type'], 'element')
        self.assertEqual(written['name'], 'foo')
        self.assertIn('contract_version', written)

    def test_handle_check_mode_writes_also_json(self):
        class OkAdapter:
            def check(self, **kwargs):
                return {'type': 'check', 'exit_code': 0}

        args = Namespace(format='text', also_json=self.out_path, verbose=False)
        buf = io.StringIO()
        with redirect_stdout(buf):
            with self.assertRaises(SystemExit):
                _handle_check_mode(OkAdapter(), MockRenderer, args)

        with open(self.out_path) as f:
            self.assertEqual(json.load(f), {'type': 'check', 'exit_code': 0})

    def test_no_file_written_when_also_json_unset(self):
        class OkAdapter:
            def get_structure(self, **kwargs):
                return {'type': 'x'}

        args = Namespace(format='text', also_json=None)
        buf = io.StringIO()
        with redirect_stdout(buf):
            _render_structure(OkAdapter(), MockRenderer, args, scheme='stats', resource='src')

        self.assertFalse(os.path.exists(self.out_path))

    def test_json_mirror_written_when_format_already_json(self):
        class OkAdapter:
            def get_structure(self, **kwargs):
                return {'type': 'x'}

        class JsonRenderer(MockRenderer):
            @staticmethod
            def render_structure(result, format='json'):
                from reveal.utils.json_utils import print_json_result
                print_json_result(result)

        args = Namespace(format='json', also_json=self.out_path)
        buf = io.StringIO()
        with redirect_stdout(buf):
            _render_structure(OkAdapter(), JsonRenderer, args, scheme='stats', resource='src')

        with open(self.out_path, encoding='utf-8') as artifact:
            self.assertEqual(json.load(artifact), json.loads(buf.getvalue()))


def test_a_check_only_flag_selects_check_mode():
    """BACK-1593: `ssl://host --expiring-within 30` (the form the docs teach) rendered
    the plain certificate view and noted the flag had no effect; --expiring-within
    only means something to check(), so the adapter lists it in CHECK_IMPLIED_BY."""
    from argparse import Namespace
    from reveal.adapters.ssl.adapter import SSLAdapter
    from reveal.cli.routing.uri import _check_mode

    class NoCheck:
        CHECK_IMPLIED_BY = ('expiring_within',)

    assert _check_mode(SSLAdapter, Namespace(check=False, expiring_within=30))
    assert _check_mode(SSLAdapter, Namespace(check=True, expiring_within=None))
    assert not _check_mode(SSLAdapter, Namespace(check=False, expiring_within=None))
    assert not _check_mode(NoCheck, Namespace(check=True, expiring_within=30))


def test_a_check_only_query_param_selects_check_mode():
    """BACK-2288: `ssl://host?expiring-within=30` is the URI spelling of --expiring-within,
    so it implies the check exactly as the flag does; an unrelated param does not."""
    from argparse import Namespace
    from reveal.adapters.ssl.adapter import SSLAdapter
    from reveal.cli.routing.uri import _check_mode

    args = Namespace(check=False, expiring_within=None)
    assert _check_mode(SSLAdapter('example.com', 'expiring-within=30'), args)
    assert not _check_mode(SSLAdapter('example.com', 'summary'), args)
    assert not _check_mode(SSLAdapter('example.com'), args)


def test_expiring_within_param_runs_the_check_end_to_end(tmp_path):
    """BACK-2288: through the real CLI, the param form of an expired cert fails (exit 2) like the flag."""
    import datetime as dt
    import subprocess
    import sys
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'expired.example')])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now - dt.timedelta(days=60))
            .not_valid_after(now - dt.timedelta(days=10)).sign(key, hashes.SHA256()))
    pem = tmp_path / 'expired.pem'
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))

    def run(uri, *flags):
        return subprocess.run([sys.executable, '-m', 'reveal', uri, *flags], capture_output=True,
                              text=True, encoding='utf-8').returncode

    uri = f"ssl://file://{pem.as_posix()}"
    assert run(uri) == 0                                      # the plain view is not a check
    assert run(uri + '?expiring-within=400') == 2             # the param runs the check
    assert run(uri, '--expiring-within', '400') == 2          # as the flag does


if __name__ == '__main__':
    unittest.main()


@pytest.mark.parametrize('flags', [('--limit=2',), ('--limit', '2')])
def test_declared_ast_limit_spellings_answer_a_valid_resource(tmp_path, flags):
    """A valid resource answers both limit spellings; missing src was exit 2, not a flag bug."""
    import json
    from conftest import _run_reveal_direct
    (tmp_path / 'app.py').write_text('def a(): pass\ndef b(): pass\ndef c(): pass\n', encoding='utf-8')
    result = _run_reveal_direct('ast', str(tmp_path), *flags, '--format', 'json')
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)
    assert len(answer['results']) == 2
    assert {row['name'] for row in answer['results']} <= {'a', 'b', 'c'}
    assert any(w['type'] == 'truncated' for w in answer['meta']['warnings'])
