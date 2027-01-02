"""What a constructor call reaches: the constructor its class writes, else the class (BACK-3235).

``K()``, ``new K()`` and Ruby's ``K.new`` call a class the scan defines. The callee walk's index held functions and
methods only, so each was reported external, and the constructor's own calls were never followed. Here the index gains
the classes, one record each, and a class a call resolves to is replaced by the constructor it writes. A constructor
that is named as its class (Java, C#, C++, Dart) is in the index already, so that class adds no second candidate. An
inherited or generated constructor is not looked for: the call reaches the class.
"""

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ...conventions import conventions_for
from ...core.definition_names import bare_callee_name

Definition = Dict[str, Any]

# The structure categories whose definitions a call can instantiate.
TYPE_CATEGORIES = ('classes', 'structs')

# Kotlin: with a primary constructor (in the class header, no definition of its own), every secondary one delegates.
_KOTLIN_DELEGATES = re.compile(r':\s*this\s*\(')


def _named_as_its_class(definition: Definition, cls: Definition) -> bool:
    """A Java, C#, C++ or Dart constructor of *cls*: a member of it with its name, or an out-of-line C++ ``K::K``,
    whose class is in a header."""
    if definition['family'] != cls['family']:
        return False
    if cls['family'] == 'c' and definition['name'].endswith(f"{cls['name']}::{cls['name']}"):
        return True
    return bool(definition['file'] == cls['file'] and definition['owner'] == cls['qualified_name'])


def _written_constructors(cls: Definition, members: Sequence[Definition]) -> List[Definition]:
    for name in conventions_for(cls['family']).constructors:  # Python tries `__init__` before `__new__`
        own = [d for d in members if d['name'] == name]
        if own:
            primary = cls['family'] == 'kotlin' and all(_KOTLIN_DELEGATES.search(str(d['signature'])) for d in own)
            return [cls, *own] if primary else own
    return []


def add_classes(index: Dict[str, List[Definition]], classes: Sequence[Definition],
                definitions: Sequence[Definition]) -> None:
    """Key each class by its name in *index*, beside the functions, with the constructors it writes."""
    members: Dict[Tuple[str, str], List[Definition]] = {}
    for definition in definitions:
        if definition['owner']:
            members.setdefault((definition['file'], definition['owner']), []).append(definition)
    kept = []
    for cls in classes:
        if conventions_for(cls['family']).constructors:
            cls['constructors'] = _written_constructors(cls, members.get((cls['file'], cls['qualified_name']), ()))
        elif any(_named_as_its_class(d, cls) for d in index.get(cls['name'], [])):
            continue
        kept.append(cls)
    for cls in _without_reopenings(kept, index):
        index.setdefault(cls['name'], []).append(cls)


def _without_reopenings(classes: Sequence[Definition], index: Dict[str, List[Definition]]) -> List[Definition]:
    """Ruby reopens a class and C# splits one (``partial``): of a class's declarations, those that write no
    constructor are not what a call reaches when another does."""
    def writes(cls: Definition) -> bool:
        return bool(cls.get('constructors'))

    written = {(c['family'], c['qualified_name']) for c in classes if writes(c)}
    written |= {('csharp', d['owner']) for cls in classes if cls['family'] == 'csharp'
                for d in index.get(cls['name'], ()) if d['owner'].rsplit('.', 1)[-1] == d['name']}
    return [c for c in classes
            if writes(c) or c['family'] not in ('ruby', 'csharp') or (c['family'], c['qualified_name']) not in written]


def is_class(definition: Definition) -> bool:
    return definition.get('category') in TYPE_CATEGORIES


def class_named_by(call: str, family: str) -> Optional[str]:
    """``K`` of a call that only instantiates: ``new K``, Ruby ``K.new``. None when the text does not say so, as
    ``new K().run`` does not: it calls ``run``."""
    method = conventions_for(family).instantiated_by
    name = call[4:] if call.startswith('new ') else (
        call[:-len(method) - 1] if method and call.endswith(f'.{method}') else '')
    return name if name and '(' not in name else None


def _is_method(definition: Definition) -> bool:
    """A member a receiver is needed for: not a class, a module-level function or a constructor named as its class."""
    if not definition.get('member'):
        return False
    owner = str(definition.get('owner') or '').rsplit('.', 1)[-1]
    return bool(conventions_for(definition['family']).constructors) or bare_callee_name(definition['name']) != owner


def _may_instantiate(call: str, family: str) -> bool:
    """Whether a call written without ``new`` can be one of a class, by its text: ``x->K()`` is a member everywhere,
    ``x.K()`` where the language needs ``new`` (or, C++, a type's own name), and ``std::`` is no project's."""
    written = conventions_for(family).call_instantiates
    if not written or '->' in call or call.startswith('std::'):
        return False
    return written == 'any' or '.' not in call


def callable_candidates(call: str, family: str, caller_file: str, candidates: List[Definition]) -> List[Definition]:
    """*candidates* the call's text can reach. Without a class of the name, all of them. ``new K`` and a bare ``K()``
    that may instantiate reach no method beside it, and a call that may not (``_may_instantiate``, or any call in C,
    which has no constructors) reaches no class."""
    if not any(is_class(c) for c in candidates):
        return candidates
    instantiates = class_named_by(call, family) is not None
    if caller_file.endswith('.c') or not (instantiates or _may_instantiate(call, family)):
        return [c for c in candidates if not is_class(c)]
    return candidates if is_qualified(call) and not instantiates else [c for c in candidates if not _is_method(c)]


def is_qualified(call: str) -> bool:
    """Whether the call names what it is reached through: ``x.K``, ``ns::K``."""
    return '.' in call or '::' in call


def constructed(target: Any) -> Any:
    """A resolved *target* (one definition or several) with each class replaced by the constructor it writes."""
    if target is None:
        return None
    found: List[Definition] = []
    for definition in (target if isinstance(target, list) else [target]):
        found += (definition.get('constructors') or [definition]) if is_class(definition) else [definition]
    return found if isinstance(target, list) or len(found) > 1 else found[0]


__all__: Tuple[str, ...] = ('TYPE_CATEGORIES', 'add_classes', 'callable_candidates', 'class_named_by', 'constructed',
                            'is_class', 'is_qualified')
