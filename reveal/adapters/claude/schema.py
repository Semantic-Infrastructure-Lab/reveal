"""Schema constants for the claude:// adapter — query params, elements, output types, examples."""

_SCHEMA_QUERY_PARAMS = {
    'summary': {'type': 'flag', 'description': 'Session overview plus per-tool success rates, message sizes and thinking-block count'},
    'errors': {'type': 'flag', 'description': 'Filter for messages containing errors', 'examples': ['--errors']},
    'tools': {'type': 'string', 'description': 'Filter for specific tool usage (comma-separated for multiple)', 'examples': ['--tools Bash', '--tools Edit', '--tools Bash,Read']},
    'contains': {'type': 'string', 'description': 'Modifier, not a view: on /messages it keeps the narrative turns containing the text; with --tools or --errors, --match keeps the tool results containing the text. Refused on any other answer (use --match at the session root)', 'examples': ['/messages --match reveal', '--tools Bash --match error']},
    'search': {
        'type': 'string',
        'description': 'Search all message content (text, thinking, tool inputs, tool results) for a term (case-insensitive). On claude://sessions/ performs cross-session search.',
        'examples': ["--match 'path traversal'", '--match FileNotFoundError', '--match validate_token']
    },
    'since': {
        'type': 'string',
        'description': 'Lower date bound. On sessions/: narrows corpus before scanning. On history: filters by prompt timestamp',
        'examples': ['--since 2026-03-01', '--since today']
    },
    'until': {
        'type': 'string',
        'description': 'Upper date bound, the whole day included. Pairs with --since for date range queries. Applies to session listings and cross-session search',
        'examples': ['--since 2026-06-10 --until 2026-06-12', '--until 2026-06-01']
    },
    'word': {
        'type': 'flag',
        'description': 'Whole-word match for --match (cross-session search only). Prevents substring matches.',
        'examples': ['--match auth --word']
    },
    'snippet': {
        'type': 'integer',
        'description': 'Characters of context around search match (cross-session search only). Default 120, range 60–500.',
        'examples': ['--match term --snippet 300', '--match term --snippet 250']
    },
    'project': {
        'type': 'string',
        'description': 'Filter by project name (claude://history only). Scopes results to sessions in the specified project directory.',
        'examples': ['--project my-project']
    },
    'key': {
        'type': 'string',
        'description': 'Dot-path key lookup for claude://settings and claude://config. Returns the value at that path; a path that names nothing exits 2.',
        'examples': ['--key model', '--key permissions.additionalDirectories']
    },
    'tail': {
        'type': 'integer',
        'description': 'Show last N assistant turns — fast session recovery ("where did it stop?")',
        'examples': ['/messages --sort=-message_index --limit 3', '/messages --sort=-message_index --limit 1']
    },
    'tokens': {
        'type': 'flag',
        'description': 'Token usage per API message (input/output/cache), with running input total and session totals',
        'examples': ['--tokens']
    },
    'patches': {
        'type': 'boolean',
        'description': 'Include file patch/diff content in the files-touched view (--patches true)',
        'examples': ['--patches true']
    },
    'digest': {
        'type': 'flag',
        'description': 'Composed readable view: overview + human prompts + assistant narrative in one call (path alias: /digest)',
        'examples': ['--digest']
    },
    'full': {
        'type': 'flag',
        'description': 'Disable per-message 600-char truncation on /messages --detail raw, /message (--offset/--limit turns) and /exchanges. Refused on any other answer, plain /messages and /message/<n> included (use --detail full there)',
        'examples': ['/exchanges --detail full', '/message --offset 0 --limit 5 --detail full']
    },
    'raw': {
        'type': 'flag',
        'description': (
            'On /prompts or /messages: return every raw role record unfiltered '
            '(text, thinking, tool_use, tool_result blocks all included) instead of '
            'the narrative-only extract — bulk forensic scanning (e.g. exact tool_use '
            'arguments across a session), not narrative reading. Replaces the old '
            'standalone /user and /assistant elements (removed) — /prompts --detail raw reaches '
            'full parity with /user\'s scope (every role=user record, tool-result '
            'wrapper turns included, not narrowed to real prompts); /messages --detail raw '
            'reaches parity with /assistant.'
        ),
        'examples': ['/prompts --detail raw', '/messages --detail raw']
    },
}

