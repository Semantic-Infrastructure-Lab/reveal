"""System/config renderers for the Claude adapter."""
from ...utils.match_terms import term_label



def _render_claude_info(result: dict) -> None:
    """Render diagnostic path dump."""
    paths = result.get('paths', {})
    env = result.get('env', {})
    sessions_dir = result.get('sessions_dir')

    print('Claude Code data locations:')
    print()

    labels = [
        ('claude_home', 'home'),
        ('projects',    'projects (sessions)'),
        ('history',     'history'),
        ('plans',       'plans'),
        ('settings',    'settings'),
        ('config',      'config (~/.claude.json)'),
        ('agents',      'agents'),
        ('hooks',       'hooks'),
    ]
    for key, label in labels:
        info = paths.get(key, {})
        path = info.get('path', '?')
        exists = info.get('exists', False)
        if info.get('error'):
            status = f'[{info["error"]}]'
        elif not exists:
            status = '[not found]'
        elif info.get('kind') == 'dir':
            count = info.get('count', 0)
            status = f'[{count} items]'
        else:
            size = info.get('size_bytes', 0)
            if size >= 1024 * 1024:
                status = f'[{size // (1024 * 1024)}MB]'
            elif size >= 1024:
                status = f'[{size // 1024}KB]'
            else:
                status = f'[{size}B]'
        print(f'  {label:<26} {path}  {status}')

    print()
    print('Environment overrides:')
    for k, v in env.items():
        val = v if v else '(not set)'
        print(f'  {k:<26} {val}')
    if sessions_dir:
        print(f'  sessions dir (resolved)       {sessions_dir}')


def _render_claude_settings(result: dict) -> None:
    """Render ~/.claude/settings.json contents."""
    import json as _json

    error = result.get('error')
    source = result.get('source', '')

    if 'key' in result:
        val = result.get('value')
        if error:
            return
        formatted = _json.dumps(val, indent=2) if isinstance(val, (dict, list)) else str(val)
        print(f'{result["key"]}:')
        print(f'  {formatted}')
        return

    if error:
        return

    settings = result.get('settings', {})
    print(f'Settings: {source}')
    print()
    print(_json.dumps(settings, indent=2))


def _render_claude_plans(result: dict) -> None:
    """Render list of ~/.claude/plans/."""
    error = result.get('error')
    if result.get('ambiguous'):
        q = result.get('query')
        label = q.get('name', q) if isinstance(q, dict) else q
        print(f"Ambiguous plan name '{label}' — matches:")
        for name in result.get('matches', []):
            print(f'  {name}')
        return

    plans = result.get('plans', [])
    total = result.get('total', 0)
    displayed = result.get('displayed', total)
    search = term_label(result.get('search'))

    count_line = f'Plans: {total} total'
    if search:
        count_line += f" | {displayed} matching '{search}'"
    elif displayed < total:
        count_line += f' | showing {displayed}'
    print(count_line)
    print()

    if not plans:
        print('  (no plans found)')
        return

    print(f"  {'NAME':<42} {'MODIFIED':<17} {'SIZE':>6}  TITLE")
    print(f"  {'-'*42} {'-'*17} {'-'*6}  {'-'*35}")
    for p in plans:
        name = p.get('name', '?')
        if len(name) > 42:
            name = name[:39] + '...'
        mod = p.get('modified', '')[:16].replace('T', ' ')
        kb = p.get('size_kb', 0)
        title = p.get('title', '')
        if len(title) > 35:
            title = title[:32] + '...'
        print(f'  {name:<42} {mod:<17} {kb:>4}kb  {title}')
    print()
    print("  reveal 'claude://plans/<name>'        # read a specific plan")
    print("  reveal claude://plans --match <term>   # search plan content")


def _render_claude_plan(result: dict) -> None:
    """Render a single plan's content."""
    error = result.get('error')
    if error and 'content' not in result:
        return
    name = result.get('name', '')
    source = result.get('source', '')
    modified = result.get('modified', '')
    content = result.get('content', '')
    print(f'Plan: {name}')
    if modified:
        print(f'Modified: {modified}')
    print(f'File: {source}')
    print()
    print(content)


