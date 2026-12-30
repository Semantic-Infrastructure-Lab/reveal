"""What ``rules.<CODE>`` in a config file may say to a rule (BACK-3259).

A rule declares the settings it reads in its class's ``settings``; every rule also has ``COMMON``'s, and one that skips content
categories has ``skip_categories``. The names a config may use, the judgment of a value, the rule's own reading
(``BaseRule.get_threshold``) and its help card all come from that one declaration.
"""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, Dict, Iterator, NamedTuple, Optional, Sequence, Tuple, Type

from ..utils.did_you_mean import did_you_mean

if TYPE_CHECKING:
    from ..config import RuleWords
    from .base import BaseRule

SEVERITIES = ('low', 'medium', 'high', 'critical')
# What an analyzer registers its files as (``registry.register(category=)``).
CONTENT_CATEGORIES = ('code', 'config', 'data', 'doc')


@dataclass(frozen=True)
class RuleSetting:
    """One setting: its *kind* ('integer', 'switch', 'word' or 'list'), the *default* the rule uses when no config sets it,
    the lowest integer it takes, and the *words* it is one of (a list: each item is)."""
    kind: str
    default: Any = None
    minimum: Optional[int] = None
    words: Tuple[str, ...] = ()
    _was: str = field(default='', repr=False, kw_only=True)  # a built-in rule's name for it before 1.0

    def __post_init__(self) -> None:
        if self.kind not in _PROBLEMS:
            raise ValueError(f"unknown kind of rule setting {self.kind!r} (one of {', '.join(_PROBLEMS)})")

    def problem(self, value: Any) -> str:
        """Why *value* is none for this setting, '' when it is one."""
        return _PROBLEMS[self.kind](self, value)


def _integer_problem(setting: RuleSetting, value: Any) -> str:
    if not isinstance(value, int) or isinstance(value, bool):
        return 'is not an integer'
    if setting.minimum is not None and value < setting.minimum:
        return f'must be >= {setting.minimum}'
    return ''


def _switch_problem(setting: RuleSetting, value: Any) -> str:
    return '' if isinstance(value, bool) else 'is not true or false'


def _word_problem(setting: RuleSetting, value: Any) -> str:
    return '' if value in setting.words else f"is not one of {', '.join(setting.words)}"


def _list_problem(setting: RuleSetting, value: Any) -> str:
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        return 'is not a list of texts'  # an empty text is in every line
    if setting.words and not set(value) <= set(setting.words):
        return f"is not a list of {', '.join(setting.words)}"
    return ''


_PROBLEMS: Dict[str, Callable[[RuleSetting, Any], str]] = {
    'integer': _integer_problem, 'switch': _switch_problem, 'word': _word_problem, 'list': _list_problem,
}

# Every rule's settings. The default is the class's own ``enabled``; a severity the config sets is every finding's.
COMMON: Dict[str, RuleSetting] = {'enabled': RuleSetting('switch'), 'severity': RuleSetting('word', words=SEVERITIES)}


def settings_of(rule_class: Type['BaseRule']) -> Dict[str, RuleSetting]:
    """The settings *rule_class* has beside ``COMMON``."""
    if rule_class.skip_categories is None:
        return rule_class.settings
    skips = RuleSetting('list', sorted(rule_class.skip_categories), words=CONTENT_CATEGORIES)
    return {**rule_class.settings, 'skip_categories': skips}


def require_declared(rule_class: Type['BaseRule']) -> None:
    """Refuse to register a rule whose ``settings`` are not ``RuleSetting``s: no value could be judged."""
    settings = rule_class.settings
    if not isinstance(settings, dict) or not all(isinstance(setting, RuleSetting) for setting in settings.values()):
        raise TypeError(f"rule {rule_class.code}: settings must map each name to a RuleSetting")


class SettingProblem(NamedTuple):
    """A setting in a config file that does nothing (an unknown name) or, when *fails*, cannot be used."""
    fails: bool
    name: str
    message: str


def setting_problems(named: 'RuleWords', rule_classes: Sequence[Type['BaseRule']]) -> Iterator[SettingProblem]:
    """What is wrong with the block *named* for the rules of its code: a name must be a setting of one of them, and its
    value one for each that has it (a user's rule may share a built-in's code)."""
    declared = [{**settings_of(rule_class), **COMMON} for rule_class in rule_classes]
    known = sorted({name for settings in declared for name in settings})
    renamed = {setting._was: name for settings in declared for name, setting in settings.items() if setting._was}
    for name, value in (named.settings or {}).items():
        where = f"config {named.source}: {named.key}.{name}: "
        if name in renamed:
            yield SettingProblem(True, name, f"{where}this setting is named {renamed[name]}")
        elif name not in known:
            yield SettingProblem(False, str(name), f"{where}not a setting of that rule{did_you_mean(str(name), known)}, "
                                                   "so it was ignored")
        else:
            why = next(filter(None, (settings[name].problem(value) for settings in declared if name in settings)), '')
            if why:
                yield SettingProblem(True, name, f"{where}{value!r} {why}")
