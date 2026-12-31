"""Returned contracts text; shared emission owns format and diagnostics."""
from functools import partial
from typing import Any, Callable, Dict, List

from ..base import BaseRenderer, capped_section
from ...adapters.surface import _unparsed_note
from ...utils.results import truncations_of, uncut_total
from ...utils.warning_render import meta_warning_lines

_LANGUAGE_LABELS: Dict[str, str] = {
    'python': 'Python',
    'typescript': 'TypeScript',
    'javascript': 'JavaScript',
    'java': 'Java',
    'kotlin': 'Kotlin',
    'csharp': 'C#',
    'php': 'PHP',
    'swift': 'Swift',
    'ruby': 'Ruby',
    'go': 'Go',
    'rust': 'Rust',
    'cpp': 'C++',
}

# The order languages are listed in, in the JSON and in the text: arbitrary but stable.
LANGUAGE_ORDER: List[str] = list(_LANGUAGE_LABELS)
# The kinds a report lists its contracts by.
CONTRACT_KINDS = ('abstract_classes', 'interfaces', 'typed_dicts', 'type_aliases', 'dataclasses', 'implementers', 'models',
                  'path_heuristic')
# The languages one scanner reads, whose contracts have TypeScript's kinds.
_INTERFACE_FAMILY = frozenset({'typescript', 'javascript', 'java', 'kotlin', 'csharp', 'php', 'swift'})

def _render_contract_groups(mode: str, report: Dict[str, Any], implementations_limit: int, total: Callable[[str], str]) -> List[str]:
    """Render one language's contract groups under its own labels/groupings."""
    lines: List[str] = []

    def group(label: str, kind: str, *, show_methods: bool, show_impls: bool) -> List[str]:
        return _render_group(label, report[kind], show_methods, show_impls, implementations_limit, total=total(kind))

    if mode in _INTERFACE_FAMILY:
        lines += group("Abstract Classes", 'abstract_classes', show_methods=False, show_impls=True)
        lines += group("Interfaces", 'interfaces', show_methods=False, show_impls=True)
        lines += group("Type Aliases", 'type_aliases', show_methods=False, show_impls=False)
        lines += group("Implementing Classes", 'implementers', show_methods=False, show_impls=False)
    elif mode == 'ruby':
        lines += group("Mixins (Modules)", 'interfaces', show_methods=False, show_impls=True)
        lines += group("Including Classes", 'implementers', show_methods=False, show_impls=False)
    elif mode == 'go':
        lines += group("Interfaces", 'interfaces', show_methods=False, show_impls=True)
        lines += group("Implementing Types (structural)", 'implementers', show_methods=False, show_impls=False)
    elif mode == 'rust':
        lines += group("Traits", 'interfaces', show_methods=False, show_impls=True)
        lines += group("Implementing Types", 'implementers', show_methods=False, show_impls=False)
    elif mode == 'cpp':
        lines += group("Abstract Classes (interfaces)", 'interfaces', show_methods=False, show_impls=True)
        lines += group("Subclasses", 'implementers', show_methods=False, show_impls=False)
    else:
        lines += group("Abstract Base Classes", 'abstract_classes', show_methods=True, show_impls=True)
        lines += group("Protocols", 'interfaces', show_methods=True, show_impls=True)
        lines += group("TypedDicts", 'typed_dicts', show_methods=False, show_impls=False)
        lines += group("Dataclasses", 'dataclasses', show_methods=False, show_impls=False)
        lines += group("Pydantic BaseModels", 'models', show_methods=False, show_impls=False)
        lines += group("Path-heuristic bases", 'path_heuristic', show_methods=True, show_impls=True)

    return lines

def rows_by_language(report: Dict[str, Any]) -> Dict[str, Any]:
    """*report* as its text prints it. The answer lists every language's rows together (BACK-3496); with more than one
    language the text has a section for each, so each language's lists go under its name (``go.interfaces``)."""
    languages = report.get('languages') or []
    if len(languages) < 2 or languages[0] in report:
        return report
    return {**report, **{language: {kind: [row for row in report[kind] or () if row['language'] == language] for kind in CONTRACT_KINDS}
                         for language in languages}}


def _heading_count(report: Dict[str, Any], language: str, kind: str) -> str:
    """How many contracts of *kind* a section's heading counts: the uncut number. ``--limit`` cuts a kind over all its
    languages and records one total for them, so a language's own number is then only known to be at least the rows left."""
    if not language:
        return str(uncut_total(report, kind))
    cut_over_all = any(entry.get('field') == kind for entry in truncations_of(report))
    return f"{uncut_total(report, f'{language}.{kind}')}{'+' if cut_over_all else ''}"


def _no_contracts_hint(mode: str) -> str:
    if mode in _INTERFACE_FAMILY:
        return "  Try widening the path or checking for interface/abstract class usage."
    if mode == 'ruby':
        return "  Try widening the path or checking for module/include/extend (mixin) usage."
    if mode == 'go':
        return "  Try widening the path or checking for interface type declarations."
    if mode == 'rust':
        return "  Try widening the path or checking for trait / impl-for declarations."
    if mode == 'cpp':
        return "  Try widening the path or checking for abstract classes (pure virtual methods)."
    return "  Try widening the path or checking imports for ABC/Protocol usage."


