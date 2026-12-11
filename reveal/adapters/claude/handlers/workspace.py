"""Workspace resource handlers for the claude:// adapter — plans, memory, agents, hooks."""
from reveal.utils.causes import failure_cause
from reveal.utils.path_utils import failure_records, to_posix
import logging
import stat as stat_module
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from datetime import datetime
from reveal.reveal_types import CONTRACT_VERSION

from ....utils.results import ResultBuilder, note_warning
from reveal.utils.lines import split_lines
from ..workspace_scan import WorkspaceScan
from ..markdown_lookup import MarkdownLookup
from ....utils.match_terms import holds_all, match_terms, term_echo

logger = logging.getLogger(__name__)

# What reading one entry of a directory written by another program can raise: the file
# vanished or is unreadable (OSError), or its mtime is not a representable date
# (ValueError/OverflowError from datetime.fromtimestamp). Anything else is a bug.
_ENTRY_ERRORS = (OSError, ValueError, OverflowError)


def _mtime(path: Path, errors_out=None) -> float:
    """Sort key: a file's mtime, 0 for one that vanished between the glob and the sort
    (it then lists last and the per-file read that follows reports it; BACK-1851)."""
    try:
        return path.stat().st_mtime
    except OSError as exc:
        if errors_out is not None:
            errors_out.append((path, exc))
        return 0.0


def skipped_entries_warning(field: str, skipped: Iterable[Tuple[Path, BaseException]],
                            consequence: str = "they are missing from the list"
                            ) -> Optional[Dict[str, Any]]:
    """One ``entries_skipped`` meta warning for entries a list skipped because they
    could not be read (BACK-1059); None when nothing was skipped. *field* names the
    list, *consequence* says what is missing from the result."""
    skipped = list(skipped)
    items = sorted((p.name, type(e).__name__) for p, e in skipped)
    if not items:
        return None
    names = [name for name, _ in items[:5]]
    more = f" and {len(items) - len(names)} more" if len(items) > len(names) else ''
    causes = ', '.join(sorted({cause for _, cause in items}))
    return {
        'type': 'entries_skipped',
        'field': field,
        'count': len(items),
        'files': names,
        'failures': failure_records([(p.name, failure_cause(e)) for p, e in skipped]),
        'message': f"{len(items)} {field} entries skipped, unreadable ({causes}) -- {consequence}: "
                   f"{', '.join(names)}{more}",
    }


def _parse_agent_frontmatter(content: str) -> Dict[str, Any]:
    """Extract YAML-ish frontmatter from an agent markdown file."""
    fm: Dict[str, Any] = {}
    if not content.startswith('---'):
        return fm
    end = content.find('\n---', 3)
    if end < 0:
        return fm
    for line in split_lines(content[3:end]):
        if ':' in line:
            k, _, v = line.partition(':')
            k = k.strip()
            v = v.strip()
            if k == 'tools':
                fm[k] = [t.strip() for t in v.split(',') if t.strip()]
            else:
                fm[k] = v
    return fm


def get_plans(plans_dir: Path, resource: str, query_params: Dict[str, Any]) -> Dict[str, Any]:
    """List or read plans from ~/.claude/plans/."""
    base: Dict[str, Any] = dict(ResultBuilder.create(
        result_type='claude_plans',
        source=to_posix(plans_dir),
        source_type='directory',
        contract_version=CONTRACT_VERSION,
    ))

    # claude://plans/<name> — read specific plan
    parts = resource.split('/', 1)
    plan_name = parts[1].strip() if len(parts) > 1 else ''
    if plan_name:
        return _read_markdown_resource(plans_dir, plan_name, base, 'plan')

    return _list_plans(plans_dir, query_params, base)


def _read_markdown_resource(directory, name, base, noun) -> Dict[str, Any]:
    """Read the selected body, retaining content even if later metadata fails."""
    lookup = MarkdownLookup()
    resolved = lookup.resolve(directory, name)
    if isinstance(resolved, list):
        return lookup.attach({**base, 'ambiguous': True, 'matches': resolved, 'query': {'name': name}})
    result = {**base, 'type': 'claude_' + noun, 'name': name}
    if resolved is None:
        result['error'] = (str(lookup.discovery_errors[0][1]) if lookup.discovery_errors
                           else f'{noun.title()} not found: {name}')
        return lookup.attach(result)
    result.update(source=to_posix(resolved), source_type='file', name=resolved.stem)
    lookup.read(resolved, result)
    if noun == 'agent' and 'content' in result:
        fm = _parse_agent_frontmatter(result['content'])
        result.update(description=fm.get('description', ''), tools=fm.get('tools', []), model=fm.get('model', ''))
    return lookup.attach(result)


