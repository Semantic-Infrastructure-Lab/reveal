"""Every ``REVEAL_*`` environment variable, declared once: its kind, its default, and what a value it cannot use does.

A variable is read by naming its row here (``env_on``, ``env_text``, ``read_env_int``, or the config loader's env
layer, which is the rows with a ``config_key``), so none can be read without being declared. Readers not yet converted
still call ``os.environ`` themselves, but only for a declared name: ``tests/test_config_sources_back2275.py`` lists
them and fails on a new one.

This table lives in ``utils/`` because the disk cache and the update check read it, below ``config.py``.
"""

import logging
import os
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

from ..errors import ConfigValidationError
from .invocation_log import record_warning

logger = logging.getLogger(__name__)

# What a value the variable cannot use does (``EnvVar.bad_value``).
FAILS = 'fails'          # the answer that reads the setting exits 2 naming the variable
WARNS = 'warns'          # one config_env_invalid warning per invocation, and the default is used
SILENT = 'silent'        # the default is used and nothing is said
UNCHECKED = 'unchecked'  # every value is taken as given

# What an on/off variable takes, in any case; every switch takes the same words (BACK-3265).
ON_WORDS = ('1', 'true', 'yes', 'on')
OFF_WORDS = ('0', 'false', 'no', 'off')


# The kinds the config loader reads into a setting (config._ENV_PARSERS), and those only a reader of its own does.
CONFIG_KINDS = ('switch', 'integer', 'list')
KINDS = CONFIG_KINDS + ('word', 'path', 'roots')


@dataclass(frozen=True)
class EnvVar:
    """One variable. *default* None means the reader works it out (its docstring or the row's comment says how).

    A switch takes ``ON_WORDS`` and ``OFF_WORDS``; a blank one is unset, unless *blank* says which state it means. An
    integer may have a *minimum* (below it the value is unusable) or a *floor* (a lower value is raised to it). A word is
    one of *words*, spelled as listed.
    *config_key* is where a set value lands in the merged config.
    """
    name: str
    kind: str  # one of KINDS; of CONFIG_KINDS in a row with a config_key
    default: Any
    bad_value: str
    blank: Optional[bool] = None
    words: Tuple[str, ...] = ()
    minimum: Optional[int] = None
    floor: Optional[int] = None
    config_key: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.kind not in (CONFIG_KINDS if self.config_key else KINDS):
            raise ValueError(f"{self.name}: no reader for a variable of kind {self.kind!r}"
                             f"{' with a config_key' if self.config_key else ''}")


_ROWS: Tuple[EnvVar, ...] = (
    # Source selectors: they choose which config files are read.
    EnvVar('REVEAL_NO_CONFIG', 'switch', False, FAILS),
    EnvVar('REVEAL_CONFIG', 'path', None, FAILS),
    # The config loader's env layer, in the order applied.
    EnvVar('REVEAL_RULES_DISABLE', 'list', (), UNCHECKED, config_key=('rules', 'disable')),
    EnvVar('REVEAL_RULES_SELECT', 'list', (), UNCHECKED, config_key=('rules', 'select')),
    EnvVar('REVEAL_IGNORE', 'list', (), UNCHECKED, config_key=('ignore',)),
    EnvVar('REVEAL_C901_THRESHOLD', 'integer', None, FAILS, minimum=0, config_key=('rules', 'C901', 'threshold')),  # the rule's own
    EnvVar('REVEAL_E501_MAX_LENGTH', 'integer', None, FAILS, minimum=0,
           config_key=('rules', 'E501', 'max_length')),  # the rule's own
    # Default: on at a terminal, off when piped.
    EnvVar('REVEAL_BREADCRUMBS', 'switch', None, FAILS, config_key=('display', 'breadcrumbs')),
    # The default of --format.
    EnvVar('REVEAL_FORMAT', 'word', 'text', FAILS, words=('text', 'json', 'grep')),
    # Limits.
    EnvVar('REVEAL_MAX_WORKERS', 'integer', None, WARNS, floor=1),  # default: each pool's own size
    EnvVar('REVEAL_I002_MAX_FILES', 'integer', None, WARNS, minimum=1),  # default: the import service's file cap
    EnvVar('REVEAL_I002_CYCLE_LIMIT', 'integer', 5000, WARNS, minimum=0),
    EnvVar('REVEAL_D005_MAX_FILES', 'integer', 5000, WARNS, minimum=1),
    EnvVar('REVEAL_T006_MAX_FILES', 'integer', 5000, WARNS, minimum=1),
    EnvVar('REVEAL_STRUCTURE_CACHE_MAX_FILES', 'integer', 100_000, WARNS),
    EnvVar('REVEAL_IMPORTS_CACHE_MAX_FILES', 'integer', 100_000, WARNS),
    # Caches, network, logs.
    EnvVar('REVEAL_DISK_CACHE', 'switch', True, WARNS, blank=False),
    EnvVar('REVEAL_CACHE_DIR', 'path', '~/.reveal/cache', UNCHECKED),
    EnvVar('REVEAL_NO_UPDATE_CHECK', 'switch', False, WARNS),
    EnvVar('REVEAL_PERF_LOG', 'switch', False, WARNS),
    EnvVar('REVEAL_PERF_LOG_PATH', 'path', '~/.reveal/perf.jsonl', UNCHECKED),
    EnvVar('REVEAL_MCP_ACCESS_LOG', 'switch', False, WARNS),
    EnvVar('REVEAL_MCP_ACCESS_LOG_PATH', 'path', '~/.reveal/mcp_access.jsonl', UNCHECKED),
    # A word that trusts every project (1, all, true, yes), else the project roots to trust.
    EnvVar('REVEAL_TRUST_PROJECT_PLUGINS', 'roots', (), UNCHECKED),
    # Where the claude and codex transcripts are. A None default follows from the client's own location.
    EnvVar('REVEAL_CLAUDE_HOME', 'path', None, UNCHECKED),
    EnvVar('REVEAL_CLAUDE_JSON', 'path', None, UNCHECKED),
    EnvVar('REVEAL_CLAUDE_DIR', 'path', None, UNCHECKED),
    EnvVar('REVEAL_CLAUDE_BASE_PATH', 'path', None, UNCHECKED),
    EnvVar('REVEAL_SESSIONS_DIR', 'path', None, UNCHECKED),
    EnvVar('REVEAL_CODEX_HOME', 'path', None, UNCHECKED),
    EnvVar('REVEAL_CODEX_DB', 'path', None, UNCHECKED),
    # The V rules, for reveal's own checkout.
    EnvVar('REVEAL_DEV_ROOT', 'path', None, SILENT),
    EnvVar('REVEAL_RELEASE_GAP_DAYS', 'integer', 3, SILENT),
)

