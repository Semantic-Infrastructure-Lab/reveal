"""What reveal can say about a file or a language before analysing it: explain, capabilities, show-ast, language-info.

The CLI flags and the help:// topics share these producers:
- explain_file(): Show which analyzer was used and why
- show_ast(): Display tree-sitter AST for a file
- get_language_info_detailed(): Show detailed language capabilities
"""

import shlex
from pathlib import Path
from typing import Optional, Dict, Any, List, Tuple

from .registry import (
    FALLBACK_SUPPORT_NOTE, display_name_for_extension, fallback_languages, get_analyzer,
    get_all_analyzers, get_markdown_extensions, language_for_extension,
)
from .core import node_children as _children
from .core import tree_root
from .capabilities import (
    CONFORMANCE_SMOKE_TESTED, CONFORMANCE_STRUCTURE_ONLY, CONFORMANCE_TIER1_VERIFIED,
    CONFORMANCE_UNTESTED, get_capability,
)
from .utils.path_utils import failure_of, to_posix
from .utils.shown_names import noted_name, quoted_name

_CAPABILITY_METHODS = [
    ('get_functions', 'Functions'),
    ('get_classes', 'Classes'),
    ('get_imports', 'Imports'),
    ('get_structure', 'Structure'),
    ('get_decorators', 'Decorators'),
    ('get_types', 'Types'),
    ('get_comments', 'Comments'),
]


def _get_analyzer_capabilities(analyzer_cls) -> list:
    """Return list of capability labels for the given analyzer class."""
    return [label for method, label in _CAPABILITY_METHODS if hasattr(analyzer_cls, method)]


def _language_support_line(analyzer_cls) -> str:
    """Report full-analysis support honestly for BACK-979.

    A registered analyzer class only means reveal *knows how* to parse this
    language, not that the grammar is available right now — tree-sitter
    grammars are fetched from the network on first use of each language, and
    `--explain-file` used to unconditionally claim "Full language-specific
    analysis" regardless of whether that fetch had happened or would even
    succeed (offline/air-gapped hosts). Distinguish the two here.
    """
    from .treesitter import TreeSitterAnalyzer
    language = getattr(analyzer_cls, 'language', None)
    if not (language and issubclass(analyzer_cls, TreeSitterAnalyzer)):
        return "   ✅ Full language-specific analysis"

    from .core.treesitter_parse import is_downloaded
    if is_downloaded(language):
        base = "   ✅ Full language-specific analysis (grammar cached locally)"
    else:
        base = (
            "   ⚠️  Full language-specific analysis — grammar not yet downloaded; "
            "first parse will attempt a network fetch (see "
            "INSTALL.md#network-requirements for offline setups)"
        )
    return base + _conformance_caveat(analyzer_cls)


def _conformance_caveat(analyzer_cls) -> str:
    """BACK-1107: --explain-file's 'Full language-specific analysis' line
    used to claim that unconditionally even for a language whose conformance
    tier and known limitations (capabilities.py, already surfaced by
    --language-info's _build_full_support_info) show it's degraded. Wire the
    same data in here rather than letting a --explain-file caller believe
    they're getting tier1 analysis when they're not.
    """
    from .capabilities import get_capability, CONFORMANCE_TIER1_VERIFIED
    profile = get_capability(analyzer_cls)
    if profile is None:
        return ""
    if profile.conformance_level == CONFORMANCE_TIER1_VERIFIED and not profile.known_limitations:
        return ""
    lines = [f"   ⚠️  Conformance level: {profile.conformance_level}"]
    if profile.known_limitations:
        lines.append("   Known limitations:")
        for item in profile.known_limitations:
            lines.append(f"     - {item}")
    lines.append(f"   Run reveal help://languages/{profile.language} for full detail")
    return "\n\n" + "\n".join(lines)


