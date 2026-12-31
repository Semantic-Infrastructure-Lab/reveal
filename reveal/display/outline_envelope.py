"""What an analyzer's result says of itself, and what it says of the file (BACK-3499).

Many analyzers build an enveloped result (``ResultBuilder``: ``contract_version``, ``type``, ``source``, ``meta``). A file
outline is one document with one envelope, its own, so the analyzer's is taken off where the document is built and what it
says of the reading (warnings, errors, ``parse_mode``, ``confidence``) goes to the document's ``meta``.
"""

from typing import Any, Dict, List, Tuple

from reveal.registry import language_word

_ENVELOPE = frozenset({'contract_version', 'type', 'source', 'source_type'})


def split_envelope(structure: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """``(content, meta)`` of an analyzer's *structure*. A failure (``error``) is the document's own, so it is in
    neither. Without a ``contract_version`` there is no envelope: a plugin's ``type`` is its content."""
    meta = structure.get('meta')
    taken = {'error'} | (_ENVELOPE if 'contract_version' in structure else set())
    if isinstance(meta, dict):
        taken.add('meta')
    content = {key: value for key, value in structure.items() if key not in taken}
    return content, dict(meta) if isinstance(meta, dict) else {}


def outline_meta(own: Dict[str, Any], extractable: Dict[str, Any], warnings: List[Dict[str, Any]]) -> Dict[str, Any]:
    """The document's ``meta``: what can be extracted, then what the analyzer said (*own*), its warnings before
    *warnings*, the ones the document adds."""
    return {'extractable': extractable, **own, 'warnings': [*(own.get('warnings') or ()), *warnings],
            'errors': list(own.get('errors') or ())}


def analyzer_block(analyzer: Any) -> Dict[str, str]:
    """How the file was read: by reveal's own analyzer or the generic fallback, and as what language."""
    return {'type': 'fallback' if getattr(analyzer, 'is_fallback', False) else 'explicit',
            'language': language_word(analyzer)}
