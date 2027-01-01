"""SQLite database adapter (sqlite://)."""

import os
import re
import sqlite3
from pathlib import Path
from typing import Dict, Any, List, NoReturn, Optional
from ..base import ResourceAdapter, register_adapter, register_renderer
from ..help_data import load_help_data
from ...errors import RequestValidationError
from ...utils.query_binding import bound_constructor_params, boolean_value
from ...utils.sqlite_readonly import connect_readonly
from ...utils.query_parser import (CliBinding, LegacySpelling, ParamSpec, ParamValueError, ResourceSpec,
                                   param_schema, parse_query_params, peek_query_items)
from ...utils.shown_names import noted_name
from ...utils.results import (AnalysisCompleteness, ExecutionFacts, FailureCause, ResultBuilder,
                              result_execution_facts)
from .renderer import SqliteRenderer
from reveal.reveal_types import CONTRACT_VERSION, RevealResult


class MissingDatabaseError(RequestValidationError, FileNotFoundError):
    """The database path does not exist: an invalid resource (D6 exit 2), still a FileNotFoundError."""


class NotADatabaseError(RequestValidationError, OSError):
    """The file is not a SQLite database (or is encrypted): an invalid resource (D6 exit 2), still an OSError."""


_DRIVE_AFTER_SLASH = re.compile(r'/[A-Za-z]:[/\\]')


def _split_connection_string(uri: str, *, windows: bool = os.name == 'nt') -> tuple[str, Optional[str]]:
    """``[sqlite://]path/to/db.db[/table]`` -> (database path, table or None).

    The first segment ending in .db/.sqlite/.sqlite3 is the database; the rest is the table. On Windows the slash
    before a drive letter is the URI's, not the path's: ``sqlite:///C:/x.db`` names ``C:/x.db``, as ``file:///C:/``
    does (BACK-2953).
    """
    if not uri or uri == "sqlite://":
        raise RequestValidationError("SQLite URI requires database path: sqlite:///path/to/db.db")
    if uri.startswith("sqlite://"):
        uri = uri[9:]
    if windows and _DRIVE_AFTER_SLASH.match(uri):
        uri = uri[1:]
    parts = uri.split('/')
    for i, part in enumerate(parts):
        if part.endswith(('.db', '.sqlite', '.sqlite3')):
            return '/'.join(parts[:i + 1]), ('/'.join(parts[i + 1:]) or None)
    return uri, None


def _health_word(raw: Any) -> Optional[str]:
    """The legacy ``--check`` (``?check``) as the view it stands for: ``health`` when true, the default answer when
    false (COMMAND_MODEL "Switches")."""
    try:
        return 'health' if boolean_value(raw) else None
    except ValueError:
        raise ParamValueError(f'check must be a valid boolean, got {raw!r}: use --view health') from None


# The declaration `reveal sqlite` and sqlite:// are both generated from (D20, BACK-2626). --check, the flag that ran the
# integrity check before, is the legacy word of --view health (ruling Q4): the same answer and exit, with its note. The
# seam has no flag-only legacy entry, so the word is also the URI key ?check, which answers and notes alike.
_VIEW = ParamSpec('view', 'string', 'health: the integrity check (PRAGMA integrity_check and foreign_key_check) of the '
                  'whole database, in place of the database or table answer (a table must exist)', None, str, examples=('--view health',),
                  choices=('health',), role='operation', cli=CliBinding(('--view',), metavar='VIEW'),
                  legacy=(LegacySpelling('check', codec=_health_word, flag='--check', flag_value=True),))
PARAM_SPECS = (_VIEW,)


def _selects_health(params: Any) -> bool:
    """Whether a request (bound, prepared or a plain mapping) selects the health answer; prediction never raises."""
    given = dict(peek_query_items(params))
    try:
        return any(_VIEW.canonical_value(word, given[word]) == 'health'
                   for word in _VIEW.spellings if given.get(word) is not None)
    except ValueError:
        return False

