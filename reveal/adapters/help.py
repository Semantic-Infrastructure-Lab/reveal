"""Help adapter (help://) - Meta-adapter for exploring reveal's capabilities."""

import logging
import re
from dataclasses import dataclass, asdict, replace
from functools import partial
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from . import help_discovery
from .base import ResourceAdapter, Stability, register_adapter, register_renderer, _ADAPTER_REGISTRY, list_public_schemes
from .registry import OPS_SCHEMES, _SCAFFOLD_SCHEMES, is_internal_scheme
from ..errors import ElementNotFoundError
from ..utils.match_terms import TermValue, empty_term_error, match_terms
from ..utils.query_eval import apply_filters
from ..utils.query_parser import (CliBinding, LegacySpelling, ParamSpec, ResourceSpec, expression_list, param_schema,
                                  ParamValueError, parse_query_filters, where_param, whole_number)
from ..utils.results import (AnalysisCompleteness, FailureCause, ResultBuilder, note_truncation, note_warning,
                             result_execution_facts)
from reveal.reveal_types import CONTRACT_VERSION
from reveal.utils.lines import split_lines
from ..utils.path_utils import failure_of
from ..utils.causes import failure_cause

logger = logging.getLogger(__name__)


def _adapter_help_failed(field: str, method: str,
                         failures: List[Tuple[str, Exception]]) -> Optional[Dict[str, Any]]:
    """The ``meta.warnings`` entry for adapters whose ``get_help()``/``get_schema()`` raised.

    ``field`` is the part of the help result they are missing from; None when nothing failed
    (BACK-2254: the log line alone reached stderr, never a ``--format json`` reader).
    """
    if not failures:
        return None
    named = ', '.join(f'{scheme}:// ({failure_cause(e)})' for scheme, e in failures)
    return {
        'type': 'adapter_help_failed',
        'field': field,
        'count': len(failures),
        'adapters': [scheme for scheme, _e in failures],
        'message': f'{field}: {len(failures)} adapter(s) left out because {method} failed: {named}',
    }

# Valid help_category values for the help:// index listing.
# Guides without help_category (or with an unknown value) are accessible by
# topic name but don't appear in the index — same as today's uncategorized
# behavior, but now explicit rather than accidental.
VALID_HELP_CATEGORIES = {
    'getting_started',
    'ai_guides',
    'feature_guides',
    'best_practices',
    'dev_guides',
}


def _read_help_frontmatter(path: Path) -> Dict[str, str]:
    """Extract help_* fields from a markdown file's YAML frontmatter.

    Returns an empty dict if the file has no frontmatter or yaml parsing fails.
    Only the four help_* fields are read; other frontmatter is ignored.

    Fields:
        help_topic        Canonical topic for index display (optional). If set,
                          only this topic gets help_category — other aliases of
                          the same file remain reachable but stay out of the index.
        help_description  One-line description shown in the help index.
        help_category     One of VALID_HELP_CATEGORIES; absent or empty hides
                          the topic from the index but keeps direct access.

    A guide's token cost is not read from here: _guide_token_estimate measures
    the file (BACK-1610 -- the typed help_token_estimate values had drifted, e.g.
    tricks ~3,500 for a ~12,900-token guide).
    """
    # Lazy import — yaml isn't needed unless the help adapter is instantiated,
    # and we want to keep this helper testable in isolation from the markdown
    # adapter's frontmatter machinery.
    from .markdown.files import extract_frontmatter
    fm = extract_frontmatter(path) or {}
    return {
        k: str(fm[k])
        for k in ('help_topic', 'help_description', 'help_category')
        if k in fm and fm[k] is not None
    }


def _guide_token_estimate(path: Path) -> str:
    """'~N' tokens for a guide's body (chars / 4, frontmatter stripped), the
    estimate V014 and the progressive-disclosure footer use. Rounded to 50, or
    to 1,000 from 10,000 up, so the index doesn't churn on every small edit."""
    tokens = len(_strip_frontmatter(path.read_text(encoding='utf-8'))) // 4
    step = 1000 if tokens >= 10_000 else 50
    return f"~{max(step, round(tokens / step) * step):,}"


def _strip_frontmatter(content: str) -> str:
    """Remove a leading YAML front-matter block (``---`` … ``---``) from text.

    Guides start with front matter consumed by the topic registry; it must not
    appear in rendered help. Returns *content* unchanged if it does not open
    with a front-matter fence.
    """
    if not content.startswith('---'):
        return content
    lines = split_lines(content)
    # First line is the opening fence; find the closing fence.
    for i in range(1, len(lines)):
        if lines[i].strip() == '---':
            # Drop fences + body, plus a single trailing blank line if present.
            rest = lines[i + 1:]
            if rest and rest[0].strip() == '':
                rest = rest[1:]
            return '\n'.join(rest)
    return content  # No closing fence — leave content untouched.


@dataclass(frozen=True)
class GuideEntry:
    """Registered help topic with metadata sourced from guide frontmatter.

    A single guide file can be reached via multiple topics (aliases). All
    topics for the same file share the same description/category/token_estimate
    pulled from that file's frontmatter — the renderer dedupes by file path
    when building the index.
    """
    topic: str
    file: str               # relative path under reveal/docs/
    description: str = ""
    category: str = ""      # one of VALID_HELP_CATEGORIES, or "" to hide from index
    token_estimate: str = ""
    # BACK-931: True when another topic is this file's canonical name. Computed
    # in _discover_and_merge_guides, not here — a single entry can't know about
    # its siblings at construction time. Lets audits (e.g. topic-reachability
    # completeness checks) filter the ~40 alias topics (ast-adapter, mcp-setup,
    # ...) out of _list_topics() without changing what _list_topics() itself
    # returns (aliases must stay resolvable for typo-suggestion matching).
    is_alias: bool = False

    def to_dict(self) -> Dict[str, str]:
        return asdict(self)

_EXAMPLE_RECIPES: Dict[str, Dict[str, Any]] = {
    'security': {
        'type': 'query_recipes',
        'task': 'security',
        'description': 'Security review — auth code, complex query construction, certificate expiry, the external attack surface',
        'recipes': [
            {'goal': 'Find authentication functions', 'query': "reveal ast src --where 'name~=auth' --kind function", 'description': 'Locate authentication-related code', 'output_type': 'ast_query'},
            {'goal': 'Check SSL certificate expiry', 'query': 'ssl://example.com --expiring-within=30', 'description': 'Find certificates expiring soon', 'output_type': 'ssl_check'},
            {'goal': 'Find SQL query construction', 'query': "reveal ast src --where 'name~=query' --where 'complexity>5'", 'description': 'Locate complex database queries (SQL injection risk)', 'output_type': 'ast_query'},
            {'goal': 'Map the external attack surface', 'query': 'reveal surface src', 'description': 'Every CLI, HTTP route, env var, network call, and filesystem write the system touches — taxonomy-based, project-specific clients outside known libraries not detected', 'output_type': 'surface_scan'},
        ]
    },
    'codebase': {
        'type': 'query_recipes',
        'task': 'codebase',
        'description': 'Codebase exploration and understanding',
        'recipes': [
            {'goal': 'Get project overview', 'query': 'reveal src/', 'description': 'Progressive disclosure: structure first'},  # a directory_tree; file-mode views declare no adapter schema
            {'goal': 'Find entry points', 'query': "reveal ast src --where 'name=main*' --kind function", 'description': 'Locate main() and main_* entry point functions', 'output_type': 'ast_query'},
            {'goal': 'List all classes', 'query': 'reveal ast src --kind class --sort name', 'description': 'Enumerate class hierarchy for structural overview', 'output_type': 'ast_query'},
            {'goal': 'Find complex code', 'query': "reveal ast src --where 'complexity>15'", 'description': 'Locate high-complexity functions', 'output_type': 'ast_query'},
            {'goal': 'Find architectural seams', 'query': 'reveal contracts src', 'description': 'ABCs, Protocols, TypedDicts, dataclasses, BaseModels — where the interface boundaries are', 'output_type': 'contracts'},
        ]
    },
    'due-diligence': {
        'type': 'query_recipes',
        'task': 'due-diligence',
        'description': 'Technical due-diligence workflow — orient, find risk, quantify coupling, blast-radius, duplication, test honesty (run in order)',
        'recipes': [
            {'goal': '0. Map the project', 'query': 'reveal overview <repo>', 'description': 'Recognized code-file/language counts, major components, bounded static import relationships and coverage. Follow targeted queries for deeper assessment; capped scans disclose their limits', 'output_type': 'overview'},
            {'goal': '1. What fraction of this is first-party', 'query': 'reveal metrics <repo> --view provenance', 'description': 'Provenance (first_party/test/vendor/minified) for every file, full population — not the ranked subset the metrics view=hotspots entries tag. Run this before ranking anything, so noise (vendored/generated/test code) doesn\'t dominate the rest of this workflow', 'output_type': 'metrics_provenance'},
            {'goal': '2. Where is the risk concentrated', 'query': "reveal ast <repo> --where 'complexity>25' --sort=-complexity", 'description': 'The files/functions carrying disproportionate complexity — where future incidents will trace back to (files: reveal metrics <repo> --view hotspots)', 'output_type': 'ast_query'},
            {'goal': '3. How coupled is it', 'query': 'reveal imports <repo> --circular', 'description': 'Circular-dependency groups — a concrete, checkable architectural-debt number for a DD memo', 'output_type': 'circular_dependencies'},
            {'goal': '4. If I touch this, what breaks', 'query': 'reveal imports <repo>/<module> --importers', 'description': 'Who imports this module (blast radius), each importer with its import line (depends://<repo>/<module> is the retired spelling). For a function: reveal <repo>/<file> <fn> --view effects (note: intra-procedural only — "none" means none in this body, not safe to change)', 'output_type': 'module_importers'},
            {'goal': "5. What's duplicated or unused", 'query': "reveal check <repo> --select D,I", 'description': "Duplicate functions (D001) and import problems, unused imports among them (I rules). To ask whether one function is used, list its callers: reveal calls <repo> --callers NAME (an empty answer is not proof of dead code: dynamic dispatch and framework hooks leave no static call)"},
            {'goal': '6. Is the test suite honest', 'query': 'reveal patches <repo>/tests --view target --limit 15', 'description': 'Mock/patch-pressure grouped by target (Python/TS-JS) — which boundaries are over-mocked, a test-trust smell', 'output_type': 'patches_scan'},
            {'goal': '7. Did recent changes hold up', 'query': 'reveal check --changed <old-tag>..<new-tag>', 'description': 'Quality rules over the files a git range changed (or main..feature for an open PR); structure of the same range: reveal diff git://<old-tag>/. git://<new-tag>/. — CLI flag, no URI adapter form'},
            {'goal': '8. Diff structure across two revisions', 'query': 'reveal diff git://<file>@<refA> git://<file>@<refB>', 'description': 'Structural diff between two revisions of a file. For a whole-repo architecture delta, use reveal overview <repo> --against <ref> instead', 'output_type': 'diff_comparison'},
            {'goal': 'Bonus: curate an LLM-ready context snapshot', 'query': 'reveal pack <repo> --architecture', 'description': 'Token-budgeted export of the whole tree, boosted toward widely imported files using import fan-in — for handing the codebase to another agent, not for the DD memo itself', 'output_type': 'pack'},
        ]
    },
    'debugging': {
        'type': 'query_recipes',
        'task': 'debugging',
        'description': 'Debugging and error investigation',
        'recipes': [
            {'goal': 'Find error handlers', 'query': "reveal ast src --where 'name~=error' --kind function", 'description': 'Locate error handling code', 'output_type': 'ast_query'},
            {'goal': 'Check recent changes', 'query': 'reveal git . --view history', 'description': 'Review recent commit history', 'output_type': 'git_ref'},
            {'goal': 'Find large functions', 'query': "reveal ast src --where 'lines>100' --kind function", 'description': 'Locate potentially problematic large functions', 'output_type': 'ast_query'},
            {'goal': 'Walk the call chain from an entry point', 'query': 'reveal calls src --callees main --depth 2 --detail full', 'description': 'Level-by-level callee walk with params and side effects — see the actual path a bug report walks', 'output_type': 'calls_callees'},
        ]
    },
    'quality': {
        'type': 'query_recipes',
        'task': 'quality',
        'description': 'Code quality and hotspot analysis',
        'recipes': [
            {'goal': 'Find quality hotspots', 'query': 'reveal metrics src --view hotspots', 'description': 'Files ranked by hotspot score, each with its quality score, issues and path-only provenance tag; --fail-on findings exits 1 for a file below quality 70 or a function above complexity 20 (replaces hotspots://)', 'output_type': 'metrics_summary'},
            {'goal': 'Rank the most complex functions', 'query': "reveal ast src --where 'complexity>=10' --sort=-complexity --limit 10", 'description': 'Functions by descending cyclomatic complexity across the tree (the function half of the retired hotspots://; JSON keeps the global order)', 'output_type': 'ast_query'},
            {'goal': 'Get an overall quality score', 'query': 'reveal metrics src', 'description': 'Codebase-wide metrics — lines, functions, quality score — the raw numbers the hotspot ranking scores', 'output_type': 'metrics_summary'},
            {'goal': 'Check code complexity', 'query': "reveal ast src --where 'complexity>10'", 'description': 'High complexity functions', 'output_type': 'ast_query'},
            {'goal': 'Find long functions lacking simplicity', 'query': "reveal ast src --where 'lines>50' --kind function --sort=-lines", 'description': 'Large functions sorted by size — prime documentation/refactor targets', 'output_type': 'ast_query'},
            {'goal': 'Which third-party and stdlib packages the code uses', 'query': 'reveal imports src --external', 'description': 'Unresolved (third-party or unresolved-local) and stdlib packages by use, with the languages importing each — pair with --circular and --unused for the rest of a dependency health check', 'output_type': 'external_packages'},
            {'goal': 'Where test mocking hides real coupling', 'query': 'reveal patches src --view pressure', 'description': 'Joins test patch/mock pressure with production boundary fan-out — over-mocked boundaries are untested boundaries', 'output_type': 'patches_pressure'},
        ]
    },
    'infrastructure': {
        'type': 'query_recipes',
        'task': 'infrastructure',
        'description': 'Server infrastructure inspection — nginx, SSL, domains, cPanel, AutoSSL, Let\'s Encrypt',
        'recipes': [
            {'goal': 'Inspect nginx vhost', 'query': 'nginx://example.com', 'description': 'Ports, upstreams, auth, locations for a domain', 'output_type': 'nginx_vhost_summary'},
            {'goal': 'List all nginx vhosts', 'query': 'nginx://', 'description': 'Overview of all enabled nginx sites', 'output_type': 'nginx_sites_overview'},
            {'goal': 'Check nginx upstream health', 'query': 'nginx://example.com/upstream', 'description': 'TCP reachability of proxy_pass backends', 'output_type': 'nginx_vhost_upstream'},
            {'goal': 'Check SSL certificate', 'query': 'ssl://example.com --check', 'description': 'Certificate health, expiry, chain validity', 'output_type': 'ssl_check'},
            {'goal': 'Validate nginx SSL certs from config', 'query': 'ssl://nginx:///etc/nginx/conf.d/*.conf --check --local-certs', 'description': 'Check cert files referenced by nginx (no network)', 'output_type': 'ssl_cert_file_validation'},
            {'goal': 'Domain health check', 'query': 'domain://example.com --check', 'description': 'DNS propagation, SSL status, registration info', 'output_type': 'domain_health_check'},
            {'goal': 'Check cPanel AutoSSL run outcomes', 'query': 'autossl://latest?only-failures', 'description': 'Most recent AutoSSL run, failures only — per-domain DCV/TLS outcomes without wading through the passing domains', 'output_type': 'autossl_run'},
            {'goal': 'Full cPanel user audit', 'query': 'cpanel://johndoe/full-audit', 'description': 'One-shot composite: SSL + ACL + nginx ACME readiness; exits 2 on any failure (add --format=json for scripting)', 'output_type': 'cpanel_full_audit'},
            {'goal': "Find Let's Encrypt cert issues", 'query': 'letsencrypt:// --check-orphans', 'description': 'Certs not referenced by any nginx ssl_certificate directive — renewal candidates nobody is using (also: --check-duplicates for identical-SAN certs)', 'output_type': 'letsencrypt_inventory'},
        ]
    },
    'documentation': {
        'type': 'query_recipes',
        'task': 'documentation',
        'description': 'Documentation search and analysis — markdown, front matter',
        'recipes': [
            {'goal': 'Find docs by topic in body', 'query': 'reveal markdown docs/ --match nginx', 'description': 'Search doc body text (after frontmatter)', 'output_type': 'markdown_query'},
            {'goal': 'Find all guides', 'query': 'reveal markdown docs/ --where type=guide', 'description': 'Filter by frontmatter field value', 'output_type': 'markdown_query'},
            {'goal': 'Find recent docs about deployment', 'query': 'reveal markdown docs/ --match deploy --sort=-modified --limit 10', 'description': 'Body search with recency sort', 'output_type': 'markdown_query'},
            {'goal': 'Rank multi-word body search, best match first', 'query': 'reveal markdown docs/ --match auth --match token --explain', 'description': 'Results sort by relevance_score (term frequency + heading proximity); --explain adds a per-term score breakdown', 'output_type': 'markdown_query'},
            {'goal': 'Validate internal links', 'query': 'reveal docs/README.md --links --link-type internal', 'description': 'Find broken internal links in a doc'},
            {'goal': 'Get document outline', 'query': 'reveal docs/README.md --outline', 'description': 'Hierarchical heading tree'},
            {'goal': 'Who links to this doc before I rename/move it', 'query': 'reveal markdown docs/ --backlinks auth.md', 'description': 'Cheap single-doc pre-edit staleness check', 'output_type': 'markdown_backlinks'},
            {'goal': 'Whole-tree link graph (forward + backlinks + orphans)', 'query': 'reveal markdown docs/ --view links', 'description': 'Every doc\'s inbound/outbound edges in one call', 'output_type': 'markdown_link_graph'},
            {'goal': 'Frontmatter maintenance queue', 'query': 'reveal markdown docs/ --view lint', 'description': 'Malformed YAML and no-frontmatter files, one list not one-file-at-a-time', 'output_type': 'markdown_frontmatter_lint'},
            {'goal': 'Frontmatter queue including missing required fields', 'query': 'reveal markdown docs/ --view lint --lint-fields title,type', 'description': 'Same queue, also flags files missing title/type', 'output_type': 'markdown_frontmatter_lint'},
        ]
    },
    'sessions': {
        'type': 'query_recipes',
        'task': 'sessions',
        'description': 'Claude Code and Codex CLI session analysis — tool usage, files, errors, prompt/answer pairs, search',
        'recipes': [
            {'goal': 'Session overview', 'query': 'reveal claude://session/my-session', 'description': 'Message count, tool calls, duration, tool summary', 'output_type': 'claude_session_overview'},
            {'goal': 'Search across all sessions', 'query': 'reveal claude://sessions/ --match validate_token', 'description': 'Cross-session content search', 'output_type': 'claude_cross_session_search'},
            {'goal': 'Session tool usage', 'query': 'reveal claude://session/my-session/tools', 'description': 'Tool call counts and success rates', 'output_type': 'claude_tool_summary'},
            {'goal': 'Files touched in a session', 'query': 'reveal claude://session/my-session/files', 'description': 'All Read/Write/Edit operations', 'output_type': 'claude_files'},
            {'goal': 'Session errors', 'query': 'reveal claude://session/my-session --errors', 'description': 'All errors with context', 'output_type': 'claude_errors'},
            {'goal': 'Prompt/answer pairs for a session', 'query': 'reveal claude://session/my-session/exchanges', 'description': 'Each human prompt paired with the assistant\'s final answer, skipping thinking-only and tool-only turns in between', 'output_type': 'claude_exchanges'},
            {'goal': 'Codex session overview', 'query': 'reveal codex://SESSION-ID', 'description': 'Turns, tools, tokens, duration for a Codex CLI session', 'output_type': 'codex_session_overview'},
            {'goal': 'Filter Codex sessions by title', 'query': "reveal codex://sessions/ --where 'session~=validate_token'", 'description': 'Metadata filter by title or first message (SQLite index, no JSONL scan)', 'output_type': 'codex_session_list'},
            {'goal': 'Full-text search across Codex content', 'query': "reveal codex://sessions/ --match authentication", 'description': 'Scan JSONL event files for a term', 'output_type': 'codex_content_search'},
        ]
    },
    'history': {
        'type': 'query_recipes',
        'task': 'history',
        'description': 'Prompt history and session discovery across all projects',
        'recipes': [
            {'goal': 'Recent prompts', 'query': 'reveal claude://history', 'description': 'Last 50 prompts across all projects', 'output_type': 'claude_history'},
            {'goal': 'Search prompt history', 'query': 'reveal claude://history --since 2026-03-01 --match deploy', 'description': 'Filter prompts by keyword and date', 'output_type': 'claude_history'},
            {'goal': 'Prompts for a specific project', 'query': 'reveal claude://history --project my-project', 'description': 'Scope history to one project', 'output_type': 'claude_history'},
            {'goal': 'List all sessions', 'query': 'reveal claude://sessions/', 'description': 'All sessions with metadata', 'output_type': 'claude_session_list'},
        ]
    },
    'data': {
        'type': 'query_recipes',
        'task': 'data',
        'description': 'Database and structured data inspection — SQLite, MySQL, Excel, JSON',
        'recipes': [
            {'goal': 'List database tables', 'query': 'reveal sqlite:///path/to/app.db', 'description': 'Schema overview with row counts', 'output_type': 'sqlite_database'},
            {'goal': 'Inspect a table', 'query': 'reveal sqlite:///path/to/app.db/users', 'description': 'Columns and types, indexes, foreign keys, row count, CREATE statement (schema only: sqlite:// returns no row data)', 'output_type': 'sqlite_table'},
            {'goal': 'MySQL server overview', 'query': 'reveal mysql://user:pass@host', 'description': 'Server health: connections, InnoDB, replication, storage (the path names a section, e.g. mysql://host/databases, not a database)', 'output_type': 'mysql_server'},
            {'goal': 'Inspect an Excel workbook', 'query': 'reveal xlsx:///path/to/data.xlsx', 'description': 'Sheet names numbered for --sheet N, dimensions, row and column counts (reveal data.xlsx is the file view of the same sheets)', 'output_type': 'xlsx_workbook'},
            {'goal': 'Query a JSON file by path', 'query': 'reveal json config.json --view flatten', 'description': 'Flatten to grep-able dotted-path format (also: ?schema for type structure, ?gron as an alias for ?flatten)', 'output_type': 'json_flatten'},
        ]
    },
    'runtime': {
        'type': 'query_recipes',
        'task': 'runtime',
        'description': 'Runtime environment — env vars, reveal install state',
        'recipes': [
            {'goal': 'All environment variables', 'query': 'reveal env', 'description': 'Full env dump grouped by category (System, Python, Node, Application, Custom); sensitive values redacted', 'output_type': 'environment'},
            {'goal': 'Filter env by prefix', 'query': "reveal env --format=grep | grep '^env://DB_'", 'description': 'Show only DB_* variables, one env://NAME:value line each (env takes no options)', 'output_type': 'environment'},
            {'goal': 'Reveal install info', 'query': 'reveal reveal://', 'description': 'Registered analyzers, adapters, rules', 'output_type': 'reveal_structure'},
        ]
    },
}


