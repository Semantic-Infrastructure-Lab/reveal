"""Renderer for markdown:// query results."""

from typing import Any, Dict, Sequence

from reveal.utils import print_json_result
from reveal.utils.grep_rows import one_line
from reveal.utils.results import uncut_total
from reveal.utils.warning_render import rule_text_lines


def render_markdown_query(data: Dict[str, Any], output_format: str,
                          single_file: bool = False) -> None:
    """Render markdown query results.

    Args:
        data: Query results from MarkdownQueryAdapter
        output_format: Output format (text, json, grep)
        single_file: True if rendering a single file's details
    """
    if output_format == 'json':
        print_json_result(data)
        return

    if data.get('type') == 'markdown_link_graph':
        _render_link_graph(data, output_format)
    elif data.get('type') == 'markdown_backlinks':
        _render_backlinks(data, output_format)
    elif data.get('type') == 'markdown_aggregate':
        _render_aggregate(data, output_format)
    elif data.get('type') == 'markdown_frontmatter_lint':
        _render_lint(data, output_format)
    elif single_file:
        _render_single_file(data, output_format)
    else:
        _render_query_results(data, output_format)


def _render_link_graph(data: Dict[str, Any], output_format: str) -> None:
    """Render markdown cross-file link graph."""
    if output_format == 'grep':
        for node in data.get('nodes', []):
            for target in node['links_to']:
                print(f"{node['file']}\t{target}")
        return

    total = data.get('total_files', 0)
    edges = data.get('total_edges', 0)
    isolated = data.get('isolated', [])
    orphans = data.get('orphans', [])
    source = data.get('source', '')
    print(f'Link graph: {source}')
    print(f'{total} files  |  {edges} edges  |  {uncut_total(data, "orphans")} orphans  |  {uncut_total(data, "isolated")} isolated')

    nodes = [n for n in data.get('nodes', []) if n['links_to'] or n['linked_by']]
    if nodes:
        print()
        for node in nodes:
            linked_by_count = len(node['linked_by'])
            linked_by_str = f'  (linked by {linked_by_count})' if linked_by_count else ''
            print(f'{node["file"]}{linked_by_str}')
            for target in node['links_to']:
                print(f'  → {target}')

    # One number per word, as the header counts them (an isolated doc is an orphan too); the definitions are the
    # Rules pointer's (meta.known_limits, BACK-2599).
    _print_file_list('Orphans', orphans, uncut_total(data, 'orphans'))
    _print_file_list('Isolated', isolated, uncut_total(data, 'isolated'))
    _print_rules(data)


def _print_rules(data: Dict[str, Any]) -> None:
    lines = rule_text_lines(data, fields=('meta.known_limits',), standing_types=frozenset())
    if lines:
        print()
        for line in lines:
            print(line)


def _print_file_list(title: str, files: list, total: int) -> None:
    """A titled, counted list of files; nothing at all when the list is empty."""
    if not files:
        return
    print()
    print(f'{title} ({total}):')
    for f in files:
        print(f'  {f}')


def _render_backlinks(data: Dict[str, Any], output_format: str) -> None:
    """Render backlinks for a single target doc."""
    target = data.get('target', '?')

    if output_format == 'grep':
        if not data.get('found'):
            return
        for src in data.get('linked_by', []):
            print(f"{src}\t{target}")
        return

    if not data.get('found'):
        if data.get('ambiguous'):
            print(f"Ambiguous target '{target}' — matches multiple files:")
            for c in data.get('candidates', []):
                print(f'  {c}')
            print('Use a full relative path to disambiguate.')
        else:
            total = data.get('total_files', 0)
            print(f"No markdown file matching '{target}' found ({total} files scanned).")
        return

    linked_by = data.get('linked_by', [])
    links_to = data.get('links_to', [])
    print(f'Backlinks: {target}')
    print()
    print(f"Linked by ({uncut_total(data, 'linked_by')}):")
    if linked_by:
        for src in linked_by:
            print(f'  ← {src}')
    elif any(w.get('type') in ('analysis_incomplete', 'unreadable_files')
             for w in data.get('meta', {}).get('warnings', [])):
        print('  (none observed — inbound links may be missing)')
    else:
        print('  (none — safe to rename/remove without breaking inbound links)')
    print()
    print(f"Links to ({uncut_total(data, 'links_to')}):")
    for tgt in links_to:
        print(f'  → {tgt}')


def _render_aggregate(data: Dict[str, Any], output_format: str) -> None:
    """Render frontmatter field frequency table."""
    if output_format == 'grep':
        for entry in data.get('aggregate', []):
            print(f"{one_line(entry['value'])}\t{entry['count']}")
        return

    field = data.get('field', '?')
    source = data.get('source', '.')
    matched = data.get('matched_files', 0)
    total = data.get('total_files', 0)
    missing = data.get('files_missing_field', 0)

    print(f"Aggregate: {field}")
    print(f"Source: {source}/")
    # 'matched' counts files that pass the filters; say how many of those carry the field (BACK-2434).
    having = max(matched - missing, 0)
    split = f"{having} {'has' if having == 1 else 'have'} '{field}'"
    if missing:
        split += f", {missing} {'does' if missing == 1 else 'do'} not"
    print(f"Files: {matched} of {total} matched; {split}")
    print()

    aggregate = data.get('aggregate', [])
    if not aggregate:
        print(f"No values found for field '{field}'.")
        return

    max_count = aggregate[0]['count'] if aggregate else 1
    bar_width = 30
    for entry in aggregate:
        val = str(entry['value'])
        cnt = entry['count']
        filled = int(bar_width * cnt / max_count) if max_count else 0
        bar = '█' * filled
        print(f"  {val:<24} {cnt:>5}  {bar}")