def _nothing_found(report: Dict[str, Any], languages: List[str]) -> List[str]:
    if report.get('unsupported_language'):
        return ["  reveal contracts currently supports Python, TypeScript, JavaScript, Java, C#, PHP, Swift, Kotlin, Ruby, Go, Rust, and C++.",
                f"  No supported files found — detected {report['unsupported_language']}.", '']
    hint = [_no_contracts_hint(languages[0] if languages else 'python')] if len(languages) < 2 else []
    return ["  No contracts or seams found.", *hint, '']


def _render_report(report: Dict[str, Any], implementations_limit: int = 5) -> List[str]:
    lines: List[str] = []
    report = rows_by_language(report)
    languages = report.get('languages') or []
    sections = [report[name] for name in languages] if len(languages) > 1 else [report]
    has_rows = any(section[kind] for section in sections for kind in CONTRACT_KINDS)
    path = report['path']
    total = report['total_contracts']

    lines.append('')
    lines.append(f"Contracts: {path}")
    lines.append("━" * 50)
    # BACK-518: warn when reveal only understood a minority of the tree — the
    # results (total>0) are a supported-language subset, or the emptiness
    # (total==0) is a false-clean on a mostly-unsupported repo (e.g. 15 stray
    # .py files in a Lua tree yielding "no contracts"), not a real verdict. The
    # coverage warning supersedes the legacy detect_non_python_language decline.
    warning = report.get('coverage', {}).get('warning', '')
    notices = [warning] if warning else []
    if report.get('unparsed_files'):  # BACK-1588: a file with no grammar is not a clean file
        notices.append(f"⚠ {_unparsed_note(report['unparsed_files'])}")
    for notice in notices:
        lines.append(notice)
        lines.append('')
    lines.append(f"Total contracts found: {total}")
    lines.append('')

    if not has_rows:
        return lines if warning else lines + _nothing_found(report, languages)
    if len(languages) < 2:
        return lines + _render_contract_groups(languages[0] if languages else 'python', report, implementations_limit,
                                               partial(_heading_count, report, ''))
    for name, section in zip(languages, sections):  # BACK-780: each language has its own labels
        lines += [f"── {_LANGUAGE_LABELS[name]} ──", '']
        lines += _render_contract_groups(name, section, implementations_limit, partial(_heading_count, report, name))
    return lines


def _render_group(
    label: str,
    entries: List[Dict[str, Any]],
    show_methods: bool,
    show_impls: bool,
    implementations_limit: int = 5,
    *, total: str,
) -> List[str]:
    lines: List[str] = []
    if not entries:
        return lines
    lines.append(f"{label} ({total}):")
    for cls in entries:
        name = cls['name']
        file_path = cls['file']
        line = cls['line']
        bases = cls.get('bases', [])
        bases_str = f"({', '.join(bases)})" if bases else ''
        lines.append(f"  {name}  {bases_str}  {file_path}:{line}")
        if show_methods and cls.get('abstract_methods'):
            methods = ', '.join(cls['abstract_methods'])
            lines.append(f"    → abstract: {methods}")
        if show_impls and cls.get('implementations'):
            impls = cls['implementations']
            impl_lines = capped_section(
                impls, implementations_limit or None,
                lambda item: f"{item['name']} ({item['file']}:{item['line']})",
                indent="    ← ", suffix=" (--implementations-limit 0 lists all, --implementations-limit N widens)")
            footer = impl_lines.pop() if implementations_limit and len(impls) > implementations_limit else None
            lines.append(f"    ← implements: {', '.join(impl_lines)}")
            if footer:
                lines.append(footer.replace("...", "…", 1))
    lines.append('')
    return lines


def contracts_text(report: Dict[str, Any]) -> str:
    return "\n".join(_render_report(report, report.get('implementations_limit', 5))) + "\n"


class ContractsRenderer(BaseRenderer):
    """Contract inventory renderer with a pure text body."""

    RENDERS_META_WARNINGS = True

    @classmethod
    def _failure_detail(cls, result: dict) -> List[str]:
        meta = result.get('meta') or {}
        warnings = [warning for warning in meta.get('warnings', [])
                    if warning.get('type') == 'analysis_incomplete' and warning.get('unit') == 'directories']
        return meta_warning_lines({**result, 'meta': {**meta, 'warnings': warnings}})

    @classmethod
    def _render_text(cls, result: dict) -> str:
        # Coverage and unparsed-source notices retain their established place
        # above the inventory. The shared warning owner renders everything else.
        meta = result.get('meta') or {}
        remaining = {**result, 'meta': {**meta, 'warnings': [
            warning for warning in meta.get('warnings', [])
            if warning.get('code') not in ('W-CONTRACTS-1', 'W-CONTRACTS-2')]}}
        diagnostics = meta_warning_lines(remaining)
        return contracts_text(result) + ('\n'.join(diagnostics) + '\n' if diagnostics else '')
