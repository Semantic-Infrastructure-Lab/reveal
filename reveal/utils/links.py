"""What kind of target a link's URL names: the one reader for the file views and the text that ``--links`` reads from a URI."""

import re

# One letter is a Windows drive, and a word with a dot in it is a file (``note.py:12``).
_SCHEME = re.compile(r'([a-z][a-z0-9+-]+):', re.IGNORECASE)


def link_kind(url: str) -> str:
    """``email``, ``external`` (``//host/x`` too), ``other`` for any other scheme (``tel:``, ``ftp:``), else ``internal``:
    the only kind that names a file or an anchor, so the only one that can be broken."""
    if url.startswith('//'):
        return 'external'
    scheme = _SCHEME.match(url)
    if scheme is None:
        return 'internal'
    return {'mailto': 'email', 'http': 'external', 'https': 'external'}.get(scheme.group(1).lower(), 'other')
