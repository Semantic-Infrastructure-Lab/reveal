"""Ranking for ``reveal help://search --match TEXT`` (BACK-3028).

A reader asks in their own words ("find the direct callers of load in src"), not in the words a guide happens to use,
so a page is found by how much of the question's *meaning* it covers rather than by containing every word:

- filler words are dropped, and each remaining word is cut to a stem (callers -> call), which
  matches any word starting with it (``call`` matches calls, callers, callees); a two-letter word (ci, go, db, js) is
  a name, so it is kept and matches that whole word only (BACK-3308);
- a small word (a single letter, a path's two-letter extension, ``up``) is dropped beside any other word, and searched
  as typed when the query holds nothing else (``c``, ``.js``);
- a rare word counts for more than a common one (inverse document frequency over the searched units);
- a unit is one section of a guide, an adapter's name and description, or one task's recipes with their commands, so
  words on neighbouring lines of a section match together;
- a unit is a hit when it covers at least half of the question's weight; a word that matches the page's own name or
  its one-line description ranks it higher, so an exact name still ranks first as it always did.

Pure functions over plain records: no I/O, no adapter imports.
"""

import math
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Sequence

from ..utils.lines import split_lines

# Words a question carries that say nothing about which page answers it.
STOP_WORDS = frozenset('''
a an the and or but of to in on at by for from with without into onto over under about than then that this these those
is are was were be been being it its as so if not no do does did done can could should would will may might must
i me my we our you your they their them he she his her
how what which who whom whose where when why
show find list give get read see look tell display print want need use using just only all any each every some
please also more most other same such there here
'''.split())
# Filler too, but short enough to be a name when it is all the reader typed.
_SMALL_WORDS = frozenset('up us am ok vs'.split())
_SUFFIXES = ('ers', 'ees', 'ing', 'ies', 'es', 'ed', 'er', 'ee', 's')
_WORD = re.compile(r'[a-z0-9]+')
MIN_COVERAGE = 0.5
LENGTH_WEIGHT = 0.15
NAME_BONUS = 1.5  # a question word that names the page (calls, json) is the strongest signal there is
META_WEIGHT = 1.0  # a word in the page's one-line description says what the page is for


def stems(text: str) -> List[str]:
    """The words of *text* that carry meaning, each cut to a stem, in order and without repeats; its small words when
    it has no other."""
    found: List[str] = []
    small: List[str] = []
    lowered = text.lower()
    for match in _WORD.finditer(lowered):
        word = match.group()
        if word in STOP_WORDS:
            continue
        # The extension of a path in the question (src/app.py) names no topic.
        extension = len(word) == 2 and lowered[match.start() - 1:match.start()] == '.'
        if len(word) < 2 or extension or word in _SMALL_WORDS:
            small.append(word)
            continue
        stem = next((word[:-len(suffix)] for suffix in _SUFFIXES
                     if word.endswith(suffix) and len(word) - len(suffix) >= 4), word)
        if stem not in found:
            found.append(stem)
    return found or list(dict.fromkeys(small))


@dataclass(frozen=True)
class Unit:
    """One searchable piece of a help page. *hit* is the answer row it produces (its ``command`` names the page);
    *name* and *meta* are the page's own name and one-line description; *body* is the piece's text."""
    hit: Dict[str, Any]
    name: str
    meta: str = ''
    body: str = ''
    snippet: str = ''
    priority: int = 9
    _text: str = field(init=False, repr=False, compare=False, default='')

    def __post_init__(self) -> None:
        object.__setattr__(self, '_text', f'{self.name}\n{self.meta}\n{self.body}'.lower())


def _patterns(query_stems: Sequence[str]) -> Dict[str, 're.Pattern[str]']:
    # A stem this short is a name (ci, go, c): as a prefix it would match most of the language (good, got, going).
    return {stem: re.compile(r'\b' + re.escape(stem) + (r'\b' if len(stem) < 3 else '')) for stem in query_stems}


def _weights(units: Sequence[Unit], patterns: Dict[str, 're.Pattern[str]']) -> Dict[str, float]:
    """Inverse document frequency: a stem found in few units weighs more. A stem found in no unit is dropped: it is
    a name from the reader's code (``serve``, ``storage``) or a word the help never uses, and no page can cover it."""
    total = len(units)
    counts = {stem: sum(1 for unit in units if pattern.search(unit._text)) for stem, pattern in patterns.items()}
    return {stem: math.log((total + 1) / (count + 1)) + 1 for stem, count in counts.items() if count}


def _share(text: str, patterns: Dict[str, 're.Pattern[str]'], weights: Dict[str, float], total: float) -> float:
    lowered = text.lower()
    return sum(weights[stem] for stem, pattern in patterns.items() if pattern.search(lowered)) / total


def _snippet(unit: Unit, patterns: Dict[str, 're.Pattern[str]'], weights: Dict[str, float]) -> str:
    """The unit's line that holds its rarest matched word (its own snippet when its name or description matched)."""
    if unit.snippet and _share(f'{unit.name} {unit.meta}', patterns, weights, 1.0) > 0:
        return unit.snippet
    for stem in sorted(patterns, key=lambda s: -weights[s]):
        for line in split_lines(unit.body):
            if patterns[stem].search(line.lower()) and line.strip():
                return line.strip().lstrip('#').strip()
    return unit.snippet or unit.meta or unit.name


def rank(units: Sequence[Unit], query: str) -> List[Dict[str, Any]]:
    """The hits for *query*, best first, one per page (its best unit). A query with no meaningful word matches
    nothing; a unit covering less than ``MIN_COVERAGE`` of the query's weight is not a hit."""
    query_stems = stems(query)
    if not query_stems or not units:
        return []
    patterns = _patterns(query_stems)
    weights = _weights(units, patterns)
    patterns = {stem: pattern for stem, pattern in patterns.items() if stem in weights}
    total = sum(weights.values())
    if not total:
        return []
    average = sum(len(unit._text) for unit in units) / len(units)
    best: Dict[str, tuple] = {}
    for order, unit in enumerate(units):
        coverage = _share(unit._text, patterns, weights, total)
        if coverage < MIN_COVERAGE:
            continue
        named = any(pattern.search(unit.name.lower()) for pattern in patterns.values())
        # A long section matches more words by chance (a hub page that mentions everything): its coverage counts
        # for less in the ranking, as BM25 normalizes length; the threshold above still reads the plain coverage.
        length = min(1.0, 1 / (1 - LENGTH_WEIGHT + LENGTH_WEIGHT * len(unit._text) / average))
        score = coverage * length + NAME_BONUS * named + META_WEIGHT * _share(unit.meta, patterns, weights, total)
        key = (-round(score, 6), unit.priority, order)
        command = unit.hit['command']
        if command not in best or key < best[command][0]:
            best[command] = (key, unit)
    ranked = sorted(best.values(), key=lambda entry: entry[0])
    return [{**unit.hit, 'snippet': _snippet(unit, patterns, weights)[:200]} for _, unit in ranked]
