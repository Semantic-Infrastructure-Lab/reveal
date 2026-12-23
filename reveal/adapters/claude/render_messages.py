"""Message-level renderers for the Claude adapter."""
import json
from types import MappingProxyType
from typing import Any, Mapping, Optional

from ...utils.match_terms import term_label
from .analysis.agents import AGENT_TOOLS


def _full_output(result):
    return bool(result.get('full'))


# What a view reads when its caller hands it no display settings (a test, a library call).
NO_DISPLAY: Mapping[str, Any] = MappingProxyType({})


def takes_display(render):
    """Mark a view renderer that reads the request's display settings (``display``, from
    ``ClaudeRenderer.display_of``), which the answer does not carry (BACK-2996)."""
    render.takes_display = True
    return render


def _tool_summary(name: str, inp: dict) -> str:
    """One-line summary of a tool call: ToolName → key param."""
    if name in ('Write', 'Edit', 'Read', 'NotebookEdit'):
        fp = inp.get('file_path') or inp.get('notebook_path', '')
        return f"{name} → {fp.split('/')[-1] or fp}" if fp else name
    if name == 'Bash':
        cmd = inp.get('command', '')
        return f"Bash → {cmd[:60]}" if cmd else 'Bash'
    if name in AGENT_TOOLS:
        prompt = inp.get('prompt') or inp.get('description', '')
        return f"{name} → {prompt[:60]}" if prompt else name
    if name in ('Glob', 'Grep'):
        pat = inp.get('pattern', '')
        return f"{name} → {pat[:40]}" if pat else name
    return name


def _parse_assistant_blocks(blocks: list):
    """Parse content blocks into (text, tool_names, tool_summaries, has_thinking)."""
    text_parts = []
    tool_names = []
    tool_summaries = []
    has_thinking = False
    for block in blocks:
        if not isinstance(block, dict):
            continue
        btype = block.get('type', '')
        if btype == 'text':
            text_parts.append(block.get('text', ''))
        elif btype == 'tool_use':
            name = block.get('name', '?')
            inp = block.get('input', {})
            tool_names.append(name)
            tool_summaries.append(_tool_summary(name, inp))
        elif btype == 'thinking':
            has_thinking = True
    return '\n'.join(text_parts).strip(), tool_names, tool_summaries, has_thinking


def _format_tool_params(name: str, inp: dict, max_chars: Optional[int] = 120) -> list:
    """Return a list of key=value strings for the most useful tool params.

    max_chars: None = no truncation; int = truncate Bash/Agent preview at that length.
    """
    lines = []
    if name in ('Write', 'Edit', 'Read', 'NotebookEdit'):
        fp = inp.get('file_path') or inp.get('notebook_path', '')
        if fp:
            lines.append(f"  file_path: {fp}")
        if name == 'Write':
            content = inp.get('content', '')
            if content:
                lines.append(f"  content: ({len(content):,} chars)")
        elif name == 'Edit':
            old = inp.get('old_string', '')
            new = inp.get('new_string', '')
            if old or new:
                lines.append(f"  old→new: ({len(old):,} → {len(new):,} chars)")
    elif name == 'Bash':
        cmd = inp.get('command', '')
        if cmd:
            if max_chars is not None and len(cmd) > max_chars:
                lines.append(f"  command: {cmd[:max_chars]}...")
            else:
                lines.append(f"  command: {cmd}")
    elif name in AGENT_TOOLS:
        prompt = inp.get('prompt') or inp.get('description', '')
        if prompt:
            if max_chars is not None and len(prompt) > max_chars:
                lines.append(f"  prompt: {prompt[:max_chars]}...")
            else:
                lines.append(f"  prompt: {prompt}")
    elif name in ('Glob', 'Grep'):
        pat = inp.get('pattern', '')
        if pat:
            lines.append(f"  pattern: {pat}")
        path = inp.get('path', '')
        if path:
            lines.append(f"  path: {path}")
    return lines


