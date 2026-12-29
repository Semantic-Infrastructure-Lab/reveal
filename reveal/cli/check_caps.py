"""What a check of several files leaves out of its answer: ``--limit`` (files) and ``--max-items`` (findings)."""

from dataclasses import dataclass
from typing import Optional

from ..utils.results import note_truncation


@dataclass
class CheckCaps:
    """The caps of one answer, over a directory's files or a list's: *limit* files with findings (None or 0: every one),
    then *max_items* findings in all, never per file (BACK-1181). They cut what is shown; every file and finding still
    counts in the totals and the exit code. Each view of a check (text, JSON, a sink) holds its own."""

    limit: Optional[int] = None
    max_items: Optional[int] = None
    files: int = 0  # files with findings
    hidden_files: int = 0
    hidden_issues: int = 0
    offered: int = 0  # findings of the files --limit let through
    shown: int = 0

    def admit(self, issues: int, *, incomplete: bool = False) -> bool:
        """Whether the next file, with *issues* findings, is shown. One without findings is no part of the cap, and one
        whose check is *incomplete* is evidence the answer needs."""
        if not issues:
            return True
        self.files += 1
        if incomplete or not self.limit or self.files - self.hidden_files <= self.limit:
            return True
        self.hidden_files += 1
        self.hidden_issues += issues
        return False

    def take(self, detections: list) -> list:
        """The part of *detections* that ``--max-items`` still allows; the rest is cut."""
        kept = detections if self.max_items is None else detections[:max(self.max_items - self.shown, 0)]
        self.offered += len(detections)
        self.shown += len(kept)
        return kept

    @property
    def truncated(self) -> bool:
        return self.shown < self.offered

    def note_items(self, result: dict) -> None:
        """Record the ``--max-items`` cut on *result* as every answer records one (``note_truncation``, BACK-1545): a
        ``meta.warnings`` entry, which the subcommand seam prints after a text render."""
        note_truncation(result, 'detections', self.shown, self.offered, cause='max_items')

    def note_files(self, result: dict) -> None:
        """The ``--limit`` cut, recorded the same way; the text report says it in its own words (``footer``)."""
        note_truncation(result, 'files', self.files - self.hidden_files, self.files, cause='limit',
                        hint='raise --limit N (0 shows every file)', label='files with issues')

    def footer(self) -> Optional[str]:
        """The text report's line about the files ``--limit`` left out; None when it left out none."""
        files, issues = self.hidden_files, self.hidden_issues
        if not files:
            return None
        return (f"… +{files} more file{'s' if files != 1 else ''} with {issues} issue{'s' if issues != 1 else ''} hidden "
                f"(--limit {self.limit}) — narrow with --select, or raise/disable with --limit N/--limit 0")
