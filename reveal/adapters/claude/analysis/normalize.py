"""One reading of the Claude Code records that hold a typed prompt (BACK-3116).

A prompt typed while Claude is working, and absorbed before the turn ends, is not a role=user record: since 2026-04 it
is an ``attachment`` of type ``queued_command``. Every view keyed on ``user``, so those prompts were in no prompt list,
exchange, timeline or search. :func:`normalize_record` gives such a record the user shape once, where records are read;
the attachment stays on it. The same attachment type also delivers agent notifications and other sessions' messages,
which nobody typed here: they keep their shape.
"""
from collections import Counter
from typing import Any, Dict, Iterable, List

from ...agent_formats import Unknown, claude_unknown


def _typed_by_the_user(attachment: Any) -> bool:
    if not isinstance(attachment, dict) or attachment.get('type') != 'queued_command':
        return False
    origin = attachment.get('origin')  # absent before 2026-07
    kind = origin.get('kind') if isinstance(origin, dict) else origin
    return (attachment.get('commandMode') == 'prompt' and kind in (None, 'human') and not attachment.get('isMeta')
            and isinstance(attachment.get('prompt'), (str, list)))


def normalize_record(record: Dict[str, Any]) -> Dict[str, Any]:
    """*record*, or the user record a queued typed prompt stands for."""
    if record.get('type') != 'attachment' or not _typed_by_the_user(record.get('attachment')):
        return record
    return {**record, 'type': 'user', 'original_type': 'attachment',
            'message': {'role': 'user', 'content': record['attachment']['prompt']}}


def normalized(records: Iterable[Dict[str, Any]], unknown: 'Counter[Unknown]') -> List[Dict[str, Any]]:
    """Every record of a transcript, normalized, with the types reveal does not know counted into *unknown*."""
    messages = []
    for record in records:
        unknown.update(claude_unknown(record))
        messages.append(normalize_record(record))
    return messages
