"""BACK-1610: the MCP tool count the shipped docs state must match the server.

The docs typed it four ways (five, six, ten, 5) and only MCP_SETUP.md's copy
had a test. This scans every shipped doc for "N tools" / "N MCP tools" and
checks each against the registered tools, so a new copy is covered without a
new guard. (Adapter, language and rule counts are the V013/V012/V029 rules'
job; they run on reveal:// in CI.)

Release-history lines ("- **v0.64.0** - ... (5 tools)", ROADMAP's "- ✅ ...")
record what was true then and are skipped.
"""

import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
_HISTORY_LINE = re.compile(r'^\s*- (\*\*v\d|✅)')
_WORDS = {'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7,
          'eight': 8, 'nine': 9, 'ten': 10, 'eleven': 11, 'twelve': 12}
_TOOLS = re.compile(r'\b(\d+|' + '|'.join(_WORDS) + r') (?:MCP )?tools\b', re.IGNORECASE)


def _shipped_docs():
    yield ROOT / 'README.md'
    yield ROOT / 'ROADMAP.md'
    yield from sorted((ROOT / 'reveal' / 'docs').rglob('*.md'))
    yield ROOT / 'reveal' / 'mcp_server.py'


def _stated_tool_counts():
    hits = []
    for path in _shipped_docs():
        for n, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
            if _HISTORY_LINE.match(line):
                continue
            for m in _TOOLS.finditer(line):
                word = m.group(1).lower()
                hits.append((f'{path.relative_to(ROOT).as_posix()}:{n}', _WORDS.get(word) or int(word)))
    return hits


def test_stated_mcp_tool_counts_match_the_server():
    from reveal.mcp_server import mcp
    expected = len(mcp._tool_manager._tools)
    hits = _stated_tool_counts()
    assert hits, 'no doc states the MCP tool count: the pattern matches nothing (positive control)'
    wrong = [f'{where} says {n}' for where, n in hits if n != expected]
    assert not wrong, f'reveal-mcp registers {expected} tools, but: ' + '; '.join(wrong)


# BACK-1618: the public face quotes no token-savings figure. Earlier copies (10-150x,
# then 3.9-15x, plus per-adapter 10x/50x/25-100x) measured one old build of reveal's own
# code and did not reproduce; BENCHMARKS.md now says how to measure, not what to expect.
_MULTIPLIER = re.compile(r'\b\d+(?:\.\d+)?(?:\s*[-–]\s*\d+(?:\.\d+)?)?\s*[x×](?![a-z0-9])', re.IGNORECASE)
_SAVINGS_WORD = re.compile(r'token|fewer|less than|reduction|smaller|saving|cheaper', re.IGNORECASE)


# BACK-3031: the same claim without an 'Nx': '~100 tokens vs ~5000 tokens', '~150 tokens
# instead of ~1,800'. An absolute size ('~1,500 tokens') stays allowed.
_TOKEN_COMPARISON = re.compile(
    r'~?\d[\d,]*\+?\s*tokens?\s+(?:vs\.?|versus|instead of|compared (?:to|with))\s+~?\d', re.IGNORECASE)


def _claims_savings_ratio(line):
    return bool((_MULTIPLIER.search(line) and _SAVINGS_WORD.search(line))
                or _TOKEN_COMPARISON.search(line))


def test_savings_ratio_pattern_matches_the_retired_claims():
    """Positive control: the scan would have caught every withdrawn copy."""
    for line in ('typically 3.9-15x fewer tokens', '**Savings**: **25-100x fewer tokens**',
                 'why: "50x fewer tokens, structured output"', '3.9× less than cat',
                 '(5-10x token reduction)', 'about 6x smaller',
                 'in ~100 tokens vs ~5000 tokens for the full file', '- **Token efficiency:** ~150 tokens instead of ~1,800',
                 '**Token savings**: ~70% (200 tokens vs 800 tokens)', "- 'DBA snapshot (~100 tokens vs 5000+ for raw SQL)'"):
        assert _claims_savings_ratio(line), line
    for line in ('requires Python 3.10', 'reveal file.py --format json', '~1,500 tokens',
                 'the page is ~1,500 tokens; help://quick is ~1,650 tokens'):
        assert not _claims_savings_ratio(line), line


def test_no_shipped_doc_claims_a_token_savings_ratio():
    sources = [*_shipped_docs(), *sorted((ROOT / 'reveal' / 'adapters' / 'help_data').rglob('*.yaml'))]
    hits = [f'{path.relative_to(ROOT).as_posix()}:{n}'
            for path in sources
            for n, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1)
            if _claims_savings_ratio(line) and not _HISTORY_LINE.match(line)]
    assert not hits, 'a token-savings ratio is claimed at (BACK-1618: quote none): ' + ', '.join(hits)
