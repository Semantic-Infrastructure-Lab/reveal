"""Tests for BACK-2593: code-files-only, bounded multiplicative churn hotspot scoring."""
from reveal.adapters.stats.aggregation import identify_hotspots


def _file_stat(name, *, quality=90.0, complexity=2.0, long_funcs=0, deep_nest=0, functions=1, lines=50):
    return {
        'file': name,
        'lines': {'total': lines},
        'elements': {'functions': functions},
        'complexity': {'average': complexity},
        'quality': {'score': quality, 'long_functions_count': long_funcs, 'deep_nesting_count': deep_nest},
    }


def test_docs_and_clean_files_with_high_churn_are_not_hotspots():
    """High churn on a Markdown doc or clean code file never creates a hotspot (BACK-2593)."""
    stats = [
        _file_stat('docs/AGENT_HELP.md', quality=94.5, complexity=0.0, functions=0, lines=900),
        _file_stat('docs/LOW_QUALITY.md', quality=40.0, complexity=0.0, functions=0, lines=900),
        _file_stat('src/clean.py', quality=95.0, complexity=2.0, functions=5, lines=80),
        _file_stat('src/risky.py', quality=55.0, complexity=12.0, long_funcs=1, functions=4, lines=220),
    ]
    churn = {
        'docs/AGENT_HELP.md': 500,
        'docs/LOW_QUALITY.md': 300,
        'src/clean.py': 400,
        'src/risky.py': 10,
    }
    hotspots = identify_hotspots(stats, churn_counts=churn)
    assert [h['file'] for h in hotspots] == ['src/risky.py']


def test_churn_amplifies_multiplicatively_and_is_bounded():
    """Churn amplifies existing code risk up to a 2.5x cap so extreme churn cannot swamp severe complexity."""
    mild_high_churn = _file_stat('src/mild.py', quality=60.0, complexity=4.0, functions=10)
    severe_no_churn = _file_stat('src/severe.py', quality=50.0, complexity=15.0, long_funcs=2, deep_nest=1, functions=10)

    # mild base = 1.0 -> even at 1000 commits, capped at 2.5x = 2.5
    # severe base = 2.0 + 5.0 + 10.0 + 3.0 = 20.0 -> still ranks #1
    hotspots = identify_hotspots(
        [mild_high_churn, severe_no_churn],
        churn_counts={'src/mild.py': 1000, 'src/severe.py': 0},
    )
    assert [h['file'] for h in hotspots] == ['src/severe.py', 'src/mild.py']
    assert hotspots[1]['hotspot_score'] == 2.5

    # Equal base risk: higher churn ranks above lower churn, capped at 160+ commits
    a = _file_stat('src/a.py', quality=60.0, complexity=12.0)
    b = _file_stat('src/b.py', quality=60.0, complexity=12.0)
    c = _file_stat('src/c.py', quality=60.0, complexity=12.0)
    ranked = identify_hotspots([a, b, c], churn_counts={'src/a.py': 10, 'src/b.py': 40, 'src/c.py': 500})
    assert [h['file'] for h in ranked] == ['src/c.py', 'src/b.py', 'src/a.py']
    assert ranked[0]['hotspot_score'] > ranked[1]['hotspot_score'] > ranked[2]['hotspot_score']
    # Cap check: 160 commits and 5000 commits produce the same capped multiplier
    at_160 = identify_hotspots([a], churn_counts={'src/a.py': 160})[0]['hotspot_score']
    at_5000 = identify_hotspots([a], churn_counts={'src/a.py': 5000})[0]['hotspot_score']
    assert at_160 == at_5000