def _render_claude_config(result: dict) -> None:
    """Render ~/.claude.json config summary."""
    error = result.get('error')

    if 'key' in result:
        key = result.get('key', '')
        val = result.get('value')
        if error:  # an absent key is refused (exit 2) before rendering; kept for direct callers
            print(f"Key '{key}': {error}")
            return
        import json as _json
        # A present null/false/0 is an answer: print it as JSON spells it (BACK-3037).
        print(val if isinstance(val, str) else _json.dumps(val, indent=2))
        return

    source = result.get('source', '')
    projects_count = result.get('projects_count', 0)
    projects = result.get('projects', [])
    flags = result.get('flags', {})


    print(f'Claude Code Config: {source}')
    print()

    print('Flags:')
    if flags:
        for k, v in flags.items():
            print(f'  {k:<30} {v}')
    else:
        print('  (none)')
    print()

    print(f'Projects: {projects_count} total')
    mcp_projects = [p for p in projects if p.get('mcp_servers')]
    if mcp_projects:
        print()
        print(f"  {'PROJECT PATH':<55}  MCP SERVERS")
        print(f"  {'-'*55}  {'-'*30}")
        for p in mcp_projects:
            path = p.get('path', '')
            if len(path) > 55:
                path = '...' + path[-52:]
            servers = ', '.join(p.get('mcp_servers', []))
            print(f'  {path:<55}  {servers}')
    print()
    print("  reveal claude://config --key <dotpath>   # extract a specific value")


def _render_claude_memory(result: dict) -> None:
    """Render memory files listing."""
    error = result.get('error')
    memories = result.get('memories', [])
    total = result.get('total', 0)
    search = term_label(result.get('search'))
    filter_project = result.get('filter_project')

    count_line = f'Memory files: {total}'
    if filter_project:
        count_line += f" | project filter: '{filter_project}'"
    if search:
        count_line += f" | search: '{search}'"
    print(count_line)

    if not memories:
        print('  (no memory files found)')
        return
    print()

    by_project: dict = {}
    for m in memories:
        proj = m.get('project', '')
        by_project.setdefault(proj, []).append(m)

    for proj, mems in by_project.items():
        print(f'  {proj}/')
        for m in mems:
            name = m.get('name', '?')
            mtype = m.get('type', '')
            desc = m.get('description', '')
            mod = (m.get('modified', '') or '')[:16].replace('T', ' ')
            tag = f'[{mtype}] ' if mtype else ''
            line = f'    {name:<35} {mod}  {tag}{desc}'
            if len(line) > 110:
                line = line[:107] + '...'
            print(line)
    print()
    print("  reveal 'claude://memory/<project>'        # filter to one project")
    print("  reveal claude://memory --match <term>      # search content")


def _render_claude_agents(result: dict) -> None:
    """Render list of agent definitions."""
    if result.get('ambiguous'):
        q = result.get('query')
        label = q.get('name', q) if isinstance(q, dict) else q
        print(f"Ambiguous agent name '{label}' — matches:")
        for name in result.get('matches', []):
            print(f'  {name}')
        return

    error = result.get('error')

    agents = result.get('agents', [])
    total = result.get('total', 0)
    displayed = result.get('displayed', total)
    search = term_label(result.get('search'))

    count_line = f'Agents: {total} total'
    if search:
        count_line += f" | {displayed} matching '{search}'"
    print(count_line)
    print()

    if not agents:
        print('  (no agents found)')
        return

    print(f"  {'NAME':<32} {'MODIFIED':<17} {'SIZE':>5}  {'MODEL':<10}  DESCRIPTION")
    print(f"  {'-'*32} {'-'*17} {'-'*5}  {'-'*10}  {'-'*30}")
    for a in agents:
        name = a.get('name', '?')
        if len(name) > 32:
            name = name[:29] + '...'
        mod = (a.get('modified', '') or '')[:16].replace('T', ' ')
        kb = a.get('size_kb', 0)
        model = (a.get('model', '') or '')[:10]
        desc = a.get('description', '') or ''
        if len(desc) > 30:
            desc = desc[:27] + '...'
        print(f'  {name:<32} {mod:<17} {kb:>3}kb  {model:<10}  {desc}')
    print()
    print("  reveal 'claude://agents/<name>'        # read a specific agent")


def _render_claude_agent(result: dict) -> None:
    """Render a single agent definition."""
    error = result.get('error')
    if error and 'content' not in result:
        return
    name = result.get('name', '')
    modified = result.get('modified', '')
    desc = result.get('description', '')
    tools = result.get('tools', [])
    model = result.get('model', '')
    source = result.get('source', '')
    content = result.get('content', '')
    print(f'Agent: {name}')
    if desc:
        print(f'Description: {desc}')
    if model:
        print(f'Model: {model}')
    if tools:
        print(f'Tools: {", ".join(tools) if isinstance(tools, list) else tools}')
    if modified:
        print(f'Modified: {modified}')
    print(f'File: {source}')
    print()
    print(content)


