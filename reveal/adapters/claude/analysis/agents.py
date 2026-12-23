"""How a background agent ended, and where its transcript is (BACK-3114).

The result of a background launch says only ``async_launched``. The outcome arrives later as a ``<task-notification>``
naming the launching call: in a user record, in a ``queued_command`` attachment when Claude was working, and in the
``queue-operation`` that queued it (the only copy when the session ended first).
"""
import re
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

# Claude Code renamed the tool from Task to Agent in 2026-03.
AGENT_TOOLS = frozenset({'Agent', 'Task'})

_OPEN = '<task-notification>'
_BETWEEN = re.compile(r'(?<=</task-notification>)\s*(?=<task-notification>)')
_CALL = re.compile(r'<tool-use-id>([^<]+)</tool-use-id>')
_STATUS = re.compile(r'<status>([^<]+)</status>')
# Each usage tag, and the toolUseResult key a foreground run reports the same figure under.
_USAGE = (('totalTokens', re.compile(r'<subagent_tokens>(\d+)<')), ('totalToolUseCount', re.compile(r'<tool_uses>(\d+)<')),
          ('totalDurationMs', re.compile(r'<duration_ms>(\d+)<')))


def _notification_text(record: Dict[str, Any]) -> Any:
    kind = record.get('type')
    if kind == 'user':
        return (record.get('message') or {}).get('content')
    if kind == 'attachment':
        return (record.get('attachment') or {}).get('prompt')
    return record.get('content') if kind == 'queue-operation' else None


def _notifications(messages: List[Dict]) -> Iterator[str]:
    for record in messages:
        text = _notification_text(record)
        if isinstance(text, str) and text.lstrip().startswith(_OPEN):
            yield from _BETWEEN.split(text.strip())


def _outcome(notification: str) -> Tuple[str, Dict[str, Any]]:
    """The launching call, status and usage of one notification, read around the agent's own text, which can quote another's tags."""
    head = re.split(r'<summary>|<result>', notification, maxsplit=1)[0]
    status, call = _STATUS.search(head), _CALL.search(head)
    if not status or not call:
        return '', {}
    outcome: Dict[str, Any] = {'status': status.group(1)}
    tail = notification.rpartition('</result>')[2]
    for key, pattern in _USAGE:
        found = pattern.search(tail)
        if found:
            outcome[key] = int(found.group(1))
    return call.group(1), outcome


def with_agent_outcomes(results: Dict[str, Dict], messages: List[Dict]) -> Dict[str, Dict]:
    """*results* (tool_use_id -> toolUseResult) with each background launch's last reported status and usage."""
    merged = dict(results)
    for notification in _notifications(messages):
        call, outcome = _outcome(notification)
        launched = merged.get(call)
        if launched is not None and launched.get('isAsync'):
            merged[call] = {**launched, **outcome}
    return merged


def sub_agent_transcript(conversation_path: str, agent_id: Optional[str]) -> Optional[Path]:
    """The agent's own transcript: ``<transcript>/subagents/`` since 2026-01, beside the transcript before. A session
    directory's ``conversation.jsonl`` is a link, so the transcript it names is tried too."""
    if not agent_id or not conversation_path:
        return None
    name = f'agent-{agent_id}.jsonl'
    transcript = Path(conversation_path)
    for path in dict.fromkeys((transcript, transcript.resolve())):
        for candidate in (path.with_suffix('') / 'subagents' / name, path.parent / name):
            if candidate.exists():
                return candidate
    return None
