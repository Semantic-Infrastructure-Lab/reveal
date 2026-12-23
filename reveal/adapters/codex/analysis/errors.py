"""Error and warning event extraction for Codex sessions."""

from typing import Any, Dict, List, Optional

_ERROR_TYPES = {'error', 'warning', 'guardian_warning'}


def _code(info: Any) -> Optional[str]:
    """``codex_error_info``: a word, or a mapping whose one key is the word."""
    if isinstance(info, dict):
        return next(iter(info), None)
    return info if isinstance(info, str) else None


def _error_of(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The severity, message and code of an event that reports a failure, or None."""
    ptype = payload.get('type', '')
    if ptype in _ERROR_TYPES:
        return {'severity': ptype, 'message': payload.get('message', ''), 'code': _code(payload.get('codex_error_info'))}
    error = payload.get('error')
    if ptype == 'task_complete' and isinstance(error, dict):
        return {'severity': 'error', 'message': error.get('message') or '', 'code': _code(error.get('codex_error_info'))}
    if ptype == 'turn_aborted':
        return {'severity': 'aborted', 'message': f"Turn aborted: {payload.get('reason') or 'no reason given'}", 'code': None}
    return None


def get_errors(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Extract error/warning events, failed turns and aborted turns from JSONL records.

    A turn that failed (a usage limit, an overloaded server) is a ``task_complete`` that carries an ``error``, and an
    interrupted one a ``turn_aborted``; neither is an ``error`` event (BACK-3118). A turn that repeats the ``error``
    event before it is that one failure.

    Returns a list of dicts with keys: timestamp, severity, message, code
    """
    errors: List[Dict[str, Any]] = []
    turn_start = 0
    for rec in records:
        payload = rec.get('payload')
        if rec.get('type') != 'event_msg' or rec.get('_inherited') or not isinstance(payload, dict):
            continue
        if payload.get('type') == 'task_started':
            turn_start = len(errors)
        error = _error_of(payload)
        if error is None:
            continue
        repeated = payload.get('type') == 'task_complete' and any(
            earlier['message'] == error['message'] for earlier in errors[turn_start:])
        if not repeated:
            errors.append({'timestamp': rec.get('timestamp'), **error})
    return errors
