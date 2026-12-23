"""Claude Code conversation adapter implementation."""
from reveal.utils.path_utils import to_posix

import logging
import os
import sys
from collections import Counter
from pathlib import Path

from reveal.reveal_types import CONTRACT_VERSION

from .resources import (_parse_session_identifier, _SHORT_UUID_RE)

logger = logging.getLogger(__name__)
from typing import Dict, List, Any, Optional

from ..base import ResourceAdapter, Stability, register_adapter, register_renderer
from .renderer import ClaudeRenderer
from ...utils.query_parser import ResourceSpec, param_schema
from ...errors import RequestValidationError
from ...utils.results import ResultBuilder, note_warning
from .params import PARAM_SPECS, bind_query, bind_request
from .workflow_selection import select_workflow_result, remember_workflow_selection, MATCH_RULE
from ...utils.match_terms import holds_all, match_terms
from .discovery import ConversationDiscovery, TranscriptNotFoundError, first_timestamp as _first_timestamp
from .handlers.sessions import (
    list_sessions as _h_list_sessions,
    search_sessions as _h_search_sessions,
    track_file_sessions as _h_track_file_sessions,
    get_chain as _h_get_chain,
)
from .handlers.post_process import (
    _post_process_workflow,
    _post_process_search_results,
    _post_process_history,
    _post_process_session_list,
    _post_process_messages,
    _post_process_message_range,
)
from .handlers.system import (
    get_history as _h_get_history,
    get_settings as _h_get_settings,
    get_info as _h_get_info,
    get_config as _h_get_config,
)
from .handlers.workspace import (
    get_plans as _h_get_plans,
    get_memory as _h_get_memory,
    get_agents as _h_get_agents,
    get_hooks as _h_get_hooks,
)
from ..agent_formats import Unknown, note_unrecognized
from .analysis.normalize import normalized
from .analysis import (
    extract_all_tool_results,
    get_tool_calls,
    get_all_tools,
    get_errors,
    get_timeline,
    get_overview,
    get_summary,
    filter_by_role,
    get_human_prompts,
    get_message,
    get_thinking_blocks,
    search_messages,
    get_messages,
    calculate_tool_success_rate,
    get_files_touched,
    get_workflow,
    get_context_changes,
    get_token_breakdown,
    get_session_agents,
    get_message_range,
    get_digest,
    get_exchanges,
)


from .schema import (
    _SCHEMA_CLI_FLAGS,
    _SCHEMA_ELEMENTS,
    _SCHEMA_OUTPUT_TYPES,
    _SCHEMA_EXAMPLE_QUERIES,
    _SCHEMA_NOTES,
)


def _resolve_claude_home_dir() -> Path:
    """Return the ~/.claude config directory, checking platform-specific locations.

    Search order:
    1. ``~/.claude`` (standard on Linux, macOS, and Windows)
    2. ``%APPDATA%\\Claude`` (Windows fallback for non-standard installs)

    Returns the primary path even when it doesn't exist so callers get a
    consistent, actionable path in error messages.
    """
    primary = Path.home() / '.claude'
    if primary.exists():
        return primary
    if sys.platform == 'win32':
        appdata = os.environ.get('APPDATA', '')
        if appdata:
            alt = Path(appdata) / 'Claude'
            if alt.exists():
                return alt
    return primary


def _resolve_claude_projects_dir() -> Path:
    """Return the Claude sessions directory, checking platform-specific locations.

    Search order:
    1. ``~/.claude/projects`` (standard on Linux, macOS, and Windows)
    2. ``%APPDATA%\\Claude\\projects`` (Windows fallback for non-standard installs)

    Returns the primary path even when it doesn't exist so callers get a
    consistent, actionable path in error messages.
    """
    primary = _resolve_claude_home_dir() / 'projects'
    if primary.exists():
        return primary
    if sys.platform == 'win32':
        appdata = os.environ.get('APPDATA', '')
        if appdata:
            alt = Path(appdata) / 'Claude' / 'projects'
            if alt.exists():
                return alt
    return primary