class HelpRenderer:
    """Renderer for help system results."""

    @staticmethod
    def render_structure(result: dict, format: str = 'text') -> None:
        """Render the topic list, or the topic page the structure call answered (``reveal help quick``,
        ``reveal help://search --match TEXT``: the declared subcommand answers a topic through the structure call).

        Args:
            result: Structure dict from HelpAdapter.get_structure()
            format: Output format ('text', 'json', 'grep')
        """
        # Imported here: reveal.rendering imports reveal.adapters (through its
        # help renderer), so a module-level import made `import reveal.rendering`
        # fail with a circular ImportError when it ran first.
        from ..rendering import render_help
        render_help(result, format, list_mode=result.get('type') == HelpAdapter.RESULT_TYPE)

    @staticmethod
    def render_element(result: dict, format: str = 'text') -> None:
        """Render specific help topic.

        Args:
            result: Element dict from HelpAdapter.get_element()
            format: Output format ('text', 'json', 'grep')
        """
        from ..rendering import render_help
        render_help(result, format)


_SEARCH_ANSWER = ('help_search',)
_search_term = TermValue('match', '--match TEXT')


def _refuse_retired_noun(word: str) -> None:
    """A noun at the error stage is refused with its row's text before any page of that name is read: help://NOUN,
    help://NOUN/SECTION and help://schemas/NOUN say what ``reveal NOUN`` says, exit 2 on every transport (BACK-2771,
    ruling 3; BACK-2937). A noun still at the note stage answers its pages."""
    from ..cli.invocation import refused_noun_row, retirement_note
    key = refused_noun_row(word)
    if key is not None:
        retirement_note(key)  # the row is at the error stage: this raises RetiredSpellingError with its text


def _listable(topic: str) -> bool:
    """Whether the index and the pointers may name ``help://TOPIC``: a noun at the error stage is refused (the topic
    ``_refuse_retired_noun`` answers with its row's text), so listing it sends the reader to an exit 2 (BACK-2968,
    BACK-2958). The one filter for the topic list, the adapter list and the guide index (the search reads the last two)."""
    from ..cli.invocation import refused_noun_row
    return refused_noun_row(topic) is None


def _search_terms(value: Any) -> List[str]:
    """help search's terms: one string, or every repeat of a repeated --match, each nonblank; a hit holds every word."""
    return [_search_term(item) for item in value] if isinstance(value, (list, tuple)) else [_search_term(value)]


def _plus_is_space(value: Any) -> Any:
    """The legacy ``?search=`` read ``+`` as a space (``unquote_plus``), so ``?search=find+callers`` keeps its answer
    until the cut; the canonical ``match`` decodes percent escapes once and keeps ``+`` literal, as Markdown's does."""
    if isinstance(value, (list, tuple)):
        return [item.replace('+', ' ') if isinstance(item, str) else item for item in value]
    return value.replace('+', ' ') if isinstance(value, str) else value


# help search's term is the shared match control (D21, BACK-2773; COMMAND_MODEL "Match text"): ?search= and --search are
# its legacy words until the cut, and an empty term is refused by the binder (BACK-2736). Repeated terms AND, as the words
# of one term already do.
_SEARCH_MATCH = ParamSpec('match', 'array', 'Full-text search over guides, adapters and recipes (reveal help://search '
                          '--match TEXT, or reveal help --match TEXT); a hit holds every word; repeat to add terms', None,
                          _search_terms,
                          ('--match navigation', '--match "find callers"'), repeatable=True, uri_codec='percent',
                          cli=CliBinding(('--match',), metavar='TEXT'),
                          legacy=(LegacySpelling('search', flag='--search', codec=_plus_is_space),), answers=_SEARCH_ANSWER)
# The search's hit cap; the rest is recorded as a cut (BACK-1543). The shared row cap (COMMAND_MODEL "Caps"; ruling S6 on
# BACK-2773): ?top= and --top are its legacy words until the cut (BACK-1383 added top).
_SEARCH_LIMIT = ParamSpec('limit', 'integer', 'Search hits to list; 0 = every hit', 20, whole_number,
                          ('--match callers --limit 50', '--match callers --limit 0'), minimum=0, zero_policy='all',
                          cli=CliBinding(('--limit',), metavar='N'), legacy=(LegacySpelling('top', flag='--top'),),
                          answers=_SEARCH_ANSWER)
_INTERNAL_TERM = re.compile(r'internal!?=(true|false)')
# The two catalogs that leave reveal's internal rows out, by the topic that selects them.
_CATALOG_ANSWERS = {'rules': 'help_rules', 'adapters': 'adapter_summary'}


def _internal_terms(value: Any) -> List[str]:
    terms = expression_list(value)
    if not all(_INTERNAL_TERM.fullmatch(term) for term in terms):
        raise ParamValueError(f"help filters on internal only: --where internal=true or internal=false, got {terms!r}")
    return terms


# The rules and adapters catalogs list the public rows; a where on internal searches every row, so internal=true is the
# rows --rules --all and --adapters --all added (D22, BACK-1055 H7).
_CATALOG_WHERE = replace(where_param('Which rows of help://rules or help://adapters, public and internal alike: '
                                     'internal=true or internal=false (without it, the public ones)',
                                     ("reveal help://rules --where internal=true",), convert=_internal_terms, fields=('internal',)),
                         answers=tuple(_CATALOG_ANSWERS.values()))
# help's whole vocabulary: a key outside it, or an api.query keyword, is refused as unsupported; match and limit are read
# by the search only and where by the two catalogs, so another topic refuses them (COMMAND_MODEL "Applicability";
# BACK-2764, BACK-2767).
HELP_PARAM_SPECS = (_SEARCH_MATCH, _SEARCH_LIMIT, _CATALOG_WHERE)
# The RETIREMENTS row of the search's older address, the term in the path (help://search/<term>; ruling S7).
SEARCH_PATH_RETIREMENT = 'target:help.search-term'
# The errors of a topic page whose address names nothing that exists: an invalid request (D6), not a failed answer.
_NAMES_NOTHING = frozenset({'Invalid section', 'Section not found', 'Unknown adapter', 'Unknown task',
                            'Unknown output type', 'CLI-only subcommand', 'No schema available', 'No help available'}) | help_discovery.NAMES_NOTHING
# The answer types of a help topic page, which the index's type stands for (``result_type_at``): help is a declared
# subcommand (ruling S5-A, BACK-2773), so every page is qualified as one of these before it is shown.
_TOPIC_TYPES = (
    ('static_guide', 'A markdown guide, e.g. help://ast or help://agent'),
    ('help_section', 'One section of an adapter guide, e.g. help://ast/workflows'),
    ('static_help', 'A bounded section of AGENT_HELP.md, e.g. help://anti-patterns'),
    ('adapter_help', "An adapter's own help data where it has no guide, e.g. help://reveal"),
    ('file_analyzer', 'A file-based analyzer that is not a URI scheme, e.g. help://nginx'),
    ('adapter_summary', 'help://adapters: every adapter with its description'),
    ('help_quick', 'help://quick: which adapter or flag fits a task'),
    ('adapter_schema_index', 'help://schemas: adapters that provide a schema'),
    ('adapter_schema_all', 'help://schemas/index (thin) or help://schemas/all (full)'),
    ('adapter_schema', "help://schemas/<adapter>: one adapter's machine-readable schema"),
    ('query_recipes_index', 'help://examples: recipe categories'),
    ('query_recipes', 'help://examples/<task>: runnable recipes for one task'),
    ('help_rules', 'help://rules: the quality-rule catalog'),
    ('help_languages', 'help://languages: supported languages and file types'),
    ('help_relationships', 'help://relationships: which adapters work together'),
    *help_discovery.TOPIC_TYPES,
)
_FENCE_RE = re.compile(r'^\s*(```|~~~)')
_HEADING_RE = re.compile(r'^(#{1,6})\s+(.*)')


_COMMAND_LINE = re.compile(r'(?:^|`)\s*reveal \S')


