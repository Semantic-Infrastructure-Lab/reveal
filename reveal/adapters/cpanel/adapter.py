"""cPanel adapter — filesystem-based inspection of cPanel user environments.

URI scheme: cpanel://USERNAME[/element]

Elements:
    (none)          Overview: domains, SSL status summary, nginx config presence
    domains         List addon domains with docroots and home directory
    ssl             Disk cert health per domain from /var/cpanel/ssl/apache_tls/
    acl-check       nobody ACL health per domain docroot
    full-audit      Composite: ssl + acl-check + nginx ACME in one pass; exits 2 on failure

All operations are filesystem-based; no WHM API or authentication required.
Must be run as root (or with read access to /var/cpanel/userdata/).

Examples:
    reveal cpanel://USERNAME                  # Overview
    reveal cpanel://USERNAME/domains          # All domains + docroots
    reveal cpanel://USERNAME/ssl              # Disk cert health per domain
    reveal cpanel://USERNAME/acl-check        # nobody ACL on all docroots
"""

import os
import re
import socket
import sys
from typing import Dict, Any, Optional, List
from reveal.reveal_types import CONTRACT_VERSION
from ...utils.causes import failure_message

# fcntl/struct/array are Unix-only; used only in _get_local_ips() for IP
# enumeration via SIOCGIFCONF ioctl. Guarded here so the module imports
# cleanly on Windows (where cPanel does not exist).
if sys.platform != 'win32':
    import array
    import fcntl
    import struct

from ..base import AdapterFlag, ResourceAdapter, register_adapter, register_renderer
from ...utils.query import parse_query_params
from ...utils.results import ResultBuilder
from .renderer import CpanelRenderer


# cPanel filesystem paths
CPANEL_USERDATA_DIR = "/var/cpanel/userdata"
CPANEL_SSL_DIR = "/var/cpanel/ssl/apache_tls"
NGINX_USER_CONF_DIR = "/etc/nginx/conf.d/users"

# What the cert loaders/checkers can still raise: load_certificate_from_file
# documents FileNotFoundError (OSError) and ValueError; check_ssl_health turns
# network and TLS failures into a 'failure' result itself, leaving a bad
# hostname (ValueError) or a stray socket error (OSError).
_CERT_CHECK_ERRORS = (OSError, ValueError)

# Non-domain files that may appear in the userdata directory (cache, metadata, etc.)
_USERDATA_ARTIFACT_EXTENSIONS = ('.cache', '.yaml', '.json', '.lock', '.tmp', '.db', '.bak', '.log')


def _get_api_reference() -> Dict[str, Any]:
    """Return WHM/cPanel API quick-reference (cpanel://help/api)."""
    return {
        'contract_version': CONTRACT_VERSION,
        'type': 'cpanel_api_reference',
        'source': 'cpanel://help/api',
        'source_type': 'runtime',
        'title': 'WHM & cPanel API Quick Reference',
        'sections': [
            {
                'name': 'Account Management',
                'commands': [
                    {'command': 'whmapi1 listaccts', 'description': 'List all cPanel accounts on the server'},
                    {'command': 'whmapi1 accountsummary user=NAME', 'description': 'Account details (plan, domain, IP, shell, suspended)'},
                    {'command': 'whmapi1 domainuserdata domain=DOMAIN', 'description': 'Full userdata for a domain (docroot, IP, type, SSL paths)'},
                ],
            },
            {
                'name': 'Domain Management',
                'commands': [
                    {'command': 'whmapi1 get_domain_info domain=DOMAIN', 'description': 'Domain type, docroot, user — works for all domain types'},
                    {'command': 'whmapi1 listparkeddomains user=NAME', 'description': 'List parked (aliased) domains for a user'},
                    {'command': 'whmapi1 listaddondomains user=NAME', 'description': 'List addon domains for a user'},
                    {'command': 'uapi --user=NAME DomainInfo domains_data', 'description': 'All domains with types via UAPI (addon, sub, parked, main)'},
                ],
            },
            {
                'name': 'SSL / AutoSSL',
                'commands': [
                    {'command': 'whmapi1 installedssl domain=DOMAIN', 'description': 'Installed SSL cert details for a domain'},
                    {'command': 'whmapi1 fetchssldomainsbyuser user=NAME', 'description': 'All SSL-enabled domains for a user'},
                    {'command': '/usr/local/cpanel/bin/autossl_check --user=NAME', 'description': 'Trigger AutoSSL check for a specific user'},
                    {'command': 'whmapi1 get_autossl_log_for_domain domain=DOMAIN', 'description': 'AutoSSL log entries for a domain'},
                ],
            },
            {
                'name': 'Nginx (EA-Nginx / cPanel)',
                'commands': [
                    {'command': '/usr/local/cpanel/scripts/ea-nginx config USER', 'description': 'Regenerate nginx config for a cPanel user'},
                    {'command': '/usr/local/cpanel/scripts/ea-nginx reload', 'description': 'Reload nginx after config changes'},
                    {'command': 'nginx -t', 'description': 'Test nginx config syntax before reload'},
                ],
            },
        ],
        'filesystem_paths': [
            {'path': '/var/cpanel/userdata/USER/', 'description': 'Userdata files (domain configs, docroots, IPs)'},
            {'path': '/var/cpanel/ssl/apache_tls/DOMAIN/', 'description': 'Active SSL certs installed by cPanel/AutoSSL'},
            {'path': '/etc/nginx/conf.d/users/USER.conf', 'description': 'EA-Nginx per-user config (server blocks)'},
            {'path': '/var/log/letsencrypt/letsencrypt.log', 'description': "Let's Encrypt / AutoSSL log"},
            {'path': '/var/cpanel/logs/autossl/', 'description': 'AutoSSL run logs (per-user)'},
        ],
        'domain_types': {
            'main': 'Primary domain for the cPanel account. Gets its own vhost and SSL cert.',
            'addon': 'Additional domain with its own docroot and vhost. Gets its own SSL cert via AutoSSL.',
            'parked': 'Alias of the main domain. Shares the main domain\'s vhost and SSL cert — does NOT get its own cert.',
            'subdomain': 'Subdomain of the main or addon domain. May share parent cert (wildcard) or get its own.',
        },
        'tips': [
            'Parked domains share the main domain\'s SSL cert — adding a parked domain does NOT trigger a new AutoSSL cert',
            'Use addon (not parked) when the domain needs its own SSL cert',
            'whmapi1 get_domain_info is the single best command for domain troubleshooting — returns type, user, docroot',
            'reveal cpanel://USER/domains shows all domains; combine with reveal ssl://DOMAIN --check for cert status',
        ],
    }


