"""Renderer for help:// documentation adapter."""

import sys
from typing import Any, Dict, List, Optional

from reveal.registry import FALLBACK_SUPPORT_NOTE
from reveal.utils import print_json_result
from reveal.utils.formatting import command_entry, shell_command
from reveal.utils.warning_render import render_meta_warnings
from reveal.adapters.base import Stability, _ADAPTER_REGISTRY


# Stability badge/label are derived from each adapter's own STABILITY class
# attribute (reveal/adapters/base.py) — never a hand-maintained set here, so a
# new adapter can't silently render with the wrong badge (BACK-688).
# Display headings of the adapter groups (cli.handlers.introspection.adapter_group). They live with the
# renderer, not the CLI handler: a renderer that imported cli closed a 155-file import cycle (BACK-2215).
ADAPTER_GROUP_HEADINGS = {
    'ops': 'Hosting and server operations',
    'retired': 'Retired adapters',
}

_STABILITY_BADGES = {
    Stability.STABLE: "🟢",
    Stability.BETA: "🟡",
    Stability.PROJECT: "🎓",
    Stability.EXPERIMENTAL: "🔴",
}
_STABILITY_LABELS = {
    Stability.STABLE: "Stable 🟢",
    Stability.BETA: "Beta 🟡",
    Stability.PROJECT: "Project 🎓",
    Stability.EXPERIMENTAL: "Experimental 🔴",
}


def _adapter_stability(scheme: str) -> Stability:
    """Resolve an adapter scheme to its declared stability (BETA if unknown)."""
    cls = _ADAPTER_REGISTRY.get(scheme)
    return getattr(cls, "STABILITY", Stability.BETA) if cls is not None else Stability.BETA

# Display order for help_category sections. Categories are defined in
# VALID_HELP_CATEGORIES (reveal/adapters/help.py); this dict pairs each with
# its display label. Any category not listed here is silently ignored by the
# index renderer.
_CATEGORY_LABELS = (
    ('getting_started', 'Getting Started'),
    ('ai_guides', 'For AI Agents'),
    ('feature_guides', 'Feature Guides'),
    ('best_practices', 'Best Practices'),
    ('dev_guides', 'Development'),
)

# Per-topic display annotations shown after the token-cost line (e.g. flag
# aliases). Keep small — most guide metadata lives in frontmatter, but a few
# annotations are about CLI integration, not the doc itself.
_TOPIC_ANNOTATIONS = {
    'intro': "\n                     Recommended: Start here if you're new to reveal!",
    'agent': '\n                     Alias: --agent-help flag',
}


def _get_stability_badge(scheme: str) -> str:
    """Get stability badge emoji for an adapter, derived from its STABILITY attr."""
    return _STABILITY_BADGES[_adapter_stability(scheme)]


def _render_help_header() -> None:
    """Render help system header."""
    print("# Reveal Help System")
    print("**Purpose:** Progressive, explorable documentation")
    print("**Usage:** reveal help://<topic>")
    print()
    print("---")
    print()


def _render_dynamic_adapters_section(adapters: list, internal: Optional[list] = None) -> None:
    """Render dynamic adapters section.

    Args:
        adapters: List of adapter dicts with 'scheme' and 'description'
        internal: Registered schemes left out of the listing (reveal://), named
            so the count is not read as the whole registry
    """
    print("## 📦 DYNAMIC CONTENT (Runtime Discovery)")
    print()

    if not adapters:
        return

    live = [a for a in adapters if not a.get('retired')]
    retired = [a for a in adapters if a.get('retired')]
    print("### URI Adapters ({})".format(len(live)))
    print("Source: Live adapter registry")
    print("Updates: Automatic when new adapters added")
    print("Legend: 🟢 Stable | 🟡 Beta | 🎓 Project Adapters | 🔴 Experimental")
    print()
    for adapter in live:
        scheme = adapter['scheme']
        desc = adapter.get('description', 'No description')
        badge = _get_stability_badge(scheme)
        print(f"  {badge} {scheme}://      - {desc}")
        print(f"                 Details: reveal help://{scheme}")
    if retired:
        print()
        print("### Retired adapters ({}): still answer, with a note, until the cut release".format(len(retired)))
        print()
        for adapter in retired:
            scheme = adapter['scheme']
            print(f"  {scheme}://      - Use {adapter['replaced_by']}")
            print(f"                 Details: reveal help://{scheme}")
    if internal:
        names = ', '.join(f"{s}://" for s in internal)
        print(f"  Not listed: {names} (inspects reveal's own source) — reveal help://{internal[0]}")
    print()


def _render_static_guides_header() -> None:
    """Render static guides section header."""
    print("## 📄 STATIC GUIDES (Markdown Files)")
    print("Source: reveal/ and reveal/adapters/ directories")
    print("Location: Bundled with installation")
    print("Progressive disclosure: guides >200 lines show first section by default.")
    print("  Full guide: reveal help://<topic>/full")
    print()