def _render_raw_block(block: dict, max_chars: Optional[int] = 500) -> None:
    """Print one content block from a raw message (text, tool_use, thinking, etc.).

    max_chars: None = no truncation; int = truncate previews at that many chars.
    """
    btype = block.get('type', '?')
    if btype == 'text':
        print(block.get('text', ''))
    elif btype == 'tool_use':
        name = block.get('name', '?')
        inp = block.get('input', {})
        print(f"[tool_use: {name}]")
        for line in _format_tool_params(name, inp, max_chars=max_chars):
            print(line)
    elif btype == 'tool_result':
        content = block.get('content', '')
        if isinstance(content, list):
            text = '\n'.join(b.get('text', '') for b in content
                             if isinstance(b, dict) and b.get('type') == 'text')
        else:
            text = str(content) if content else ''
        if text:
            if max_chars is not None and len(text) > max_chars:
                print(f"[tool_result]\n{text[:max_chars]}")
                print(f"  ... ({len(text) - max_chars:,} more chars)")
            else:
                print(f"[tool_result]\n{text}")
        else:
            print("[tool_result: (empty)]")
    elif btype == 'thinking':
        thinking = block.get('thinking', '')
        if max_chars is not None and len(thinking) > max_chars:
            print(f"[thinking: {thinking[:max_chars]}...]")
        else:
            print(f"[thinking: {thinking}]")
    else:
        print(f"[{btype}]")


@takes_display
def _render_claude_tool_calls(result: dict, display: Mapping[str, Any] = NO_DISPLAY) -> None:
    """Render tool calls with clear command display for Bash."""
    tool_name = result.get('tool_name', 'unknown')
    call_count = result.get('call_count', 0)
    session = result.get('session', 'unknown')

    verbose = _full_output(result)
    explicit_max = display.get('max_snippet_chars', None)
    if verbose:
        cmd_limit = None
    elif explicit_max is not None:
        cmd_limit = explicit_max
    else:
        cmd_limit = 100

    print(f"Tool: {tool_name} ({call_count} calls)")
    print(f"Session: {session}")
    print()

    calls = result.get('calls', [])
    for i, call in enumerate(calls, 1):
        inp = call.get('input', {})

        if tool_name == 'Bash':
            cmd = inp.get('command', '?')
            desc = inp.get('description', '')
            if cmd_limit is not None and len(cmd) > cmd_limit:
                display_cmd = cmd[:cmd_limit]
                truncation = f"\n        ... ({len(cmd)} chars — use --detail full or --max-snippet-chars {len(cmd)} for full)"
            else:
                display_cmd = cmd
                truncation = ""
            if desc:
                print(f"[{i:3}] {desc}")
                print(f"      $ {display_cmd}{truncation}")
            else:
                print(f"[{i:3}] $ {display_cmd}{truncation}")
        elif tool_name == 'Read':
            path = inp.get('file_path', '?')
            print(f"[{i:3}] {path}")
        elif tool_name == 'Edit':
            path = inp.get('file_path', '?')
            print(f"[{i:3}] {path}")
        elif tool_name == 'Write':
            path = inp.get('file_path', '?')
            print(f"[{i:3}] {path}")
        elif tool_name == 'Grep':
            pattern = inp.get('pattern', '?')
            path = inp.get('path', '.')
            print(f"[{i:3}] '{pattern}' in {path}")
        elif tool_name == 'Glob':
            pattern = inp.get('pattern', '?')
            print(f"[{i:3}] {pattern}")
        else:
            preview = ', '.join(f"{k}={str(v)[:30]}" for k, v in list(inp.items())[:3])
            print(f"[{i:3}] {preview}")


def _render_claude_tool_summary(result: dict) -> None:
    """Render tool usage summary."""
    session = result.get('session', 'unknown')
    total = result.get('total_calls', 0)

    print(f"Tool Summary: {session}")
    print(f"Total Calls: {total}")
    print()

    tools = result.get('tools', {})
    details = result.get('details', {})
    for tool, stats in sorted(tools.items(), key=lambda x: -x[1].get('count', 0)):
        count = stats.get('count', 0)
        success_rate = stats.get('success_rate', 'N/A')
        print(f"  {tool}: {count} calls ({success_rate} success)")
        tool_details = [d.get('detail') for d in details.get(tool, []) if d.get('detail')]
        limit = 8
        for d in tool_details[:limit]:
            print(f"    {d}")
        if len(tool_details) > limit:
            print(f"    ...and {len(tool_details) - limit} more")
        if tool_details:
            print()


