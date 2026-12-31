"""Help and schema documentation for JSON adapter."""

from typing import Dict, List, Any

from ...utils.type_words import TYPE_WORDS

_SCHEMA_QUERY_PARAMS = {
    'schema': {'type': 'flag', 'description': 'Show type structure of data'},
    'flatten': {'type': 'flag', 'description': 'Flatten to grep-able lines (gron-style output)'},
    'gron': {'type': 'flag', 'description': 'Alias for flatten (named after github.com/tomnomnom/gron)'},
    'type': {'type': 'flag', 'description': 'Show type at current path'},
    'keys': {'type': 'flag', 'description': 'List keys (objects) or indices (arrays)'},
    'length': {'type': 'flag', 'description': 'Get array/string length or object key count'},
    'sort': {'type': 'string', 'description': 'Sort filtered array results by field (prefix - for descending)', 'examples': ['sort=name', 'sort=-date']},
    'limit': {'type': 'integer', 'description': 'Limit number of results from a filtered array', 'examples': ['limit=10', 'limit=50']},
    'offset': {'type': 'integer', 'description': 'Skip first N results from a filtered array', 'examples': ['offset=20', 'offset=100']},
}

_TYPE_PROPERTIES = {
    'value_type': {'type': 'string', 'enum': list(TYPE_WORDS),
                   'description': 'A number written with a fraction or an exponent (1.5, 1.0, 1e3) is number, any other integer'},
    'value_summary': {'type': 'string', 'description': 'The type for a reader: Object[2 keys], Array[string]'},
}

def _json_output_type(type_name: str, description: str, extra_props: dict) -> dict:
    base = {
        'contract_version': {'type': 'string'},
        'type': {'type': 'string', 'const': type_name},
        'source': {'type': 'string'},
        'source_type': {'type': 'string', 'const': 'file'},
        'file': {'type': 'string'},
        'path': {'type': 'string'},
    }
    base.update(extra_props)
    return {'type': type_name, 'description': description, 'schema': {'type': 'object', 'properties': base}}

_SCHEMA_OUTPUT_TYPES = [
    _json_output_type('json_value', 'JSON value or failed ordinary query', {
        **_TYPE_PROPERTIES, 'value': {}, 'error': {'type': 'string'}
    }),
    _json_output_type('json_schema', 'Type structure inferred from data, in the words of value_type', {'schema': {
        'description': 'An object: its keys, each with its schema. An array: a list holding its first item\'s schema, or array[TYPE] when '
                       'its items are of one plain type (array[empty] with none). Any other value: its type. Read from the first 3 items of an array.'}}),
    _json_output_type('json_flatten', 'Gron-style flattened output for grep', {
        'lines': {'type': 'array', 'items': {'type': 'string'}}, 'line_count': {'type': 'integer'}
    }),
    _json_output_type('json_keys', 'Object keys or array indices', {
        'keys': {'type': 'array', 'items': {'type': 'string'}}, 'count': {'type': 'integer'}
    }),
    _json_output_type('json_type', 'Type at the path (--view type)', {
        **_TYPE_PROPERTIES, 'length': {'type': 'integer'}, 'is_container': {'type': 'boolean'}
    }),
    _json_output_type('json_length', 'Length of the array, string or object at the path (--view length)', {
        **_TYPE_PROPERTIES, 'length': {'type': 'integer'}
    }),
]

_SCHEMA_NOTES = [
    'Paths use / separator (like URLs); array indices are 0-based (e.g., /users/0)',
    '--view schema infers types from actual data values — useful for exploring unknown JSON',
    'value_type and --view schema use one word per type; 1.0 is a number, 1 an integer (as the file writes it)',
    '--view flatten outputs flat "json.key = value" lines — pipe to grep for search',
    'Filtering (=, >, <, !=, ~=, ..) applies to arrays of objects only',
    'Field names in filters support dot notation for nested access (e.g., user.name); a key that holds a dot is read first',
    'Filters and result control (where, sort, limit, offset) belong to the value view: any other view exits 2 '
    'naming them; on a value that is not a list the answer says they had no effect (control_unread_by_data)',
    '--detail belongs to the flatten view; any other view exits 2 naming it',
    'Array slices use Python-style [start:end] syntax — end index is exclusive',
    'Every view exits 0 when complete, 2 for an invalid request or a missing file, and 3 when the file cannot be read '
    'or parsed or a requested output fails; --stdin batches keep their own exit rules',
]

