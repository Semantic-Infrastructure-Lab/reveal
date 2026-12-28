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
from typing import Any, Callable, Dict, Optional, Tuple

from .invocation_log import record_warning

logger = logging.getLogger(__name__)

# What a value the variable cannot use does (``EnvVar.bad_value``).
FAILS = 'fails'          # the answer that reads the setting exits 2 naming the variable
WARNS = 'warns'          # one config_env_invalid warning per invocation, and the default is used
NOTED = 'noted'          # a note on stderr, and the default is used
SILENT = 'silent'        # the default is used and nothing is said
OTHER_STATE = 'other'    # a switch: any word not in its list means the opposite state, and nothing is said
UNCHECKED = 'unchecked'  # every value is taken as given


def _trimmed_lower(raw: str) -> str:
    return raw.strip().lower()


@dataclass(frozen=True)
class EnvVar:
    """One variable. *default* None means the reader works it out (its docstring or the row's comment says how).

    A switch lists the words of one state, *on* or *off*; every other word is the opposite state. *fold* is applied to
    the value before it is compared. An integer may have a *minimum* (below it the value is unusable) or a *floor* (a
    lower value is raised to it). *config_key* is where a set value lands in the merged config.
    """
    name: str
    kind: str  # 'switch', 'integer', 'list', 'word', 'path', 'roots'
    default: Any
    bad_value: str
    on: Tuple[str, ...] = ()
    off: Tuple[str, ...] = ()
    fold: Callable[[str], str] = str
    minimum: Optional[int] = None
    floor: Optional[int] = None
    config_key: Tuple[str, ...] = ()


_ROWS: Tuple[EnvVar, ...] = (
    # Source selectors: they choose which config files are read. The metrics quality file also takes
    # true and yes for NO_CONFIG (adapters/stats/queries.get_quality_config, which reads it itself).
    EnvVar('REVEAL_NO_CONFIG', 'switch', False, OTHER_STATE, on=('1',)),
    EnvVar('REVEAL_CONFIG', 'path', None, FAILS),
    # The config loader's env layer, in the order applied.
    EnvVar('REVEAL_RULES_DISABLE', 'list', (), UNCHECKED, config_key=('rules', 'disable')),
    EnvVar('REVEAL_RULES_SELECT', 'list', (), UNCHECKED, config_key=('rules', 'select')),
    EnvVar('REVEAL_FORMAT', 'word', 'text', NOTED, config_key=('output', 'format')),
    EnvVar('REVEAL_IGNORE', 'list', (), UNCHECKED, config_key=('ignore',)),
    EnvVar('REVEAL_C901_THRESHOLD', 'integer', None, FAILS, config_key=('rules', 'C901', 'threshold')),  # the rule's own
    EnvVar('REVEAL_E501_MAX_LENGTH', 'integer', None, FAILS, config_key=('rules', 'E501', 'max_length')),  # the rule's own
    EnvVar('REVEAL_BREADCRUMBS', 'switch', None, OTHER_STATE, off=('0', 'false', 'no'), fold=str.lower,
           config_key=('display', 'breadcrumbs')),  # default: on at a terminal, off when piped
    # Limits.
    EnvVar('REVEAL_MAX_WORKERS', 'integer', None, WARNS, floor=1),  # default: each pool's own size
    EnvVar('REVEAL_I002_MAX_FILES', 'integer', None, WARNS, minimum=1),  # default: the import service's file cap
    EnvVar('REVEAL_I002_CYCLE_LIMIT', 'integer', 5000, WARNS, minimum=0),
    EnvVar('REVEAL_D005_MAX_FILES', 'integer', 5000, WARNS, minimum=1),
    EnvVar('REVEAL_T006_MAX_FILES', 'integer', 5000, WARNS, minimum=1),
    EnvVar('REVEAL_STRUCTURE_CACHE_MAX_FILES', 'integer', 100_000, WARNS),
    EnvVar('REVEAL_IMPORTS_CACHE_MAX_FILES', 'integer', 100_000, WARNS),
    # Caches, network, logs.
    EnvVar('REVEAL_DISK_CACHE', 'switch', True, OTHER_STATE, off=('0', 'false', 'no', 'off', ''), fold=_trimmed_lower),
    EnvVar('REVEAL_CACHE_DIR', 'path', '~/.reveal/cache', UNCHECKED),
    EnvVar('REVEAL_NO_UPDATE_CHECK', 'switch', False, OTHER_STATE, off=('',)),  # any text, 0 included, is on
    EnvVar('REVEAL_PERF_LOG', 'switch', False, OTHER_STATE, on=('1',)),
    EnvVar('REVEAL_PERF_LOG_PATH', 'path', '~/.reveal/perf.jsonl', UNCHECKED),
    EnvVar('REVEAL_MCP_ACCESS_LOG', 'switch', False, OTHER_STATE, on=('1',)),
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


def switch_state(row: EnvVar, raw: str) -> bool:
    """The state *raw* means for the switch *row*."""
    word = row.fold(raw)
    return word in row.on if row.on else word not in row.off


def env_on(name: str) -> bool:
    """Whether the declared switch *name* is on; its default when it is unset."""
    row = ENV_VARS[name]
    raw = os.environ.get(name)
    return bool(row.default) if raw is None else switch_state(row, raw)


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

    A value the row cannot use discloses a ``config_env_invalid`` warning once per invocation via
    ``record_warning`` (or logs at WARNING outside an invocation) and the default is returned.
    """
    row = ENV_VARS[name]
    fallback: int = row.default if default is None else default
    raw = env_text(name)
    if raw is None:
        return fallback
    value, why = parse_env_int(row, raw)
    if value is not None:
        return value
    entry = {
        'type': 'config_env_invalid',
        'code': 'config_env_invalid',
        'source': name,
        'message': f"{name}={raw!r} {why}; using default {fallback}",
    }
    if not record_warning(entry):
        logger.warning("Invalid %s=%r (%s); using default %d", name, raw, why.removeprefix('is '), fallback)
    return fallback