def thinking_tokens_label(result: Mapping[str, Any]) -> str:
    """A session's thinking tokens with what the figure rests on (``thinking_tokens_basis``)."""
    tokens = f"{result.get('thinking_tokens') or 0:,} tokens"
    return {'estimated': f'~{tokens}, estimated from the text', 'mixed': f'~{tokens}, partly estimated',
            'partial': f'at least {tokens}; some blocks record neither text nor a count',
            'unavailable': 'tokens not recorded'}.get(str(result.get('thinking_tokens_basis')), tokens)


def _render_claude_thinking(result: dict) -> None:
    """Render thinking blocks with actual content text."""
    session = result.get('session', 'unknown')
    count = result.get('thinking_block_count', 0)
    total_tokens = thinking_tokens_label(result)

    without_text = result.get('blocks_without_text', 0)
    print(f"Thinking: {session}")
    if without_text and without_text < count:
        print(f"Blocks: {count - without_text} with text, {without_text} without (content not stored) | {total_tokens}")
    else:
        print(f"Blocks: {count} | {total_tokens}")
    print()

    blocks = result.get('blocks', [])
    all_empty = all(not block.get('content', '').strip() for block in blocks)
    if all_empty and blocks:
        print(f"{count} thinking blocks — content unavailable (encrypted)")
        return

    for i, block in enumerate(blocks, 1):
        msg_idx = block.get('message_index', '?')
        char_count = block.get('char_count', 0)
        ts = (block.get('timestamp') or '')[:16].replace('T', ' ')
        content = block.get('content', '')

        if not content.strip():
            continue

        print(f"[{i}] Message {msg_idx}  {ts}  ({char_count} chars)")
        print('─' * 60)
        if len(content) > 800:
            print(content[:800])
            print(f"  ... ({char_count - 800} more chars, use --format=json for full text)")
        else:
            print(content)
        print()


def _user_content_summary(blocks):
    text_parts = []
    tool_result_count = 0
    for block in blocks:
        if not isinstance(block, dict):
            continue
        btype = block.get('type', '')
        if btype == 'text':
            text_parts.append(block.get('text', ''))
        elif btype == 'tool_result':
            tool_result_count += 1
    return '\n'.join(text_parts).strip(), tool_result_count


def _render_full_user_content(blocks):
    for block in blocks:
        if isinstance(block, dict):
            _render_raw_block(block, max_chars=None)
    print()


def _render_claude_user_messages(result: dict) -> None:
    """Render user messages: first message as full text (the prompt), rest compact."""
    session = result.get('session', 'unknown')
    count = result.get('message_count', 0)

    print(f"User Messages: {session} ({count} total)")
    if 'hint' in result:
        print(f"Note: {result['hint']}")
    print()

    for i, msg in enumerate(result.get('messages', [])):
        msg_idx = msg.get('message_index', '?')
        ts = (msg.get('timestamp') or '')[:16].replace('T', ' ')
        blocks = msg.get('content', [])

        text, tool_result_count = _user_content_summary(blocks)

        print(f"[msg {msg_idx}] {ts}")
        if result.get('full') is True:
            _render_full_user_content(blocks)
            continue

        if text:
            limit = 1200 if i == 0 else 300
            if len(text) > limit:
                print(text[:limit])
                print(f"  ... ({len(text) - limit} more chars)")
            else:
                print(text)

        if tool_result_count:
            print(f"  [{tool_result_count} tool result(s)]")

        if not text and not tool_result_count:
            print("  [no text content]")

        print()


