"""help:// topics that answer what a discovery flag answers (BACK-1055, plan 3.4/D22).

Each builds its page from the producer the flag prints, so the two cannot drift. A topic that names nothing is a page
with an ``error`` (``NAMES_NOTHING``): an invalid request, exit 2.
"""
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

from ..introspection import explain_file, get_capabilities, get_language_info_detailed, resolve_language
from ..rules.describe import describe_rule
from ..rules.profiles import list_profiles
from ..schemas.frontmatter import list_schemas, load_schema
from ..version import __version__

NAMES_NOTHING = frozenset({'Unknown rule', 'Unknown language', 'Unknown path', 'Missing path'})
# The answer types of these pages (HelpAdapter._TOPIC_TYPES).
TOPIC_TYPES = (
    ('help_rule', 'help://rules/CODE: one quality rule explained'),
    ('help_profiles', 'help://profiles: the rule profiles check takes'),
    ('help_language', 'help://languages/LANG: what reveal does for one language or .ext'),
    ('help_capabilities', 'help://capabilities/PATH: how reveal will read one file, before reading it'),
    ('help_flags', 'help://flags: every command-line flag'),
)


def _names_nothing(kind: str, error: str, message: str, retry: str) -> Dict[str, Any]:
    return {'type': kind, 'error': error, 'message': message, 'next': [retry]}


def rule_topic(code: str) -> Dict[str, Any]:
    rule = describe_rule(code)
    if rule is None:
        return _names_nothing('help_rule', 'Unknown rule', f"Rule '{code}' not found", 'reveal help://rules')
    return {'type': 'help_rule', 'rule': rule}


def profiles_topic() -> Dict[str, Any]:
    return {'type': 'help_profiles', 'profiles': list_profiles()}


def language_topic(name: str) -> Dict[str, Any]:
    _, _, error = resolve_language(name)
    if error:
        return _names_nothing('help_language', 'Unknown language', error, 'reveal help://languages')
    return {'type': 'help_language', 'language': name, 'content': get_language_info_detailed(name)}


def capabilities_topic(path: str) -> Dict[str, Any]:
    if not path:
        return _names_nothing('help_capabilities', 'Missing path',
                              'help://capabilities/PATH names a file, e.g. help://capabilities/src/app.py',
                              'reveal help://languages')
    if not Path(path).exists():
        return _names_nothing('help_capabilities', 'Unknown path', f'File not found: {path}', 'reveal help://languages')
    return {'type': 'help_capabilities', 'path': path, 'capabilities': get_capabilities(path),
            'explanation': explain_file(path)}


def flags_topic() -> Dict[str, Any]:
    from ..cli.parser import create_argument_parser
    return {'type': 'help_flags', 'content': create_argument_parser(__version__, full_help=True).format_help()}


SCHEMA_CATALOG_MARK = '<!-- builtin-schemas -->'


def _schema_row(name: str) -> Dict[str, Any]:
    schema = load_schema(name) or {}
    return {'name': name, 'title': schema.get('name', name), 'description': schema.get('description', ''),
            'required_fields': list(schema.get('required_fields', []))}


def with_schema_catalog(guide: str) -> Tuple[str, List[Dict[str, Any]]]:
    """The front-matter guide with its built-in schema table generated from the schema files (``--list-schemas``
    prints the same files; D22), and the rows as data."""
    rows = [_schema_row(name) for name in sorted(list_schemas())]
    table = ['| Schema | Purpose | Required fields |', '|--------|---------|-----------------|']
    for row in rows:
        required = ', '.join(f'`{field}`' for field in row['required_fields']) or '_(none)_'
        table.append(f"| **{row['name']}** | {row['description']} | {required} |")
    return guide.replace(SCHEMA_CATALOG_MARK, '\n'.join(table)), rows


FIXED_ROUTES: Dict[str, Callable[[], Dict[str, Any]]] = {
    'profiles': profiles_topic,
    'profiles/': profiles_topic,
    'flags': flags_topic,
    'flags/': flags_topic,
    'capabilities': lambda: capabilities_topic(''),
}
PREFIX_ROUTES: Tuple[Tuple[str, Callable[[str], Dict[str, Any]]], ...] = (
    ('rules/', rule_topic),
    ('languages/', language_topic),
    ('capabilities/', capabilities_topic),
)