def explain_file(path: str, verbose: bool = False) -> str:
    """Explain how reveal will analyze a file.

    Args:
        path: File path to explain
        verbose: Show additional technical details

    Returns:
        Formatted explanation string
    """
    file_path = Path(path)

    if not file_path.exists():
        return f"❌ File not found: {path}"

    # Get the analyzer that would be used
    analyzer_cls = get_analyzer(path, allow_fallback=True)

    if not analyzer_cls:
        return f"❌ No analyzer available for: {path}\n\nTry: reveal help://languages to see supported types"

    # Build explanation
    lines = []
    lines.append(f"📄 File: {path}")
    lines.append("")

    # Analyzer info
    analyzer_name = getattr(analyzer_cls, 'type_name', analyzer_cls.__name__.replace('Analyzer', ''))
    icon = getattr(analyzer_cls, 'icon', '📄')
    lines.append(f"🔍 Analyzer: {icon} {analyzer_name}")
    lines.append(f"   Class: {analyzer_cls.__name__}")

    # Check if it's a fallback
    is_fallback = getattr(analyzer_cls, 'is_fallback', False)
    if is_fallback:
        lines.append("")
        lines.append("⚠️  Tree-sitter Fallback Mode")
        fallback_lang = getattr(analyzer_cls, 'fallback_language', 'unknown')
        fallback_quality = getattr(analyzer_cls, 'fallback_quality', 'unknown')
        lines.append(f"   Language: {fallback_lang}")
        lines.append(f"   Quality: {fallback_quality}")
        lines.append("")
        lines.append("   What this means:")
        lines.append(f"   • {FALLBACK_SUPPORT_NOTE}")
        lines.append("   • No language-specific features")
        lines.append("   • Generic tree-sitter parsing")
    else:
        lines.append(_language_support_line(analyzer_cls))

    # Show capabilities (if verbose)
    if verbose:
        lines.append("")
        lines.append("🛠️  Capabilities:")
        caps = _get_analyzer_capabilities(analyzer_cls)
        if caps:
            for cap in caps:
                lines.append(f"   • {cap}")
        else:
            lines.append("   • Basic AST extraction")

    # Extension info
    ext = file_path.suffix.lower()
    if ext:
        lines.append("")
        lines.append(f"📋 Extension: {ext}")

    # Suggest alternatives
    if is_fallback:
        lines.append("")
        lines.append("💡 Tip: Check if a language-specific analyzer exists:")
        lines.append("   reveal help://languages | grep -i <language>")

    return "\n".join(lines)


class AstUnavailable(ValueError):
    """There is no syntax tree to show; *exit_code* says why: 2 for a request no tree answers, 3 for a failed read or
    parse (BACK-3161: the text was printed as the answer, exit 0)."""

    def __init__(self, message: str, exit_code: int) -> None:
        super().__init__(message)
        self.exit_code = exit_code


def show_ast(path: str, max_depth: Optional[int] = None) -> str:
    """Show the tree-sitter AST for a file.

    Args:
        path: File path to analyze
        max_depth: Maximum depth to display (None = unlimited)

    Returns:
        Formatted AST tree

    Raises:
        AstUnavailable: there is no tree to show
    """
    file_path = Path(path)

    if not file_path.exists():
        raise AstUnavailable(f"File not found: {path}", 2)

    # Get analyzer
    analyzer_cls = get_analyzer(path, allow_fallback=True)

    if not analyzer_cls:
        raise AstUnavailable(f"No analyzer available for: {path}", 2)

    # Check if it's a tree-sitter based analyzer
    from .treesitter import TreeSitterAnalyzer
    if not issubclass(analyzer_cls, TreeSitterAnalyzer):
        raise AstUnavailable(f"--show-ast needs a file tree-sitter parses; {path} is read by {analyzer_cls.__name__}", 2)

    try:
        # Create analyzer instance
        analyzer = analyzer_cls(path)

        # Get the AST
        if not hasattr(analyzer, 'tree') or not analyzer.tree:
            raise AstUnavailable(f"Failed to parse file: {path}", 3)

        # Format the AST
        lines = []
        lines.append(f"🌳 Tree-sitter AST: {quoted_name(str(path))}")
        # BACK-1129: a one-line banner up front, reusing the existing
        # node-cache-backed detection (no second tree walk) -- otherwise the
        # only signal a reader gets is spotting an inline "ERROR"/"MISSING"
        # marker somewhere in a tree that can run thousands of lines deep.
        if hasattr(analyzer, '_has_recovery_artifacts') and analyzer._has_recovery_artifacts():
            lines.append(
                "⚠ parse recovered with error/missing node(s) -- structure below may be incomplete or wrong"
            )
        lines.append("")

        root_node = tree_root(analyzer.tree)
        src_bytes = analyzer.content.encode('utf-8')
        lines.append(_format_ast_node(root_node, depth=0, max_depth=max_depth, src_bytes=src_bytes))

        return "\n".join(lines)

    except AstUnavailable:
        raise
    except (OSError, ValueError, TypeError) as e:
        raise AstUnavailable(f"cannot read {path}: {failure_of(e).cause}", 3) from e


