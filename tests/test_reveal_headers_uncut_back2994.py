"""`reveal reveal:// --max-items N` section headers count the uncut lists (BACK-2994).

The headers printed the cut count (``Analyzers (1):``) while the truncation notes said 37; a header counts the list it
heads, before the cut (COMMAND_MODEL "Caps", BACK-2988).
"""
import json
import re

from conftest import _run_reveal_direct as run


def test_headers_count_the_uncut_lists():
    whole = json.loads(run('reveal://', '--format', 'json').stdout)
    totals = {name: len(whole[name]) for name in ('analyzers', 'adapters', 'rules')}
    assert all(total > 1 for total in totals.values())
    shown = run('reveal://', '--max-items', '1')
    assert shown.returncode == 0, shown.stderr
    headers = dict(re.findall(r'^(Analyzers|Adapters|Rules) \((\d+)\):', shown.stdout, re.M))
    assert headers == {'Analyzers': str(totals['analyzers']), 'Adapters': str(totals['adapters']),
                       'Rules': str(totals['rules'])}, shown.stdout[:400]


def test_uncut_headers_are_unchanged():
    whole = json.loads(run('reveal://', '--format', 'json').stdout)
    shown = run('reveal://').stdout
    assert f"Analyzers ({len(whole['analyzers'])}):" in shown