def _parse_cpanel_userdata(path: str) -> Dict[str, str]:
    """Parse a cPanel userdata file (YAML-ish key: value format).

    cPanel userdata files are a simple key: value format (not full YAML).
    Each line is either blank, a comment, or `key: value`.

    Returns:
        Dict of directive name → value.
    """
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            text = f.read()
    except OSError:
        return {}
    result: Dict[str, str] = {}
    for line in text.split('\n'):
        line = line.rstrip()
        if not line or line.startswith('#') or line.startswith('-'):
            continue
        m = re.match(r'^(\w+):\s*(.*)', line)
        if m:
            result[m.group(1)] = m.group(2).strip()
    return result


def _parse_main_domain_types(userdata_dir: str) -> Dict[str, str]:
    """Parse the ``main`` file in a cPanel userdata dir to build a domain→type map.

    The ``main`` file contains authoritative lists::

        main_domain: example.com
        addon_domains:
          - addon.io
        sub_domains:
          - sub.example.com
        parked_domains:
          - alias.io

    Returns:
        ``{domain: type}`` mapping (e.g. ``{'example.com': 'main_domain', ...}``).
        Empty dict if the file is missing or unreadable.
    """
    main_path = os.path.join(userdata_dir, 'main')
    try:
        with open(main_path, 'r', encoding='utf-8', errors='replace') as f:
            text = f.read()
    except OSError:
        return {}

    type_map: Dict[str, str] = {}
    # Map list-key names to the domain type we assign
    _list_keys = {
        'addon_domains': 'addon',
        'sub_domains': 'subdomain',
        'parked_domains': 'parked',
    }

    for line in text.split('\n'):
        stripped = line.rstrip()
        # main_domain is a scalar key: value
        m = re.match(r'^main_domain:\s+(.+)', stripped)
        if m:
            type_map[m.group(1).strip()] = 'main_domain'
            continue

    # Second pass: collect YAML list items under known keys
    current_key = None
    for line in text.split('\n'):
        stripped = line.rstrip()
        # Detect a top-level key (no leading whitespace)
        key_m = re.match(r'^(\w+):', stripped)
        if key_m:
            current_key = key_m.group(1)
            continue
        # Detect a list item under a known key
        if current_key in _list_keys:
            item_m = re.match(r'^\s+-\s+(.+)', stripped)
            if item_m:
                type_map[item_m.group(1).strip()] = _list_keys[current_key]

    return type_map


def _list_user_domains(username: str) -> List[Dict[str, str]]:
    """Read /var/cpanel/userdata/USERNAME/ and return domain entries.

    Each file in this directory represents one domain (or subdomain).
    Files ending in `_SSL` are the SSL vhost duplicates — we skip them.
    The `main`` file is parsed separately for authoritative domain types.

    Returns:
        List of dicts with keys: domain, docroot, serveralias, type
        type is one of: main_domain | addon | subdomain | parked
    """
    userdata_dir = os.path.join(CPANEL_USERDATA_DIR, username)
    if not os.path.isdir(userdata_dir):
        return []

    # Authoritative type map from the main file (BACK-128)
    type_map = _parse_main_domain_types(userdata_dir)

    entries = []
    for fname in sorted(os.listdir(userdata_dir)):
        # Skip non-domain files
        if fname in ('main', 'nobody') or fname.endswith('_SSL'):
            continue
        # Skip filesystem artifacts (.cache, .yaml, .json, etc.) — not domain entries
        if any(fname.endswith(ext) for ext in _USERDATA_ARTIFACT_EXTENSIONS):
            continue
        fpath = os.path.join(userdata_dir, fname)
        if not os.path.isfile(fpath):
            continue

        data = _parse_cpanel_userdata(fpath)
        domain = data.get('domain', fname)
        docroot = data.get('documentroot', '')
        serveralias = data.get('serveralias', '')

        # Prefer authoritative type from main file, fall back to heuristic
        dom_type = type_map.get(domain, '')
        if not dom_type:
            dom_type = data.get('type', '')
        if not dom_type:
            if fname == username or '.' not in fname:
                dom_type = 'main_domain'
            elif fname.count('.') >= 2 and not fname.startswith('www.'):
                dom_type = 'subdomain'
            else:
                dom_type = 'addon'

        entries.append({
            'domain': domain,
            'docroot': docroot,
            'serveralias': serveralias,
            'type': dom_type,
        })
    return entries