_HELP_EXAMPLES: List[Dict[str, str]] = [
    {
        'uri': 'claude://session/2627362f-6f72-45e1-b7bb-d5a61519a388',
        'description': 'Session overview (messages, tools, duration) — session name is the UUID directory name under ~/.claude/projects/<project>/ (or a friendly name if using a session-naming layer)'
    },
    {
        'uri': 'claude://session/infernal-earth-0118/workflow',
        'description': 'Chronological sequence of tool operations'
    },
    {
        'uri': 'claude://session/infernal-earth-0118/files',
        'description': 'All files read, written, or edited'
    },
    {
        'uri': 'claude://session/infernal-earth-0118/tools',
        'description': 'All tool usage with success rates'
    },
    {
        'uri': 'claude://session/infernal-earth-0118 --errors',
        'description': 'Find errors with context'
    },
    {
        'uri': 'claude://session/infernal-earth-0118/context',
        'description': 'Track directory and branch changes'
    },
    {
        'uri': 'claude://session/infernal-earth-0118/thinking',
        'description': 'Extract all thinking blocks with token estimates'
    },
    {
        'uri': 'claude://session/infernal-earth-0118 --tools Bash',
        'description': 'Filter to specific tool calls'
    },
    {
        'uri': 'claude://session/infernal-earth-0118/messages',
        'description': 'All assistant narrative turns (text only) — best resource for reading what was said'
    },
    {
        'uri': 'claude://session/infernal-earth-0118/prompts',
        'description': 'Human-typed prompts only (excludes tool-result wrapper messages)'
    },
    {
        'uri': 'claude://session/infernal-earth-0118/exchanges',
        'description': 'Each human prompt paired with the assistant\'s final text answer to it — "what was asked, what did it finally say" per turn, without the tool and thinking turns in between'
    },
    {
        'uri': 'claude://session/infernal-earth-0118/digest',
        'description': 'Composed readable view: overview + human prompts + assistant narrative in one call — start here for "what happened in this session"'
    },
    {
        'uri': 'claude://session/infernal-earth-0118/prompts --detail raw',
        'description': 'Raw role=user records, unfiltered: initial prompts + tool-result turns — bulk forensic scan, prefer /prompts for reading intent'
    },
    {
        'uri': 'claude://session/infernal-earth-0118/messages --detail raw',
        'description': 'Raw role=assistant records, unfiltered: text, thinking, tool_use, tool_result blocks — bulk forensic scan (e.g. exact tool arguments), prefer /messages for reading intent'
    },
    {
        'uri': 'claude://session/infernal-earth-0118/message/5',
        'description': 'Read a specific message by index'
    },
    {
        'uri': 'claude://session/infernal-earth-0118/message/-1',
        'description': 'Read the last message (negative index supported)'
    },
    {
        'uri': 'claude://session/infernal-earth-0118/messages --limit 1 --sort=-message_index',
        'description': 'Show last assistant turn — fast session recovery'
    },
    {
        'uri': 'claude://session/infernal-earth-0118/messages --limit 3 --sort=-message_index',
        'description': 'Show latest 3 assistant turns, latest-first'
    },
    {
        'uri': 'claude://session/infernal-earth-0118 --match verify',
        'description': 'Search all content (text, thinking, tool inputs) for a term'
    },
    {
        'uri': "claude://sessions/ --match validate_token",
        'description': 'Cross-session content search — find sessions mentioning a term (20 by default)'
    },
    {
        'uri': "claude://sessions/ --since 2026-03-01 --match auth",
        'description': 'Cross-session search scoped to recent sessions (?since= reduces scan time)'
    },
    {
        'uri': 'claude://info',
        'description': 'Diagnostic: where are all my Claude Code data files?'
    },
    {
        'uri': 'claude://settings',
        'description': 'Claude Code settings: model, permissions, timeout, hooks'
    },
    {
        'uri': "claude://settings --key permissions.additionalDirectories",
        'description': 'Extract a specific nested settings value'
    },
    {
        'uri': 'claude://history',
        'description': 'Recent prompt history — last 50 prompts across all projects'
    },
    {
        'uri': "claude://history --match validate_token",
        'description': 'Find prompts mentioning a term'
    },
    {
        'uri': 'claude://plans',
        'description': 'List all saved implementation plans (~/.claude/plans/)'
    },
    {
        'uri': 'claude://plans/gentle-foraging-candy',
        'description': 'Read a specific plan by name'
    },
    {
        'uri': "claude://plans --match token",
        'description': 'Search across all plan content for a term'
    },
    {
        'uri': 'claude://config',
        'description': 'Per-install config: project count, MCP servers, feature flags'
    },
    {
        'uri': "claude://config --key installMethod",
        'description': 'Extract a specific config value (dot-notation path)'
    },
    {
        'uri': 'claude://memory',
        'description': 'All memory files across projects (~/.claude/projects/*/memory/)'
    },
    {
        'uri': "claude://memory --match feedback",
        'description': 'Search memory file content across all projects'
    },
    {
        'uri': 'claude://agents',
        'description': 'List all agent definitions (~/.claude/agents/)'
    },
    {
        'uri': 'claude://agents/reveal-codereview',
        'description': 'Read a specific agent definition'
    },
    {
        'uri': 'claude://hooks',
        'description': 'List all hook event types and scripts (~/.claude/hooks/)'
    },
]

_HELP_WORKFLOWS: List[Dict[str, Any]] = [
    {
        'name': 'Post-Session Review',
        'scenario': 'Understand what happened in a completed session',
        'steps': [
            'reveal claude://session/session-name',
            'reveal claude://session/session-name --detail summary',
            'reveal claude://session/session-name/tools'
        ]
    },
    {
        'name': 'Debug Failed Session',
        'scenario': 'Find why a session failed',
        'steps': [
            'reveal claude://session/failed-build --errors',
            'reveal claude://session/failed-build/message/67',
            'reveal claude://session/failed-build --tools Bash'
        ]
    },
    {
        'name': 'Token Optimization',
        'scenario': 'Identify token waste',
        'steps': [
            'reveal claude://session/current --detail summary',
            'reveal claude://session/current/thinking',
            'reveal claude://session/current --tools Read'
        ]
    },
    {
        'name': 'Read Session Content',
        'scenario': 'Extract the prompt and findings from a session',
        'steps': [
            'reveal claude://session/session-name/prompts',
            'reveal claude://session/session-name/messages',
            'reveal claude://session/session-name/thinking',
        ]
    },
    {
        'name': 'Prompt Comparison',
        'scenario': 'Compare what two sessions found on the same codebase',
        'steps': [
            'reveal claude://session/session-a/prompts',
            'reveal claude://session/session-b/prompts',
            'reveal claude://session/session-a --match <finding>',
            'reveal claude://session/session-b --match <finding>',
        ]
    },
    {
        'name': 'Browse Claude Setup',
        'scenario': 'Audit your Claude Code install: MCP servers, agents, hooks, memory',
        'steps': [
            'reveal claude://info',
            'reveal claude://config',
            'reveal claude://agents',
            'reveal claude://hooks',
            'reveal claude://memory',
        ]
    }
]


