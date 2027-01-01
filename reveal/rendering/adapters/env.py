"""Renderer for env:// environment variables adapter."""

from typing import Any, Dict

from reveal.utils import print_json_result
from reveal.utils.grep_rows import one_line


def render_env_structure(data: Dict[str, Any], output_format: str) -> None:
    """Render environment variables structure.

    Args:
        data: Environment data from adapter
        output_format: Output format (text, json, grep)
    """
    if output_format == 'json':
        print_json_result(data)
        return

    if output_format == 'grep':
        # One env://NAME:value line per variable and nothing else, so `| grep '^env://DB_'`
        # selects variables (BACK-1608: the text headings were printed here too).
        for variables in data['categories'].values():
            for var in variables:
                print(f"env://{var['name']}:{one_line(var['value'])}")
        return

    # Text format
    print(f"Environment Variables ({data['total_count']})")
    print()

    for category, variables in data['categories'].items():
        if not variables:
            continue

        print(f"{category} ({len(variables)}):")
        for var in variables:
            sensitive_marker = " (sensitive)" if var['sensitive'] else ""
            print(f"  {var['name']:<30s} {var['value']}{sensitive_marker}")
        print()


def render_env_variable(data: Dict[str, Any], output_format: str) -> None:
    """Render single environment variable.

    Args:
        data: Variable data from adapter
        output_format: Output format (text, json, grep)
    """
    if output_format == 'json':
        print_json_result(data)
        return

    if output_format == 'grep':
        print(f"env://{data['name']}:{one_line(data['value'])}")
        return

    # Text format
    print(f"Environment Variable: {data['name']}")
    print(f"Category: {data['category']}")
    print(f"Value: {data['value']}")
    if data['sensitive']:
        print("Warning: Sensitive - This variable appears to contain sensitive data")
        print("    Value is redacted on every output (text, JSON, the Python API, MCP)")
    print(f"Length: {data['length']} characters")