def _render_guide_category(category_label: str, entries: list) -> None:
    """Render a category of guide entries.

    Args:
        category_label: Display name for the category section.
        entries: List of guide entry dicts (each has topic/file/description/
                 category/token_estimate). Already filtered to this category
                 and deduped by file path.
    """
    if not entries:
        return

    print(f"### {category_label}")
    for entry in entries:
        topic = entry['topic']
        description = entry.get('description') or 'Static guide'
        token_estimate = entry.get('token_estimate') or '~2,000'
        annotation = _TOPIC_ANNOTATIONS.get(topic, '')

        print(f"  {topic:16} - {description}")
        print(f"                     File: {entry['file']}")
        print(f"                     Token cost: {token_estimate} (full){annotation}")
        # BACK-929: adapter entries above get an actionable 'Details:' pointer;
        # guide entries previously didn't, an asymmetry with no reason behind it.
        print(f"                     Details: reveal help://{topic}")
    print()


def _render_special_topics_section() -> None:
    """Render special topics section."""
    print("## 🧭 SPECIAL TOPICS")
    print()
    print("  quick            - Compact intent router: decision tree + key commands")
    print("                     Type: Generated")
    print("                     Token cost: ~1,600 tokens (intent routing after --agent-help)")
    print()
    print("  adapters         - Summary of all URI adapters")
    print("                     Type: Generated")
    print("                     Token cost: ~2,300 tokens")
    print()
    print("  relationships    - Adapter ecosystem map: clusters, power pairs, cross-adapter workflows")
    print("                     Type: Generated")
    print("                     Token cost: ~1,300 tokens")
    print()


def _render_navigation_section() -> None:
    """Render navigation tips section."""
    print("---")
    print()
    print("## Navigation Tips")
    print()
    print("**Start here:**")
    print("  reveal help://              # This index")
    print()
    print("**New users:**")
    print("  reveal help://intro         # 5-minute introduction")
    print()
    print("**Bootstrap (AI agents):**")
    print("  reveal --agent-help        # 1. Agent orientation")
    print("  reveal help://quick        # 2. Choose a tool for your question")
    print("  reveal help://<topic>      # 3. Read its details")
    print("  reveal help://agent/full   # Complete reference when needed; size listed above")
    print()
    print("**Discover adapters:**")
    print("  reveal help://adapters       # Summary of all URI adapters")
    print("  reveal help://relationships  # Adapter ecosystem map: clusters and power pairs")
    print("  reveal help://schemas        # Machine-readable schemas (AI agents)")
    print("  reveal help://schemas/index  # Thin index of every adapter schema")
    print("  reveal help://schemas/all    # Full schema for every adapter, in one payload")
    print("  reveal help://examples       # Canonical query recipes by task")
    print("  reveal help://search --match <term>  # Full-text search when nothing above matches your phrasing")
    print()
    print("**What can reveal check / parse:**")
    print("  reveal help://rules          # Pattern-detection rule catalog")
    print("  reveal help://rules/C901     # One rule explained")
    print("  reveal help://profiles       # Rule profiles check takes")
    print("  reveal help://languages      # Supported languages and analyzer depth")
    print("  reveal help://languages/python        # One language (or .ext) in detail")
    print("  reveal help://capabilities/src/app.py # How one file will be read")
    print("  reveal help://flags          # Every command-line flag")
    print()
    print("**Learn specific feature:**")
    print("  reveal help://ast           # ast:// quick start (first section)")
    print("  reveal help://ast/full      # Complete ast:// guide")
    print()
    print("**Best practices:**")
    print("  reveal help://anti-patterns # Common mistakes to avoid")
    print("  reveal help://tricks        # Power user workflows")
    print()
    print("**Build your own adapters:**")
    print("  🎓 Project Adapters = Production-ready examples for specific projects")
    print("  reveal:// and claude:// show how to adapt reveal to YOUR project")
    print("  -> reveal help://adapter-authoring  # Learn how to build adapters")


def _select_index_entries(entries: list) -> Dict[str, list]:
    """Group categorized entries by help_category, deduped by file path.

    A guide file reachable via multiple topics (e.g. 'config' + 'configuration'
    both point to CONFIGURATION_GUIDE.md) appears once per category, under the
    shortest topic name. Aliases that share metadata with a canonical entry
    inherit the canonical's category — dedup-by-file picks one.
    """
    by_category: Dict[str, Dict[str, dict]] = {}
    for entry in entries:
        category = entry.get('category') or ''
        if not category:
            continue
        bucket = by_category.setdefault(category, {})
        existing = bucket.get(entry['file'])
        # Prefer the shortest topic (typically the canonical, e.g. 'mcp' over 'mcp-setup').
        if existing is None or len(entry['topic']) < len(existing['topic']):
            bucket[entry['file']] = entry
    return {
        category: sorted(files.values(), key=lambda e: e['topic'])
        for category, files in by_category.items()
    }


def _render_help_list_mode(data: Dict[str, Any]) -> None:
    """Render help system topic list (reveal help://)."""
    _render_help_header()

    adapters = [a for a in data.get('adapters', []) if a.get('has_help')]
    static = data.get('static_guides', [])

    _render_dynamic_adapters_section(adapters, data.get('internal_adapters'))

    if static:
        _render_static_guides_header()
        grouped = _select_index_entries(static)
        for category_key, label in _CATEGORY_LABELS:
            _render_guide_category(label, grouped.get(category_key, []))

    _render_special_topics_section()
    _render_navigation_section()