_SCHEMA_OUTPUT_TYPES = [
    {
        'type': 'sqlite_database',
        'description': 'Database overview with tables, indices, and size info',
        'schema': {
            'type': 'object',
            'properties': {
                'contract_version': {'type': 'string'},
                'type': {'type': 'string', 'const': 'sqlite_database'},
                'source': {'type': 'string'},
                'source_type': {'type': 'string', 'const': 'database'},
                'path': {'type': 'string'},
                'size': {'type': 'integer', 'description': 'File size in bytes'},
                'sqlite_version': {'type': 'string'},
                'configuration': {'type': 'object', 'properties': {
                    'page_size': {'type': 'integer', 'description': 'Bytes in a page'},
                    'page_count': {'type': 'integer'},
                    'journal_mode': {'type': 'string'},
                    'encoding': {'type': 'string'}
                }},
                'statistics': {'type': 'object'},
                'tables': {'type': 'array'},
                'next_steps': {'type': 'array'}
            }
        },
        'example': {
            'contract_version': CONTRACT_VERSION,
            'type': 'sqlite_database',
            'source': '/path/to/app.db',
            'source_type': 'database',
            'path': '/path/to/app.db',
            'size': 524288,
            'sqlite_version': '3.45.1',
            'configuration': {'page_size': 4096, 'page_count': 128, 'journal_mode': 'wal', 'encoding': 'UTF-8'},
            'statistics': {'tables': 1, 'views': 0, 'total_rows': 150, 'foreign_keys': 0},
            'tables': [{'name': 'users', 'type': 'table', 'rows': 150, 'columns': 5, 'indexes': 1}]
        }
    },
    {
        'type': 'sqlite_table',
        'description': 'Table or view schema with columns, types, indexes and foreign keys',
        'schema': {
            'type': 'object',
            'properties': {
                'contract_version': {'type': 'string'},
                'type': {'type': 'string', 'const': 'sqlite_table'},
                'source': {'type': 'string'},
                'source_type': {'type': 'string', 'const': 'table'},
                'database': {'type': 'string'},
                'table': {'type': 'string'},
                'kind': {'type': 'string', 'enum': ['table', 'view']},
                'columns': {'type': 'array'},
                'indexes': {'type': 'array'},
                'foreign_keys': {'type': 'array'},
                'create_statement': {'type': 'string'},
                'row_count': {'type': 'integer'},
                'next_steps': {'type': 'array'}
            }
        }
    },
    {
        'type': 'sqlite_health',
        'description': 'Database health check results',
        'schema': {
            'type': 'object',
            'properties': {
                'contract_version': {'type': 'string'},
                'type': {'type': 'string', 'const': 'sqlite_health'},
                'source': {'type': 'string'},
                'source_type': {'type': 'string', 'const': 'database'},
                'integrity': {'type': 'boolean'},
                'corruption': {'type': 'boolean'},
                'foreign_key_violations': {'type': 'integer'},
                'detections': {'type': 'array', 'items': {'type': 'object', 'properties': {
                    'rule_code': {'type': 'string', 'enum': ['integrity_check', 'foreign_key_check']},
                    'severity': {'type': 'string', 'enum': ['high', 'medium']}, 'message': {'type': 'string'}}}},
                'status': {'type': 'string', 'enum': ['pass', 'warning', 'failure']},
                'exit_code': {'type': 'integer', 'description': '0 clean, 1 findings (foreign-key violations or an '
                                                                'integrity failure)'}
            }
        }
    }
]

_SCHEMA_EXAMPLE_QUERIES = [
    {
        'uri': 'sqlite:///path/to/app.db',
        'description': 'Database overview with tables and indices',
        'output_type': 'sqlite_database'
    },
    {
        'uri': 'sqlite:///path/to/app.db/users',
        'description': 'Table schema for users table',
        'element': 'users',
        'output_type': 'sqlite_table'
    },
    {
        'uri': 'sqlite:///path/to/app.db --view health',
        'description': 'Run integrity checks on database',
        'cli_flag': '--view health',
        'output_type': 'sqlite_health'
    },
    {
        'uri': 'sqlite://./relative/path/data.db',
        'description': 'Relative path to database',
        'output_type': 'sqlite_database'
    }
]

