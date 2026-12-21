"""reStructuredText analyzer: the section outline and a section read by its title (BACK-2901).

``reveal README.rst`` lists the document's section headings with their lines and levels, and ``reveal README.rst Install``
reads one section, its subsections included. The grammar gives each section as its title and adornment only, without
nesting, so the level follows the reStructuredText rule: each adornment style (its character, and whether it has an
overline) is a level, numbered in the order the styles first appear. A section runs to the line before the next
section at the same or a higher level, or to the end of the file.
"""

import re
from typing import Any, Dict, List, Optional, Tuple, cast

from ..core import node_children as _children
from ..core import tree_root
from ..registry import register
from ..treesitter import TreeSitterAnalyzer
from ..utils.results import ResultBuilder
from reveal.reveal_types import CONTRACT_VERSION


# A comment line: `..` alone or followed by text, but not a directive (`.. note::`), a hyperlink target (`.. _x:`), a
# footnote or citation (`.. [1]`) or a substitution definition (`.. |x| image::`).
_COMMENT = re.compile(r'^\.\.(?:\s+(?![_\[|])(?!\S+::).*)?$')


def _is_filler(line: str) -> bool:
    """A blank line or a comment-only line."""
    return not line.strip() or bool(_COMMENT.match(line.rstrip()))


@register('.rst', name='reStructuredText', icon='', category='doc')
class RstAnalyzer(TreeSitterAnalyzer):
    """reStructuredText files: section headings with their lines and level; a section read by its title."""

    language = 'rst'
    EXTRACT_BY_NAME_HINT = "Hint: a section name matches a section title exactly, then ignoring case."

    def _headings(self) -> List[Tuple[str, int, Tuple[str, bool]]]:
        """Each section's title, first line (its overline or title line) and adornment style, in document order."""
        if not self.tree:
            return []
        headings: List[Tuple[str, int, Tuple[str, bool]]] = []
        for node in _children(tree_root(self.tree)):
            if node.type != 'section':
                continue
            parts = _children(node)
            title = next((part for part in parts if part.type == 'title'), None)
            adornments = [part for part in parts if part.type == 'adornment']
            if title is None or not adornments:
                continue
            overlined = adornments[0].start_point.row < title.start_point.row
            style = (self._get_node_text(adornments[-1]).strip()[:1], overlined)
            headings.append((self._get_node_text(title).strip(), node.start_point.row + 1, style))
        return headings

    def _section_end(self, sections: List[Dict[str, Any]], index: int) -> int:
        """The last line before the next section at the same or a higher level, or before the end, that is not
        trailing blank lines or comments (as a TOML table's end)."""
        section = sections[index]
        following = next((later['line'] for later in sections[index + 1:] if later['level'] <= section['level']),
                         len(self.lines) + 1)
        end = following - 1
        while end > section['line'] and _is_filler(self.lines[end - 1]):
            end -= 1
        return end

    def _sections(self) -> List[Dict[str, Any]]:
        """Each section in document order: ``line``, ``level``, ``name`` and ``line_end``, the keys a Markdown heading
        carries; a level is the order its adornment style first appears."""
        styles: List[Tuple[str, bool]] = []
        sections: List[Dict[str, Any]] = []
        for name, line, style in self._headings():
            if style not in styles:
                styles.append(style)
            sections.append({'line': line, 'level': styles.index(style) + 1, 'name': name})
        for index, section in enumerate(sections):
            section['line_end'] = self._section_end(sections, index)
        return sections

    def get_structure(self, outline: bool = False, **kwargs) -> Dict[str, Any]:
        """The section outline as ``headings``, as a Markdown file's; a document with no section has none."""
        sections = self._sections()
        if not sections:
            return {}
        return cast(Dict[str, Any], ResultBuilder.create(
            result_type='rst_structure',
            source=self.path,
            data={'headings': sections},
            contract_version=CONTRACT_VERSION,
            parse_mode='tree_sitter_full',
            confidence=1.0,
        ))

    def extract_element(self, element_type: str, name: str) -> Optional[Dict[str, Any]]:
        """The section titled *name* (exactly, else ignoring case), its subsections included."""
        sections = self._sections()
        match = next((s for s in sections if s['name'] == name), None) or \
            next((s for s in sections if s['name'].casefold() == name.casefold()), None)
        if match is None:
            return super().extract_element(element_type, name)
        start, end = match['line'], match['line_end']
        return {'name': match['name'], 'line_start': start, 'line_end': end,
                'source': '\n'.join(self.lines[start - 1:end])}
