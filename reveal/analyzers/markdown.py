"""Markdown file analyzer with rich entity extraction using tree-sitter."""

import html
import re
import shlex
import yaml
import logging
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional, Set, Tuple, cast
from urllib.parse import urlparse
from pathlib import Path
from ..registry import register
from ..treesitter import TreeSitterAnalyzer, _structure_cache_max_files
from ..core import disk_cache
from ..structure_options import StructureOptions
from ..core import node_children as _children
from ..core import get_tree, iter_tree, tree_root
from ..core.treesitter_parse import GrammarUnavailable
from ._related_lines import RELATED_FIELDS, locate_related
from ..utils.front_matter import opens_front_matter
from ..utils.github_anchors import heading_anchors, html_anchor_ids
from ..utils.links import link_kind
from ..utils.results import ResultBuilder
from ..utils.lines import split_lines
from reveal.reveal_types import CONTRACT_VERSION

# BACK-1562: _heading_index()'s tree-derived result, per file, in the disk cache.
_HEADINGS_CACHE_NAMESPACE = "markdown-headings"

# An ATX heading's optional closing sequence (`## Title ##`); it needs a space
# before it, so `## C#` keeps its '#'.
_ATX_CLOSING_RE = re.compile(r'(?:^|[ \t]+)#+[ \t]*$')
# A query written the way the heading looks in the file: `"## Install"`.
_QUERY_MARKER_RE = re.compile(r'^#{1,6}[ \t]+')
# Inline link or image in a heading: matched on its visible text.
_INLINE_LINK_RE = re.compile(r'!?\[([^\]]*)\]\([^)]*\)')
# Trailing `{#custom-id}` attribute.
_HEADING_ID_RE = re.compile(r'[ \t]*\{#[^}]*\}[ \t]*$')
# Joins a section's place in the outline, for display and as a selector
# (`Upgrade::Notes`). Chosen from 162,611 real headings: 0.11% contain it, and
# unlike ' > ' it has no shell meaning (BACK-2838).
HEADING_PATH_SEPARATOR = '::'


def _lost_related(entries: List[Any]) -> bool:
    """Whether a related entry, at any depth, names a document that exists but could not be read (BACK-2920)."""
    return any(isinstance(entry, dict) and ((entry.get('exists') and entry.get('error'))
                                            or _lost_related(entry.get('related') or []))
               for entry in entries)


@dataclass
class RelatedTracker:
    """Tracks state during related document extraction."""
    depth: int = 1
    visited: Set[Path] = field(default_factory=set)
    file_count: int = 0
    limit: int = 100
    truncated: bool = False

    def should_continue(self) -> bool:
        """Check if we should continue processing more files."""
        return self.file_count < self.limit

    def increment(self) -> None:
        """Increment file counter."""
        self.file_count += 1
        if self.file_count >= self.limit:
            self.truncated = True

    def mark_visited(self, path: Path) -> bool:
        """Mark path as visited. Returns True if it was already visited."""
        if path in self.visited:
            return True
        self.visited.add(path)
        return False


def _without_closing_fence(content: str, opener: str) -> str:
    """``content`` minus its last line when that line is a CommonMark closing fence for
    ``opener``: up to three spaces, the opener's character at least as many times, then only
    spaces or tabs."""
    head, newline, last = content.rpartition('\n')
    indent = len(last) - len(last.lstrip(' '))
    fence = last.strip(' \t')
    if indent <= 3 and fence and set(fence) == {opener[0]} and len(fence) >= len(opener):
        return head + newline
    return content


