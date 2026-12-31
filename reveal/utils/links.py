"""What kind of target a link's URL names: the one reader for the file views and the text that ``--links`` reads from a URI."""


def link_kind(url: str) -> str:
    """``email``, ``external`` or ``internal``."""
    if url.startswith('mailto:'):
        return 'email'
    if url.startswith(('http://', 'https://')):
        return 'external'
    return 'internal'
