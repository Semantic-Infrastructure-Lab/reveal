"""Let's Encrypt certificate adapter (letsencrypt://).

Walks /etc/letsencrypt/live/ and surfaces cert inventory, orphan detection,
and duplicate SAN detection.

Usage:
    reveal letsencrypt://                    # List all certs + SANs + expiry
    reveal letsencrypt:// --check-orphans   # Certs not referenced by any nginx ssl_certificate
    reveal letsencrypt:// --check-duplicates # Certs with identical SANs
"""

import glob
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
from reveal.reveal_types import CONTRACT_VERSION
from reveal.utils.lines import split_lines
from ...utils.path_utils import failure_of

from ..base import AdapterFlag, ResourceAdapter, register_adapter, register_renderer
from ..help_data import load_help_data
from ...utils.query import parse_query_params
from ...utils.results import ResultBuilder
from .renderer import LetsEncryptRenderer

_LIVE_DIR = '/etc/letsencrypt/live'

# Standard nginx config directories for orphan detection
_NGINX_CONFIG_DIRS = [
    '/etc/nginx/sites-enabled',
    '/etc/nginx/conf.d',
]

# Regex to extract ssl_certificate paths from nginx config lines
_SSL_CERT_RE = re.compile(r'^\s*ssl_certificate\s+([^;]+);')


def _load_cert_info(cert_path: Path) -> Optional[Dict[str, Any]]:
    """Load and parse a single cert.pem, returning a summary dict or None on error."""
    try:
        from ..ssl.certificate import load_certificate_from_file
        leaf, _ = load_certificate_from_file(str(cert_path))
        return {
            'name': cert_path.parent.name,
            'cert_path': str(cert_path),
            'common_name': leaf.common_name,
            'san': sorted(leaf.san),
            'days_until_expiry': leaf.days_until_expiry,
            'not_after': leaf.not_after.isoformat(),
            'is_expired': leaf.is_expired,
            'issuer': leaf.issuer_name,
        }
    except (OSError, ValueError) as exc:  # unreadable file, or load_certificate_from_file's ValueError for an unparseable one
        return {
            'name': cert_path.parent.name,
            'cert_path': str(cert_path),
            'error': failure_of(exc).cause,
        }


def _walk_live_dir(live_dir: str) -> List[Dict[str, Any]]:
    """Walk /etc/letsencrypt/live/*/cert.pem and return cert summaries."""
    base = Path(live_dir)
    if not base.exists():
        return []
    certs = []
    for subdir in sorted(base.iterdir()):
        if not subdir.is_dir():
            continue
        cert_file = subdir / 'cert.pem'
        if cert_file.exists():
            info = _load_cert_info(cert_file)
            if info:
                certs.append(info)
    return certs


def _collect_nginx_cert_paths(nginx_dirs: List[str]) -> List[str]:
    """Scan standard nginx config dirs and return all ssl_certificate path values."""
    paths: List[str] = []
    for dir_str in nginx_dirs:
        d = Path(dir_str)
        if not d.exists():
            continue
        for conf_file in d.iterdir():
            if not conf_file.is_file():
                continue
            try:
                for line in split_lines(conf_file.read_text(errors='replace', encoding='utf-8')):
                    m = _SSL_CERT_RE.match(line)
                    if m:
                        paths.append(m.group(1).strip().strip('"\''))
            except OSError:
                continue
    return paths


def _find_orphans(certs: List[Dict], nginx_cert_paths: List[str]) -> List[Dict]:
    """Return certs whose cert_path is not referenced by any nginx ssl_certificate directive."""
    referenced = set(nginx_cert_paths)
    orphans = []
    for cert in certs:
        if 'error' in cert:
            continue
        cert_path = cert['cert_path']
        # A cert at /etc/letsencrypt/live/DOMAIN/cert.pem is in use if any nginx
        # ssl_certificate directive references it (exact match or symlink target).
        # We also check the parent directory name appearing in any referenced path,
        # since certbot often uses fullchain.pem rather than cert.pem.
        cert_dir = cert_path.rsplit('/', 1)[0]  # POSIX split — cert_path is always a server path
        in_use = any(
            p == cert_path or p.startswith(cert_dir + '/')
            for p in referenced
        )
        if not in_use:
            orphans.append(cert)
    return orphans


def _find_duplicates(certs: List[Dict]) -> List[List[Dict]]:
    """Return groups of certs sharing identical SAN sets."""
    from collections import defaultdict
    groups: Dict[Any, List[Dict]] = defaultdict(list)
    for cert in certs:
        if 'error' in cert:
            continue
        key = frozenset(cert.get('san', []))
        if key:
            groups[key].append(cert)
    return [group for group in groups.values() if len(group) > 1]


