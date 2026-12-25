"""Who calls each function of one file, from the file alone: the ``called_by`` of a path read and of ``ast``.

A callee is read by the rule ``calls`` uses (``definition_names.bare_callee_name``), so ``$this->g``, ``S::new``,
``new A`` and a C++ ``g()`` inside ``A::f`` all count (BACK-3145). What the file itself shows to be another
function does not: ``json.load`` under ``import json`` is no call to this file's ``load`` (BACK-3128), nor is
``Base::init()`` one to ``A::init``.
"""

import re
from typing import AbstractSet, Any, Callable, Dict, List, Mapping, Sequence

from .definition_names import bare_callee_name, name_matches

# A call through one of these runs an ancestor's method, never the calling method itself.
_ANCESTOR = re.compile(r'^(?:super\b|parent::|base\.)')


def _other_scope(definition: str, callee: str) -> bool:
    """Both spell a ``::`` scope and the scopes differ: ``Base::init`` is not ``A::init``."""
    return '::' in definition and '::' in callee and not (
        name_matches(definition, callee) or name_matches(callee, definition))


def _declares(function: Mapping[str, Any], name: str, body: Callable[[Mapping[str, Any]], str]) -> bool:
    """Whether the function may bind ``name`` itself (a parameter or a local), so no import does there."""
    word = re.escape(name)
    if any(re.search(rf'\b{word}\b', str(parameter)) for parameter in function.get('parameters') or ()):
        return True
    return re.search(rf'\b{word}\b\s*(?:,[^=\n]*)?(?::=|=(?![=>])|\bin\b)|\b(?:let|var|const|val|auto)\s+(?:mut\s+)?{word}\b',
                     body(function)) is not None


def callers_in_file(functions: Sequence[Mapping[str, Any]], imported: Callable[[], AbstractSet[str]],
                    body: Callable[[Mapping[str, Any]], str]) -> Dict[str, List[str]]:
    """Function name -> the names of this file's functions that call it, in file order.

    ``imported`` answers the names the file's imports bind and ``body`` a function's source. Both are asked
    only for a qualified call that names a function of this file, so most files never pay for them.
    """
    definitions: Dict[str, List[Mapping[str, Any]]] = {}
    for function in functions:
        definitions.setdefault(bare_callee_name(function['name']), []).append(function)
    callers: Dict[str, List[str]] = {function['name']: [] for function in functions}
    for function in functions:
        for callee in function.get('calls') or ():
            named = definitions.get(bare_callee_name(callee))
            if not named or _reaches_elsewhere(function, callee, named, imported, body):
                continue
            for name in (definition['name'] for definition in named):
                if function['name'] not in callers[name] and not _other_scope(name, callee):
                    callers[name].append(function['name'])
    return callers


def _reaches_elsewhere(function: Mapping[str, Any], callee: str, named: Sequence[Mapping[str, Any]],
                       imported: Callable[[], AbstractSet[str]], body: Callable[[Mapping[str, Any]], str]) -> bool:
    if _ANCESTOR.match(callee) and [definition['name'] for definition in named] == [function['name']]:
        return True
    qualifier = re.match(r'(\w+)(?:\.|::)', callee)
    # An imported type can get methods here: Rust `impl From<A> for v2::Settings`, called as `v2::Settings::from(a)`.
    scopes = set(re.findall(r'\w+', callee)[:-1])
    if any(scopes.intersection(re.findall(r'\w+', str(definition.get('owner') or ''))[-1:]) for definition in named):
        return False
    return bool(qualifier and qualifier.group(1) in imported() and not _declares(function, qualifier.group(1), body))