def _render_help_static_guide(data: Dict[str, Any]) -> None:
    """Render static guide from markdown file."""
    if 'error' in data:
        _render_error_detail(data)
        return

    # The guide's own text comes first: the source file it was read from is JSON's `file`, not an HTML comment above
    # the first heading (BACK-2899; --agent-help dropped the same comment in BACK-1894)
    print(data['content'])
    # BACK-847: cross-signpost note, e.g. help://schema vs help://schemas.
    if data.get('note'):
        print()
        print(f"Note: {data['note']}")
    # BACK-936: the same-named adapter's get_help() see_also pointers, when present.
    if data.get('see_also'):
        print()
        _render_help_see_also(data)
    # Long guides carry their onward pointer in the truncation footer; short
    # ones never truncate, so render an explicit 'next' when present (BACK-841).
    if data.get('next'):
        print()
        _render_schema_next(data)


def _render_help_adapter_summary(data: Dict[str, Any]) -> None:
    """Render summary of all adapters, code nouns first, then the ops family, then the retired schemes."""
    print(f"# URI Adapters ({data['count']} total)")
    print()
    adapters = data['adapters']
    for group in ('code', 'ops', 'retired'):
        members = sorted(s for s, info in adapters.items() if info.get('group', 'code') == group)
        if members and group in ADAPTER_GROUP_HEADINGS:
            print(f"# {ADAPTER_GROUP_HEADINGS[group]} ({len(members)})")
            print()
        for scheme in members:
            info = adapters[scheme]
            print(f"## {scheme}://")
            if group == 'retired':
                print(f"Use {info['replaced_by']}")
                print()
                continue
            print(f"{info['description']}")
            print(f"Syntax: {info['syntax']}")
            if info.get('example'):
                print(f"Example: {info['example']}")
            print()
    _render_schema_next(data)


def _render_workflows(content: list) -> None:
    """Render workflows section."""
    for workflow in content:
        print(f"## {workflow['name']}")
        if workflow.get('scenario'):
            print(f"Scenario: {workflow['scenario']}")
        print()
        for step in workflow.get('steps', []):
            print(f"  {step}")
        print()


def _render_try_now(content: list) -> None:
    """Render try-now section."""
    print("Run these in your current directory:")
    print()
    for cmd in content:
        print(f"  {cmd}")
    print()


def _render_anti_patterns(content: list) -> None:
    """Render anti-patterns section."""
    for ap in content:
        print(f"X {ap['bad']}")
        print(f"* {ap['good']}")
        if ap.get('why'):
            print(f"   Why: {ap['why']}")
        print()


_SECTION_RENDERERS = {
    'workflows': _render_workflows,
    'try-now': _render_try_now,
    'anti-patterns': _render_anti_patterns,
}


def _render_help_section(data: Dict[str, Any]) -> None:
    """Render specific help section (help://ast/workflows)."""
    if 'error' in data:
        _render_error_detail(data)
        return

    adapter = data.get('adapter', '')
    section = data.get('section', '')
    content = data.get('content', [])

    print(f"# {adapter}:// - {section}")
    print()

    renderer = _SECTION_RENDERERS.get(section)
    if renderer:
        renderer(content)

    # Breadcrumbs for section views
    print("---")
    print()
    print("## See Full Help")
    print(f"  -> reveal help://{adapter}")
    print()


# Section renderers - each handles one aspect of help documentation
def _render_help_detail_header(scheme: str, data: Dict[str, Any]) -> None:
    """Render help header with scheme, description, and metadata for detail mode."""
    # Stability classification — derived from the adapter's own STABILITY attr.
    stability = _STABILITY_LABELS[_adapter_stability(scheme)]

    # File-based analyzers have a different type label
    adapter_type = data.get('type', '')
    if adapter_type == 'file_analyzer':
        print(f"# {scheme} - {data.get('description', '')}")
        print()
        note = data.get('note', '')
        if note:
            print(f"**Note:** {note}")
            print()
        print(f"**Access:** reveal help://{scheme}")
        print()
        return

    print(f"# {scheme}:// - {data.get('description', '')}")
    print()
    print(f"**Source:** {scheme}.py adapter (dynamic)")
    print("**Type:** URI Adapter")
    print(f"**Stability:** {stability}")
    print(f"**Access:** reveal help://{scheme}")
    print()


def _render_help_syntax(data: Dict[str, Any]) -> None:
    """Render syntax section if present."""
    if data.get('syntax'):
        print(f"**Syntax:** `{data['syntax']}`")
        print()


def _render_help_operators(data: Dict[str, Any]) -> None:
    """Render operators section if present."""
    if data.get('operators'):
        print("## Operators")
        for op, desc in data['operators'].items():
            print(f"  {op:4} - {desc}")
        print()


def _render_help_filters(data: Dict[str, Any]) -> None:
    """Render filters section if present."""
    if data.get('filters'):
        print("## Filters")
        for name, desc in data['filters'].items():
            print(f"  {name:12} - {desc}")
        print()


def _render_help_features(data: Dict[str, Any]) -> None:
    """Render features list if present."""
    if data.get('features'):
        print("## Features")
        for feature in data['features']:
            print(f"  * {feature}")
        print()


