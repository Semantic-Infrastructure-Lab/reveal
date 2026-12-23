"""OpenAI Codex CLI session adapter implementation."""
from reveal.utils.path_utils import to_posix

import glob
import logging
from collections import Counter
from copy import deepcopy
import os
import sqlite3
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from reveal.reveal_types import CONTRACT_VERSION

from ..agent_formats import Unknown, codex_unknown, note_unrecognized
from ..base import ResourceAdapter, register_adapter, register_renderer
from ...errors import RequestValidationError
from .renderer import CodexRenderer
from ...utils.jsonl_records import TranscriptRecords
from ...utils.results import note_warning
from ...utils.query_parser import ResourceSpec, param_schema
from .paging import page_result
from ...utils.match_terms import match_terms
from .params import PARAM_SPECS, DETAIL, KEY, MATCH, SEARCH, SINCE, UNTIL, VIEW, WHERE, _MATCHES, bind_query
from .lookup import SessionLookup, attach_lookup_evidence
from .catalog import CATALOG_PATHS
from .qualification import (RESULT_VARIANTS, SESSION_ID_RE, VIEW_TYPES, path_selection, selected_type,
                            selection_error, session_view, index_request_error, validate_resource, named_type)
from .rollout import ROLLOUT_RULE, unavailable_rollout
from .handlers.sessions import (
    list_sessions as _h_list_sessions,
    filter_sessions as _h_filter_sessions,
    search_sessions as _h_search_sessions,
)
from .handlers.system import (
    get_info as _h_get_info,
    get_history as _h_get_history,
    get_config as _h_get_config,
)
from .handlers.goals import get_goal as _h_get_goal
from .handlers.workspace import (get_memories as _h_get_memories, get_rules as _h_get_rules,
                                 get_skills as _h_get_skills, get_plugins as _h_get_plugins)
from .pipeline import get_memories_pipeline as _h_get_memories_pipeline
from .analysis.messages import (
    extract_messages, get_last_agent_message, get_token_turns, get_grand_total_tokens,
    get_exchanges as _analysis_get_exchanges, get_message_by_index as _analysis_get_message_by_index,
)
from .analysis.normalize import earlier_rollout, mark_inherited, mark_rolled_back, normalize_record
from .analysis.tools import get_tool_pairs, get_shell_commands, unrecorded_exec_scripts
from .analysis.errors import get_errors as _analysis_get_errors
from .analysis.overview import get_overview as _analysis_get_overview
from .analysis.workflow import get_workflow as _analysis_get_workflow
from .analysis.timeline import get_timeline as _analysis_get_timeline

logger = logging.getLogger(__name__)


def _disclose_unrecorded_exec_scripts(result: Dict[str, Any], records: List[Dict[str, Any]]) -> None:
    """Say when ``exec`` scripts ran commands this rollout doesn't list, so the shell count
    reads as a floor rather than the whole."""
    scripts = unrecorded_exec_scripts(records)
    if scripts:
        result.setdefault('meta', {}).setdefault('warnings', []).append({
            'type': 'unrecorded_commands', 'count': scripts,
            'message': (f"{scripts} exec script call(s) ran shell commands this rollout does not "
                        f"record one by one; the shell count omits them (scripts and their output "
                        f"are in /tools)."),
        })


def _disclose_earlier_rollout(result: Dict[str, Any], base: Dict[str, Any], source: Any) -> None:
    """Say when the rollout continues another file: a resumed session can start one that holds only what follows
    (``history_base``, BACK-3119), and its earlier turns are not in this answer."""
    thread, records = base.get('thread_id'), base.get('end_ordinal_exclusive')
    if not isinstance(thread, str) or not source:
        return
    day = Path(source).parent  # sessions/YYYY/MM/DD
    found = sorted(day.parent.parent.parent.glob(f'*/*/*/rollout-*-{glob.escape(thread)}.jsonl'))
    path = to_posix(found[0]) if found else None
    note_warning(result, {
        'type': 'earlier_rollout', 'code': 'earlier_rollout', 'field': 'rollout_analysis', 'path': path,
        'message': (f"This rollout continues an earlier one: the session's first {records} records are "
                    f"{'in ' + path if path else 'in a file that was not found'}, and this answer does not cover them.")})


def _session_lookup_error(session_id: str, candidates: List[str]) -> str:
    """The error for a session id that matched no session, or several (a shared prefix)."""
    if not candidates:
        return f'Session not found: {session_id}'
    more = ', ...' if len(candidates) > 5 else ''
    return (f'Ambiguous session prefix {session_id}: matches '
            f'{", ".join(candidates[:5])}{more}; use more characters')


def _resolve_codex_home() -> Path:
    return Path.home() / '.codex'


