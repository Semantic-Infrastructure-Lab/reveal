"""Test helper: answer a URI through the router without printing it (was ``cli.routing.uri.resolve_uri``).

The ``--stdin`` document runs each line through ``run_contained`` and no longer needs an in-process
answer function, so production code does not carry one (BACK-3055). The execution-fact tests still read
the ``Answer`` the router builds, so this keeps the same dispatch for them: the retired-spelling note,
the declared-adapter route, ``_dispatch`` and ``resolve_adapter``.
"""
from contextlib import ExitStack
from typing import Iterable, List

from reveal.cli.routing.ledger import peek
from reveal.cli.routing.uri import (
    Answer, _dispatch, _note_retired_spellings, _preparation_answer, _renderer_class_of, resolve_adapter)


def resolve_uri(uri: str, args, consumed: Iterable[str] = ()) -> Answer:
    """The router's answer to a URI query. Raises UriUsageError for a URI with no ``://`` or an unknown
    scheme, and RetiredSpellingError for a retired spelling."""
    _note_retired_spellings(uri)
    from reveal.cli.routing.declared import declared_adapter_class, run_declared_uri
    declared = declared_adapter_class(uri.partition('://')[0])
    if declared is not None and not (getattr(declared, 'LEGACY_CHECK_TRANSPORT', False) and peek(args, 'check', False)):
        answers: List[Answer] = []
        run_declared_uri(uri, None, args, consumed, answer_consumer=answers.append)
        if answers:
            return answers[-1]
    with ExitStack() as dispatch:
        try:
            adapter_class, scheme, resource, args = dispatch.enter_context(_dispatch(uri, None, args, consumed))
        except (OSError, ValueError) as exc:
            prepared = _preparation_answer(uri, None, args, exc)
            if prepared is None:
                raise
            return prepared
        answer = resolve_adapter(adapter_class, _renderer_class_of(scheme), scheme, resource, None, args)
    return answer