ENV_VARS: Dict[str, EnvVar] = {row.name: row for row in _ROWS}


def env_text(name: str) -> Optional[str]:
    """The value of the declared variable *name*; None when it is unset or empty."""
    return os.environ.get(ENV_VARS[name].name) or None


def _unusable(row: EnvVar, raw: str, why: str) -> ConfigValidationError:
    return ConfigValidationError(f"{row.name}={raw!r} {why}; fix or unset {row.name}")


def require_env_word(name: str) -> None:
    """Fail the request (exit 2) when the declared word *name* is set to none of its words."""
    row, raw = ENV_VARS[name], env_text(name)
    if raw is not None and raw not in row.words:
        raise _unusable(row, raw, f"is not one of {', '.join(row.words)}")


# A configuration problem that leaves the answer's settings known is a ``meta.warnings`` entry of this
# type (BACK-2659, COMMAND_MODEL "Transports"): the answer carries it in its JSON, and says it once on
# stderr otherwise (an unknown key, a standalone adapter file). A setting the answer reads that could not
# be used is not a warning but a failure of the request (COMMAND_MODEL "Configuration failures",
# BACK-2677): RevealConfig.require raises when an answer reads it.
CONFIG_WARNING = 'config_warning'


def config_warning(code: str, message: str, path: Optional[str] = None, **fields: Any) -> Dict[str, Any]:
    """A ``config_warning`` entry; *path* is the config file (POSIX) or the variable's name, when
    one is known (a rule's merged settings come from no single file)."""
    entry: Dict[str, Any] = {'type': CONFIG_WARNING, 'code': code, 'message': message}
    if path is not None:
        entry['path'] = path
    return {**entry, **fields}


def _default_used(row: EnvVar, raw: str, why: str, fallback: Any) -> None:
    """Disclose, once per invocation (at WARNING outside one), that *row*'s value is unusable and *fallback* is used.
    A default the readers work out is not named: each pool sizes itself, and every size read as another problem."""
    used = 'its default' if row.default is None else f'default {fallback}'
    entry = config_warning('config_env_invalid', f"{row.name}={raw!r} {why}; using {used}", row.name)
    if not record_warning(entry):
        logger.warning("Invalid %s=%r (%s); using default %s", row.name, raw, why.removeprefix('is '), fallback)


def parse_env_switch(row: EnvVar, raw: str) -> Tuple[Optional[bool], str]:
    """``(state, '')`` for the switch *row*, None when *raw* is blank and that is unset; ``(None, why)`` for a word that
    means neither state."""
    word = raw.strip().lower()
    if word in ON_WORDS:
        return True, ''
    if word in OFF_WORDS:
        return False, ''
    if not word:
        return row.blank, ''
    return None, f"is not one of {', '.join(ON_WORDS + OFF_WORDS)}"


def env_on(name: str) -> bool:
    """Whether the declared switch *name* is on; its default when it is unset. A word that means neither state fails
    the request or warns and gives the default, as its row says."""
    row = ENV_VARS[name]
    raw = os.environ.get(name)
    if raw is None:
        return bool(row.default)
    state, why = parse_env_switch(row, raw)
    if why and row.bad_value == FAILS:
        raise _unusable(row, raw, why)
    if why:
        _default_used(row, raw, why, 'on' if row.default else 'off')
    return bool(row.default) if state is None else state


def parse_env_int(row: EnvVar, raw: str) -> Tuple[Optional[int], str]:
    """``(value, '')``, or ``(None, why)`` when *raw* is no value for the integer *row*."""
    try:
        value = int(raw)
    except ValueError:
        return None, 'is not an integer'
    if row.minimum is not None and value < row.minimum:
        return None, f'must be >= {row.minimum}'
    return (value if row.floor is None else max(row.floor, value)), ''


def read_env_int(name: str, default: Optional[int] = None) -> int:
    """Read the declared integer *name* (BACK-2930). *default* is for a row that leaves it to the reader.

    A value the row cannot use is disclosed (``_default_used``) and the default is returned.
    """
    row = ENV_VARS[name]
    fallback: int = row.default if default is None else default
    raw = env_text(name)
    if raw is None:
        return fallback
    value, why = parse_env_int(row, raw)
    if value is not None:
        return value
    _default_used(row, raw, why, fallback)
    return fallback