@register_adapter('claude')
@register_renderer(ClaudeRenderer)
class ClaudeAdapter(ResourceAdapter):
    """Adapter for Claude Code conversation analysis.

    Provides progressive disclosure for Claude Code sessions:
    - Session overview with metrics
    - Message filtering (prompts/messages/thinking/tools)
    - Tool usage analytics
    - Error detection
    - Token usage estimates
    """
    HELP_CLUSTER = 'Sessions & Docs'
    LEGACY_INIT = False
    BOUND_QUERY_CALL = True
    PARAM_SPECS = PARAM_SPECS
    RESOURCE_SPEC = ResourceSpec(name='resource', walks=False, filesystem=False)
    RESULT_TYPE = 'claude_session_overview'
    RESULT_TYPE_VARIANTS = {'claude_plan': ('claude_plans',), 'claude_agent': ('claude_agents',)}
    DEFAULT_FAIL_ON = 'none'
    FINDINGS_POLICIES = ('none',)
    LEGACY_CHECK_TRANSPORT = True
    CLI_PRESENTATION_FLAGS = ('with_stats',)

    @classmethod
    def uri_execution_facts(cls, resource):
        # Every structure resource is now qualified, including authored scope rejection.
        # Element, batch, stdin and check transports retain the shared router's exclusions.
        return cls.execution_facts

    @staticmethod
    def result_type_at(params, resource):
        from .qualification import predicted_result_type
        return predicted_result_type(resource, params=params)

    @staticmethod
    def path_selection(resource):
        from .controls import path_selection
        return path_selection(resource)

    @staticmethod
    def uri_result_type(resource):
        from .qualification import uri_result_type
        return uri_result_type(resource)

    @staticmethod
    def execution_facts(result):
        from .qualification import execution_facts
        return execution_facts(result)

    def answer_requirement_error(self, result, expected_type, prior_facts=None):
        from .qualification import answer_requirement_error
        return answer_requirement_error(self, result, expected_type, prior_facts)

    @classmethod
    def validate_original_request(cls, params, resource):
        # The URI's own controls validate before API overrides, so an override cannot hide an invalid original
        # request (BACK-2617): applicability by the shared check and declarations, then Claude's own checks.
        from ...utils.query_binding import reject_unread_controls
        reject_unread_controls(PARAM_SPECS, params, lambda: cls.result_type_at(params, resource))
        bind_query(None, params, resource)

    @classmethod
    def validate_request_at(cls, params, resource, args):
        from .controls import validate_display_scope
        from .pagination import validate_page_display_args
        from .resources import operation_type
        effective, runtime = bind_request(None, params, resource)
        validate_display_scope(args, operation_type(effective, runtime))
        validate_page_display_args(runtime, args)

    @staticmethod
    def public_diagnostic(result: Dict[str, Any]) -> Optional[str]:
        kind = result.get('type')
        if not isinstance(kind, str):
            return None
        fields = {'claude_history': ('history_analysis', 'request_absent'),
                  'claude_settings': ('installation_analysis', 'request_rejected'),
                  'claude_config': ('installation_analysis', 'request_rejected'),
                  **dict.fromkeys(('claude_plan', 'claude_agent', 'claude_plans', 'claude_agents', 'claude_memory', 'claude_hooks'),
                                  ('workspace_analysis', 'request_rejected'))}.get(kind)
        if fields is None:
            return None
        name, flag = fields
        proof = result.get('meta', {}).get(name, {})
        error = result.get('error')
        if proof.get(flag) and isinstance(error, str):
            return error
        return None

    # --since/--until reach every claude:// view as ?since=/?until= (BACK-1549). The
    # session list and history read them in post_process from args, which nothing
    # declared, so the router also printed "--since has no effect on claude://".
    CLI_QUERY_FLAGS = {'since': 'since={value}', 'until': 'until={value}'}

    STABILITY = Stability.PROJECT
    BUDGET_LIST_FIELD = 'results'

    def text_row_caps(self, result: Dict[str, Any]) -> Dict[str, Optional[int]]:
        """Each answer's row list (``PAGE_SPECS``), declared with no default text cap: the text prints every row as
        before, and ``--max-items N`` cuts it (BACK-2670; it cut only ``results``, which the budget owns)."""
        from .pagination import PAGE_SPECS
        result_type = str(result.get('type'))
        if result_type == 'claude_files':  # its text prints per-file counts, not the operations list: nothing to cut
            return {}
        field = PAGE_SPECS.get(result_type, (None,))[0]
        if field is None or field == self.BUDGET_LIST_FIELD:
            return {}
        return {field: None}

    # ~/.claude/ config directory — all non-session resources (settings, plans, history, etc.)
    # Override with REVEAL_CLAUDE_HOME env var.
    CLAUDE_HOME: Path = Path(os.environ['REVEAL_CLAUDE_HOME']) if os.environ.get('REVEAL_CLAUDE_HOME') else _resolve_claude_home_dir()

    # ~/.claude.json — per-install config file (MCP servers, feature flags).
    # Separate from CLAUDE_HOME; lives in the user's home directory on all platforms.
    # When REVEAL_CLAUDE_HOME is set, derives from its parent directory automatically
    # so a single override covers the whole user's Claude install (common for SSH).
    # Override explicitly with REVEAL_CLAUDE_JSON for non-standard layouts.
    CLAUDE_JSON: Path = (
        Path(os.environ['REVEAL_CLAUDE_JSON']) if os.environ.get('REVEAL_CLAUDE_JSON')
        else CLAUDE_HOME.parent / '.claude.json' if os.environ.get('REVEAL_CLAUDE_HOME')
        else Path.home() / '.claude.json'
    )

    # ~/.claude/projects/ — session JSONL files, one subdirectory per project.
    # When REVEAL_CLAUDE_HOME is set, derives from it automatically (CLAUDE_HOME / 'projects')
    # so a single override covers the whole install (common for SSH).
    # Override explicitly with REVEAL_CLAUDE_DIR for non-standard layouts.
    CONVERSATION_BASE: Path = (
        Path(os.environ['REVEAL_CLAUDE_DIR']) if os.environ.get('REVEAL_CLAUDE_DIR')
        else CLAUDE_HOME / 'projects' if os.environ.get('REVEAL_CLAUDE_HOME')
        else _resolve_claude_projects_dir()
    )

    # ~/.claude/plans/ — saved implementation plans (markdown files).
    PLANS_DIR: Path = CLAUDE_HOME / 'plans'

    # ~/.claude/agents/ — custom agent definitions (markdown files).
    AGENTS_DIR: Path = CLAUDE_HOME / 'agents'

    # ~/.claude/hooks/ — hook scripts keyed by event type.
    HOOKS_DIR: Path = CLAUDE_HOME / 'hooks'

    # Named session directories with README frontmatter (chain traversal via ?chain).
    # Set REVEAL_SESSIONS_DIR env var to enable; not required for standard usage.
    SESSIONS_DIR: Optional[Path] = Path(os.environ.get('REVEAL_SESSIONS_DIR', '')) if os.environ.get('REVEAL_SESSIONS_DIR') else None

    def __init__(self, resource: str, query: Optional[str] = None, *, params=None):
        """Initialize Claude adapter.

        Args:
            resource: Resource path (e.g., 'session/infernal-earth-0118')
            query: Optional query string (e.g., 'summary', 'errors', 'tools=Bash')

        Supports composite queries:
            - ?tools=Bash&errors - Bash tool calls that resulted in errors
            - ?tools=Bash&contains=reveal - Bash calls containing 'reveal'
            - ?errors&contains=traceback - Errors containing 'traceback'
        """
        if resource is None or not isinstance(resource, str):
            raise TypeError(f"resource must be a string, got {type(resource).__name__}")
        self.resource = resource
        self.query = query if query is not None else getattr(params, '_source_query', None)
        self.resource, self.query_params = bind_request(query, params, resource)
        self.session_name = self._parse_session_name(self.resource) or "unknown"
        self.conversation_path: Optional[Path] = None
        self.messages: Optional[List[Dict]] = None  # Lazy load
        self._transcript_analysis: Optional[Dict[str, Any]] = None
        self._unrecognized: Counter[Unknown] = Counter()
        self._conversation_lookup: Optional[ConversationDiscovery] = None
        self._refresh_conversation()

    def reconfigure_base_path(self, path: Path) -> None:
        """Update all Claude install paths derived from the given projects directory.

        Called when --base-path is provided after initial construction. Derives
        CLAUDE_HOME and CLAUDE_JSON from path.parent so that a single flag covers
        the entire Claude install (history, config, plans, hooks, sessions).

        Derivation:
            CONVERSATION_BASE = path                     (~/.claude/projects/)
            CLAUDE_HOME       = path.parent              (~/.claude/)
            CLAUDE_JSON       = path.parent.parent / '.claude.json'  (~/.claude.json)
            PLANS_DIR         = path.parent / 'plans'
            AGENTS_DIR        = path.parent / 'agents'
            HOOKS_DIR         = path.parent / 'hooks'

        Raises:
            ValueError: If path looks like a session directory (contains .jsonl files
                directly) rather than the projects directory.
        """
        if path.exists():
            # Auto-detect: if path is a .claude home (has a projects/ subdir), configure from there.
            projects_subdir = path / 'projects'
            if projects_subdir.is_dir():
                path = projects_subdir
            elif next(path.glob('*.jsonl'), None) is not None:
                raise RequestValidationError(
                    f"--base-path looks like a session directory (contains .jsonl files directly).\n"
                    f"If pointing to a .claude home, use REVEAL_CLAUDE_HOME instead:\n"
                    f"  REVEAL_CLAUDE_HOME={path.parent} reveal 'claude://...'  # .claude home\n"
                    f"  --base-path {path.parent}                               # projects/ parent"
                )
        self.CONVERSATION_BASE = path
        self.CLAUDE_HOME = path.parent
        self.CLAUDE_JSON = path.parent.parent / '.claude.json'
        self.PLANS_DIR = path.parent / 'plans'
        self.AGENTS_DIR = path.parent / 'agents'
        self.HOOKS_DIR = path.parent / 'hooks'
        self._refresh_conversation()

    def _refresh_conversation(self):
        self.messages = None
        self._transcript_analysis = None
        self._workflow_selection = None
        self.conversation_path = None
        self._conversation_lookup = None
        self._other_transcripts = []
        namespace = (self._is_session_list_resource() or self.resource == 'search'
                     or self.resource.startswith('search/') or '/chain' in self.resource
                     or self._resolve_resource_handler() is not None)
        if not namespace:
            self.conversation_path = self._find_conversation()

    def _get_contract_base(self) -> Dict[str, Any]:
        """Build the shared envelope; each view supplies its own type and observations."""
        result: Dict[str, Any] = dict(ResultBuilder.create(
            '', to_posix(self.conversation_path) if self.conversation_path else '',
            source_type='file', contract_version=CONTRACT_VERSION))
        if self.query_params.get('detail') in ('full', 'raw'):
            result['full'] = True
        proof = getattr(self, '_transcript_analysis', None)
        if proof is not None:
            self._attach_transcript_evidence(result, proof)
            note_unrecognized(result, self._unrecognized)
        return result

    def _attach_transcript_evidence(self, result, proof):
        result['meta']['transcript_analysis'] = dict(proof)
        reasons = []
        if proof['failed_records']:
            reasons.append(f"{proof['failed_records']} nonblank JSONL record(s) could not be decoded as objects")
        lookup = getattr(self, '_conversation_lookup', None)
        if lookup is not None:
            result['meta']['transcript_selection'] = lookup.receipt()
            if lookup.failures:
                reasons.append(f"{len(lookup.failures)} transcript lookup/selection input operation(s) failed")
            if lookup.recoveries:
                note_warning(result, {
                    'type': 'source_recovered', 'code': 'source_recovered', 'field': 'transcript_selection',
                    'message': (f"{len(lookup.recoveries)} timestamp-prefix decoding recovery operation(s); "
                                'required timestamp fields were unchanged. Decisions: JSON meta.transcript_selection.'),
                })
        if reasons:
            note_warning(result, {
                'type': 'analysis_incomplete', 'code': 'analysis_incomplete',
                'message': ('; '.join(reasons) + f"; counts cover {proof['analyzed_records']} decoded object records. "
                            'Source decisions: JSON meta.transcript_analysis and meta.transcript_selection.'),
            })

    def _parse_session_name(self, resource: str) -> str:
        """Extract session name from URI resource string.

        Delegates to the module-level _parse_session_identifier so that all
        recognized session shapes stay in one place (BACK-358).
        """
        return _parse_session_identifier(resource)[0]

    def _find_conversation(self) -> Optional[Path]:
        """Resolve the existing named, exact UUID, suffix and short-prefix priorities."""
        self._conversation_lookup = ConversationDiscovery(
            self.CONVERSATION_BASE, self.session_name,
            lambda path, failures, recoveries: _first_timestamp(path, errors_out=failures, recovered_out=recoveries),
            bool(_SHORT_UUID_RE.fullmatch(self.session_name)))
        found = self._conversation_lookup.find()
        self._other_transcripts = self._conversation_lookup.other_transcripts
        return found

    def _get_chain(self) -> Dict[str, Any]:
        return _h_get_chain(self.resource, self.session_name, self.SESSIONS_DIR, self._get_contract_base())

    def _load_messages(self) -> List[Dict]:
        """Load and parse conversation JSONL.

        Returns:
            List of message dictionaries

        Raises:
            FileNotFoundError: If conversation file not found
        """
        if self.messages is not None:
            return self.messages

        if not self.conversation_path or not self.conversation_path.exists():
            lookup = getattr(self, '_conversation_lookup', None)
            if lookup is not None and lookup.failures:
                raise lookup.failures[0][1]
            missing = TranscriptNotFoundError if self.conversation_path is None else FileNotFoundError
            raise missing(f"Conversation not found for session: {self.session_name}")

        from .analysis.records import TranscriptRecords
        reader = TranscriptRecords(self.conversation_path)
        self._unrecognized = Counter()
        messages = normalized(reader.records(), self._unrecognized)
        self._transcript_analysis = reader.record_proof()
        self.messages = messages
        return messages

    def _has_query_flag(self, name: str) -> bool:
        """True when query is bare ?name or has ?name=value."""
        return self.query_params.get(name) is not None

    def _resolve_tail_count(self) -> int:
        return int(self.query_params['tail'])  # legacy last binds as tail (bare or zero last is tail=1)

    def _route_by_query(self, messages: List[Dict], conversation_path_str: str,
                        contract_base: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Route to handler by query parameter. Returns None if no query matches."""
        if self._has_query_flag('summary'):
            return get_summary(messages, self.session_name, conversation_path_str, contract_base)
        if self._has_query_flag('digest'):
            return get_digest(messages, self.session_name, conversation_path_str, contract_base)
        if self._has_query_flag('timeline'):
            return get_timeline(messages, self.session_name, contract_base)
        if self._has_query_flag('errors'):
            return get_errors(messages, self.session_name, contract_base)
        if self._has_query_flag('tokens'):
            return get_token_breakdown(messages, self.session_name, contract_base)
        if 'tools' in self.query_params:
            return get_tool_calls(messages, self.query_params['tools'], self.session_name, contract_base)
        if 'search' in self.query_params:
            return search_messages(messages, self.query_params['search'], self.session_name, contract_base)
        # ?tail=N (or its other spelling ?last=N; bare ?last is ?tail=1): the last N turns
        if self.query_params.get('tail') is not None:
            tail = self._resolve_tail_count()
            result = get_messages(messages, self.session_name, contract_base)
            turns = result.get('messages', [])
            total = len(turns)
            result['messages'] = turns[-tail:] if 0 < tail < total else ([] if tail == 0 else turns)
            result['total_turns'] = total
            if tail < total:
                result['tail_of'] = total
            return result
        return None

    def _route_by_resource(self, messages: List[Dict], conversation_path_str: str,
                           contract_base: Dict[str, Any]) -> Dict[str, Any]:
        """Route to handler by resource path segment."""
        # Structural sub-resources: distinct data shapes, not overview filters.
        # No query-param alias (?thinking, ?workflow, …) — by design (BACK-352).
        # Contrast with /errors, /summary, /timeline, /tokens below, which ARE
        # aliases for query-param views added in BACK-270.
        if '/thinking' in self.resource:
            return get_thinking_blocks(messages, self.session_name, contract_base)
        if '/tools' in self.resource:
            return get_all_tools(messages, self.session_name, contract_base)
        if '/files' in self.resource:
            include_patches = str(self.query_params.get('patches', False)).lower() == 'true'
            return get_files_touched(messages, self.session_name, contract_base, include_patches=include_patches)
        if '/workflow' in self.resource:
            result = select_workflow_result(get_workflow(messages, self.session_name, contract_base), self.query_params)
            return remember_workflow_selection(self, result)
        if '/agents' in self.resource:
            return get_session_agents(messages, self.session_name, contract_base)
        if '/context' in self.resource:
            return get_context_changes(messages, self.session_name, contract_base)
        if '/prompts' in self.resource:
            # ?raw reaches parity with the old standalone /user element (removed):
            # every role=user record unfiltered, tool-result wrapper turns included,
            # not narrowed to real prompts. Bulk forensic scanning, not narrative
            # reading — use plain /prompts for "what did the human ask."
            if 'raw' in self.query_params:
                return filter_by_role(messages, 'user', self.session_name, contract_base)
            return get_human_prompts(messages, self.session_name, contract_base)
        if '/exchanges' in self.resource:
            result = get_exchanges(messages, self.session_name, contract_base)
            result['full'] = 'full' in self.query_params
            return result
        # Path aliases for query-routed views (BACK-270): /errors, /summary, /timeline, /tokens, /digest
        if '/errors' in self.resource:
            return get_errors(messages, self.session_name, contract_base)
        if '/summary' in self.resource:
            return get_summary(messages, self.session_name, conversation_path_str, contract_base)
        if '/digest' in self.resource:
            return get_digest(messages, self.session_name, conversation_path_str, contract_base)
        if '/timeline' in self.resource:
            return get_timeline(messages, self.session_name, contract_base)
        if '/tokens' in self.resource:
            return get_token_breakdown(messages, self.session_name, contract_base)
        if '/message/' in self.resource:
            return self._get_indexed_message(messages, contract_base)
        if self.resource.endswith('/message'):
            result = get_message_range(messages, self.session_name, contract_base)
            result['full'] = 'full' in self.query_params
            return result
        if '/messages' in self.resource:
            # ?raw reaches parity with the old standalone /assistant element
            # (removed): every role=assistant record unfiltered — text, thinking,
            # tool_use, tool_result blocks all present. Bulk forensic scanning
            # (e.g. exact tool_use arguments across a session), not narrative
            # reading — use plain /messages for "what did the assistant say."
            if 'raw' in self.query_params:
                result = filter_by_role(messages, 'assistant', self.session_name, contract_base)
                result['full'] = 'full' in self.query_params
                return result
            search = self.query_params.get('search') or self.query_params.get('contains')
            return get_messages(messages, self.session_name, contract_base, search=search)
        return get_overview(messages, self.session_name, conversation_path_str, contract_base)

    def _get_indexed_message(self, messages: List[Dict], contract_base: Dict[str, Any]) -> Dict[str, Any]:
        try:
            requested = int(self.resource.split('/message/', 1)[1])
        except ValueError as exc:
            raise RequestValidationError('Message index must be an integer') from exc
        index = len(messages) + requested if requested < 0 else requested
        if not 0 <= index < len(messages):
            lookup = getattr(self, '_conversation_lookup', None)
            loss = ((self._transcript_analysis or {}).get('failed_records')
                    or (lookup is not None and lookup.failures))
            if not loss:
                raise RequestValidationError(f'Message index {requested} out of range (0-{len(messages)-1})')
        return get_message(messages, index, self.session_name, contract_base)

    def _route_query_handler(self, messages: List[Dict], conversation_path_str: str,
                             contract_base: Dict[str, Any]) -> Dict[str, Any]:
        """Route to appropriate handler based on resource path and query."""
        result = self._route_by_query(messages, conversation_path_str, contract_base)
        if result is not None:
            return result
        return self._route_by_resource(messages, conversation_path_str, contract_base)

    # Prefix → method-name table for simple resource routing.
    # Each entry matches `resource == prefix` OR `resource.startswith(prefix + '/')`.
    _RESOURCE_DISPATCH = [
        ('files',    '_track_file_sessions'),
        ('history',  '_get_history'),
        ('info',     '_get_info'),
        ('settings', '_get_settings'),
        ('plans',    '_get_plans'),
        ('config',   '_get_config'),
        ('memory',   '_get_memory'),
        ('agents',   '_get_agents'),
        ('hooks',    '_get_hooks'),
    ]

    def _is_session_list_resource(self) -> bool:
        return (
            not self.resource
            or self.resource in ('.', '', 'sessions', 'sessions/')
            or self.resource.startswith('sessions/')
        )

    def _inject_search_term(self) -> None:
        """Copy path component of search/<term> into query_params['search']."""
        parts = self.resource.split('/', 1)
        path_term = parts[1].strip() if len(parts) > 1 else ''
        if path_term and not self.query_params.get('search'):
            self.query_params['search'] = path_term

    def _resolve_resource_handler(self) -> Optional[Any]:
        """Return bound handler for the current resource prefix, or None."""
        for prefix, method_name in self._RESOURCE_DISPATCH:
            if self.resource == prefix or self.resource.startswith(prefix + '/'):
                return getattr(self, method_name)
        return None

    def get_structure(self) -> Dict[str, Any]:
        """Read the selected answer, then apply declared answer-row controls."""
        from .qualification import validate_resource
        from .pagination import page_result
        validate_resource(self.resource, _parse_session_identifier, tuple(p for p, _ in self._RESOURCE_DISPATCH))
        return page_result(self._read_structure(), self.query_params)

    def _read_structure(self) -> Dict[str, Any]:
        """Existing analysis/resource dispatch, independent of answer-row controls."""
        # Bare claude://, sessions/, '.', '' → session list or cross-session search.
        if self._is_session_list_resource():
            return self._search_sessions() if self.query_params.get('search') else self._list_sessions()

        # search/<term> — path-based alias; copy term into query_params first.
        if self.resource == 'search' or self.resource.startswith('search/'):
            self._inject_search_term()
            return self._search_sessions()

        # Simple prefix dispatch (files/, history, plans/, memory/, …).
        handler = self._resolve_resource_handler()
        if handler is not None:
            return handler()

        # Session chain selection follows the reserved namespace owners.
        if '/chain' in self.resource:
            return self._get_chain()

        # Session message routing — load messages then dispatch by query/resource.
        messages = self._load_messages()
        contract_base = self._get_contract_base()
        conversation_path_str = to_posix(self.conversation_path) if self.conversation_path else ''
        if self._is_composite_query():
            result = self._handle_composite_query(messages)
        else:
            result = self._route_query_handler(messages, conversation_path_str, contract_base)
        self._disclose_other_transcripts(result)
        return result

    def _disclose_other_transcripts(self, result: Dict[str, Any]) -> None:
        """Say when the session name also covers transcripts this view did not read."""
        others = getattr(self, '_other_transcripts', [])
        if not others or not isinstance(result, dict):
            return
        addresses = ', '.join(f"claude://session/{f.stem}" for f in others)
        result.setdefault('meta', {}).setdefault('warnings', []).append({
            'type': 'other_transcripts', 'count': len(others),
            'transcripts': [str(f) for f in others],
            'message': (f"'{self.session_name}' has {len(others) + 1} transcripts; this reads the first "
                        f"started ({self.conversation_path.stem if self.conversation_path else '?'}). "
                        f"Others: {addresses}"),
        })

    def _is_composite_query(self) -> bool:
        """Check if query has multiple filter parameters.

        Returns:
            True if query combines multiple filters (e.g., tools + errors + contains)
        """
        if not self.query_params:
            return False

        # Composite if we have multiple filter-type params
        return len(self._composite_filter_names()) > 1

    def _composite_filter_names(self):
        return [key for key in ('tools', 'errors', 'contains') if key in self.query_params]

    def _handle_composite_query(self, messages: List[Dict]) -> Dict[str, Any]:
        """Handle composite queries with multiple filters.

        Supports combinations like:
            - ?tools=Bash&errors - Bash calls that errored
            - ?tools=Read&contains=config - Read calls containing 'config'
            - ?errors&contains=traceback - Errors with tracebacks

        Args:
            messages: List of message dictionaries

        Returns:
            Filtered results matching all criteria
        """
        base = self._get_contract_base()
        base['type'] = 'claude_filtered_results'

        # Start with all tool results
        results = extract_all_tool_results(messages)

        # Apply filters progressively
        if 'tools' in self.query_params:
            tool_filter = self.query_params['tools']
            tool_names = {n.strip() for n in tool_filter.split(',') if n.strip()}
            results = [r for r in results if r.get('tool_name') in tool_names]

        if 'errors' in self.query_params:
            results = [r for r in results if r.get('is_error')]

        if 'contains' in self.query_params:
            terms = match_terms(self.query_params['contains'])  # repeated terms AND per tool result (rule 19)
            results = [r for r in results if holds_all(r.get('content', ''), terms)]

        from .controls import composite_query_receipt, COMPOSITE_QUERY_RULE
        base['meta']['query_rule'] = COMPOSITE_QUERY_RULE
        base.update({
            'session': self.session_name,
            'query': composite_query_receipt(self.query_params),
            'filters_applied': self._composite_filter_names(),
            'result_count': len(results),
            'results': results
        })

        return base

    def _list_sessions(self) -> Dict[str, Any]:
        from copy import deepcopy
        from .controls import filter_session_names
        from .handlers.post_process import _select_session_dates
        result = _h_list_sessions(self.CONVERSATION_BASE, self.query_params)
        _select_session_dates(result, self.query_params)
        self._catalog_date_scope = deepcopy(result.get('scope', {}).get('date_window'))
        return filter_session_names(result, self.query_params)

    def _search_sessions(self) -> Dict[str, Any]:
        return _h_search_sessions(self.CONVERSATION_BASE, self.query_params)

    def _track_file_sessions(self) -> Dict[str, Any]:
        return _h_track_file_sessions(self.CONVERSATION_BASE, self.resource, self.query_params)

    def _get_history(self) -> Dict[str, Any]:
        return _h_get_history(self.CLAUDE_HOME, self.query_params)

    def _get_info(self) -> Dict[str, Any]:
        return _h_get_info(self.CLAUDE_HOME, self.CONVERSATION_BASE, self.PLANS_DIR, self.CLAUDE_JSON, self.SESSIONS_DIR)

    def _get_settings(self) -> Dict[str, Any]:
        return _h_get_settings(self.CLAUDE_HOME, self.query_params)

    def _get_plans(self) -> Dict[str, Any]:
        return _h_get_plans(self.PLANS_DIR, self.resource, self.query_params)

    def _get_config(self) -> Dict[str, Any]:
        return _h_get_config(self.CLAUDE_JSON, self.query_params)

    def _get_memory(self) -> Dict[str, Any]:
        return _h_get_memory(self.CONVERSATION_BASE, self.resource, self.query_params)

    def _get_agents(self) -> Dict[str, Any]:
        return _h_get_agents(self.AGENTS_DIR, self.resource, self.query_params)

    def _get_hooks(self) -> Dict[str, Any]:
        return _h_get_hooks(self.HOOKS_DIR, self.resource)

    # Static aliases — delegate to handlers/post_process.py; kept for test compatibility
    from .handlers.post_process import (  # type: ignore[misc]
        _slice_list,
        _post_process_workflow,
        _post_process_search_results,
        _post_process_history,
        _post_process_session_list,
        _post_process_messages,
        _post_process_message_range,
    )
    _slice_list = staticmethod(_slice_list)  # type: ignore[assignment]
    _post_process_workflow = staticmethod(_post_process_workflow)  # type: ignore[assignment]
    _post_process_search_results = staticmethod(_post_process_search_results)  # type: ignore[assignment]
    _post_process_history = staticmethod(_post_process_history)  # type: ignore[assignment]
    _post_process_session_list = staticmethod(_post_process_session_list)  # type: ignore[assignment]
    _post_process_messages = staticmethod(_post_process_messages)  # type: ignore[assignment]
    _post_process_message_range = staticmethod(_post_process_message_range)  # type: ignore[assignment]

    # Static aliases — delegate to handlers/sessions.py; kept for test compatibility
    from .handlers.sessions import (  # type: ignore[misc]
        _extract_project_from_dir,
        _collect_sessions_from_dir,
        _read_session_title,
        _extract_text_from_content,
        _parse_jsonl_line_for_title,
        _find_session_readme,
        _parse_readme_frontmatter,
    )
    _extract_project_from_dir = staticmethod(_extract_project_from_dir)  # type: ignore[assignment]
    _collect_sessions_from_dir = staticmethod(_collect_sessions_from_dir)  # type: ignore[assignment]
    _read_session_title = staticmethod(_read_session_title)  # type: ignore[assignment]
    _extract_text_from_content = staticmethod(_extract_text_from_content)  # type: ignore[assignment]
    _parse_jsonl_line_for_title = staticmethod(_parse_jsonl_line_for_title)  # type: ignore[assignment]
    _find_session_readme = staticmethod(_find_session_readme)  # type: ignore[assignment]
    _parse_readme_frontmatter = staticmethod(_parse_readme_frontmatter)  # type: ignore[assignment]

    # Wrapper methods for backward compatibility with tests
    def _get_overview(self, messages: List[Dict]) -> Dict[str, Any]:
        """Wrapper for backward compatibility."""
        conversation_path_str = to_posix(self.conversation_path) if self.conversation_path else ''
        return get_overview(messages, self.session_name, conversation_path_str, self._get_contract_base())

    def _get_summary(self, messages: List[Dict]) -> Dict[str, Any]:
        """Wrapper for backward compatibility."""
        conversation_path_str = to_posix(self.conversation_path) if self.conversation_path else ''
        return get_summary(messages, self.session_name, conversation_path_str, self._get_contract_base())

    def _calculate_tool_success_rate(self, messages: List[Dict]) -> Dict[str, Dict[str, Any]]:
        """Wrapper for backward compatibility."""
        return calculate_tool_success_rate(messages)

    @staticmethod
    def get_schema() -> Dict[str, Any]:
        """Get machine-readable schema for claude:// adapter.

        Returns JSON schema for AI agent integration.
        """
        from .pagination import page_schema
        from .controls import SESSION_OPERATIONS, SEARCH_POPULATIONS
        return {
            'adapter': 'claude',
            'description': 'Claude Code conversation analysis with tool usage, workflow tracking, and error detection',
            'uri_syntax': 'claude://session/{name}[/resource] [--flags]',
            'query_params': param_schema(PARAM_SPECS),  # the one owner: a flag-only modifier is no query parameter
            'pagination': page_schema(),
            'workflow_selection': {'tool_predicate': 'tool==NAME (case-insensitive exact equality)',
                                   'match_rule': MATCH_RULE, 'order': 'selection before sorting, offset and limit'},
            'selector_rules': {  # which answers read each control: query_params[*].answers (BACK-2656)
                'session_only': sorted(SESSION_OPERATIONS),
                'search_populations': sorted(SEARCH_POPULATIONS),
                'combined_selectors': [['tools', 'errors']],
                'turn_aliases': 'last is the other spelling of tail (bare or zero last is tail=1): equal counts answer once, different counts exit 2',
            },
            'elements': _SCHEMA_ELEMENTS,
            'cli_flags': _SCHEMA_CLI_FLAGS,
            'supports_batch': False,
            'supports_advanced': False,
            'output_types': _SCHEMA_OUTPUT_TYPES,
            'example_queries': _SCHEMA_EXAMPLE_QUERIES,
            'notes': _SCHEMA_NOTES,
        }

    def post_process(self, result: Dict[str, Any], args: Any) -> Dict[str, Any]:
        """Apply display hints and claude-specific filtering after get_structure().

        Called by the router after get_structure() returns. Keeps all knowledge
        of claude result-type taxonomy inside the adapter layer.
        """
        if not isinstance(result, dict):
            return result

        result_type = result.get('type', '')
        if not result_type.startswith('claude_'):
            return result

        from .pagination import page_requested, validate_page_display_args, update_display_counts
        if page_requested(self.query_params):
            validate_page_display_args(self.query_params, args)
            if result_type == 'claude_session_list':
                from .handlers.post_process import _enrich_session_rows
                _enrich_session_rows(result, args)
            update_display_counts(result)
            return result

        if result_type == 'claude_session_overview' and getattr(args, 'range', None):
            raise RequestValidationError(
                "--range is not supported on the session overview resource — it has no "
                "per-turn dimension to slice.\n"
                "Did you mean /message?range=N-M (a specific message-number range)?"
            )

        if result_type == 'claude_workflow':
            _post_process_workflow(result, args)
        elif result_type == 'claude_session_list':
            _post_process_session_list(result, args, self.query_params)
        elif result_type == 'claude_messages':
            _post_process_messages(result, args)
        elif result_type == 'claude_message_range':
            _post_process_message_range(result, args)
        elif result_type == 'claude_cross_session_search':
            _post_process_search_results(result, args)
        elif result_type == 'claude_history':
            _post_process_history(result, args, self.query_params)

        return result

    @staticmethod
    def get_help() -> Dict[str, Any]:
        """Get help documentation for claude:// adapter.

        Returns:
            Dictionary with help information (name, description, syntax, examples, etc.)
        """
        return {
            'name': 'claude',
            'description': 'Navigate and analyze Claude Code conversations - progressive session exploration',
            'syntax': (
                'claude://                                          # list all sessions\n'
                'claude://sessions/ --match <term>                 # search across sessions\n'
                'claude://session/{name}[/resource] [--flags]      # session-scoped access\n'
                'claude://info                                      # install overview\n'
                'claude://config [--key <name>]                    # config flags and MCP registrations\n'
                'claude://history [--match <term>]                 # prompt history\n'
                'claude://plans[/{name}]                           # saved plans\n'
                'claude://memory                                    # memory files\n'
                'claude://agents                                    # agent definitions\n'
                'claude://hooks                                     # hook configurations'
            ),
            'epilog': (
                'Examples:\n'
                "  reveal claude sessions --where 'session~=auth' --limit 10\n"
                '  reveal claude session/NAME --view messages --sort=-message_index --limit 3\n'
                '  reveal claude session/NAME --view errors --match failed\n'
                'Resource form: claude://session/NAME --view messages --limit 3\n'
                'Input/source budgets remain separate from row pagination.'
            ),
            'examples': _HELP_EXAMPLES,
            'features': [
                'Progressive disclosure (overview → details → specifics)',
                'Tool usage analytics with success rates',
                'File operation tracking (Read/Write/Edit)',
                'Workflow visualization (chronological tool sequence)',
                'Error detection with full context',
                'Directory and branch change tracking',
                'Thinking block extraction and analysis',
                'Token usage estimates and optimization insights'
            ],
            'workflows': _HELP_WORKFLOWS,
            'try_now': [
                'reveal claude://                                   # list all sessions',
                'reveal claude://info                               # install overview',
                'reveal claude://config                            # config flags and MCP registrations',
                'reveal claude://session/infernal-earth-0118',
                'reveal claude://session/infernal-earth-0118 --detail summary',
                'reveal claude://session/infernal-earth-0118/thinking'
            ],
            'notes': [
                'Conversation files stored in ~/.claude/projects/{project-dir}/',
                'Session names typically match directory names (e.g., infernal-earth-0118)',
                'thinking_tokens is the recorded count when the transcript has one, else an estimate (chars / 4); thinking_tokens_basis says which',
                'Use --format=json for programmatic analysis with jq',
                'Current session name — bash/zsh: basename $PWD | PowerShell: Split-Path -Leaf $PWD',
                'On Windows, UUID session names are shown in the listing (reveal claude://)',
                'SSH / multi-user: --base-path /path/to/.claude/projects points all resources at that install',
            ],
            'output_formats': ['text', 'json'],
            'see_also': [
                'reveal <session>.jsonl --head 10 - Read the raw JSONL records',
                'reveal help://adapters - All available adapters',
            ]
        }
