"""How many tokens a session spent thinking, and what the figure rests on (BACK-3115).

Since 2026-08 each API message's usage records its thinking tokens. Before, the only measure was the stored text
(characters / 4), and from 2026-03 most thinking blocks store none.
"""
from typing import Any, Dict, List, Optional


class _Message:
    """One API message's thinking, over the several records that carry it."""

    def __init__(self) -> None:
        self.thought = False
        self.chars = 0
        self.recorded: Optional[int] = None

    def add(self, body: Dict[str, Any]) -> None:
        for block in body.get('content') or []:
            if isinstance(block, dict) and block.get('type') == 'thinking':
                self.thought = True
                self.chars += len(block.get('thinking') or '')
        count = ((body.get('usage') or {}).get('output_tokens_details') or {}).get('thinking_tokens')
        if isinstance(count, int):  # it grows as the reply streams
            self.recorded = max(self.recorded or 0, count)

    @property
    def basis(self) -> str:
        if self.recorded is not None:
            return 'recorded'
        if not self.thought:
            return 'none'
        return 'estimated' if self.chars else 'unmeasured'


def _session_basis(kinds: set) -> str:
    kinds = kinds - {'none'}
    if 'unmeasured' in kinds:
        return 'partial' if len(kinds) > 1 else 'unavailable'
    return 'mixed' if len(kinds) > 1 else next(iter(kinds), 'none')


def thinking_usage(messages: List[Dict]) -> Dict[str, Any]:
    """``thinking_tokens`` and ``thinking_tokens_basis``: ``recorded``, ``estimated``, ``mixed`` (both), ``partial`` (a
    floor: some message has neither a count nor text), ``unavailable`` (none has; the figure is None) or ``none`` (the
    session did not think)."""
    seen: Dict[Any, _Message] = {}
    for i, msg in enumerate(messages):
        if msg.get('type') == 'assistant':
            body = msg.get('message') or {}
            seen.setdefault(body.get('id') or i, _Message()).add(body)
    basis = _session_basis({message.basis for message in seen.values()})
    tokens = (sum(message.recorded or 0 for message in seen.values())
              + sum(message.chars for message in seen.values() if message.basis == 'estimated') // 4)
    return {'thinking_tokens': None if basis == 'unavailable' else tokens, 'thinking_tokens_basis': basis}