def _shows_command(lines: List[str]) -> bool:
    """Whether ``lines`` hold a fenced block or a ``reveal ...`` command a reader can run."""
    return any(line.lstrip().startswith('```') or _COMMAND_LINE.search(line) for line in lines)


def _without_contents_section(lines: List[str]) -> List[str]:
    """``lines`` without a level-2 "Table of Contents" / "Contents" section."""
    headings = [(i, text) for i, level, text in _markdown_headings(lines) if level == 2]
    for n, (start, text) in enumerate(headings):
        if text.strip().lower() in ('table of contents', 'contents'):
            end = headings[n + 1][0] if n + 1 < len(headings) else len(lines)
            return lines[:start] + lines[end:]
    return lines


def _markdown_headings(lines: List[str]) -> List[tuple]:
    """(index, level, text) for every ATX heading outside fenced code blocks."""
    headings = []
    fence = None
    for i, line in enumerate(lines):
        m = _FENCE_RE.match(line)
        if m:
            if fence is None:
                fence = m.group(1)
            elif m.group(1) == fence:
                fence = None
            continue
        if fence is None:
            h = _HEADING_RE.match(line)
            if h:
                headings.append((i, len(h.group(1)), h.group(2).strip()))
    return headings


def _search_result(term: str, ranked: List[Dict[str, Any]], top: int) -> Dict[str, Any]:
    """help://search's answer: the first `top` ranked hits (0 = all), the rest recorded as a cut."""
    hits = ranked[:top] if top else ranked
    result = {
        'type': 'help_search',
        'query': {'match': term},
        'count': len(hits),
        'hits': hits,
        'next': (
            [h['command'] for h in hits[:3]] if hits
            else ['reveal help://quick', 'reveal help://adapters']
        ),
    }
    # BACK-1543: 'help://search/file' listed 20 of 47 hits as all of them.
    note_truncation(result, 'hits', len(hits), len(ranked), 'limit',
                    hint='raise --limit N (0 = all), or add a search word to narrow it')
    return result