_HELP_SYNTAX = (
    'codex://                                           # list all sessions\n'
    "codex://sessions/ --where 'session~=<term>'       # metadata filter (SQLite, fast)\n"
    "codex://sessions/ --where 'session~=<term>' --since <date>  # metadata filter scoped by date\n"
    'codex://sessions/ --match <term>                  # JSONL content search\n'
    'codex://sessions/ --match <term> --since <date>   # content search scoped by date\n'
    'codex://<UUID>                                     # session overview\n'
    'codex://<UUID> --view last                         # last agent message\n'
    'codex://<UUID> --view tokens                       # per-request token breakdown\n'
    'codex://<UUID> --view goal                         # thread goal (goals_1.sqlite)\n'
    'codex://<UUID>/messages                            # user + agent turns\n'
    'codex://<UUID>/tools                               # tool calls paired with their outputs\n'
    'codex://<UUID>/shell                               # shell commands + exit codes\n'
    'codex://<UUID>/errors                              # error/warning events\n'
    'codex://<UUID>/workflow                            # tools + shell interleaved chronologically\n'
    'codex://<UUID>/timeline                            # all events in order\n'
    'codex://<UUID>/digest                              # composed: overview + prompts + agent narrative\n'
    'codex://<UUID>/exchanges                           # each prompt paired with the agent\'s next reply\n'
    'codex://<UUID>/exchanges --detail full             # complete paired prompts and answers\n'
    'codex://<UUID>/message/<n>                         # raw JSONL record by index (0-based, negative OK)\n'
    'codex://info                                       # install paths + DB stats\n'
    'codex://history                                    # ~/.codex/history.jsonl\n'
    'codex://config                                     # ~/.codex/config.toml (secrets masked)\n'
    'codex://config --key <dotpath>                     # one config value, after masking\n'
    'codex://memories                                   # ~/.codex/memories/\n'
    'codex://memories/pipeline                          # Stage1/Stage2 memory pipeline status\n'
    'codex://rules                                      # ~/.codex/rules/*.rules\n'
    'codex://skills                                     # ~/.codex/skills/**/SKILL.md\n'
    'codex://skills/<name>                              # single skill definition\n'
    'codex://plugins                                    # installed plugin manifests\n'
    'codex://plugins/<name>                             # single plugin manifest'
)