_SCHEMA_EXAMPLE_QUERIES = [
    {'uri': 'json://package.json', 'description': 'View entire JSON file (pretty-printed)', 'output_type': 'json_value', 'task': 'data'},
    {'uri': 'json://package.json/name', 'description': 'Get package name', 'output_type': 'json_value'},
    {'uri': 'json://data.json/users/0', 'description': 'Get first user from array', 'output_type': 'json_value'},
    {'uri': 'json://data.json/users[0:3]', 'description': 'Get first 3 users (array slice)', 'output_type': 'json_value'},
    {'uri': 'json://config.json --view schema', 'description': 'Show type structure of entire file', 'cli_flag': '--view schema', 'output_type': 'json_schema'},
    {'uri': 'json://config.json --view flatten', 'description': 'Flatten to grep-able format (also: --view gron)', 'cli_flag': '--view flatten', 'output_type': 'json_flatten'},
    {'uri': 'json://package.json/dependencies --view keys', 'description': 'List all dependency names', 'cli_flag': '--view keys', 'output_type': 'json_keys'},
]


def get_path_syntax() -> Dict[str, str]:
    """Path syntax documentation."""
    return {
        '/key': 'Access object key',
        '/0': 'Access array index (0-based)',
        '/key/subkey': 'Navigate nested paths',
        '/arr[0:3]': 'Array slice (first 3 elements)',
        '/arr[-1]': 'Negative index (last element)',
    }


def get_queries_help() -> Dict[str, str]:
    """Query parameters documentation."""
    return {
        # Legacy query modes
        'schema': 'Show type structure of data',
        'flatten': 'Flatten to grep-able lines (gron-style output)',
        'gron': 'Alias for flatten (named after github.com/tomnomnom/gron)',
        'type': 'Show type at current path',
        'keys': 'List keys (objects) or length (arrays)',
        'length': 'Get array/string length or object key count',
        # Filtering and result control
        'field=value': 'Filter arrays by exact match',
        'field>value': 'Filter arrays by numeric comparison',
        'field~=pattern': 'Filter arrays by regex match',
        'sort=field': 'Sort array by field (ascending)',
        'sort=-field': 'Sort array by field (descending)',
        'limit=N': 'Limit results to N items',
        'offset=M': 'Skip first M items',
    }


def get_examples() -> List[Dict[str, str]]:
    """Usage examples."""
    return [
        {'uri': 'json://package.json', 'description': 'View entire JSON file (pretty-printed)'},
        {'uri': 'json://package.json/name', 'description': 'Get package name'},
        {'uri': 'json://package.json/scripts', 'description': 'Get all scripts'},
        {'uri': 'json://data.json/users/0', 'description': 'Get first user from array'},
        {'uri': 'json://data.json/users[0:3]', 'description': 'Get first 3 users (array slice)'},
        {'uri': 'reveal json config.json --view schema', 'description': 'Show type structure of entire file'},
        {'uri': 'json://data.json/users --view schema', 'description': 'Show schema of users array'},
        {'uri': 'reveal json config.json --view flatten', 'description': 'Flatten to grep-able format (also: --view gron)'},
        {'uri': 'json://data.json/users --view type', 'description': 'Get type at path (e.g., Array[Object[2 keys]])'},
        {'uri': 'json://package.json/dependencies --view keys', 'description': 'List all dependency names'},
        # Filtering examples
        {'uri': "json://data.json/users --where 'age>25'", 'description': 'Filter users older than 25'},
        {'uri': 'json://data.json/products --where price=10..50', 'description': 'Products in price range $10-$50'},
        {'uri': "json://data.json/users --where 'name~=^John'", 'description': 'Users with names starting with "John"'},
        {'uri': "json://data.json/items --where 'status!=inactive'", 'description': 'Active items (exclude inactive)'},
        # Result control examples
        {'uri': 'json://data.json/users --sort=-age', 'description': 'Sort users by age descending'},
        {'uri': 'json://data.json/products --sort price --limit 10', 'description': 'Top 10 cheapest products'},
        {'uri': "json://data.json/users --where 'age>21' --sort=-age --limit 5", 'description': 'Top 5 oldest users over 21'},
    ]


def get_workflows() -> List[Dict[str, Any]]:
    """Scenario-based workflow patterns."""
    return [
        {
            'name': 'Explore Unknown JSON Structure',
            'scenario': 'Large JSON file, need to understand what\'s in it',
            'steps': [
                "reveal json data.json --view schema       # See type structure",
                "reveal json data.json --view keys         # Top-level keys",
                "reveal json://data.json/users --view schema # Drill into nested",
                "reveal json://data.json/users/0      # Sample first element",
            ],
        },
        {
            'name': 'Search JSON Content',
            'scenario': 'Find specific values in a large JSON file',
            'steps': [
                "reveal json config.json --view flatten | grep -i 'database'",
                "reveal json config.json --view flatten | grep 'url'",
            ],
        },
    ]