def _render_lint(data: Dict[str, Any], output_format: str) -> None:
    """Render frontmatter lint maintenance queue."""
    issues = data.get('issues', [])

    if output_format == 'grep':
        for issue in issues:
            print(f"{issue['file']}\t{issue['issue']}")
        return

    total = data.get('total_files', 0)
    found = data.get('issues_found', 0)
    source = data.get('source', '.')

    print(f"Frontmatter lint: {source}")
    print(f"{total} files scanned  |  {found} issue(s) found")

    if not issues:
        print()
        print("No frontmatter issues found.")
        return

    print()
    for issue in issues:
        kind = issue['issue']
        detail = issue.get('detail')
        if kind == 'no_frontmatter':
            print(f"  {issue['file']}  [no frontmatter]")
        elif kind == 'empty_frontmatter':
            print(f"  {issue['file']}  [empty frontmatter]")
        elif kind == 'malformed_yaml':
            first_line = (detail or '').splitlines()[0] if detail else ''  # boundary-ok: splitlines -- error message text
            print(f"  {issue['file']}  [malformed YAML] {first_line}")
        elif kind == 'missing_fields':
            fields = ', '.join(detail or [])
            print(f"  {issue['file']}  [missing fields] {fields}")
        else:
            print(f"  {issue['file']}  [{kind}] {detail}")


def _print_frontmatter_item(key: str, value: Any) -> None:
    """Print a single frontmatter key/value, expanding lists."""
    if isinstance(value, list):
        print(f"  {key}:")
        for item in value:
            print(f"    - {item}")
    else:
        print(f"  {key}: {value}")


def _render_single_file(data: Dict[str, Any], output_format: str) -> None:
    """Render single file frontmatter details.

    Args:
        data: File data with frontmatter
        output_format: Output format
    """
    if output_format == 'grep':
        path = data.get('path', '?')
        if data.get('frontmatter'):
            for key, value in data['frontmatter'].items():
                print(f"{path}:{key}:{one_line(value)}")
        else:
            print(f"{path}:NO_FRONTMATTER")
        return

    # Text format
    print(f"File: {data.get('path', '?')}")
    print()

    if data.get('frontmatter'):
        print("Front Matter:")
        for key, value in data['frontmatter'].items():
            _print_frontmatter_item(key, value)
    else:
        print("No front matter found")


def _render_result_row(result: Dict[str, Any], columns: Sequence[str] = ()) -> None:
    """Print a single markdown query result row with tags/topics; *columns* are the fields --columns asked for."""
    path = result.get('relative_path', result.get('path', '?'))
    parts = [path]
    if result.get('type'):
        parts.append(f"[{result['type']}]")
    if result.get('status'):
        parts.append(f"({result['status']})")
    if result.get('title'):
        parts.append(f"- {result['title']}")

    # Append the asked-for fields as key=value pairs on the same line
    for field in columns:
        if field in ('type', 'status', 'title'):  # printed above
            continue
        value = result.get(field)
        if value is not None:
            if isinstance(value, list):
                parts.append(f"{field}={','.join(str(v) for v in value)}")
            else:
                parts.append(f"{field}={value}")

    print("  " + " ".join(parts))

    explain = result.get('relevance_explain')
    if explain:
        counts = ', '.join(f"{t} x{n}" for t, n in explain.get('term_counts', {}).items())
        heads = ', '.join(f"{t} x{n}" for t, n in explain.get('heading_hits', {}).items())
        line = f"      relevance: {result.get('relevance_score', '?')} (matches: {counts or 'none'}"
        print(line + (f"; in headings: {heads})" if heads else ")"))

    for field in ['tags', 'topics']:
        if field in result and field not in columns:
            values = result[field]
            if isinstance(values, list):
                print(f"      {field}: {', '.join(str(v) for v in values)}")
            else:
                print(f"      {field}: {values}")


def _render_query_results(data: Dict[str, Any], output_format: str) -> None:
    """Render query results."""
    results = data.get('results', [])

    if output_format == 'grep':
        for result in results:
            print(result.get('relative_path', result.get('path', '?')))
        return

    print(f"Markdown Query: {data.get('base_path', '.')}/")
    if data.get('request'):  # the request as the subcommand's flags, not the retired query string (BACK-2614)
        print(f"Filter: {data['request']}")
    print(f"Matched: {data.get('matched_files', 0)} of {data.get('total_files', 0)} files")
    print()

    if not results:
        print("No matching files found.")

    for result in results:
        _render_result_row(result, data.get('columns') or ())
    _print_rules(data)  # the ranking rule of a body match (BACK-2599)

    # Show hints (e.g. low match rate front matter warning)
    hints = data.get('hints', [])
    if hints:
        print()
        for hint in hints:
            print(f"ℹ️  {hint['message']}")