def _render_help_categories(data: Dict[str, Any]) -> None:
    """Render categories section if present."""
    if data.get('categories'):
        print("## Categories")
        for cat, desc in data['categories'].items():
            print(f"  {cat:12} - {desc}")
        print()


def _render_help_examples(data: Dict[str, Any]) -> None:
    """Render examples section if present."""
    if data.get('examples'):
        print("## Examples")
        for ex in data['examples']:
            if isinstance(ex, dict):
                print(f"  {shell_command(ex['uri'])}")
                print(f"    -> {ex['description']}")
            else:
                print(f"  {ex}")
        print()


def _render_help_try_now(data: Dict[str, Any]) -> None:
    """Render try now commands if present."""
    if data.get('try_now'):
        print("## Try Now")
        print("  Run these in your current directory:")
        print()
        for cmd in data['try_now']:
            print(f"  {cmd}")
        print()


def _render_help_workflows(data: Dict[str, Any]) -> None:
    """Render workflows section if present."""
    if data.get('workflows'):
        print("## Workflows")
        for workflow in data['workflows']:
            print(f"  **{workflow['name']}**")
            if workflow.get('scenario'):
                print(f"  Scenario: {workflow['scenario']}")
            for step in workflow.get('steps', []):
                print(f"    {step}")
            print()


def _render_help_anti_patterns(data: Dict[str, Any]) -> None:
    """Render anti-patterns section if present."""
    if data.get('anti_patterns'):
        print("## Don't Do This")
        for ap in data['anti_patterns']:
            print(f"  X {ap['bad']}")
            print(f"  * {ap['good']}")
            if ap.get('why'):
                print(f"     Why: {ap['why']}")
            print()


def _render_help_notes(data: Dict[str, Any]) -> None:
    """Render notes section if present."""
    if data.get('notes'):
        print("## Notes")
        for note in data['notes']:
            print(f"  * {note}")
        print()


def _render_help_output_formats(data: Dict[str, Any]) -> None:
    """Render output formats if present."""
    if data.get('output_formats'):
        print(f"**Output formats:** {', '.join(data['output_formats'])}")
        print()


def _render_help_cli_flags(data: Dict[str, Any]) -> None:
    """Render CLI flags section if present."""
    flags = data.get('cli_flags')
    if not flags:
        return
    print("## CLI Flags")
    for flag in flags:
        if isinstance(flag, dict):
            print(f"  {flag['flag']}")
            if flag.get('description'):
                print(f"    {flag['description']}")
        else:
            print(f"  {flag}")
    print()


def _render_help_see_also(data: Dict[str, Any]) -> None:
    """Render see also section if present."""
    if data.get('see_also'):
        print("## See Also")
        for item in data['see_also']:
            print(f"  * {item}")
        print()


def _render_help_search(data: Dict[str, Any]) -> None:
    """Render reveal help://search --match <term> — full-text hits across the help corpus."""
    if 'error' in data:
        _render_error_detail(data)
        return

    raw_query = data.get('query', '')
    query = raw_query.get('match', '') if isinstance(raw_query, dict) else raw_query
    hits = data.get('hits', [])
    print(f"# Help Search: {query!r}")
    print()
    if not hits:
        print("No matches.")
        print()
    else:
        print(f"**{len(hits)} match(es):**")
        print()
        for hit in hits:
            label = hit.get('topic') or hit.get('scheme') or hit.get('task') or ''
            print(f"  [{hit.get('type', '?')}] {label}")
            snippet = hit.get('snippet')
            if snippet:
                print(f"    {snippet}")
            print(f"    -> {hit.get('command', '')}")
            print()
    _render_schema_next(data)


def _render_query_recipes_index(data: Dict[str, Any]) -> None:
    """Render bare help://examples — the task-category catalog listing."""
    available = data.get('available_tasks', [])
    print("# Query Recipes")
    print()
    print("**Usage:** `reveal help://examples/<task>`")
    print()
    print("## Available Tasks")
    for name in sorted(available):
        print(f"  {name}")
    print()
    print("## Examples")
    print("  reveal help://examples/quality")
    print("  reveal help://examples/security")
    print("  reveal help://examples/codebase")
    print()
    for line in data.get('see_also', []):
        print(f"See also: {line}")
    if data.get('see_also'):
        print()
    _render_schema_next(data)


def _render_query_recipes(data: Dict[str, Any]) -> None:
    """Render help://examples/<task> — canonical query recipes for a task."""
    if 'error' in data:
        _render_error_detail(data)
        return

    task = data.get('task', '')
    description = data.get('description', '')
    recipes = data.get('recipes', [])

    print(f"# Query Recipes: {task}")
    print()
    print(f"**Task:** {description}")
    print()

    if recipes:
        print("## Recipes")
        print()
        for recipe in recipes:
            goal = recipe.get('goal', '')
            query = recipe.get('query', '')
            desc = recipe.get('description', '')
            output_type = recipe.get('output_type', '')
            print(f"**{goal}**")
            print(f"  {shell_command(query)}")
            if desc:
                print(f"  -> {desc}")
            if output_type:
                print(f"  Output: {output_type}")
            print()

    print("---")
    print()
    print("## See Also")
    print("  reveal help://examples              # list all task categories")
    print("  reveal help://schemas/<adapter>     # adapter parameter reference")
    print()