_SCHEMA_CLI_FLAGS = {
    '--with-stats': {
        'description': 'Optional duration/count annotations for displayed session listing rows; reads the session files',
        'applies_to': ['reveal claude sessions', 'claude://sessions'],
    },
    '--all': {
        'description': 'Return all results (cross-session search: disable default 20-result cap)',
        'applies_to': ['claude://sessions/ --match TERM'],
    },
    '--base-path': {
        'description': 'Override the sessions base directory. Required when sessions live outside ~/.claude/projects/ (e.g. transcripts copied from another machine).',
        'applies_to': ['claude://sessions/', 'claude://session/<name>'],
        'examples': ["reveal claude://sessions/ --match term"],
    },
}

_SCHEMA_ELEMENTS = {
    'workflow': 'Chronological sequence of tool operations',
    'files': 'All files read, written, or edited',
    'tools': 'All tool usage with success rates',
    'thinking': 'All thinking blocks with content previews and token estimates',
    'errors': 'All errors and exceptions (same as --errors)',
    'timeline': 'Chronological message timeline (same as --timeline)',
    'summary': 'Session overview plus per-tool success rates, message sizes and thinking-block count (same as --detail summary)',
    'tokens': 'Token usage breakdown (same as --tokens)',
    'context': 'Working-directory and git-branch changes over the session (from the cwd and gitBranch fields of each record)',
    'agents': 'Every Agent tool call with agent_id, agent_type, status and prompt; finished foreground agents add duration, token and tool counts and usage (background launches carry none)',
    'chain': 'Session continuation chain, following README continuing_from: links (needs REVEAL_SESSIONS_DIR)',
    'messages': 'All assistant narrative turns (text only, no tool calls) — best for reading what was said. Add --detail raw for every role=assistant record unfiltered (text, thinking, tool_use, tool_result all included) — bulk forensic scanning, not narrative reading.',
    'prompts': 'Human-typed prompts only — excludes tool-result wrapper turns and harness-injected text (task-notifications, bash-mode wrappers). Add --detail raw for every role=user record unfiltered, tool-result wrapper turns included — bulk forensic scanning, not narrative reading.',
    'message/<n>': 'Single message by zero-based index over raw JSONL records (negative counts from the end: message/-1 = the last raw record, which can be a metadata record rather than a conversation message). NOTE: this is a different counting scheme than /message --offset/--limit, which pages conversation turns (turn numbers are 1-based) — the response includes a `turn` field to cross-reference.',
    'digest': 'Composed readable view: overview + human prompts + assistant narrative in one call (same as --digest) — removes the need for 3 separate calls to get a readable picture of a session.',
    'exchanges': 'Each real human prompt paired with the assistant\'s final text answer to it (skips thinking/tool-only turns in between) — for "what did I ask, what did it finally say back," one pair at a time. Distinct from /digest, which composes whole-session sections rather than joining prompt to answer.',
}


# Every claude reader echoes its match terms as a list, one term included (rule 19, BACK-2654 note #13).
_MATCH_ECHO = {'type': 'array', 'items': {'type': 'string'},
               'description': 'The match terms, a list even for one term; a row holds every term'}


def _make_output_type(type_name: str, description: str, extra_props: dict) -> dict:
    """Build a standard claude output_type schema entry."""
    props = {
        'contract_version': {'type': 'string'},
        'type': {'type': 'string', 'const': type_name},
        'source': {'type': 'string'},
        'source_type': {'type': 'string'},
        'session_name': {'type': 'string'},
    }
    props.update(extra_props)
    return {'type': type_name, 'description': description, 'schema': {'type': 'object', 'properties': props}}


