"""Formatting functions for reveal adapter output."""

import json
from typing import Dict, List, Any


def format_output(structure: Dict[str, Any], format_type: str = 'text') -> str:
    """Format reveal structure for display.

    Args:
        structure: Structure dict from get_structure()
        format_type: Output format (text or json)

    Returns:
        Formatted string
    """
    if format_type == 'json':
        return json.dumps(structure, indent=2)

    # Text format for default reveal structure
    lines = []
    lines.append("# Reveal Internal Structure\n")

    # Metadata
    meta = structure['metadata']
    lines.append(f"**Root**: {meta['root']}")
    lines.append(f"**Analyzers**: {meta['analyzers_count']}")
    lines.append(f"**Adapters**: {meta['adapters_count']}")
    lines.append(f"**Rules**: {meta['rules_count']}\n")

    # Analyzers
    if structure.get('analyzers'):
        lines.append("## Analyzers\n")
        for analyzer in structure['analyzers']:
            lines.append(f"  • {analyzer['name']:<20} {analyzer['path']}")
        lines.append("")

    # Adapters
    if structure.get('adapters'):
        lines.append("## Adapters\n")
        for adapter in structure['adapters']:
            help_marker = "✓" if adapter['has_help'] else " "
            lines.append(f"  [{help_marker}] {adapter['scheme']+'://':<15} {adapter['class']}")
        lines.append("")

    if structure.get('rules'):
        lines.extend(_format_rules_section(structure['rules']))

    return '\n'.join(lines)


def _format_rules_section(rules: List[Dict[str, Any]]) -> List[str]:
    """Format rules grouped by category into a list of lines."""
    by_category: Dict[str, List[Dict[str, Any]]] = {}
    for rule in rules:
        by_category.setdefault(rule['category'], []).append(rule)

    lines = ["## Rules by Category\n"]
    for category, cat_rules in sorted(by_category.items()):
        lines.append(f"### {category.title()}")
        for rule in cat_rules:
            lines.append(f"  • {rule['code']:<8} {rule['path']}")
        lines.append("")
    return lines