def _get_disk_cert_status(domain: str) -> Dict[str, Any]:
    """Load cPanel disk cert for domain and return status dict.

    Returns dict with: status ('ok'|'missing'|'expired'|'expiring'|'error'),
    days_until_expiry, not_after (str), serial_number.
    """
    cert_path = os.path.join(CPANEL_SSL_DIR, domain, 'combined')
    if not os.path.exists(cert_path):
        return {'status': 'missing', 'cert_path': cert_path}

    try:
        from ..ssl.certificate import load_certificate_from_file
        leaf, _ = load_certificate_from_file(cert_path)
        days = leaf.days_until_expiry
        if days < 0:
            status = 'expired'
        elif days < 7:
            status = 'critical'
        elif days < 30:
            status = 'expiring'
        else:
            status = 'ok'
        return {
            'status': status,
            'cert_path': cert_path,
            'days_until_expiry': days,
            'not_after': leaf.not_after.strftime('%Y-%m-%d'),
            'serial_number': leaf.serial_number,
            'common_name': leaf.common_name,
        }
    except _CERT_CHECK_ERRORS as exc:  # unreadable file, or load_certificate_from_file's ValueError for an unparseable one
        from ...utils.causes import failure_message
        return {'status': 'error', 'cert_path': cert_path, 'error': failure_message(exc)[:80]}


def _get_live_cert_status(domain: str) -> Dict[str, Any]:
    """Fetch live SSL cert for a domain and return status dict.

    Used by --check-live to cross-reference disk cert against what the server
    is actually serving (surfaces CDN/edge renewals where disk cert is stale).

    Returns dict with: live_status ('ok'|'expiring'|'critical'|'expired'|'error'),
    live_days_until_expiry, live_not_after, live_serial.
    """
    try:
        from ..ssl.certificate import check_ssl_health
        result = check_ssl_health(domain, 443)
        cert = result.get('certificate', {})
        if not cert:
            return {'live_status': 'error', 'live_error': result.get('error', 'no cert data')[:80]}
        days = cert.get('days_until_expiry')
        if days is None:
            return {'live_status': 'error', 'live_error': 'no days_until_expiry in live cert'}
        if days < 0:
            live_status = 'expired'
        elif days < 7:
            live_status = 'critical'
        elif days < 30:
            live_status = 'expiring'
        else:
            live_status = 'ok'
        return {
            'live_status': live_status,
            'live_days_until_expiry': days,
            'live_not_after': cert.get('not_after', '')[:10] if cert.get('not_after') else None,
            'live_serial': cert.get('serial_number'),
        }
    except _CERT_CHECK_ERRORS as exc:
        from ...utils.causes import failure_message
        msg = failure_message(exc)[:80]
        return {'live_status': 'error', 'live_error': msg, 'error': msg}


def _check_docroot_acl(docroot: str) -> Dict[str, Any]:
    """Check that nobody user has read+execute access to docroot path components.

    Delegates to the nginx analyzer's _check_nobody_access utility.
    """
    from ...analyzers.nginx import _check_nobody_access
    return _check_nobody_access(docroot)


def _dns_resolves(domain: str) -> bool:
    """Return True if domain resolves in DNS, False if NXDOMAIN or lookup error."""
    try:
        socket.getaddrinfo(domain, None)
        return True
    except socket.gaierror:
        return False


def _dns_resolve_ips(domain: str) -> List[str]:
    """Return list of IPv4 addresses domain resolves to (empty list on failure)."""
    try:
        return list({info[4][0] for info in socket.getaddrinfo(domain, None, socket.AF_INET)})
    except socket.gaierror:
        return []


def _get_local_ips() -> set:
    """Return set of non-loopback IPv4 addresses bound to this host (stdlib only, Linux)."""
    if sys.platform == 'win32':
        return set()  # SIOCGIFCONF is Linux-only; caller falls back to hostname
    ips: set = set()
    try:
        max_bytes = 4096
        names = array.array('B', b'\0' * max_bytes)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            outbytes = struct.unpack('iL', fcntl.ioctl(
                s.fileno(), 0x8912,  # SIOCGIFCONF
                struct.pack('iL', max_bytes, names.buffer_info()[0])
            ))[0]
            for i in range(0, outbytes, 40):
                ip = socket.inet_ntoa(bytes(names[i + 20:i + 24]))
                if not ip.startswith('127.'):
                    ips.add(ip)
        finally:
            s.close()
    except OSError:  # ioctl unsupported or permission denied — fall back to hostname
        pass
    if not ips:
        # Fallback: resolve hostname
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                ip = info[4][0]
                if not ip.startswith('127.'):
                    ips.add(ip)
        except OSError:  # hostname resolution failed — return empty set
            pass
    return ips


_SCHEMA_ELEMENTS = {
    '(none)': 'Overview: domain count, SSL summary, nginx config path',
    'domains': 'All addon/subdomain domains with docroots and type',
    'ssl': 'Disk cert health per domain from /var/cpanel/ssl/apache_tls/ (supports ?domain_type= query param)',
    'acl-check': 'nobody ACL status on every domain docroot (supports --only-failures)',
    'full-audit': 'Composite: ssl + acl-check + nginx ACME in one pass; exits 2 on any failure',
    'help/api': 'WHM & cPanel API quick-reference — common commands, filesystem paths, domain types',
}