def _format_ast_node(node, depth: int = 0, max_depth: Optional[int] = None, prefix: str = "", src_bytes: bytes = b"") -> str:
    """Format a tree-sitter node for display.

    Args:
        node: Tree-sitter node
        depth: Current depth
        max_depth: Maximum depth to display
        prefix: Prefix for tree structure

    Returns:
        Formatted node string
    """
    if max_depth is not None and depth >= max_depth:
        return f"{prefix}..."

    lines = []

    # Node type and text
    indent = "  " * depth
    node_type = node.type

    # BACK-1129: tree-sitter's error-recovery inserts MISSING tokens as
    # ordinary-looking zero-width leaves -- with no marker, a MISSING ')'
    # renders identically to a real empty token and the recovery is
    # invisible. Flag both recovery shapes distinctly so they're impossible
    # to miss in a large tree (ERROR already renders literally as the text
    # "ERROR" via its node kind, but with no highlighting it's easy to scroll
    # past on anything but a tiny file).
    is_missing = bool(node.is_missing)
    marker = " ⚠ MISSING" if is_missing else (" ⚠ ERROR" if node_type == 'ERROR' else "")

    # Show text for leaf nodes
    if node.child_count == 0:
        text = src_bytes[node.start_byte:node.end_byte].decode('utf-8', errors='ignore') if src_bytes else ""
        if len(text) > 50:
            text = text[:47] + "..."
        lines.append(f"{indent}{node_type}: \"{text}\"{marker}")
    else:
        lines.append(f"{indent}{node_type}{marker}")

    # Recurse for children
    for child in _children(node):
        lines.append(_format_ast_node(child, depth + 1, max_depth, prefix, src_bytes))

    return "\n".join(lines)


# Helper functions for language info

def _all_language_entries() -> Dict[str, Dict[str, Any]]:
    """`get_all_analyzers()` plus the fallback-only languages `--languages` lists.

    Fallback languages (haskell, ocaml, objc, ...) have no registered analyzer, so
    `get_all_analyzers()` omits them; `--language-info` said "Language not found" for
    languages `--languages` advertises and `reveal a.hs` opens (BACK-1650). Their set
    comes from `fallback_languages()`, the same source `--languages` reads; one
    dynamic analyzer class per grammar, so its extensions resolve as one language.
    """
    entries = dict(get_all_analyzers())
    classes: Dict[str, Any] = {}
    for ext, grammar in fallback_languages().items():
        if ext in entries:
            continue
        if grammar not in classes:
            classes[grammar] = get_analyzer(f"file{ext}", allow_fallback=True)
        cls = classes[grammar]
        if cls is None:
            continue
        entries[ext] = {
            'extension': ext,
            'name': display_name_for_extension(ext) or cls.type_name,
            'icon': getattr(cls, 'icon', ''),
            'class': cls,
            'category': getattr(cls, 'CATEGORY', 'code'),
            'is_fallback': True,
            'fallback_quality': cls.fallback_quality,
            'fallback_language': cls.fallback_language,
            'content_ambiguous': None,
        }
    return entries


def _find_language_by_name(language: str) -> Tuple[Optional[str], Optional[Dict], Optional[str]]:
    """Find extension and info by language name.

    Args:
        language: Language name to search for

    Returns:
        Tuple of (ext, info, error_message)
    """
    all_analyzers = _all_language_entries()
    wanted = language.lower()
    # The analyzer's language slug (`csharp`, `cpp`, `bash`) is the name reveal
    # uses everywhere else; `--language-info csharp` found nothing (BACK-1421).
    by_slug = [(ext, info) for ext, info in all_analyzers.items()
               if getattr(info['class'], 'language', None) == wanted]
    matches = by_slug or [(ext, info) for ext, info in all_analyzers.items()
                          if wanted in info['name'].lower()]

    if not matches:
        return None, None, f"❌ Language not found: {language}\n\nTry: reveal help://languages to see all supported languages"

    # When multiple extensions match, try to resolve to a single result.
    if len(matches) > 1:
        # 1. Prefer exact name match (e.g. "javascript" → "JavaScript" not "JavaScript React");
        #    a slug match is exact by construction.
        exact = by_slug or [(e, i) for e, i in matches if i['name'].lower() == wanted]
        if len(exact) == 1:
            return exact[0][0], exact[0][1], None
        # 2. If all exact-name matches share one analyzer class (e.g. .js/.jsx/.mjs/.cjs),
        #    return the shortest extension as the canonical one.
        if len(exact) > 1:
            classes = {id(i.get('class')) for _, i in exact}
            if len(classes) <= 1:
                exact.sort(key=lambda t: len(t[0]))
                return exact[0][0], exact[0][1], None

    if len(matches) > 1:
        lines = [f"🔍 Multiple matches for '{language}':"]
        lines.append("")
        for ext, info in matches:
            icon = info['icon'] or '📄'
            lines.append(f"  {icon} {info['name']} ({ext})")
        lines.append("")
        lines.append("Please specify extension: reveal help://languages/<extension>")
        return None, None, "\n".join(lines)

    ext, info = matches[0]
    return ext, info, None


