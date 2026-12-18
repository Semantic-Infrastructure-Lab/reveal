"""URI and file routing for reveal CLI.

This module handles dispatching to the correct handler based on:
- URI scheme (env://, ast://, help://, json://, reveal://, etc.)
- File type (determined by extension)
- Directory handling

All URI adapters now use the renderer-based system (Phase 4 complete).

This package is split into focused submodules:
- uri.py   -- adapter/URI dispatch (handle_uri, generic_adapter_handler, etc.)
- file.py  -- file/directory dispatch (handle_file_or_directory, guards, etc.)
"""

import logging

logger = logging.getLogger(__name__)

from .uri import (
    handle_uri,
    generic_adapter_handler,
    handle_adapter,
    _build_check_kwargs,
    _build_render_opts,
    _handle_check_mode,
    _view_answer,
    _render_element,
    _build_adapter_kwargs,
    _apply_field_selection,
    _apply_budget_constraints,
    _apply_head_tail_range,
    _render_structure,
)

from .file import (
    handle_file_or_directory,
    reject_ignored_element,
    reject_ignored_path,
    reject_stdin_for_path_mode,
    reject_stdin_check,
    reject_stdin_element_flag,
    STDIN_BLIND_FLAGS,
    ELEMENT_LESS_FLAGS,
    ELEMENT_FLAGS,
    WHOLE_FILE_FLAGS,
    PATHLESS_FLAGS,
    _parse_file_line_syntax,
    _validate_path_exists,
    _stat_one_file,
    _collect_dir_stats,
    _render_dir_meta_text,
    _show_directory_meta,
    _parse_ext_arg,
    _build_ast_query_from_flags,
    _guard_hotspots_flag,
    _guard_nginx_flags,
    _guard_ssl_flags,
    _guard_cpanel_flags,
    _guard_letsencrypt_flags,
    _guard_autossl_flags,
    _guard_related_flags,
    _handle_directory_path,
    _handle_file_path,
)

# Re-export handle_file for backward compatibility
# (tests import it as `from reveal.cli.routing import handle_file`)
from ...file_handler import handle_file  # noqa: F401, E402

__all__ = [
    # URI dispatch
    'handle_uri',
    'generic_adapter_handler',
    'handle_adapter',
    '_build_check_kwargs',
    '_build_render_opts',
    '_handle_check_mode',
    '_view_answer',
    '_render_element',
    '_build_adapter_kwargs',
    '_apply_field_selection',
    '_apply_budget_constraints',
    '_apply_head_tail_range',
    '_render_structure',
    # File/directory dispatch
    'handle_file_or_directory',
    'reject_ignored_element',
    'reject_ignored_path',
    'reject_stdin_for_path_mode',
    'reject_stdin_check',
    'reject_stdin_element_flag',
    'STDIN_BLIND_FLAGS',
    'ELEMENT_LESS_FLAGS',
    'ELEMENT_FLAGS',
    'WHOLE_FILE_FLAGS',
    'PATHLESS_FLAGS',
    '_parse_file_line_syntax',
    '_validate_path_exists',
    '_stat_one_file',
    '_collect_dir_stats',
    '_render_dir_meta_text',
    '_show_directory_meta',
    '_parse_ext_arg',
    '_build_ast_query_from_flags',
    '_guard_hotspots_flag',
    '_guard_nginx_flags',
    '_guard_ssl_flags',
    '_guard_cpanel_flags',
    '_guard_letsencrypt_flags',
    '_guard_autossl_flags',
    '_guard_related_flags',
    '_handle_directory_path',
    '_handle_file_path',
    # Compat
    'handle_file',
]
