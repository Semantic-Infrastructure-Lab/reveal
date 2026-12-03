"""BACK-1489: a callee name written over several lines prints on one line, without its comments."""
import pytest

from reveal.registry import get_analyzer

CHAINS = {
    'a.js': "function run(l) {\n  return l.map(f)\n    // note\n    .filter(g)\n    .forEach(h);\n}\n",
    'a.ts': "function run(l) {\n  return l.map(f) /* note */\n    ?.filter(g)\n    .forEach(h);\n}\n",
    'A.java': "class A { void run(L l) {\n  l.stream()\n    // note\n    .map(x -> x + 1)\n    .filter(g);\n} }\n",
    'A.cs': "class A { void Run(L l) {\n  l.Select(f)\n    // note\n    .Where(g)\n    .ToList();\n} }\n",
    'a.kt': "fun run(l: L) {\n  l.map(f)\n    // note\n    .filter(g)\n    .forEach(h)\n}\n",
    'a.swift': "func run(l: L) {\n  l.map(f)\n    // note\n    .filter(g)\n    .forEach(h)\n}\n",
    'a.scala': "object A { def run(l: L) =\n  l.map(f)\n    // note\n    .filter(g)\n    .foreach(h)\n}\n",
    'a.rs': "fn run(s: S) {\n  s\n    // note\n    .min_depth\n    .map(f)\n    .unwrap_or(1);\n}\n",
    'a.py': "def run(l):\n    return (l.map(f)\n            # note\n            .filter(g)  # note\n            .each(h))\n",
    'a.cpp': "void run(L l) {\n  l.map(f)\n    // note\n    .filter(g)\n    ->each(h);\n}\n",
    'a.php': "<?php\nfunction run($l) {\n  $l->map('http://x')\n    // note\n    # note\n    ->filter($g)\n    ->each($h);\n}\n",
    'a.go': "package a\nfunc run(l L) {\n  l.Map(f).\n    // note\n    Filter(g).\n    Each(h)\n}\n",
}


def _calls(tmp_path, name, source):
    path = tmp_path / name
    path.write_text(source, encoding='utf-8')
    structure = get_analyzer(str(path))(str(path)).get_structure()
    return [call for f in structure.get('functions', []) for call in f.get('calls', [])]


@pytest.mark.parametrize('name', sorted(CHAINS))
def test_chain_names_hold_no_newline_or_comment(tmp_path, name):
    calls = _calls(tmp_path, name, CHAINS[name])
    assert calls, name
    assert not [c for c in calls if '\n' in c or 'note' in c or '  ' in c], calls


def test_the_chain_still_reads_as_written(tmp_path):
    assert set(_calls(tmp_path, 'a.js', CHAINS['a.js'])) == {'l.map', 'l.map(f).filter', 'l.map(f).filter(g).forEach'}


def test_a_comment_marker_inside_a_string_is_kept(tmp_path):
    assert "$l->map('http://x')->filter" in _calls(tmp_path, 'a.php', CHAINS['a.php'])