def _validate_extension(ext: str) -> Tuple[Optional[Dict], Optional[str]]:
    """Validate extension exists and return its info.

    Args:
        ext: Extension to validate

    Returns:
        Tuple of (info, error_message)
    """
    all_analyzers = _all_language_entries()
    if ext not in all_analyzers:
        return None, f"❌ Extension not supported: {ext}\n\nTry: reveal help://languages"
    return all_analyzers[ext], None


def _build_language_header(info: Dict[str, Any], ext: str) -> List[str]:
    """Build language information header.

    Args:
        info: Language info dict
        ext: Extension

    Returns:
        List of header lines
    """
    icon = info['icon'] or '📄'
    return [
        f"{icon} {info['name']}",
        "=" * 50,
        "",
        f"📋 Extension: {ext}",
        f"🔧 Analyzer: {info['class'].__name__}",
        "",
    ]


def _detect_analyzer_capabilities(analyzer_cls) -> List[str]:
    """Detect capabilities from analyzer class.

    Args:
        analyzer_cls: Analyzer class to inspect

    Returns:
        List of capability descriptions
    """
    caps = []
    if hasattr(analyzer_cls, 'get_functions'):
        caps.append("Functions with signatures")
    if hasattr(analyzer_cls, 'get_classes'):
        caps.append("Classes with methods")
    if hasattr(analyzer_cls, 'get_imports'):
        caps.append("Import statements")
    if hasattr(analyzer_cls, 'get_decorators'):
        caps.append("Decorators/annotations")
    if hasattr(analyzer_cls, 'get_types'):
        caps.append("Type definitions")
    if hasattr(analyzer_cls, 'get_structure'):
        caps.append("File structure")
    if hasattr(analyzer_cls, 'get_comments'):
        caps.append("Comments and docstrings")

    return caps if caps else ["Basic structure extraction"]


def _build_fallback_info(info: Dict[str, Any]) -> List[str]:
    """Build fallback analyzer information.

    Args:
        info: Language info dict with fallback data

    Returns:
        List of information lines
    """
    return [
        "⚠️  Tree-sitter Fallback",
        f"   Language: {info['fallback_language']}",
        f"   Quality: {info['fallback_quality']}",
        "",
        "📊 Capabilities (Basic):",
        "   • Functions",
        "   • Classes",
        "   • Imports",
        "   • Structure",
        "",
        f"🎯 Conformance level: {CONFORMANCE_UNTESTED}",
        "",
        f"⚠️  Note: {FALLBACK_SUPPORT_NOTE}.",
        "   No language-specific features.",
    ]


# Every explicit analyzer was headed "✅ Full Language Support", above its own
# "Conformance level: smoke-tested" or "untested" line (BACK-1421). The headline
# says the level, in the words --languages tags each analyzer with.
_SUPPORT_HEADLINES = {
    CONFORMANCE_TIER1_VERIFIED: "✅ Explicit analyzer, tier1-verified",
    CONFORMANCE_SMOKE_TESTED: "🟡 Explicit analyzer, smoke-tested (not tier1-verified)",
    CONFORMANCE_STRUCTURE_ONLY: "🟡 Explicit analyzer, structure only",
    CONFORMANCE_UNTESTED: "⚪ Explicit analyzer, untested",
}


def _support_headline(conformance_level: Optional[str]) -> str:
    return _SUPPORT_HEADLINES.get(conformance_level or '', "✅ Explicit analyzer")


