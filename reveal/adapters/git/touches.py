"""Which commits touch a path: the one rule behind history, the timeline, ownership and churn (BACK-3343).

It is ``git log -- PATH``'s (git-log(1), "History Simplification"). A commit touches the path when the path's tree
entry differs from its parent's, absent being a state like any other, so a deletion counts. A merge that has the path
exactly as one parent has it did not touch it, and only that parent is read further. ``full`` is ``--full-history``:
every side is read, and a merge counts when it differs from any parent.
"""

from dataclasses import dataclass
from typing import Any, Callable, Dict, FrozenSet, List, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    import pygit2

# (commit, its parent or None) -> the paths that differ between the two
Changes = Callable[['pygit2.Commit', Optional['pygit2.Commit']], FrozenSet[str]]

_NOTHING: FrozenSet[str] = frozenset()


@dataclass(frozen=True)
class _Followed:
    """The paths a commit is read for: ``names``, or with ``rest`` every path but those."""
    names: FrozenSet[str] = _NOTHING
    rest: bool = False

    def __bool__(self) -> bool:
        return self.rest or bool(self.names)

    def among(self, paths: FrozenSet[str]) -> FrozenSet[str]:
        return paths - self.names if self.rest else paths & self.names

    def without(self, paths: FrozenSet[str]) -> '_Followed':
        return _Followed(self.names | paths if self.rest else self.names - paths, self.rest)

    def plus(self, other: '_Followed') -> '_Followed':
        if self.rest and other.rest:
            return _Followed(self.names & other.names, True)
        if self.rest or other.rest:
            most, few = (self, other) if self.rest else (other, self)
            return _Followed(most.names - few.names, True)
        return _Followed(self.names | other.names)


class TouchedPaths:
    """The paths each commit of one walk touched. Ask for every commit, children before parents (``history_sort``),
    starting at the walk's start: what a merge says decides which of its parents' commits count."""

    def __init__(self, changes: Changes, *, full: bool = False) -> None:
        self._changes = changes
        self._full = full
        self._followed: Optional[Dict[Any, _Followed]] = None  # by commit id, for the commits still to come

    def __call__(self, commit: 'pygit2.Commit') -> FrozenSet[str]:
        parents = commit.parents
        if self._full:
            sides: List[Optional['pygit2.Commit']] = [*parents] or [None]
            return _NOTHING.union(*(self._changes(commit, parent) for parent in sides))
        followed = self._take(commit)
        if not followed:
            return _NOTHING
        if len(parents) > 1:
            return self._merge(commit, parents, followed)
        for parent in parents:
            self._follow(parent, followed)
        return followed.among(self._changes(commit, parents[0] if parents else None))

    def pass_over(self, commit: 'pygit2.Commit') -> None:
        """A commit whose own paths nobody asked for. Only a merge has to be compared to know what is read below it."""
        if self._full:
            return
        if len(commit.parents) > 1:
            self(commit)
            return
        followed = self._take(commit)
        for parent in commit.parents:
            self._follow(parent, followed)

    def _merge(self, commit, parents, followed: _Followed) -> FrozenSet[str]:
        """Each path goes on with the first parent that has it as the merge does; one no parent has so was touched,
        and goes on with them all."""
        differing = followed
        for parent in parents:
            changed = differing.among(self._changes(commit, parent))
            self._follow(parent, differing.without(changed))
            differing = _Followed(changed)
            if not changed:
                return _NOTHING
        for parent in parents:
            self._follow(parent, differing)
        return differing.names

    def _take(self, commit) -> _Followed:
        if self._followed is None:  # the walk's start
            self._followed = {}
            return _Followed(rest=True)
        return self._followed.pop(commit.id, _Followed())

    def _follow(self, parent, paths: _Followed) -> None:
        if paths and self._followed is not None:
            known = self._followed.get(parent.id)
            self._followed[parent.id] = paths if known is None else known.plus(paths)


def path_touches(path: Optional[str], element_text: Optional[Callable[['pygit2.Commit'], Optional[str]]] = None,
                 *, full: bool = False) -> TouchedPaths:
    """The touches of one file or directory, or with ``element_text`` (an element's text at a commit, None when it is
    not there) of one element of a file. No path is the whole repository, where nothing is simplified: each commit
    whose tree differs from a parent's."""
    if not path:
        return TouchedPaths(_repository_changes, full=True)
    return TouchedPaths(_element_changes(path, element_text) if element_text else _path_changes(path), full=full)


def file_changes(commit: 'pygit2.Commit', parent: Optional['pygit2.Commit']) -> FrozenSet[str]:
    """Every file that differs, for a count over all of them in one walk (churn)."""
    diff = parent.tree.diff_to_tree(commit.tree) if parent is not None else commit.tree.diff_to_tree()
    return frozenset(delta.new_file.path or delta.old_file.path for delta in diff.deltas)


def _repository_changes(commit, parent) -> FrozenSet[str]:
    return frozenset(('',)) if parent is None or commit.tree.id != parent.tree.id else _NOTHING


def _entry(commit, path: str):
    """What the tree holds at ``path``: its object and mode (a chmod is a change), None when it is not there. A tree
    that cannot be read raises pygit2.GitError: no answer is not "absent" (BACK-1059)."""
    if commit is None:
        return None
    tree = commit.tree
    try:
        entry = tree[path]
    except KeyError:
        return None
    return entry.id, entry.filemode


def _path_changes(path: str) -> Changes:
    changed = frozenset((path,))

    def changes(commit, parent):
        return changed if _entry(commit, path) != _entry(parent, path) else _NOTHING
    return changes


def _element_changes(path: str, element_text: Callable[['pygit2.Commit'], Optional[str]]) -> Changes:
    """The element's own text is its state; each version of the file is parsed once."""
    changed = frozenset((path,))
    texts: Dict[Any, Optional[str]] = {None: None}

    def text(commit, entry):
        blob = entry and entry[0]
        if blob not in texts:
            texts[blob] = element_text(commit)
        return texts[blob]

    def changes(commit, parent):
        now, before = _entry(commit, path), _entry(parent, path)
        return changed if now != before and text(commit, now) != text(parent, before) else _NOTHING
    return changes
