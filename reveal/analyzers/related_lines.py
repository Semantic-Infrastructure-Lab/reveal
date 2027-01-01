"""The line at which a Markdown document names each document it is related to, for the rows of ``--related --format grep``."""
from pathlib import Path
from typing import Any, Dict, List

import yaml

# The front matter fields that name related documents.
RELATED_FIELDS = ('related', 'related_docs', 'see_also', 'references')


def locate_related(analyzer: Any, items: List[Dict[str, Any]]) -> None:
    """Give each of *items* (``MarkdownAnalyzer``'s ``related`` rows, those inside them too) its ``line`` in the document that
    names it; 0 for a document that only links to this one, which no line here names."""
    lines = _named_lines(analyzer) if items else {}
    for item in items:
        item['line'] = lines.get(item['path'], 0)
        if item['related']:
            locate_related(type(analyzer)(item['resolved_path']), item['related'])


def _named_lines(analyzer: Any) -> Dict[str, int]:
    """Name -> line, from the front matter's fields; else, as the related documents are then the linked ones, resolved path ->
    the line of its first link."""
    named = _front_matter_lines('\n'.join(analyzer.lines)[4:].partition('\n---')[0]) if analyzer._extract_frontmatter() else {}
    if not named:
        here = Path(analyzer.path).resolve().parent
        for link in analyzer._extract_links():
            named.setdefault(str((here / link['url'].partition('#')[0]).resolve()), link['line'])
    return named


def _front_matter_lines(text: str) -> Dict[str, int]:
    """*text* is the YAML between the ``---`` lines, so its first line is the file's second."""
    named: Dict[str, int] = {}
    fields = yaml.compose(text, Loader=yaml.SafeLoader)
    for key, value in fields.value if isinstance(fields, yaml.MappingNode) else []:
        if key.value not in RELATED_FIELDS:
            continue
        for entry in value.value if isinstance(value, yaml.SequenceNode) else [value]:
            # an entry is a name, or a mapping that has it under ``path``, ``uri`` or another such key
            for node in [inner for _, inner in entry.value] if isinstance(entry, yaml.MappingNode) else [entry]:
                if isinstance(node, yaml.ScalarNode):
                    named.setdefault(node.value.removeprefix('doc://'), node.start_mark.line + 2)
    return named