def _search_terms(query_params: Dict[str, Any]) -> List[str]:
    """The lowered match terms a workspace list keeps a file for: every term, ANDed per file (rule 19)."""
    return [term.lower() for term in match_terms(query_params.get('search', '')) if term]


def _search_echo(terms: List[str]) -> Any:
    return term_echo(terms) if terms else None


def _list_plans(plans_dir: Path, query_params: Dict[str, Any], base: Dict[str, Any]) -> Dict[str, Any]:
    """Collect the existing plan catalog before content/display selection."""
    scan = WorkspaceScan()
    if not scan.directory(plans_dir, required=True):
        error = f'Plans directory not found: {plans_dir}' if scan.request_rejected else scan.root_error
        return scan.attach({**base, 'plans': [], 'total': 0, 'error': error})

    search = _search_terms(query_params)
    all_files = sorted(scan.markdown(plans_dir), key=lambda p: _mtime(p, scan.ordering_errors), reverse=True)
    plans = []
    skipped: List[Tuple[Path, BaseException]] = []
    scan.entry_errors = skipped
    for plan_file in all_files:
        try:
            stat = plan_file.stat()
            modified = datetime.fromtimestamp(stat.st_mtime).isoformat(timespec='seconds')
            content = scan.read_text(plan_file)
            if search and not holds_all(content, search):
                scan.complete(plan_file, filtered=True)
                continue
            title = ''
            for raw_line in split_lines(content):
                stripped = raw_line.strip()
                if stripped.startswith('#'):
                    title = stripped.lstrip('#').strip()
                    break
                elif stripped:
                    title = stripped
                    break
            plans.append({
                'name': plan_file.stem,
                'modified': modified,
                'size_kb': round(stat.st_size / 1024, 1),
                'title': title,
            })
            scan.complete(plan_file)
        except _ENTRY_ERRORS as e:
            logger.warning("skipping unreadable plan %s: %s", plan_file, e)
            skipped.append((plan_file, e))

    result = {
        **base,
        'plans': plans,
        'total': len(all_files),
        'displayed': len(plans),
        'search': _search_echo(search),
    }
    note_warning(result, skipped_entries_warning('plans', skipped))
    return scan.attach(result)


def get_memory(conversation_base: Path, resource: str, query_params: Dict[str, Any]) -> Dict[str, Any]:
    """Walk ~/.claude/projects/ for memory/ subdirs and list memory files."""
    base: Dict[str, Any] = dict(ResultBuilder.create(
        result_type='claude_memory',
        source=to_posix(conversation_base),
        source_type='directory',
        contract_version=CONTRACT_VERSION,
    ))

    # claude://memory/<project-fragment> — filter to matching projects
    parts = resource.split('/', 1)
    filter_project = parts[1].strip() if len(parts) > 1 else ''
    search = _search_terms(query_params)

    scan = WorkspaceScan(legacy_discovery_error=True)
    if not scan.directory(conversation_base, required=True):
        error = f'Projects dir not found: {conversation_base}' if scan.request_rejected else scan.root_error
        return scan.attach({**base, 'memories': [], 'total': 0, 'error': error})

    memories = []
    skipped: List[Tuple[Path, BaseException]] = []
    scan.entry_errors = skipped
    for project_dir in sorted(scan.entries(conversation_base, legacy_error=True)):
        project_name = project_dir.name
        if filter_project and filter_project not in project_name:
            continue
        if not scan.directory(project_dir):
            continue
        memory_dir = project_dir / 'memory'
        if not scan.directory(memory_dir):
            continue
        for mem_file in sorted(scan.markdown(memory_dir),
                               key=lambda p: _mtime(p, scan.ordering_errors), reverse=True):
            try:
                content = scan.read_text(mem_file)
                if search and not holds_all(content, search):
                    scan.complete(mem_file, filtered=True)
                    continue
                stat = mem_file.stat()
                fm = _parse_agent_frontmatter(content)
                memories.append({
                    'project': project_name,
                    'name': mem_file.stem,
                    'type': fm.get('type', ''),
                    'description': fm.get('description', ''),
                    'modified': datetime.fromtimestamp(stat.st_mtime).isoformat(timespec='seconds'),
                    'size_bytes': stat.st_size,
                    'path': to_posix(mem_file),
                })
                scan.complete(mem_file)
            except _ENTRY_ERRORS as e:
                logger.warning("skipping unreadable memory file %s: %s", mem_file, e)
                skipped.append((mem_file, e))

    result = {
        **base,
        'memories': memories,
        'total': len(memories),
        'filter_project': filter_project or None,
        'search': _search_echo(search),
    }
    note_warning(result, skipped_entries_warning('memory', skipped))
    return scan.attach(result)