def _build_full_support_info(info: Dict[str, Any]) -> List[str]:
    """Build full language support information.

    Args:
        info: Language info dict

    Returns:
        List of information lines
    """
    profile = get_capability(info['class'])
    lines = [
        _support_headline(profile.conformance_level if profile is not None else None),
        "",
        "📊 Capabilities:",
    ]

    caps = _detect_analyzer_capabilities(info['class'])
    for cap in caps:
        lines.append(f"   • {cap}")

    # BACK-444: language capability profile — how trustworthy is --varflow /
    # unused-import detection for this language, and what's the evidence?
    if profile is not None:
        lines.append("")
        lines.append(f"🎯 Conformance level: {profile.conformance_level}")
        lines.append(f"   --varflow trust: {profile.varflow}")
        imports_unused_display = {
            True: ("yes (name-based; see known limitations)" if profile.known_limitations
                   else "yes (name-based)"),
            False: "not checked (imports listed, usage not analyzed)",
            None: "not supported (no import extractor)",
        }[profile.imports_unused]
        lines.append(f"   Unused-import detection: {imports_unused_display}")
        if profile.known_limitations:
            lines.append("   Known limitations:")
            for item in profile.known_limitations:
                lines.append(f"     - {item}")
        unsupported = profile.unsupported_features()
        if unsupported:
            from reveal.capabilities import PYTHON_ONLY_FEATURES
            lines.append("   Python-only features (not available here):")
            for name in unsupported:
                lines.append(f"     - {PYTHON_ONLY_FEATURES[name].invocation}")
        # BACK-880: measured recall from VALIDATION.md's independent-oracle
        # program, when this language has been through it.
        if profile.validation:
            lines.append("")
            lines.append("   Measured recall (VALIDATION.md):")
            for m in profile.validation:
                pct = f"{m.pre_fix_pct}%→{m.recall_pct}%" if m.pre_fix_pct is not None else f"{m.recall_pct}%"
                note_bits = []
                if m.sample_note:
                    note_bits.append(m.sample_note)
                if m.fixed_tickets:
                    note_bits.append(f"fixed: {', '.join(m.fixed_tickets)}")
                if m.open_tickets:
                    note_bits.append(f"open: {', '.join(m.open_tickets)}")
                note = f" ({'; '.join(note_bits)})" if note_bits else ""
                lines.append(f"     - {m.signal}: {pct} on {m.corpus}{note}")

    return lines


def _build_usage_examples(ext: str) -> List[str]:
    """Build usage example lines.

    Args:
        ext: Extension for examples

    Returns:
        List of example lines
    """
    return [
        "",
        "💡 Usage Examples:",
        f"   reveal file{ext}              # Show structure",
        f"   reveal file{ext} MyClass      # Extract specific class",
        f"   reveal check file{ext}      # Run quality checks",
        f"   reveal help://capabilities/file{ext}    # Show how it's analyzed",
    ]


def resolve_language(language: str) -> Tuple[Optional[str], Optional[Dict], Optional[str]]:
    """`(extension, info, error)` for a language name, slug or `.ext`; exactly
    one of info/error is set."""
    if not language.startswith('.'):
        return _find_language_by_name(language)
    ext = language.lower()
    info, error = _validate_extension(ext)
    return ext, info, error


def get_language_info_detailed(language: str) -> str:
    """Get detailed information about a language's capabilities.

    Args:
        language: Language name or extension (e.g., 'python', '.py')

    Returns:
        Formatted language information
    """
    ext, info, error = resolve_language(language)
    if error or not info or not ext:
        return error or "Language not found"

    # Build detailed information
    lines = _build_language_header(info, ext)

    # Add fallback or full support information
    if info['is_fallback']:
        lines.extend(_build_fallback_info(info))
    else:
        lines.extend(_build_full_support_info(info))

    # Add usage examples
    lines.extend(_build_usage_examples(ext))

    return "\n".join(lines)