_SCHEMA_OUTPUT_TYPES = [
    _make_output_type('claude_session_overview', 'Session overview with message counts and tool usage', {
        'message_count': {'type': 'integer'}, 'tool_calls': {'type': 'integer'},
        'duration': {'type': 'string'}, 'tool_summary': {'type': 'array'}
    }),
    _make_output_type('claude_workflow', 'Chronological tool operation sequence', {'operations': {'type': 'array'}}),
    _make_output_type('claude_files', 'Files touched during session', {'files': {'type': 'array'}}),
    _make_output_type('claude_tool_summary', 'Tool usage statistics', {
        'tools': {'type': 'array'}, 'success_rate': {'type': 'number'}
    }),
    _make_output_type('claude_tool_calls', 'Every call of one tool (--tools NAME)', {
        'tool_name': {'type': 'string'}, 'call_count': {'type': 'integer'}, 'calls': {'type': 'array'}
    }),
    _make_output_type('claude_analytics', 'Session analytics summary (--detail summary)', {
        'message_count': {'type': 'integer'}, 'tools_used': {'type': 'object'},
        'tool_success_rate': {'type': 'object'}, 'files_touched': {'type': 'array'}
    }),
    _make_output_type('claude_errors', 'All errors and exceptions in session', {
        'errors': {'type': 'array'}, 'count': {'type': 'integer'}
    }),
    _make_output_type('claude_user_messages', 'Raw role=user records, unfiltered — reached via /prompts --detail raw. Initial prompt + tool-result turn summaries. May include a `hint` field pointing at plain /prompts when tool-result-only turns are present.', {
        'messages': {'type': 'array'}, 'hint': {'type': 'string'}
    }),
    _make_output_type('claude_user_prompts', 'Human-typed prompts only — excludes tool-result wrapper messages and harness-injected text (use /prompts)', {'messages': {'type': 'array'}}),
    _make_output_type('claude_assistant_messages', 'Raw role=assistant records, unfiltered — reached via /messages --detail raw. All blocks present: text, thinking, tool_use, tool_result.', {'messages': {'type': 'array'}}),
    _make_output_type('claude_thinking', 'All thinking blocks with content previews and token estimates', {
        'blocks': {'type': 'array'}, 'total_tokens': {'type': 'integer'}
    }),
    _make_output_type('claude_message', 'Single message by zero-based JSONL index: text, tool_use name and key params, tool_result preview (--detail full for all)', {
        # Corrected to match get_message()'s actual returned keys (was declaring
        # index/role/content, which never matched the real output — BACK-513).
        'message_index': {'type': 'integer'},
        'message_type': {'type': 'string', 'enum': ['user', 'assistant']},
        'message': {'type': 'object'},
        'text': {'type': 'string'},
        'turn': {'type': 'integer', 'description': '1-based conversation turn number, for cross-referencing with /message --offset/--limit (present only for user/assistant messages)'},
        'hint': {'type': 'string'},
    }),
    _make_output_type('claude_messages', 'Assistant narrative turns (text only, no tool calls) — used by /messages', {'messages': {'type': 'array'}, 'total_turns': {'type': 'integer'}}),
    _make_output_type('claude_digest', 'Composed readable view: overview + human prompts + assistant narrative in one call (path alias /digest, or --digest)', {
        'title': {'type': 'string'}, 'duration': {'type': 'string'},
        'message_count': {'type': 'integer'}, 'files_touched_count': {'type': 'integer'},
        'prompt_count': {'type': 'integer'}, 'prompts': {'type': 'array'},
        'narrative_turn_count': {'type': 'integer'}, 'assistant_narrative': {'type': 'array'},
    }),
    _make_output_type('claude_exchanges', 'Each real human prompt paired with the assistant\'s final text answer to it', {
        'exchange_count': {'type': 'integer'},
        'exchanges': {'type': 'array', 'description': 'Each entry: message_index, timestamp, prompt, answer_message_index, answer_timestamp, answer (null if no text answer was found before the next prompt)'},
    }),
    _make_output_type('claude_timeline', 'Chronological timeline: typed prompts, assistant text, thinking, tool calls and tool results, with timestamps', {
        'event_count': {'type': 'integer'}, 'timeline': {'type': 'array'}
    }),
    _make_output_type('claude_context', 'Working-directory and git-branch changes over the session', {
        'total_changes': {'type': 'integer'}, 'final_cwd': {'type': 'string'},
        'final_branch': {'type': 'string'}, 'changes': {'type': 'array'}
    }),
    _make_output_type('claude_session_agents', 'Every Agent tool call (/agents): agent_id, agent_type, status, prompt; finished foreground agents add duration_ms, token_count, tool_count and usage', {
        'total_agents': {'type': 'integer'}, 'total_agent_tokens': {'type': 'integer'},
        'total_agent_duration_ms': {'type': 'integer'}, 'agents': {'type': 'array'},
    }),
    _make_output_type('claude_filtered_results', 'Tool results matching a composite query (--tools, --errors, --match combined)', {
        'query': {'type': 'object', 'description': 'Canonical JSON receipt of applied bound filters, not an executable URI'}, 'filters_applied': {'type': 'array'},
        'result_count': {'type': 'integer'}, 'results': {'type': 'array'},
    }),
    _make_output_type('claude_token_breakdown', 'Token usage per API message with running input total and session totals (--tokens)', {
        'messages': {'type': 'array'}, 'totals': {'type': 'object'},
    }),
    _make_output_type('claude_message_range', 'User and assistant messages paged by conversation turn (/message --offset N --limit M)', {
        'total_messages': {'type': 'integer'}, 'messages': {'type': 'array'},
    }),
    _make_output_type('claude_search_results', 'Search results across all session content (text, thinking, tool inputs, tool results)', {
        'term': _MATCH_ECHO, 'match_count': {'type': 'integer'}, 'matches': {'type': 'array'},
    }),
    _make_output_type('claude_cross_session_search', 'Cross-session content search results (one snippet per matching session)', {
        'term': _MATCH_ECHO,
        'since': {'type': 'string'},
        'sessions_scanned': {'type': 'integer'},
        'match_count': {'type': 'integer'},
        'displayed_count': {'type': 'integer'},
        'matches': {'type': 'array'},
    }),
    _make_output_type('claude_session_list', 'List of all Claude sessions with metadata', {
        'sessions': {'type': 'array'}, 'total': {'type': 'integer'}
    }),
    _make_output_type('claude_file_sessions', 'Sessions that touched a specific file', {
        'file': {'type': 'string'}, 'sessions': {'type': 'array'}, 'total': {'type': 'integer'}
    }),
    _make_output_type('claude_chain', 'Session continuation chain traversal via README continuing_from: links', {
        'session': {'type': 'string'},
        'chain': {'type': 'array'},
        'chain_length': {'type': 'integer'},
        'sessions_dir': {'type': 'string'},
    }),
    _make_output_type('claude_history', 'Prompt history from ~/.claude/history.jsonl', {
        'total_entries': {'type': 'integer'},
        'match_count': {'type': 'integer'},
        'entries': {'type': 'array'},
    }),
    _make_output_type('claude_info', 'Diagnostic dump of all resolved Claude Code data paths', {
        'paths': {'type': 'object'}, 'env': {'type': 'object'},
    }),
    _make_output_type('claude_settings', 'Claude Code settings from ~/.claude/settings.json', {
        'settings': {'type': 'object'},
    }),
    _make_output_type('claude_plans', 'List of plans from ~/.claude/plans/', {
        'plans': {'type': 'array'}, 'total': {'type': 'integer'},
    }),
    _make_output_type('claude_plan', 'Single plan content from ~/.claude/plans/', {
        'name': {'type': 'string'}, 'content': {'type': 'string'},
    }),
    _make_output_type('claude_config', 'Per-install config from ~/.claude.json (projects, MCP servers, flags)', {
        'projects_count': {'type': 'integer'}, 'projects': {'type': 'array'}, 'flags': {'type': 'object'},
    }),
    _make_output_type('claude_memory', 'Memory files from ~/.claude/projects/*/memory/', {
        'memories': {'type': 'array'}, 'total': {'type': 'integer'},
    }),
    _make_output_type('claude_agents', 'List of agent definitions from ~/.claude/agents/', {
        'agents': {'type': 'array'}, 'total': {'type': 'integer'},
    }),
    _make_output_type('claude_agent', 'Single agent definition from ~/.claude/agents/', {
        'name': {'type': 'string'}, 'content': {'type': 'string'},
    }),
    _make_output_type('claude_hooks', 'Hook scripts from ~/.claude/hooks/', {
        'hooks': {'type': 'array'}, 'total': {'type': 'integer'},
    }),
]