_SCHEMA_OUTPUT_TYPES = [
    {
        'type': 'cpanel_user',
        'description': 'Overview of a cPanel user — domain count, SSL summary, nginx config presence',
        'triggered_by': 'cpanel://USERNAME (no element)',
        'schema': {'type': 'object', 'properties': {
            'type': {'type': 'string', 'const': 'cpanel_user'},
            'username': {'type': 'string'},
            'userdata_dir': {'type': 'string'},
            'userdata_accessible': {'type': 'boolean'},
            'domain_count': {'type': 'integer'},
            'nginx_config': {'type': ['string', 'null']},
            'ssl_summary': {'type': 'object', 'description': 'Counts keyed by status: ok/expiring/critical/expired/missing/error'},
            'next_steps': {'type': 'array', 'items': {'type': 'string'}},
        }},
    },
    {
        'type': 'cpanel_domains',
        'description': 'All domains for a cPanel user with docroots and type',
        'triggered_by': 'cpanel://USERNAME/domains',
        'schema': {'type': 'object', 'properties': {
            'type': {'type': 'string', 'const': 'cpanel_domains'},
            'username': {'type': 'string'},
            'domain_count': {'type': 'integer'},
            'domains': {'type': 'array', 'items': {'type': 'object', 'properties': {
                'domain': {'type': 'string'},
                'docroot': {'type': 'string'},
                'type': {'type': 'string', 'enum': ['main', 'addon', 'subdomain']},
            }}},
        }},
    },
    {
        'type': 'cpanel_ssl',
        'description': 'Disk cert health per domain — sorted by severity (failures first)',
        'triggered_by': 'cpanel://USERNAME/ssl',
        'flags': ['--dns-verified', '--only-failures', '--format=json'],
        'query_params': {'domain_type': 'Filter to: main_domain, addon, subdomain, parked'},
        'schema': {'type': 'object', 'properties': {
            'type': {'type': 'string', 'const': 'cpanel_ssl'},
            'username': {'type': 'string'},
            'cpanel_ssl_dir': {'type': 'string'},
            'cert_count': {'type': 'integer'},
            'dns_verified': {'type': 'boolean'},
            'only_failures': {'type': 'boolean'},
            'domain_type_filter': {'type': ['string', 'null'], 'description': 'Active ?domain_type= filter, or null'},
            'summary': {'type': 'object', 'description': 'Counts by status: ok/expiring/critical/expired/missing/error (excludes nxdomain and elsewhere when dns_verified)'},
            'dns_excluded': {'type': 'object', 'description': 'NXDOMAIN-excluded domain counts by status (only when dns_verified=true)'},
            'dns_elsewhere': {'type': 'object', 'description': 'Resolves-but-not-here domain counts by status (only when dns_verified=true)'},
            'certs': {'type': 'array', 'items': {'type': 'object', 'properties': {
                'domain': {'type': 'string'},
                'domain_type': {'type': 'string', 'enum': ['main_domain', 'addon', 'subdomain', 'parked', 'unknown']},
                'status': {'type': 'string', 'enum': ['ok', 'expiring', 'critical', 'expired', 'missing', 'error']},
                'days_until_expiry': {'type': ['number', 'null']},
                'dns_resolves': {'type': 'boolean', 'description': 'Only present when dns_verified=true; false = NXDOMAIN'},
                'dns_points_here': {'type': ['boolean', 'null'], 'description': 'Only present when dns_verified=true and domain resolves; false = points to different server'},
            }}},
            'next_steps': {'type': 'array', 'items': {'type': 'string'}},
        }},
    },
    {
        'type': 'cpanel_acl',
        'description': 'nobody ACL status on every domain docroot — required for ACME renewal',
        'triggered_by': 'cpanel://USERNAME/acl-check',
        'flags': ['--only-failures', '--format=json'],
        'schema': {'type': 'object', 'properties': {
            'type': {'type': 'string', 'const': 'cpanel_acl'},
            'username': {'type': 'string'},
            'domain_count': {'type': 'integer'},
            'only_failures': {'type': 'boolean'},
            'has_failures': {'type': 'boolean'},
            'summary': {'type': 'object', 'description': 'Counts keyed by acl_status: ok/denied/no_docroot/unknown'},
            'domains': {'type': 'array', 'items': {'type': 'object', 'properties': {
                'domain': {'type': 'string'},
                'docroot': {'type': 'string'},
                'acl_status': {'type': 'string', 'enum': ['ok', 'denied', 'no_docroot', 'unknown']},
                'acl_detail': {'type': 'object'},
            }}},
            'next_steps': {'type': 'array', 'items': {'type': 'string'}},
        }},
    },
    {
        'type': 'cpanel_full_audit',
        'description': 'Composite: ssl + acl-check + nginx ACME in one pass. Exits 2 if any component has failures.',
        'triggered_by': 'cpanel://USERNAME/full-audit',
        'flags': ['--only-failures', '--dns-verified', '--format=json'],
        'schema': {'type': 'object', 'properties': {
            'type': {'type': 'string', 'const': 'cpanel_full_audit'},
            'username': {'type': 'string'},
            'has_failures': {'type': 'boolean', 'description': 'True if any of ssl/acl/nginx components has failures'},
            'ssl': {'type': 'object', 'description': 'cpanel_ssl result (see cpanel_ssl schema)'},
            'acl': {'type': 'object', 'description': 'cpanel_acl result (see cpanel_acl schema)'},
            'nginx': {'type': ['object', 'null'], 'description': 'null if no nginx conf; otherwise {domain_count, has_failures, domains}'},
        }},
    },
]

_SCHEMA_EXAMPLE_QUERIES = [
    {'uri': 'cpanel://johndoe/full-audit', 'description': 'One-shot composite: ssl + ACL + nginx ACME; exits 2 on any failure (add --format=json for scripting)', 'output_type': 'cpanel_full_audit'},
    {'uri': 'cpanel://johndoe', 'description': 'Overview: domain count, SSL summary, nginx config path', 'output_type': 'cpanel_user', 'task': 'infrastructure'},
    {'uri': 'cpanel://johndoe/domains', 'description': 'List all domains with docroots and type (main/addon/subdomain)', 'output_type': 'cpanel_domains'},
    {'uri': 'cpanel://johndoe/ssl', 'description': 'Disk cert health per domain — sorted by severity (add --dns-verified to exclude NXDOMAIN/elsewhere-pointing domains, --only-failures for non-ok only)', 'output_type': 'cpanel_ssl'},
    {'uri': 'cpanel://johndoe/ssl?domain_type=main_domain', 'description': 'Disk cert health for main domain only', 'output_type': 'cpanel_ssl'},
    {'uri': 'cpanel://johndoe/ssl?domain_type=subdomain', 'description': 'Disk cert health for subdomains only (add --only-failures for failed subdomain certs only)', 'output_type': 'cpanel_ssl'},
    {'uri': 'cpanel://johndoe/acl-check', 'description': 'nobody ACL status on every docroot — needed for ACME cert renewal (add --only-failures to show only denied docroots)', 'output_type': 'cpanel_acl'},
]