def get_capabilities(path: str) -> Dict[str, Any]:
    """Get file capabilities as JSON for agent consumption.

    Pre-analysis introspection: tells agents what can be done with a file
    BEFORE actually analyzing it.

    Args:
        path: File path to check

    Returns:
        Dict with capabilities:
        {
            "file": "path/to/file.py",
            "analyzer": {"name": "python", "type": "explicit"},
            "extractable": {
                "types": ["function", "class", "method"],
                "description": "Python code elements"
            },
            "quality": {
                "available": true,
                "rule_categories": ["B", "C", "I", "M", "R", "S", "T"]
            },
            "flags": {
                "supported": ["--check", "--outline", "--head", "--tail"],
                "examples": ["reveal file.py main", "reveal check file.py"]
            }
        }
    """
    file_path = Path(path)
    result: Dict[str, Any] = {
        "file": noted_name(str(path)),
        "exists": file_path.exists(),
    }

    if not file_path.exists():
        result["error"] = f"File not found: {path}"
        return result

    # Get analyzer info
    analyzer_cls = get_analyzer(path, allow_fallback=True)

    if not analyzer_cls:
        result["analyzer"] = None
        result["error"] = f"No analyzer available for: {path}"
        return result

    # Analyzer info
    analyzer_name = getattr(analyzer_cls, 'type_name', analyzer_cls.__name__.replace('Analyzer', '').lower())
    is_fallback = getattr(analyzer_cls, 'is_fallback', False)

    result["analyzer"] = {
        "name": analyzer_name,
        "class": analyzer_cls.__name__,
        "type": "fallback" if is_fallback else "explicit",
    }

    if is_fallback:
        result["analyzer"]["fallback_language"] = getattr(analyzer_cls, 'fallback_language', 'unknown')
        result["analyzer"]["fallback_quality"] = getattr(analyzer_cls, 'fallback_quality', 'unknown')

    # BACK-444: language capability profile — is --varflow/imports_unused
    # actually trustworthy for this language, and what's the evidence?
    cap = get_capability(analyzer_cls)
    if cap is not None:
        result["capability"] = {
            "conformance_level": cap.conformance_level,
            "varflow": cap.varflow,
            "imports_unused": cap.imports_unused,
            "function_body_shape": cap.function_body_shape,
            "import_resolution": cap.import_resolution,
            "known_limitations": cap.known_limitations,
        }
        # BACK-880: measured recall/precision per signal, from VALIDATION.md's
        # independent-oracle validation program — narrower and more specific
        # than conformance_level ("has evidence at all") when present.
        if cap.validation:
            result["capability"]["validation"] = [
                {
                    "signal": m.signal,
                    "recall_pct": m.recall_pct,
                    "corpus": m.corpus,
                    "pre_fix_pct": m.pre_fix_pct,
                    "sample_note": m.sample_note,
                    "fixed_tickets": m.fixed_tickets,
                    "open_tickets": m.open_tickets,
                }
                for m in cap.validation
            ]

    # Determine extractable element types based on file extension
    ext = file_path.suffix.lower()
    extractable_types = _get_extractable_types(ext, is_fallback)

    result["extractable"] = {
        "types": extractable_types,
        "syntax": "reveal <file> <element_name>",
        "examples": _get_extraction_examples(path, extractable_types),
    }

    # Quality rules available
    rule_categories = _get_applicable_rule_categories(ext)
    result["quality"] = {
        "available": len(rule_categories) > 0,
        "rule_categories": rule_categories,
        "usage": "reveal check <file>" if rule_categories else None,
    }

    # Supported flags
    flags = ["--outline", "--head", "--tail", "--format json"]
    if rule_categories:
        flags.append("--check")
    if ext in get_markdown_extensions():
        flags.append("--links")
        flags.append("--section")

    result["flags"] = {
        "supported": flags,
        "examples": [
            f"reveal {shlex.quote(to_posix(path))}",
            f"reveal {shlex.quote(to_posix(path))} --format json",
        ]
    }

    if extractable_types:
        result["flags"]["examples"].append(
            f"reveal {shlex.quote(to_posix(path))} <{extractable_types[0]}_name>"
        )

    return result


def _get_extractable_types(ext: str, is_fallback: bool) -> list:
    """Determine extractable element types based on file extension.

    Returns types that work with the extraction system:
    - By name: reveal file.py my_function
    - By ordinal: reveal file.py @3 or reveal file.py function:2
    - Hierarchical: reveal file.py MyClass.method (for methods within classes)

    Note: 'method' is NOT a standalone type. Use Class.method syntax instead.
    Only types that map to category_to_type in structure.py are listed.
    """
    if ext in _EXTRACTABLE_BY_EXTENSION:
        return _EXTRACTABLE_BY_EXTENSION[ext]
    language = language_for_extension(ext)
    if language in _EXTRACTABLE_BY_LANGUAGE:
        return _EXTRACTABLE_BY_LANGUAGE[language]
    if is_fallback:
        # Generic fallback for tree-sitter supported languages
        return ['function', 'class']
    return []