# Standard dirs a certbot renewal unit / cron job can live in. Scanned by glob so
# every naming variant is caught without a subprocess: certbot.timer (apt),
# snap.certbot.renew.timer (snap — certbot's official install method),
# certbot-renew.timer (seen in the wild). See BACK-376.
_SYSTEMD_UNIT_DIRS = [
    '/etc/systemd/system',
    '/lib/systemd/system',
    '/usr/lib/systemd/system',
    '/run/systemd/system',
]
_CRON_DIRS = [
    '/etc/cron.d',
    '/etc/cron.daily',
    '/etc/cron.hourly',
    '/etc/cron.weekly',
]


def _check_renewal_timer() -> Dict[str, Any]:
    """Return renewal automation status by globbing well-known timer/cron dirs.

    No subprocess execution — filesystem presence only.  Reports the presence of a
    renewal unit/cron *file*; this does not prove the timer is enabled/active (only
    ``systemctl list-timers`` could, which this adapter deliberately avoids).
    """
    found: List[Dict[str, str]] = []
    seen = set()
    for unit_dir in _SYSTEMD_UNIT_DIRS:
        for path in sorted(glob.glob(f'{unit_dir}/*certbot*.timer')):
            if path in seen:
                continue
            seen.add(path)
            kind = 'snap' if Path(path).name.startswith('snap.') else 'systemd'
            found.append({'path': path, 'kind': kind})
    for cron_dir in _CRON_DIRS:
        for path in sorted(glob.glob(f'{cron_dir}/*certbot*')):
            if path in seen:
                continue
            seen.add(path)
            found.append({'path': path, 'kind': 'cron'})
    return {
        'configured': bool(found),
        'mechanisms': found,
        'warning': None if found else (
            'No certbot renewal timer or cron file found — certs may expire without '
            'automatic renewal (checked systemd unit and cron dirs; run '
            '`systemctl list-timers` to confirm)'
        ),
    }