def get_agents(agents_dir: Path, resource: str, query_params: Dict[str, Any]) -> Dict[str, Any]:
    """List or read agent definitions from ~/.claude/agents/."""
    base: Dict[str, Any] = dict(ResultBuilder.create(
        result_type='claude_agents',
        source=to_posix(agents_dir),
        source_type='directory',
        contract_version=CONTRACT_VERSION,
    ))

    # claude://agents/<name> — read specific agent
    parts = resource.split('/', 1)
    agent_name = parts[1].strip() if len(parts) > 1 else ''
    if agent_name:
        return _read_markdown_resource(agents_dir, agent_name, base, 'agent')

    # claude://agents — list all agents
    scan = WorkspaceScan()
    if not scan.directory(agents_dir, required=True):
        error = f'Agents directory not found: {agents_dir}' if scan.request_rejected else scan.root_error
        return scan.attach({**base, 'agents': [], 'total': 0, 'error': error})

    search = _search_terms(query_params)
    all_files = sorted(scan.markdown(agents_dir), key=lambda p: _mtime(p, scan.ordering_errors), reverse=True)
    agents = []
    skipped: List[Tuple[Path, BaseException]] = []
    scan.entry_errors = skipped
    for agent_file in all_files:
        try:
            content = scan.read_text(agent_file)
            if search and not holds_all(content, search):
                scan.complete(agent_file, filtered=True)
                continue
            stat = agent_file.stat()
            fm = _parse_agent_frontmatter(content)
            agents.append({
                'name': agent_file.stem,
                'modified': datetime.fromtimestamp(stat.st_mtime).isoformat(timespec='seconds'),
                'size_kb': round(stat.st_size / 1024, 1),
                'description': fm.get('description', ''),
                'tools': fm.get('tools', []),
                'model': fm.get('model', ''),
            })
            scan.complete(agent_file)
        except _ENTRY_ERRORS as e:
            logger.warning("skipping unreadable agent file %s: %s", agent_file, e)
            skipped.append((agent_file, e))

    result = {
        **base,
        'agents': agents,
        'total': len(all_files),
        'displayed': len(agents),
        'search': _search_echo(search),
    }
    note_warning(result, skipped_entries_warning('agents', skipped))
    return scan.attach(result)


def get_hooks(hooks_dir: Path, resource: str) -> Dict[str, Any]:
    """List or read hook scripts from ~/.claude/hooks/."""
    base: Dict[str, Any] = dict(ResultBuilder.create(
        result_type='claude_hooks',
        source=to_posix(hooks_dir),
        source_type='directory',
        contract_version=CONTRACT_VERSION,
    ))

    # claude://hooks/<event> — read or list scripts for a specific event
    parts = resource.split('/', 1)
    event_name = parts[1].strip() if len(parts) > 1 else ''
    if event_name:
        from ..hook_events import read_hook_event
        return read_hook_event(hooks_dir, event_name, base, skipped_entries_warning, datetime.fromtimestamp)

    return _list_hook_events(hooks_dir, base)


def _list_hook_events(hooks_dir: Path, base: Dict[str, Any]) -> Dict[str, Any]:
    """Collect event metadata with measured source loss at the existing root view."""
    scan = WorkspaceScan(legacy_discovery_error=True)
    if not scan.directory(hooks_dir, required=True):
        error = f'Hooks directory not found: {hooks_dir}' if scan.request_rejected else scan.root_error
        return scan.attach({**base, 'hooks': [], 'total': 0, 'error': error})
    hooks = []
    skipped: List[Tuple[Path, BaseException]] = []
    scan.entry_errors = skipped
    entries = sorted(scan.entries(hooks_dir, legacy_error=True), key=lambda p: p.name)
    scan.candidates.update(to_posix(p) for p in entries)
    for entry in entries:
        try:
            stat = entry.stat()
            if stat_module.S_ISREG(stat.st_mode):
                is_exec = bool(stat.st_mode & 0o111)
                hooks.append({
                    'event': entry.name,
                    'kind': 'file',
                    'path': to_posix(entry),
                    'size_bytes': stat.st_size,
                    'executable': is_exec,
                    'modified': datetime.fromtimestamp(stat.st_mtime).isoformat(timespec='seconds'),
                })
            elif stat_module.S_ISDIR(stat.st_mode):
                script_count = scan.count_directory(entry)
                hooks.append({
                    'event': entry.name,
                    'kind': 'directory',
                    'path': to_posix(entry),
                    'script_count': script_count,
                    'modified': datetime.fromtimestamp(stat.st_mtime).isoformat(timespec='seconds'),
                })
            scan.complete(entry)
        except _ENTRY_ERRORS as e:
            logger.warning("skipping unreadable hook entry %s: %s", entry, e)
            skipped.append((entry, e))

    result = {
        **base,
        'hooks': hooks,
        'total': len(hooks),
    }
    note_warning(result, skipped_entries_warning('hook entries', skipped))
    return scan.attach(result)
