"""Tests for reveal/utils/results.py - Output Contract result builders.

Tests ResultBuilder class and convenience functions for creating standardized
result dictionaries compliant with Output Contract v1.0 and v1.1 specifications.
"""

import re
import pytest
from pathlib import Path
from reveal.reveal_types import CONTRACT_VERSION
from reveal.utils.results import (
    ResultBuilder,
    create_result,
    create_error_result,
    create_meta,
    echo_source,
)

# BACK-1149: guards an internal invariant/output-contract (registry, schema, or cross-module consistency)
pytestmark = pytest.mark.contract

# Source files intentionally exempt from the "no raw current-version literal"
# check below: reveal/utils/results.py's own module docstring shows
# `contract_version='1.1'` as illustrative Usage-example text, not a real
# call site, so it isn't wired to the constant.
_LITERAL_CONTRACT_VERSION_EXEMPT = {'reveal/utils/results.py'}


class TestResultBuilderCreate:
    """Test ResultBuilder.create() for standard results."""

    def test_minimal_result(self, tmp_path):
        """No version named is the current contract, with both diagnostic lists (BACK-3493)."""
        test_file = tmp_path / "test.py"
        test_file.write_text("# test")

        result = ResultBuilder.create(
            result_type='ast_query',
            source=test_file
        )

        assert result['contract_version'] == CONTRACT_VERSION
        assert result['type'] == 'ast_query'
        assert result['source'] == test_file.as_posix()  # '/' on every OS (BACK-2310)
        assert result['source_type'] == 'file'
        assert result['meta'] == {'warnings': [], 'errors': []}
        assert 'data' not in result
        assert 'meta' not in ResultBuilder.create('ast_query', test_file, contract_version='1.0')

    def test_result_with_data(self, tmp_path):
        """Create a result with adapter-specific data."""
        test_dir = tmp_path / "src"
        test_dir.mkdir()

        result = ResultBuilder.create(
            result_type='metrics_summary',
            source=test_dir,
            data={
                'summary': {'total_files': 10, 'total_lines': 500},
                'files': ['file1.py', 'file2.py']
            }
        )

        assert result['contract_version'] == CONTRACT_VERSION
        assert result['type'] == 'metrics_summary'
        assert result['source'] == test_dir.as_posix()
        assert result['source_type'] == 'directory'
        assert result['summary'] == {'total_files': 10, 'total_lines': 500}
        assert result['files'] == ['file1.py', 'file2.py']

    def test_v11_result_with_meta(self, tmp_path):
        """Create v1.1 result with parse metadata."""
        test_file = tmp_path / "module.py"
        test_file.write_text("def foo(): pass")

        result = ResultBuilder.create(
            result_type='ast_query',
            source=test_file,
            data={'functions': ['foo']},
            contract_version='1.1',
            parse_mode='tree_sitter_full',
            confidence=0.98
        )

        assert result['contract_version'] == '1.1'
        assert result['type'] == 'ast_query'
        assert result['functions'] == ['foo']
        assert 'meta' in result
        assert result['meta']['parse_mode'] == 'tree_sitter_full'
        assert result['meta']['confidence'] == 0.98
        assert result['meta']['warnings'] == []
        assert result['meta']['errors'] == []

    def test_v11_result_with_warnings_errors(self, tmp_path):
        """Create v1.1 result with warnings and errors in meta."""
        test_file = tmp_path / "broken.py"
        test_file.write_text("invalid syntax here")

        warnings = [
            {'type': 'parse_warning', 'code': 'W001', 'message': 'Deprecated syntax', 'line': 10}
        ]
        errors = [
            {'code': 'E002', 'message': 'Parse failed', 'fallback': 'regex'}
        ]

        result = ResultBuilder.create(
            result_type='ast_query',
            source=test_file,
            contract_version='1.1',
            parse_mode='fallback',
            confidence=0.65,
            warnings=warnings,
            errors=errors
        )

        assert result['meta']['warnings'] == warnings
        assert result['meta']['errors'] == errors
        assert result['meta']['parse_mode'] == 'fallback'
        assert result['meta']['confidence'] == 0.65

    def test_string_source_path(self, tmp_path):
        """Accept string source paths."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("content")

        result = ResultBuilder.create(
            result_type='content',
            source=str(test_file)
        )

        assert result['source'] == str(test_file)
        assert result['source_type'] == 'file'

    def test_extra_fields(self, tmp_path):
        """Support extra custom fields in result."""
        test_file = tmp_path / "test.py"
        test_file.write_text("# test")

        result = ResultBuilder.create(
            result_type='custom',
            source=test_file,
            custom_field='custom_value',
            another_field=42
        )

        assert result['custom_field'] == 'custom_value'
        assert result['another_field'] == 42

    def test_scope_is_a_reserved_contract_field(self):
        """Scope is provided explicitly; data cannot overwrite the envelope."""
        scope = {'languages': ['python']}
        assert ResultBuilder.create('probe', 'probe', scope=scope)['scope'] == scope
        with pytest.raises(ValueError, match='contract fields'):
            ResultBuilder.create('probe', 'probe', data={'scope': scope})


    def test_v11_empty_diagnostics_if_no_metadata(self, tmp_path):
        """Every current envelope has explicit diagnostic arrays (BACK-2601)."""
        test_file = tmp_path / "test.py"
        test_file.write_text("# test")

        result = ResultBuilder.create(
            result_type='query',
            source=test_file,
            contract_version='1.1'
        )

        assert result['contract_version'] == '1.1'
        assert result['meta'] == {'warnings': [], 'errors': []}

    def test_empty_data_dict(self, tmp_path):
        """Handle empty data dictionary."""
        test_file = tmp_path / "test.py"
        test_file.write_text("# test")

        result = ResultBuilder.create(
            result_type='query',
            source=test_file,
            data={}
        )

        # Empty dict should not add any fields
        assert 'data' not in result
        assert set(result) == {'contract_version', 'type', 'source', 'source_type', 'meta'}

    def test_none_data_dict(self, tmp_path):
        """Handle None data (default parameter)."""
        test_file = tmp_path / "test.py"
        test_file.write_text("# test")

        result = ResultBuilder.create(
            result_type='query',
            source=test_file,
            data=None
        )

        assert 'data' not in result


class TestResultBuilderCreateError:
    """Test ResultBuilder.create_error() for error results."""

    def test_basic_error_result(self, tmp_path):
        """Create basic error result."""
        missing = tmp_path / "missing.py"

        result = ResultBuilder.create_error(
            result_type='ast_query',
            source=missing,
            error='File not found'
        )

        assert result['contract_version'] == CONTRACT_VERSION
        assert result['type'] == 'ast_query'
        assert result['source'] == missing.as_posix()
        assert result['source_type'] == 'file'
        assert result['error'] == 'File not found'
        assert result['meta'] == {'warnings': [], 'errors': []}

    def test_error_with_string_source(self):
        """Create error with string source path."""
        result = ResultBuilder.create_error(
            result_type='stats',
            source='/missing/directory',
            error='Directory not accessible'
        )

        assert result['source'] == '/missing/directory'
        assert result['error'] == 'Directory not accessible'

    def test_error_with_v11_contract(self, tmp_path):
        """Create v1.1 error result."""
        test_file = tmp_path / "broken.py"
        test_file.write_text("invalid")

        result = ResultBuilder.create_error(
            result_type='parse',
            source=test_file,
            error='Syntax error on line 5',
            contract_version='1.1'
        )

        assert result['contract_version'] == '1.1'
        assert result['error'] == 'Syntax error on line 5'

    def test_error_with_extra_fields(self, tmp_path):
        """Include extra fields in error result."""
        test_file = tmp_path / "test.py"
        test_file.write_text("# test")

        result = ResultBuilder.create_error(
            result_type='query',
            source=test_file,
            error='Query failed',
            error_code='E001',
            stack_trace='...'
        )

        assert result['error'] == 'Query failed'
        assert result['error_code'] == 'E001'
        assert result['stack_trace'] == '...'


class TestResultBuilderCreateMeta:
    """Test ResultBuilder._create_meta() for v1.1 metadata."""

    def test_empty_meta(self):
        """Create meta dict with empty warnings/errors when no params provided."""
        meta = ResultBuilder._create_meta()

        # Always includes warnings/errors arrays (even if empty)
        assert meta == {'warnings': [], 'errors': []}

    def test_parse_mode_only(self):
        """Include only parse_mode."""
        meta = ResultBuilder._create_meta(parse_mode='tree_sitter_full')

        assert meta['parse_mode'] == 'tree_sitter_full'
        assert meta['warnings'] == []
        assert meta['errors'] == []

    def test_confidence_only(self):
        """Include only confidence score."""
        meta = ResultBuilder._create_meta(confidence=0.85)

        assert meta['confidence'] == 0.85
        assert meta['warnings'] == []
        assert meta['errors'] == []

    def test_confidence_clamping_upper(self):
        """Clamp confidence to max 1.0."""
        meta = ResultBuilder._create_meta(confidence=1.5)

        assert meta['confidence'] == 1.0

    def test_confidence_clamping_lower(self):
        """Clamp confidence to min 0.0."""
        meta = ResultBuilder._create_meta(confidence=-0.3)

        assert meta['confidence'] == 0.0

    def test_warnings_list(self):
        """Include warnings list."""
        warnings = [
            {'type': 'parse_warning', 'code': 'W001', 'message': 'Deprecated'},
            {'type': 'parse_warning', 'code': 'W002', 'message': 'Unused import'}
        ]
        meta = ResultBuilder._create_meta(warnings=warnings)

        assert meta['warnings'] == warnings
        assert meta['errors'] == []

    def test_errors_list(self):
        """Include errors list."""
        errors = [
            {'code': 'E001', 'message': 'Parse failure', 'fallback': 'regex'}
        ]
        meta = ResultBuilder._create_meta(errors=errors)

        assert meta['errors'] == errors
        assert meta['warnings'] == []

    def test_full_meta(self):
        """Create meta with all fields."""
        warnings = [{'type': 'parse_warning', 'code': 'W001', 'message': 'Warning'}]
        errors = [{'code': 'E001', 'message': 'Error'}]

        meta = ResultBuilder._create_meta(
            parse_mode='tree_sitter_partial',
            confidence=0.75,
            warnings=warnings,
            errors=errors
        )

        assert meta['parse_mode'] == 'tree_sitter_partial'
        assert meta['confidence'] == 0.75
        assert meta['warnings'] == warnings
        assert meta['errors'] == errors

    def test_empty_warnings_list(self):
        """Empty warnings list sets to empty array."""
        meta = ResultBuilder._create_meta(warnings=[])

        assert meta['warnings'] == []

    def test_empty_errors_list(self):
        """Empty errors list sets to empty array."""
        meta = ResultBuilder._create_meta(errors=[])

        assert meta['errors'] == []


class TestConvenienceFunctions:
    """Test convenience wrapper functions."""

    def test_create_result_wrapper(self, tmp_path):
        """Test create_result() convenience function."""
        test_file = tmp_path / "test.py"
        test_file.write_text("# test")

        result = create_result(
            result_type='query',
            source=test_file,
            data={'items': [1, 2, 3]}
        )

        assert result['type'] == 'query'
        assert result['items'] == [1, 2, 3]

    def test_create_result_with_kwargs(self, tmp_path):
        """Pass kwargs through create_result()."""
        test_file = tmp_path / "test.py"
        test_file.write_text("# test")

        result = create_result(
            result_type='query',
            source=test_file,
            contract_version='1.1',
            parse_mode='tree_sitter_full'
        )

        assert result['contract_version'] == '1.1'
        assert 'meta' in result

    def test_create_error_result_wrapper(self, tmp_path):
        """Test create_error_result() convenience function."""
        test_file = tmp_path / "missing.py"

        result = create_error_result(
            result_type='parse',
            source=test_file,
            error='File not found'
        )

        assert result['type'] == 'parse'
        assert result['error'] == 'File not found'

    def test_create_meta_wrapper(self):
        """Test create_meta() convenience function."""
        meta = create_meta(
            parse_mode='regex',
            confidence=0.8
        )

        assert meta['parse_mode'] == 'regex'
        assert meta['confidence'] == 0.8
        assert meta['warnings'] == []
        assert meta['errors'] == []


class TestEdgeCases:
    """Test edge cases and boundary conditions."""

    def test_nonexistent_path_source_type(self):
        """Handle nonexistent paths (defaults to file)."""
        result = ResultBuilder.create(
            result_type='test',
            source='/nonexistent/path/file.py'
        )

        # Nonexistent paths default to file type
        assert result['source_type'] == 'file'

    def test_data_cannot_overwrite_core_fields(self, tmp_path):
        """Data and extra_fields share the same envelope protection."""
        with pytest.raises(ValueError, match='data collides with contract fields'):
            ResultBuilder.create('query', tmp_path / 'test.py', data={'type': 'different_type'})

    def test_extra_fields_overwrite_data(self, tmp_path):
        """Extra fields can overwrite data fields."""
        test_file = tmp_path / "test.py"
        test_file.write_text("# test")

        result = ResultBuilder.create(
            result_type='query',
            source=test_file,
            data={'field': 'from_data'},
            field='from_extra'
        )

        # Extra fields applied after data
        assert result['field'] == 'from_extra'

    def test_extra_fields_contract_collision_raises(self, tmp_path):
        """extra_fields cannot overwrite contract fields — raises ValueError."""
        test_file = tmp_path / "test.py"
        test_file.write_text("# test")
        # Envelope fields other than 'type' have explicit named parameters;
        # 'type' cannot be injected through **extra_fields.
        for field in ('type',):
            with pytest.raises(ValueError, match="contract fields"):
                ResultBuilder.create(
                    result_type='query',
                    source=test_file,
                    **{field: 'collider'}
                )

    def test_source_type_named_param_overrides_autodetect(self, tmp_path):
        """The source_type named param overrides directory/file auto-detection."""
        test_file = tmp_path / "test.py"
        test_file.write_text("# test")
        # A real file, but an adapter declares it a synthetic type.
        result = ResultBuilder.create(
            result_type='git_timeline', source=test_file, source_type='repository'
        )
        assert result['source_type'] == 'repository'
        # Omitted → auto-detects from the path (file here).
        auto = ResultBuilder.create(result_type='x', source=test_file)
        assert auto['source_type'] == 'file'

    def test_create_error_extra_fields_contract_collision_raises(self, tmp_path):
        """create_error extra_fields cannot overwrite contract fields."""
        test_file = tmp_path / "test.py"
        test_file.write_text("# test")
        with pytest.raises(ValueError, match="contract fields"):
            ResultBuilder.create_error(
                result_type='query',
                source=test_file,
                error='oops',
                type='collider'
            )

    def test_error_preserves_composed_diagnostics(self):
        warning = {'type': 'partial', 'message': 'one sheet unreadable'}
        result = ResultBuilder.create_error(
            'xlsx_workbook', 'book.xlsx', 'workbook failed',
            contract_version='1.1', meta={'warnings': [warning]})
        assert result['error'] == 'workbook failed'
        assert result['meta'] == {'warnings': [warning], 'errors': []}
        with pytest.raises(ValueError):
            ResultBuilder.create_error('x', 'a', 'failed', meta={'warnings': 'bad'})

    def test_confidence_edge_values(self):
        """Test confidence boundary values."""
        # Exactly 0.0
        meta = ResultBuilder._create_meta(confidence=0.0)
        assert meta['confidence'] == 0.0

        # Exactly 1.0
        meta = ResultBuilder._create_meta(confidence=1.0)
        assert meta['confidence'] == 1.0

        # Very large
        meta = ResultBuilder._create_meta(confidence=999.9)
        assert meta['confidence'] == 1.0

        # Very negative
        meta = ResultBuilder._create_meta(confidence=-999.9)
        assert meta['confidence'] == 0.0


class TestContractVersionSingleSource:
    """BACK-910: contract_version must have exactly one source of truth.

    Regression guard against re-introducing the '1.1' string literal at
    individual call sites — that's the DRY violation the ticket fixed
    (12+ literal sites became a single reveal.reveal_types.CONTRACT_VERSION
    constant, referenced everywhere instead of duplicated).
    """

    def test_current_contract_version_is_1_1(self):
        assert CONTRACT_VERSION == '1.1'

    def test_no_raw_current_version_literal_outside_constant_definition(self):
        """No reveal/ source file should hardcode '1.1' as a contract_version value."""
        reveal_root = Path(__file__).parent.parent / 'reveal'
        pattern = re.compile(r"""contract_version['"]?\s*[:=]\s*['"]1\.1['"]""")
        offenders = []

        for path in reveal_root.rglob('*.py'):
            rel = path.relative_to(reveal_root.parent).as_posix()
            if rel in _LITERAL_CONTRACT_VERSION_EXEMPT:
                continue
            if path.name == 'reveal_types.py':
                continue  # the constant's own definition
            text = path.read_text(encoding='utf-8')
            if pattern.search(text):
                offenders.append(rel)

        assert not offenders, (
            f"Found raw '1.1' contract_version literal(s) instead of "
            f"reveal.reveal_types.CONTRACT_VERSION in: {offenders}"
        )


class TestEchoSource:
    """echo_source() (BACK-1366): source is reported as the user named the target."""

    def test_a_resolved_source_takes_the_spelling(self, tmp_path, monkeypatch):
        (tmp_path / "proj").mkdir()
        monkeypatch.chdir(tmp_path)
        result = {'source': str((tmp_path / "proj").resolve())}
        echo_source(result, "proj")
        assert result['source'] == "proj"

    def test_a_source_outside_the_target_is_not_rewritten(self, tmp_path, monkeypatch):
        """A non-path resource (claude://sessions) whose source is a data store elsewhere."""
        (tmp_path / "cwd").mkdir()
        monkeypatch.chdir(tmp_path / "cwd")
        store = str(tmp_path / "store")
        result = {'source': store}
        echo_source(result, "sessions")
        assert result['source'] == store

    def test_a_relative_source_or_no_spelling_is_left_alone(self):
        result = {'source': 'proj'}
        echo_source(result, None)
        echo_source(result, 'other')
        assert result['source'] == 'proj'
