"""Whether code in a project's own ``.reveal/`` directory may run (BACK-1056).

Reveal imports Python from ``.reveal/adapters``, ``.reveal/analyzers`` and ``.reveal/rules``. The
user's own directories (``~/.reveal``, the XDG dirs) are theirs to fill, so they load as before. A
*project's* directory is whatever the repository shipped: running reveal from inside a clone you
only meant to read would execute its code. A project loads its plugins only when the user said so
outside the project, never by a setting the project carries:

* ``REVEAL_TRUST_PROJECT_PLUGINS=1`` (or ``all``) trusts every project, or
* ``REVEAL_TRUST_PROJECT_PLUGINS=/path/a:/path/b`` trusts those project roots (and below), or
* the same roots, one per line, in ``$XDG_CONFIG_HOME/reveal/trusted-projects``
  (``~/.config/reveal/trusted-projects``).

An untrusted project that has plugin directories is never skipped silently: one ``plugin_warning``
(``project_plugins_untrusted``) names the directory and the opt-in.
"""

import os
from pathlib import Path
from typing import Any, Dict, List

from .lines import split_lines
from .plugin_warnings import plugin_warning

TRUST_ENV = 'REVEAL_TRUST_PROJECT_PLUGINS'
_ALL = ('1', 'all', 'true', 'yes')


def trust_file() -> Path:
    base = os.environ.get('XDG_CONFIG_HOME')
    return (Path(base) if base else Path.home() / '.config') / 'reveal' / 'trusted-projects'


def _trusted_roots() -> List[str]:
    """The roots the user trusts: the env var's, then the user-level file's, as given."""
    roots = [item for item in os.environ.get(TRUST_ENV, '').split(os.pathsep) if item.strip()]
    try:
        lines = split_lines(trust_file().read_text(encoding="utf-8"))
    except OSError:
        lines = []
    return roots + [ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith('#')]


def project_plugins_trusted(project_root: Path) -> bool:
    """True when the user trusted *project_root* (the directory holding ``.reveal/``) or a parent, or when it
    is the user's home folder, whose ``.reveal`` is the user's own directory."""
    roots = _trusted_roots()
    if any(r.strip().lower() in _ALL for r in roots):
        return True
    try:
        here = project_root.resolve()
    except OSError:
        return False
    try:
        # Run from the home folder, "the project's" .reveal is the user's own ~/.reveal (BACK-3312).
        if here == Path.home().resolve():
            return True
    except (OSError, RuntimeError):
        pass
    for root in roots:
        try:
            trusted = Path(root).expanduser().resolve()
        except OSError:
            continue
        if here == trusted or trusted in here.parents:
            return True
    return False


def untrusted_warning(kind: str, plugin_dir: Path) -> Dict[str, Any]:
    """The ``plugin_warning`` for a project plugin directory that was not loaded."""
    where = plugin_dir.as_posix()
    root = plugin_dir.parent.parent.as_posix()
    return plugin_warning(
        'project_plugins_untrusted',
        f"project {kind} plugins in {where} were not loaded: they run code from this project. "
        f"To allow them, set {TRUST_ENV}={root} (or list the root in {trust_file().as_posix()})",
        path=where, kind=kind, opt_in=TRUST_ENV)
