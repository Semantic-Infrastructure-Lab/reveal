"""Special mode handlers for reveal CLI.

These handlers implement --rules, --agent-help, --stdin, and other
special modes that exit early without processing files.

This package is split into focused submodules:
- introspection.py  -- informational flags (--rules, --adapters, --agent-help, etc.)
- batch.py          -- stdin processing (--stdin; one batch document with --format json)
- decorators.py     -- decorator statistics (--decorator-stats)
"""

from .introspection import (
    handle_list_supported,
    handle_languages,
    handle_adapters,
    handle_explain_file,
    handle_capabilities,
    handle_show_ast,
    handle_language_info,
    handle_agent_help,
    handle_schema,
    _get_schema,
    handle_rules_list,
    handle_profiles_list,
    handle_explain_rule,
    handle_discover,
    handle_list_schemas,
)

from .batch import (
    handle_stdin_mode,
    check_stdin_paths,
    _passes_ext_filter,
    _process_stdin_uri,
    _process_stdin_file,
)

from .decorators import (
    handle_decorator_stats,
    _collect_decorator_counts,
    _extract_decorators_from_file,
    _categorize_decorators,
    _print_decorator_category,
    _collect_file_decorators,
    _scan_python_files,
)

# Backward compatibility aliases (private names used in main.py)
_handle_list_supported = handle_list_supported
_handle_agent_help = handle_agent_help
_handle_rules_list = handle_rules_list
_handle_explain_rule = handle_explain_rule
_handle_stdin_mode = handle_stdin_mode
_handle_decorator_stats = handle_decorator_stats

__all__ = [
    # Introspection
    '_get_schema',
    'handle_list_supported',
    'handle_languages',
    'handle_adapters',
    'handle_explain_file',
    'handle_capabilities',
    'handle_show_ast',
    'handle_language_info',
    'handle_agent_help',
    'handle_schema',
    'handle_rules_list',
    'handle_profiles_list',
    'handle_explain_rule',
    'handle_discover',
    'handle_list_schemas',
    # Batch
    'handle_stdin_mode',
    'check_stdin_paths',
    '_passes_ext_filter',
    '_process_stdin_uri',
    '_process_stdin_file',
    # Decorators
    'handle_decorator_stats',
    '_collect_decorator_counts',
    '_extract_decorators_from_file',
    '_categorize_decorators',
    '_print_decorator_category',
    '_collect_file_decorators',
    '_scan_python_files',
    # Compat aliases
    '_handle_list_supported',
    '_handle_agent_help',
    '_handle_rules_list',
    '_handle_explain_rule',
    '_handle_stdin_mode',
    '_handle_decorator_stats',
]
