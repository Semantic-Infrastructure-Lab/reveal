#!/usr/bin/env python3
"""Has Claude Code or Codex changed its transcript format? (BACK-3120)

    python scripts/check_agent_transcripts.py [--newest 200] [--claude DIR] [--codex DIR]

Reads the newest transcripts on this machine with the adapters' own readers and prints, per client:

- the record types the adapters do not know (``reveal/adapters/agent_formats.py``), with counts and one transcript each;
- how often a reader came back without the fact it looks for. A type table cannot see a field that moved inside a known
  record, so a rate that jumped since the last run is the other sign of a change.

Run it before a release; nothing in CI has real transcripts. It prints type names and counts, never content.
Exit: 0 every type is known, 1 an unknown type or a transcript that could not be read, 2 no transcript was found.
"""
import argparse
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from reveal.adapters.agent_formats import claude_unknown, codex_unknown  # noqa: E402
from reveal.adapters.claude.analysis import get_overview, get_session_agents  # noqa: E402
from reveal.adapters.claude.analysis.normalize import normalize_record as claude_record  # noqa: E402
from reveal.adapters.codex.analysis.messages import extract_messages  # noqa: E402
from reveal.adapters.codex.analysis.normalize import mark_inherited, normalize_record as codex_record  # noqa: E402
from reveal.adapters.codex.analysis.tools import get_shell_commands, get_tool_pairs  # noqa: E402
from reveal.utils.jsonl_records import TranscriptRecords  # noqa: E402
from reveal.utils.parallel import pool_worker_count, run_jobs  # noqa: E402

Scan = Tuple[str, 'Counter[str]', 'Counter[str]']  # path, unknown types, facts


def scan_claude(path: str) -> Scan:
    raw = list(TranscriptRecords(Path(path), replace_decode=True).records())
    unknown = Counter(label for record in raw for label, _ in claude_unknown(record))
    messages = [claude_record(record) for record in raw]
    facts: Counter[str] = Counter()
    if any(m.get('type') == 'assistant' for m in messages):
        overview = get_overview(messages, '', path, {})
        agents = get_session_agents(messages, '', {'source': path})['agents']
        facts.update({
            'sessions with a reply': 1, 'sessions without a prompt': int(not overview['user_messages']),
            'sessions whose thinking tokens are not recorded': int(overview['thinking_tokens_basis'] not in ('recorded', 'none')),
            'agent calls': len(agents), 'agents without an outcome': sum(a['status'] in ('async_launched', 'unknown') for a in agents),
            'agents without a transcript': sum('sub_agent_path' not in a for a in agents)})
    return path, unknown, facts


def scan_codex(path: str) -> Scan:
    raw = list(TranscriptRecords(Path(path), replace_decode=True).records())
    unknown = Counter(found[0] for found in map(codex_unknown, raw) if found)
    records = mark_inherited([codex_record({'timestamp': r.get('timestamp'), 'type': r.get('type'),
                                            'payload': r.get('payload', {})}) for r in raw])
    roles = Counter(turn['role'] for turn in extract_messages(records))
    pairs = get_tool_pairs(records)
    facts = Counter({
        'sessions': 1, 'sessions without a prompt (sub-agents have none)': int(not roles['user']),
        'sessions without a reply': int(not roles['agent']), 'tool calls': len(pairs),
        'tool calls without an output': sum(pair['output'] is None for pair in pairs),
        'shell commands': len(get_shell_commands(records))})
    return path, unknown, facts


def newest(paths: Iterable[Path], count: int) -> List[str]:
    return [str(p) for p in sorted((p for p in paths if p.is_file()), key=lambda p: p.stat().st_mtime, reverse=True)[:count]]


def report(client: str, scans: List[Scan]) -> int:
    """Print one client's section; the number of unknown types."""
    unknown: Counter[str] = Counter()
    example: Dict[str, str] = {}
    facts: Counter[str] = Counter()
    for path, types, found in scans:
        unknown.update(types)
        facts.update(found)
        for label in types:
            example.setdefault(label, path)
    print(f'{client}: {len(scans)} transcripts')
    for label, count in facts.items():
        print(f'  {label}: {count}')
    for label, count in unknown.most_common():
        print(f'  UNKNOWN {label}: {count}  (in {example[label]})')
    return len(unknown)


def main(argv: Any = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--newest', type=int, default=200, help='transcripts per client (default 200)')
    parser.add_argument('--claude', type=Path, default=Path.home() / '.claude' / 'projects')
    parser.add_argument('--codex', type=Path, default=Path.home() / '.codex' / 'sessions')
    args = parser.parse_args(argv)
    sources = (('Claude Code', scan_claude, newest(args.claude.glob('*/*.jsonl'), args.newest)),
               ('Codex', scan_codex, newest(args.codex.rglob('*.jsonl'), args.newest)))
    if not any(paths for _, _, paths in sources):
        print('no transcripts found')
        return 2
    unknown = 0
    unread: List[str] = []
    for client, scan, paths in sources:
        unknown += report(client, _scans(scan, paths, unread))
    if unknown:
        print(f'\n{unknown} unknown type(s): read one, teach the reader what it says, then add it to agent_formats.py')
    if unread:
        # A record shape the reader crashes on is the change this script looks for: never a pass (BACK-3483).
        print(f'\n{len(unread)} transcript(s) could not be read, so their record types were not checked')
    return 1 if unknown or unread else 0


def _scans(scan: Any, paths: List[str], unread: List[str]) -> List[Scan]:
    """One scan per transcript; one that cannot be read is named and added to ``unread``, not dropped."""
    scans = []
    for path, answer, error in run_jobs(scan, paths, pool_worker_count(6), 'transcript check'):
        if error is not None:
            print(f'  NOT READ {path}: {type(error).__name__}')
            unread.append(path)
        else:
            scans.append(answer)
    return scans


if __name__ == '__main__':
    sys.exit(main())