_SCHEMA_NOTES = [
    'jq: all failing certs — reveal cpanel://johndoe/ssl --format=json | jq \'.certs[] | select(.status != "ok")\'',
    'jq: domains pointing to a different server — reveal cpanel://johndoe/ssl --dns-verified --format=json | jq \'.certs[] | select(.dns_points_here == false)\'',
    'Reads /var/cpanel/userdata/<username>/ directly — no WHM API or credentials required',
    'SSL cert data comes from /var/cpanel/ssl/apache_tls/ (disk-based, not live connection)',
    "acl-check validates nobody can read each docroot — required for Let's Encrypt / AutoSSL",
    '--dns-verified excludes NXDOMAIN domains AND domains resolving to a different server (dns_elsewhere)',
    'dns_points_here=false means domain resolves in DNS but IPs do not match any local interface — migrated away',
    '?domain_type= query param filters ssl certs by type: main_domain, addon, subdomain, parked',
    'full-audit is the preferred single-command for agents: ssl+acl+nginx, exits 2 on any failure',
]


@register_adapter('cpanel')
@register_renderer(CpanelRenderer)
class CpanelAdapter(ResourceAdapter):
    """Adapter for inspecting cPanel user environments via cpanel:// URIs.

    Usage:
        reveal cpanel://USERNAME              # Overview
        reveal cpanel://USERNAME/domains      # List domains + docroots
        reveal cpanel://USERNAME/ssl          # Disk cert health per domain
        reveal cpanel://USERNAME/acl-check    # nobody ACL on all docroots
    """
    HELP_CLUSTER = 'Infrastructure'

    LEGACY_INIT = False  # canonical (resource, query) signature — BACK-907
    HONORS_RESULT_CONTROL = False  # no sort=/limit=/offset= handling (BACK-1385)
    CANONICAL_EMPTY_RESOURCE = ''  # bare cpanel:// must raise TypeError, not silently become "."

    # cpanel:// has no plain-file form, so these flags are never valid on a
    # file path — GUARDED_FLAG_EXTENSIONS stays empty and the guard always
    # fires (same pattern as ssl://). BACK-1207.
    GUARDED_FLAG_CONTEXT = 'the cpanel:// adapter'
    GUARDED_FLAG_HELP = 'cpanel'
    GUARDED_FLAGS = (
        AdapterFlag(
            attr='dns_verified',
            flag='--dns-verified',
            examples=(
                "  reveal cpanel://USERNAME/ssl --dns-verified   # exclude NXDOMAIN from summary counts"
            ),
        ),
        AdapterFlag(
            attr='check_live',
            flag='--check-live',
            examples=(
                "  reveal cpanel://USERNAME/ssl --check-live   # compare disk cert vs live ssl:// fetch"
            ),
        ),
    )

    def __init__(self, resource: str = "", query: Optional[str] = None):
        """Initialize cPanel adapter with a username[/element][?query].

        Args:
            resource: USERNAME[/element][?query] — accepted with or without
                the cpanel:// prefix. May carry an embedded '?query' when
                called directly with a full connection string (query=None in
                that case); router/canonical construction passes resource and
                query pre-split (and without a scheme prefix at all — the
                scheme is added back here so the existing prefix-validating
                parse logic is unchanged).
            query: Query string when resource and query arrive pre-split
                (e.g. dns-verified, domain_type=main_domain).

        Raises:
            TypeError: If no connection string provided (allows generic handler to try next pattern)
        """
        connection_string = f"{resource}?{query}" if query else resource
        if not connection_string:
            raise TypeError("CpanelAdapter requires a connection string: cpanel://USERNAME")
        if '://' not in connection_string:
            # Router/canonical construction: resource has no scheme prefix.
            connection_string = f"cpanel://{connection_string}"

        self.connection_string = connection_string
        self.username: str = ''
        self.element: Optional[str] = None
        self.query_params: Dict[str, str] = {}

        self._parse_connection_string(connection_string)

    def _parse_connection_string(self, uri: str) -> None:
        """Parse cpanel://USERNAME[/element[?key=val&...]] URI."""
        if not uri.startswith('cpanel://'):
            raise ValueError(f"Invalid cpanel:// URI: {uri}")

        rest = uri[len('cpanel://'):]
        parts = rest.split('/', 1)
        self.username = parts[0]
        element_raw = parts[1].rstrip('/') if len(parts) > 1 else None

        if element_raw and '?' in element_raw:
            element_part, query_string = element_raw.split('?', 1)
            self.element = element_part or None
            self.query_params = parse_query_params(query_string)
            self._warn_unknown_query_params(self.query_params)  # BACK-507
        else:
            self.element = element_raw
            self.query_params = {}

        # cpanel://help/api is a static reference, not a real user lookup
        self._is_help = (self.username == 'help')

        if not self._is_help and not self.username:
            raise ValueError("cpanel:// URI requires a username: cpanel://USERNAME")

        # self.username is joined onto CPANEL_USERDATA_DIR via os.path.join
        # (_list_user_domains and elsewhere) -- reject anything but a real
        # cPanel-style identifier so '..' can't walk to the parent directory
        # (path traversal is capped to one hop since `rest.split('/', 1)`
        # above already excludes '/', but '..' alone still needs blocking).
        if not self._is_help and not re.fullmatch(r'[A-Za-z0-9_-]+', self.username):
            raise ValueError(
                f"Invalid cpanel:// username {self.username!r}: "
                "must contain only letters, digits, '_', or '-'"
            )

    def _get_domains(self) -> List[Dict[str, str]]:
        return _list_user_domains(self.username)

    def get_structure(self, dns_verified: bool = False, only_failures: bool = False,
                      check_live: bool = False, **kwargs) -> Dict[str, Any]:
        """Get cPanel user overview or element data."""
        # URI query params (?dns-verified, ?check-live) act as defaults; CLI flags take precedence
        dns_verified = dns_verified or bool(self.query_params.get('dns-verified'))
        check_live = check_live or bool(self.query_params.get('check-live'))
        if self._is_help:
            if self.element == 'api':
                return _get_api_reference()
            raise ValueError(
                f"Unknown cpanel://help topic '{self.element}'. Valid: api"
            )
        if self.element:
            if self.element == 'domains':
                return self._get_domains_structure()
            elif self.element == 'ssl':
                domain_type_filter = self.query_params.get('domain_type')
                return self._get_ssl_structure(dns_verified=dns_verified,
                                                only_failures=only_failures,
                                                domain_type_filter=domain_type_filter,
                                                check_live=check_live)
            elif self.element == 'acl-check':
                return self._get_acl_structure(only_failures=only_failures)
            elif self.element == 'full-audit':
                return self._get_full_audit_structure(dns_verified=dns_verified,
                                                       only_failures=only_failures)
            else:
                raise ValueError(
                    f"Unknown cpanel:// element '{self.element}'. "
                    f"Valid: domains, ssl, acl-check, full-audit"
                )
        return self._get_overview_structure()

    def _userdata_dir_exists(self) -> bool:
        return os.path.isdir(os.path.join(CPANEL_USERDATA_DIR, self.username))

    def _get_overview_structure(self) -> Dict[str, Any]:
        """Overview: domain count, SSL summary, nginx config presence."""
        domains = self._get_domains()
        ssl_summary = {'ok': 0, 'expiring': 0, 'critical': 0, 'expired': 0,
                       'missing': 0, 'error': 0}

        for d in domains:
            status = _get_disk_cert_status(d['domain'])['status']
            ssl_summary[status] = ssl_summary.get(status, 0) + 1

        nginx_conf = os.path.join(NGINX_USER_CONF_DIR, f'{self.username}.conf')
        nginx_present = os.path.exists(nginx_conf)

        userdata_dir = os.path.join(CPANEL_USERDATA_DIR, self.username)
        userdata_ok = os.path.isdir(userdata_dir)

        next_steps = [
            f"reveal cpanel://{self.username}/full-audit  # SSL + ACL + nginx in one pass",
            f"reveal cpanel://{self.username}/domains     # All domains + docroots",
            f"reveal cpanel://{self.username}/ssl         # Cert health per domain",
            f"reveal cpanel://{self.username}/acl-check   # nobody ACL on docroots",
        ]
        if nginx_present:
            next_steps.append(
                f"reveal {nginx_conf} --validate-nginx-acme"
                f"  # nginx ACME audit only"
            )

        return ResultBuilder.create(
            result_type='cpanel_user',
            source=f'cpanel://{self.username}',
            source_type='cpanel_account',
            contract_version=CONTRACT_VERSION,
            data={
                'username': self.username,
                'userdata_dir': userdata_dir,
                'userdata_accessible': userdata_ok,
                'domain_count': len(domains),
                'nginx_config': nginx_conf if nginx_present else None,
                'ssl_summary': ssl_summary,
                'next_steps': next_steps,
            }
        )

    def _get_domains_structure(self) -> Dict[str, Any]:
        """List all domains with docroots and type."""
        domains = self._get_domains()
        return ResultBuilder.create(
            result_type='cpanel_domains',
            source=f'cpanel://{self.username}',
            source_type='cpanel_account',
            contract_version=CONTRACT_VERSION,
            data={
                'username': self.username,
                'domain_count': len(domains),
                'domains': domains,
            }
        )

    def _get_ssl_structure(self, dns_verified: bool = False,
                           only_failures: bool = False,
                           domain_type_filter: Optional[str] = None,
                           check_live: bool = False) -> Dict[str, Any]:
        """Disk cert health per domain."""
        domains = self._get_domains()
        local_ips = _get_local_ips() if dns_verified else set()
        certs = []
        for d in domains:
            status = _get_disk_cert_status(d['domain'])
            entry: Dict[str, Any] = {
                'domain': d['domain'],
                'domain_type': d.get('type', 'unknown'),
                **status,
            }
            if dns_verified:
                resolved_ips = _dns_resolve_ips(d['domain'])
                entry['dns_resolves'] = bool(resolved_ips)
                if resolved_ips and local_ips:
                    entry['dns_points_here'] = bool(set(resolved_ips) & local_ips)
                elif resolved_ips:
                    entry['dns_points_here'] = None  # resolved but couldn't determine local IPs
            if check_live and entry['status'] != 'ok':
                live = _get_live_cert_status(d['domain'])
                entry.update(live)
            certs.append(entry)

        # Apply domain_type filter (from URI query param ?domain_type=...)
        if domain_type_filter:
            certs = [c for c in certs if c.get('domain_type') == domain_type_filter]

        # Sort: failures first, then expiring, then ok
        _ORDER = {'expired': 0, 'critical': 1, 'error': 2, 'expiring': 3,
                  'missing': 4, 'ok': 5}
        certs.sort(key=lambda r: (_ORDER.get(r['status'], 9), r['domain']))

        # Build summary: with --dns-verified, exclude NXDOMAIN and "elsewhere" domains from counts
        summary: Dict[str, int] = {}
        dns_excluded: Dict[str, int] = {}
        dns_elsewhere: Dict[str, int] = {}
        for c in certs:
            s = c['status']
            if dns_verified and not c.get('dns_resolves', True):
                dns_excluded[s] = dns_excluded.get(s, 0) + 1
            elif dns_verified and c.get('dns_points_here') is False:
                dns_elsewhere[s] = dns_elsewhere.get(s, 0) + 1
            else:
                summary[s] = summary.get(s, 0) + 1

        next_steps = [
            f"reveal cpanel://{self.username}/acl-check  # Check docroot ACL",
        ]
        if not check_live:
            next_steps.append(
                f"reveal cpanel://{self.username}/ssl --check-live  # Cross-reference disk vs live cert"
            )
        else:
            next_steps.append(
                f"reveal {os.path.join(NGINX_USER_CONF_DIR, self.username + '.conf')}"
                f" --cpanel-certs  # Compare disk vs live via nginx config"
            )

        return ResultBuilder.create(
            result_type='cpanel_ssl',
            source=f'cpanel://{self.username}',
            source_type='cpanel_account',
            contract_version=CONTRACT_VERSION,
            data={
                'username': self.username,
                'cpanel_ssl_dir': CPANEL_SSL_DIR,
                'cert_count': len(certs),
                'dns_verified': dns_verified,
                'only_failures': only_failures,
                'check_live': check_live,
                'domain_type_filter': domain_type_filter,
                'summary': summary,
                'dns_excluded': dns_excluded,
                'dns_elsewhere': dns_elsewhere,
                'certs': certs,
                'next_steps': next_steps,
            }
        )

    def _get_acl_structure(self, only_failures: bool = False) -> Dict[str, Any]:
        """nobody ACL health per domain docroot."""
        domains = self._get_domains()
        acl_results = []
        for d in domains:
            docroot = d['docroot']
            if docroot:
                acl = _check_docroot_acl(docroot)
                acl_results.append({
                    'domain': d['domain'],
                    'docroot': docroot,
                    'acl_status': acl.get('status', 'unknown'),
                    'acl_detail': acl,
                })
            else:
                acl_results.append({
                    'domain': d['domain'],
                    'docroot': '',
                    'acl_status': 'no_docroot',
                    'acl_detail': {},
                })

        summary: dict[str, int] = {}
        for r in acl_results:
            s = r['acl_status']
            summary[s] = summary.get(s, 0) + 1

        has_failures = any(r['acl_status'] == 'denied' for r in acl_results)

        return ResultBuilder.create(
            result_type='cpanel_acl',
            source=f'cpanel://{self.username}',
            source_type='cpanel_account',
            contract_version=CONTRACT_VERSION,
            data={
                'username': self.username,
                'domain_count': len(acl_results),
                'only_failures': only_failures,
                'summary': summary,
                'has_failures': has_failures,
                'domains': acl_results,
                'next_steps': [
                    f"reveal cpanel://{self.username}/ssl  # Check cert status",
                    f"reveal {os.path.join(NGINX_USER_CONF_DIR, self.username + '.conf')}"
                    f" --check-acl  # Full nginx ACL check",
                ],
            }
        )

    def _get_full_audit_structure(self, dns_verified: bool = False,
                                  only_failures: bool = False) -> Dict[str, Any]:
        """Composite audit: ssl + acl-check + nginx ACME in one pass."""
        ssl_data = self._get_ssl_structure(dns_verified=dns_verified,
                                            only_failures=only_failures)
        acl_data = self._get_acl_structure(only_failures=only_failures)

        # nginx ACME audit — optional (only if conf file exists)
        nginx_conf = os.path.join(NGINX_USER_CONF_DIR, f'{self.username}.conf')
        nginx_audit: Optional[Dict[str, Any]] = None
        if os.path.exists(nginx_conf):
            try:
                from ...analyzers.nginx import NginxAnalyzer
                from ...adapters.ssl.certificate import check_ssl_health, live_cert_state
                analyzer = NginxAnalyzer(nginx_conf)
                rows = analyzer.extract_acme_roots()
                if rows:
                    results = []
                    for row in rows:
                        try:
                            ssl_result = check_ssl_health(row['domain'], warn_days=30,
                                                          critical_days=7)
                            leaf = ssl_result.get('certificate', {})
                            state, message = live_cert_state(ssl_result)
                            enriched = {**row,
                                        'ssl_status': state,
                                        'ssl_days': leaf.get('days_until_expiry'),
                                        'ssl_not_after': (message[:60] if state == 'error'
                                                          else leaf.get('not_after', ''))}
                        except _CERT_CHECK_ERRORS as exc:
                            from ...utils.causes import failure_message
                            enriched = {**row, 'ssl_status': 'error', 'ssl_days': None,
                                        'ssl_not_after': failure_message(exc)[:60]}
                        acl_fail = enriched['acl_status'] == 'denied'
                        ssl_fail = enriched['ssl_status'] in ('expired', 'critical', 'error')
                        enriched['has_failure'] = acl_fail or ssl_fail
                        results.append(enriched)
                    nginx_audit = {
                        'domain_count': len(results),
                        'has_failures': any(r['has_failure'] for r in results),
                        'domains': results,
                    }
                else:
                    nginx_audit = {'domain_count': 0, 'has_failures': False, 'domains': []}
            except (OSError, ValueError) as exc:  # unreadable nginx conf (UnicodeDecodeError is a ValueError) or an os.stat failure in the ACL walk
                nginx_audit = {'error': failure_message(exc), 'has_failures': True, 'domains': []}  # the audit did not run: not a pass (BACK-1857)

        # Use summary (not raw certs) so --dns-verified exclusions are respected
        ssl_has_failures = any(k != 'ok' and v > 0 for k, v in ssl_data.get('summary', {}).items())
        acl_has_failures = acl_data.get('has_failures', False)
        nginx_has_failures = nginx_audit.get('has_failures', False) if nginx_audit else False
        has_failures = ssl_has_failures or acl_has_failures or nginx_has_failures

        return ResultBuilder.create(
            result_type='cpanel_full_audit',
            source=f'cpanel://{self.username}',
            source_type='cpanel_account',
            contract_version=CONTRACT_VERSION,
            data={
                'username': self.username,
                'has_failures': has_failures,
                'ssl': ssl_data,
                'acl': acl_data,
                'nginx': nginx_audit,
            }
        )

    def get_element(self, element_name: str, **kwargs: Any) -> Optional[Dict[str, Any]]:
        """Not used — element routing handled in get_structure."""
        return None

    @staticmethod
    def get_schema() -> Dict[str, Any]:
        """Machine-readable schema for AI agent integration."""
        return {
            'adapter': 'cpanel',
            'description': 'Inspect cPanel user environments — domains, SSL certs, ACL health, composite audit',
            'uri_syntax': 'cpanel://USERNAME[/element[?param=value]]',
            'query_params': {
                'domain_type': 'Filter ssl certs by type: main_domain, addon, subdomain, parked',
                'dns-verified': 'Exclude NXDOMAIN domains and domains resolving to another server from SSL counts (also: --dns-verified)',
                'check-live': 'Cross-check disk certs against live TLS (also: --check-live)',
            },
            'elements': _SCHEMA_ELEMENTS,
            'cli_flags': ['--format=json', '--dns-verified', '--check-live', '--only-failures'],
            'supports_batch': False,
            'output_types': _SCHEMA_OUTPUT_TYPES,
            'example_queries': _SCHEMA_EXAMPLE_QUERIES,
            'notes': _SCHEMA_NOTES,
        }

    @staticmethod
    def get_help() -> Dict[str, Any]:
        """Help documentation for the cpanel:// adapter."""
        return {
            'name': 'cpanel',
            'description': 'Inspect cPanel user environments — domains, SSL certs, ACL health',
            'stability': 'beta',
            'syntax': 'cpanel://USERNAME[/element]',
            'features': [
                'Filesystem-based — no WHM API or credentials required',
                'Overview: domain count, SSL summary, nginx config path',
                'Domain listing with docroots and type (addon/subdomain/main)',
                'Disk cert health from /var/cpanel/ssl/apache_tls/ (S2)',
                'nobody ACL check on every domain docroot (N1)',
                'JSON output for scripting',
                'Composable with nginx:// commands for full operator audits',
            ],
            'examples': [
                {
                    'uri': 'cpanel://USERNAME',
                    'description': 'Overview: domain count, SSL summary, nginx config path',
                },
                {
                    'uri': 'cpanel://USERNAME/domains',
                    'description': 'All domains with docroots and type (addon/subdomain/main)',
                },
                {
                    'uri': 'cpanel://USERNAME/ssl',
                    'description': 'Disk cert health per SSL domain',
                },
                {
                    'uri': 'cpanel://USERNAME/acl-check',
                    'description': 'nobody ACL check on every domain docroot (required for ACME renewal)',
                },
                {
                    'uri': 'cpanel://USERNAME/full-audit',
                    'description': 'Composite one-shot: ssl + ACL + nginx ACME in one pass; exits 2 on any failure',
                },
                {
                    'uri': 'cpanel://USERNAME/ssl --format=json',
                    'description': 'JSON output for scripting',
                },
                {
                    'uri': "cpanel://USERNAME/ssl?domain_type=addon",
                    'description': 'Filter to addon domain certs only (URI query param form)',
                },
                {
                    'uri': "cpanel://USERNAME/ssl?dns-verified",
                    'description': 'Exclude NXDOMAIN domains from SSL counts (URI form of --dns-verified)',
                },
                {
                    'uri': "cpanel://USERNAME/ssl?check-live",
                    'description': 'Cross-check disk certs against live TLS (URI form of --check-live)',
                },
                {
                    'uri': 'cpanel://help/api',
                    'description': 'WHM & cPanel API quick-reference — common commands, paths, domain types',
                },
            ],
            'elements': {
                '(none)': 'Overview: domain count, SSL summary, nginx config path',
                'domains': 'All addon/subdomain domains with docroots and type',
                'ssl': 'Disk cert health per domain from /var/cpanel/ssl/apache_tls/',
                'acl-check': 'nobody ACL status on every domain docroot',
                'full-audit': 'Composite: ssl + acl-check + nginx ACME in one pass; exits 2 on any failure',
                'help/api': 'WHM & cPanel API quick-reference — common commands, filesystem paths, domain types',
            },
            'workflows': [
                {
                    'name': 'Full cPanel User SSL Audit',
                    'description': 'Complete SSL and ACL health check for a user',
                    'steps': [
                        'reveal cpanel://USERNAME                    # Overview',
                        'reveal cpanel://USERNAME/acl-check          # ACL health',
                        'reveal cpanel://USERNAME/ssl                # Disk cert health',
                        'reveal /etc/nginx/conf.d/users/USERNAME.conf --validate-nginx-acme  # Composed audit',
                        'reveal /etc/nginx/conf.d/users/USERNAME.conf --cpanel-certs         # Disk vs live',
                        'reveal /etc/nginx/conf.d/users/USERNAME.conf --diagnose             # Error log audit',
                    ],
                },
            ],
            'notes': [
                'Must run as root or with read access to /var/cpanel/userdata/',
                'All operations are filesystem-based — no WHM API or network access',
                'nginx commands use plain file paths (e.g. reveal /etc/nginx/conf.d/users/USERNAME.conf)',
                'Use --validate-nginx-acme for the single-command "would have caught this" audit',
                'cpanel ACL check is filesystem-based (authoritative); nginx ACME audit also verifies config routing — use both',
            ],
            'see_also': [
                'reveal /etc/nginx/conf.d/users/USERNAME.conf --check-acl - N1 ACL check',
                'reveal /etc/nginx/conf.d/users/USERNAME.conf --validate-nginx-acme - Full ACME+ACL+SSL audit',
                'reveal /etc/nginx/conf.d/users/USERNAME.conf --cpanel-certs - Disk vs live cert compare',
                'reveal /etc/nginx/conf.d/users/USERNAME.conf --diagnose - Error log ACME/SSL audit',
            ],
        }
