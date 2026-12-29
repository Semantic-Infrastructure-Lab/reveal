"""Nested settings, as a config file or the command line gives them: merging two, and whether one is set."""

from typing import Any, Dict, Tuple


def deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """Deeply merge two configuration dictionaries.

    Merge rules:
    - Scalars (str, int, bool): override replaces base
    - Lists: override extends base (concatenate)
    - Dicts: recursive deep merge

    Args:
        base: Base configuration (lower precedence)
        override: Override configuration (higher precedence)

    Returns:
        Merged configuration dict
    """
    result = base.copy()

    for key, value in override.items():
        if key not in result:
            # New key from override
            result[key] = value

        elif isinstance(value, dict) and isinstance(result[key], dict):
            # Both dicts: recursive merge
            result[key] = deep_merge(result[key], value)

        elif isinstance(value, list) and isinstance(result[key], list):
            # Both lists: extend (concatenate)
            result[key] = result[key] + value

        else:
            # Scalar or type mismatch: override wins
            result[key] = value

    return result


def is_set(config: Any, key: Tuple[str, ...]) -> bool:
    """Whether *config* sets the nested *key*."""
    for part in key:
        if not isinstance(config, dict) or part not in config:
            return False
        config = config[part]
    return True
