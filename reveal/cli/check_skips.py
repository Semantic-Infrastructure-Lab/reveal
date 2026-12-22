"""Files a directory check leaves out because nobody edits them there: vendored, minified, generated (BACK-3111).

Their findings are not the project's to fix. Every skip is counted in the answer, and naming the file or its
folder checks it: only the path below the directory asked for is judged.
"""
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Optional

from ..checks import _is_generated_file
from ..registry import file_extension
from ..utils.path_utils import is_minified_content, is_minified_filename, is_vendor_dir

GENERATED, MINIFIED, VENDORED = 'generated', 'minified', 'vendored'
KINDS = (VENDORED, MINIFIED, GENERATED)
# Long lines mean a build artifact only here: prose and data files have them too.
_MINIFIED_CONTENT_EXTENSIONS = frozenset({'.js', '.mjs', '.cjs', '.css'})
_FOLDERS_NAMED = 3


class SkipTally(Counter[str]):
    """How many files were skipped, by kind, and the vendored folders they were in."""

    def __init__(self) -> None:
        super().__init__()
        self.folders: Counter[str] = Counter()

    def skips(self, file_path: Path, directory: Path) -> bool:
        """Count and answer whether the path alone says *file_path* is vendored or minified."""
        parts = file_path.relative_to(directory).parts
        depth = next((i for i, part in enumerate(parts[:-1], 1) if is_vendor_dir(part)), 0)
        if depth:
            self[VENDORED] += 1
            self.folders['/'.join(parts[:depth]) + '/'] += 1
        elif is_minified_filename(file_path.name):
            self[MINIFIED] += 1
        else:
            return False
        return True

    def plus(self, by_content: 'Counter[str]') -> 'SkipTally':
        """This tally with the files the scan skipped on their content."""
        both = SkipTally()
        both.update(self)
        both.update(by_content)
        both.folders = self.folders
        return both

    def scope_fields(self) -> Dict[str, Any]:
        """The JSON ``scope`` counts, zeros included."""
        return {**{f'skipped_{kind}': self[kind] for kind in KINDS}, 'vendored_folders': sorted(self.folders)}

    def sentence(self) -> Optional[str]:
        """The skip as one line of text, or None when nothing was skipped."""
        total = sum(self[kind] for kind in KINDS)
        if not total:
            return None
        named = [folder for folder, _ in sorted(self.folders.items(), key=lambda row: (-row[1], row[0]))]
        more = f', +{len(named) - _FOLDERS_NAMED} more' if len(named) > _FOLDERS_NAMED else ''
        where = f" in {', '.join(named[:_FOLDERS_NAMED])}{more}" if named else ''
        counts = ', '.join(f"{self[kind]} {kind}{where if kind == VENDORED else ''}" for kind in KINDS if self[kind])
        return (f"Skipped {total} file{'s' if total != 1 else ''} not written here ({counts}); "
                "name a file or folder to check it")


def content_skip(file_path: Path, content: str) -> Optional[str]:
    """GENERATED or MINIFIED when the text itself says so, else None."""
    if _is_generated_file(content):
        return GENERATED
    if file_extension(file_path).lower() in _MINIFIED_CONTENT_EXTENSIONS and is_minified_content(content):
        return MINIFIED
    return None
