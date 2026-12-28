"""URI parsing for diff adapter."""


import os
import re
from typing import Optional, Tuple

from ...utils.uri import lower_scheme
from .git import git_entry_kind

_ELEMENT_NAME = re.compile(r'^[A-Za-z_][\w.]*$')
_GIT = 'git://'
_FILE = 'file://'


def split_trailing_element(right: str, left: str) -> Tuple[str, Optional[str]]:
    """Split ``old.py/handle_request`` into (``old.py``, ``handle_request``).

    The documented ``diff://a.py:b.py/element`` form glues the element onto the right
    path, and a path can legitimately contain ``/``, so the suffix is an element only
    when the whole string is not an existing path but its parent is an existing file,
    or an existing directory when *left* is a directory too: ``dA:dB/h`` is element ``h``
    of a directory pair (BACK-2812). A file left keeps a directory child whole, so
    ``a.py:sub/missing.py`` is still a missing file. A ``git://`` side is split the same
    way against the repository, since a ref may contain ``/`` too: ``m.py@HEAD/ok`` is
    not a path at a ref but ``m.py@HEAD`` is a file (BACK-2768); a ``file://`` side is
    split as its local path. Other URI right sides are never split.
    """
    if right.startswith(_FILE):
        side, element = split_trailing_element(right[len(_FILE):], left)
        return _FILE + side, element
    if ('://' in right and not right.startswith(_GIT)) or '/' not in right or _exists(right):
        return right, None
    parent, _, element = right.rpartition('/')
    if not _ELEMENT_NAME.match(element):
        return right, None
    parent_kind = _side_kind(parent)
    if parent_kind == 'blob' or (parent_kind == 'tree' and _side_kind(left) == 'tree'):
        return parent, element
    return right, None


def _exists(side: str) -> bool:
    """Whether a local path, or a ``git://`` side at its ref, names anything (a file or a directory)."""
    if side.startswith(_GIT):
        return git_entry_kind(side[len(_GIT):]) is not None
    return os.path.exists(side)


def _side_kind(side: str) -> Optional[str]:
    """``'blob'`` for a file, ``'tree'`` for a directory: a local or ``file://`` path, or a ``git://`` side at its
    ref; None for anything else (a missing path, another URI)."""
    if side.startswith(_GIT):
        return git_entry_kind(side[len(_GIT):])
    side = side.removeprefix(_FILE)
    if '://' in side:
        return None
    return 'blob' if os.path.isfile(side) else 'tree' if os.path.isdir(side) else None


def _find_separator_colon(resource: str) -> int:
    """Find the colon that separates left and right URIs, skipping Windows drive letters.

    Returns the index of the separator colon, or -1 if not found.
    Windows drive letters like C: or D: should not be treated as separators.
    """
    # Find all colons that are NOT part of Windows drive letters (pattern: [A-Z]:)
    for i, char in enumerate(resource):
        if char == ':':
            # Check if this is a Windows drive letter (single letter followed by :)
            is_drive_letter = (
                i == 1  # Second character (like "C:")
                and i > 0
                and resource[i-1].isalpha()
                and resource[i-1].isupper()
            )
            # Also check for absolute Windows path in middle of string (like "path:C:\file")
            is_mid_drive_letter = (
                i > 0
                and resource[i-1].isalpha()
                and resource[i-1].isupper()
                and (i == 1 or resource[i-2] in (':', '/', '\\'))
            )

            if not (is_drive_letter or is_mid_drive_letter):
                return i
    return -1


def parse_diff_uris(resource: str) -> Tuple[str, str]:
    """The two sides of a pair, each scheme in lower case (``GIT://a.py@HEAD`` is ``git://a.py@HEAD``, BACK-3192)."""
    left, right = _split_pair(resource)
    return lower_scheme(left), lower_scheme(right)


def _split_pair(resource: str) -> Tuple[str, str]:
    """Parse left:right from diff resource string.

    Handles complex URIs that may contain colons:
    - Simple: "app.py:backup/app.py" → ("app.py", "backup/app.py")
    - Complex: "mysql://prod/db:mysql://staging/db" → ("mysql://prod/db", "mysql://staging/db")
    - Nested: "env://:env://production" → ("env://", "env://production")

    Args:
        resource: The resource string to parse

    Returns:
        Tuple of (left_uri, right_uri)

    Raises:
        ValueError: If parsing fails
    """
    # Count :// occurrences to determine complexity
    scheme_count = resource.count('://')

    if scheme_count == 0:
        # Simple case: "file1:file2" or Windows paths "C:\file1:D:\file2"
        # Support '::' as explicit separator for absolute paths (e.g. /abs/file1::/abs/file2)
        if '::' in resource:
            left, right = resource.split('::', 1)
            return left, right
        sep_idx = _find_separator_colon(resource)
        if sep_idx == -1:
            raise ValueError(
                f"Invalid diff format: {resource!r}. "
                "Expected: diff://left-resource:right-resource  "
                "(e.g. diff://app.py:backup/app.py  or  diff://git://HEAD~1/.:. )"
            )
        left = resource[:sep_idx]
        right = resource[sep_idx+1:]
        # Detect absolute path on right side with no leading slash — user likely needs ::
        # or the left is absolute. Emit a helpful hint.
        if left.startswith('/') or right.startswith('/'):
            # Absolute paths — verify the split looks correct (right should start with /)
            if not right.startswith('/'):
                raise ValueError(
                    f"diff:// path parsing error with absolute paths.\n"
                    f"  Got left={left!r}, right={right!r}\n"
                    f"  For absolute paths, use '::' as separator:\n"
                    f"    reveal 'diff://{left}::{right}'\n"
                    f"  Or use relative paths from your project root."
                )
        return left, right

    elif scheme_count == 1:
        # One scheme: "scheme://resource:file" or "file:scheme://resource"
        parts = resource.split('://')
        if ':' not in parts[0]:
            # Format: "scheme://resource:file"
            scheme = parts[0]
            rest = parts[1]
            if ':' not in rest:
                raise ValueError(
                    f"Invalid diff format: {resource!r}. "
                    "Expected: diff://left-resource:right-resource  "
                    "(e.g. diff://app.py:backup/app.py  or  diff://git://HEAD~1/.:. )"
                )
            resource_part, right = rest.rsplit(':', 1)
            left = f"{scheme}://{resource_part}"
            return left, right
        else:
            # Format: "file:scheme://resource"
            left, rest = parts[0].split(':', 1)
            right = f"{rest}://{parts[1]}"
            return left, right

    elif scheme_count == 2:
        # Two schemes: "scheme1://resource1:scheme2://resource2"
        parts = resource.split('://')
        # parts = ['scheme1', 'resource1:scheme2', 'resource2']
        if len(parts) != 3:
            raise ValueError(f"Invalid diff format: {resource}")

        scheme1 = parts[0]
        middle = parts[1]  # "resource1:scheme2"
        scheme2_resource = parts[2]

        # Split middle on the last colon to separate resource1 and scheme2
        if ':' not in middle:
            raise ValueError(f"Invalid diff format: {resource}")

        resource1, scheme2 = middle.rsplit(':', 1)
        left = f"{scheme1}://{resource1}"
        right = f"{scheme2}://{scheme2_resource}"
        return left, right

    else:
        # Too complex
        raise ValueError(
            f"Too many schemes in URI (found {scheme_count}). "
            "For complex URIs, use explicit format: diff://scheme1://res1:scheme2://res2"
        )
