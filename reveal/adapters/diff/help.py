"""Help and schema documentation for diff adapter."""

from typing import Dict, Any
from ..help_data import load_help_data
from ...utils.query_parser import ResourceSpec, exclude_param, param_schema
from reveal.reveal_types import CONTRACT_VERSION

# The declaration `reveal diff` and diff:// are both generated from (BACK-2214): the resource is the pair, a path or a
# URI per side, with an optional /ELEMENT after the right side; the one control is the walk's exclude.
PARAM_SPECS: tuple = (exclude_param(),)
RESOURCE_SPEC = ResourceSpec(name='pair', cli_default=None, uri_default='', required=True, walks=True,
                             filesystem=False, parts=('left', 'right'), joiner=':')

_SCHEMA_COMPARISON_TYPES = [
    'File to file comparison',
    'Directory comparison',
    'Git ref comparison',
    'Element-specific diff (functions, classes, etc.)'
]

_SCHEMA_OUTPUT_TYPES = [
    {
        'type': 'diff_comparison',
        'description': 'Comparison result showing differences between resources',
        'schema': {
            'type': 'object',
            'properties': {
                'contract_version': {'type': 'string'},
                'type': {'type': 'string', 'const': 'diff_comparison'},
                'source': {'type': 'string'},
                'source_type': {'type': 'string', 'const': 'runtime'},
                'left': {'type': 'object', 'properties': {'uri': {'type': 'string'}, 'type': {'type': 'string'}}},
                'right': {'type': 'object', 'properties': {'uri': {'type': 'string'}, 'type': {'type': 'string'}}},
                'summary': {
                    'type': 'object',
                    'properties': {
                        'added': {'type': 'integer'},
                        'removed': {'type': 'integer'},
                        'modified': {'type': 'integer'},
                        'unchanged': {'type': 'integer'}
                    }
                },
                'diff_lines': {'type': 'array'}
            }
        },
        'example': {
            'contract_version': CONTRACT_VERSION,
            'type': 'diff_comparison',
            'source': 'diff://app.py:backup/app.py',
            'source_type': 'runtime',
            'left': {'uri': 'app.py', 'type': 'file'},
            'right': {'uri': 'backup/app.py', 'type': 'file'},
            'summary': {'added': 5, 'removed': 3, 'modified': 2, 'unchanged': 100}
        }
    },
    {
        'type': 'diff_element',
        'description': 'One element compared across two resources; change is the verdict',
        'schema': {
            'type': 'object',
            'properties': {
                'contract_version': {'type': 'string'},
                'type': {'type': 'string', 'const': 'diff_element'},
                'source': {'type': 'string'},
                'source_type': {'type': 'string', 'const': 'runtime'},
                'name': {'type': 'string'},
                'change': {'type': 'string',
                           'enum': ['added', 'removed', 'modified', 'unchanged']},
                'changes': {'type': 'object'},
                'element': {'type': 'object'},
                'left': {'type': 'object'},
                'right': {'type': 'object'},
                'message': {'type': 'string'},
                'moved': {'type': 'object',
                          'description': 'unchanged only: old/new line and line_end of an element that only moved'}
            }
        },
        'example': {
            'contract_version': CONTRACT_VERSION,
            'type': 'diff_element',
            'source': 'diff://app.py:old.py/handle_request',
            'source_type': 'runtime',
            'name': 'handle_request',
            'change': 'modified',
            'changes': {'line_count': {'old': 12, 'new': 15}}
        }
    }
]

_SCHEMA_EXAMPLE_QUERIES = [
    {'uri': 'diff://app.py:backup/app.py', 'description': 'Compare two files', 'output_type': 'diff_comparison'},
    {
        'uri': 'diff://app.py:git://app.py@HEAD~1',
        'description': 'Compare current file to git version (1 commit ago)',
        'output_type': 'diff_comparison',
        'note': 'Git URIs use path@ref format, not ref:path'
    },
    {'uri': 'diff://git://app.py@main:git://app.py@develop', 'description': 'Compare file across two git branches', 'output_type': 'diff_comparison'},
    {
        'uri': 'diff://app.py:old.py/handle_request',
        'description': 'Compare specific function across versions',
        'element': 'handle_request',
        'output_type': 'diff_element'
    }
]

_SCHEMA_NOTES = [
    'reveal diff LEFT RIGHT (diff://LEFT:RIGHT): each side a path or a reveal URI that resolves to a comparable structure',
    'One element across both sides: reveal diff LEFT RIGHT/ELEMENT (diff://LEFT:RIGHT/ELEMENT); a name neither side has exits 2 listing the names both sides have',
    'A side that does not exist, or a file `reveal FILE` refuses (a picture), exits 2, whichever side it is and whatever the other one holds; diff takes one control, --exclude (a directory pair walks both sides)',
    'A folder against a file exits 2, naming both kinds; a folder pair and a file pair are compared',
    'A file a side could not analyze, or whose syntax tree-sitter could only read through error recovery, is named in a warning per side and exits 3: the elements that survived are still compared',
    'Automatically detects resource types and adapts comparison strategy',
    'Element-specific diffs extract and compare individual functions/classes',
    'Compares every element category the analyzer emits: functions, classes and imports, plus interfaces, structs, enums, types and the rest by element name (summary and diff gain one key per category either side has)',
    'Never a silent clean: a pair of files that differ in nothing compared (e.g. a Python module-level constant), or in a category whose items have no name, carries a meta.warnings entry of type not_compared',
    'A resource whose structure has no functions, classes or imports (env://, sqlite://, mysql://, JSON/YAML files) is declined as not applicable (exit 0, applicable=false) when the other side can be read; compare those with the shell diff of each adapter\'s own output',
    'Git sides use path@ref format: git://file.py@HEAD~1 (the ref follows the @)',
    'Git ref format matches git adapter syntax, not git CLI show command'
]


def get_schema() -> Dict[str, Any]:
    """Get machine-readable schema for diff:// adapter.

    Returns JSON schema for AI agent integration.
    """
    return {
        'adapter': 'diff',
        'description': 'Compare two reveal-compatible resources to detect structural changes (functions, classes, imports, interfaces, structs, types, ...)',
        'uri_syntax': 'diff://LEFT:RIGHT[/ELEMENT] (reveal diff LEFT RIGHT[/ELEMENT])',
        'query_params': param_schema(PARAM_SPECS),
        'resource': RESOURCE_SPEC.schema(),
        'elements': {},
        'cli_flags': [],
        'supports_batch': False,
        'supports_advanced': False,
        'comparison_types': _SCHEMA_COMPARISON_TYPES,
        'output_types': _SCHEMA_OUTPUT_TYPES,
        'example_queries': _SCHEMA_EXAMPLE_QUERIES,
        'notes': _SCHEMA_NOTES,
    }


def get_help() -> Dict[str, Any]:
    """Get help documentation for diff:// adapter.

    Help data loaded from reveal/adapters/help_data/diff.yaml
    to reduce function complexity.
    """
    return load_help_data('diff') or {}