def _render_adapter_schema_index(data: Dict[str, Any]) -> None:
    """Render bare help://schemas — the adapters that publish a schema."""
    print("# Adapter Schemas")
    print()
    print("**Usage:** `reveal help://schemas/<adapter>`")
    print()
    print("## Available Adapters")
    for name in data.get('available_adapters', []):
        print(f"  {name}")
    print()
    retired = data.get('retired_adapters') or {}
    if retired:
        print(f"## {ADAPTER_GROUP_HEADINGS['retired']} (they answer with a note until 1.0)")
        for name, replacement in retired.items():
            print(f"  {name:<12} use {replacement}")
        print()
    print("## Examples")
    print("  reveal help://schemas/ast")
    print("  reveal help://schemas/ssl")
    print("  reveal help://schemas/git")
    print()
    if data.get('note'):
        print(f"Note: {data['note']}")
        print()
    _render_schema_next(data)


def _render_error_detail(data: Dict[str, Any]) -> None:
    """The detail under a help:// error: its message and any example commands.

    The router has already printed the error line and exits 1 after this returns
    (cli/routing/uri._emit_result, BACK-1059). A page that names nothing has its message as its error (the help
    adapter's public diagnostic, BACK-2787), which that line already said, so it is not printed twice.
    """
    if data.get('message') and data['message'] != data.get('error'):
        print(data['message'], file=sys.stderr)
    for example in data.get('examples', []):
        print(f"  {example}", file=sys.stderr)


def _render_schema_header(adapter: str, description: str, uri_syntax: str) -> None:
    print(f"# {adapter}:// Schema")
    print()
    print(f"**Description:** {description}")
    if uri_syntax:
        print(f"**Syntax:** `{uri_syntax}`")
    print()


def _render_schema_query_params(query_params: Dict[str, Any]) -> None:
    if not query_params:
        return
    print("## Query Parameters")
    for name, param in query_params.items():
        if isinstance(param, str):
            print(f"  {name} — {param}")
        else:
            ptype = param.get('type', '')
            pdesc = param.get('description', '')
            ops = param.get('operators', [])
            examples = param.get('examples', [])
            print(f"  {name} ({ptype}) — {pdesc}")
            if ops:
                print(f"    operators: {' '.join(ops)}")
            if examples:
                print(f"    e.g. {', '.join(examples[:2])}")
    print()


def _render_schema_operators(operators: Dict[str, Any]) -> None:
    if not operators:
        return
    print("## Operators")
    for op, desc in operators.items():
        print(f"  {op:4} - {desc}")
    print()


def _render_schema_elements(elements: Any) -> None:
    if not elements:
        return
    print("## Elements (reveal <adapter>://<path>/<element>)")
    if isinstance(elements, dict):
        for name, elem in elements.items():
            edesc = elem.get('description', '') if isinstance(elem, dict) else elem
            print(f"  /{name:20} — {edesc}")
    else:
        for elem in elements:
            if isinstance(elem, dict):
                print(f"  /{elem.get('name', ''):20} — {elem.get('description', '')}")
            else:
                print(f"  {elem}")
    print()


def _render_schema_output_types(output_types: Any) -> None:
    if not output_types:
        return
    print("## Output Types")
    if isinstance(output_types, dict):
        for name, otype in output_types.items():
            odesc = otype.get('description', '') if isinstance(otype, dict) else otype
            print(f"  {name:30} — {odesc}")
    else:
        for otype in output_types:
            if isinstance(otype, str):
                print(f"  {otype}")
            else:
                print(f"  {otype.get('type', ''):30} — {otype.get('description', '')}")
    print()


def _render_schema_example_queries(example_queries: list) -> None:
    if not example_queries:
        return
    print("## Example Queries")
    for ex in example_queries:
        print(f"  {shell_command(ex.get('uri', ''))}")
        if ex.get('description'):
            print(f"    -> {ex['description']}")
        if ex.get('output_type'):
            print(f"    output_type: {ex['output_type']}")
    print()


def _render_schema_cli_flags(cli_flags) -> None:
    if not cli_flags:
        return
    print("## CLI Flags")
    if isinstance(cli_flags, dict):
        for flag_name, meta in cli_flags.items():
            print(f"  {flag_name}")
            if isinstance(meta, dict) and meta.get('description'):
                print(f"    {meta['description']}")
    else:
        for flag in cli_flags:
            if isinstance(flag, dict):
                print(f"  {flag['flag']}")
                if flag.get('description'):
                    print(f"    {flag['description']}")
            else:
                print(f"  {flag}")
    print()


def _render_schema_notes(notes: list) -> None:
    if not notes:
        return
    print("## Notes")
    for note in notes:
        print(f"  * {note}")
    print()


def _render_schema_next(data: Dict[str, Any]) -> None:
    """Render the 'next' pointer ladder computed by _summarize_schema/_get_output_type_schema.

    JSON output already carries this list (schema_data['next']); this is the
    text-format counterpart so the progressive-disclosure ladder is visible
    in the default output format too (BACK-845).
    """
    pointers = data.get('next')
    if not pointers:
        return
    print("## Next")
    for p in pointers:
        print(f"  -> {p}")
    print()