def _render_claude_user_prompts(result: dict) -> None:
    """Render human-typed prompts only (tool-result wrapper messages excluded)."""
    session = result.get('session', 'unknown')
    count = result.get('message_count', 0)

    print(f"User Prompts: {session} ({count} total)")
    print()

    for i, msg in enumerate(result.get('messages', [])):
        msg_idx = msg.get('message_index', '?')
        ts = (msg.get('timestamp') or '')[:16].replace('T', ' ')
        blocks = msg.get('content', [])

        text_parts = [b.get('text', '') for b in blocks
                      if isinstance(b, dict) and b.get('type') == 'text']
        text = '\n'.join(text_parts).strip()

        print(f"[msg {msg_idx}] {ts}")
        if text:
            limit = 1200 if i == 0 else 300
            if len(text) > limit:
                print(text[:limit])
                print(f"  ... ({len(text) - limit} more chars)")
            else:
                print(text)
        else:
            print("  [no text content]")
        print()


def _render_claude_assistant_messages(result: dict) -> None:
    """Render assistant messages: text blocks only (skip thinking/tool_use)."""
    session = result.get('session', 'unknown')
    count = result.get('message_count', 0)
    full = result.get('full', False)

    print(f"Assistant Messages: {session} ({count} total)")
    print()

    for msg in result.get('messages', []):
        msg_idx = msg.get('message_index', '?')
        ts = (msg.get('timestamp') or '')[:16].replace('T', ' ')
        text, tool_names, tool_summaries, has_thinking = _parse_assistant_blocks(
            msg.get('content', [])
        )

        if not text and not tool_names and not has_thinking:
            continue

        meta_parts = []
        if has_thinking:
            meta_parts.append('thinking')
        if tool_names:
            meta_parts.append(f"tools: {', '.join(tool_names)}")
        meta = f"  [{', '.join(meta_parts)}]" if meta_parts else ''

        print(f"[msg {msg_idx}] {ts}{meta}")

        if text:
            if not full and len(text) > 600:
                print(text[:600])
                print(f"  ... ({len(text) - 600} more chars, use /message/{msg_idx} or --detail full for full text)")
            else:
                print(text)
        elif tool_summaries:
            for summary in tool_summaries:
                print(f"  {summary}")

        print()


@takes_display
def _render_claude_message(result: dict, display: Mapping[str, Any] = NO_DISPLAY) -> None:
    """Render a single message by index."""
    session = result.get('session', 'unknown')
    msg_idx = result.get('message_index', '?')
    role = result.get('message_type', '?')
    ts = (result.get('timestamp') or '')[:16].replace('T', ' ')

    if 'error' in result:
        return

    turn = result.get('turn')
    turn_suffix = f" (turn {turn})" if turn is not None else ''
    print(f"Message {msg_idx}{turn_suffix}: {session}")
    print(f"Role: {role}  |  {ts}")
    print()

    verbose = _full_output(result)
    explicit_max = display.get('max_snippet_chars', None)
    if verbose:
        block_max = None  # no truncation
    elif explicit_max is not None:
        block_max = explicit_max
    else:
        block_max = 500  # default

    text = result.get('text', '')
    if text:
        print(text)
    else:
        msg = result.get('message', {})
        content = msg.get('content', [])
        if isinstance(content, list):
            for block in (b for b in content if isinstance(b, dict)):
                _render_raw_block(block, max_chars=block_max)
        elif isinstance(content, str):
            print(content)

    if 'hint' in result:
        print(f"\nNote: {result['hint']}")


def _render_truncated_text(text: str, full: bool, msg_idx: object) -> None:
    if not full and len(text) > 600:
        print(text[:600])
        print(f"  ... ({len(text) - 600} more chars — use --detail full or /message/{msg_idx} for full text)")
    else:
        print(text)


def _render_assistant_message(content: list, full: bool, msg_idx: object) -> None:
    text, tool_names, tool_summaries, has_thinking = _parse_assistant_blocks(content)
    meta_parts = []
    if has_thinking:
        meta_parts.append('thinking')
    if tool_names:
        meta_parts.append(f"tools: {', '.join(tool_names)}")
    if meta_parts:
        print(f"  [{', '.join(meta_parts)}]")
    if text:
        _render_truncated_text(text, full, msg_idx)
    elif tool_summaries:
        for summary in tool_summaries:
            print(f"  {summary}")