_SCHEMA_NOTES = [
    'Opens databases in read-only mode for safety',
    'Supports both absolute (///) and relative (//) paths',
    'Health checks include integrity verification',
    'Built-in SQLite module, no external dependencies'
]


@register_adapter('sqlite')
@register_renderer(SqliteRenderer)
class SQLiteAdapter(ResourceAdapter):
    """Adapter for inspecting SQLite databases via sqlite:// URIs.

    Progressive disclosure pattern for SQLite database exploration.

    Usage:
        reveal sqlite /path/to/db.db                 # Database overview (or sqlite:///path/to/db.db)
        reveal sqlite /path/to/db.db/users           # Table structure
        reveal sqlite /path/to/db.db --view health   # Database health
    """
    HELP_CLUSTER = 'Data & Config'

    LEGACY_INIT = False  # canonical (resource, query) signature — BACK-907
    CANONICAL_EMPTY_RESOURCE = ''  # bare sqlite:// must stay empty, not '.'
    RESULT_TYPE = 'sqlite_database'
    BOUND_QUERY_CALL = True
    PARAM_SPECS = PARAM_SPECS
    # DB[/TABLE]: the database is a file, the table is inside it (_split_connection_string), so the resource is no
    # filesystem path the binder may stat or walk.
    RESOURCE_SPEC = ResourceSpec(name='resource', cli_default=None, uri_default='', required=True, walks=False,
                                 filesystem=False)
    # The health answer is a check answer: it gates on its findings (integrity failures, foreign-key violations) by
    # default, exit 1, as --check did (D6; ruling on BACK-2626 step 3, settling BACK-2753). The database and table
    # answers have no findings, so the gate never fires on them.
    DEFAULT_FAIL_ON = 'findings'
    FINDINGS_POLICIES = ('none', 'findings')

    @classmethod
    def uri_execution_facts(cls, resource):
        """The overview, table and health views share D6 (BACK-2521, BACK-2626)."""
        return cls.execution_facts

    @staticmethod
    def uri_result_type(resource):
        path, _, query = resource.partition('?')
        try:  # prediction never raises: a query or path the binder rejects names no other answer
            if _selects_health(parse_query_params(query)):
                return 'sqlite_health'
            table = _split_connection_string(path)[1]
        except ValueError:  # RequestValidationError and a malformed query alike
            table = None
        return 'sqlite_table' if table else 'sqlite_database'

    @staticmethod
    def result_type_for(params):
        return 'sqlite_health' if _selects_health(params) else 'sqlite_database'

    @classmethod
    def result_type_at(cls, params, resource):
        """The answer the resource and --view pick: health, else a table when the resource names one."""
        return 'sqlite_health' if _selects_health(params) else cls.uri_result_type(resource)

    @staticmethod
    def execution_facts(result):
        """A missing database or table, or a non-database file, is a request failure (exit 2);
        any other failed read (permissions, corruption that stops the read) is a failed analysis (exit 3).

        The health answer's findings are a failed integrity check and foreign-key violations (D6: exit 1 under the
        default findings gate, 0 with --fail-on none); a check that completed is never an invalid request."""
        codes = {entry.get('code') for entry in result.get('meta', {}).get('errors', [])} if isinstance(result, dict) else set()
        cause = FailureCause.INVALID_REQUEST if 'invalid_request' in codes else FailureCause.ANALYSIS
        if isinstance(result, dict) and result.get('type') == 'sqlite_health' and not codes:
            return ExecutionFacts(AnalysisCompleteness.COMPLETE,
                                  findings=result.get('integrity') is False or bool(result.get('foreign_key_violations')))
        return result_execution_facts(result, completeness=AnalysisCompleteness.COMPLETE, failure_cause=cause)

    @staticmethod
    def get_schema() -> Dict[str, Any]:
        """Get machine-readable schema for sqlite:// adapter.

        Returns JSON schema for AI agent integration.
        """
        return {
            'adapter': 'sqlite',
            'description': 'SQLite database inspection with schema exploration and health checks',
            'uri_syntax': 'sqlite:///path/to/db.db[/table]',
            'query_params': param_schema(PARAM_SPECS),
            'resource': SQLiteAdapter.RESOURCE_SPEC.schema(),
            'elements': {},
            'cli_flags': ['--view'],
            'supports_batch': False,
            'supports_advanced': False,
            'output_types': _SCHEMA_OUTPUT_TYPES,
            'example_queries': _SCHEMA_EXAMPLE_QUERIES,
            'notes': _SCHEMA_NOTES,
        }

    @staticmethod
    def get_help() -> Dict[str, Any]:
        """Get help documentation for sqlite:// adapter.

        Help data loaded from reveal/adapters/help_data/sqlite.yaml
        to reduce function complexity.
        """
        return load_help_data('sqlite') or {}

    def __init__(self, resource: str, query: Optional[str] = None, *,
                 params: Optional[Dict[str, Any]] = None):
        """Initialize SQLite adapter with database path.

        Args:
            resource: sqlite:///path/to/db.db[/table] — accepted with or
                without the sqlite:// prefix; _split_connection_string
                strips it if present, so both direct construction
                (SQLiteAdapter("sqlite:///x.db")) and router construction
                (bare "/x.db") work unchanged.
            query: The URI query, bound through the declaration (an unknown key is an invalid request)
            params: Already-bound or typed controls, in place of *query*

        Raises:
            RequestValidationError (a ValueError): When no path is given, or a control is invalid
        """
        connection_string = resource

        # Validate connection string is not empty (after required check)
        if not connection_string:
            raise RequestValidationError("sqlite requires a database path: reveal sqlite path/to/db.db "
                                         "(or sqlite://path/to/db.db)")

        self.query_params = bound_constructor_params(PARAM_SPECS, query, params)
        self.connection_string = connection_string
        self._connection: Optional[sqlite3.Connection] = None
        db_path, self.table = _split_connection_string(connection_string)
        self.db_path: Optional[str] = noted_name(db_path) if db_path else db_path

    def _get_connection(self) -> sqlite3.Connection:
        """Get or create SQLite connection.

        Returns:
            SQLite connection object

        Raises:
            FileNotFoundError: When database file does not exist
            PermissionError: When database file cannot be read
            IOError: When database cannot be opened (corrupt, encrypted, locked)
        """
        if self._connection is None:
            if not self.db_path:
                raise ValueError("No database path specified")

            if not os.path.exists(self.db_path):
                raise MissingDatabaseError(f"Database file not found: {self.db_path}")

            if not os.access(self.db_path, os.R_OK):
                raise PermissionError(f"Database file is not readable: {self.db_path}")

            try:
                self._connection = connect_readonly(Path(self.db_path))
                # Verify the file is actually a valid SQLite database
                self._connection.execute("SELECT sqlite_version()")
            except sqlite3.DatabaseError as e:
                self._raise_database_error(e, f"Cannot open '{self.db_path}'")
            except sqlite3.OperationalError as e:
                raise IOError(f"Cannot open database '{self.db_path}': {e}") from e

        return self._connection

    def _execute_query(self, query: str, params: tuple = ()) -> List[Dict[str, Any]]:
        """Execute a query and return results as list of dicts.

        Args:
            query: SQL query to execute, with ? placeholders for any
                caller-supplied value (never interpolate values into the
                query string directly — see BACK-897)
            params: Values to bind to the query's ? placeholders

        Returns:
            List of result rows as dictionaries

        Raises:
            RuntimeError: When query execution fails
            IOError: When database becomes unreadable during execution
        """
        conn = self._get_connection()
        try:
            cursor = conn.execute(query, params)
            rows = cursor.fetchall()
            return [dict(row) for row in rows]
        except sqlite3.DatabaseError as e:
            self._raise_database_error(e, "Database error during query")
        except sqlite3.OperationalError as e:
            raise RuntimeError(f"Query failed: {e}") from e

    def _raise_database_error(self, error: sqlite3.DatabaseError, context: str) -> NoReturn:
        """A file that is not a database is the wrong resource (exit 2); corruption and other
        database errors are a failed read (IOError, exit 3). SQLite reports a non-database
        file only on the first read, not at connect (BACK-2521)."""
        if getattr(error, 'sqlite_errorcode', None) == sqlite3.SQLITE_NOTADB:
            raise NotADatabaseError(f"{self.db_path} is not a SQLite database (or it is encrypted)") from error
        raise IOError(f"{context}: {error}") from error

    def _execute_single(self, query: str, params: tuple = ()) -> Optional[Dict[str, Any]]:
        """Execute a query and return single result as dict.

        Args:
            query: SQL query to execute
            params: Values to bind to the query's ? placeholders

        Returns:
            Single result row as dictionary, or None if no results
        """
        results = self._execute_query(query, params)
        return results[0] if results else None

    @staticmethod
    def _quote_identifier(name: str) -> str:
        """Quote a SQL identifier (table/index name) for safe interpolation.

        SQL has no parameter-binding syntax for identifiers (only values),
        so table/index names can't use `?` placeholders the way WHERE-clause
        values can. Doubling embedded double-quotes is the standard SQL
        identifier-escaping rule (mirrors how a literal `"` inside a quoted
        identifier is written `""`) — defense in depth on top of the
        exact-match existence check every caller already performs before
        reaching an identifier-interpolation site (BACK-897).
        """
        return name.replace('"', '""')

    def close(self) -> None:
        """Explicitly close the SQLite connection, if open."""
        if self._connection is not None:
            self._connection.close()
            self._connection = None

    def __enter__(self) -> "SQLiteAdapter":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def __del__(self):
        """Safety net — prefer explicit close() or the context manager."""
        if hasattr(self, '_connection') and self._connection:
            self._connection.close()

    def _get_pragma_info(self) -> Dict[str, Any]:
        """Get SQLite PRAGMA information.

        Returns:
            Dict with page_size, page_count, journal_mode, encoding. Not ``PRAGMA
            foreign_keys``: that is a per-connection setting, never stored in the file, so on
            reveal's own connection it was always off (BACK-2213).

        Raises:
            IOError: When PRAGMA queries fail (database may be corrupt)
        """
        pragmas = {
            'page_size': self._execute_single("PRAGMA page_size"),
            'page_count': self._execute_single("PRAGMA page_count"),
            'journal_mode': self._execute_single("PRAGMA journal_mode"),
            'encoding': self._execute_single("PRAGMA encoding"),
        }
        for name, result in pragmas.items():
            if result is None:
                raise IOError(
                    f"PRAGMA {name} returned no results — database may be corrupt: {self.db_path}"
                )

        return {
            'page_size': pragmas['page_size']['page_size'],
            'page_count': pragmas['page_count']['page_count'],
            'journal_mode': pragmas['journal_mode']['journal_mode'],
            'encoding': pragmas['encoding']['encoding'],
        }

    def _get_table_stats(self, tables: list) -> list:
        """Get statistics for all tables and views.

        Args:
            tables: List of table/view dicts with 'name' and 'type'

        Returns:
            List of table statistics
        """
        table_stats = []
        for table in tables:
            quoted_name = self._quote_identifier(table['name'])
            if table['type'] == 'table':
                # Get row count
                count_result = self._execute_single(
                    f'SELECT COUNT(*) as count FROM "{quoted_name}"'
                )
                row_count = count_result['count'] if count_result else 0

                # Get column count
                columns = self._execute_query(f'PRAGMA table_info("{quoted_name}")')
                col_count = len(columns)

                # Get index count
                indexes = self._execute_query(
                    "SELECT COUNT(*) as count FROM sqlite_master "
                    "WHERE type='index' AND tbl_name=? "
                    "AND name NOT LIKE 'sqlite_autoindex_%'",
                    (table['name'],)
                )
                idx_count = indexes[0]['count'] if indexes else 0

                table_stats.append({
                    'name': table['name'],
                    'type': 'table',
                    'rows': row_count,
                    'columns': col_count,
                    'indexes': idx_count
                })
            else:  # view
                columns = self._execute_query(f'PRAGMA table_info("{quoted_name}")')
                table_stats.append({
                    'name': table['name'],
                    'type': 'view',
                    'columns': len(columns)
                })
        return table_stats

    def _count_foreign_keys(self, tables: list) -> int:
        """Count foreign keys across all tables.

        Args:
            tables: List of table dicts

        Returns:
            Total count of foreign keys
        """
        fk_count = 0
        for table in tables:
            if table['type'] == 'table':
                quoted_name = self._quote_identifier(table['name'])
                fks = self._execute_query(f'PRAGMA foreign_key_list("{quoted_name}")')
                fk_count += len(fks)
        return fk_count

    def get_structure(self) -> Dict[str, Any]:
        """Get SQLite database overview.

        Returns:
            Dict containing database structure and statistics
        """
        if _VIEW.read(self.query_params) == 'health':
            return dict(self.check())  # the health answer (a RevealResult, which is a dict)
        # If table specified, delegate to get_element
        if self.table:
            element_data = self.get_element(self.table)
            if element_data:
                return element_data
            raise self._table_not_found(self.table)

        # Validate connection first (checks file existence, permissions, and validity)
        self._get_connection()

        # db_path is guaranteed non-None after successful _split_connection_string
        if not self.db_path:
            raise ValueError("No database path available after connection")

        # Get database file info
        db_size = os.path.getsize(self.db_path)

        # Get SQLite version
        version_info = self._execute_single("SELECT sqlite_version() as version")
        if version_info is None:
            raise IOError(f"Failed to read SQLite version — database may be corrupt: {self.db_path}")

        # Get PRAGMA information
        pragma_info = self._get_pragma_info()

        # Get all tables
        tables_query = """
            SELECT name, type
            FROM sqlite_master
            WHERE type IN ('table', 'view')
            AND name NOT LIKE 'sqlite_%'
            ORDER BY type, name
        """
        tables = self._execute_query(tables_query)

        # Get table statistics
        table_stats = self._get_table_stats(tables)

        # Count foreign keys
        fk_count = self._count_foreign_keys(tables)

        return ResultBuilder.create(
            result_type='sqlite_database',
            source=self.db_path,
            source_type='database',
            contract_version=CONTRACT_VERSION,
            data={
                'path': self.db_path,
                'size': db_size,
                'sqlite_version': version_info['version'],
                'configuration': {
                    'page_size': pragma_info['page_size'],
                    'page_count': pragma_info['page_count'],
                    'journal_mode': pragma_info['journal_mode'],
                    'encoding': pragma_info['encoding'],
                },
                'statistics': {
                    'tables': sum(1 for t in table_stats if t['type'] == 'table'),
                    'views': sum(1 for t in table_stats if t['type'] == 'view'),
                    'total_rows': sum(t.get('rows', 0) for t in table_stats),
                    'foreign_keys': fk_count
                },
                'tables': table_stats,
                'next_steps': [
                    f"reveal sqlite://{self.db_path}/<table>     # Inspect specific table",
                    f"reveal sqlite://{self.db_path} --view health     # Run integrity check",
                ]
            }
        )

    def check(self, **kwargs) -> RevealResult:
        """Run SQLite integrity checks: ``PRAGMA integrity_check`` and ``foreign_key_check``.

        The schema, ``--check`` help and the overview's next step all promised this and the
        adapter had no ``check()``, so the flag was dropped with a "no effect" note.

        Exit codes (D6): 0 clean, 1 findings: foreign-key violations (status warning) or a failed
        integrity check (status failure, corruption).
        """
        self._get_connection()
        if not self.db_path:
            raise ValueError("No database path available after connection")
        if self.table and not self._master_row(self.table):  # the answer is the whole database's, for a table it has
            raise self._table_not_found(self.table)

        detections: List[Dict[str, Any]] = []
        messages = [row['integrity_check'] for row in self._execute_query("PRAGMA integrity_check")]
        integrity = messages == ['ok']
        if not integrity:
            detections.extend({'rule_code': 'integrity_check', 'severity': 'high', 'message': m}
                              for m in messages)
        violations = self._execute_query("PRAGMA foreign_key_check")
        for v in violations:
            detections.append({
                'rule_code': 'foreign_key_check', 'severity': 'medium',
                'message': (f"{v['table']} row {v['rowid']} references a missing row in "
                            f"{v['parent']} (foreign key {v['fkid']})"),
            })
        return ResultBuilder.create(
            result_type='sqlite_health',
            source=self.db_path,
            source_type='database',
            contract_version=CONTRACT_VERSION,
            data={
                'integrity': integrity,
                'corruption': not integrity,
                'foreign_key_violations': len(violations),
                'detections': detections,
                'status': 'failure' if not integrity else ('warning' if violations else 'pass'),
                'exit_code': 1 if (violations or not integrity) else 0,
            },
        )

    def _master_row(self, name: str) -> Optional[Dict[str, Any]]:
        """The type and SQL of the table or view *name*, or None when the database has none (bound parameter — BACK-897,
        see _quote_identifier)."""
        return self._execute_single(
            "SELECT type, sql FROM sqlite_master WHERE type IN ('table', 'view') AND name=?", (name,))

    @staticmethod
    def _table_not_found(name: str) -> RequestValidationError:
        """Every view refuses a table the database does not have (plan rule 9: exit 2, not a zero; BACK-3545)."""
        return RequestValidationError(f"Table not found: {name}")

    def get_element(self, element_name: str, **kwargs) -> Optional[Dict[str, Any]]:
        """Get details about a specific table or view.

        Args:
            element_name: Table or view name to inspect (the overview lists both)

        Returns:
            Dict containing table structure details; ``kind`` is ``table`` or ``view``
        """
        master = self._master_row(element_name)
        if not master:
            return None

        quoted_name = self._quote_identifier(element_name)

        # Get columns
        columns_raw = self._execute_query(f'PRAGMA table_info("{quoted_name}")')
        # A PRIMARY KEY does not imply NOT NULL in SQLite: only a rowid alias (INTEGER PRIMARY KEY, the
        # one key with no index of its own) refuses NULL without saying so. WITHOUT ROWID and STRICT
        # tables report their key columns as notnull (BACK-3126).
        key_index = any(idx['origin'] == 'pk'
                        for idx in self._execute_query(f'PRAGMA index_list("{quoted_name}")'))
        columns = []
        for col in columns_raw:
            is_pk = bool(col['pk'])
            is_nullable = not col['notnull'] and not (is_pk and not key_index)

            columns.append({
                'name': col['name'],
                'type': col['type'],
                'nullable': is_nullable,
                'default': col['dflt_value'],
                'primary_key': is_pk
            })

        # Get indexes
        indexes_raw = self._execute_query(
            "SELECT name, sql FROM sqlite_master "
            "WHERE type='index' AND tbl_name=? "
            "AND name NOT LIKE 'sqlite_autoindex_%'",
            (element_name,)
        )
        indexes = []
        for idx in indexes_raw:
            # Get index columns (server-sourced name, still quoted as an identifier)
            quoted_idx_name = self._quote_identifier(idx['name'])
            idx_info = self._execute_query(f'PRAGMA index_info("{quoted_idx_name}")')
            idx_columns = [info['name'] for info in idx_info]

            # Determine if unique
            is_unique = 'UNIQUE' in (idx['sql'] or '').upper()

            indexes.append({
                'name': idx['name'],
                'columns': idx_columns,
                'unique': is_unique
            })

        # Get foreign keys
        fks_raw = self._execute_query(f'PRAGMA foreign_key_list("{quoted_name}")')
        foreign_keys = []
        for fk in fks_raw:
            foreign_keys.append({
                'column': fk['from'],
                'references_table': fk['table'],
                'references_column': fk['to'],
                'on_update': fk['on_update'],
                'on_delete': fk['on_delete']
            })

        # Get row count
        count_result = self._execute_single(f'SELECT COUNT(*) as count FROM "{quoted_name}"')
        row_count = count_result['count'] if count_result else 0

        return ResultBuilder.create(
            result_type='sqlite_table',
            source=self.db_path,
            source_type='table',
            contract_version=CONTRACT_VERSION,
            data={
                'database': self.db_path,
                'table': element_name,
                'kind': master['type'],
                'row_count': row_count,
                'columns': columns,
                'indexes': indexes,
                'foreign_keys': foreign_keys,
                'create_statement': master['sql'],
                'next_steps': [
                    f"reveal sqlite://{self.db_path}              # Back to database overview",
                ]
            }
        )