_SCHEMA_EXAMPLE_QUERIES = [
    {'uri': 'claude://session/2627362f-6f72-45e1-b7bb-d5a61519a388', 'description': 'Session overview (messages, tools, duration) — session name is the UUID directory name, or a friendly name if using a session-naming layer', 'output_type': 'claude_session_overview'},
    {'uri': 'claude://session/infernal-earth-0118/workflow', 'description': 'Chronological sequence of tool operations', 'element': 'workflow', 'output_type': 'claude_workflow'},
    {'uri': 'claude://session/infernal-earth-0118/files', 'description': 'All files read, written, or edited', 'element': 'files', 'output_type': 'claude_files'},
    {'uri': 'claude://session/infernal-earth-0118/tools', 'description': 'All tool usage with success rates', 'element': 'tools', 'output_type': 'claude_tool_summary'},
    {'uri': 'claude://session/infernal-earth-0118/errors', 'description': 'All errors and exceptions', 'element': 'errors', 'output_type': 'claude_errors'},
    {'uri': 'claude://session/infernal-earth-0118 --tools Bash', 'description': 'Filter for Bash tool usage', 'query_param': '--tools Bash', 'output_type': 'claude_tool_calls'},
    {'uri': 'claude://session/infernal-earth-0118 --errors', 'description': 'Filter for error messages', 'query_param': '--errors', 'output_type': 'claude_errors'},
    {'uri': 'claude://session/infernal-earth-0118 --detail summary', 'description': 'Overview plus per-tool success rates, message sizes and thinking-block count', 'query_param': '--detail summary', 'output_type': 'claude_analytics'},
    {'uri': 'claude://session/infernal-earth-0118/digest', 'description': 'Composed readable view: overview + human prompts + assistant narrative in one call — start here for "what happened in this session"', 'element': 'digest', 'output_type': 'claude_digest'},
    {'uri': 'claude://session/infernal-earth-0118/exchanges', 'description': 'Each human prompt paired with the assistant\'s final answer to it — use when you need "what was asked, what did it finally say" per turn, not a whole-session dump', 'element': 'exchanges', 'output_type': 'claude_exchanges'},
    {'uri': 'claude://session/infernal-earth-0118/messages', 'description': 'All assistant narrative turns (text only) — best resource for reading what was said', 'element': 'messages', 'output_type': 'claude_messages'},
    {'uri': 'claude://session/infernal-earth-0118/prompts --detail raw', 'description': 'Raw role=user records, unfiltered — bulk forensic scan (tool-result turns included), prefer plain /prompts for reading intent', 'element': 'prompts', 'output_type': 'claude_user_messages'},
    {'uri': 'claude://session/infernal-earth-0118/messages --detail raw', 'description': 'Raw role=assistant records, unfiltered (text, thinking, tool_use, tool_result all included) — bulk forensic scan, prefer plain /messages for reading intent', 'element': 'messages', 'output_type': 'claude_assistant_messages'},
    {'uri': 'claude://session/infernal-earth-0118/thinking', 'description': 'All thinking blocks with content and token estimates', 'element': 'thinking', 'output_type': 'claude_thinking'},
    {'uri': 'claude://session/infernal-earth-0118/message/5', 'description': 'Read a specific message by zero-based JSONL index — response includes a `turn` field (1-based) for cross-referencing with /message --offset/--limit', 'element': 'message/<n>', 'output_type': 'claude_message'},
    {'uri': 'claude://session/infernal-earth-0118/agents', 'description': 'Every Agent tool call with type, status and (finished foreground agents) duration, tokens and usage', 'element': 'agents', 'output_type': 'claude_session_agents'},
    {'uri': 'claude://session/infernal-earth-0118/timeline', 'description': 'Chronological message timeline with timestamps and turn types', 'element': 'timeline', 'output_type': 'claude_timeline'},
    {'uri': 'claude://session/infernal-earth-0118/context', 'description': 'Working-directory and git-branch changes over the session', 'element': 'context', 'output_type': 'claude_context'},
    {
        'uri': 'claude://session/infernal-earth-0118 --match validate_token',
        'description': 'Search all content (text, thinking, tool inputs, tool results) for a term',
        'query_param': '--match <term>',
        'output_type': 'claude_search_results'
    },
    {'uri': 'claude://session/infernal-earth-0118/messages --limit 1 --sort=-message_index', 'description': 'Last assistant turn — fast recovery ("where did it stop?")', 'query_param': '/messages --sort=-message_index --limit 1', 'output_type': 'claude_messages'},
    {'uri': 'claude://session/infernal-earth-0118/messages --limit 3 --sort=-message_index', 'description': 'Last 3 assistant turns', 'query_param': '/messages --sort=-message_index --limit N', 'output_type': 'claude_messages'},
    {'uri': 'claude://session/infernal-earth-0118/message/-1', 'description': 'Last raw record (negative index; may be a metadata record, use /messages --sort=-message_index --limit 1 for the last assistant turn)', 'element': 'message/<n>', 'output_type': 'claude_message'},
    {'uri': "claude://sessions/ --match validate_token", 'description': 'Cross-session content search — sessions mentioning a term (20 results by default)', 'query_param': '--match <term>', 'output_type': 'claude_cross_session_search'},
    {'uri': "claude://sessions/ --since 2026-03-01 --match auth", 'description': 'Cross-session search scoped to recent sessions', 'query_param': '--match <term> --since <date>', 'output_type': 'claude_cross_session_search'},
    {'uri': "claude://search/validate_token", 'description': 'Path-based alias for cross-session search', 'output_type': 'claude_cross_session_search'},
    {'uri': 'claude://history', 'description': 'Recent prompt history — last 50 prompts across all projects', 'output_type': 'claude_history'},
    {'uri': "claude://history --match validate_token", 'description': 'Find prompts mentioning a term', 'query_param': '--match <term>', 'output_type': 'claude_history'},
    {'uri': "claude://history --since 2026-03-28 --project frono", 'description': 'Prompts in a specific project since a date', 'query_param': '--project <path> --since <date>', 'output_type': 'claude_history'},
    {'uri': 'claude://info', 'description': 'Diagnostic dump of all resolved data paths', 'output_type': 'claude_info'},
    {'uri': 'claude://settings', 'description': 'Claude Code settings (model, permissions, hooks)', 'output_type': 'claude_settings'},
    {'uri': "claude://settings --key model", 'description': 'Extract a specific settings value (dot-notation)', 'query_param': '--key <dotpath>', 'output_type': 'claude_settings'},
    {'uri': "claude://settings --key permissions.additionalDirectories", 'description': 'Extract nested settings value', 'query_param': '--key <dotpath>', 'output_type': 'claude_settings'},
    {'uri': 'claude://plans', 'description': 'List all saved implementation plans', 'output_type': 'claude_plans'},
    {'uri': 'claude://plans/gentle-foraging-candy', 'description': 'Read a specific plan by name', 'output_type': 'claude_plan'},
    {'uri': "claude://plans --match token", 'description': 'Search across plan content', 'query_param': '--match <term>', 'output_type': 'claude_plans'},
    {'uri': 'claude://config', 'description': 'Per-install config: project count, MCP servers, feature flags', 'output_type': 'claude_config'},
    {'uri': "claude://config --key projects./path/to/proj.mcpServers", 'description': 'Extract a specific config value (dot-notation)', 'query_param': '--key <dotpath>', 'output_type': 'claude_config'},
    {'uri': 'claude://memory', 'description': 'All memory files across all projects', 'output_type': 'claude_memory'},
    {'uri': 'claude://memory/my-project', 'description': 'Memory files for a specific project', 'output_type': 'claude_memory'},
    {'uri': "claude://memory --match feedback", 'description': 'Search memory file content', 'query_param': '--match <term>', 'output_type': 'claude_memory'},
    {'uri': 'claude://agents', 'description': 'List all agent definitions', 'output_type': 'claude_agents'},
    {'uri': 'claude://agents/reveal-codereview', 'description': 'Read a specific agent definition', 'output_type': 'claude_agent'},
    {'uri': 'claude://hooks', 'description': 'List all hook event types and scripts', 'output_type': 'claude_hooks'},
    {'uri': 'claude://hooks/PostToolUse', 'description': 'Read a specific hook event script or list scripts', 'output_type': 'claude_hooks'},
]

