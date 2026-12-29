"""Replace a file whole or not at all: a write that fails, or stops, leaves the old file as it was."""

import contextlib
import os
import shutil
import tempfile
from pathlib import Path
from typing import IO, Iterator


@contextlib.contextmanager
def replacing(target: Path, keep_mode: bool = False) -> Iterator[IO[bytes]]:
    """A new file to write in *target*'s folder, which takes *target*'s place when the block ends without an error. Only
    its owner can read it, unless *keep_mode* gives it the mode of the file it replaces."""
    descriptor, temporary = tempfile.mkstemp(dir=str(target.parent), suffix='.tmp')
    try:
        with os.fdopen(descriptor, 'wb') as file:
            yield file
        if keep_mode and target.exists():
            shutil.copymode(target, temporary)
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