def get_anti_patterns() -> List[Dict[str, str]]:
    """What NOT to do."""
    return [
        {
            'bad': "cat config.json | jq '.database.host'",
            'good': "reveal json://config.json/database/host",
            'why': "No jq dependency, consistent syntax with other reveal URIs",
        },
        {
            'bad': "cat large.json | python -c 'import json,sys; print(json.load(sys.stdin).keys())'",
            'good': "reveal json large.json --view keys",
            'why': "One command, handles errors gracefully",
        },
    ]


def get_schema() -> Dict[str, Any]:
    """Get machine-readable schema for json:// adapter.

    Returns JSON schema for AI agent integration.
    """
    return {
        'adapter': 'json',
        'description': 'JSON file navigation with path access, schema inference, and gron-style flattening',
        'uri_syntax': 'json://<file>[/key] [--where EXPR]... [--view VIEW]',
        'query_params': _SCHEMA_QUERY_PARAMS,
        'path_syntax': {
            '/key': 'Access object key',
            '/0': 'Access array index (0-based)',
            '/key/subkey': 'Navigate nested paths',
            '/arr[0:3]': 'Array slice (first 3 elements)',
            '/arr[-1]': 'Negative index (last element)'
        },
        'elements': {},
        'cli_flags': [],
        'supports_batch': False,
        'supports_advanced': False,
        'output_types': _SCHEMA_OUTPUT_TYPES,
        'notes': _SCHEMA_NOTES,
        'example_queries': _SCHEMA_EXAMPLE_QUERIES,
    }


def get_help() -> Dict[str, Any]:
    """Get help documentation for json:// adapter."""
    return {
        'name': 'json',
        'description': 'Navigate and query JSON files - path access, schema discovery, gron-style output',
        'syntax': 'reveal json FILE[/KEY] [--where EXPR] [--view VIEW]',
        'epilog': ('Array predicates: --where EXPR (repeat to AND); --sort FIELD; --limit N; --offset N.\n'
                   'Views: value, schema, flatten, type, keys, length. Flatten text: --detail raw.\n'
                   'URI: json://FILE[/KEY] takes the same flags (--where EXPR --view VIEW).\n'
                   'Legacy first bare selectors, including ?gron&data-only, exit 2 naming --view.\n'
                   'Reads one JSON file; directory-walking exclusions do not apply.'),
        'path_syntax': get_path_syntax(),
        'queries': get_queries_help(),
        'examples': get_examples(),
        'features': [
            'Path navigation with dot notation support',
            'Array indexing and slicing (Python-style)',
            'Schema inference for understanding structure',
            'Gron-style flattening for grep/search workflows',
            'Type introspection at any path',
            'Array filtering with 8 operators (=, >, <, >=, <=, !=, ~=, ..)',
            'Result control (sort, limit, offset) for arrays',
            'Nested field access with dot notation (user.name)',
        ],
        'try_now': [
            "reveal json package.json --view schema",
            "reveal json://package.json/name",
            "reveal json package.json --view flatten | head -20",
        ],
        'workflows': get_workflows(),
        'anti_patterns': get_anti_patterns(),
        'operators': {
            'field=value': 'Exact match (case-insensitive for strings)',
            'field>value': 'Greater than (a number or a date)',
            'field<value': 'Less than (a number or a date)',
            'field>=value': 'Greater than or equal (a number or a date)',
            'field<=value': 'Less than or equal (a number or a date)',
            'field!=value': 'Not equal, a missing field included (a list field matches when no item is equal)',
            'field~=pattern': 'Regex match',
            'field=min..max': 'Range (inclusive; a number, a date or text; either end may be left open)',
        },
        'result_control': {
            'sort=field': 'Sort by field ascending',
            'sort=-field': 'Sort by field descending',
            'limit=N': 'Limit results to N items',
            'offset=M': 'Skip first M items (for pagination)',
        },
        'notes': [
            'Paths use / separator (like URLs)',
            'Array indices are 0-based',
            'Slices use [start:end] syntax (end exclusive)',
            'Schema shows inferred types from actual values',
            'Gron output can be piped to grep for searching',
            'Filtering applies to arrays of objects only',
            'Field names support dot notation (e.g., user.age)',
            'Result control enables pagination for large arrays',
        ],
        'output_formats': ['text', 'json'],
        'see_also': [
            'reveal file.json - Basic JSON structure view',
            'reveal help://ast - Query code as AST',
            'reveal help://tricks - Power user workflows',
        ]
    }