def _render_schema_footer(adapter: str) -> None:
    print("---")
    print()
    print("## See Also")
    print(f"  reveal help://{adapter}            # full help with workflows and examples")
    print("  reveal help://schemas               # list all adapter schemas")
    print()


def _render_output_type_schema(data: Dict[str, Any]) -> None:
    """Render help://schemas/<adapter>/<output_type> — one type's drill-down."""
    adapter = data.get('adapter', '')
    output_type = data.get('output_type', '')
    detail = data.get('detail', {}) or {}
    print(f"# {adapter}:// Schema — {output_type}")
    print()
    if detail.get('description'):
        print(f"**Description:** {detail['description']}")
        print()
    properties = (detail.get('schema') or {}).get('properties') or {}
    if properties:
        print("## Fields")
        for name, prop in properties.items():
            if not isinstance(prop, dict):
                continue
            ptype = prop.get('const', prop.get('type', ''))
            line = f"  {name}: {ptype}"
            if prop.get('description'):
                line += f" — {prop['description']}"
            print(line)
        print()
    _render_schema_next(data)
    print("---")
    print()
    print("## See Also")
    print(f"  reveal help://schemas/{adapter}            # back to adapter summary")
    print()


_SEVERITY_ICONS = {'low': 'ℹ️', 'medium': '⚠️', 'high': '❌', 'critical': '🚨'}


def rule_scope_lines(rule: Dict[str, Any]) -> List[str]:
    """The lines under a rule's row in a listing: the files it reads (unless every file) and the languages its
    correctness is verified on (BACK-466). One owner for help://rules and --rules."""
    patterns = rule.get('file_patterns', ['*'])
    patterns = [patterns] if isinstance(patterns, str) else patterns
    lines = []
    if patterns and patterns != ['*']:
        lines.append(f"             Files: {', '.join(patterns)}")
    verified = rule.get('verified_languages') or []
    if verified:
        lines.append(f"             Verified: {', '.join(verified)}")
    return lines


def _render_help_rules(data: Dict[str, Any]) -> None:
    """Render help://rules — the pattern-detection rule catalog (BACK-846)."""
    categories = data.get('categories', {})
    print(f"# {data.get('title', 'Pattern Detection Rules')}")
    print()
    for category, rules in categories.items():
        print(f"## {category.upper()} ({len(rules)})")
        for rule in rules:
            status = "✓" if rule.get('enabled') else "○"
            icon = _SEVERITY_ICONS.get(rule.get('severity', ''), '')
            opt_in = " [opt-in]" if not rule.get('enabled') else ""
            print(f"  {status} {rule.get('code', ''):8s} {icon} {rule.get('message', '')}{opt_in}")
            for line in rule_scope_lines(rule):
                print(line)
        print()
    enabled = data.get('enabled_count', 0)
    total = data.get('rule_count', 0)
    # Spelled out rather than the flag's "Total: N rules (M opt-in)", where N is
    # the *enabled* count and N + M is the real total — ambiguous enough that
    # restating it here unchanged would propagate the confusion.
    print(
        f"Total: {total} rules ({enabled} enabled, {total - enabled} opt-in — "
        f"enable via --select <code>)"
    )
    print("Rules that check reveal's own source are listed by: reveal help://rules --where internal=true")
    print()
    _render_schema_next(data)


def _render_help_languages(data: Dict[str, Any]) -> None:
    """Render help://languages — the supported-language catalog (BACK-846)."""
    explicit = data.get('explicit', [])
    fallback = data.get('fallback', [])
    print(f"# {data.get('title', 'Supported Languages')}")
    print()
    print(f"## Explicit Analyzers ({len(explicit)})")
    print("Full analysis with language-specific features")
    print()
    for entry in explicit:
        level = entry.get('conformance_level')
        tag = f" [{level}]" if level else ""
        marker = " *" if entry.get('content_dependent') else ""
        print(f"  {entry.get('name', ''):20} ({', '.join(entry.get('extensions', []))}){tag}{marker}")
    print()
    print(f"## Tree-sitter Fallback ({len(fallback)})")
    print(FALLBACK_SUPPORT_NOTE)
    print()
    for entry in fallback:
        print(f"  {entry.get('name', ''):20} ({', '.join(entry.get('extensions', []))})")
    print()
    print(f"Total: {data.get('language_count', 0)} languages supported")
    ambiguous = data.get('ambiguous_extensions', {})
    if ambiguous:
        print()
        print("* Content-dependent — analyzer chosen per-file, not by extension alone:")
        for ext, note in sorted(ambiguous.items()):
            print(f"  {ext}: {note}")
    print()
    _render_schema_next(data)


