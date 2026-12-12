"""Query and filtering functions for stats adapter."""

import copy
import logging
from pathlib import Path
from typing import Dict, Any, Optional, cast

from ...config import config_load_failed_warning, note_config_warning
from ...utils.path_utils import failure_of, resolve_project_root
from ...utils.query import compare_values
from .issue_count import DEPRECATED_FIELDS

logger = logging.getLogger(__name__)


# Quality scoring defaults - configurable via .reveal/stats-quality.yaml
QUALITY_DEFAULTS = {
    'thresholds': {
        'complexity_target': 10,       # Functions above this get penalized
        'function_length_target': 50,  # Lines; functions above this penalized
        'deep_nesting_depth': 4,       # Nesting beyond this penalized
    },
    'penalties': {
        'complexity': {
            'multiplier': 3,           # Points lost per unit above target
            'max': 30,                 # Maximum penalty
        },
        'length': {
            'divisor': 2,              # Points lost = (excess / divisor)
            'max': 20,
        },
        'ratios': {
            'multiplier': 50,          # For long_func_ratio, deep_nesting_ratio
            'max': 25,
        },
        # Per file-local check detection (BACK-1884; was `check_issues`, still read from a
        # config file, with a deprecated_config_key warning).
        'local_check_issues': {
            'critical': 10,            # Points lost per CRITICAL detection
            'high': 5,                 # Points lost per HIGH detection
            'medium': 2,               # Points lost per MEDIUM detection
            'low': 0.5,                # Points lost per LOW detection
            'max': 40,                 # Maximum total penalty from check issues
        },
    }
}


def _validate_quality_number(config_path: Path, key: str, value: Any) -> None:
    from ...errors import ConfigValidationError
    from ...utils.path_utils import to_posix
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise ConfigValidationError(
            f"config {to_posix(config_path)}: {key} must be a non-negative number, got {value!r}; "
            "fix or remove that value"
        )


def _merge_quality_section(config: Dict[str, Any], loaded: Dict[str, Any], key: str,
                           config_path: Path) -> None:
    """Merge a single config section (thresholds or penalties) in-place, failing closed on invalid shapes."""
    from ...errors import ConfigValidationError
    from ...utils.path_utils import to_posix
    if key not in loaded:
        return
    raw_section = loaded[key]
    if not isinstance(raw_section, dict):
        raise ConfigValidationError(
            f"config {to_posix(config_path)}: {key} must be a mapping; fix or remove that value"
        )
    if not isinstance(config.get(key), dict):
        return
    loaded_section = cast(Dict[str, Any], raw_section)
    config_section = cast(Dict[str, Any], config[key])
    if key == 'penalties':
        for subkey, subval in loaded_section.items():
            if not isinstance(subval, dict):
                raise ConfigValidationError(
                    f"config {to_posix(config_path)}: penalties.{subkey} must be a mapping; fix or remove that value"
                )
            for k, v in subval.items():
                _validate_quality_number(config_path, f"penalties.{subkey}.{k}", v)
            if subkey in config_section:
                config_section[subkey].update(subval)
    else:
        for k, v in loaded_section.items():
            _validate_quality_number(config_path, f"thresholds.{k}", v)
        config_section.update(loaded_section)


def _read_deprecated_penalty_key(config_path: Path, config: Dict[str, Any], loaded: Dict[str, Any]) -> Dict[str, Any]:
    """Read the pre-BACK-1884 ``penalties.check_issues`` key as ``local_check_issues``.

    The new key wins when a file has both. Each use is recorded in ``config['deprecations']``,
    which the adapter turns into a ``deprecated_config_key`` warning on every result.
    """
    from .issue_count import COUNT_FIELD, DEPRECATED_PENALTY_KEY
    penalties = loaded.get('penalties')
    if not isinstance(penalties, dict) or DEPRECATED_PENALTY_KEY not in penalties:
        return loaded
    renamed = dict(penalties)
    old_value = renamed.pop(DEPRECATED_PENALTY_KEY)
    renamed.setdefault(COUNT_FIELD, old_value)
    config.setdefault('deprecations', []).append(
        f"{config_path}: penalties.{DEPRECATED_PENALTY_KEY} is deprecated, the penalty applies to "
        f"file-local rules only and is now penalties.{COUNT_FIELD}; the old key is still read")
    return {**loaded, 'penalties': renamed}


def _apply_yaml_config_file(config_path: Path, config: Dict[str, Any]) -> bool:
    """Load a YAML config file and merge into config. Returns True if merged."""
    import yaml
    from ...errors import ConfigValidationError
    from ...utils.path_utils import to_posix
    if not config_path.exists():
        return False
    with open(config_path, encoding='utf-8') as f:
        loaded_raw = yaml.safe_load(f)
    if loaded_raw is None:
        return True
    if not isinstance(loaded_raw, dict):
        raise ConfigValidationError(
            f"config {to_posix(config_path)}: top-level value must be a mapping; fix or remove that file"
        )
    loaded: Dict[str, Any] = _read_deprecated_penalty_key(config_path, config, loaded_raw)
    for key in ['thresholds', 'penalties']:
        _merge_quality_section(config, loaded, key, config_path)
    return True