@register('.md', '.markdown', name='Markdown', icon='', category='doc')
class MarkdownAnalyzer(TreeSitterAnalyzer):
    """Markdown file analyzer using tree-sitter.

    Extracts headings, links, images, code blocks, and other entities.
    Uses tree-sitter for accurate parsing (e.g., ignores # inside code fences).
    """

    language = 'markdown'

    def __init__(self, path: str):
        """Initialize markdown analyzer with dual-parser support.

        Markdown grammar uses two parsers:
        - 'markdown' for block structure (headings, paragraphs, lists)
        - 'markdown_inline' for inline elements (links, emphasis, code spans)
        """
        super().__init__(path)
        self._inline_tree: Optional[Any] = None
        self._inline_parsed = False
        self._headings_from_disk = False  # set by a heading-index disk-cache hit
        self._anchor_set: Optional[Set[str]] = None

    @property
    def inline_tree(self) -> Optional[Any]:
        """The markdown_inline parse (links, code spans), parsed on first access.

        Lazy like TreeSitterAnalyzer.tree (BACK-1562): headings come from the block
        tree alone, so the outline and --grep never pay this second whole-file parse.
        Several analyzers of one file on one thread share the parse through get_tree's
        per-thread, content-keyed memo; a process-wide cache of these trees handed one
        reveal-mcp worker thread's tree to the next, which panics on the 1.8.1 binding
        (BACK-2115).
        """
        if self._inline_parsed:
            return self._inline_tree
        self._inline_parsed = True
        try:
            import warnings
            warnings.filterwarnings('ignore', category=FutureWarning, module='tree_sitter')

            self._inline_tree = get_tree('markdown_inline', self.content, filename=self.path)
        except GrammarUnavailable:
            # No markdown_inline grammar: fall back to regex for links/code
            pass
        return self._inline_tree

    def _find_nodes_in_tree(self, tree, node_type: str) -> List:
        """Find all nodes of a given type in a specific tree.

        Args:
            tree: Tree-sitter tree to search
            node_type: Type of node to find

        Returns:
            List of matching nodes, in document (pre-order) order

        The shared cursor walk, not a self-referencing closure: that closure was a reference
        cycle holding the nodes, freed by the cycle collector on whatever thread it next ran,
        which on the 1.8.1 binding is an unraisable RuntimeError per node (BACK-2115).
        """
        root = tree_root(tree) if tree else None
        if not root:
            return []
        return [node for node in iter_tree(root) if node.type == node_type]

    def _should_include_headings(self, options: StructureOptions, outline_mode: bool) -> bool:
        """Determine if headings should be included in output.

        Args:
            options: StructureOptions containing extraction parameters
            outline_mode: Whether outline mode is active

        Returns:
            True if headings should be included
        """
        specific_features_requested = options.extract_links or options.extract_code
        navigation_mode = options.navigate

        # Include headings when:
        # - No specific features requested (default: show structure)
        # - Navigation mode active (head/tail/range with features)
        # - Outline mode active (requires headings for hierarchy)
        return not specific_features_requested or navigation_mode or outline_mode

    @staticmethod
    def _build_md_options(options, kwargs) -> 'StructureOptions':
        """Build StructureOptions from explicit params and kwargs."""
        if options is not None:
            return cast('StructureOptions', options)
        result: StructureOptions = StructureOptions.from_kwargs(**kwargs)
        return result

    def structure_execution_facts(self, structure: Any) -> Any:
        """A related document that exists but could not be read makes the answer incomplete (exit 3, D6): the
        answer was built from partial input. A missing one (``exists: false``) is a fact of the answer (BACK-2920)."""
        from ..utils.results import AnalysisCompleteness, ExecutionFacts, merge_execution_facts
        facts = super().structure_execution_facts(structure)
        related = structure.get('related') if isinstance(structure, dict) else None
        if _lost_related(related or []):
            return merge_execution_facts(facts, ExecutionFacts(AnalysisCompleteness.INCOMPLETE))
        return facts

    def get_structure(self, options: Optional[StructureOptions] = None, **kwargs) -> Dict[str, List[Dict[str, Any]]]:
        """Extract markdown structure.

        Args:
            options: StructureOptions config object (recommended)
            **kwargs: Additional options for backward compatibility

        Supported options (via StructureOptions or kwargs):
            extract_links: Include link extraction
            link_type: Filter links by type (internal, external, email, other)
            domain: Filter links by domain
            extract_code: Include code block extraction
            language: Filter code blocks by language
            inline_code: Include inline code snippets
            extract_frontmatter: Include YAML front matter extraction
            extract_related: Include related documents from front matter
            related_depth: Depth for related docs (1=immediate, 0=unlimited)
            related_limit: Max files to traverse for related (default: 100)

        Returns:
            Dict with headings and optionally links/code/frontmatter/related
        """
        options = self._build_md_options(options, kwargs)

        data: Dict[str, Any] = {}

        # Extract front matter if requested (always first; a dict, so --head never cuts it)
        if options.extract_frontmatter:
            data['frontmatter'] = self._extract_frontmatter()

        # Include headings based on mode
        outline_mode = options.extra.get('outline', False) or options.outline
        if self._should_include_headings(options, outline_mode):
            data['headings'] = self._extract_headings()

        # Extract links if requested
        if options.extract_links:
            data['links'] = self._extract_links(
                link_type=options.link_type,
                domain=options.domain,
                broken_only=options.broken_only,
            )

        # Extract code blocks if requested
        if options.extract_code:
            data['code_blocks'] = self._extract_code_blocks(
                language=options.language,
                include_inline=options.inline_code
            )

        # Extract related documents if requested
        if options.extract_related:
            data['related'] = self._extract_related(
                depth=options.related_depth,
                limit=options.related_limit
            )

        parse_mode = 'tree_sitter_full' if self._headings_from_disk or self.tree else 'regex'
        return ResultBuilder.create(
            result_type='markdown_structure',
            source=self.path,
            data=data,
            contract_version=CONTRACT_VERSION,
            parse_mode=parse_mode,
            confidence=1.0,
        )

    def _extract_headings(self) -> List[Dict[str, Any]]:
        """Extract markdown headings (ATX and setext) with their section sizes."""
        return [
            {'line': line, 'level': level, 'name': title,
             'size': self._section_end(line, level) - (line - 1)}
            for line, level, title in self._heading_index()
        ]

    def _heading_index(self) -> List[Tuple[int, int, str]]:
        """Every heading as ``(line, level, title)`` in document order.

        The one place headings are found; the outline, section extraction and
        section ends all read it. From the parse tree, so ``# comments`` in code
        fences, YAML frontmatter and ``---`` thematic breaks never count, and
        setext headings (``Title`` over ``====`` or ``----``, BACK-1412) do.
        Without a tree it falls back to ATX-only regex matching.
        """
        cached: Optional[List[Tuple[int, int, str]]] = getattr(self, '_headings_cache', None)
        if cached is not None:
            return cached
        index = self._tree_heading_index_from_disk()
        if index is None:
            index = self._heading_index_from_tree() if self.tree else self._heading_index_regex()
        self._headings_cache: List[Tuple[int, int, str]] = index
        return index

    def _tree_heading_index_from_disk(self) -> Optional[List[Tuple[int, int, str]]]:
        """The tree-derived heading index via the per-file structure disk cache, or None
        when the tree can't be parsed (the regex fallback is never cached).

        BACK-1562: markdown bypassed TreeSitterAnalyzer's structure cache, so every
        outline or --grep re-parsed the file and re-walked its tree. Keyed by the same
        (path, mtime_ns, size, language) fingerprint; a hit sets _headings_from_disk so
        get_structure() reports the tree parse mode without parsing.
        """
        fingerprint = self._structure_fingerprint()
        if fingerprint is None:
            return None
        hit = disk_cache.get(_HEADINGS_CACHE_NAMESPACE, fingerprint)
        if hit is not None:
            self._headings_from_disk = True
            return cast(List[Tuple[int, int, str]], hit)
        if not self.tree:
            return None
        index = self._heading_index_from_tree()
        disk_cache.put(_HEADINGS_CACHE_NAMESPACE, fingerprint, index,
                       max_entries=_structure_cache_max_files())
        return index

    def _heading_index_from_tree(self) -> List[Tuple[int, int, str]]:
        index = []
        for node in self._find_nodes_by_type('atx_heading'):
            level, title = None, None
            for child in _children(node):
                kind = child.type
                if kind.startswith('atx_h') and kind.endswith('_marker'):
                    level = int(kind[5])  # atx_h2_marker -> 2
                elif kind == 'inline':
                    title = _ATX_CLOSING_RE.sub('', self._get_node_text(child)).strip()
            if level and title:
                index.append((node.start_point.row + 1, level, title))
        for node in self._find_nodes_by_type('setext_heading'):
            level, title = None, None
            for child in _children(node):
                kind = child.type
                if kind == 'setext_h1_underline':
                    level = 1
                elif kind == 'setext_h2_underline':
                    level = 2
                elif kind == 'paragraph':
                    title = ' '.join(self._get_node_text(child).split())
            if level and title:
                index.append((node.start_point.row + 1, level, title))
        index.sort()
        return index

    def _heading_index_regex(self) -> List[Tuple[int, int, str]]:
        """ATX headings outside ``` / ~~~ fences; used only if tree-sitter fails."""
        index = []
        in_fence = False
        for i, line in enumerate(self.lines, 1):
            stripped = line.strip()
            if stripped.startswith(('```', '~~~')):
                in_fence = not in_fence
                continue
            match = None if in_fence else re.match(r'^(#{1,6})\s+(.+)$', line)
            title = _ATX_CLOSING_RE.sub('', match.group(2)).strip() if match else ''
            if match and title:
                index.append((i, len(match.group(1)), title))
        return index

    def _extract_links(self, link_type: Optional[str] = None,
                      domain: Optional[str] = None,
                      broken_only: bool = False) -> List[Dict[str, Any]]:
        """Extract all links from markdown using tree-sitter inline parser.

        Args:
            link_type: Filter by type (internal, external, email, other, all)
            domain: Filter by domain (for external links)
            broken_only: If True, return only broken internal links

        Returns:
            List of link dicts with line, column, text, url, type, etc.
        """
        if not self.inline_tree:
            # Fallback to regex if inline parser fails
            return self._extract_links_regex(link_type, domain, broken_only)

        links = []
        # Use inline parser which properly parses links
        link_nodes = self._find_nodes_in_tree(self.inline_tree, 'inline_link')

        for node in link_nodes:
            text = self._extract_link_text(node)
            url = self._extract_link_destination(node)

            if text and url:
                links.append(self._build_link_info(node, text, url))

        # BACK-1119: tree-sitter-markdown's inline grammar can silently drop a
        # real link node on some documents (root cause not yet isolated --
        # reproduces on specific real-file content, not on any minimal
        # repro). Cross-check against the regex extractor (proven correct on
        # the known-failing document) and fill any gap by line+url, so
        # --links never silently under-reports -- a dropped link here means
        # it's never checked for brokenness at all (false clean).
        #
        # The regex extractor has no code-fence/inline-code awareness (a
        # documented pre-existing limitation of _extract_links_regex, only
        # normally used when tree-sitter fails entirely) -- only trust a
        # regex-only find if it still looks like a link once fenced blocks
        # and inline code spans are stripped, otherwise it's a literal
        # `[text](url)` example inside prose (confirmed false-positive:
        # AGENT_HELP.md's own L001 rule description uses exactly this).
        seen = {(link['line'], link['url']) for link in links}
        fenced_lines = self._fenced_code_line_numbers()
        for link in self._extract_links_regex():
            key = (link['line'], link['url'])
            if key in seen or link['line'] in fenced_lines:
                continue
            if not self._line_has_link_outside_code_span(link['line'], link['url']):
                continue
            links.append(link)
            seen.add(key)

        filtered = []
        for link_info in links:
            if self._link_matches_filters(link_info, link_type, domain):
                if broken_only and not link_info.get('broken'):
                    continue
                filtered.append(link_info)

        return filtered

    def _extract_link_text(self, node) -> Optional[str]:
        """Extract text from a link node's link_text child.

        Args:
            node: Tree-sitter inline_link node

        Returns:
            Link text or None if not found
        """
        for child in _children(node):
            if child.type == 'link_text':
                # In inline grammar, link_text contains the text directly
                return cast(str, self._get_node_text(child))
        return None

    def _extract_link_destination(self, node) -> Optional[str]:
        """Extract URL from a link node's link_destination child.

        Args:
            node: Tree-sitter inline_link node

        Returns:
            Link URL or None if not found
        """
        for child in _children(node):
            if child.type == 'link_destination':
                # In inline grammar, link_destination contains the URL directly
                return cast(str, self._get_node_text(child))
        return None

    def _build_link_info(self, node, text: str, url: str) -> Dict[str, Any]:
        """Build link info dict with position and classification.

        Args:
            node: Tree-sitter link node
            text: Link text
            url: Link URL

        Returns:
            Dict with link metadata
        """
        line = node.start_point.row + 1
        column = node.start_point.column + 1

        link_info = self._classify_link(url, text, line)
        link_info['column'] = column
        return link_info

    def _link_matches_filters(self, link_info: Dict[str, Any],
                              link_type: Optional[str],
                              domain: Optional[str]) -> bool:
        """Check if link matches type and domain filters.

        Args:
            link_info: Link metadata dict
            link_type: Type filter (internal, external, email, other, all)
            domain: Domain filter (for external links)

        Returns:
            True if link matches filters
        """
        # Apply type filter
        if link_type and link_type != 'all':
            if link_info['type'] != link_type:
                return False

        # Apply domain filter (only for external links)
        if domain:
            if link_info['type'] == 'external':
                return domain in link_info['url']
            else:
                return False  # Domain filter only applies to external links

        return True

    def _extract_links_regex(self, link_type: Optional[str] = None,
                            domain: Optional[str] = None,
                            broken_only: bool = False) -> List[Dict[str, Any]]:
        """Fallback regex-based link extraction.

        Note: This doesn't provide column positions - only used if tree-sitter fails.
        """
        links = []

        # Match [text](url) pattern
        link_pattern = r'\[([^\]]+)\]\(([^\)]+)\)'

        for i, line in enumerate(self.lines, 1):
            for match in re.finditer(link_pattern, line):
                text = match.group(1)
                url = match.group(2)

                # Classify link
                link_info = self._classify_link(url, text, i)
                link_info['column'] = 1  # No column tracking in regex fallback

                # Apply type filter
                if link_type and link_type != 'all' and link_info['type'] != link_type:
                    continue

                # Apply domain filter (for external links only)
                if domain and (link_info['type'] != 'external' or domain not in url):
                    continue

                # Apply broken-only filter
                if broken_only and not link_info.get('broken'):
                    continue

                links.append(link_info)

        return links

    def _fenced_code_line_numbers(self) -> set:
        """Return the set of 1-indexed line numbers inside ```-fenced code
        blocks (fence marker lines included). Used to keep the BACK-1119
        regex gap-fill in _extract_links() from treating a `[text](url)`
        shown as example syntax inside a fence as a real link."""
        fenced = set()
        in_block = False
        for i, line in enumerate(self.lines, 1):
            if line.strip().startswith('```'):
                fenced.add(i)
                in_block = not in_block
                continue
            if in_block:
                fenced.add(i)
        return fenced

    def _line_has_link_outside_code_span(self, line_num: int, url: str) -> bool:
        """True if `url` appears in a real `[text](url)` link on line
        `line_num` whose full [text](url) span is NOT entirely contained in
        one inline `` `code span` ``. Used by the BACK-1119 regex gap-fill to
        reject a literal link-syntax example shown inside backticks (e.g.
        AGENT_HELP.md's `` `[text](path)` `` rule description) while still
        accepting a real link whose display TEXT happens to be code-styled
        (e.g. `` [`name`](name) ``, where the backticks don't cover the
        whole link)."""
        if not (0 <= line_num - 1 < len(self.lines)):
            return False
        raw_line = self.lines[line_num - 1]
        code_spans = [(m.start(), m.end()) for m in re.finditer(r'`[^`]*`', raw_line)]
        link_pattern = r'\[([^\]]+)\]\(([^\)]+)\)'
        for m in re.finditer(link_pattern, raw_line):
            if m.group(2) != url:
                continue
            if any(start <= m.start() and m.end() <= end for start, end in code_spans):
                continue  # whole link literal sits inside one code span -- not a real link
            return True
        return False

    def _classify_link(self, url: str, text: str, line: int) -> Dict[str, Any]:
        """Classify a link and extract metadata.

        Args:
            url: Link URL
            text: Link text
            line: Line number

        Returns:
            Dict with link metadata
        """
        kind = link_kind(url)
        link_info = {
            'line': line,
            'text': text,
            'url': url,
            'type': kind,
        }

        if kind == 'email':
            link_info['email'] = url.partition(':')[2]
        elif kind == 'external':
            # Parse URL to extract components
            parsed = urlparse(url)
            link_info['protocol'] = parsed.scheme
            link_info['domain'] = parsed.netloc
        elif kind == 'internal':
            link_info['target'] = url

            # Check if link is broken (file doesn't exist)
            link_info['broken'] = self._is_broken_link(url)

        return link_info

    def _anchors(self) -> Set[str]:
        """Every fragment a link into this file can resolve to, as GitHub computes them.

        Heading slugs (duplicates suffixed) plus explicit HTML anchors; one place for both
        `--links` and the L001 rule (BACK-1901). Cached: it is asked once per link.
        """
        if self._anchor_set is None:
            names = [heading['name'] for heading in self._extract_headings()]
            self._anchor_set = set(heading_anchors(names)) | set(html_anchor_ids(self.content))
        return self._anchor_set

    def _is_broken_link(self, url: str) -> bool:
        """Check if an internal link is broken.

        Handles both anchor links (#heading) and file links (path/to/file).

        Args:
            url: Internal link path or anchor

        Returns:
            True if link target doesn't exist
        """
        # Handle anchor links (same-document links)
        if url.startswith('#'):
            return url[1:] not in self._anchors()

        # Split off an anchor fragment (file.md#section) before resolving the
        # file path — otherwise the '#section' suffix is treated as part of
        # the filename and every anchored link is reported broken.
        file_part, _, anchor = url.partition('#')

        # Handle file links - resolve relative to markdown file's directory
        base_dir = self.path.parent
        target = base_dir / file_part

        # Try both as-is and with common extensions
        if not target.exists():
            # Try with .md extension if not already present
            if target.suffix or not (target.parent / f"{target.name}.md").exists():
                return True
            target = target.parent / f"{target.name}.md"

        if not anchor:
            return False

        if target.is_dir() or target.suffix.lower() not in ('.md', '.markdown'):
            return False

        try:
            return anchor not in MarkdownAnalyzer(str(target))._anchors()
        except OSError:  # the target can't be read: its anchor can't be verified, so not flagged
            return False

    def _extract_fence_language(self, node) -> str:
        """Extract language identifier from fenced code block node.

        Args:
            node: Fenced code block tree-sitter node

        Returns:
            Language identifier or 'text' if not specified
        """
        for child in _children(node):
            if child.type == 'info_string':
                # Language tag (e.g., 'python', 'javascript')
                # In new grammar, info_string directly contains the language text
                lang = cast(str, self._get_node_text(child).strip())
                return lang if lang else 'text'
        return 'text'

    def _extract_fence_source(self, node) -> str:
        """Extract source code from fenced code block node.

        Args:
            node: Fenced code block tree-sitter node

        Returns:
            Source code string

        A closing fence on the file's last line with no newline after it gets no closing
        delimiter node from the grammar; it ends the content instead and is cut off here
        (BACK-2281).
        """
        delimiters = []
        content = None
        for child in _children(node):
            kind = child.type
            if kind == 'fenced_code_block_delimiter':
                delimiters.append(self._get_node_text(child))
            elif kind == 'code_fence_content':
                content = self._get_node_text(child)
        if content is None:
            return ''
        if len(delimiters) == 1:
            return _without_closing_fence(content, delimiters[0])
        return content

    @staticmethod
    def _node_line_span(node) -> Tuple[int, int]:
        """1-indexed first and last line of a block node.

        A block node's end position sits at column 0 of the line after it (it owns its
        trailing newline), so that row is not part of the block.
        """
        start = node.start_point.row + 1
        end_pos = node.end_point
        end = end_pos.row + 1 if end_pos.column else end_pos.row
        return start, max(start, end)

    def _code_block_lines(self) -> Set[int]:
        """Lines inside fenced or indented code blocks, fence markers included.

        The markdown_inline parse covers the whole file, so a fence reads to it as a code
        span; inline-code extraction skips spans that start on these lines.
        """
        if not self.tree:
            return self._fenced_code_line_numbers()
        lines: Set[int] = set()
        for kind in ('fenced_code_block', 'indented_code_block'):
            for node in self._find_nodes_by_type(kind):
                start, end = self._node_line_span(node)
                lines.update(range(start, end + 1))
        return lines

    def _build_fenced_block_info(self, node, block_lang: str, source: str) -> Dict[str, Any]:
        """Build code block info dict from node and extracted data.

        Args:
            node: Fenced code block tree-sitter node
            block_lang: Language identifier
            source: Source code

        Returns:
            Dict with line_start, line_end, language, source, etc.
        """
        line_start, line_end = self._node_line_span(node)
        line_count = len(split_lines(source))

        return {
            'line_start': line_start,
            'line_end': line_end,
            'language': block_lang,
            'source': source,
            'line_count': line_count,
            'type': 'fenced',
        }

    def _extract_code_blocks(self, language: Optional[str] = None,
                            include_inline: bool = False) -> List[Dict[str, Any]]:
        """Extract code blocks from markdown using tree-sitter AST.

        Args:
            language: Filter by programming language
            include_inline: Include inline code snippets

        Returns:
            List of code block dicts with line, language, source, etc.
        """
        if not self.tree:
            # Fallback to state machine if tree-sitter fails
            return self._extract_code_blocks_state_machine(language, include_inline)

        code_blocks = []

        # Extract fenced code blocks using tree-sitter
        fence_nodes = self._find_nodes_by_type('fenced_code_block')

        for node in fence_nodes:
            block_lang = self._extract_fence_language(node)
            source = self._extract_fence_source(node)

            # Apply language filter
            if language and block_lang != language:
                continue

            code_blocks.append(self._build_fenced_block_info(node, block_lang, source))

        # Extract inline code if requested
        if include_inline:
            inline_blocks = self._extract_inline_code_ast(language)
            code_blocks.extend(inline_blocks)

        return code_blocks

    def _extract_code_blocks_state_machine(self, language: Optional[str] = None,
                                          include_inline: bool = False) -> List[Dict[str, Any]]:
        """Fallback state machine-based code block extraction.

        Note: Only used if tree-sitter fails.
        """
        code_blocks = []

        # Extract fenced code blocks (```language)
        in_block = False
        block_start = None
        block_lang = None
        block_lines: List[str] = []

        for i, line in enumerate(self.lines, 1):
            if not line.strip().startswith('```'):
                if in_block:
                    block_lines.append(line)
                continue
            if not in_block:
                in_block = True
                block_start = i
                lang_tag = line.strip()[3:].strip()
                block_lang = lang_tag if lang_tag else 'text'
                block_lines = []
                continue
            in_block = False
            if language and block_lang != language:
                continue
            code_blocks.append({
                'line_start': block_start,
                'line_end': i,
                'language': block_lang,
                'source': '\n'.join(block_lines),
                'line_count': len(block_lines),
                'type': 'fenced',
            })

        # Extract inline code if requested
        if include_inline:
            inline_blocks = self._extract_inline_code(language)
            code_blocks.extend(inline_blocks)

        return code_blocks

    def _extract_inline_code_ast(self, language: Optional[str] = None) -> List[Dict[str, Any]]:
        """Extract inline code snippets using tree-sitter inline parser.

        Args:
            language: Language filter (not applicable to inline code)

        Returns:
            List of inline code dicts with line, column, source, etc.
        """
        if not self.inline_tree:
            # Fallback to regex
            return self._extract_inline_code(language)

        inline_blocks = []

        # Find all code_span nodes from inline parser
        code_span_nodes = self._find_nodes_in_tree(self.inline_tree, 'code_span')
        in_code_block = self._code_block_lines()

        for node in code_span_nodes:
            if node.start_point.row + 1 in in_code_block:
                continue
            # Extract the code text - in new grammar, code_span text includes backticks
            # So we need to strip them
            full_text = self._get_node_text(node)
            # Remove leading/trailing backticks
            source = full_text.strip('`').strip()

            if source:
                # Get position (tree-sitter is 0-indexed)
                line = node.start_point.row + 1
                column = node.start_point.column + 1

                inline_blocks.append({
                    'line': line,
                    'column': column,
                    'language': 'inline',
                    'source': source,
                    'type': 'inline',
                })

        return inline_blocks

    def _extract_inline_code(self, language: Optional[str] = None) -> List[Dict[str, Any]]:
        """Extract inline code snippets (`code`).

        Args:
            language: Language filter (not applicable to inline code)

        Returns:
            List of inline code dicts
        """
        inline_blocks = []

        # Match `code` pattern (single backticks)
        inline_pattern = r'`([^`]+)`'

        in_code_block = self._fenced_code_line_numbers()
        for i, line in enumerate(self.lines, 1):
            if i in in_code_block:
                continue
            for match in re.finditer(inline_pattern, line):
                code_text = match.group(1)

                # Skip if it looks like a fenced code block marker
                if code_text.startswith('``'):
                    continue

                inline_blocks.append({
                    'line': i,
                    'language': 'inline',
                    'source': code_text,
                    'type': 'inline',
                    'column': match.start() + 1,
                })

        return inline_blocks

    # (line, reason, what to do) of front matter that opens and cannot be read, set by _extract_frontmatter; None otherwise.
    frontmatter_problem: Optional[Tuple[int, str, str]] = None

    def _note_front_matter(self, content: str, line: int, reason: str, fix: str) -> None:
        """Record front matter that cannot be read; a page that starts with a horizontal rule has none (BACK-3263)."""
        if opens_front_matter(content):
            self.frontmatter_problem = (line, reason, fix)

    def _extract_frontmatter(self) -> Optional[Dict[str, Any]]:
        """Extract YAML front matter from markdown file.

        Front matter is YAML metadata at the start of the file, delimited by ---:

        ---
        title: Document Title
        topics:
          - topic1
          - topic2
        tags: [tag1, tag2]
        ---

        Returns:
            Dict with front matter metadata, or None if not present/malformed
        """
        self.frontmatter_problem = None
        content = '\n'.join(self.lines)

        # Front matter must start at beginning of file
        if not content.startswith('---'):
            return None

        # Find closing delimiter (must be at start of line)
        # Look for \n---\n pattern (closing delimiter on its own line)
        end_marker = content.find('\n---\n', 3)
        if end_marker == -1:
            # Also try end of file case
            end_marker = content.find('\n---', 3)
            if end_marker == -1 or end_marker + 4 < len(content):
                # Not at end of file, invalid front matter
                self._note_front_matter(content, 1, 'it has no closing ---', 'End the front matter with a line that holds only ---')
                return None

        try:
            # Extract YAML content (skip opening ---)
            frontmatter_text = content[4:end_marker]

            # Parse YAML
            metadata = yaml.safe_load(frontmatter_text)

            if metadata is None:
                # Empty front matter (---\n---) - valid but empty
                metadata = {}
            elif not isinstance(metadata, dict):
                # Invalid front matter (not a dict)
                self._note_front_matter(content, 1, f'it is a {type(metadata).__name__}, not a mapping', 'Write it as `key: value` lines')
                return None

            # Calculate line range
            line_start = 1
            line_end = content[:end_marker].count('\n') + 2  # +2 for closing ---

            # Add metadata about the front matter block itself
            result = {
                'data': metadata,
                'line_start': line_start,
                'line_end': line_end,
                'raw': frontmatter_text.strip(),
            }

            return result

        except (yaml.YAMLError, ValueError, RecursionError) as e:
            # Malformed YAML - return None (graceful degradation). ValueError: safe_load's
            # constructors reject a well-formed scalar with an impossible value
            # (`date: 2001-02-30`, `n: !!int 1e999`); RecursionError: deeply nested flow
            # collections.
            logging.debug(f"Failed to parse YAML frontmatter: {e}")
            mark = getattr(e, 'problem_mark', None)
            self._note_front_matter(
                content, mark.line + 2 if mark else 1, getattr(e, 'problem', None) or str(e) or type(e).__name__,
                'Quote a value that holds a colon, and close every bracket' if isinstance(e, yaml.YAMLError) else
                'Correct the value, or quote it to keep it as text')
            return None

    def _normalize_related_entry(self, entry: Any) -> Optional[str]:
        """Normalize a related entry to a path string.

        Handles both simple string paths and structured dict entries with
        uri/path/href fields (common in structured documentation).

        Args:
            entry: Either a string path or dict with path in uri/path/href field

        Returns:
            Normalized path string, or None if no path could be extracted
        """
        if isinstance(entry, str):
            return entry
        if isinstance(entry, dict):
            # Try common path field names
            for fname in ('uri', 'path', 'href', 'url', 'file'):
                if fname in entry and isinstance(entry[fname], str):
                    path = cast(str, entry[fname])
                    return path[6:] if path.startswith('doc://') else path
        return None

    def _process_related_path(
        self, rel_path: str, base_dir: Path, tracker: RelatedTracker
    ) -> Optional[Dict[str, Any]]:
        """Process a single related document path.

        Args:
            rel_path: Relative path to process
            base_dir: Base directory for resolving relative paths
            tracker: RelatedTracker instance for state management

        Returns:
            Dict with file info, or None if path should be skipped (URL or non-markdown)
        """
        # Check file limit
        if not tracker.should_continue():
            tracker.truncated = True
            return None

        # Skip URLs
        if link_kind(rel_path) != 'internal':
            return None

        # Resolve the path
        resolved = Path(rel_path) if rel_path.startswith('/') else (base_dir / rel_path).resolve()

        # Check if file exists
        if not resolved.exists():
            return {'path': rel_path, 'resolved_path': str(resolved), 'exists': False, 'headings': [], 'related': []}

        # Skip non-markdown files
        if resolved.suffix.lower() not in ('.md', '.markdown'):
            return None

        # Increment file count
        tracker.increment()

        # Extract headings from related file
        try:
            related_analyzer = MarkdownAnalyzer(str(resolved))
            headings = related_analyzer._extract_headings()
            result = {
                'path': rel_path, 'resolved_path': str(resolved), 'exists': True,
                # Every heading (BACK-1551): a [:10] here made the text view's "... and N
                # more" footer unreachable and JSON's list look whole.
                'headings': [h.get('name', '') for h in headings], 'related': []
            }
            # depth=0 means unlimited, depth>1 means continue recursing
            if tracker.depth == 0 or tracker.depth > 1:
                next_depth = 0 if tracker.depth == 0 else tracker.depth - 1
                next_tracker = RelatedTracker(
                    depth=next_depth,
                    visited=tracker.visited,
                    file_count=tracker.file_count,
                    limit=tracker.limit,
                    truncated=tracker.truncated
                )
                result['related'] = related_analyzer._extract_related(tracker=next_tracker)
                # Update parent tracker with child's counts
                tracker.file_count = next_tracker.file_count
                tracker.truncated = next_tracker.truncated
            return result
        except (OSError, ValueError) as e:
            # MarkdownAnalyzer(path) stats and reads the file (OSError) and rejects one over
            # MAX_INPUT_SIZE (ValueError). The failure is returned in the entry's 'error', as failure_of's cause:
            # str(OSError) embeds the absolute host path (BACK-2920). The entry makes the answer incomplete
            # (structure_execution_facts).
            from ..utils.path_utils import failure_of
            logging.debug(f"Failed to analyze related file {resolved}: {e}")
            return {'path': rel_path, 'resolved_path': str(resolved), 'exists': True, 'error': failure_of(e).cause,
                    'headings': [], 'related': []}

    def located_structure(self, **kwargs) -> Dict[str, Any]:
        """Each related document with the ``line`` its name stands at, in the document that names it."""
        structure = self.get_structure(**kwargs)
        locate_related(self, structure.get('related') or [])
        return structure

    def _collect_paths_from_field(self, value: Any, related_paths: List[str]) -> None:
        """Add paths extracted from one frontmatter field value into related_paths."""
        if isinstance(value, list):
            for item in value:
                path = self._normalize_related_entry(item)
                if path:
                    related_paths.append(path)
        elif isinstance(value, str):
            related_paths.append(value)
        elif isinstance(value, dict):
            path = self._normalize_related_entry(value)
            if path:
                related_paths.append(path)

    def _find_related_paths(self, frontmatter_data: Dict[str, Any]) -> List[str]:
        """Extract related document paths from frontmatter data.

        Looks for these fields: related, related_docs, see_also, references.

        Args:
            frontmatter_data: Frontmatter data dict

        Returns:
            List of related document paths
        """
        related_paths: List[str] = []

        for fname in RELATED_FIELDS:
            value = frontmatter_data.get(fname)
            if value:
                self._collect_paths_from_field(value, related_paths)

        return related_paths

    def _derive_related_paths_from_links(self, current_path: Path) -> List[str]:
        """Fall back to the link graph when frontmatter has no related fields.

        Reuses the same forward+backward edge computation that
        ``markdown://?backlinks=`` already ships (BACK-813) instead of writing
        a second graph implementation, so a doc with no hand-authored
        ``related:``/``see_also:``/etc. still gets a related-docs view derived
        from who it links to and who links back to it. No persistent cache
        yet (BACK-866) — this does a full-tree scan per call, same cost the
        shipped ``?backlinks=`` query already pays.

        Args:
            current_path: Resolved absolute path of the file being analyzed.

        Returns:
            Absolute path strings (forward links first, then backlinks,
            deduplicated) or [] if no project root/graph edges were found.
        """
        from ..utils.path_utils import resolve_project_root, to_posix
        from ..adapters.markdown import operations as markdown_link_ops

        root = resolve_project_root(current_path.parent)
        if root is None:
            return []

        try:
            rel_target = to_posix(current_path.relative_to(root.resolve()))
        except ValueError:
            return []

        backlinks = markdown_link_ops.get_backlinks(root, rel_target)
        if not backlinks.get('found'):
            return []

        seen: Set[str] = set()
        derived_paths: List[str] = []
        for rel in backlinks['links_to'] + backlinks['linked_by']:
            if rel not in seen:
                seen.add(rel)
                derived_paths.append(str((root / rel).resolve()))
        return derived_paths

    def _extract_related(
        self, depth: int = 1, _visited: Optional[set] = None,
        _file_count: Optional[Dict[str, Any]] = None, limit: int = 100,
        tracker: Optional[RelatedTracker] = None
    ) -> List[Dict[str, Any]]:
        """Extract related documents from front matter.

        Args:
            depth: How deep to follow links (1=immediate, 0=unlimited) [deprecated, use tracker]
            _visited: Internal set to prevent cycles [deprecated, use tracker]
            _file_count: Internal counter for limit tracking [deprecated, use tracker]
            limit: Maximum number of files to traverse [deprecated, use tracker]
            tracker: RelatedTracker instance (recommended)

        Returns:
            List of related document info dicts with headings
        """
        # Support legacy call signature for backward compatibility
        if tracker is None:
            tracker = RelatedTracker(
                depth=depth,
                visited=_visited or set(),
                file_count=_file_count['count'] if _file_count else 0,
                limit=limit,
                truncated=_file_count.get('truncated', False) if _file_count else False
            )

        # Check limit before processing
        if not tracker.should_continue():
            tracker.truncated = True
            return []

        # Add current file to visited (skip if already visited)
        current_path = Path(self.path).resolve()
        if tracker.mark_visited(current_path):
            return []

        # Get front matter
        fm = self._extract_frontmatter()

        # Find related paths from frontmatter; fall back to the link graph
        # (forward + backward) when nothing was hand-authored, so docs nobody
        # curated still get a related-docs view (BACK-870).
        related_paths = self._find_related_paths(fm['data']) if fm and fm.get('data') else []
        derived = False
        if not related_paths:
            related_paths = self._derive_related_paths_from_links(current_path)
            derived = bool(related_paths)
        if not related_paths:
            return []

        # Process each related path
        base_dir = current_path.parent
        results = []
        for rel_path in related_paths:
            if not tracker.should_continue():
                tracker.truncated = True
                break
            result = self._process_related_path(rel_path, base_dir, tracker)
            if result is not None:
                if derived:
                    result['source'] = 'derived-from-links'
                results.append(result)

        # Update legacy _file_count dict if provided (backward compatibility)
        if _file_count is not None:
            _file_count['count'] = tracker.file_count
            _file_count['truncated'] = tracker.truncated

        return results

    def _next_heading(self, start_line: int, heading_level: int) -> Optional[Tuple[int, int, str]]:
        """The first heading after *start_line* at *heading_level* or above
        (a sibling or parent section), or None."""
        for heading in self._heading_index():
            if heading[0] > start_line and heading[1] <= heading_level:
                return heading
        return None

    def _section_end(self, start_line: int, heading_level: int) -> int:
        """Last line (1-based, inclusive) of the section headed at *start_line*."""
        following = self._next_heading(start_line, heading_level)
        return following[0] - 1 if following else len(self.lines)

    @staticmethod
    def _strip_inline_formatting(text: str) -> str:
        """Strip markdown inline formatting characters for normalized comparison.

        Removes backticks, bold/italic markers (*, **), and underscores
        so that ``How `custom.conf` is applied`` matches
        ``How custom.conf is applied``.
        """
        return re.sub(r'[`*_]', '', text)

    @classmethod
    def _heading_key(cls, text: str) -> str:
        """The form a heading and a query are compared in: entities decoded,
        links reduced to their text, a trailing ``{#id}`` dropped, inline
        formatting stripped, whitespace collapsed, lowercased."""
        text = _INLINE_LINK_RE.sub(r'\1', html.unescape(text))
        text = _HEADING_ID_RE.sub('', text)
        return ' '.join(cls._strip_inline_formatting(text).split()).lower()

    @staticmethod
    def _query_terms(name: str) -> List[str]:
        """The heading terms in a section query: grep-style ``\\|`` normalised to
        ``|``, split on ``|``, and a leading ``#`` marker (``"## Install"``) dropped."""
        terms = (_QUERY_MARKER_RE.sub('', t.strip()) for t in name.replace('\\|', '|').split('|'))
        return [t for t in terms if t.strip()]

    def has_heading_named(self, name: str) -> bool:
        """True when some heading equals *name* exactly, or *name* is a heading
        path that names one. Lets a heading such as ``## 2026`` or ``## Phase:1``
        win over the line / ordinal reading of the same text."""
        return bool(self._find_heading_match(name)[0])

    def _heading_ancestry(self) -> Dict[int, Tuple[Tuple[int, int, str], ...]]:
        """Each heading's line mapped to the ``(line, level, title)`` of every
        heading enclosing it, outermost first, ending with itself: where the
        section sits in the outline (BACK-2838). The one nesting rule; built
        from the one heading index."""
        cached: Optional[Dict[int, Tuple[Tuple[int, int, str], ...]]] = getattr(
            self, '_heading_ancestry_cache', None)
        if cached is not None:
            return cached
        ancestry: Dict[int, Tuple[Tuple[int, int, str], ...]] = {}
        enclosing: List[Tuple[int, int, str]] = []
        for heading in self._heading_index():
            while enclosing and enclosing[-1][1] >= heading[1]:
                enclosing.pop()
            enclosing.append(heading)
            ancestry[heading[0]] = tuple(enclosing)
        self._heading_ancestry_cache: Dict[int, Tuple[Tuple[int, int, str], ...]] = ancestry
        return ancestry

    def _path_titles(self, line: int) -> Tuple[str, ...]:
        """The raw titles along the ancestry of the heading on *line*."""
        return tuple(title for _, _, title in self._heading_ancestry().get(line, ()))

    def heading_path(self, line: int) -> str:
        """The display path of the heading on *line*: ``Guide::Upgrade::Notes``."""
        return HEADING_PATH_SEPARATOR.join(
            self._strip_inline_formatting(t) for t in self._path_titles(line))

    def _heading_path_keys(self) -> Dict[int, Tuple[str, ...]]:
        """Each heading's path in compared form (`_heading_key` per title), computed
        once: a path selector and the section addresses read it per heading."""
        cached: Optional[Dict[int, Tuple[str, ...]]] = getattr(self, '_heading_path_keys_cache', None)
        if cached is None:
            cached = {line: tuple(self._heading_key(t) for _, _, t in chain)
                      for line, chain in self._heading_ancestry().items()}
            self._heading_path_keys_cache: Dict[int, Tuple[str, ...]] = cached
        return cached

    def _path_matches(self, pattern: str) -> List[Tuple[int, int]]:
        """``(line, level)`` of every heading whose path ends with the parts of
        *pattern* split on ``::`` (``Upgrade::Notes``), each part compared as a
        heading is. Empty unless *pattern* has at least two non-empty parts."""
        parts = tuple(self._heading_key(p) for p in pattern.split(HEADING_PATH_SEPARATOR))
        if len(parts) < 2 or not all(parts):
            return []
        path_keys = self._heading_path_keys()
        return [(i, level) for i, level, _ in self._heading_index()
                if path_keys[i][-len(parts):] == parts]

    def _find_heading_match(self, pattern: str):
        """The one heading matcher: every heading equal to *pattern*; else every
        heading whose path *pattern* names (``Parent::Child``); else every heading
        containing it. An exact full heading is tried first, so a heading that
        itself contains ``::`` stays reachable.

        Returns:
            ``(exact_matches, substring_matches)``: ``(line, level)`` of every
            heading equal to (or named by) *pattern*, and ``(line, level, title)``
            of every heading containing it. Substring matches only count when
            there is no exact one.
        """
        pattern = _QUERY_MARKER_RE.sub('', pattern.strip())
        key = self._heading_key(pattern)
        exact_matches: List[Tuple[int, int]] = []
        substring_matches: List[Tuple[int, int, str]] = []
        if not key:
            return exact_matches, substring_matches

        for i, level, title in self._heading_index():
            title_key = self._heading_key(title)
            if title_key == key:
                exact_matches.append((i, level))
            elif key in title_key:
                substring_matches.append((i, level, title))

        if not exact_matches:
            exact_matches = self._path_matches(pattern)
        return exact_matches, [] if exact_matches else substring_matches

    def _heading_title(self, line: int) -> str:
        """Display text of the heading on *line* (formatting stripped)."""
        for i, _, title in self._heading_index():
            if i == line:
                return self._strip_inline_formatting(title)
        return ''

    def _section(self, start_line: int, heading_level: int) -> Dict[str, Any]:
        """One section: the heading on *start_line* through the line before the
        next heading at its level or above, with the heading path that places it."""
        end_line = self._section_end(start_line, heading_level)
        return {'heading': self._heading_title(start_line),
                'heading_path': self.heading_path(start_line), 'line_start': start_line,
                'line_end': end_line, 'source': '\n'.join(self.lines[start_line - 1:end_line])}

    def _path_address(self, line: int) -> Optional[str]:
        """The shortest selector that reads the heading on *line* and no other:
        its bare title when no other heading has it, else the shortest unique
        path (``Upgrade::Notes``). None when neither exists: two copies under the
        same parents, or a title the selector cannot spell (one containing ``|``,
        or ``::`` above the last part)."""
        shown = [self._strip_inline_formatting(t) for t in self._path_titles(line)]
        keys = self._heading_path_keys()[line]
        title_keys = [k[-1] for k in self._heading_path_keys().values()]
        # An exact full heading is matched first, so a unique title reads its section.
        if '|' not in shown[-1] and title_keys.count(keys[-1]) == 1 \
                and self._heading_key(shown[-1]) == keys[-1]:
            return shown[-1]
        if any(HEADING_PATH_SEPARATOR in t or '|' in t for t in shown):
            return None
        return next((selector for depth in range(2, len(keys) + 1)
                     if (selector := self._unique_suffix(shown, keys, depth, title_keys))), None)

    def _unique_suffix(self, shown: List[str], keys: Tuple[str, ...], depth: int,
                       title_keys: List[str]) -> Optional[str]:
        """The last *depth* titles joined as a selector when it reads that heading
        alone, else None. The matcher tries the whole selector as one heading
        first, then its parts: so no heading may equal it, its parts must compare
        as the path does, and exactly one path may end with them."""
        selector = HEADING_PATH_SEPARATOR.join(shown[-depth:])
        if self._heading_key(selector) in title_keys or tuple(
                self._heading_key(p) for p in shown[-depth:]) != keys[-depth:]:
            return None
        matching = sum(1 for k in self._heading_path_keys().values() if k[-depth:] == keys[-depth:])
        return selector if matching == 1 else None

    def _is_label_only(self, start_line: int, end_line: int) -> bool:
        """True when the section has no body: nothing but blank lines (or a
        setext underline) after its heading line."""
        return not any(line.strip() and not re.fullmatch(r'\s*(=+|-+)\s*', line)
                       for line in self.lines[start_line:end_line])

    def _duplicate_candidates(self, name: str, exact_matches: List[tuple],
                              selected: int) -> List[Dict[str, Any]]:
        """A repeated exact heading (every release's '### Fixed' in a changelog):
        each copy with an address that reads it alone, so the ones not returned
        stay reachable (BACK-1400): its shortest unique heading path, as code
        names a method ``A.run`` (BACK-2838), else its `:N-M` range."""
        return [{'name': self._path_address(sl) or name, 'heading_path': self.heading_path(sl),
                 'line_start': sl, 'line_end': self._section_end(sl, hl),
                 'address': self.section_address(sl, hl), 'selected': sl == selected}
                for sl, hl in exact_matches]

    def section_address(self, line: int, level: int) -> str:
        """The command-line argument that reads the section headed on *line*
        alone: its shortest unique selector, shell-quoted, else ``:N-M``."""
        selector = self._path_address(line)
        return shlex.quote(selector) if selector else f':{line}-{self._section_end(line, level)}'

    def section_scope(self, line_no: int) -> List[Dict[str, Any]]:
        """The sections enclosing *line_no*, outermost first, as ``:N --scope``
        reports a code scope chain: a heading's section is its scope (BACK-2839).
        Each entry carries its heading path and the address that reads it; empty
        above the first heading and past the end."""
        if not 0 < line_no <= len(self.lines):
            return []
        containing = None
        for heading_line, _, _ in self._heading_index():
            if heading_line > line_no:
                break
            containing = heading_line
        if containing is None:
            return []
        return [
            {'type': 'section', 'keyword': f'H{level}', 'label': self._strip_inline_formatting(title),
             'line_start': line, 'line_end': self._section_end(line, level), 'depth': depth,
             'condition': None, 'heading_path': self.heading_path(line),
             'address': self.section_address(line, level)}
            for depth, (line, level, title) in enumerate(self._heading_ancestry()[containing])
        ]

    def _sections_result(self, name: str, sections: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Result for one or more sections, each with its own span.

        A section nested inside another one already returned is dropped: its
        lines are part of the parent (a substring hit on both ``# Bug 11
        Analysis`` and its ``## Bug 11 Details`` used to print the child twice).
        Several matched sections are rarely contiguous, so each keeps its own
        span in ``sections``; ``source`` is their concatenation and
        ``line_start``/``line_end`` bound the whole match.  A renderer that
        numbered ``source`` from ``line_start`` would give every section after
        the first the wrong line numbers."""
        kept: List[Dict[str, Any]] = []
        for section in sorted(sections, key=lambda s: s['line_start']):
            if kept and section['line_start'] <= kept[-1]['line_end']:
                continue
            kept.append(section)
        result: Dict[str, Any] = {
            'name': name,
            'line_start': kept[0]['line_start'],
            'line_end': kept[-1]['line_end'],
            'source': '\n\n'.join(s['source'] for s in kept),
        }
        if len(kept) > 1:
            result['match_count'] = len(kept)
            result['sections'] = kept
        else:
            result['heading'] = kept[0]['heading']
            result['heading_path'] = kept[0]['heading_path']
        return result

    def _term_sections(self, term: str) -> Tuple[List[Dict[str, Any]], List[tuple]]:
        """Sections one query term selects: the first exact match, or every
        substring match. Also returns all exact matches, for disclosure."""
        exact_matches, substring_matches = self._find_heading_match(term)
        if exact_matches:
            return [self._section(*exact_matches[0])], exact_matches
        return [self._section(sl, hl) for sl, hl, _ in substring_matches], []

    def extract_element(self, element_type: str, name: str) -> Optional[Dict[str, Any]]:
        """Extract one or more markdown sections by heading name.

        *name* supports ``|``-separated alternation: each ``|``-delimited
        term is matched independently and all matching sections are returned
        in document order.  Backslash-escaped pipes (``\\|``, as produced by
        grep-style alternation) are normalised to bare ``|`` before splitting,
        and a leading ``#`` marker (``"## Install"``) is ignored.

        Within each term, matching follows priority order:

        1. **Exact match** (case-insensitive, inline formatting, link syntax and
           entities ignored) — returns that section. A heading that occurs more
           than once returns its first copy and lists every copy in
           ``candidates`` (``term_candidates`` per term for an alternation),
           each addressed by its shortest unique heading path.
        2. **Heading path** — ``Parent::Child`` returns the section whose path
           ends with those headings (BACK-2838).
        3. **Substring match** — returns all headings that contain the term.

        Each returned section carries ``heading_path`` (``Guide::Upgrade::Notes``).

        A section inside another returned section is not repeated.

        Args:
            element_type: ``'section'`` or ``'heading'`` (both handled identically)
            name: Heading text, substring, or ``|``-alternated pattern

        Returns:
            Dict with ``name``, ``line_start``, ``line_end``, ``source``, or
            ``None`` if nothing matched.

        Examples::

            analyzer.extract_element('section', 'Installation')
            analyzer.extract_element('section', 'Open Issues|Action Items')
            analyzer.extract_element('section', 'Bug 11\\|social_repost_log\\|Action')
        """
        patterns = self._query_terms(name)

        # An empty / whitespace-only / pipe-only request must match nothing.
        # An empty term would substring-match every heading, so a mis-wired
        # caller passing an empty name could dump the whole file as "all
        # sections matched" — match-all is never the intent for a named-section
        # request.
        if not patterns:
            return None

        sections: List[Dict[str, Any]] = []
        duplicates: Dict[str, List[Dict[str, Any]]] = {}
        for term in patterns:
            term_sections, exact_matches = self._term_sections(term)
            sections.extend(term_sections)
            if len(exact_matches) > 1:
                duplicates[term] = self._duplicate_candidates(
                    term, exact_matches, term_sections[0]['line_start'])

        if not sections:
            if len(patterns) > 1:
                return None
            return super().extract_element(element_type, name)

        result = self._sections_result(name, sections)
        if len(patterns) == 1 and duplicates:
            result['candidates'] = next(iter(duplicates.values()))
        elif duplicates:
            result['term_candidates'] = duplicates

        if 'sections' not in result:
            start_line, end_line = result['line_start'], result['line_end']
            if self._is_label_only(start_line, end_line):
                result['label_only'] = True
            level = next(lvl for i, lvl, _ in self._heading_index() if i == start_line)
            # Detect the next heading for short-result hints
            following = self._next_heading(start_line, level)
            if following:
                result['next_section'] = {
                    'name': self._strip_inline_formatting(following[2]), 'line': following[0],
                }

        return result

    def section_headings(self, name: str) -> Optional[Dict[str, Any]]:
        """The headings inside the section(s) *name* selects, for
        ``reveal doc.md "Section" --outline``: the section's own table of
        contents instead of its full text. None when nothing matches."""
        result = self.extract_element('section', name)
        if result is None:
            return None
        spans = [(s['line_start'], s['line_end']) for s in result.get('sections', [result])]
        result['headings'] = [
            h for h in self._extract_headings()
            if any(start <= h['line'] <= end for start, end in spans)
        ]
        return result