@register_adapter('codex')
@register_renderer(CodexRenderer)
class CodexAdapter(ResourceAdapter):
    """Adapter for OpenAI Codex CLI session analysis.

    Reads from ~/.codex/state_5.sqlite (session index) and
    ~/.codex/sessions/**/*.jsonl (per-session JSONL files).
    """
    HELP_CLUSTER = 'Sessions & Docs'
    LEGACY_INIT = False
    BOUND_QUERY_CALL = True
    PARAM_SPECS = PARAM_SPECS
    RESOURCE_SPEC = ResourceSpec(name='resource', cli_default='', uri_default='', walks=False, filesystem=False)
    RESULT_TYPE = 'codex_session_overview'
    RESULT_TYPE_VARIANTS = RESULT_VARIANTS
    DEFAULT_FAIL_ON = 'none'
    FINDINGS_POLICIES = ('none',)
    LEGACY_CHECK_TRANSPORT = True

    @classmethod
    def uri_execution_facts(cls, resource):
        path = resource.partition('?')[0]
        identifier, _, sub = path.partition('/')
        if named_type(path) is not None or path in CATALOG_PATHS:  # every named resource is qualified
            return cls.execution_facts
        if not SESSION_ID_RE.match(identifier):
            return None
        kind = cls.uri_result_type(resource)
        supported = sub in VIEW_TYPES or sub.startswith('message/') or kind in ('codex_messages', 'codex_tokens', 'codex_goal')
        return cls.execution_facts if supported else None

    @staticmethod
    def uri_result_type(resource):
        from .qualification import uri_result_type
        return uri_result_type(resource)

    @classmethod
    def result_type_at(cls, params, resource):
        """The answer the resource and the selecting flags pick (the shared predictor's per-path step, BACK-2656)."""
        return selected_type(resource, params)

    @staticmethod
    def path_selection(resource):
        """What the resource path selects on its own, for the shared path-vs-view seam (BACK-2740)."""
        return path_selection(resource)

    @staticmethod
    def execution_facts(result):
        from .qualification import execution_facts
        return execution_facts(result)

    def answer_requirement_error(self, result, expected_type, prior_facts=None):
        from .qualification import answer_requirement_error
        return answer_requirement_error(self, result, expected_type, prior_facts)

    @staticmethod
    def public_diagnostic(result):
        from .qualification import execution_facts
        from ...utils.results import FailureCause
        if FailureCause.INVALID_REQUEST not in execution_facts(result).failures:
            return None
        return result.get('error') or next((item.get('message') for item in result.get('meta', {}).get('errors', [])
                                          if item.get('code') == 'invalid_request'), None)

    # The list each view returns, so --head/--tail/--range, --limit/--offset and --max-items slice it; each
    # result holds one of them. Undeclared, the router's probe found none of these names and
    # 'codex://sessions/ --head 3' said "no list to slice" over 138 sessions (BACK-1604).
    BUDGET_LIST_FIELD = ('sessions', 'entries', 'memories', 'rules', 'skills', 'plugins',
                         'messages', 'tools', 'errors', 'events', 'exchanges', 'token_turns')

    # Base paths — override with env vars for testing / SSH
    CODEX_HOME: Path = (
        Path(os.environ['REVEAL_CODEX_HOME'])
        if os.environ.get('REVEAL_CODEX_HOME')
        else _resolve_codex_home()
    )
    CODEX_DB: Path = (
        Path(os.environ['REVEAL_CODEX_DB'])
        if os.environ.get('REVEAL_CODEX_DB')
        else CODEX_HOME / 'state_5.sqlite'
    )

    def __init__(self, resource: str, query: Optional[str] = None, *, params=None):
        if resource is None or not isinstance(resource, str):
            raise TypeError(f'resource must be a string, got {type(resource).__name__}')
        self.resource = resource
        self._rollout_analysis: Optional[Dict[str, Any]] = None
        self._unrecognized: Counter[Unknown] = Counter()
        self._earlier_rollout: Dict[str, Any] = {}
        self._session_lookup: Optional[SessionLookup] = None
        self._lookup_error_message = None
        self._request_index_error = None
        self.query = query if query is not None else getattr(params, '_source_query', None)
        # Unknown keys never reach here (the binder rejects them, rule 3), and a control the selected answer does not
        # read (full outside /exchanges) is refused before construction by its declaration (rule 20, BACK-2656).
        self.query_params = bind_query(query, params)
        # A path and a selector that pick different answers (codex://UUID/tools --view messages) are refused here, as
        # every invalid request is at construction (ruling Q3).
        conflict = selection_error(resource, self.query_params)
        if conflict is not None:
            raise RequestValidationError(conflict)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _get_contract_base(self) -> Dict[str, Any]:
        return {
            'contract_version': CONTRACT_VERSION,
            'type': '',
            'source': to_posix(self.CODEX_DB),
            'source_type': 'database',
        }

    def _is_uuid(self, s: str) -> bool:
        """Return True if s looks like a Codex session UUID (or prefix)."""
        return bool(SESSION_ID_RE.match(s))

    def _session_id_from_resource(self) -> Optional[str]:
        """Extract UUID prefix from resource (before any '/')."""
        parts = self.resource.split('/', 1)
        candidate = parts[0]
        if self._is_uuid(candidate):
            return candidate
        return None

    # ------------------------------------------------------------------
    # SQLite helpers
    # ------------------------------------------------------------------

    def _find_session_row(self, session_id: str) -> Tuple[Optional[Dict[str, Any]], List[str]]:
        """Resolve the existing exact/prefix rules with read-only source evidence."""
        self._session_lookup = SessionLookup(self.CODEX_DB, session_id, connector=sqlite3.connect)
        return self._session_lookup.find()

    # ------------------------------------------------------------------
    # JSONL loading
    # ------------------------------------------------------------------

    def _load_records(self, jsonl_path: Path) -> List[Dict[str, Any]]:
        """Decode objects with measured source decisions, then retain existing normalization."""
        records: List[Dict[str, Any]] = []
        self._unrecognized = Counter()
        reader = TranscriptRecords(jsonl_path, replace_decode=True, opener=open)
        try:
            for obj in reader.records():
                unknown = codex_unknown(obj)
                if unknown:
                    self._unrecognized[unknown] += 1
                if 'type' in obj:
                    records.append(normalize_record({
                        'timestamp': obj.get('timestamp'),
                        'type': obj.get('type'),
                        'payload': obj.get('payload', {}),
                    }))
                else:
                    records.append({'timestamp': None, 'type': 'unknown', 'payload': obj})
        except (OSError, UnicodeDecodeError):
            # The reader retains the operation failure; preserve every acquired record.
            pass
        self._rollout_analysis = {
            **reader.receipt(), 'opened': reader.opened,
            'count_rule': ROLLOUT_RULE,
        }
        self._earlier_rollout = earlier_rollout(records)
        return mark_inherited(mark_rolled_back(records))

    def _find_jsonl_for_session(self, session_row: Dict[str, Any]) -> Optional[Path]:
        """Resolve the JSONL file path from the session row's rollout_path."""
        rollout_path = session_row.get('rollout_path')
        if isinstance(rollout_path, str) and rollout_path and '\x00' not in rollout_path:
            return Path(rollout_path)
        self._rollout_analysis = unavailable_rollout(rollout_path)
        return None

    # ------------------------------------------------------------------
    # Resource routing
    # ------------------------------------------------------------------

    def _is_session_list_resource(self) -> bool:
        return (
            not self.resource
            or self.resource in ('.', '', 'sessions', 'sessions/')
            or self.resource.startswith('sessions/')
        )

    _NAMED_RESOURCES = {
        'info': '_get_info',
        'history': '_get_history',
        'config': '_get_config',
        'memories': '_get_memories',
        'rules': '_get_rules',
        'skills': '_get_skills',
        'plugins': '_get_plugins',
    }

    # memories/pipeline is a sub-path of memories — routed before generic memories
    _MEMORIES_PIPELINE = 'memories/pipeline'

    def get_structure(self) -> Dict[str, Any]:
        """Route codex:// resource to the appropriate handler, then page a list answer (--limit/--offset)."""
        return page_result(self._read_structure(), self.query_params)

    def _read_structure(self) -> Dict[str, Any]:
        validate_resource(self.resource)
        self._request_index_error = None
        # Bare or sessions/ → list, search, or content search
        if self._is_session_list_resource():
            result = self._catalog_result()
            self._catalog_answer = deepcopy(result)
            return result

        # memories/pipeline — check before generic memories
        if self.resource == self._MEMORIES_PIPELINE:
            return self._get_memories_pipeline()

        # Named resources: info, history, config, memories, rules
        for prefix, method_name in self._NAMED_RESOURCES.items():
            if self.resource == prefix or self.resource.startswith(prefix + '/'):
                handler: Callable[[], Dict[str, Any]] = getattr(self, method_name)
                return handler()

        # A session id (validate_resource refused every other resource)
        return self._session_answer(self.resource.partition('/')[0])

    def _catalog_result(self) -> Dict[str, Any]:
        search = SEARCH.read(self.query_params)  # the legacy word answers with its own string query (ruling Q1)
        terms = [term for term in match_terms(MATCH.read(self.query_params)) if term]
        where = WHERE.read(self.query_params) or []
        if search or terms or where:
            since = SINCE.read(self.query_params) or ''
            until = UNTIL.read(self.query_params) or ''
        if search or terms:
            return _h_search_sessions(self.CODEX_DB, search or terms, _MATCHES.read(self.query_params),
                                      since=since, until=until)
        if where:
            return _h_filter_sessions(self.CODEX_DB, where, since=since, until=until)
        return _h_list_sessions(self.CODEX_DB)

    def _session_answer(self, session_id: str) -> Dict[str, Any]:
        if selected_type(self.resource, self.query_params) == 'codex_message':
            self._request_index_error = index_request_error(self.resource)
            if self._request_index_error is not None:
                return {**self._get_contract_base(), 'type': 'codex_message', 'session_id': session_id,
                        'error': self._request_index_error, 'scope': {'request_rejected': self._request_index_error},
                        'meta': {'warnings': [], 'errors': []}}
        result = self._handle_session(session_id)
        return attach_lookup_evidence(result, self._session_lookup)

    def _lookup_failure_result(self, session_id: str, candidates: List[str]) -> Dict[str, Any]:
        base = self._get_contract_base()
        lookup = self._session_lookup
        if lookup is not None and lookup.source_present is False:
            base.update(type='codex_not_installed', error=f'Codex DB not found: {self.CODEX_DB}')
        elif lookup is not None and lookup.failures:
            failure = lookup.failures[0]
            base.update(type='codex_error',
                        error=f"Codex session lookup incomplete ({failure['phase']}): {failure['message']}")
        else:
            base.update(type='codex_error', error=_session_lookup_error(session_id, candidates))
        self._lookup_error_message = base['error']
        return base

    def _session_view(self) -> str:
        """The session view this request selects: the path's or --view's (legacy ?last, ?tokens, ?goal), read through
        its declaration."""
        VIEW.read(self.query_params)
        return session_view(self.resource, self.query_params)

    def _handle_session(self, session_id: str) -> Dict[str, Any]:
        """Handle codex://<UUID>[/sub] requests."""
        session_row, candidates = self._find_session_row(session_id)
        if session_row is None:
            return self._lookup_failure_result(session_id, candidates)

        view = self._session_view()
        if view == 'goal':  # the goal reads its own database, before any rollout
            return self._result_goal(session_row)

        self._rollout_analysis = None
        jsonl_path = self._find_jsonl_for_session(session_row)
        records: List[Dict[str, Any]] = []
        if jsonl_path:
            records = self._load_records(jsonl_path)

        if view.startswith('message/'):
            return self._result_message(records, session_row, view[len('message/'):])
        handler = self._VIEW_RESULTS.get(view)
        if handler is not None:
            return handler(self, records, session_row)

        # Default: overview
        return self._result_overview(records, session_row)

    # ------------------------------------------------------------------
    # Session sub-results
    # ------------------------------------------------------------------

    def _base(self, result_type: str, session_row: Dict[str, Any]) -> Dict[str, Any]:
        b = self._get_contract_base()
        b['type'] = result_type
        b['session_id'] = session_row.get('id', '')
        if self._rollout_analysis is not None:
            proof = deepcopy(self._rollout_analysis)
            b.setdefault('meta', {'warnings': [], 'errors': []})['rollout_analysis'] = proof
            if proof['failed_records'] or proof['recovered_records'] or proof['failures']:
                note_warning(b, {
                    'type': 'analysis_incomplete', 'code': 'analysis_incomplete',
                    'message': (f"Codex rollout: {proof['failed_records']} non-object/invalid record(s), "
                                f"{proof['recovered_records']} decode repair(s), {len(proof['failures'])} read failure(s); "
                                'known records retained. Source decisions: JSON meta.rollout_analysis.'),
                })
            note_unrecognized(b, self._unrecognized)
            _disclose_earlier_rollout(b, self._earlier_rollout, proof.get('source'))
        return b

    def _result_overview(self, records: List[Dict[str, Any]], session_row: Dict[str, Any]) -> Dict[str, Any]:
        b = self._base('codex_session_overview', session_row)
        metrics = _analysis_get_overview(records, session_row)
        b.update(metrics)
        _disclose_unrecorded_exec_scripts(b, records)
        return b

    def _result_last(self, records: List[Dict[str, Any]], session_row: Dict[str, Any]) -> Dict[str, Any]:
        b = self._base('codex_messages', session_row)
        last_rec = get_last_agent_message(records)
        if last_rec:
            payload = last_rec.get('payload', {})
            b['messages'] = [{
                'timestamp': last_rec.get('timestamp'),
                'role': 'agent',
                'message': payload.get('message', ''),
                'phase': payload.get('phase'),
            }]
        else:
            b['messages'] = []
        b['total_turns'] = len(b['messages'])
        return b

    def _result_messages(self, records: List[Dict[str, Any]], session_row: Dict[str, Any]) -> Dict[str, Any]:
        b = self._base('codex_messages', session_row)
        turns = extract_messages(records)
        b['messages'] = turns
        b['total_turns'] = len(turns)
        return b

    def _result_tools(self, records: List[Dict[str, Any]], session_row: Dict[str, Any]) -> Dict[str, Any]:
        b = self._base('codex_tools', session_row)
        pairs = get_tool_pairs(records)
        b['tools'] = pairs
        b['total'] = len(pairs)
        return b

    def _result_errors(self, records: List[Dict[str, Any]], session_row: Dict[str, Any]) -> Dict[str, Any]:
        b = self._base('codex_errors', session_row)
        errors = _analysis_get_errors(records)
        b['errors'] = errors
        b['total'] = len(errors)
        return b

    def _result_shell(self, records: List[Dict[str, Any]], session_row: Dict[str, Any]) -> Dict[str, Any]:
        b = self._base('codex_shell', session_row)
        commands = get_shell_commands(records)
        b['shell_calls'] = commands
        b['total'] = len(commands)
        _disclose_unrecorded_exec_scripts(b, records)
        return b

    def _result_tokens(self, records: List[Dict[str, Any]], session_row: Dict[str, Any]) -> Dict[str, Any]:
        b = self._base('codex_tokens', session_row)
        turns = get_token_turns(records)
        b['token_turns'] = turns
        b['total_turns'] = len(turns)
        b['grand_total'] = get_grand_total_tokens(records)
        return b

    def _result_workflow(self, records: List[Dict[str, Any]], session_row: Dict[str, Any]) -> Dict[str, Any]:
        b = self._base('codex_workflow', session_row)
        events = _analysis_get_workflow(records)
        b['events'] = events
        b['total'] = len(events)
        return b

    def _result_timeline(self, records: List[Dict[str, Any]], session_row: Dict[str, Any]) -> Dict[str, Any]:
        b = self._base('codex_timeline', session_row)
        events = _analysis_get_timeline(records)
        b['events'] = events
        b['total'] = len(events)
        return b

    def _result_digest(self, records: List[Dict[str, Any]], session_row: Dict[str, Any]) -> Dict[str, Any]:
        """Composed readable view: overview + prompts + agent narrative in one call (BACK-943)."""
        b = self._base('codex_digest', session_row)
        overview = _analysis_get_overview(records, session_row)
        turns = extract_messages(records)
        prompts = [t for t in turns if t['role'] == 'user']
        narrative = [t for t in turns if t['role'] == 'agent']
        b.update({
            'title': overview.get('title'),
            'model': overview.get('model'),
            'duration_ms': overview.get('duration_ms'),
            'user_turns': overview.get('user_turns'),
            'agent_turns': overview.get('agent_turns'),
            'prompt_count': len(prompts),
            'prompts': prompts,
            'narrative_turn_count': len(narrative),
            'assistant_narrative': narrative,
        })
        return b

    def _result_exchanges(self, records: List[Dict[str, Any]], session_row: Dict[str, Any]) -> Dict[str, Any]:
        """Each user prompt paired with the agent's next reply (BACK-943)."""
        b = self._base('codex_exchanges', session_row)
        exchanges = _analysis_get_exchanges(records)
        b['exchange_count'] = len(exchanges)
        b['exchanges'] = exchanges
        b['full'] = DETAIL.read(self.query_params) == 'full'  # legacy ?full is --detail full: the echo stays
        return b

    def _result_message(self, records: List[Dict[str, Any]], session_row: Dict[str, Any], index_str: str) -> Dict[str, Any]:
        """Single raw JSONL record by 0-based index, negative indexing supported (BACK-943)."""
        b = self._base('codex_message', session_row)
        try:
            index = int(index_str)
        except ValueError:
            b['error'] = f"Invalid message index: {index_str!r}"
            return b
        entry = _analysis_get_message_by_index(records, index)
        if entry is None:
            b['error'] = f'No record at index {index} (session has {len(records)} records)'
            return b
        b.update(entry)
        return b

    # The answer each session view names (params.PATH_VIEWS and QUERY_VIEWS); the overview is the default, and goal
    # reads its own database before any rollout (_handle_session).
    _VIEW_RESULTS: Dict[str, Callable[..., Dict[str, Any]]] = {
        'last': _result_last, 'tokens': _result_tokens, 'messages': _result_messages,
        'tools': _result_tools, 'errors': _result_errors, 'shell': _result_shell, 'workflow': _result_workflow,
        'timeline': _result_timeline, 'digest': _result_digest, 'exchanges': _result_exchanges}

    def _result_goal(self, session_row: Dict[str, Any]) -> Dict[str, Any]:
        thread_id = session_row.get('id', '')
        result = _h_get_goal(self.CODEX_HOME, thread_id)
        # Merge session_id into result for contract consistency
        result['session_id'] = thread_id
        self._goal_answer = deepcopy(result)
        return result

    # ------------------------------------------------------------------
    # Named resource handlers
    # ------------------------------------------------------------------

    def _get_info(self) -> Dict[str, Any]:
        result = _h_get_info(self.CODEX_HOME, self.CODEX_DB)
        self._info_answer = deepcopy(result)
        return result

    def _get_history(self) -> Dict[str, Any]:
        result = _h_get_history(self.CODEX_HOME)
        self._history_answer = deepcopy(result)
        return result

    def _get_config(self) -> Dict[str, Any]:
        result = _h_get_config(self.CODEX_HOME, KEY.read(self.query_params))
        self._config_answer = deepcopy(result)
        return result

    def _get_memories(self) -> Dict[str, Any]:
        return _h_get_memories(self.CODEX_HOME)

    def _get_rules(self) -> Dict[str, Any]:
        return _h_get_rules(self.CODEX_HOME)

    def _get_skills(self) -> Dict[str, Any]:
        return _h_get_skills(self.CODEX_HOME, self.resource)

    def _get_plugins(self) -> Dict[str, Any]:
        return _h_get_plugins(self.CODEX_HOME, self.resource)

    def _get_memories_pipeline(self) -> Dict[str, Any]:
        # Current Codex keeps the pipeline (stage1_outputs) in memories_1.sqlite; older installs in the state DB.
        result = _h_get_memories_pipeline(self.CODEX_HOME, self.CODEX_DB, connector=sqlite3.connect)
        self._pipeline_answer = deepcopy(result)
        return result

    @staticmethod
    def get_schema() -> Dict[str, Any]:
        return {
            'adapter': 'codex',
            'description': 'OpenAI Codex CLI session analysis',
            'uri_syntax': 'codex://[sessions | <UUID>[/messages|tools|errors|shell|workflow|timeline|digest|exchanges|message/<n>] | info | history | config | memories[/pipeline] | rules | skills[/<name>] | plugins[/<name>]] [--where session~=TEXT | --match TEXT] [--view NAME] [--detail full] [--key DOTPATH]',
            'output_types': [
                {'type': 'codex_session_list', 'description': 'All sessions, newest first'},
                {'type': 'codex_session_overview', 'description': 'Per-session summary: turns, tool calls, tokens, duration'},
                {'type': 'codex_content_search', 'description': 'Full-text matches across session JSONL'},
                {'type': 'codex_info', 'description': 'Install paths + DB stats'},
                {'type': 'codex_history', 'description': 'Prompt history from ~/.codex/history.jsonl'},
                {'type': 'codex_config', 'description': 'Config TOML with secrets masked'},
                {'type': 'codex_memories', 'description': '~/.codex/memories/ contents'},
                {'type': 'codex_memories_pipeline', 'description': 'Stage1/Stage2 memory pipeline status'},
                {'type': 'codex_rules', 'description': '~/.codex/rules/*.rules'},
                {'type': 'codex_messages', 'description': 'User + agent turns in order'},
                {'type': 'codex_tools', 'description': 'Each tool call paired with its output'},
                {'type': 'codex_errors', 'description': 'Error and warning events, failed and aborted turns'},
                {'type': 'codex_shell', 'description': 'Shell commands with exit codes and output'},
                {'type': 'codex_tokens', 'description': 'Per-request token breakdown (one row per token_count event)'},
                {'type': 'codex_workflow', 'description': 'Tools + shell interleaved chronologically'},
                {'type': 'codex_timeline', 'description': 'Full chronological event stream'},
                {'type': 'codex_goal', 'description': 'Thread goal objective + token budget'},
                {'type': 'codex_digest', 'description': 'Composed readable view: overview + prompts + agent narrative in one call'},
                {'type': 'codex_exchanges', 'description': "Each user prompt paired with the agent's next reply"},
                {'type': 'codex_message', 'description': 'Single raw JSONL record by 0-based index (negative indexing supported)'},
                {'type': 'codex_skills', 'description': '~/.codex/skills/**/SKILL.md — list of installed skill definitions'},
                {'type': 'codex_skill', 'description': 'Single skill definition (frontmatter + full content)'},
                {'type': 'codex_plugins', 'description': '~/.codex/plugins/cache/**/.codex-plugin/plugin.json — list of installed plugins'},
                {'type': 'codex_plugin', 'description': 'Single plugin manifest'},
            ],
            'query_params': param_schema(PARAM_SPECS),
            'example_queries': [
                {'uri': 'codex://', 'description': 'List all sessions (newest first)', 'output_type': 'codex_session_list'},
                {'uri': "codex://sessions/ --where 'session~=auth-refactor'", 'description': 'Find sessions by title/first-message substring (SQLite metadata, fast)', 'output_type': 'codex_session_list'},
                {'uri': 'codex://sessions/ --match authentication', 'description': 'Full-text search across all session JSONL files', 'output_type': 'codex_content_search'},
                {'uri': 'codex://sessions/ --match authentication --since 2026-07-01', 'description': 'Full-text search scoped to sessions updated since a date', 'output_type': 'codex_content_search'},
                {'uri': 'codex://019e5cc5', 'description': 'Session overview: turns, tool calls, tokens, duration', 'output_type': 'codex_session_overview'},
                {'uri': 'codex://019e5cc5 --view last', 'description': 'Last agent message only — fast recovery pattern', 'output_type': 'codex_messages'},
                {'uri': 'codex://019e5cc5/tools', 'description': 'Each tool call paired with its output', 'output_type': 'codex_tools'},
                {'uri': 'codex://019e5cc5/digest', 'description': 'Composed readable view: overview + prompts + agent narrative — start here for "what happened in this session"', 'output_type': 'codex_digest'},
                {'uri': 'codex://019e5cc5/exchanges', 'description': "Each user prompt paired with the agent's next reply", 'output_type': 'codex_exchanges'},
                {'uri': 'codex://019e5cc5/message/-1', 'description': 'Last raw JSONL record (negative index)', 'output_type': 'codex_message'},
                {'uri': 'codex://info', 'description': 'Install paths and DB stats', 'output_type': 'codex_info'},
                {'uri': 'codex://config --key model', 'description': 'Extract a specific config value (dot-notation, applied after secret masking)', 'output_type': 'codex_config'},
                {'uri': 'codex://skills', 'description': 'List all installed skill definitions', 'output_type': 'codex_skills'},
                {'uri': 'codex://skills/openai-docs', 'description': 'Read a specific skill definition', 'output_type': 'codex_skill'},
                {'uri': 'codex://plugins', 'description': 'List all installed plugins', 'output_type': 'codex_plugins'},
            ],
            'notes': [
                'Reads OpenAI Codex CLI sessions from ~/.codex/ (SQLite session index + per-session JSONL).',
                "Session UUIDs may be given by prefix; codex://sessions/ supports both a metadata filter (--where 'session~=TEXT') and a content search (--match TEXT), scoped further by --since/--until.",
                'reveal codex [RESOURCE] takes the same flags as the codex:// URI. The legacy words ?filter, ?search, ?full, ?last, ?tokens and ?goal exit 2 naming their replacement.',
                'codex://config masks secrets before display.',
                '?search= and ?content= were renamed to ?filter= and ?search= respectively to align with claude://\'s established meaning (search = content, filter = name/metadata match). The old names are not aliased: a query using them exits 2 as an unsupported control.',
            ],
        }

    @staticmethod
    def get_help() -> Dict[str, Any]:
        return {
            'name': 'codex',
            'description': 'Navigate and analyze OpenAI Codex CLI sessions — SQLite-backed session index + per-session JSONL analysis',
            'syntax': _HELP_SYNTAX,
            'epilog': (
                'Examples:\n'
                "  reveal codex sessions --where 'session~=auth' --limit 10\n"
                '  reveal codex sessions --match auth --since 2026-07-01\n'
                '  reveal codex 019e5cc5 --view last\n'
                '  reveal codex 019e5cc5/exchanges --detail full\n'
                '  reveal codex config --key model\n'
                'The URI takes the same flags; a session view is its path or --view NAME:\n'
                '  reveal codex://019e5cc5 --view tools\n'
                'Legacy ?filter, ?search, ?full, ?last, ?tokens and ?goal exit 2 naming their replacement.'
            ),
            'examples': [
                {'uri': 'codex://', 'description': 'List all sessions (newest first)'},
                {'uri': "codex://sessions/ --where 'session~=auth-refactor'", 'description': 'Find sessions by title/first-message substring (SQLite metadata, fast)'},
                {'uri': "codex://sessions/ --where 'session~=auth-refactor' --since 2026-07-01", 'description': 'Metadata filter scoped to sessions updated since a date'},
                {'uri': 'codex://sessions/ --match authentication', 'description': 'Full-text search across all session JSONL files'},
                {'uri': 'codex://sessions/ --match authentication --since 2026-07-01', 'description': 'Full-text search scoped to sessions updated since a date'},
                {'uri': 'codex://019e5cc5', 'description': 'Session overview: turns, tool calls, tokens, duration'},
                {'uri': 'codex://019e5cc5 --view last', 'description': 'Last agent message only — fast recovery pattern'},
                {'uri': 'codex://019e5cc5 --view tokens', 'description': 'Per-request token breakdown (input/output/cached/reasoning)'},
                {'uri': 'codex://019e5cc5 --view goal', 'description': 'Thread goal objective + token budget (goals_1.sqlite)'},
                {'uri': 'codex://019e5cc5/messages', 'description': 'All user and agent turns in order'},
                {'uri': 'codex://019e5cc5/tools', 'description': 'Paired function_call + output events'},
                {'uri': 'codex://019e5cc5/shell', 'description': 'Shell commands with exit codes and output'},
                {'uri': 'codex://019e5cc5/errors', 'description': 'Errors and warnings from the session'},
                {'uri': 'codex://019e5cc5/workflow', 'description': 'Tools + shell interleaved chronologically'},
                {'uri': 'codex://019e5cc5/timeline', 'description': 'Full chronological event stream'},
                {'uri': 'codex://019e5cc5/digest', 'description': 'Composed readable view: overview + prompts + agent narrative in one call'},
                {'uri': 'codex://019e5cc5/exchanges', 'description': "Each user prompt paired with the agent's next reply"},
                {'uri': 'codex://019e5cc5/message/-1', 'description': 'Last raw JSONL record (negative index)'},
                {'uri': 'codex://info', 'description': 'Install paths and DB stats'},
                {'uri': 'codex://history', 'description': 'Prompt history from ~/.codex/history.jsonl'},
                {'uri': 'codex://config', 'description': 'Config TOML (secrets masked)'},
                {'uri': 'codex://config --key model', 'description': 'Extract a specific config value (dot-notation, applied after masking)'},
                {'uri': 'codex://memories/pipeline', 'description': 'Stage1/Stage2 memory pipeline status'},
                {'uri': 'codex://skills', 'description': 'List all installed skill definitions (~/.codex/skills/**/SKILL.md)'},
                {'uri': 'codex://skills/openai-docs', 'description': 'Read a specific skill definition'},
                {'uri': 'codex://plugins', 'description': 'List all installed plugins'},
                {'uri': 'codex://plugins/openai-templates', 'description': 'Read a specific plugin manifest'},
            ],
            'features': [
                'Skills and plugins browsing — parity with claude://agents, claude://hooks (BACK-946)',
                'Digest view — composed overview + prompts + agent narrative in one call (BACK-943)',
                'Exchanges view — each user prompt paired with the agent\'s next reply (BACK-943)',
                'Single-record access by raw JSONL index, negative indexing supported (BACK-943)',
                'SQLite-backed session listing (fast, no JSONL scan needed for list/search)',
                'UUID prefix lookup — a unique prefix of 7+ hex chars instead of the full UUID',
                'Per-request token breakdown with input/output/reasoning/cached split',
                'Full-text JSONL content search across all sessions',
                'Shell command tracking with exit codes, output, and duration',
                'Tool call pairing (function_call + function_call_output)',
                'Chronological workflow view — tools + shell interleaved by timestamp',
                'Full timeline — all event types in session order',
                'Thread goal tracking (goals_1.sqlite) — objective + token budget',
                'Memory pipeline status — Stage1/Stage2 consolidation from stage1_outputs',
                'Reasoning block count (content encrypted — only count shown)',
                'Memory citations in agent_message turns',
                'Config TOML with secret masking',
            ],
            'notes': [
                'Sessions stored in ~/.codex/sessions/ as per-session JSONL files',
                'SQLite index at ~/.codex/state_5.sqlite — most queries start here',
                'UUID prefix: a unique 7+ hex-char prefix identifies a session; an ambiguous one is an error listing the matches',
                'The list shows user threads and counts sub-agent threads; each reads by its id',
                'Override paths: REVEAL_CODEX_HOME, REVEAL_CODEX_DB env vars',
                'token_count events give per-request token deltas from the API',
            ],
            'output_formats': ['text', 'json'],
            'see_also': [
                'reveal help://adapters - All available adapters',
            ],
        }
