"""Update checking utilities for reveal."""

import sys
from datetime import datetime, timedelta

from .env_settings import env_on


def _parse_version(v: str) -> tuple:
    """Parse a version string into a tuple of ints for comparison."""
    return tuple(map(int, v.split('.')))


def _is_update_recent(cache_file) -> bool:
    """Return True if an update check was performed in the last 24 hours."""
    if not cache_file.exists():
        return False
    try:
        last_check = datetime.fromisoformat(cache_file.read_text(encoding='utf-8').strip())
        return datetime.now() - last_check < timedelta(days=1)
    except ValueError:
        return False


def _print_update_notice(latest: str, current: str) -> None:
    """Print an update notice on stderr if latest > current.

    stderr, never stdout: the check runs before every answer, whatever --format, so a
    notice on stdout broke the JSON a script reads once a day (BACK-2738).
    """
    if latest == current:
        return
    try:
        if _parse_version(latest) > _parse_version(current):
            print(f"⚠️  Update available: reveal {latest} (you have {current})", file=sys.stderr)
            print("Update available: pip install --upgrade reveal-cli\n", file=sys.stderr)
    except (ValueError, AttributeError):
        pass


def _update_check_disabled_in_config() -> bool:
    """BACK-980: check the persisted network.no_update_check user preference.

    Set via `reveal offline --disable-update-check` /
    config.disable_update_check_permanently() as an alternative to setting
    REVEAL_NO_UPDATE_CHECK every session.

    Resolving the user config path can raise (e.g. Path.home() with no
    HOME/USERPROFILE set — observed on Windows CI with a cleared
    environment) — check_for_updates() must never fail the caller over
    this, so a config that can't be located or read (ConfigLoadError, a
    RuntimeError), or whose network section isn't a mapping, means "not
    disabled": the answer that needs that config says what is wrong with it.
    """
    from ..config import _read_user_config
    try:
        return bool(_read_user_config().get('network', {}).get('no_update_check'))
    except (RuntimeError, KeyError, OSError, AttributeError):
        return False


def check_for_updates():
    """Check PyPI for newer version (once per day, non-blocking).

    - Checks at most once per day (cached in ~/.cache/reveal/last_update_check)
    - 1-second timeout (doesn't slow down CLI)
    - Fails silently (no errors shown to user)
    - Opt-out: Set REVEAL_NO_UPDATE_CHECK=1 environment variable, or persist
      it via `reveal offline --disable-update-check`
    """
    # Import from version module (separate to avoid circular dependencies)
    from ..version import __version__
    from ..config import get_cache_path

    if env_on('REVEAL_NO_UPDATE_CHECK'):
        return
    if _update_check_disabled_in_config():
        return

    try:
        import urllib.request
        import json

        cache_file = get_cache_path('last_update_check')
        if _is_update_recent(cache_file):
            return

        req = urllib.request.Request(
            'https://pypi.org/pypi/reveal-cli/json',
            headers={'User-Agent': f'reveal-cli/{__version__}'}
        )
        with urllib.request.urlopen(req, timeout=1) as response:
            latest_version = json.loads(response.read().decode('utf-8'))['info']['version']

        cache_file.write_text(datetime.now().isoformat(), encoding='utf-8')
        _print_update_notice(latest_version, __version__)

    except Exception:  # boundary-ok: broad-except -- runs on every command for every user; a failed update check means no notice, never a failed command  # boundary-ok: silent-except -- same
        pass
