"""XML file analyzer.

Handles XML configuration and data files.
Common uses: Maven pom.xml, Spring configs, Android manifests, SOAP APIs.
"""

import xml.etree.ElementTree as ET
import xml.parsers.expat
import logging
from typing import Dict, Any, List, Optional, Tuple
from ..base import FileAnalyzer
from ..registry import register
from ..utils.results import ResultBuilder
from ..utils.type_words import text_type_word
from reveal.reveal_types import CONTRACT_VERSION

logger = logging.getLogger(__name__)


@register('.xml', name='XML', icon='📄', category='data')
class XmlAnalyzer(FileAnalyzer):
    """XML file analyzer.

    Analyzes XML configuration and data files with hierarchical structure.
    Common uses: Maven pom.xml, Spring configs, Android manifests, SOAP APIs, SVG images.

    Structure view shows:
    - Root element with namespace
    - Document statistics (element count, max depth, namespaces)
    - Top-level child elements with lines, attributes and text preview (the first
      DEFAULT_HEAD unless --head/--tail/--range picks)

    Extract by element name or path to view specific elements.
    """

    SLICE_FIELDS = ('children',)  # not 'namespaces'
    DEFAULT_HEAD = 10

    def _strip_namespace(self, tag: str) -> str:
        """Remove namespace prefix from tag name.

        Args:
            tag: Element tag (may include namespace like {http://...}tag)

        Returns:
            Tag name without namespace
        """
        if '}' in tag:
            return tag.split('}', 1)[1]
        return tag

    def _get_namespace(self, tag: str) -> Optional[str]:
        """Extract namespace URI from tag.

        Args:
            tag: Element tag

        Returns:
            Namespace URI or None
        """
        if tag.startswith('{') and '}' in tag:
            return tag[1:tag.index('}')]
        return None

    def _count_elements(self, element: ET.Element) -> int:
        """Count total elements in tree recursively.

        Args:
            element: Root element

        Returns:
            Total element count including root
        """
        return 1 + sum(self._count_elements(child) for child in element)

    def _max_depth(self, element: ET.Element, current_depth: int = 0) -> int:
        """Calculate maximum depth of XML tree.

        Args:
            element: Root element
            current_depth: Current depth level

        Returns:
            Maximum depth
        """
        if not list(element):
            return current_depth

        return max(self._max_depth(child, current_depth + 1) for child in element)

    def _collect_namespaces(self, element: ET.Element) -> Dict[str, int]:
        """Collect all unique namespaces in document.

        Args:
            element: Root element

        Returns:
            Dict mapping namespace URI to usage count
        """
        namespaces: Dict[str, int] = {}

        def visit(elem: ET.Element):
            ns = self._get_namespace(elem.tag)
            if ns:
                namespaces[ns] = namespaces.get(ns, 0) + 1

            for child in elem:
                visit(child)

        visit(element)
        return namespaces

    def _element_to_dict(self, element: ET.Element, lines: Dict[ET.Element, Tuple[int, int]], include_children: bool = True) -> Dict[str, Any]:
        """Convert XML element to dictionary representation.

        Args:
            element: XML element
            lines: First and last line of every element (:meth:`_lines_of`)
            include_children: Whether to include child elements

        Returns:
            Dict with element data
        """
        tag = self._strip_namespace(element.tag)
        first, last = lines[element]
        result: Dict[str, Any] = {
            'name': tag,
            'line': first,
            'line_end': last,
            'tag': tag,
            'namespace': self._get_namespace(element.tag),
        }

        # Add attributes
        if element.attrib:
            result['attributes'] = dict(element.attrib)

        # Add text content
        text = (element.text or '').strip()
        if text:
            result['text'] = text
            result['text_type'] = text_type_word(text)

        # Add child elements
        if include_children:
            children = list(element)
            if children:
                result['child_count'] = len(children)
                result['children'] = [
                    self._element_to_dict(child, lines, include_children=False)
                    for child in children
                ]

        return result

    def get_structure(self, **kwargs) -> Dict[str, Any]:
        """Extract XML document structure.

        Args:
            **kwargs: Additional parameters (unused)

        Returns:
            Dict with document structure and statistics
        """
        try:
            # Parse XML
            root = ET.fromstring(self.content)

            # Collect statistics
            total_elements = self._count_elements(root)
            max_depth = self._max_depth(root)
            namespaces = self._collect_namespaces(root)

            # Get top-level children
            children = list(root)
            child_count = len(children)

            # Convert root and children to dict
            lines = self._lines_of(root)
            root_data: Dict[str, Any] = {
                'tag': self._strip_namespace(root.tag),
                'namespace': self._get_namespace(root.tag),
            }

            if root.attrib:
                root_data['attributes'] = dict(root.attrib)

            result = ResultBuilder.create(
                result_type='xml_structure',
                source=self.path,
                data={
                    'root': root_data,
                    'statistics': {
                        'total_elements': total_elements,
                        'max_depth': max_depth,
                        'child_count': child_count,
                        'namespace_count': len(namespaces)
                    },
                    'children': [self._element_to_dict(child, lines) for child in children]
                },
                contract_version=CONTRACT_VERSION,
                confidence=1.0,
            )

            # Add namespace info if present
            if namespaces:
                result['namespaces'] = [
                    {'uri': uri, 'usage_count': count}
                    for uri, count in sorted(namespaces.items(), key=lambda x: x[1], reverse=True)
                ]

            return result

        except ET.ParseError as e:
            logger.debug(f"Error parsing XML {self.path}: {e}")
            return ResultBuilder.create_error(
                result_type='xml_structure',
                source=self.path,
                error=f'XML parse error: {e}',
                contract_version=CONTRACT_VERSION,
                message='Failed to parse XML file',
                _has_errors=True,
            )
        except RecursionError as e:  # _count_elements/_max_depth recurse once per nesting level
            logger.debug(f"Error analyzing XML {self.path}: {e}")
            return ResultBuilder.create_error(
                result_type='xml_structure',
                source=self.path,
                error=str(e),
                contract_version=CONTRACT_VERSION,
                message='Failed to analyze XML file',
            )

    def typed_structure(self, *, locate: bool = False, **kwargs) -> Dict[str, Any]:
        """The outline with its elements as typed rows: the tag is the name, the lines are its own, and every element
        inside it is a row of its ``children``. The outline's own rows show two levels, and its table of namespaces
        holds no element (BACK-3539)."""
        structure = self.get_structure(**kwargs)
        structure.pop('namespaces', None)
        if 'children' in structure:  # a document that does not parse has only its error
            structure['children'] = self._typed_rows()
        return structure

    def located_structure(self, **kwargs) -> Dict[str, Any]:
        """The typed rows, the two levels of them that the outline shows."""
        structure = self.typed_structure(**kwargs)
        for row in structure.get('children') or []:
            for inner in row['children']:
                inner['children'] = []
        return structure

    def _typed_rows(self) -> List[Dict[str, Any]]:
        """The root's children as ``{name, line, line_end}`` rows, each with its own as ``children``."""
        inside: List[List[Dict[str, Any]]] = [[]]  # the rows held by each element still open, by depth
        for tag, first, last, depth in self._element_spans():
            held: List[Dict[str, Any]] = []
            del inside[depth + 1:]
            inside[depth].append({'name': tag.rsplit(':', 1)[-1], 'line': first, 'line_end': last, 'children': held})
            inside.append(held)
        return inside[1]  # the root's: get_structure() parsed the document, so there is one

    def _lines_of(self, root: ET.Element) -> Dict[ET.Element, Tuple[int, int]]:
        """The first and last line of every element of the document *root* was read from."""
        return {element: (first, last) for element, (_, first, last, _) in zip(root.iter(), self._element_spans())}

    def _element_spans(self) -> List[Tuple[str, int, int, int]]:
        """(tag, first line, last line, depth) of every element, in document order; the root's depth is 0.

        ElementTree keeps no positions; expat reports the current line in
        both the start and the end handler, which is exactly the span.
        """
        spans: List[List[Any]] = []
        open_elements: List[int] = []
        parser = xml.parsers.expat.ParserCreate()

        def start(tag, _attrs):
            spans.append([tag, parser.CurrentLineNumber, parser.CurrentLineNumber, len(open_elements)])
            open_elements.append(len(spans) - 1)

        def end(_tag):
            spans[open_elements.pop()][2] = parser.CurrentLineNumber

        parser.StartElementHandler = start
        parser.EndElementHandler = end
        try:
            parser.Parse(self.content, True)
        except xml.parsers.expat.ExpatError:
            return []
        return [(tag, first, last, depth) for tag, first, last, depth in spans]

    def extract_element(self, element_type: str, name: str) -> Optional[Dict[str, Any]]:
        """Every element with this tag, as its source (BACK-1411).

        `reveal pom.xml dependencies` used to be "not found": the tag lookup
        in get_element() has no line numbers and the CLI only reaches it for
        a bare integer. A prefixed tag answers to its local name too
        (`element` finds `xs:element`), as the outline shows it.
        """
        matches = [(first, last) for tag, first, last, _ in self._element_spans()
                   if name in (tag, tag.rsplit(':', 1)[-1])]
        if not matches:
            return None
        shown = matches[:10]
        sections: List[Dict[str, Any]] = [
            {'line_start': first, 'line_end': last, 'source': '\n'.join(self.lines[first - 1:last])}
            for first, last in shown
        ]
        if len(matches) == 1:
            return {'name': name, **sections[0]}
        more = f", first {len(shown)} shown" if len(matches) > len(shown) else ""
        return {
            'name': f'{name} ({len(matches)} elements{more})',
            'line_start': shown[0][0],
            'line_end': shown[-1][1],
            'source': '\n\n'.join(section['source'] for section in sections),
            'sections': sections,
        }

    def get_element(self, element_name: str, **kwargs) -> Optional[Dict[str, Any]]:
        """Get specific element(s) by tag name.

        Args:
            element_name: Tag name to search for (without namespace prefix)
            **kwargs: Additional parameters (unused)

        Returns:
            Dict with matching elements or None if not found
        """
        try:
            root = ET.fromstring(self.content)

            # Search for all elements with matching tag
            matches = []
            lines = self._lines_of(root)

            def find_elements(elem: ET.Element, path: str = ""):
                tag = self._strip_namespace(elem.tag)
                current_path = f"{path}/{tag}" if path else tag

                if tag == element_name:
                    match = self._element_to_dict(elem, lines)
                    match['path'] = current_path
                    matches.append(match)

                for child in elem:
                    find_elements(child, current_path)

            find_elements(root)

            if not matches:
                return None

            return {
                'tag': element_name,
                'match_count': len(matches),
                'matches': matches
            }

        except ET.ParseError:
            return None
        except (OSError, ValueError, TypeError) as e:
            logger.debug(f"Error extracting element {element_name} from {self.path}: {e}")
            return None