def _render_hook_file(result: dict) -> None:
    exec_flag = ' (executable)' if result.get('executable') else ''
    print(f'Hook: {result.get("event", "")}{exec_flag}')
    print(f'File: {result.get("path", "")}')
    if result.get('modified'):
        print(f'Modified: {result["modified"]}')
    print()
    print(result.get('content', ''))


def _render_hook_directory(result: dict) -> None:
    scripts = result.get('scripts', [])
    print(f'Hook event: {result.get("event", "")}  ({len(scripts)} script{"s" if len(scripts) != 1 else ""})')
    for s in scripts:
        is_exec = ' *' if s.get('executable') else ''
        mod = (s.get('modified', '') or '')[:16].replace('T', ' ')
        print(f'  {s.get("name", "?"):<40} {mod}  {s.get("size_bytes", 0)}B{is_exec}')


def _hook_detail(h: dict) -> str:
    if h.get('kind') == 'file':
        is_exec = ' (exec)' if h.get('executable') else ''
        return f'{h.get("size_bytes", 0)}B{is_exec}'
    count = h.get('script_count', 0)
    return f'{count} script{"s" if count != 1 else ""}'


def _render_claude_hooks(result: dict) -> None:
    """Render hook event types and scripts."""
    error = result.get('error')

    if 'event' in result and result.get('kind') == 'file':
        _render_hook_file(result)
        return

    if 'event' in result and result.get('kind') == 'directory':
        _render_hook_directory(result)
        return

    hooks = result.get('hooks', [])
    total = result.get('total', 0)
    print(f'Hooks: {total} event{"s" if total != 1 else ""}')
    if not hooks:
        print('  (no hooks configured)')
        return
    print()
    print(f"  {'EVENT':<25} {'KIND':<10} {'MODIFIED':<17}  DETAIL")
    print(f"  {'-'*25} {'-'*10} {'-'*17}  {'-'*20}")
    for h in hooks:
        mod = (h.get('modified', '') or '')[:16].replace('T', ' ')
        print(f'  {h.get("event", "?"):<25} {h.get("kind", "?"):<10} {mod}  {_hook_detail(h)}')
    print()
    print("  reveal 'claude://hooks/<event>'  # read or list scripts for an event")


def _render_claude_session_agents(result: dict) -> None:
    """Render sub-agent calls within a session (claude://session/NAME/agents)."""
    session = result.get('session', 'unknown')
    total = result.get('total_agents', 0)
    total_tokens = result.get('total_agent_tokens', 0)
    total_ms = result.get('total_agent_duration_ms', 0)

    print(f"Session Agents: {session}")
    print(f"Total: {total} agent call{'s' if total != 1 else ''}", end='')
    if total_tokens:
        print(f" | {total_tokens:,} tokens", end='')
    if total_ms:
        mins, secs = divmod(total_ms // 1000, 60)
        print(f" | {mins}m {secs}s total", end='')
    print()
    print()

    agents = result.get('agents', [])
    if not agents:
        print('  (no Agent tool calls in this session)')
        return

    for a in agents:
        step = a.get('step', '?')
        agent_type = a.get('agent_type', 'unknown')
        status = a.get('status', 'unknown')
        duration_ms = a.get('duration_ms')
        tokens = a.get('token_count')
        prompt = a.get('prompt', '')
        sub_path = a.get('sub_agent_path')

        status_icon = '✓' if status == 'completed' else ('✗' if status in ('error', 'failed', 'killed') else '?')
        meta = []
        if duration_ms is not None:
            m, s = divmod(duration_ms // 1000, 60)
            meta.append(f"{m}m {s}s")
        if tokens is not None:
            meta.append(f"{tokens:,} tokens")
        meta_str = ' | '.join(meta)
        if meta_str:
            meta_str = f"  [{meta_str}]"

        print(f"[{step:3}] {status_icon} {agent_type}{meta_str}")
        if prompt:
            for line in prompt[:120].split('\n')[:2]:
                if line.strip():
                    print(f"      {line[:100]}")
        if sub_path:
            print(f"      → reveal '{sub_path}'")
        print()
