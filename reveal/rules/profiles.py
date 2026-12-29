"""Built-in rule profiles for reveal check --profile NAME."""

from typing import Any, Dict, List, Optional, Tuple

# Each profile specifies select and/or ignore lists.
# select: list of rule codes/prefixes to enable (same syntax as --select)
# ignore: list of rule codes/prefixes to suppress (same syntax as --ignore)
BUILTIN_PROFILES: Dict[str, Dict] = {
    'maintenance': {
        'description': 'Routine doc and link health — broken links, missing front matter, oversized files',
        'select': ['L001', 'F001', 'M101'],
        'ignore': [],
    },
    'security': {
        'description': 'Security-sensitive rules — hardcoded secrets, infrastructure misconfigs',
        'select': ['S', 'N'],
        'ignore': [],
    },
    'ci-strict': {
        'description': 'All stable rules — bugs, complexity, imports, maintainability, security, types',
        'select': ['B', 'C', 'I', 'M', 'S', 'T'],
        'ignore': [],
    },
    'recommended': {
        'description': (
            'Rules with confirmed cross-language correctness (BACK-432) — the safe '
            'starting point for a first check on a non-Python repo, unlike the full '
            'rule set which includes rules only ever verified against Python'
        ),
        'select': [
            'I001', 'I002', 'I005',  # import health: unused/circular/duplicate
            'C901', 'C902', 'C905',  # complexity/length/nesting
            'D001', 'M501',          # duplicate functions, unresolved comment markers
            'S001',                  # hardcoded secrets
            'E501', 'U501', 'M101',  # line length, insecure URL, file size
        ],
        'ignore': [],
    },
}


class ProfileSelection(List[str]):
    """What a profile selects: a configured selection, which stands for ``rules.select`` and is read with the rest of the
    config (``RuleRegistry.runs_by_config``), where one typed as --select is the whole answer. A list, so it reaches a
    pool's worker as every selection does."""


def typed(select: Optional[List[str]]) -> bool:
    """Whether *select* was typed, so the config does not say which rules run: not a profile's, and not none at all."""
    return bool(select) and not isinstance(select, ProfileSelection)


def requested_rules(args: Any) -> Tuple[Optional[List[str]], Optional[List[str]]]:
    """The rules a check request selects and ignores, typed or by its profile; None for one it does not."""
    select = args.select.split(',') if args.select else None
    if select and getattr(args, 'select_by_profile', False) is True:
        select = ProfileSelection(select)
    return select, args.ignore.split(',') if args.ignore else None


def resolve_profile(
    name: str,
    user_profiles: Optional[Dict[str, Dict]] = None,
) -> Dict[str, List[str]]:
    """Return {'select': [...], 'ignore': [...]} for the named profile.

    Raises KeyError if the profile is not found.
    """
    profiles = dict(BUILTIN_PROFILES)
    if user_profiles:
        profiles.update(user_profiles)
    if name not in profiles:
        available = ', '.join(sorted(profiles.keys()))
        raise KeyError(f"Unknown profile '{name}'. Available: {available}")
    entry = profiles[name]
    return {key: [word.strip() for word in entry.get(key, []) if word.strip()] for key in ('select', 'ignore')}


def list_profiles(user_profiles: Optional[Dict[str, Dict]] = None) -> List[Dict]:
    """Return all profiles (built-in + user-defined) as a list of dicts."""
    profiles = dict(BUILTIN_PROFILES)
    if user_profiles:
        profiles.update(user_profiles)
    result = []
    for name, entry in sorted(profiles.items()):
        result.append({
            'name': name,
            'description': entry.get('description', ''),
            'select': entry.get('select', []),
            'ignore': entry.get('ignore', []),
            'builtin': name in BUILTIN_PROFILES,
        })
    return result
