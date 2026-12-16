"""Required declared parameters are authored validation, not init crashes (V019).

The adapter that declared a required parameter (trace's ``from``) was removed at the cut (BACK-2939); the rule's
handling is kept on a local adapter that declares one the same way.
"""
from pathlib import Path
from dataclasses import replace

import pytest

from reveal.rules.validation.V019 import V019
from reveal.utils.query_parser import ParamSpec


class RequiredFrom:
    """Declares a required ``from`` and refuses to construct without it, as a declared required noun does."""
    PARAM_SPECS = (ParamSpec('from', 'string', 'The entry point', None, str, required=True),)

    def __init__(self, resource):
        raise ValueError('from is required')


def _source(tmp_path):
    source = tmp_path / 'adapter.py'
    source.write_text('class Broken:\n    def __init__(self, resource):\n        pass\n', encoding='utf-8')
    return source


def test_declared_missing_selector_is_expected_resource_validation(tmp_path):
    assert V019()._test_resource_init('required', RequiredFrom, _source(tmp_path)) is None


def test_other_value_error_in_required_adapter_remains_a_finding(tmp_path):
    class Broken(RequiredFrom):
        def __init__(self, resource):
            raise ValueError('unexpected internal value')

    found = V019()._test_resource_init('broken', Broken, _source(tmp_path))
    assert found is not None
    assert 'unexpected ValueError' in found.message


def test_undeclared_missing_selector_message_remains_a_finding(tmp_path):
    class Undeclared:
        def __init__(self, resource):
            raise ValueError('from is required')

    assert V019()._test_resource_init('undeclared', Undeclared, _source(tmp_path)) is not None


@pytest.mark.parametrize('message', [
    'prefix from is required', 'from is required suffix',
    'other is required', 'From is required',
])
def test_declared_required_message_must_match_exactly(tmp_path, message):
    class Broken(RequiredFrom):
        def __init__(self, resource):
            raise ValueError(message)

    assert V019()._test_resource_init('broken', Broken, _source(tmp_path)) is not None


def test_optional_parameter_message_remains_a_finding(tmp_path):
    class Broken:
        PARAM_SPECS = (replace(RequiredFrom.PARAM_SPECS[0], required=False),)

        def __init__(self, resource):
            raise ValueError('from is required')

    assert V019()._test_resource_init('broken', Broken, _source(tmp_path)) is not None