@register_adapter('help')
@register_renderer(HelpRenderer)
class HelpAdapter(ResourceAdapter):
    """Adapter for exploring reveal's help system via help:// URIs.

    Examples:
        help://                    # List all help topics
        help://ast                 # Get ast:// adapter help
        help://ast/workflows       # Just the workflows section
        help://ast/try-now         # Just the try-now examples

        help://ast/anti-patterns   # Just the anti-patterns
        help://env                 # Get env:// adapter help
        help://markdown            # Markdown features guide
        help://tricks              # Cool tricks and hidden features
        help://adapters            # List all adapters with help
        help://quick               # Quick-reference cheat sheet (top 10 commands)
        help://agent               # Agent usage guide (AGENT_HELP.md)

    Agent Introspection (v0.46.0+):
        help://schemas/ssl         # Machine-readable schema for ssl:// adapter
        help://schemas/ast         # Machine-readable schema for ast:// adapter
        help://examples/security   # Query recipes for security analysis
        help://examples/codebase   # Query recipes for codebase exploration
    """
    HELP_CLUSTER = 'Self-Describing'

    STABILITY = Stability.STABLE
    ELEMENT_NAMESPACE_ADAPTER = True
    LEGACY_INIT = False
    CANONICAL_EMPTY_RESOURCE = ''
    # The query binds in the constructor (factory.uses_bound_query_call): an unknown key is refused; a positional
    # topic (help:// quick) answers with its note until the cut (invocation.element_retirement, BACK-2764).
    PARAM_SPECS = HELP_PARAM_SPECS
    BOUND_QUERY_CALL = True
    # The global --all lifts the search's hit cap, as --limit 0 does (COMMAND_MODEL "Caps"); every other page has no cap.
    CLI_QUERY_FLAGS = {'all': 'limit=0'}
    RESULT_TYPE = 'help'  # the index; a topic answers its own type (help_quick, static_guide, help_search...)
    RESULT_TYPE_VARIANTS = {RESULT_TYPE: tuple(name for name, _ in _TOPIC_TYPES)}
    DEFAULT_FAIL_ON = 'none'
    FINDINGS_POLICIES = ('none',)

    @classmethod
    def uri_execution_facts(cls, resource):
        """Every topic shares D6: a refused control or a topic that does not exist is an invalid request (exit 2)."""
        return cls.execution_facts

    @classmethod
    def result_type_at(cls, params, resource):
        """The answer the topic selects, as far as its controls' applicability reads it: the search's hits (help://search,
        its older help://search/TERM, or no topic with a --match: ``reveal help --match TEXT``), the rules or adapters
        catalog, which read where, or a page (the index's type stands for every other topic, which reads no control)."""
        topic = str(resource or '').partition('?')[0]
        if topic == 'search' or topic.startswith('search/') or (not topic and (params or {}).get('match')):
            return 'help_search'
        return _CATALOG_ANSWERS.get(topic.rstrip('/'), cls.RESULT_TYPE)

    @staticmethod
    def execution_facts(result):
        """D6: a page that names nothing that exists (a section, an adapter, a task, an output type) is an invalid request,
        exit 2; a page that exists but could not be built (a plugin's get_help raised, a guide failed to load) is a failed
        answer, exit 3."""
        error = result.get('error') if isinstance(result, dict) else None
        cause = FailureCause.INVALID_REQUEST if error in _NAMES_NOTHING else FailureCause.ANALYSIS
        return result_execution_facts(result, completeness=AnalysisCompleteness.COMPLETE, failure_cause=cause)

    @staticmethod
    def public_diagnostic(result):
        """The sentence a page that names nothing teaches ("Unknown section 'bogus'. Sections of ast: ..."), authored
        here: the Python API raises with it and MCP shows it, as the CLI prints it (D21; BACK-2787, BACK-2798)."""
        error = result.get('error') if isinstance(result, dict) else None
        if error not in _NAMES_NOTHING:
            return None
        message = result.get('message')
        return message if isinstance(message, str) and message.strip() else error
    RESOURCE_SPEC = ResourceSpec(name='topic', cli_default='', uri_default='', walks=False, filesystem=False)

    # Valid section names for help://adapter/section queries
    VALID_SECTIONS = {'workflows', 'try-now', 'anti-patterns'}

    # Static help files (markdown documentation in reveal/docs/)
    STATIC_HELP = {
        # Top-level docs (reveal/docs/)
        'intro': 'QUICK_START.md',
        'quick-start': 'QUICK_START.md',  # legacy alias for 'intro' — kept resolvable, not shown in index
        'agent': 'AGENT_HELP.md',
        'anti-patterns': 'AGENT_HELP.md',  # Merged into AGENT_HELP.md
        'benchmarks': 'BENCHMARKS.md',
        'output-diagnostics': 'OUTPUT_DIAGNOSTICS_GUIDE.md',
        # Adapter guides (reveal/docs/adapters/)
        'architecture': 'adapters/ARCHITECTURE_ADAPTER_GUIDE.md',
        'ast': 'adapters/AST_ADAPTER_GUIDE.md',
        'autossl': 'adapters/AUTOSSL_ADAPTER_GUIDE.md',
        'calls': 'adapters/CALLS_ADAPTER_GUIDE.md',
        'claude': 'adapters/CLAUDE_ADAPTER_GUIDE.md',
        'classify': 'adapters/CLASSIFY_ADAPTER_GUIDE.md',
            'codex': 'adapters/CODEX_ADAPTER_GUIDE.md',
        'contracts': 'adapters/CONTRACTS_ADAPTER_GUIDE.md',
        'cpanel': 'adapters/CPANEL_ADAPTER_GUIDE.md',
        'deps': 'adapters/DEPS_ADAPTER_GUIDE.md',
        'depends': 'adapters/DEPENDS_ADAPTER_GUIDE.md',
        'diff': 'adapters/DIFF_ADAPTER_GUIDE.md',
        'domain': 'adapters/DOMAIN_ADAPTER_GUIDE.md',
        'env': 'adapters/ENV_ADAPTER_GUIDE.md',
        'git': 'adapters/GIT_ADAPTER_GUIDE.md',
        'html': 'adapters/HTML_GUIDE.md',
        'imports': 'adapters/IMPORTS_ADAPTER_GUIDE.md',
        'json': 'adapters/JSON_ADAPTER_GUIDE.md',
        'letsencrypt': 'adapters/LETSENCRYPT_ADAPTER_GUIDE.md',
        'markdown': 'adapters/MARKDOWN_GUIDE.md',
        'mysql': 'adapters/MYSQL_ADAPTER_GUIDE.md',
        'nginx': 'adapters/NGINX_GUIDE.md',
        'overview': 'adapters/OVERVIEW_ADAPTER_GUIDE.md',
        'patches': 'adapters/PATCHES_ADAPTER_GUIDE.md',
        'reveal-guide': 'adapters/REVEAL_ADAPTER_GUIDE.md',
        'sqlite': 'adapters/SQLITE_ADAPTER_GUIDE.md',
        'ssl': 'adapters/SSL_ADAPTER_GUIDE.md',
        'stats': 'adapters/STATS_ADAPTER_GUIDE.md',
        'metrics': 'adapters/METRICS_ADAPTER_GUIDE.md',
        'surface': 'adapters/SURFACE_ADAPTER_GUIDE.md',
        'trace': 'adapters/TRACE_ADAPTER_GUIDE.md',
        'xlsx': 'adapters/XLSX_ADAPTER_GUIDE.md',
        # User guides (reveal/docs/guides/)
        'ci': 'guides/CI_RECIPES.md',
        'codebase-review': 'guides/RECIPES.md',  # CODEBASE_REVIEW.md archived; content merged into RECIPES.md
        'config': 'guides/CONFIGURATION_GUIDE.md',
        'configuration': 'guides/CONFIGURATION_GUIDE.md',
        'duplicate-detection': 'guides/DUPLICATE_DETECTION_GUIDE.md',
        'duplicates': 'guides/DUPLICATE_DETECTION_GUIDE.md',
        'elements': 'guides/ELEMENT_DISCOVERY_GUIDE.md',
        'fields': 'guides/FIELD_SELECTION_GUIDE.md',
        'install': 'guides/INSTALL_GUIDE.md',
        'mcp': 'guides/MCP_SETUP.md',
        'mcp-setup': 'guides/MCP_SETUP.md',
        'nav': 'guides/NAV_GUIDE.md',
        'navigation': 'guides/NAV_GUIDE.md',
        'query': 'guides/QUERY_SYNTAX_GUIDE.md',
        'query-params': 'guides/QUERY_PARAMETER_REFERENCE.md',
        'recipes': 'guides/RECIPES.md',  # alias only — see 'tricks' below for canonical
        'schema': 'guides/SCHEMA_VALIDATION_HELP.md',
        # canonical; the per-subcommand aliases (help://check, help://pack, ...) are
        # COMMANDS' help_guide -- see static_help_map() (BACK-1055).
        'subcommands': 'guides/SUBCOMMANDS_GUIDE.md',
        # Note: 'schemas' is intentionally NOT in STATIC_HELP — the dynamic handler
        # at render_element intercepts help://schemas to list adapter schemas (machine-readable).
        # Use help://schema (singular) to reach SCHEMA_VALIDATION_HELP.md.
        # 'tricks' (not 'recipes', despite the file being titled/named "Reveal
        # Recipes") is the canonical topic — kept deliberately per
        # BACK-479 review: 'tricks' is the established public name, referenced
        # 20+ times across docs/adapter examples/tests (including exact-string
        # test assertions in test_rendering_help.py, test_adapter_integration.py);
        # 'recipes' appears almost nowhere. Flipping would touch ~20 files for
        # no discoverability gain. See RECIPES.md's own help_topic: tricks.
        'tricks': 'guides/RECIPES.md',   # Merged into RECIPES.md (task-based workflows)
        'ux': 'guides/UX_GUIDE.md',
        'what-is': 'guides/WHAT_IS_REVEAL_GOOD_FOR.md',
        'why': 'WHY_REVEAL.md',
        # Development docs (reveal/docs/development/)
        'adapter-authoring': 'development/ADAPTER_AUTHORING_GUIDE.md',
        'adapter-consistency': 'development/ADAPTER_CONSISTENCY.md',
        'analyzer-patterns': 'development/ANALYZER_PATTERNS.md',
        'cli-integration': 'development/CLI_INTEGRATION_GUIDE.md',
        'contract-versions': 'development/CONTRACT_VERSIONS.md',
        'elixir': 'development/ELIXIR_ANALYZER_GUIDE.md',
        'help': 'development/HELP_SYSTEM_GUIDE.md',
        'output': 'development/OUTPUT_CONTRACT.md',
        'rule-authoring': 'development/RULE_AUTHORING_GUIDE.md',
        'scaffolding': 'development/SCAFFOLDING_GUIDE.md',
    }

    @classmethod
    def static_help_map(cls) -> Dict[str, str]:
        """Every explicitly registered topic -> reveal/docs file: STATIC_HELP plus the
        guide each subcommand declares in COMMANDS (BACK-1055). Keys are disjoint."""
        from ..cli.invocation import subcommand_help_guides
        return {**cls.STATIC_HELP, **subcommand_help_guides()}

    @staticmethod
    def get_help() -> Dict[str, Any]:
        """Get help about the help system (meta!)."""
        return {
            'name': 'help',
            'description': (
                "Explore reveal's help - "
                'discover adapters, read guides'
            ),
            'syntax': 'help://[topic]',
            'examples': [
                {
                    'uri': 'help://',
                    'description': 'List all available help topics'
                },
                {
                    'uri': 'help://ast',
                    'description': 'Learn about ast:// adapter (query code as database)'
                },
                {
                    'uri': 'help://env',
                    'description': 'Learn about env:// adapter (environment variables)'
                },
                {
                    'uri': 'help://adapters',
                    'description': 'List all URI adapters with descriptions'
                },
                {
                    'uri': 'help://agent',
                    'description': 'Agent reference: orientation first; help://agent/full is the whole reference (~50K tokens)'
                },
                {
                    'uri': 'help://tricks',
                    'description': 'Cool tricks and hidden features guide'
                },
                {
                    'uri': "help://search --match <term>",
                    'description': 'Full-text search over guides/adapters/examples by your own phrasing'
                }
            ],
            'notes': [
                'Each adapter exposes its own help via get_help() method',
                'Static guides load from markdown files in reveal/docs/',
                (
                    'New adapters automatically appear in help:// '
                    'when they implement get_help()'
                ),
                (
                    "An adapter whose get_help() or get_schema() raises (e.g. a broken plugin) "
                    "is left out of the part of the page that needed it, and meta.warnings "
                    "names it and the error (type adapter_help_failed; field is the part: "
                    "see_also, available_adapters)"
                ),
                (
                    'For agents: --agent-help is the orientation (first sections); '
                    'help://agent/full is the whole reference (~50K tokens, task-pattern recipes)'
                )
            ],
            'see_also': [
                'reveal --agent-help - Agent orientation; help://agent/full for the whole reference (~50K tokens)',
                'reveal --help - Raw flag and subcommand listing',
                'reveal help://languages - Supported file types'
            ]
        }

    @staticmethod
    def get_schema() -> Dict[str, Any]:
        """Machine-readable schema for help:// itself (BACK-1643).

        help:// is listed in help://schemas/index and --discover like every
        other public adapter, so help://schemas/help answers too. Description,
        syntax and notes come from get_help() so the two cannot drift.
        """
        help_data = HelpAdapter.get_help()

        def _type(name: str, description: str) -> Dict[str, Any]:
            return {'type': name, 'description': description}

        return {
            'adapter': 'help',
            'description': help_data['description'],
            'uri_syntax': help_data['syntax'],
            'query_params': param_schema(HELP_PARAM_SPECS),
            'elements': {},
            'cli_flags': [],
            'supports_batch': False,
            'supports_advanced': False,
            'output_types': [_type('help', 'help:// with no topic: index of adapters, guides and topics'),
                             *(_type(name, description) for name, description in _TOPIC_TYPES),
                             _type('help_search', 'Matching guides, adapters and recipes (reveal help://search '
                                                  '--match TEXT)')],
            'example_queries': [
                {'uri': 'help://', 'description': 'List all help topics', 'output_type': 'help'},
                {'uri': 'help://quick', 'description': 'Find the adapter or flag for a task',
                 'output_type': 'help_quick'},
                {'uri': 'help://ast', 'description': 'Read the ast:// guide', 'output_type': 'static_guide'},
                {'uri': 'help://ast/workflows', 'description': 'One section of a guide',
                 'output_type': 'help_section'},
                {'uri': 'help://search --match callers', 'description': 'Search the help corpus',
                 'output_type': 'help_search'},
                {'uri': 'help://schemas/ast', 'description': "An adapter's machine-readable schema",
                 'output_type': 'adapter_schema'},
                {'uri': 'help://examples/security', 'description': 'Recipes for one task',
                 'output_type': 'query_recipes'},
            ],
            'notes': list(help_data['notes']),
        }

    def __init__(self, resource: str = '', query: Optional[str] = None, *, params: Any = None, **kwargs: Any):
        """Initialize help adapter.

        Args:
            resource: Specific help topic to display ('' = list all)
            query: The topic's own query (help://search?match=TERM), split off by canonical construction.
            params: Already-bound or typed controls (``api.query('help://search', match=TERM)``), in place of *query*.
        The search reads its term and cap from the bound controls (D21, BACK-2773), never from the query text again.
        """
        from ..utils.query_binding import bound_constructor_params
        self.query_params = bound_constructor_params(HELP_PARAM_SPECS, query, params)
        self.topic = resource or None
        if (resource or '').startswith('search/'):
            # The term in the path is the search's older address (ruling S7): its note is said as the request binds,
            # before any answer, so at the cut it is the invalid request it then is (exit 2), never a failed answer.
            from ..cli.invocation import retirement_note
            retirement_note(SEARCH_PATH_RETIREMENT)
        # Merge auto-discovered guides with manual STATIC_HELP entries
        # STATIC_HELP takes precedence (allows aliases and special mappings)
        self.help_topics = self._discover_and_merge_guides()

    def _discover_and_merge_guides(self) -> Dict[str, GuideEntry]:
        """Auto-discover guide files, parse frontmatter, merge with STATIC_HELP.

        Discovery walks reveal/docs/ for *_GUIDE.md and *GUIDE.md files and
        derives a topic name from each filename. STATIC_HELP entries add extra
        topic names (aliases) for the same files and register non-*GUIDE.md
        docs (QUICK_START.md, AGENT_HELP.md, etc.) that auto-discovery misses.

        Metadata (description, category, token_estimate) is read from each
        file's frontmatter — never from a parallel Python dict. Aliases inherit
        their target file's metadata so adding `mcp-setup` and `mcp` for the
        same file does not double-list in the index.

        Returns:
            Dict mapping topic name → GuideEntry.
        """
        docs_dir = Path(__file__).parent.parent / 'docs'

        # Phase 1: parse frontmatter for every markdown file under docs/ once.
        # Aliases will look up metadata by relative file path.
        metadata_by_file: Dict[str, Dict[str, str]] = {}
        if docs_dir.exists():
            # boundary-ok: walker -- reveal's bundled docs
            for md in docs_dir.rglob('*.md'):
                rel = md.relative_to(docs_dir).as_posix()
                metadata_by_file[rel] = {**_read_help_frontmatter(md),
                                         'token_estimate': _guide_token_estimate(md)}

        def _build(topic: str, file: str) -> GuideEntry:
            fm = metadata_by_file.get(file, {})
            # If frontmatter declares a canonical topic, only that topic is
            # categorized (and therefore listed in the index). Other topics
            # for the same file stay reachable but uncategorized.
            canonical = fm.get('help_topic', '')
            category = fm.get('help_category', '')
            if canonical and topic != canonical:
                category = ''
            return GuideEntry(
                topic=topic,
                file=file,
                description=fm.get('help_description', ''),
                category=category,
                token_estimate=fm.get('token_estimate', ''),
            )

        # Phase 2: auto-discover canonical topics from *_GUIDE.md / *GUIDE.md.
        discovered: Dict[str, GuideEntry] = {}
        if docs_dir.exists():
            # AST_ADAPTER_GUIDE.md -> 'ast-adapter'; QUERY_SYNTAX_GUIDE.md -> 'query-syntax'
            # boundary-ok: walker -- reveal's bundled docs
            for guide in docs_dir.rglob('*_GUIDE.md'):
                topic = guide.stem.lower().replace('_guide', '').replace('_', '-')
                rel = guide.relative_to(docs_dir).as_posix()
                discovered[topic] = _build(topic, rel)

            # Catch any *GUIDE.md without the underscore separator (e.g. HTMLGUIDE.md).
            seen_files = {e.file for e in discovered.values()}
            # boundary-ok: walker -- reveal's bundled docs
            for guide in docs_dir.rglob('*GUIDE.md'):
                rel = guide.relative_to(docs_dir).as_posix()
                if rel in seen_files:
                    continue
                topic = guide.stem.lower().replace('guide', '').replace('_', '-').strip('-')
                if topic:
                    discovered[topic] = _build(topic, rel)

        # Phase 3: merge STATIC_HELP (plus each subcommand's help_guide from
        # COMMANDS, see static_help_map). These take precedence — they provide
        # friendly topic names (e.g. 'ast' overrides discovered 'ast-adapter'),
        # explicit aliases ('config' → CONFIGURATION_GUIDE.md), and register
        # non-*GUIDE.md docs (QUICK_START.md, AGENT_HELP.md, etc.).
        merged = dict(discovered)
        for topic, file in self.static_help_map().items():
            merged[topic] = _build(topic, file)

        # Phase 4 (BACK-931): mark every topic but one canonical per file as an
        # alias. Prefer the topic with a non-empty category — that's already
        # the frontmatter-declared `help_topic` winner (e.g. 'tricks' over
        # 'recipes', 'subcommands' over 'dev'/'health'/'pack'/'review').
        # Files with no help_topic frontmatter at all (most auto-discovered
        # *_GUIDE.md doubles, e.g. 'ast' vs 'ast-adapter') leave every topic
        # uncategorized, so fall back to the shortest name — the same
        # friendly-name convention Phase 3's comment already describes.
        topics_by_file: Dict[str, List[str]] = {}
        for topic, entry in merged.items():
            topics_by_file.setdefault(entry.file, []).append(topic)
        for file, topics in topics_by_file.items():
            if len(topics) <= 1:
                continue
            categorized = [t for t in topics if merged[t].category]
            canonical = categorized[0] if len(categorized) == 1 else min(topics, key=lambda t: (len(t), t))
            for t in topics:
                if t != canonical:
                    merged[t] = replace(merged[t], is_alias=True)

        return merged

    def _indexed_static_guides(self) -> List[Dict[str, str]]:
        """The static_guides list as shown on the help:// index: one entry per
        guide FILE, not per topic (BACK-999).

        self.help_topics has ~110 entries because every alias (mcp-setup,
        quick-start, ...) and every adapter guide (already listed separately
        under 'adapters') gets its own topic key. The text renderer has always
        deduped this down to ~33 index-worthy entries by file path, keeping
        the shortest topic name per file and dropping category='' (adapter
        guide) entries — but that dedup lived only in the renderer, so the
        JSON 'static_guides' field shipped all ~110 undeduped entries, nearly
        doubling help:// --format=json for no informational gain (measured:
        19.2KB of the 33KB total, ~2x the ~10.7KB a deduped list costs).
        Moving the dedup here means text and JSON agree on what the index is.
        """
        best_by_file: Dict[str, GuideEntry] = {}
        for entry in self.help_topics.values():
            if not entry.category:
                continue
            existing = best_by_file.get(entry.file)
            if existing is None or len(entry.topic) < len(existing.topic):
                best_by_file[entry.file] = entry
        return [
            e.to_dict() for e in
            sorted(best_by_file.values(), key=lambda e: e.topic) if _listable(e.topic)
        ]

    def get_structure(self) -> Dict[str, Any]:
        """The list of available topics, or the topic the resource names (help://quick), as the CLI answers it.

        The CLI router reads the resource as the topic (``ELEMENT_NAMESPACE_ADAPTER``); a structure call answers it the
        same way, so ``api.query('help://quick')`` is the quick reference, not the index, and a topic that does not
        exist is the invalid request the CLI exits 2 on (BACK-2764, the env precedent of BACK-2626)."""
        if self.topic:
            return self._topic_answer()
        if self.query_params.get('match'):  # reveal help --match TEXT: the search, as help://search --match TEXT
            return self._topic_answer('search')
        return ResultBuilder.create(
            result_type='help',
            source='help://',
            source_type='runtime',
            contract_version=CONTRACT_VERSION,
            data={
                'available_topics': self._list_topics(),
                'adapters': self._list_adapters(),
                # Registered but not advertised (reveal://): reachable by name,
                # named here so the count above is not read as the whole registry.
                'internal_adapters': [s for s in list_public_schemes(include_internal=True)
                                      if is_internal_scheme(s) and s not in _SCAFFOLD_SCHEMES],
                # Each entry: {topic, file, description, category, token_estimate}.
                # The renderer reads category/description/token_estimate from here;
                # there is no parallel dict in the renderer module. Deduped to
                # one entry per file (see _indexed_static_guides) — the full
                # alias-inclusive map is self.help_topics, used for per-topic
                # lookups, not for this listing.
                'static_guides': self._indexed_static_guides(),
            }
        )

    def _topic_answer(self, topic: Optional[str] = None) -> Dict[str, Any]:
        """The topic this adapter was built for, in the answer envelope every declared noun's answer carries (ruling S5-A):
        the topic's own type (an adapter's help data, which has none, is ``adapter_help``), its address as the source."""
        topic = topic or str(self.topic)
        result = self.get_element(topic)
        if result is None:  # a miss names the closest topics and the way back (the router's element-miss answer)
            raise ElementNotFoundError(topic)
        return self._in_envelope(result, topic)

    @staticmethod
    def _in_envelope(result: Dict[str, Any], topic: str) -> Dict[str, Any]:
        result.setdefault('type', 'adapter_help')
        result.setdefault('source', f'help://{topic}')
        result.setdefault('source_type', 'runtime')
        meta = result.setdefault('meta', {})
        meta.setdefault('warnings', [])
        meta.setdefault('errors', [])
        return result

    def get_element(self, element_name: str, **kwargs) -> Optional[Dict[str, Any]]:
        """Get help for a specific topic.

        Args:
            element_name: Topic name (adapter scheme, 'adapters', 'agent', etc.)
                   Can also be 'adapter/section' for section extraction
                   Or 'schemas/adapter' for machine-readable schemas
                   Or 'examples/task' for canonical query recipes

        Returns:
            Help content dict or None if not found
        """
        result = self._get_element_impl(element_name, **kwargs)
        # Every tier hand-rolls its own dict below; get_structure() is the only
        # one that stamps contract_version on its own (BACK-696). Stamp it here,
        # once, rather than touching every builder above.
        if isinstance(result, dict):
            result.setdefault('contract_version', '1.1')
        return result

    def _get_element_impl(self, element_name: str, **kwargs) -> Optional[Dict[str, Any]]:
        """Route one help:// topic to its handler (BACK-1373).

        Order: fixed pages, then prefix routes, then 'guide-or-adapter/section',
        then a bare guide/adapter/file-analyzer name. A fixed page wins over a
        same-named static guide ('anti-patterns' is both).
        """
        topic = element_name
        route = self._fixed_topic_routes().get(topic)
        if route is not None:
            return route()
        for prefix, handler in self._prefix_topic_routes():
            if topic.startswith(prefix):
                return handler(topic[len(prefix):])
        if '/' in topic:
            return self._get_section_topic(topic, kwargs.get('section'))
        return self._get_named_topic(topic, kwargs.get('section'))

    def _fixed_topic_routes(self) -> Dict[str, Callable[[], Optional[Dict[str, Any]]]]:
        """help:// topics with a page of their own, by exact name.

        The bare names here are also the discovery topics suggest_topics()
        offers for a mistyped topic. 'adapters' is deliberately not here: it is
        checked after the static guides (see _get_named_topic).
        """
        return {
            'schemas': self._get_schema_index,
            'schemas/': self._get_schema_index,
            # BACK-840: the aggregate view agents kept asking for already
            # exists as `reveal --discover` (flag-only, invisible from the
            # URI tier); route it here instead of building a second one.
            # 'index' is the ~1K thin rung (scheme/uri_syntax/description
            # only) between the bare menu and the full 'all' payload.
            'schemas/all': partial(self._get_schema_all, thin=False),
            'schemas/index': partial(self._get_schema_all, thin=True),
            'search': self._search_bound,
            # BACK-846: --rules and --languages were flag-only, so MCP clients
            # (whose only introspection channel is reveal_query(uri)) could not
            # reach the catalogs at all.
            'rules': self._get_rules_catalog,
            'rules/': self._get_rules_catalog,
            'languages': self._get_languages_catalog,
            'languages/': self._get_languages_catalog,
            # Bare 'examples' and 'examples/' show the task list.
            'examples': partial(self._get_example_recipes, ''),
            'examples/': partial(self._get_example_recipes, ''),
            'quick': self._get_quick_help,
            'relationships': self._get_adapter_relationships,
            # Bounded section from AGENT_HELP rather than the full doc.
            'anti-patterns': self._get_anti_patterns_section,
            **help_discovery.FIXED_ROUTES,
        }

    def _prefix_topic_routes(self) -> Tuple[Tuple[str, Callable[[str], Optional[Dict[str, Any]]]], ...]:
        """(prefix, handler) pairs; each handler gets the topic after its prefix."""
        return (
            # The full-text search's older address, the term in the path (help://search/<term>, for shells that
            # mangle '?'): a legacy spelling of help://search --match TERM until the cut (ruling S7, BACK-2773).
            ('search/', self._search_in_path),
            ('schemas/', self._get_schema_route),
            ('examples/', self._get_example_recipes),
            *help_discovery.PREFIX_ROUTES,
        )

    def _get_schema_index(self) -> Dict[str, Any]:
        """help://schemas: the adapters that provide a schema."""
        # Only list adapters that actually provide a schema — listing a
        # schema-less adapter (get_schema() returns None) would walk an agent
        # straight into a "no schema available" error from its own menu (N1).
        # A navigational index, not a failure: its own success type with no
        # 'error' key, as BACK-998 did for help://examples (BACK-1059).
        from ..cli.handlers.introspection import retired_schemes
        available, omitted = self._adapters_with_schema()
        # A RETIREMENTS row is listed apart with its replacement, as --adapters and --discover list it (BACK-2811).
        retired = retired_schemes()
        result: Dict[str, Any] = {
            'type': 'adapter_schema_index',
            'available_adapters': [scheme for scheme in available if scheme not in retired],
            'retired_adapters': {scheme: retired[scheme].replacement for scheme in available if scheme in retired},
            'usage': 'reveal help://schemas/<adapter>',
            'examples': [
                'reveal help://schemas/ast',
                'reveal help://schemas/ssl',
                'reveal help://schemas/git',
            ],
            # BACK-847: help://schema (singular) is a different page — the
            # markdown front-matter validation guide — not an alias/typo of
            # this one. Cross-signpost so landing here doesn't silently
            # misinform an agent looking for that guide instead.
            'note': (
                'Looking for markdown front-matter validation instead? '
                'That is help://schema (singular) — this page is adapter '
                'query schemas (plural).'
            ),
            'next': [
                'reveal help://schemas/index',
                'reveal help://schemas/all',
            ],
        }
        note_warning(result, omitted)
        return result

    def _search_bound(self, path_term: str = '') -> Dict[str, Any]:
        """The search, from the bound controls (``--match TEXT``, ``--limit N``; their legacy words ``?search=``,
        ``?top=`` arrive translated): the controls the binder checked are the ones the answer reads (D21, BACK-2773).
        *path_term* is the older address's term (help://search/TERM), one more term of the repeatable match. No term at
        all is the term-less search address, an invalid request as an empty term is (BACK-2736)."""
        terms = match_terms([path_term.strip()] * bool(path_term.strip()) + list(_SEARCH_MATCH.read(self.query_params) or []))
        if not terms:
            raise empty_term_error('search', '--match TEXT')
        return self._search_help(' '.join(terms), top=_SEARCH_LIMIT.read(self.query_params))

    def _search_in_path(self, term: str) -> Dict[str, Any]:
        """help://search/<term>: the term in the path, the legacy spelling of --match until the cut (S7; the
        constructor says its note)."""
        return self._search_bound(term)

    def _get_schema_route(self, remainder: str) -> Optional[Dict[str, Any]]:
        """help://schemas/<adapter>[/<output_type>|/full]."""
        # help://schemas/<adapter>/<output_type> drills into one output type;
        # help://schemas/<adapter>/full returns the unsummarized payload.
        if '/' in remainder:
            adapter_name, section = remainder.split('/', 1)
            return self._get_adapter_schema(adapter_name, section=section)
        return self._get_adapter_schema(remainder)

    def _get_section_topic(self, topic: str,
                           heading_filter: Optional[str]) -> Optional[Dict[str, Any]]:
        """help://<guide-or-adapter>/<section>, e.g. help://ast/workflows or help://ast/full."""
        adapter_name, uri_section = topic.split('/', 1)
        _refuse_retired_noun(adapter_name)
        is_guide = adapter_name in self.help_topics
        # Static guides support /full to bypass progressive disclosure
        if is_guide and uri_section == 'full':
            result = self._load_static_help(adapter_name, full=True, section=heading_filter)
            if result and 'error' not in result:
                result['topic'] = f'{adapter_name}/full'
            return result
        # Fall through: if also a URI adapter, let it handle the section.
        # Only route to adapter section handler when the adapter actually exists;
        # returning None here gives a clean "not found" rather than a misleading
        # "Unknown section" error when the base topic doesn't exist at all.
        is_adapter = adapter_name in _ADAPTER_REGISTRY
        if is_adapter and uri_section in self.VALID_SECTIONS:
            result = self._get_adapter_section(adapter_name, uri_section)
            if result and 'error' not in result:
                return result
        # help://git/file-history -> the guide's "File History" section: the
        # footer lists guide sections, and nothing opened one (BACK-1507).
        if is_guide:
            guide = self._load_static_help(adapter_name, full=True,
                                           section=uri_section.replace('-', ' '))
            if guide and 'error' not in guide:
                guide['topic'] = f'{adapter_name}/{uri_section}'
                return guide
        if is_adapter:
            return self._get_adapter_section(adapter_name, uri_section)
        return None

    def _get_named_topic(self, topic: str,
                         heading_filter: Optional[str]) -> Optional[Dict[str, Any]]:
        """help://<name>: a static guide, 'adapters', an adapter, or a file analyzer."""
        _refuse_retired_noun(topic)
        if topic == 'agent' and heading_filter is None:
            return self.agent_screen()  # generated from COMMANDS; help://agent/full is the guide
        # Static guides (auto-discovered + manual) win over a same-named adapter.
        if topic in self.help_topics:
            return self._load_static_help(topic, section=heading_filter)
        if topic == 'adapters':
            return self._get_all_adapter_help()
        if topic in _ADAPTER_REGISTRY:
            return self._get_adapter_help(topic)
        # A known file-based analyzer (not a URI adapter): focused inline help
        # rather than failing with "not found". None when it is not one either.
        return self._get_file_analyzer_help(topic)

    def _validate_section_name(
        self, adapter_name: str, section: str
    ) -> Optional[Dict[str, Any]]:
        """Validate section name is valid.

        Returns:
            Error dict if invalid, None if valid
        """
        if section not in self.VALID_SECTIONS:
            # List only what this adapter has: the fixed list sent every adapter
            # but ast to sections that then failed as missing (BACK-1507).
            help_data = self._get_adapter_help(adapter_name) or {}
            keys = {'workflows': 'workflows', 'try-now': 'try_now', 'anti-patterns': 'anti_patterns'}
            present = sorted(s for s, k in keys.items() if help_data.get(k))
            valid = ', '.join(present) if present else 'none'
            message = f"Unknown section '{section}'. Sections of {adapter_name}: {valid}."
            if adapter_name in self.help_topics:
                message += (f" Guide sections open by heading: reveal help://{adapter_name}/<heading-words>"
                            f" (e.g. help://{adapter_name}/quick-start) or --section '<Heading>';"
                            f" they are listed at the end of reveal help://{adapter_name}.")
            return {
                'type': 'help_section',
                'adapter': adapter_name,
                'section': section,
                'error': 'Invalid section',
                'message': message,
                'next': [f'reveal help://{adapter_name}'],
            }
        return None

    def _validate_adapter_exists(
        self, adapter_name: str, section: str
    ) -> Optional[Dict[str, Any]]:
        """Validate adapter exists in registry.

        Returns:
            Error dict if not found, None if exists
        """
        if adapter_name not in _ADAPTER_REGISTRY:
            return {
                'type': 'help_section',
                'adapter': adapter_name,
                'section': section,
                'error': 'Unknown adapter',
                'message': f"No adapter named '{adapter_name}'",
                'next': ['reveal help://adapters'],
            }
        return None

    def _extract_section_content(
        self, adapter_name: str, section: str, help_data: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Extract specific section from adapter help.

        Returns:
            Section content dict or error dict
        """
        # Map section names to help dict keys
        section_key_map = {
            'workflows': 'workflows',
            'try-now': 'try_now',
            'anti-patterns': 'anti_patterns',
        }

        key = section_key_map.get(section)
        content = help_data.get(key) if key else None

        if not content:
            return {
                'type': 'help_section',
                'adapter': adapter_name,
                'section': section,
                'error': 'Section not found',
                'message': (
                    f"Adapter '{adapter_name}' does not have "
                    f"a '{section}' section"
                ),
                'next': [f'reveal help://{adapter_name}'],
            }

        return {
            'type': 'help_section',
            'adapter': adapter_name,
            'section': section,
            'content': content
        }

    def _get_adapter_section(
        self, adapter_name: str, section: str
    ) -> Optional[Dict[str, Any]]:
        """Get a specific section from an adapter's help.

        Args:
            adapter_name: Adapter scheme name (e.g., 'ast')
            section: Section name (e.g., 'workflows', 'try-now')

        Returns:
            Dict with section content or error
        """
        # Validate section name
        error = self._validate_section_name(adapter_name, section)
        if error:
            return error

        # Validate adapter exists
        error = self._validate_adapter_exists(adapter_name, section)
        if error:
            return error

        # Get full adapter help
        help_data = self._get_adapter_help(adapter_name)
        if not help_data or 'error' in help_data:
            return help_data

        # Extract and return section content
        return self._extract_section_content(adapter_name, section, help_data)

    def _list_topics(self) -> List[str]:
        """List all available help topics."""
        topics: List[str] = []

        # Add adapter schemes
        topics.extend(_ADAPTER_REGISTRY.keys())

        # Add meta topics
        topics.append('adapters')

        # Add static guides (auto-discovered + manual)
        topics.extend(self.help_topics.keys())

        # Adapter schemes and STATIC_HELP aliases legitimately overlap by
        # design (e.g. 'ast' names both the adapter and its friendly guide
        # alias) — dedupe the combined list rather than the source dicts.
        return sorted(topic for topic in set(topics) if _listable(topic))


    def suggest_topics(self, query: str, n: int = 3) -> List[str]:
        """Closest known help topics to a mistyped `query`, best first.

        Used by the CLI to route a lost agent back into discovery instead of
        dead-ending on an unknown topic (BACK-692). Matches against the full
        topic universe — adapter schemes, static guides, and discovery routes.
        """
        import difflib

        # Compare against the base topic only (before any '/section').
        base = query.split('/', 1)[0]
        # Discovery pages (quick, schemas, search, ...) are valid topics that
        # are neither adapter schemes nor static guides.
        discovery = {t for t in self._fixed_topic_routes() if '/' not in t}
        universe = set(self._list_topics()) | discovery
        return difflib.get_close_matches(base, sorted(universe), n=n, cutoff=0.6)

    def _search_help(self, query_term: str, top: int = _SEARCH_LIMIT.default) -> Dict[str, Any]:
        """Full-text search over reveal's own help corpus (reveal help://search --match TEXT); *query_term* is nonblank
        (``_search_bound`` refuses a missing term).

        BACK-1023: help://quick's decision_tree only routes a reader who
        already matches its curated phrasing ("find dead code" hits
        calls://, but "find callers" -- same underlying answer -- doesn't
        match any row). This searches topic/description/content across
        static guides, adapter descriptions, and help://examples recipes so
        an agent can query its own intent instead of depending on a human
        having pre-curated every phrasing.
        """
        term = query_term.strip()

        # Word-order/pluralization-tolerant matching: every query word must
        # appear as a substring *somewhere* in the haystack, not as one
        # contiguous phrase -- e.g. "tests coverage" and "test coverage" both
        # match a haystack containing "test coverage" or "coverage of tests".
        # Same convention Beth's explore already uses (see CLAUDE.md), for
        # the same reason: an agent's phrasing rarely matches curated text
        # word-for-word.
        tokens = term.lower().split()

        def _matches(haystack: str) -> bool:
            h = haystack.lower()
            return all(tok in h for tok in tokens)

        # Each hit gets a strength: 2 = query matched the item's own name/id,
        # 1 = matched its short description/metadata, 0 = matched only deep
        # in guide content. Adapters rank above guides at equal strength --
        # "here's the tool" is usually the more actionable answer than
        # "here's a doc that happens to mention it".
        _TYPE_PRIORITY = {'adapter': 0, 'guide': 1, 'recipe': 2}
        hits: List[Dict[str, Any]] = []
        docs_root = Path(__file__).parent.parent / 'docs'

        # Adapters: scheme name + description.
        for adapter in self._list_adapters():
            scheme = adapter['scheme']
            description = adapter.get('description', '')
            strength = 2 if _matches(scheme) else (1 if _matches(f"{scheme} {description}") else None)
            if strength is not None:
                hits.append({
                    'type': 'adapter',
                    'scheme': scheme,
                    'snippet': description or scheme,
                    'command': f'reveal help://{scheme}',
                    '_strength': strength,
                })

        # Static guides: topic/description match first (cheap); fall back to
        # a content grep for a snippet when the terms aren't in the metadata.
        for guide in self._indexed_static_guides():
            topic = guide['topic']
            description = guide.get('description', '')
            snippet: Optional[str] = None
            strength = 0
            if _matches(topic):
                snippet, strength = description or topic, 2
            elif _matches(f"{topic} {description}"):
                snippet, strength = description or topic, 1
            else:
                try:
                    content = (docs_root / guide['file']).read_text(encoding='utf-8')
                except OSError:
                    content = ''
                for line in split_lines(content):
                    if _matches(line):
                        snippet = line.strip()
                        break
            if snippet is not None:
                hits.append({
                    'type': 'guide',
                    'topic': topic,
                    'snippet': snippet[:200],
                    'command': f'reveal help://{topic}',
                    '_strength': strength,
                })

        # help://examples recipes: task name, task description, or any one
        # recipe's goal/description within it.
        for task, recipe_set in _EXAMPLE_RECIPES.items():
            matched_goal = None
            strength = 0
            if _matches(task):
                strength = 2
            elif _matches(f"{task} {recipe_set.get('description', '')}"):
                strength = 1
            else:
                for recipe in recipe_set.get('recipes', []):
                    combined = f"{recipe.get('goal', '')} {recipe.get('description', '')}"
                    if _matches(combined):
                        matched_goal = recipe.get('goal')
                        break
                if matched_goal is None:
                    continue
            hits.append({
                'type': 'recipe',
                'task': task,
                'snippet': matched_goal or recipe_set.get('description', task),
                'command': f'reveal help://examples/{task}',
                '_strength': strength,
            })

        hits.sort(key=lambda h: (-h.pop('_strength'), _TYPE_PRIORITY.get(h['type'], 9)))
        return _search_result(term, hits, top)

    def _get_adapter_description(self, adapter_class: type[Any]) -> str:
        """Get description from adapter's help method.

        Args:
            adapter_class: Adapter class

        Returns:
            Description string; empty if the adapter has none, a "(help
            unavailable: ...)" note if its get_help() raised
        """
        try:
            help_data = adapter_class.get_help()
        except Exception as e:  # boundary-ok: broad-except -- get_help() is adapter code of unknown shape, including user plugins loaded from .reveal/adapters; one broken adapter must not take down the listing, and its entry names the failure
            return f"(help unavailable: {failure_cause(e)})"
        return str(help_data.get('description', '')) if help_data else ''

    def _list_adapters(self) -> List[Dict[str, Any]]:
        """List all registered adapters with basic info."""
        from ..cli.handlers.introspection import retired_schemes
        retired = retired_schemes()
        adapters = []
        for scheme in list_public_schemes():
            if not _listable(scheme):
                continue
            adapter_class = _ADAPTER_REGISTRY[scheme]
            has_help = (
                hasattr(adapter_class, 'get_help') and
                callable(getattr(adapter_class, 'get_help'))
            )

            info = {
                'scheme': scheme,
                'class': adapter_class.__name__,
                'has_help': has_help
            }

            # Add description if available
            if has_help:
                info['description'] = self._get_adapter_description(adapter_class)
            if scheme in retired:
                info['retired'] = True
                info['replaced_by'] = retired[scheme].replacement

            adapters.append(info)

        return sorted(adapters, key=lambda x: x['scheme'])

    def _get_file_analyzer_help(self, topic: str) -> Optional[Dict[str, Any]]:
        """Return inline help for file-based analyzers (not URI adapters).

        These are not in _ADAPTER_REGISTRY but users sometimes try `reveal help://nginx`
        thinking it's a URI scheme. Return focused usage help rather than "not found".
        """
        FILE_ANALYZERS: Dict[str, Dict[str, Any]] = {
            'nginx': {
                'name': 'nginx',
                'type': 'file_analyzer',
                'description': 'nginx is a file-based analyzer — pass a config file path directly',
                'note': (
                    'nginx is a file-based analyzer — pass config file paths directly. '
                    'The nginx:// URI scheme looks up the vhost for a domain (nginx://example.com); '
                    'it does not take a file path or query parameters.'
                ),
                'examples': [
                    {'uri': 'reveal /etc/nginx/nginx.conf', 'description': 'See all server blocks'},
                    {'uri': 'reveal check /etc/nginx/nginx.conf', 'description': 'Run N001-N007 rules'},
                    {'uri': 'reveal check /etc/nginx/conf.d/example.com.conf', 'description': 'Check a single vhost'},
                ],
                'cli_flags': [
                    'reveal check <path>           # Run nginx quality rules',
                    '--diagnose                   # Audit nginx error log for ACME/SSL failures',
                    '--check-acl                  # Verify nginx ACL configuration',
                    '--validate-nginx-acme        # Validate ACME challenge paths',
                    '--check-conflicts            # Detect conflicting server_name directives',
                    '--log-path PATH              # Override error log path for --diagnose',
                    '--dns-verified               # Skip DNS check (use when DNS is verified)',
                    '--extract domains|certs|...  # Extract specific elements (domains, certs, paths)',
                ],
                'see_also': [
                    'reveal help://ssl - SSL certificate inspection',
                    'reveal help://cpanel - cPanel user environment adapter',
                ],
            },
        }
        return FILE_ANALYZERS.get(topic)

    def _get_adapter_help(self, scheme: str) -> Optional[Dict[str, Any]]:
        """Get help for a specific adapter.

        Args:
            scheme: Adapter scheme name

        Returns:
            Help dict or None if adapter has no help
        """
        adapter_class: Optional[type[Any]] = _ADAPTER_REGISTRY.get(scheme)
        if not adapter_class:
            return None

        if not hasattr(adapter_class, 'get_help'):
            return {
                'scheme': scheme,
                'error': 'No help available',
                'message': (
                    f'{adapter_class.__name__} does not provide '
                    f'help documentation'
                ),
                'next': ['reveal help://adapters'],
            }

        try:
            help_data = adapter_class.get_help()
            if help_data:
                help_data['scheme'] = scheme  # Ensure scheme is included
                self._add_related_next(help_data, scheme)
            return help_data  # type: ignore[no-any-return]
        except Exception as e:  # boundary-ok: broad-except -- get_help() is adapter code of unknown shape, including user plugins loaded from .reveal/adapters; the failure is returned as the result's error
            return {
                'scheme': scheme,
                'error': 'Help generation failed',
                'message': str(e),
                'next': ['reveal help://adapters'],
            }

    def _related_adapters(self, scheme: str) -> List[str]:
        """Derive related-adapter pointers for `scheme` from `_get_adapter_relationships()`.

        BACK-926: replaces the old hand-maintained `related` dict in
        `_render_help_breadcrumbs`, which drifted from this data (the only
        mechanism with a registry-completeness test) and reached 1 of 25
        adapters in practice. Treats each curated pair as undirected so both
        adapters in a pair point at each other.
        """
        from ..cli.handlers.introspection import retired_schemes
        retired = set(retired_schemes())
        neighbors: Dict[str, List[str]] = {}
        for cluster in self._get_adapter_relationships()['clusters']:
            for a, b, _rationale in cluster['pairs']:
                for x, y in ((a, b), (b, a)):
                    bucket = neighbors.setdefault(x, [])
                    if y not in bucket and y not in retired:  # BACK-2213: never lead a reader to a retired page
                        bucket.append(y)
        return [f'reveal help://{s}' for s in neighbors.get(scheme, [])[:2]]

    def _add_related_next(self, data: Dict[str, Any], scheme: str) -> None:
        """Append `_related_adapters(scheme)` pointers onto `data['next']` in place."""
        related = self._related_adapters(scheme)
        if not related:
            return
        existing = data.setdefault('next', [])
        for pointer in related:
            if pointer not in existing:
                existing.append(pointer)

    def _add_related_see_also(self, data: Dict[str, Any], topic: str) -> None:
        """BACK-936: surface the adapter's `get_help()['see_also']` on a guide.

        `help://<scheme>` resolves to the static guide (this branch) before
        the adapter-scheme branch ever runs, so for the 23 of 24 schemes with
        a same-named guide, `get_help()`'s `see_also` was otherwise dead data
        with no reachable route at all. No-op for meta guides (tricks,
        schema, ...) that aren't adapter scheme names.
        """
        adapter_class = _ADAPTER_REGISTRY.get(topic)
        if not adapter_class or not hasattr(adapter_class, 'get_help'):
            return
        try:
            adapter_help = adapter_class.get_help()
        except Exception as e:  # boundary-ok: broad-except -- get_help() is adapter code of unknown shape, including user plugins; the guide still renders and its meta.warnings names what is missing from it
            logger.warning("help://%s: see_also not shown, %s.get_help() failed: %s",
                           topic, adapter_class.__name__, e)
            note_warning(data, _adapter_help_failed('see_also', 'get_help()', [(topic, e)]))
            return
        see_also = adapter_help.get('see_also') if adapter_help else None
        if see_also:
            data['see_also'] = see_also

    # BACK-1156: cluster membership used to live here as standalone dicts (cluster lists in
    # _get_adapter_relationships) that could silently drift from the adapter registry. It reads
    # each adapter class's own HELP_CLUSTER (adapters/base.py). help://quick's commands block
    # reads the command registry (COMMANDS rung/starter, BACK-1055), not an adapter rank.

    @staticmethod
    def _cluster_membership() -> Dict[str, List[str]]:
        """cluster name -> sorted schemes whose HELP_CLUSTER names it."""
        membership: Dict[str, List[str]] = {}
        # Every shipped adapter, reveal:// included: the map shows how they
        # combine, not what --adapters advertises.
        for scheme in list_public_schemes(include_internal=True):
            if scheme in _SCAFFOLD_SCHEMES:
                continue
            adapter_class = _ADAPTER_REGISTRY[scheme]
            clusters = getattr(adapter_class, 'HELP_CLUSTER', None)
            if clusters is None:
                continue
            if isinstance(clusters, str):
                clusters = (clusters,)
            for cluster in clusters:
                membership.setdefault(cluster, []).append(scheme)
        for schemes in membership.values():
            schemes.sort()
        return membership

    # BACK-1156: curated, hand-written "if you want X, use Y" entries for the
    # most common intents. Kept as prose because the value here is the
    # *phrasing* of the intent, not the adapter list — that part can't be
    # mechanically derived. Each row names the noun its example runs
    # (``noun``: a COMMANDS entry or a resource scheme; '' for a path read),
    # so the page's filters and its coverage read the key, never the prose
    # (BACK-1055). Completeness (every adapter reachable from help://quick)
    # is guaranteed separately, by _get_quick_help() appending one gap row for
    # whatever isn't already named here or on the ladder — see BACK-1154's
    # original complaint (15 of 33 adapters absent).
    _CURATED_DECISION_TREE: List[Dict[str, str]] = [
        {'want': 'get oriented in an unfamiliar codebase (compact map: scope, components, imports)',
         'use': 'reveal overview', 'example': "reveal overview src/", 'noun': 'overview'},
        {'want': 'read one function or class by name',
         'use': 'reveal FILE NAME', 'example': "reveal src/app.py load_config", 'noun': ''},
        {'want': 'query functions by complexity, size, type or decorator',
         'use': 'reveal ast', 'example': "reveal ast src/ --where 'complexity>10' --kind function --sort=-complexity --limit 10",
         'noun': 'ast'},
        {'want': 'find the riskiest files (quality and complexity hotspots, with a --fail-on findings gate)',
         'use': 'reveal metrics', 'example': "reveal metrics src/ --view hotspots", 'noun': 'metrics'},
        {'want': 'know who calls a function',
         'use': 'reveal calls', 'example': "reveal calls src/ --callers main", 'noun': 'calls'},
        {'want': 'follow what a function calls, level by level',
         'use': 'reveal calls', 'example': "reveal calls src/ --callees main --depth 2", 'noun': 'calls'},
        {'want': "see a function's inputs, side effects (db/http/file/env) and exits",
         'use': '--view boundary / --view effects', 'example': "reveal src/app.py load_config --view effects",
         'noun': ''},
        {'want': 'map HTTP routes',
         'use': 'reveal surface', 'example': "reveal surface src/ --kind http", 'noun': 'surface'},
        {'want': 'map recognized boundary sites (env vars, network/db imports, file writes and more)',
         'use': 'reveal surface', 'example': "reveal surface src/", 'noun': 'surface'},
        {'want': 'search text or an identifier across many files (with enclosing-function context)',
         'use': '--grep', 'example': "reveal src/ --grep 'API_TIMEOUT'", 'noun': ''},
        {'want': 'check a file or directory for quality issues (lint-style rules)',
         'use': 'reveal check', 'example': "reveal check src/app.py", 'noun': 'check'},
        {'want': 'check import health / circular deps',
         'use': 'reveal imports', 'example': "reveal imports src/", 'noun': 'imports'},
        {'want': 'compare files or git revisions',
         'use': 'reveal diff', 'example': "reveal diff git://HEAD~1/. git://HEAD/.", 'noun': 'diff'},
        {'want': 'pick the files that matter most for a token budget (context for an LLM)',
         'use': 'reveal pack', 'example': "reveal pack src/", 'noun': 'pack'},
        {'want': 'SSL/TLS certificate status',
         'use': 'ssl://', 'example': "reveal ssl://example.com --check", 'noun': 'ssl'},
        {'want': 'full server audit (SSL + ACL + nginx)',
         'use': 'cpanel://', 'example': "reveal cpanel://USER/full-audit", 'noun': 'cpanel'},
        {'want': 'nginx vhost config and health',
         'use': 'nginx://', 'example': "reveal nginx://example.com", 'noun': 'nginx'},
        {'want': 'domain DNS / WHOIS / email health',
         'use': 'domain://', 'example': "reveal domain://example.com", 'noun': 'domain'},
        {'want': 'search git commit history by message, author, or date',
         'use': 'reveal git', 'example': "reveal git . --view history --where 'message~=fix'", 'noun': 'git'},
        {'want': 'search markdown docs or notes by content',
         'use': 'reveal markdown', 'example': 'reveal markdown docs/ --match keyword', 'noun': 'markdown'},
        {'want': 'read one section of a markdown document',
         'use': 'reveal FILE --section HEADING', 'example': 'reveal README.md --section "Install"', 'noun': ''},
        {'want': 'read one key of a JSON file, or its schema',
         'use': 'reveal json', 'example': "reveal json package.json/scripts", 'noun': 'json'},
        {'want': 'inspect a SQLite database (its tables, one table, its health)',
         'use': 'reveal sqlite', 'example': "reveal sqlite app.db", 'noun': 'sqlite'},
        {'want': 'read an Excel workbook (sheets, cells, a text search)',
         'use': 'reveal xlsx', 'example': "reveal xlsx file.xlsx", 'noun': 'xlsx'},
        {'want': 'inspect environment variables',
         'use': 'reveal env', 'example': "reveal env", 'noun': 'env'},
        {'want': 'search prior Claude sessions by topic or project',
         'use': 'claude://', 'example': "reveal claude://sessions/ --match auth-refactor --format json",
         'noun': 'claude'},
        {'want': 'review a session as prompt/answer pairs, not raw messages',
         'use': 'claude://.../exchanges', 'example': "reveal claude://session/my-session/exchanges",
         'noun': 'claude'},
        {'want': "search OpenAI Codex CLI sessions by content (or --where 'session~=TEXT' by title)",
         'use': 'codex://', 'example': "reveal codex://sessions/ --match auth-refactor", 'noun': 'codex'},
        {'want': 'discover live project-specific adapters',
         'use': 'help://adapters', 'example': "reveal help://adapters", 'noun': 'help'},
    ]

    # Rows naming these nouns stay one hop away, behind a family row (BACK-2587: code before other resources).
    _FAMILY_ROWS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
        ('Other resources: hosting operations', OPS_SCHEMES),
        ('Other resources: Claude and Codex sessions', ('claude', 'codex')),
    )

    def _decision_tree_coverage_gaps(self, shown: List[str]) -> List[Dict[str, str]]:
        """One row for adapters not already reachable via the curated entries
        above or the ladder (``shown``, the nouns it prints) — the mechanical
        completeness guarantee BACK-1154 asked for, without repeating an
        adapter that's already visible elsewhere on the same page."""
        mentioned = {entry['noun'] for entry in self._CURATED_DECISION_TREE}
        mentioned.update(shown)
        # 'help' is the page being read — pointing help://quick at itself
        # via help://relationships is circular, not a useful discovery path.
        mentioned.add('help')
        for _want, nouns in self._FAMILY_ROWS:
            mentioned.update(nouns)
        # A retired scheme still answers but is not a tool to point a new reader at.
        from ..cli.handlers.introspection import retired_schemes
        mentioned.update(retired_schemes())

        # One row, not one per cluster: a row naming a cluster's leftovers ("other Self-Describing
        # tooling ... : reveal") read as noise, and reveal's own inspection adapters are not for users.
        missing = sorted(s for schemes in self._cluster_membership().values() for s in schemes
                         if s not in mentioned and not is_internal_scheme(s))
        if not missing:
            return []
        return [{
            'want': f'other tooling not named above: {", ".join(missing)}',
            'use': 'help://relationships',
            'example': 'reveal help://relationships',
            'noun': 'help',
        }]

    def _get_quick_help(self) -> Dict[str, Any]:
        """Return a concise orientation cheat-sheet (help://quick): the ladder, then the task router."""
        from ..cli.help_screen import quick_ladder
        ladder = quick_ladder()
        shown = [row['noun'] for row in ladder['commands'] if row['noun']]
        return {
            'type': 'help_quick',
            'title': 'Reveal — Quick Reference',
            'commands': ladder['commands'],
            'rungs': ladder['rungs'],
            'decision_tree': self._core_decision_tree() + self._decision_tree_coverage_gaps(shown),
            'next_steps': [
                'reveal help://adapters          # full adapter list',
                'reveal help://ast               # AST queries (every tree-sitter language)',
                'reveal help://examples          # browse all task-based query recipes',
                'reveal help://examples/security # security query recipes',
                'reveal help://agent             # AI agent usage guide',
                'reveal help://schemas/index     # thin index of every adapter schema (~1.4K tokens)',
                'reveal help://schemas/all       # full machine-readable schema for every adapter (~3K tokens)',
                'reveal help://rules             # pattern-detection rule catalog',
                'reveal help://languages         # supported languages + analyzer depth',
                'reveal help://output-diagnostics # --format vs meta trust envelope vs --provenance vs --perf',
                "reveal help://search --match <term>   # full-text search when nothing above matches your phrasing",
            ],
        }

    def _core_decision_tree(self) -> List[Dict[str, str]]:
        """Keep family discovery one step away from the core task ladder."""
        behind = {noun for _want, nouns in self._FAMILY_ROWS for noun in nouns}
        rows = [row for row in self._CURATED_DECISION_TREE if row['noun'] not in behind]
        return rows + [{'want': want, 'use': 'help://adapters', 'example': 'reveal help://adapters', 'noun': 'help'}
                       for want, _nouns in self._FAMILY_ROWS]

    def _get_adapter_relationships(self) -> Dict[str, Any]:
        """Return the adapter ecosystem map (help://relationships)."""
        return {
            'type': 'help_relationships',
            'title': 'Reveal Adapter Ecosystem',
            'clusters': [
                {
                    'name': 'Code Analysis',
                    'adapters': self._cluster_membership().get('Code Analysis', []),
                    'pairs': [
                        ('ast', 'calls', 'structure feeds call-graph queries'),
                        ('ast', 'diff', 'compare element complexity across versions'),
                        ('ast', 'metrics', 'same code, different lens: quality metrics'),
                        ('ast', 'imports', 'structure + dependency graph'),
                        ('calls', 'diff', 'impact analysis: who calls what changed'),
                        ('patches', 'ast', 'test churn pressure on specific functions'),
                        ('patches', 'calls', 'highest-churn tests + call-graph identifies blast radius'),
                        ('imports', 'depends', 'forward imports + reverse dependency graph'),
                        ('metrics', 'git', 'quality metrics for a tree, and its commit history from git:// (two queries; metrics has no time axis)'),
                        ('git', 'diff', 'git history drives structural diff views'),
                        ('surface', 'imports', 'external boundaries + what imports reach them'),
                        ('surface', 'metrics', 'attack-surface map + quality score for the same tree'),
                        ('contracts', 'ast', 'architectural seams + full structure for the same classes'),
                        ('contracts', 'calls', 'contracts + who calls into their implementations'),
                        ('metrics', 'ast', '--view hotspots ranks files; ast\'s complexity sort ranks the functions inside them'),
                        ('classify', 'metrics', 'classify is retired: reveal metrics --view provenance gives the same report'),
                        ('stats', 'metrics', 'stats is retired: metrics is the same adapter under its new name'),
                        ('deps', 'imports', 'deps is retired: reveal imports --external, --circular and --unused give its sections from one graph build'),
                        ('architecture', 'overview', 'architecture is retired: overview owns the compact map and Git-ref comparison'),
                        ('overview', 'ast', 'comparison composes AST complexity; ordinary maps use imports and census only'),
                        ('overview', 'imports', 'bounded map facts use the shared import service and counting rules'),
                        ('testability', 'patches', 'testability joins the same patch scan against production boundary fan-out'),
                        ('trace', 'calls', 'trace is retired: its frames come from the reveal calls --callees NAME --depth N callee walk that replaces it'),
                        ('pack', 'imports', '--architecture/--focus ranking is built on the same import/dependency graph'),
                    ],
                },
                {
                    'name': 'Infrastructure',
                    'adapters': self._cluster_membership().get('Infrastructure', []),
                    'pairs': [
                        ('nginx', 'ssl', 'validate certs referenced in nginx configs'),
                        ('nginx', 'domain', 'DNS health for domains in nginx configs'),
                        ('ssl', 'domain', 'cert chain + DNS/WHOIS in one pass'),
                        ('ssl', 'letsencrypt', 'on-disk cert details for Let\'s Encrypt live certs'),
                        ('cpanel', 'ssl', 'per-user cert inventory and health'),
                        ('cpanel', 'autossl', 'AutoSSL run logs for cPanel users'),
                        ('cpanel', 'nginx', 'nginx vhost config for this cPanel user'),
                        ('letsencrypt', 'nginx', 'cross-reference certbot certs with nginx vhosts'),
                    ],
                },
                {
                    'name': 'Data & Config',
                    'adapters': self._cluster_membership().get('Data & Config', []),
                    'pairs': [
                        ('sqlite', 'mysql', 'two databases: a SQLite file\'s schema, a MySQL server\'s health'),
                        ('json', 'sqlite', 'inspect app state: exported JSON or live DB'),
                        ('env', 'json', 'configuration: environment variables vs a JSON config file'),
                        ('xlsx', 'sqlite', 'tabular data inspection across formats'),
                        ('xlsx', 'json', 'structured data: Excel vs JSON'),
                    ],
                },
                {
                    'name': 'Sessions & Docs',
                    'adapters': self._cluster_membership().get('Sessions & Docs', []),
                    'pairs': [
                        ('claude', 'git', 'cross-reference session work with code changes'),
                        ('codex', 'claude', 'OpenAI Codex vs Claude Code session analysis'),
                        ('claude', 'markdown', 'session docs and knowledge base'),
                        ('markdown', 'git', 'doc history and authorship'),
                    ],
                },
                {
                    'name': 'Self-Describing',
                    'adapters': self._cluster_membership().get('Self-Describing', []),
                    'pairs': [
                        ('help', 'reveal', 'help:// documents it; reveal:// introspects it'),
                        ('reveal', 'ast', 'reveal uses ast:// to analyze itself'),
                    ],
                },
            ],
            'power_pairs': [
                {
                    'adapters': ['ast', 'calls'],
                    'description': 'Core code understanding: structure + relationships',
                    'example': "reveal src/auth.py  &&  reveal calls src/ --callers validate_token",
                },
                {
                    'adapters': ['pack', 'ast'],
                    'description': 'PR review: changed context + complex functions',
                    'example': "reveal pack src/ --against main --content  &&  reveal ast src/ --where 'complexity>10'",
                },
                {
                    'adapters': ['nginx', 'ssl'],
                    'description': 'Infrastructure audit: config + cert validation',
                    'example': "reveal nginx://example.com  &&  reveal ssl://example.com --check",
                },
                {
                    'adapters': ['sqlite', 'mysql'],
                    'description': 'Database inspection: a SQLite file\'s schema, a MySQL server\'s health',
                    'example': "reveal sqlite:///dev.db/users  &&  reveal mysql://prod/databases",
                },
                {
                    'adapters': ['claude', 'git'],
                    'description': 'Session archaeology: history + code changes',
                    'example': "reveal claude://sessions/ --match auth  &&  reveal git . --view history --where 'message~=auth'",
                },
            ],
        }

    def _get_anti_patterns_section(self) -> Optional[Dict[str, Any]]:
        """Extract the Common Mistakes section from AGENT_HELP.md.

        Returns a bounded, focused result rather than the full 4K-line guide.
        Use help://agent for the complete guide.
        """
        # A packaged file: failing to read it is a broken install, reported as an error
        # (the router's failed-result path), not as "no such topic".
        help_path = Path(__file__).parent.parent / 'docs' / 'AGENT_HELP.md'
        lines = split_lines(help_path.read_text(encoding='utf-8'))

        # Find the section and extract until the next ## heading
        start = None
        for i, line in enumerate(lines):
            if line.startswith('## Common Mistakes'):
                start = i
                break
        if start is None:
            return None

        section_lines = []
        for line in lines[start:]:
            if section_lines and line.startswith('## '):
                break
            section_lines.append(line)

        return {
            'type': 'static_help',
            'topic': 'anti-patterns',
            'file': 'AGENT_HELP.md',
            'content': '\n'.join(section_lines),
            'note': 'Extracted from AGENT_HELP.md — use help://agent for the complete guide.',
            # BACK-841: short enough never to truncate, so it never got the
            # '/full' footer that longer guides use as their onward pointer —
            # leaving it a measured dead end.
            'next': [
                'reveal help://agent',
                'reveal help://tricks',
                'reveal help://quick',
            ],
        }

    def _get_all_adapter_help(self) -> Dict[str, Any]:
        """Get help for all adapters."""
        from ..cli.handlers.introspection import adapter_group, retired_schemes
        schemes = [s for s in list_public_schemes(include_internal=True) if self._listed(is_internal_scheme(s))]
        retired = retired_schemes()
        all_help: Dict[str, Any] = {
            'type': 'adapter_summary',
            'count': len([scheme for scheme in schemes if scheme not in retired]),
            'adapters': {}
        }

        for scheme in schemes:
            help_data = self._get_adapter_help(scheme)
            if help_data and 'error' not in help_data:
                example = ''
                if help_data.get('examples'):
                    example = help_data.get('examples', [{}])[0].get('uri', '')

                all_help['adapters'][scheme] = {
                    'description': help_data.get('description', ''),
                    'syntax': help_data.get('syntax', ''),
                    'example': example,
                    'group': adapter_group(scheme),
                    'internal': is_internal_scheme(scheme),
                }
                if scheme in retired:
                    all_help['adapters'][scheme]['replaced_by'] = retired[scheme].replacement

        # BACK-841: this page was one of four measured dead ends — 6.4KB of
        # adapter names with no onward pointer. The obvious next questions are
        # "what can I query on one of these?" and "how do they combine?".
        all_help['next'] = [
            'reveal help://<adapter>',
            'reveal help://schemas/index',
            'reveal help://relationships',
        ]
        return all_help

    _PROGRESSIVE_DISCLOSURE_THRESHOLD = 200
    # Topics intentionally loaded in full go here. Empty by design: '--agent-help'
    # used to be exempted, dumping ~40K tokens against the tool's own progressive-
    # disclosure thesis; it now truncates like every other guide (reveal help://agent/full
    # for the complete manual).
    _FULL_ONLY_TOPICS: frozenset = frozenset()

    def _load_static_help(self, topic: str, full: bool = False,
                          section: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Load help from static markdown file.

        Args:
            topic: Topic name ('agent', 'intro', 'tricks', etc.)
            full: If True, bypass progressive disclosure and return the complete file.
            section: If provided, filter content to just the named heading and its body.

        Returns:
            Help content dict or None if file not found
        """
        entry = self.help_topics.get(topic)
        if not entry:
            return None
        filename = entry.file

        # Help files are in reveal/docs/ directory
        help_path = Path(__file__).parent.parent / 'docs' / filename

        try:
            with open(help_path, 'r', encoding='utf-8') as f:
                content = f.read()

            # Guides carry YAML front matter (title, help_* fields) consumed by
            # the topic registry; strip it so it never leaks into rendered help.
            content = _strip_frontmatter(content)
            catalog: List[Dict[str, Any]] = []
            if topic == 'schema':
                content, catalog = help_discovery.with_schema_catalog(content)
            lines = split_lines(content)

            if section:
                content = self._extract_markdown_section(lines, section, topic)
                if content is None:
                    return {
                        'type': 'static_guide',
                        'topic': topic,
                        'error': 'Section not found',
                        'message': (
                            f"Section '{section}' not found in {filename}.\n"
                            f"Tip: reveal help://{topic}/full | grep -i '<keyword>' to locate headings."
                        ),
                        'next': [f'reveal help://{topic}/full'],
                    }
            elif not full and (own := self._own_section(entry, lines)) is not None:
                content = own
            elif (not full and topic not in self._FULL_ONLY_TOPICS
                    and len(lines) > self._PROGRESSIVE_DISCLOSURE_THRESHOLD):
                content = self._truncate_to_first_section(topic, lines)

            result: Dict[str, Any] = {
                'type': 'static_guide',
                'topic': topic,
                'file': filename,
                'content': content
            }
            # BACK-926: guide topics that share a name with an adapter scheme
            # (ast, env, ssl, ...) get the same relationship-derived 'next'
            # pointers adapter-scheme help does; meta guides (tricks, schema,
            # ...) aren't scheme names so this is a no-op for them.
            self._add_related_next(result, topic)
            # BACK-936: same idea for the adapter's own see_also pointers.
            self._add_related_see_also(result, topic)
            if topic == 'schema':
                result['schemas'] = catalog
                # BACK-847: 'schema' (singular, this guide) and 'schemas'
                # (plural, adapter query schemas) are unrelated pages that
                # happen to be one letter apart — cross-signpost so an agent
                # that meant the other one is redirected, not misinformed.
                result['note'] = (
                    'Looking for machine-readable adapter query schemas '
                    'instead? That is help://schemas/all (plural) — this '
                    'page is markdown front-matter validation.'
                )
                result['next'] = ['reveal help://schemas/all']
            elif topic == 'help':
                # BACK-930: same class of collision as BACK-847's schema/schemas
                # pair. 'help' is both this meta-guide (how the help system
                # works) and the help:// adapter's own scheme, so someone who
                # wants the topic index lands here instead — cross-signpost
                # rather than change dispatch. Appends to the curated 'next'
                # from _add_related_next above instead of overwriting it.
                result['note'] = (
                    'Looking for the topic index instead of an explanation '
                    'of how the help system works? That is bare '
                    'reveal help:// (no topic).'
                )
                result.setdefault('next', []).insert(0, 'reveal help://')
            elif topic == 'tricks':
                # BACK-997: this guide (prose, organized by workflow) and
                # help://examples/<task> (structured JSON recipes) both curate
                # task->command mappings but neither pointed at the other —
                # an agent landing on one had no signal the other exists.
                result['note'] = (
                    'Looking for machine-readable, per-task query recipes '
                    'instead of prose workflows? That is help://examples '
                    '(help://examples/security, help://examples/quality, ...).'
                )
                result.setdefault('next', []).insert(0, 'reveal help://examples')
            return result
        except FileNotFoundError:
            return {
                'type': 'static_guide',
                'topic': topic,
                'error': 'File not found',
                'message': f'Could not find {filename}',
                'next': ['reveal help://'],
            }
        except (OSError, UnicodeDecodeError) as e:  # reading the guide file; a bug in the rendering above propagates
            return {
                'type': 'static_guide',
                'topic': topic,
                'error': 'Load failed',
                'message': failure_of(e).cause,
                'next': ['reveal help://'],
            }

    @staticmethod
    def agent_screen() -> Dict[str, Any]:
        """help://agent and --agent-help: the screen generated from the command registry (BACK-1055).

        AGENT_HELP.md is the reference behind help://agent/full; its first screen is not cut from it.
        """
        from ..cli.help_screen import render_agent_help
        return {'type': 'static_guide', 'topic': 'agent', 'file': 'generated', 'content': render_agent_help()}

    def _own_section(self, entry: GuideEntry, lines: list[str]) -> Optional[str]:
        """The section an alias topic names in a shared guide, with a footer.

        help://pack, help://health, help://review and help://dev are aliases of
        SUBCOMMANDS_GUIDE.md. The generic first-screen cut showed whichever
        sections come first (dev and review), so help://pack never showed pack
        (BACK-1609). An alias whose guide has a level-2 heading ``reveal <topic>``
        opens on that section instead. None when the topic is canonical or the
        guide has no such heading.
        """
        if not entry.is_alias:
            return None
        prefix = f'reveal {entry.topic}'.lower()
        headings = _markdown_headings(lines)
        match = next((h for h in headings if h[1] == 2 and (
            h[2].lower() == prefix or h[2].lower().startswith(prefix + ' '))), None)
        if match is None:
            return None
        start, level, text = match
        end = next((i for i, lvl, _ in headings if i > start and lvl <= level), len(lines))
        body = '\n'.join(lines[start:end]).rstrip().rstrip('-').rstrip()
        canonical = next((t for t, e in self.help_topics.items()
                          if e.file == entry.file and not e.is_alias), None)
        others = f'reveal help://{canonical}' if canonical else f'reveal help://{entry.topic}/full'
        return (f"{body}\n\n── Section '{text}' of {entry.file}. "
                f"Other sections: {others} · Full guide: reveal help://{entry.topic}/full")

    def _extract_markdown_section(self, lines: list[str], section: str, topic: str) -> Optional[str]:
        """Extract a heading and its body from markdown lines.

        Case-insensitive: an exact heading match wins, else the first heading
        containing the text. Returns the matched heading line through the line
        before the next heading of equal or lesser depth, or EOF. Returns None
        if no heading matches. Headings inside fenced code are not headings: a
        `# 7. File history` comment in a bash example used to be returned in
        place of the guide's `## File History` section (BACK-1507).
        """
        needle = section.lower().strip()
        headings = _markdown_headings(lines)
        match = (next((h for h in headings if h[2].lower() == needle), None)
                 or next((h for h in headings if needle in h[2].lower()), None))
        if match is None:
            return None
        start, level, _ = match
        end = next((i for i, lvl, _ in headings if i > start and lvl <= level), len(lines))
        return '\n'.join(lines[start:end])

    def _truncate_to_first_section(self, topic: str, lines: list[str]) -> str:
        """Return header + first meaningful content + section breadcrumb for large guides.

        Shows enough content to be useful: at least 2 sections or 60 lines of body,
        whichever cuts later — avoids the case where the first section is a skimpy
        1-paragraph intro (e.g. quick-start's "Installation" section) — and, when the
        guide has a reveal command, at least one. A "Table of Contents" section is left out:
        the footer lists the sections. help://diff's first screen was its 17-entry
        contents and an overview, with no command to run (BACK-1613).
        """
        names = [text for _, level, text in _markdown_headings(lines) if level == 2]
        lines = _without_contents_section(lines)
        # Level-2 headings outside fenced code (a sample doc's `## Section One`
        # inside a fence was listed as a section of the guide, BACK-1507).
        section_indices = [i for i, level, _ in _markdown_headings(lines) if level == 2]
        section_names = names

        if section_indices:
            # Walk sections until there are 60 lines of body and a command, if the guide has one
            has_command = _shows_command(lines)
            cut_at = section_indices[1] if len(section_indices) >= 2 else len(lines)
            for idx in section_indices[2:]:
                if cut_at >= 60 and (_shows_command(lines[:cut_at]) or not has_command):
                    break
                cut_at = idx
            preview = '\n'.join(lines[:cut_at]).rstrip()
        else:
            preview = '\n'.join(lines[:80]).rstrip()

        breadcrumb = ' | '.join(section_names) if section_names else '(no sections)'
        shown_tokens = len(preview) // 4
        # Guides sometimes hand-author their own full-guide token estimate near
        # the top (e.g. AGENT_HELP.md's "**Token Cost:** ~40,000 tokens" banner).
        # Read top-to-bottom, that reads as the cost of *this* truncated output,
        # not the full guide it describes — BACK-1027: rewrite it in place so
        # the accurate number is the first thing seen, not a footer read only
        # after the misleading one was already paid for.
        preview = re.sub(
            r'\*\*Token Cost:\*\* ~[\d,]+ tokens',
            f'**Token Cost:** ~{shown_tokens:,} tokens shown here '
            f'(full guide: reveal help://{topic}/full)',
            preview,
            count=1,
        )
        footer = (
            f"\n\n── {len(lines)} lines total (~{shown_tokens:,} tokens shown here). "
            f"Sections: {breadcrumb}\n"
            f"── Full guide: reveal help://{topic}/full"
        )
        return preview + footer

    def _adapters_with_schema(self) -> Tuple[List[str], Optional[Dict[str, Any]]]:
        """Public adapter schemes that actually return a machine-readable schema.

        The bare `help://schemas` menu and the "did you mean" list are built from
        this rather than the raw registry, so an agent following the menu can
        never land on an adapter that has no schema (N1).

        Returns the schemes and the ``meta.warnings`` entry naming any adapter left
        out because its get_schema() raised (None if none did), for the caller to
        record on the result that shows the list (BACK-2254).
        """
        schemes: List[str] = []
        failures: List[Tuple[str, Exception]] = []
        for scheme in list_public_schemes():
            cls = _ADAPTER_REGISTRY[scheme]
            try:
                if cls.get_schema():
                    schemes.append(scheme)
            except Exception as e:  # boundary-ok: broad-except -- get_schema() is adapter code of unknown shape, including user plugins; one broken adapter must not empty the menu, and the returned warning names it for the result's meta.warnings
                logger.warning("%s:// left out of the schema menu: get_schema() failed: %s",
                               scheme, e)
                failures.append((scheme, e))
        return sorted(schemes), _adapter_help_failed('available_adapters', 'get_schema()', failures)

    def _listed(self, internal: bool) -> bool:
        """Whether a catalog lists a row: the public ones, or those the where terms select from every row."""
        terms = self.query_params.get('where')
        if not terms:
            return not internal
        return apply_filters({'internal': internal}, parse_query_filters('&'.join(terms)))

    def _get_rules_catalog(self) -> Dict[str, Any]:
        """help://rules — the pattern-detection rule catalog (BACK-846).

        Renders from RuleRegistry.list_rules(), the same source --rules uses,
        grouped by category. Internal self-check rules are excluded to match
        the flag's default (they can never fire on a user's codebase);
        ``--where internal=true`` lists them.
        """
        from ..rules import RuleRegistry

        rules = [rule for rule in RuleRegistry.list_rules(include_internal=True) if self._listed(rule['internal'])]
        by_category: Dict[str, List[Dict[str, Any]]] = {}
        for rule in rules:
            by_category.setdefault(rule['category'], []).append(rule)

        return {
            'type': 'help_rules',
            'title': 'Reveal — Pattern Detection Rules',
            'rule_count': len(rules),
            'enabled_count': sum(1 for r in rules if r.get('enabled')),
            'categories': {
                cat: sorted(entries, key=lambda r: r['code'])
                for cat, entries in sorted(by_category.items())
            },
            'next': [
                'reveal help://schemas/index',
                'reveal help://quick',
            ],
        }

    def _get_languages_catalog(self) -> Dict[str, Any]:
        """help://languages — supported-language catalog (BACK-846).

        Renders from build_languages_payload(), the same structured source
        --languages formats its text from, so the two cannot drift.
        """
        from ..cli.languages import build_languages_payload

        payload = build_languages_payload()
        return {
            'type': 'help_languages',
            'title': 'Reveal — Supported Languages',
            'explicit': payload['explicit'],
            'fallback': payload['fallback'],
            'language_count': payload['total'],
            'ambiguous_extensions': payload['ambiguous'],
            'next': [
                'reveal help://quick',
                'reveal help://rules',
            ],
        }

    def _get_schema_all(self, thin: bool = False) -> Dict[str, Any]:
        """help://schemas/all (and .../index) — the aggregate schema view.

        Reuses build_discover_payload() (the same builder --discover uses) so
        the two surfaces can never drift apart. `thin=True` reduces each
        adapter entry to scheme/uri_syntax/description only — the ~1K index
        rung between the bare `help://schemas` menu and this full payload.
        """
        from ..cli.handlers.introspection import build_discover_payload

        payload = build_discover_payload(show_all=False)
        adapters = payload.get('adapters', {})
        if thin:
            # A retired scheme keeps discover's retired/replaced_by marker, not only its retiring syntax (BACK-2811).
            adapters = {
                scheme: {
                    'scheme': entry.get('scheme', scheme),
                    'uri_syntax': entry.get('uri_syntax', ''),
                    'description': entry.get('description', ''),
                    **{key: entry[key] for key in ('retired', 'replaced_by') if key in entry},
                }
                for scheme, entry in adapters.items()
            }
        return {
            'type': 'adapter_schema_all',
            'thin': thin,
            'reveal_version': payload.get('reveal_version'),
            'adapter_count': payload.get('adapter_count', len(adapters)),
            'adapters': adapters,
            # BACK-847: cross-signpost — help://schema (singular) is the
            # unrelated front-matter validation guide, not an alias of this.
            'note': (
                'Looking for markdown front-matter validation instead? '
                'That is help://schema (singular) — this page is adapter '
                'query schemas (plural).'
            ),
            'next': (
                ['reveal help://schemas/all'] if thin
                else [f'reveal help://schemas/{s}' for s in sorted(adapters)[:3]]
            ),
        }

    # Only adapters far above the typical example count are trimmed; at 15 this
    # bites claude:// (43) alone and leaves every other adapter's list intact.
    _MAX_DEFAULT_EXAMPLES = 15

    def _summarize_schema(
        self, adapter_name: str, schema_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Trim a schema payload to its discovery tier.

        Two reductions, both reversible via ``help://schemas/<adapter>/full``:

        * Per-output-type JSON-Schema bodies are dropped. They are the bulk of a
          large adapter's payload (47% of claude://'s, once ~10,000 tokens) and
          nothing consumes them programmatically — ``--discover`` already reduces
          output_types to bare names and the contract-compliance tests read only
          ``['type']``. Names and descriptions stay, so the discovery answer
          ("what shapes can this adapter return?") survives intact.
        * Runaway example lists are capped, preserving authored order.
        """
        pointers: List[str] = []

        output_types = schema_data.get('output_types')
        if isinstance(output_types, list):
            summarized = []
            omitted = 0
            for entry in output_types:
                if not isinstance(entry, dict):
                    summarized.append(entry)
                    continue
                if 'schema' in entry:
                    omitted += 1
                    entry = {k: v for k, v in entry.items() if k != 'schema'}
                summarized.append(entry)
            if omitted:
                schema_data['output_types'] = summarized
                schema_data['output_types_detail'] = (
                    f'{omitted} output type(s) have a full JSON-Schema available '
                    f'on demand: reveal help://schemas/{adapter_name}/<output_type>'
                )
                first = summarized[0].get('type') if summarized else None
                if first:
                    pointers.append(
                        f'reveal help://schemas/{adapter_name}/{first}'
                    )

        examples = schema_data.get('example_queries')
        if isinstance(examples, list) and len(examples) > self._MAX_DEFAULT_EXAMPLES:
            total = len(examples)
            schema_data['example_queries'] = examples[:self._MAX_DEFAULT_EXAMPLES]
            # A note, not an example_queries_detail string text never showed (BACK-1551).
            # The meta is copied first: schema_data is a shallow copy of a cached schema.
            meta = dict(schema_data.get('meta') or {})
            meta['warnings'] = list(meta.get('warnings') or [])
            schema_data['meta'] = meta
            note_truncation(schema_data, 'example_queries', self._MAX_DEFAULT_EXAMPLES, total,
                            'auto_cap', hint=f'reveal help://schemas/{adapter_name}/full for all')
            pointers.append(f'reveal help://schemas/{adapter_name}/full')

        if pointers:
            existing = schema_data.setdefault('next', [])
            for p in pointers + [f'reveal help://schemas/{adapter_name}/full']:
                if p not in existing:
                    existing.append(p)
        return schema_data

    def _get_output_type_schema(
        self, adapter_name: str, schema_data: Dict[str, Any], type_name: str
    ) -> Dict[str, Any]:
        """Return one output type's full JSON-Schema (the drill-down tier)."""
        output_types = schema_data.get('output_types') or []
        available = [
            e.get('type') for e in output_types
            if isinstance(e, dict) and e.get('type')
        ]
        for entry in output_types:
            if isinstance(entry, dict) and entry.get('type') == type_name:
                # contract_version is stamped by get_element()'s setdefault
                # (BACK-696) — setting it here to a possibly-None value would
                # suppress that stamp.
                return {
                    'type': 'adapter_schema',
                    'adapter': adapter_name,
                    'output_type': type_name,
                    'detail': entry,
                    'next': [f'reveal help://schemas/{adapter_name}'],
                }
        return {
            'type': 'adapter_schema',
            'adapter': adapter_name,
            'error': 'Unknown output type',
            'message': (
                f"No output type '{type_name}' on {adapter_name}://. "
                f"Available: {', '.join(available)}"
            ),
            'available_output_types': available,
            'next': [f'reveal help://schemas/{adapter_name}'],
        }

    def _get_adapter_schema(
        self, adapter_name: str, section: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """Get machine-readable schema for an adapter.

        Args:
            adapter_name: Adapter scheme name (e.g., 'ssl', 'ast')
            section: ``None`` for the summarized default, ``'full'`` for the
                complete payload, or an output-type name to drill into one type.

        Returns:
            Schema dict or error dict if adapter not found or has no schema
        """
        _refuse_retired_noun(adapter_name)
        adapter_class: Optional[type[Any]] = _ADAPTER_REGISTRY.get(adapter_name)
        if not adapter_class:
            # BACK-1028: a CLI-only subcommand (e.g. 'check', 'review') has no
            # URI adapter and never will, so the generic "no adapter" dead end
            # below is actively wrong for it — redirect to --help instead,
            # mirroring main.py's _check_ghost_flags() redirect at the CLI
            # flag-typo layer, one layer up at the help:// query layer.
            from ..cli.invocation import COMMANDS, current_schemes
            if adapter_name in COMMANDS:
                return {
                    'type': 'adapter_schema',
                    'adapter': adapter_name,
                    'error': 'CLI-only subcommand',
                    'message': (
                        f"'{adapter_name}' is a CLI subcommand, not a URI adapter — "
                        f"it has no help://schemas entry. Use 'reveal {adapter_name} --help' "
                        f"for its flags instead."
                    ),
                    'next': [f'reveal {adapter_name} --help'],
                }
            # Only advertise adapters that actually have a schema, so the
            # "did you mean" list can't point at another dead end (N1), and
            # none the RETIREMENTS table retires: a hint teaches current
            # schemes only (BACK-2532, BACK-2804).
            current = set(current_schemes())
            available, omitted = self._adapters_with_schema()
            available = [scheme for scheme in available if scheme in current]
            unknown: Dict[str, Any] = {
                'type': 'adapter_schema',
                'adapter': adapter_name,
                'error': 'Unknown adapter',
                'message': f"No adapter named '{adapter_name}'. Available: {', '.join(available)}",
                'available_adapters': available,
                'next': ['reveal help://schemas'],
            }
            note_warning(unknown, omitted)
            return unknown

        if not hasattr(adapter_class, 'get_schema'):
            return {
                'type': 'adapter_schema',
                'adapter': adapter_name,
                'error': 'No schema available',
                'message': (
                    f'{adapter_class.__name__} does not provide '
                    f'machine-readable schema'
                ),
                'next': [f'reveal help://{adapter_name}'],
            }

        try:
            schema_data = adapter_class.get_schema()
            if not schema_data:
                # Adapter has get_schema() but returns None
                return {
                    'type': 'adapter_schema',
                    'adapter': adapter_name,
                    'error': 'No schema available',
                    'message': (
                        f'{adapter_class.__name__} does not provide a machine-readable schema.'
                    ),
                    'next': [f'reveal help://{adapter_name}'],
                }
            # BACK-932: get_schema() returns most adapters' shared module-level
            # _SCHEMA dict by reference, not a fresh copy. Every mutation below
            # (and inside _summarize_schema, which reassigns 'output_types',
            # 'example_queries', 'next', etc.) was landing on that shared
            # object -- so calling the summary once permanently stripped
            # help://schemas/<adapter>/full's JSON-Schema bodies for the rest
            # of the process (confirmed live: full requested after a summary
            # call came back `is` the summary object itself). A long-lived
            # process like reveal-mcp would silently serve corrupted "full"
            # schemas after the first summary request. Only top-level keys
            # are ever reassigned (never nested structures mutated in place),
            # so a shallow copy is sufficient.
            schema_data = dict(schema_data)
            schema_data['adapter'] = adapter_name  # Ensure adapter is included
            schema_data['type'] = 'adapter_schema'
            if section and section != 'full':
                return self._get_output_type_schema(
                    adapter_name, schema_data, section
                )
            if section == 'full':
                return schema_data  # type: ignore[no-any-return]
            return self._summarize_schema(adapter_name, schema_data)
        except Exception as e:  # boundary-ok: broad-except -- get_schema() is adapter code of unknown shape, including user plugins loaded from .reveal/adapters; the failure is returned as the result's error
            return {
                'type': 'adapter_schema',
                'adapter': adapter_name,
                'error': 'Schema generation failed',
                'message': str(e),
                'next': [f'reveal help://{adapter_name}'],
            }

    def _get_example_recipes(self, task_name: str) -> Optional[Dict[str, Any]]:
        """Get canonical query recipes for a specific task."""
        if task_name not in _EXAMPLE_RECIPES:
            if not task_name:
                # BACK-998: the bare listing is a navigational index, not a
                # failure — give it its own success-typed shape (no 'error'
                # key) instead of overloading the "unknown task" error dict.
                # A JSON caller building an intent->task router should be able
                # to trust 'error' absence == valid response, not have to know
                # that this particular error is actually a listing.
                return {
                    'type': 'query_recipes_index',
                    'available_tasks': sorted(_EXAMPLE_RECIPES.keys()),
                    'next': [
                        f'reveal help://examples/{task}'
                        for task in sorted(_EXAMPLE_RECIPES)[:3]
                    ] + ['reveal help://quick'],
                    # BACK-997: reciprocal of the tricks->examples pointer above.
                    'see_also': ['reveal help://tricks — the same idea as prose, organized by workflow'],
                }
            available = ', '.join(sorted(_EXAMPLE_RECIPES.keys()))
            # BACK-841: a mistyped task name routes back to the catalog listing
            # above rather than looping on itself.
            return {
                'type': 'query_recipes',
                'task': task_name,
                'error': 'Unknown task',
                'message': f"Unknown task '{task_name}'. Available: {available}",
                'available_tasks': list(_EXAMPLE_RECIPES.keys()),
                'next': ['reveal help://examples'],
            }
        return _EXAMPLE_RECIPES[task_name]