def get_quality_config(path: Path) -> Dict[str, Any]:
    """Load quality scoring configuration.

    Config search order, the first file found wins and files are not merged:
    1. .reveal/stats-quality.yaml in the scanned directory (a file's own directory for a file),
       then in each parent up to the project root, so ``metrics://src`` scores like
       ``metrics://.`` (BACK-2238); the nearest file wins
    3. ~/.config/reveal/stats-quality.yaml (user)
    4. Hardcoded QUALITY_DEFAULTS (fallback)

    Fails closed (BACK-2681): unreadable or invalid YAML raises ``ConfigLoadError`` (exit 3),
    and malformed section/value types raise ``ConfigValidationError`` (exit 2).
    Honors ``REVEAL_NO_CONFIG=1`` to bypass all quality config files.
    """
    import os
    from ...errors import ConfigLoadError
    from ...utils.path_utils import to_posix
    config = copy.deepcopy(QUALITY_DEFAULTS)
    if os.environ.get('REVEAL_NO_CONFIG', '').lower() in ('1', 'true', 'yes'):
        return config

    scanned = (path if path.is_dir() else path.parent).resolve()  # one spelling, so the walk meets the root
    project_root = resolve_project_root(scanned)
    config_paths = []
    for directory in (scanned, *scanned.parents):
        config_paths.append(directory / '.reveal' / 'stats-quality.yaml')
        if project_root is None or directory == project_root:
            break
    config_paths.append(Path.home() / '.config' / 'reveal' / 'stats-quality.yaml')

    import yaml
    for config_path in config_paths:
        try:
            if _apply_yaml_config_file(config_path, config):
                break
        except (OSError, yaml.YAMLError) as e:
            why = failure_of(e).cause.split('\n', 1)[0]
            raise ConfigLoadError(
                f"config {to_posix(config_path)} could not be loaded ({why}), so quality thresholds "
                "are unknown; fix the file, or set REVEAL_NO_CONFIG=1 to run without config"
            ) from e

    return config


# Short names for nested fields, in ?sort= and the filters.
_FIELD_ALIASES = {
    'lines': 'lines.total',
    'code_lines': 'lines.code',
    'comment_lines': 'lines.comments',
    'complexity': 'complexity.average',
    'avg_complexity': 'complexity.average',  # the taught name of the file average (BACK-2621)
    'max_complexity': 'complexity.max',
    'functions': 'elements.functions',
    'classes': 'elements.classes',
    'quality': 'quality.score',
}

# What an unknown ?sort= field suggests instead (BACK-1644).
SORT_FIELDS = ('file', *_FIELD_ALIASES)


def field_value(stats: Dict[str, Any], field: str) -> Any:
    """Extract field value from stats dict.

    Supports nested fields like 'lines.total', 'complexity.average', etc.

    Args:
        stats: File statistics dict
        field: Field name (may include dots for nesting)

    Returns:
        Field value or None if not found
    """
    field_path = _FIELD_ALIASES.get(field, field)
    field_path = DEPRECATED_FIELDS.get(field_path, field_path)  # BACK-1884: the old name still answers

    # Navigate nested structure
    value = stats
    for part in field_path.split('.'):
        if isinstance(value, dict) and part in value:
            value = value[part]
        else:
            return None

    return value


def compare(value: Any, op: str, target: Any) -> bool:
    """Compare a value against a target using an operator.

    Uses unified compare_values() from query.py to eliminate duplication.

    Args:
        value: The value to compare
        op: Comparison operator (>, <, >=, <=, ==, =, !=, ~=, ..)
        target: The target value

    Returns:
        True if comparison passes
    """
    return compare_values(
        value,
        op,
        target,
        options={
            'allow_list_any': False,  # Stats doesn't have list fields
            'case_sensitive': False,
            'coerce_numeric': True,
            'none_matches_not_equal': False  # Stats: None doesn't match anything
        }
    )


def matches_filters(stats: Dict[str, Any], query_filters: list, field_value_func, compare_func) -> bool:
    """Whether file stats match every filter (ANDed): where's terms, the legacy thresholds already
    translated into them (min_lines=N is lines>=N, BACK-2621).

    Args:
        stats: File statistics
        query_filters: Parsed filter expressions (lines>50, complexity=5..15, ...)
        field_value_func: Function to extract field values
        compare_func: Function to compare values
    """
    for qf in query_filters:
        value = field_value_func(stats, qf.field)
        if not compare_func(value, qf.op, qf.value):
            return False
    return True