def _render_adapter_schema_all(data: Dict[str, Any]) -> None:
    """Render help://schemas/all (full) and help://schemas/index (thin) — BACK-840.

    Same payload build_discover_payload()/--discover already produces; this is
    its text-format rendering so the aggregate view is reachable from the URI
    tier (and therefore from MCP's reveal_query), not just the --discover flag.
    """
    adapters = data.get('adapters', {})
    thin = data.get('thin', False)
    label = 'Index' if thin else 'All'
    print(f"# Adapter Schemas — {label} ({data.get('adapter_count', len(adapters))} adapters)")
    print()
    if thin:
        for scheme, entry in adapters.items():
            if entry.get('retired'):
                print(f"  {scheme:<12} retired: use {entry.get('replaced_by', '')}")
                continue
            desc = entry.get('description', '')
            print(f"  {scheme:<12} {entry.get('uri_syntax', ''):<30} {desc}")
        print()
    else:
        for scheme, entry in adapters.items():
            if entry.get('retired'):
                print(f"## {scheme}:// (retired)")
                print(f"  Use {entry.get('replaced_by', '')}")
                print()
                continue
            print(f"## {scheme}://")
            if entry.get('description'):
                print(f"  {entry['description']}")
            print(f"  Syntax: {entry.get('uri_syntax', '')}")
            if entry.get('output_types'):
                print(f"  Output types: {', '.join(entry['output_types'])}")
            if entry.get('query_params'):
                print(f"  Query params: {', '.join(entry['query_params'])}")
            if entry.get('example_queries'):
                print(f"  Examples: {', '.join(entry['example_queries'][:3])}")
            print()
    if data.get('note'):
        print(f"Note: {data['note']}")
        print()
    _render_schema_next(data)
    print("---")
    print()
    print("## See Also")
    print("  reveal help://schemas/<adapter>     # full per-adapter schema")
    print()


def _render_adapter_schema(data: Dict[str, Any]) -> None:
    """Render help://schemas/<adapter> — machine-readable adapter schema."""
    if 'error' in data:
        _render_error_detail(data)
        return

    if 'detail' in data and 'output_type' in data:
        _render_output_type_schema(data)
        return

    adapter = data.get('adapter', '')
    _render_schema_header(adapter, data.get('description', ''), data.get('uri_syntax', ''))
    _render_schema_query_params(data.get('query_params', {}))
    _render_schema_operators(data.get('operators', {}))
    _render_schema_elements(data.get('elements', {}))
    _render_schema_output_types(data.get('output_types', {}))
    _render_schema_example_queries(data.get('example_queries', []))
    _render_schema_cli_flags(data.get('cli_flags', []))
    _render_schema_notes(data.get('notes', []))
    _render_schema_next(data)
    _render_schema_footer(adapter)


def _render_help_adapter_specific(data: Dict[str, Any]) -> None:
    """Render adapter-specific help documentation.

    Orchestrates rendering of all help sections in order.
    Each section is handled by a dedicated function for clarity.
    """
    if 'error' in data:
        _render_error_detail(data)
        return

    scheme = data.get('scheme', data.get('name', ''))

    # Render all sections in order
    _render_help_detail_header(scheme, data)
    _render_help_syntax(data)
    _render_help_operators(data)
    _render_help_filters(data)
    _render_help_features(data)
    _render_help_categories(data)
    _render_help_examples(data)
    _render_help_try_now(data)
    _render_help_workflows(data)
    _render_help_anti_patterns(data)
    _render_help_notes(data)
    _render_help_output_formats(data)
    _render_help_cli_flags(data)
    _render_help_see_also(data)
    _render_schema_next(data)


def _render_help_quick(data: Dict[str, Any]) -> None:
    """Render help://quick — the ladder, one heading per rung, then the task router."""
    print(f"\n{data.get('title', 'Reveal — Quick Reference')}\n")
    questions = {row['rung']: row['question'] for row in data.get('rungs', [])}
    heading = None
    for c in data.get('commands', []):
        if c.get('rung') in questions and c.get('rung') != heading:
            heading = c['rung']
            print(f"Rung {heading}, {questions[heading]}")
        print('\n'.join(command_entry(c['cmd'], c['description'])))
    decision_tree = data.get('decision_tree', [])
    if decision_tree:
        print()
        print("What do you want to do?")
        # Cap the column: one long cluster-coverage line would otherwise pad
        # every row (it was ~40% of the page's bytes).
        col_want = min(64, max(len(e['want']) for e in decision_tree))
        for e in decision_tree:
            print(f"  {e['want']:<{col_want}}  →  {e['use']}")
            print(f"    {e['example']}")
    next_steps = data.get('next_steps', [])
    if next_steps:
        print()
        print("More help:")
        for s in next_steps:
            print(f"  reveal {s}" if not s.startswith('reveal') else f"  {s}")
    print()


def _render_help_relationships(data: Dict[str, Any]) -> None:
    """Render help://relationships — adapter ecosystem map."""
    total = len(set(
        a for cluster in data.get('clusters', [])
        for a in cluster.get('adapters', [])
    ))
    print(f"\n# {data.get('title', 'Adapter Ecosystem')}")
    print()
    print(f"{total} adapters (including internal adapters such as reveal://) organized into {len(data.get('clusters', []))} functional clusters.")
    print()
    print("---")

    for cluster in data.get('clusters', []):
        print()
        adapters_str = ' · '.join(f"{a}://" for a in cluster['adapters'])
        print(f"## {cluster['name']}")
        print(f"  {adapters_str}")
        print()
        col = max(len(p[0]) for p in cluster['pairs']) if cluster['pairs'] else 0
        for from_a, to_a, desc in cluster['pairs']:
            print(f"  {from_a:<{col}}  ←→  {to_a:<{col}}  {desc}")
        print()

    power_pairs = data.get('power_pairs', [])
    if power_pairs:
        print("---")
        print()
        print("## Power Pairs  (best used together)")
        print()
        for pair in power_pairs:
            adapters = ' + '.join(f"{a}://" for a in pair['adapters'])
            print(f"  {adapters}")
            print(f"    {pair['description']}")
            print(f"    {pair['example']}")
            print()

    print("---")
    print()
    print("## More Help")
    print("  reveal help://              # full adapter list")
    print("  reveal help://quick         # command cheat-sheet")
    print("  reveal help://relationships --format=json  # machine-readable graph")
    print()