_SCHEMA_NOTES = [
    'Reads Claude Code conversation JSONL files from ~/.claude/projects/',
    'Supports composite queries (e.g., --tools Bash --errors)',
    'Workflow tracking shows tool operation sequences',
    'File tracking shows all Read/Write/Edit operations',
    'Tool success rates calculated from result vs error status',
    'Cross-session search: claude://sessions/ --match term byte-scans every JSONL file in parallel (REVEAL_MAX_WORKERS), then decodes only the sessions that scan could not rule out (meta.session_content marks the rest source-absent) and extracts one snippet. Default 20 displayed results; limit=0 removes the display cap without lifting source/input budgets. --since DATE narrows corpus.',
    'Two message-indexing schemes coexist by design: /message/<n> is 0-based over raw JSONL records (Python-style negative indexing supported, e.g. -1 = last); /message pages conversation turns with --offset/--limit (turn numbers are 1-based: --offset 4 --limit 11 is turns 5-15). /message/<n> responses include a `turn` field and /message page responses include a `message_index` field so either number can be converted to the other without a second call.',
    'The standalone /user and /assistant elements and the role=user|assistant query param were removed (consolidation): 8 overlapping message-reading resources (/user, /prompts, /assistant, /messages, /digest, /exchanges, /thinking, /message/<n>) collapsed to 6 by folding raw/unfiltered access into --detail raw on /prompts and /messages rather than keeping it as separate freestanding elements. No capability was removed — /prompts --detail raw and /messages --detail raw reach full parity with the old /user and /assistant scope respectively.',
]