@register_adapter('letsencrypt')
@register_renderer(LetsEncryptRenderer)
class LetsEncryptAdapter(ResourceAdapter):
    """Adapter for Let's Encrypt certificate inventory via letsencrypt:// URIs.

    Usage:
        reveal letsencrypt://                    # List all certs + SANs + expiry
        reveal letsencrypt:// --check-orphans   # Certs not used by any nginx vhost
        reveal letsencrypt:// --check-duplicates # Certs with identical SANs
    """
    HELP_CLUSTER = 'Infrastructure'

    ELEMENT_NAMESPACE_ADAPTER: bool = False

    LEGACY_INIT = False  # canonical (resource, query) signature — BACK-907
    CANONICAL_EMPTY_RESOURCE = ''  # bare letsencrypt:// is valid (BUG-136)

    # letsencrypt:// has no plain-file form, so these flags are never valid
    # on a file path — GUARDED_FLAG_EXTENSIONS stays empty and the guard
    # always fires (same pattern as ssl://). BACK-1207.
    GUARDED_FLAG_CONTEXT = 'the letsencrypt:// adapter'
    GUARDED_FLAG_HELP = 'letsencrypt'
    GUARDED_FLAGS = (
        AdapterFlag(
            attr='check_orphans',
            flag='--check-orphans',
            examples=(
                "  reveal letsencrypt:// --check-orphans   # certs not referenced by any nginx vhost"
            ),
        ),
        AdapterFlag(
            attr='check_duplicates',
            flag='--check-duplicates',
            examples=(
                "  reveal letsencrypt:// --check-duplicates   # certs with identical SANs"
            ),
        ),
    )

    def __init__(self, resource: str = '', query: Optional[str] = None):
        """Initialize Let's Encrypt adapter (no path/domain, just query flags).

        Args:
            resource: letsencrypt://[?query] — accepted with or without the
                letsencrypt:// prefix. May carry an embedded '?query' when
                called directly with a full connection string (query=None in
                that case); router/canonical construction passes resource and
                query pre-split, so they're recombined here before parsing.
            query: Query string when resource and query arrive pre-split
                (e.g. check-orphans, check-duplicates).
        """
        connection_string = f"{resource}?{query}" if query else resource
        # The scheme-prefix check only applies to the path portion — under
        # router/canonical construction resource never carries a scheme
        # prefix, so a query-only resource (e.g. '?check-orphans') must not
        # be rejected here. Direct construction with a real wrong-scheme
        # path (e.g. 'ssl://example.com') still gets caught.
        path_part = connection_string.split('?', 1)[0]
        if path_part and not path_part.startswith('letsencrypt://'):
            raise ValueError(f"Invalid letsencrypt:// URI: {connection_string}")
        self.live_dir = _LIVE_DIR
        self.nginx_dirs = list(_NGINX_CONFIG_DIRS)
        self.query_params: Dict[str, Any] = {}
        if connection_string and '?' in connection_string:
            _, query_string = connection_string.split('?', 1)
            self.query_params = parse_query_params(query_string)
            self._warn_unknown_query_params(self.query_params)  # BACK-507

    def get_structure(
        self,
        check_orphans: bool = False,
        check_duplicates: bool = False,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        check_orphans = check_orphans or bool(self.query_params.get('check-orphans'))
        check_duplicates = check_duplicates or bool(self.query_params.get('check-duplicates'))
        """Return cert inventory, optionally with orphan/duplicate analysis.

        Args:
            check_orphans: When True, cross-reference against nginx ssl_certificate
                           directives and surface unreferenced certs.
            check_duplicates: When True, find certs sharing identical SANs.
        """
        certs = _walk_live_dir(self.live_dir)
        # Sort by days_until_expiry ascending — imminent expirations first.
        # Error certs (no days_until_expiry field) sort to the end.
        certs.sort(key=lambda c: c.get('days_until_expiry', 99999))
        live_dir_exists = Path(self.live_dir).exists()

        result: Dict[str, Any] = ResultBuilder.create(
            result_type='letsencrypt_inventory',
            source=self.live_dir,
            source_type='letsencrypt_directory',
            contract_version=CONTRACT_VERSION,
            data={
                'live_dir': self.live_dir,
                'live_dir_exists': live_dir_exists,
                'cert_count': len(certs),
                'certs': certs,
                'renewal_timer': _check_renewal_timer(),
            }
        )

        if check_orphans:
            nginx_paths = _collect_nginx_cert_paths(self.nginx_dirs)
            orphans = _find_orphans(certs, nginx_paths)
            result['orphan_check'] = {
                'nginx_dirs_scanned': self.nginx_dirs,
                'nginx_cert_paths_found': len(nginx_paths),
                'orphan_count': len(orphans),
                'orphans': orphans,
            }

        if check_duplicates:
            dup_groups = _find_duplicates(certs)
            result['duplicate_check'] = {
                'duplicate_group_count': len(dup_groups),
                'groups': dup_groups,
            }

        result['next_steps'] = _build_next_steps(certs, check_orphans, check_duplicates)
        return result

    @staticmethod
    def get_schema() -> Dict[str, Any]:
        return {
            'adapter': 'letsencrypt',
            'description': "Let's Encrypt certificate inventory — orphan and duplicate SAN detection",
            'uri_syntax': 'letsencrypt://',
            'query_params': {
                'check-orphans': 'Find certs not referenced by any nginx ssl_certificate (also: --check-orphans)',
                'check-duplicates': 'Find certs with identical SANs (also: --check-duplicates)',
            },
            'elements': {},
            'cli_flags': ['--check-orphans', '--check-duplicates', '--format=json'],
            'supports_batch': False,
            'output_types': [
                {
                    'type': 'letsencrypt_inventory',
                    'description': "Cert inventory from /etc/letsencrypt/live/",
                    'schema': {
                        'type': 'object',
                        'properties': {
                            'type': {'type': 'string', 'const': 'letsencrypt_inventory'},
                            'cert_count': {'type': 'integer'},
                            'certs': {
                                'type': 'array',
                                'items': {
                                    'type': 'object',
                                    'properties': {
                                        'name': {'type': 'string'},
                                        'cert_path': {'type': 'string'},
                                        'common_name': {'type': 'string'},
                                        'issuer': {'type': 'string'},
                                        'san': {'type': 'array', 'items': {'type': 'string'}},
                                        'days_until_expiry': {'type': 'integer'},
                                        'not_after': {'type': 'string'},
                                        'is_expired': {'type': 'boolean'},
                                    },
                                },
                            },
                            'renewal_timer': {
                                'type': 'object',
                                'description': 'Renewal automation status (systemd timer or cron)',
                                'properties': {
                                    'configured': {'type': 'boolean'},
                                    'mechanisms': {'type': 'array'},
                                    'warning': {'type': ['string', 'null']},
                                },
                            },
                        },
                    },
                },
            ],
            'example_queries': [
                {
                    'uri': 'letsencrypt://',
                    'task': 'infrastructure',
                    'description': 'List all certs with SANs and expiry (add --check-orphans to find certs not referenced by any nginx ssl_certificate, --check-duplicates for identical-SAN renewal candidates, --format json for machine-readable output)',
                },
            ],
            'notes': [
                'Reads /etc/letsencrypt/live/*/cert.pem — requires read access',
                '--check-orphans scans /etc/nginx/sites-enabled/ and /etc/nginx/conf.d/',
                'certbot renew --dry-run is out of scope — no command execution',
            ],
        }

    @staticmethod
    def get_help() -> Dict[str, Any]:
        return load_help_data('letsencrypt') or {}


def _build_next_steps(certs: List[Dict], check_orphans: bool, check_duplicates: bool) -> List[str]:
    steps = []
    if not check_orphans:
        steps.append('reveal letsencrypt:// --check-orphans    # find unreferenced certs')
    if not check_duplicates:
        steps.append('reveal letsencrypt:// --check-duplicates # find duplicate-SAN certs')
    expired = [c for c in certs if c.get('is_expired')]
    if expired:
        steps.append(f'# {len(expired)} cert(s) are EXPIRED — renew with: certbot renew')
    return steps