def render_rule(rule: Dict[str, Any]) -> None:
    """One rule's explanation (``rules.describe.describe_rule``): ``--explain CODE`` and ``help://rules/CODE``."""
    print(f"Rule: {rule['code']}")
    print(f"Message: {rule['message']}")
    print(f"Category: {rule['category']}")
    print(f"Severity: {rule['severity']}")
    print(f"File Patterns: {', '.join(rule['file_patterns'])}")
    if rule['uri_patterns']:
        print(f"URI Patterns: {', '.join(rule['uri_patterns'])}")
    if rule['verified_languages']:
        print(f"Verified on: {', '.join(rule['verified_languages'])} (BACK-432 correctness matrix)")
    print(f"Version: {rule['version']}")
    print(f"Enabled: {'Yes' if rule['enabled'] else 'No'}")
    _render_rule_thresholds(rule)

    print("\nDescription:")
    print(f"  {rule['description']}")

    if rule['compliant_example']:
        print("\nCompliant Example:")
        for line in rule['compliant_example'].strip().splitlines():  # boundary-ok: splitlines -- help example text
            print(f"  {line}")


def _render_rule_thresholds(rule: Dict[str, Any]) -> None:
    thresholds = rule['thresholds']
    if not thresholds:
        return
    print("\nThresholds:")
    for key, default in thresholds.items():
        print(f"  {key}: {default} (default)")
    print("\nConfigure in .reveal.yaml:")
    print("  rules:")
    print(f"    {rule['code']}:")
    for key, default in thresholds.items():
        print(f"      {key}: {default}  # change to suit your project")


def render_profiles(profiles: List[Dict[str, Any]]) -> None:
    """The rule profiles: ``--profiles`` and ``help://profiles``."""
    print("Available rule profiles\n")
    for p in profiles:
        builtin_tag = "" if p['builtin'] else " [project]"
        print(f"  {p['name']}{builtin_tag}")
        print(f"    {p['description']}")
        if p['select']:
            print(f"    select: {', '.join(p['select'])}")
        if p['ignore']:
            print(f"    ignore: {', '.join(p['ignore'])}")
        print()

    print("Usage: reveal check <path> --profile maintenance")
    print("       reveal check <path> --profile security --ignore N")


def _render_discovery_page(data: Dict[str, Any]) -> None:
    """The help:// pages that print what a discovery flag prints (BACK-1055): the producer's own record or text."""
    if 'error' in data:
        _render_error_detail(data)
        return
    kind = data['type']
    if kind == 'help_rule':
        render_rule(data['rule'])
    elif kind == 'help_profiles':
        render_profiles(data['profiles'])
    elif kind == 'help_capabilities':
        print(data['explanation'])
        print("\nCapabilities as data: --format json")
    else:  # help_language, help_flags: the producer's text
        print(data['content'])


def render_help(data: Dict[str, Any], output_format: str, list_mode: bool = False) -> None:
    """Render help content.

    Args:
        data: Help data from adapter
        output_format: Output format (text, json, grep)
        list_mode: True if listing all topics, False for specific topic
    """
    if output_format == 'json':
        print_json_result(data)
        return

    if list_mode:
        _render_help_list_mode(data)
    else:
        _render_help_element(data)
    # A print renderer, so the shared seam can't add these after it (emit_body): the text page
    # says what it left out as the JSON does, e.g. an adapter whose get_schema() raised (BACK-2254).
    render_meta_warnings(data)


def _render_help_element(data: Dict[str, Any]) -> None:
    """Dispatch one help topic to its renderer by result type."""
    help_type = data.get('type', 'unknown')

    renderers = {
        'static_guide': _render_help_static_guide,
        'static_help': _render_help_static_guide,
        'adapter_summary': _render_help_adapter_summary,
        'help_section': _render_help_section,
        'query_recipes': _render_query_recipes,
        'query_recipes_index': _render_query_recipes_index,
        'adapter_schema': _render_adapter_schema,
        'adapter_schema_index': _render_adapter_schema_index,
        'adapter_schema_all': _render_adapter_schema_all,
        'help_rules': _render_help_rules,
        'help_languages': _render_help_languages,
        'help_quick': _render_help_quick,
        'help_relationships': _render_help_relationships,
        'help_search': _render_help_search,
        **dict.fromkeys(('help_rule', 'help_profiles', 'help_language', 'help_capabilities', 'help_flags'),
                        _render_discovery_page),
    }

    renderer = renderers.get(help_type)
    if renderer:
        renderer(data)
    else:
        # Default: adapter-specific help
        _render_help_adapter_specific(data)
