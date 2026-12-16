"""Claude adapter renderer for text output."""

from typing import Any, Mapping

from ...rendering import TypeDispatchRenderer
from ...utils.results import outcome_of
from ...utils.warning_render import render_meta_warnings

from .render_sessions import (
    _render_claude_session_list,
    _render_claude_session_overview,
    _render_claude_files,
    _render_claude_file_sessions,
    _render_claude_history,
    _render_claude_chain,
    _render_claude_cross_session_search,
    _render_claude_search_results,
)
from .render_messages import (
    NO_DISPLAY,
    _tool_summary,
    _parse_assistant_blocks,
    _format_tool_params,
    _render_raw_block,
    _render_claude_tool_calls,
    _render_claude_tool_summary,
    _render_claude_thinking,
    _render_claude_user_messages,
    _render_claude_user_prompts,
    _render_claude_assistant_messages,
    _render_claude_message,
    _render_claude_message_range,
    _render_claude_filtered_results,
    _render_claude_messages,
    _render_claude_timeline,
    _render_claude_digest,
    _render_claude_exchanges,
)
from .render_system import (
    _render_claude_info,
    _render_claude_settings,
    _render_claude_plans,
    _render_claude_plan,
    _render_claude_config,
    _render_claude_memory,
    _render_claude_agents,
    _render_claude_agent,
    _render_claude_hooks,
    _render_claude_session_agents,
)
from .render_analytics import (
    _render_claude_analytics,
    _render_claude_errors,
    _render_claude_workflow,
    _render_claude_token_breakdown,
    _render_claude_context,
)


class ClaudeRenderer(TypeDispatchRenderer):
    """Renderer for Claude adapter results.

    Uses TypeDispatchRenderer for automatic routing to _render_{type}() methods.
    Rendering logic lives in render_sessions, render_messages, render_system,
    and render_analytics submodules.
    """

    # The router hands this renderer the request's display settings (``display_of``), not the answer (BACK-2996).
    ACCEPTS_DISPLAY = True

    @staticmethod
    def display_of(args: Any) -> dict:
        """What the text views read from the request: the snippet width (``--max-snippet-chars``) and the message
        range (``--range``). Neither is an answer field, so neither is in the JSON."""
        return {'max_snippet_chars': getattr(args, 'max_snippet_chars', None), 'range': getattr(args, 'range', None)}

    @classmethod
    def render_structure(cls, result: dict, format: str = 'text', display: Mapping[str, Any] = NO_DISPLAY) -> str | None:
        from ...utils.results import AnalysisCompleteness
        from .history import history_execution_facts
        from .info import info_execution_facts
        from .workspace_scan import workspace_execution_facts
        if (format == 'text' and (
                (result.get('type') == 'claude_history'
                 and history_execution_facts(result).completeness is AnalysisCompleteness.INCOMPLETE)
                or (result.get('type') == 'claude_info'
                    and info_execution_facts(result).completeness is AnalysisCompleteness.INCOMPLETE)
                or (result.get('type') in ('claude_plan', 'claude_agent', 'claude_plans', 'claude_agents', 'claude_memory', 'claude_hooks')
                    and workspace_execution_facts(result).completeness is AnalysisCompleteness.INCOMPLETE))):
            return cls._render_text(result)
        if format == 'json' or outcome_of(result) == 'failed':
            return super().render_structure(result, format)  # the base owns the JSON document and the failure detail
        return cls._render_text(result, display)

    # Session renderers
    _render_claude_session_list = staticmethod(_render_claude_session_list)
    _render_claude_session_overview = staticmethod(_render_claude_session_overview)
    _render_claude_files = staticmethod(_render_claude_files)
    _render_claude_file_sessions = staticmethod(_render_claude_file_sessions)
    _render_claude_history = staticmethod(_render_claude_history)
    _render_claude_chain = staticmethod(_render_claude_chain)
    _render_claude_cross_session_search = staticmethod(_render_claude_cross_session_search)
    _render_claude_search_results = staticmethod(_render_claude_search_results)

    # Message renderers
    _tool_summary = staticmethod(_tool_summary)
    _parse_assistant_blocks = staticmethod(_parse_assistant_blocks)
    _format_tool_params = staticmethod(_format_tool_params)
    _render_raw_block = staticmethod(_render_raw_block)
    _render_claude_tool_calls = staticmethod(_render_claude_tool_calls)
    _render_claude_tool_summary = staticmethod(_render_claude_tool_summary)
    _render_claude_thinking = staticmethod(_render_claude_thinking)
    _render_claude_user_messages = staticmethod(_render_claude_user_messages)
    _render_claude_user_prompts = staticmethod(_render_claude_user_prompts)
    _render_claude_assistant_messages = staticmethod(_render_claude_assistant_messages)
    _render_claude_message = staticmethod(_render_claude_message)
    _render_claude_message_range = staticmethod(_render_claude_message_range)
    _render_claude_filtered_results = staticmethod(_render_claude_filtered_results)
    _render_claude_messages = staticmethod(_render_claude_messages)
    _render_claude_timeline = staticmethod(_render_claude_timeline)
    _render_claude_digest = staticmethod(_render_claude_digest)
    _render_claude_exchanges = staticmethod(_render_claude_exchanges)

    # System renderers
    _render_claude_info = staticmethod(_render_claude_info)
    _render_claude_settings = staticmethod(_render_claude_settings)
    _render_claude_plans = staticmethod(_render_claude_plans)
    _render_claude_plan = staticmethod(_render_claude_plan)
    _render_claude_config = staticmethod(_render_claude_config)
    _render_claude_memory = staticmethod(_render_claude_memory)
    _render_claude_agents = staticmethod(_render_claude_agents)
    _render_claude_agent = staticmethod(_render_claude_agent)
    _render_claude_hooks = staticmethod(_render_claude_hooks)
    _render_claude_session_agents = staticmethod(_render_claude_session_agents)

    # Analytics renderers
    _render_claude_analytics = staticmethod(_render_claude_analytics)
    _render_claude_errors = staticmethod(_render_claude_errors)
    _render_claude_workflow = staticmethod(_render_claude_workflow)
    _render_claude_token_breakdown = staticmethod(_render_claude_token_breakdown)
    _render_claude_context = staticmethod(_render_claude_context)

    @classmethod
    def _render_text(cls, result: dict, display: Mapping[str, Any] = NO_DISPLAY) -> None:
        """Dispatch to type-specific renderer with custom fallback. A view marked ``takes_display`` is handed the
        request's display settings."""
        result_type = result.get('type', 'default')

        method_name = f'_render_{result_type}'
        method = getattr(cls, method_name, None)

        if method and callable(method):
            if getattr(method, 'takes_display', False):
                method(result, display)
            else:
                method(result)
        else:
            cls._render_fallback(result)
        # Every claude view prints its meta.warnings (e.g. other transcripts under the same
        # session name); no per-view renderer does.
        render_meta_warnings(result)

    @staticmethod
    def _render_fallback(result: dict) -> None:
        """Default fallback for unknown types."""
        result_type = result.get('type', 'unknown')
        session = result.get('session', 'unknown')
        print(f"Type: {result_type}")
        print(f"Session: {session}")
        print()

        skip = {'type', 'session', 'contract_version', 'source', 'source_type',
                'adapter', 'uri', 'timestamp'}
        for key, value in result.items():
            if key not in skip:
                if isinstance(value, (list, dict)) and len(str(value)) > 100:
                    print(f"{key}: [{type(value).__name__} with {len(value)} items]")
                else:
                    print(f"{key}: {value}")
