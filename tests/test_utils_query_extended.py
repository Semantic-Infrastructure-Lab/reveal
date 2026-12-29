"""Extended test coverage for reveal.utils.query module.

This test file targets uncovered code paths to increase coverage from 77% to 85%+.
Focus areas:
- Edge cases in value coercion
- Exception handling in comparison operators
- Invalid input handling in result control parsing
- Mixed-type sorting scenarios
- Budget limit enforcement with truncation
"""

import datetime

import pytest
from reveal.utils.query import (
    coerce_value,
    parse_query_filters,
    QueryFilter,
    compare_values,
    parse_result_control,
    apply_result_control,
    apply_budget_limits,
    _apply_sorting,
    _truncate_string_values,
    _truncate_dict_strings,
)
from reveal.utils.query_eval import read_number

# BACK-1149: component-layer test -- single module in isolation, no subprocess/CLI/MCP/network
pytestmark = pytest.mark.component


class TestCoerceValueEdgeCases:
    """Test edge cases in coerce_value function."""

    def test_non_string_input_returns_as_is(self):
        """Non-string values should be returned unchanged."""
        assert coerce_value(42) == 42
        assert coerce_value(3.14) == 3.14
        assert coerce_value(True) is True
        assert coerce_value(None) is None
        assert coerce_value([1, 2, 3]) == [1, 2, 3]


class TestQueryFilterNormalization:
    """Test QueryFilter operator normalization."""

    def test_double_equals_normalized_to_single(self):
        """== operator should be normalized to = in __post_init__."""
        filter = QueryFilter('field', '==', 'value')
        assert filter.op == '='


class TestParseQueryFiltersEdgeCases:
    """Test edge cases in parse_query_filters."""

    def test_empty_parts_skipped(self):
        """Empty filter parts should be skipped."""
        # Multiple ampersands create empty parts
        filters = parse_query_filters('field=value&&other=test')
        assert len(filters) == 2
        assert filters[0].field == 'field'
        assert filters[1].field == 'other'


class TestComparisonEdgeCases:
    """The value comparison outside the operator table's ordinary cells (test_where_operator_table_back3250)."""

    def test_range_operator_without_a_range_matches_nothing(self):
        assert compare_values('value', '..', 'notarange') is False

    def test_wildcard_alone_matches_any_text(self):
        assert compare_values('test', '*', '*') is True

    def test_equality_reads_a_range(self):
        assert compare_values(5, '=', '1..10') is True

    def test_numeric_operator_orders_a_date_as_iso_text(self):
        """A YAML date orders against ISO date text; no other text orders."""
        day = datetime.date(2026, 2, 1)
        assert compare_values(day, '>', '2026-01-01') is True
        assert compare_values(day, '<', '2026-01-01') is False
        assert compare_values(day, '>=', '2026-02-01') is True
        assert compare_values(day, '<=', '2026-02-01') is True

    def test_numeric_operator_does_not_order_text(self):
        """Text that is not a number orders neither way."""
        assert compare_values('apple', '>', 'banana') is False
        assert compare_values('apple', '<', 'banana') is False

    def test_an_unknown_operator_matches_nothing(self):
        assert compare_values('value', 'invalid_op', 'target') is False


class TestNoneComparison:
    """Test None value comparison special cases."""

    def test_none_equals_null_string(self):
        """None should equal 'null' string with = operator."""
        result = compare_values(None, '=', 'null')
        assert result is True

    def test_none_equals_null_case_insensitive(self):
        """None should equal 'NULL' or 'Null' (case insensitive)."""
        result = compare_values(None, '=', 'NULL')
        assert result is True

        result = compare_values(None, '=', 'Null')
        assert result is True


class TestResultControlInvalidInput:
    """Test result control parsing with invalid input."""

    def test_empty_parts_skipped(self):
        """Empty parts should be skipped in result control parsing."""
        query, control = parse_result_control('field=value&&limit=5')
        assert 'field=value' in query
        assert control.limit == 5

    def test_invalid_limit_value(self):
        """Invalid limit value must be rejected."""
        with pytest.raises(ValueError, match='limit must be'):
            parse_result_control('sort=name&limit=invalid')

    def test_invalid_offset_value(self):
        """Invalid offset value must be rejected."""
        with pytest.raises(ValueError, match='offset must be'):
            parse_result_control('sort=name&offset=notanumber')