def _render_user_message(content: list, full: bool, msg_idx: object) -> None:
    text_parts = []
    tool_result_count = 0
    for block in content:
        if not isinstance(block, dict):
            continue
        btype = block.get('type', '')
        if btype == 'text':
            text_parts.append(block.get('text', ''))
        elif btype == 'tool_result':
            tool_result_count += 1
    text = '\n'.join(text_parts).strip()
    if text:
        _render_truncated_text(text, full, msg_idx)
    if tool_result_count:
        print(f"  [{tool_result_count} tool result(s)]")
    if not text and not tool_result_count:
        print("  [no text content]")


@takes_display
def _render_claude_message_range(result: dict, display: Mapping[str, Any] = NO_DISPLAY) -> None:
    """Render interleaved user+assistant messages (range slice)."""
    session = result.get('session', 'unknown')
    displayed = result.get('displayed', len(result.get('messages', [])))
    filtered_from = result.get('filtered_from')
    full = result.get('full', False)

    rng = display.get('range')
    if rng:
        start, end = rng
        end_str = str(end) if end is not None else 'end'
        header = f"Messages {start}–{end_str}: {session} ({displayed} shown"
    else:
        header = f"Messages: {session} ({displayed} shown"
    if filtered_from:
        header += f" of {filtered_from} total"
    header += ")"
    print(header)
    print()

    for msg in result.get('messages', []):
        turn = msg.get('turn', '?')
        msg_idx = msg.get('message_index', '?')
        role = msg.get('role', '?')
        print(f"[turn {turn} / msg {msg_idx} | {role} | {msg.get('timestamp', '')}]")
        if role == 'assistant':
            _render_assistant_message(msg.get('content', []), full, msg_idx)
        else:
            _render_user_message(msg.get('content', []), full, msg_idx)
        print()


