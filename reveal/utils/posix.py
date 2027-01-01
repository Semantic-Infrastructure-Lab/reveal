"""Path text with forward slashes on every OS: the one serializer, ``to_posix``. It imports only ``shown_names``, a leaf, so
any layer can use it (the adapter factory names a missing path with it); ``path_utils`` re-exports it."""

from pathlib import PurePath
from typing import Union

from .shown_names import ShownName, noted_name, quoted_name


def to_posix(path: Union[str, PurePath]) -> str:
    """Serialize a path with forward slashes on every OS.

    Use this — never ``str(path)`` — whenever a path is written to output
    (JSON, display strings), used as a dict key, or compared as a string.
    ``str(Path)`` emits backslashes on Windows, which makes reveal's output
    non-portable and breaks cross-OS string comparisons (e.g. an agent or a
    test comparing against ``'tests/foo.py'`` fails on a Windows-produced
    ``'tests\\foo.py'``). Mirrors the ad-hoc ``.replace('\\\\', '/')`` idiom
    that was scattered across the codebase, in one canonical place.

    A path *relative* to a root serializes cleanly; pass the ``relative_to()``
    result. Absolute Windows paths keep their drive (``C:/foo/bar``).

    A name that is printed quoted (``quoted_name``) keeps its text and is marked by its type: text prints it quoted (``shown_names``,
    BACK-3315). ``str()``, ``+`` and a slice of it lose the mark, so what is made of a path passes here again.
    """
    if isinstance(path, PurePath):
        return noted_name(path.as_posix())
    if isinstance(path, ShownName):
        return path  # its backslashes are escapes
    return noted_name(str(path).replace('\\', '/'))


def shown_path(path: Union[str, PurePath]) -> str:
    """``to_posix(path)`` as text prints it: quoted when it could pass for something else (``shown_names.quoted_name``).

    For a line that is printed, never for a value that JSON also carries.
    """
    return quoted_name(to_posix(path))