# Keyed by language_for_extension() slug, so every extension of a language
# answers: an extension-keyed table reported no types for .mts/.cts/.kts/.hpp/
# .h++, which have dedicated analyzers (BACK-1255).
# Note: methods extracted via hierarchical syntax (Class.method), not as separate type
_EXTRACTABLE_BY_LANGUAGE: Dict[str, List[str]] = {
    'python': ['function', 'class', 'import'],
    'javascript': ['function', 'class'],
    'typescript': ['function', 'class', 'interface', 'type'],
    'tsx': ['function', 'class', 'interface', 'type'],
    'java': ['function', 'class', 'interface'],
    'go': ['function', 'struct', 'interface'],
    'rust': ['function', 'class', 'struct'],
    'ruby': ['function', 'class', 'module'],
    'c': ['function', 'struct'],
    'cpp': ['function', 'class', 'struct'],
    'csharp': ['function', 'class', 'interface'],
    'swift': ['function', 'class', 'struct'],
    'kotlin': ['function', 'class', 'interface'],
    'scala': ['function', 'class'],
    'php': ['function', 'class'],
    'lua': ['function'],
    'gdscript': ['function', 'class'],
    'bash': ['function'],
    'powershell': ['function'],
    'zig': ['function', 'struct', 'test', 'union'],
    'hcl': ['resource', 'variable', 'output', 'module'],  # .tf/.hcl
    'graphql': ['query', 'mutation', 'type', 'interface', 'enum'],
    'proto': ['message', 'service', 'rpc', 'enum'],
    'markdown': ['section'],  # headings map to section; code_block requires --code flag
    'json': ['key'],
    'yaml': ['key'],
    'toml': ['section', 'key'],  # TOML tables map to section
}

# Extensions whose types differ from their language's, or that have no language slug.
_EXTRACTABLE_BY_EXTENSION: Dict[str, List[str]] = {
    '.pyi': ['function', 'class', 'import'],
    '.tfvars': ['variable'],
    '.bat': ['function'],  # Windows Batch (labels)
    '.cmd': ['function'],  # Windows Command
    '.csv': ['row'],  # row number extraction (e.g., reveal data.csv 5)
    '.tsv': ['row'],
    '.ini': ['section', 'key'],
    '.properties': ['key'],
    '.xml': ['element'],  # element by tag name
    '.jsonl': ['record'],
    '.ipynb': ['cell'],
}


# Maps element type → list of example query suffixes (formatted with file_name)
_ELEMENT_TYPE_EXAMPLES = {
    "function": ["{f} main"],
    "class": ["{f} MyClass", "{f} MyClass.method"],  # includes hierarchical
    "section": ['{f} "Installation"'],
    "key": ["{f} database.host"],
    "struct": ["{f} Config"],
    "resource": ["{f} aws_instance.main"],
    "query": ["{f} GetUser"],
    "message": ["{f} UserRequest"],
    "row": ["{f} 5"],      # Row number
    "element": ["{f} bean"],  # XML tag name
    "record": ["{f} 1"],   # JSONL record number
}


def _get_extraction_examples(path: str, element_types: list) -> list:
    """Generate extraction examples based on element types."""
    file_name = Path(path).name
    examples = []
    for etype in element_types:
        for template in _ELEMENT_TYPE_EXAMPLES.get(etype, []):
            examples.append("reveal " + template.replace("{f}", shlex.quote(file_name)))
            if len(examples) >= 3:
                return examples
    return examples


def _get_applicable_rule_categories(ext: str) -> list:
    """Determine which rule categories apply to a file type."""
    categories = []

    # Python-specific rules
    if ext in ['.py', '.pyi']:
        categories.extend(['B', 'C', 'I', 'M', 'R', 'S', 'T'])  # Bugs, Complexity, Imports, Maintainability, Refactoring, Security, Types

    # Markdown rules
    if ext in get_markdown_extensions():
        categories.extend(['L', 'F'])  # Links, Frontmatter

    # Config file rules
    if ext in ['.yaml', '.yml', '.json', '.toml']:
        categories.extend(['F'])  # Frontmatter/schema validation

    # All files can have URL checks
    if ext in ['.md', '.markdown', '.py', '.js', '.ts']:
        categories.append('U')  # URLs

    # Nginx-specific
    if ext in ['.conf'] or 'nginx' in ext:
        categories.append('N')  # Nginx

    return sorted(set(categories))