class TestSortingMixedTypes:
    """Test sorting with mixed types and fallback behavior."""

    def test_read_number_with_none(self):
        """read_number should return None for None input."""
        assert read_number(None) is None

    def test_read_number_with_numbers(self):
        """read_number should return numbers unchanged."""
        assert read_number(42) == 42
        assert read_number(3.14) == 3.14

    def test_read_number_with_string_number(self):
        """read_number should convert numeric strings."""
        assert read_number('42') == 42.0
        assert read_number('3.14') == 3.14

    def test_read_number_with_non_numeric_string(self):
        """read_number should return None for non-numeric strings."""
        assert read_number('not a number') is None

    def test_sorting_with_mixed_types(self):
        """Sorting should handle mixed numeric and string types."""
        items = [
            {'value': 'text'},
            {'value': 10},
            {'value': 'another'},
            {'value': 5},
        ]
        result = _apply_sorting(items, 'value', False)
        assert [item['value'] for item in result] == [5, 10, 'another', 'text']

    def test_sorting_with_none_values(self):
        """Sorting should handle None values (sorted to end)."""
        items = [
            {'value': 5},
            {'value': None},
            {'value': 10},
        ]
        result = _apply_sorting(items, 'value', False)
        assert result[-1]['value'] is None  # None sorted to end

    def test_sorting_puts_a_value_with_no_order_last(self):
        """Numbers, then text, then what has no order (BACK-3445)."""
        items = [
            {'value': {'nested': 'dict'}},
            {'value': 'string'},
            {'value': 42},
        ]
        result = _apply_sorting(items, 'value', False)
        assert [item['value'] for item in result] == [42, 'string', {'nested': 'dict'}]


class TestBudgetLimits:
    """Test budget limit enforcement."""

    def test_max_items_truncation(self):
        """max_items should truncate results."""
        items = [{'id': i} for i in range(10)]
        result = apply_budget_limits(items, max_items=5)

        assert result['meta']['truncated'] is True
        assert result['meta']['reason'] == 'max_items_exceeded'
        assert len(result['items']) == 5
        assert result['meta']['total_available'] == 10
        assert result['meta']['returned'] == 5

    def test_max_items_within_limit(self):
        """max_items should not truncate if within limit."""
        items = [{'id': i} for i in range(3)]
        result = apply_budget_limits(items, max_items=5)

        assert result['meta']['truncated'] is False
        assert result['meta']['reason'] is None
        assert len(result['items']) == 3

    def test_truncate_strings(self):
        """truncate_strings should truncate long string values."""
        items = [
            {'name': 'short'},
            {'name': 'this is a very long string that should be truncated'},
        ]
        result = apply_budget_limits(items, truncate_strings=20)

        assert len(result['items'][0]['name']) <= 23  # 20 + '...'
        assert len(result['items'][1]['name']) == 23  # 20 + '...'
        assert result['items'][1]['name'].endswith('...')

    def test_next_cursor_in_metadata(self):
        """Truncated results should include next_cursor."""
        items = [{'id': i} for i in range(10)]
        result = apply_budget_limits(items, max_items=5)

        assert 'next_cursor' in result['meta']
        assert result['meta']['next_cursor'] == 'offset=5'

    def test_no_truncation_no_cursor(self):
        """Non-truncated results should not include next_cursor."""
        items = [{'id': i} for i in range(3)]
        result = apply_budget_limits(items, max_items=5)

        assert 'next_cursor' not in result['meta']


class TestStringTruncation:
    """Test string truncation utilities."""

    def test_truncate_string_values_basic(self):
        """_truncate_string_values should truncate long strings."""
        items = [
            {'text': 'short'},
            {'text': 'this is a very long string'},
        ]
        result = _truncate_string_values(items, 10)

        assert result[0]['text'] == 'short'
        assert result[1]['text'] == 'this is a ...'

    def test_truncate_string_values_nested_dict(self):
        """_truncate_string_values should handle nested dicts."""
        items = [
            {'data': {'nested': 'very long nested string that needs truncation'}},
        ]
        result = _truncate_string_values(items, 10)

        assert result[0]['data']['nested'] == 'very long ...'

    def test_truncate_string_values_list(self):
        """_truncate_string_values should handle lists."""
        items = [
            {'tags': ['short', 'this is a very long tag']},
        ]
        result = _truncate_string_values(items, 10)

        assert result[0]['tags'][0] == 'short'
        assert result[0]['tags'][1] == 'this is a ...'

    def test_truncate_string_values_list_of_dicts(self):
        """_truncate_string_values should handle lists of dicts."""
        items = [
            {'entries': [{'text': 'very long text in list'}]},
        ]
        result = _truncate_string_values(items, 10)

        assert result[0]['entries'][0]['text'] == 'very long ...'

    def test_truncate_dict_strings_basic(self):
        """_truncate_dict_strings should truncate strings in dict."""
        d = {'text': 'very long string here'}
        result = _truncate_dict_strings(d, 10)

        assert result['text'] == 'very long ...'

    def test_truncate_dict_strings_nested(self):
        """_truncate_dict_strings should handle nested dicts recursively."""
        d = {
            'level1': {
                'level2': {
                    'text': 'deeply nested long string'
                }
            }
        }
        result = _truncate_dict_strings(d, 10)

        assert result['level1']['level2']['text'] == 'deeply nes...'

    def test_truncate_dict_strings_list(self):
        """_truncate_dict_strings should handle lists in dicts."""
        d = {'items': ['short', 'very long string in list']}
        result = _truncate_dict_strings(d, 10)

        assert result['items'][0] == 'short'
        assert result['items'][1] == 'very long ...'

    def test_truncate_dict_strings_list_of_dicts(self):
        """_truncate_dict_strings should handle lists of dicts recursively."""
        d = {'entries': [{'text': 'long text here'}]}
        result = _truncate_dict_strings(d, 10)

        assert result['entries'][0]['text'] == 'long text ...'