def _render_claude_filtered_results(result: dict) -> None:
    """Render filtered results (composite queries)."""
    session = result.get('session', 'unknown')
    raw_query = result.get('query', '')
    query = (json.dumps(raw_query, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
             if isinstance(raw_query, dict) else raw_query)
    filters = result.get('filters_applied', [])
    count = result.get('result_count', 0)

    print(f"Filtered Results: {session}")
    print(f"Query: {query}")
    print(f"Filters: {', '.join(filters)}")
    print(f"Matches: {count}")
    print()

    results = result.get('results', [])
    for i, item in enumerate(results[:25], 1):
        msg_idx = item.get('message_index', '?')
        tool = item.get('tool_name', 'unknown')
        is_error = item.get('is_error', False)
        content = item.get('content', '')

        status = '❌' if is_error else '✓'

        first_line = content.split('\n')[0][:60]
        print(f"[{i:3}] {status} Message {msg_idx} | {tool}")
        if first_line:
            print(f"      {first_line}")
        print()

    if len(results) > 25:
        print(f"  ... and {len(results) - 25} more results")


@takes_display
def _render_claude_messages(result: dict, display: Mapping[str, Any] = NO_DISPLAY) -> None:
    """Render assistant narrative turns (text only, no tool calls)."""
    session = result.get('session', 'unknown')
    total = result.get('total_turns', 0)
    search = term_label(result.get('search'))

    verbose = result.get('full', False)
    max_chars = display.get('max_snippet_chars', None)
    if verbose:
        truncate_at = None
    elif max_chars is not None:
        truncate_at = max_chars
    else:
        truncate_at = 600

    header = f"Messages: {session} ({total} assistant turns"
    if search:
        header += f', filtered by "{search}"'
    header += ")"
    print(header)
    print()

    messages = result.get('messages', [])
    for msg in messages:
        turn = msg.get('turn', '?')
        msg_idx = msg.get('message_index', '?')
        ts = msg.get('timestamp', '')
        text = msg.get('text', '')
        char_count = msg.get('char_count', len(text))

        print(f"[turn {turn} / msg {msg_idx}] {ts}")
        if truncate_at is not None and char_count > truncate_at:
            print(text[:truncate_at])
            print(f"  ... ({char_count - truncate_at} more chars — use --detail full or --max-snippet-chars {char_count})")
        else:
            print(text)
        print()


def _render_claude_timeline(result: dict) -> None:
    """Render chronological conversation timeline."""
    session = result.get('session', 'unknown')
    event_count = result.get('event_count', 0)

    print(f"Timeline: {session} ({event_count} events)")
    print()

    _TYPE_LABELS = {
        'tool_call': 'TOOL  ',
        'tool_result': 'RESULT',
        'assistant_message': 'ASST  ',
        'user_message': 'USER  ',
        'thinking': 'THINK ',
    }

    for i, event in enumerate(result.get('timeline', []), 1):
        event_type = event.get('event_type', 'unknown')
        label = _TYPE_LABELS.get(event_type, event_type[:6].upper().ljust(6))
        ts = (event.get('timestamp') or '')[:16].replace('T', ' ')
        idx = event.get('index', '?')

        if event_type == 'tool_call':
            tool = event.get('tool_name', '?')
            print(f"[{i:3}] {label}  msg={idx}  {ts}  {tool}")
        elif event_type == 'tool_result':
            tool = event.get('tool_name', '?')
            status = 'ok' if not event.get('is_error') else 'err'
            preview = (event.get('content_preview') or '')[:60]
            print(f"[{i:3}] {label}  msg={idx}  {ts}  {tool} [{status}]  {preview}")
        elif event_type == 'thinking':
            tokens = event.get('tokens_approx', 0)
            print(f"[{i:3}] {label}  msg={idx}  {ts}  ~{tokens} tokens")
        else:
            preview = (event.get('content_preview') or '')[:80]
            print(f"[{i:3}] {label}  msg={idx}  {ts}  {preview}")


def _render_claude_digest(result: dict) -> None:
    """Render the composed overview + prompts + assistant-narrative digest."""
    session = result.get('session', 'unknown')
    title = result.get('title')

    print(f"Digest: {session}" + (f" — {title}" if title else ''))
    print(f"Duration: {result.get('duration', '?')}  |  "
          f"{result.get('message_count', 0)} messages  |  "
          f"{result.get('files_touched_count', 0)} files touched")
    print()

    print(f"--- Prompts ({result.get('prompt_count', 0)}) ---")
    for msg in result.get('prompts', []):
        msg_idx = msg.get('message_index', '?')
        ts = (msg.get('timestamp') or '')[:16].replace('T', ' ')
        text_parts = [b.get('text', '') for b in msg.get('content', [])
                      if isinstance(b, dict) and b.get('type') == 'text']
        text = '\n'.join(text_parts).strip()
        print(f"[msg {msg_idx}] {ts}")
        if len(text) > 500:
            print(text[:500])
            print(f"  ... ({len(text) - 500} more chars, use /message/{msg_idx} for full text)")
        else:
            print(text)
        print()

    print(f"--- Assistant narrative ({result.get('narrative_turn_count', 0)} turns) ---")
    for turn in result.get('assistant_narrative', []):
        msg_idx = turn.get('message_index', '?')
        ts = turn.get('timestamp', '')
        text = turn.get('text', '')
        print(f"[msg {msg_idx}] {ts}")
        if len(text) > 500:
            print(text[:500])
            print(f"  ... ({len(text) - 500} more chars, use /message/{msg_idx} for full text)")
        else:
            print(text)
        print()


def _render_claude_exchanges(result: dict) -> None:
    """Render prompt → final-answer pairs."""
    session = result.get('session', 'unknown')
    count = result.get('exchange_count', 0)
    full = result.get('full', False)

    print(f"Exchanges: {session} ({count} total)")
    print()

    for ex in result.get('exchanges', []):
        msg_idx = ex.get('message_index', '?')
        ts = (ex.get('timestamp') or '')[:16].replace('T', ' ')
        prompt = (ex.get('prompt') or '').strip()

        print(f"[msg {msg_idx}] {ts}")
        print(f"Q: {prompt[:300]}{'...' if len(prompt) > 300 else ''}")

        answer = ex.get('answer')
        answer_idx = ex.get('answer_message_index', '?')
        if answer is None:
            print("A: [no text answer found before the next prompt]")
        else:
            limit = None if full else 600
            if limit and len(answer) > limit:
                print(f"A: {answer[:limit]}")
                print(f"  ... ({len(answer) - limit} more chars, use /message/{answer_idx} for full text)")
            else:
                print(f"A: {answer}")
        print()
