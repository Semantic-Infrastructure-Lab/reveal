"""The transcript record types claude:// and codex:// know, and the note for the ones they do not (BACK-3120).

Both clients change their transcript format without notice, and a reader that skips an unknown type reads a session as
smaller than it was: Codex's 2026-08 items read as 0 turns, Claude Code's background agents as never finished. Each
adapter labels every raw record against its table here. An unknown label is counted in ``meta.unrecognized_records``;
one that can hold conversation (a content block, a response item, a record with a message) is also a warning. Clients
add bookkeeping types every few weeks, so those are only counted.

``scripts/check_agent_transcripts.py`` runs the same tables over this machine's transcripts. When it names a type: read
one, teach the reader what it says, then add it here.
"""
from collections import Counter
from typing import Any, Dict, Iterable, Optional, Tuple

from ..utils.results import note_warning

# A label and whether a record of it can hold conversation.
Unknown = Tuple[str, bool]

CLAUDE_RECORDS = frozenset((
    'user assistant system attachment summary progress queue-operation file-history-snapshot file-history-delta '
    'api-request api-request-blob api-request-route api-request-shape call-started tools-used data-flow-records '
    'data-flow-incomplete permission-mode last-prompt ai-title custom-title agent-name agent-color mode atis-latch '
    'session-owner cost-state bridge-session frame-link pr-link artifact-autoreact-ledger artifact-comment-monitor '
    'fork-context-ref derived-from started result').split())
CLAUDE_BLOCKS = frozenset('text thinking redacted_thinking tool_use tool_result image document fallback'.split())

CODEX_RECORDS = frozenset((
    'session_meta event_msg response_item turn_context compacted world_state token_usage_record '
    'inter_agent_communication_metadata').split())
CODEX_EVENTS = frozenset((
    'item_completed user_message agent_message task_started task_complete turn_aborted token_count error warning '
    'guardian_warning request_permissions exec_command_end patch_apply_end web_search_end context_compacted '
    'thread_settings_applied thread_goal_updated thread_rolled_back').split())
CODEX_RESPONSES = frozenset((
    'message agent_message reasoning function_call function_call_output custom_tool_call custom_tool_call_output '
    'web_search_call tool_search_call tool_search_output additional_tools configuration_update').split())
CODEX_ITEMS = frozenset((
    'UserMessage AgentMessage Reasoning CommandExecution FileChange WebSearch ImageView Extension ContextCompaction '
    'SubAgentActivity CollabAgentToolCall').split())


def claude_unknown(record: Dict[str, Any]) -> Iterable[Unknown]:
    """The unknown types in one raw Claude Code record."""
    kind, message = record.get('type'), record.get('message')
    if kind not in CLAUDE_RECORDS:
        yield f'record {kind}', isinstance(message, dict)
    elif kind in ('user', 'assistant') and isinstance(message, dict) and isinstance(message.get('content'), list):
        for block in message['content']:
            if isinstance(block, dict) and block.get('type') not in CLAUDE_BLOCKS:
                yield f"{kind} block {block.get('type')}", True


def codex_unknown(record: Dict[str, Any]) -> Optional[Unknown]:
    """The unknown type of one raw Codex rollout record, or None."""
    kind = record.get('type')
    if kind not in CODEX_RECORDS:
        return f'record {kind}', False
    payload = record.get('payload')
    subtype = payload.get('type') if isinstance(payload, dict) else None
    if kind == 'response_item' and subtype not in CODEX_RESPONSES:
        return f'response_item {subtype}', True
    if kind == 'event_msg' and subtype not in CODEX_EVENTS:
        return f'event_msg {subtype}', False
    if subtype == 'item_completed' and isinstance(payload, dict):
        item = payload.get('item')
        item_type = item.get('type') if isinstance(item, dict) else None
        if item_type not in CODEX_ITEMS:
            return f'item {item_type}', True
    return None


def note_unrecognized(result: Dict[str, Any], unknown: 'Counter[Unknown]') -> None:
    """Put the unknown types of the transcript an answer read into its ``meta``."""
    if not unknown:
        return
    counts: Dict[str, int] = {}
    for (label, _holds), count in unknown.items():
        counts[label] = counts.get(label, 0) + count
    result.setdefault('meta', {})['unrecognized_records'] = counts
    said = sorted({label for label, holds_conversation in unknown if holds_conversation})
    if said:
        listed = ', '.join(f'{label} ({counts[label]})' for label in said)
        note_warning(result, {
            'type': 'unrecognized_records', 'code': 'unrecognized_records', 'field': 'unrecognized_records',
            'message': (f'This transcript holds types this version of reveal does not read: {listed}. What they hold '
                        'is not in this answer; a newer reveal may read them.')})
