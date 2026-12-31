"""nginx:// URI adapter — domain-centric nginx vhost inspection.

Provides a domain-centric view of nginx configuration, complementing
the existing file-path analyzer (reveal /etc/nginx/conf.d/domain.conf).

Usage:
    reveal nginx://app.example.com           # vhost summary
    reveal nginx://app.example.com/ports     # listening ports
    reveal nginx://app.example.com/upstream  # proxy_pass targets + reachability
    reveal nginx://app.example.com/auth      # auth_basic / auth_request directives
    reveal nginx://app.example.com/locations # location blocks
    reveal nginx://app.example.com/config    # full compiled config for this domain
    reveal nginx://                            # overview of all enabled sites
"""

import os
import re
import socket
import glob
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple
from reveal.reveal_types import CONTRACT_VERSION

from ..base import AdapterFlag, ResourceAdapter, register_adapter, register_renderer
from ..ssl.probe import probe_http_redirect
from ...utils.nginx_conf import find_blocks, read_listen, strip_comments
from ...utils.results import ResultBuilder
from ...rendering.adapters.nginx import NginxRenderer
from ...utils.path_utils import failure_of


# Common nginx config directories, in search priority order
_NGINX_SEARCH_DIRS = [
    '/etc/nginx/sites-enabled',
    '/etc/nginx/conf.d',
    '/usr/local/nginx/conf/sites-enabled',
    '/usr/local/etc/nginx/sites-enabled',
]

_NGINX_MAIN_CONFIGS = [
    '/etc/nginx/nginx.conf',
    '/usr/local/nginx/conf/nginx.conf',
    '/usr/local/etc/nginx/nginx.conf',
]

# Nginx includes all files in sites-enabled/, but only *.conf in conf.d/.
# Skip backup/temp files regardless.
_BACKUP_SUFFIXES = ('.bak', '.backup', '.old', '.disabled', '.orig', '~')
_ARTIFACT_SUFFIXES = _BACKUP_SUFFIXES + ('.tmp',)


_SCHEMA_OUTPUT_TYPES = [
    {
        'type': 'nginx_sites_overview',
        'description': 'List of all enabled nginx vhosts',
        'schema': {
            'type': 'object',
            'properties': {
                'type': {'type': 'string', 'const': 'nginx_sites_overview'},
                'sites': {
                    'type': 'array',
                    'items': {
                        'type': 'object',
                        'properties': {
                            'file': {'type': 'string'},
                            'domains': {'type': 'array', 'items': {'type': 'string'}},
                            'is_symlink': {'type': 'boolean'},
                            'enabled': {'type': 'boolean'},
                        }
                    }
                },
                'next_steps': {'type': 'array'},
            }
        }
    },
    {
        'type': 'nginx_vhost_summary',
        'description': 'Full vhost summary — ports, upstreams, auth, locations, warnings',
        'schema': {
            'type': 'object',
            'properties': {
                'type': {'type': 'string', 'const': 'nginx_vhost_summary'},
                'domain': {'type': 'string'},
                'config_file': {'type': 'string'},
                'symlink': {'type': 'object'},
                'ports': {'type': 'array'},
                'upstreams': {'type': 'object'},
                'auth': {'type': 'object'},
                'locations': {'type': 'array'},
                'warnings': {'type': 'array', 'items': {'type': 'string'}},
                'next_steps': {'type': 'array'},
            }
        }
    },
    {
        'type': 'nginx_vhost_not_found',
        'description': 'Domain not found in any nginx config',
        'schema': {
            'type': 'object',
            'properties': {
                'type': {'type': 'string', 'const': 'nginx_vhost_not_found'},
                'domain': {'type': 'string'},
                'searched': {'type': 'array'},
                'next_steps': {'type': 'array'},
            }
        }
    },
    {
        'type': 'nginx_vhost_ports',
        'description': 'Listening ports for domain',
        'schema': {
            'type': 'object',
            'properties': {
                'type': {'type': 'string', 'const': 'nginx_vhost_ports'},
                'domain': {'type': 'string'},
                'config_file': {'type': 'string'},
                'ports': {'type': 'array'},
            }
        }
    },
    {
        'type': 'nginx_vhost_upstream',
        'description': 'Upstream proxy_pass targets with reachability',
        'schema': {
            'type': 'object',
            'properties': {
                'type': {'type': 'string', 'const': 'nginx_vhost_upstream'},
                'domain': {'type': 'string'},
                'config_file': {'type': 'string'},
                'upstreams': {'type': 'object'},
            }
        }
    },
    {
        'type': 'nginx_vhost_auth',
        'description': 'Auth directives (auth_basic, auth_request)',
        'schema': {
            'type': 'object',
            'properties': {
                'type': {'type': 'string', 'const': 'nginx_vhost_auth'},
                'domain': {'type': 'string'},
                'config_file': {'type': 'string'},
                'auth': {'type': 'object'},
            }
        }
    },
    {
        'type': 'nginx_vhost_locations',
        'description': 'Location blocks with routing targets',
        'schema': {
            'type': 'object',
            'properties': {
                'type': {'type': 'string', 'const': 'nginx_vhost_locations'},
                'domain': {'type': 'string'},
                'config_file': {'type': 'string'},
                'locations': {'type': 'array'},
            }
        }
    },
    {
        'type': 'nginx_vhost_config',
        'description': 'Raw server block config text',
        'schema': {
            'type': 'object',
            'properties': {
                'type': {'type': 'string', 'const': 'nginx_vhost_config'},
                'domain': {'type': 'string'},
                'config_file': {'type': 'string'},
                'server_block': {'type': 'string'},
            }
        }
    },
    {
        'type': 'nginx_fleet_audit',
        'description': 'nginx:// --audit: fleet consistency matrix, one row per directive check',
        'schema': {
            'type': 'object',
            'properties': {
                'type': {'type': 'string', 'const': 'nginx_fleet_audit'},
                'nginx_conf': {'type': ['string', 'null']},
                'site_count': {'type': 'integer'},
                'matrix': {'type': 'array'},
                'snippet_consistency': {'type': 'array'},
                'has_gaps': {'type': 'boolean'},
            }
        }
    },
]

_SCHEMA_EXAMPLE_QUERIES = [
    {
        'uri': 'nginx://',
        'description': 'Overview of all enabled nginx vhosts',
        'output_type': 'nginx_sites_overview',
    },
    {
        'uri': 'nginx://example.com',
        'description': 'Full vhost summary (ports, upstreams, auth, locations)',
        'output_type': 'nginx_vhost_summary',
    },
    {
        'uri': 'nginx://example.com/ports',
        'description': 'Listening ports only',
        'element': 'ports',
        'output_type': 'nginx_vhost_ports',
    },
    {
        'uri': 'nginx://example.com/upstream',
        'description': 'proxy_pass targets with TCP reachability check',
        'element': 'upstream',
        'output_type': 'nginx_vhost_upstream',
    },
    {
        'uri': 'nginx://example.com/auth',
        'description': 'Auth directives (auth_basic, auth_request)',
        'element': 'auth',
        'output_type': 'nginx_vhost_auth',
    },
    {
        'uri': 'nginx://example.com/locations',
        'description': 'Location block routing table',
        'element': 'locations',
        'output_type': 'nginx_vhost_locations',
    },
    {
        'uri': 'nginx://example.com/config',
        'description': 'Raw nginx server block text',
        'element': 'config',
        'output_type': 'nginx_vhost_config',
    },
]

_SCHEMA_NOTES = [
    'Searches /etc/nginx/sites-enabled, /etc/nginx/conf.d, and common alternatives',
    'Domain lookup: matches server_name directives (exact + wildcard)',
    'Upstream reachability: TCP socket check to each backend',
    'Complements file-path analysis: reveal check /etc/nginx/conf.d/domain.conf',
]


def _iter_nginx_configs(search_dir: str):
    """Yield config file paths from a nginx config directory.

    Mirrors nginx's own include logic:
    - sites-enabled: all files (no extension filter)
    - conf.d and others: *.conf only (including one level of subdirectories,
      e.g. conf.d/users/ on cPanel/WHM servers)

    Skips backup/temp files in both cases.
    """
    is_sites_enabled = 'sites-enabled' in search_dir
    pattern = os.path.join(search_dir, '*')
    for path in sorted(glob.glob(pattern)):
        if os.path.isdir(path):
            # Recurse one level into subdirectories (e.g. conf.d/users/)
            for subpath in sorted(glob.glob(os.path.join(path, '*.conf'))):
                if not os.path.isfile(subpath):
                    continue
                name = os.path.basename(subpath)
                if any(name.endswith(s) or ('.backup' in name) for s in _BACKUP_SUFFIXES):
                    continue
                yield subpath
            continue
        if not os.path.isfile(path):
            continue
        name = os.path.basename(path)
        # Skip backup/temp files
        if any(name.endswith(s) or ('.backup' in name) for s in _BACKUP_SUFFIXES):
            continue
        # conf.d and other dirs: only .conf files
        if not is_sites_enabled and not name.endswith('.conf'):
            continue
        yield path


def _find_artifact_files(search_dir: str) -> List[str]:
    """Return paths of backup/temp files in a nginx config directory.

    Scans top-level and one level of subdirectories (e.g. conf.d/users/).
    These files are silently skipped by nginx but indicate housekeeping debt.
    """
    found = []
    pattern = os.path.join(search_dir, '*')
    for path in sorted(glob.glob(pattern)):
        if os.path.isdir(path):
            for subpath in sorted(glob.glob(os.path.join(path, '*'))):
                if not os.path.isfile(subpath):
                    continue
                name = os.path.basename(subpath)
                if any(name.endswith(s) for s in _ARTIFACT_SUFFIXES) or '.backup' in name:
                    found.append(subpath)
        elif os.path.isfile(path):
            name = os.path.basename(path)
            if any(name.endswith(s) for s in _ARTIFACT_SUFFIXES) or '.backup' in name:
                found.append(path)
    return found


def _config_file_has_domain(conf_file: str, domain: str) -> bool:
    """Return True if the config file has a server_name directive for domain."""
    try:
        content = Path(conf_file).read_text(errors='replace', encoding='utf-8')
    except OSError:
        return False
    return any(
        domain in m.group(1).split()
        for m in re.finditer(r'server_name\s+([^;]+);', content)
    )


def _find_config_for_domain(domain: str) -> Optional[str]:
    """Scan nginx config directories for the file that handles domain.

    Returns the path to the config file, or None if not found.
    """
    for search_dir in _NGINX_SEARCH_DIRS:
        if not os.path.isdir(search_dir):
            continue
        for conf_file in _iter_nginx_configs(search_dir):
            if _config_file_has_domain(conf_file, domain):
                return conf_file
    return None


def _extract_domains_from_content(content: str) -> List[str]:
    """Extract unique domain names from nginx server_name directives in content."""
    domains: List[str] = []
    for m in re.finditer(r'server_name\s+([^;]+);', strip_comments(content)):
        for name in m.group(1).split():
            if name not in ('_', 'localhost') and '.' in name and name not in domains:
                domains.append(name)
    return domains


def _resolve_symlink_info(path: str) -> Dict[str, Any]:
    """Return symlink information for a config file path."""
    p = Path(path)
    if p.is_symlink():
        try:
            target = os.readlink(path)
            resolved = str(p.resolve())
            return {'is_symlink': True, 'target': target, 'resolved': resolved, 'exists': p.exists()}
        except OSError:
            return {'is_symlink': True, 'target': '(unresolvable)', 'resolved': None, 'exists': False}
    return {'is_symlink': False, 'target': None, 'resolved': path, 'exists': p.exists()}


def _parse_server_block_for_domain(content: str, domain: str) -> Optional[str]:
    """Extract the server block(s) relevant to domain from nginx config content."""
    # Every server block, any nesting depth inside it, comments and quoted braces ignored
    # (BACK-1725: the regex this replaced read commented-out directives and stopped at a
    # quoted "}").
    matching = []
    for _, body in find_blocks(content, 'server'):
        sn_match = re.search(r'server_name\s+([^;]+);', body)
        if sn_match and domain in sn_match.group(1).split():
            matching.append('server {' + body + '}')
    return '\n\n'.join(matching) if matching else None


def _extract_ports(server_block: str) -> List[Dict[str, Any]]:
    """Extract listening ports from a server block."""
    ports = []
    raw_block = server_block  # certbot marks its lines with `# managed by Certbot` comments
    server_block = strip_comments(server_block)
    for m in re.finditer(r'listen\s+([^;]+);', server_block):
        spec = m.group(1).strip()
        is_ssl = read_listen(spec).tls
        port_match = re.match(r'(?:[\d.]+:)?(\d+)', spec)
        port = port_match.group(1) if port_match else spec
        entry: Dict[str, Any] = {
            'spec': spec,
            'port': port,
            'is_ssl': is_ssl,
        }
        # Detect HTTPS redirect pattern
        if not is_ssl and re.search(r'return\s+3\d\d\s+https://', server_block):
            entry['redirect_to_https'] = True
        # Detect certbot-managed SSL
        if is_ssl and re.search(r'letsencrypt', raw_block):
            entry['certbot_managed'] = True
        ports.append(entry)
    return ports


def _extract_upstreams_referenced(server_block: str) -> List[str]:
    """Find upstream names referenced by proxy_pass in a server block."""
    names = []
    for m in re.finditer(r'proxy_pass\s+http://(\w+)', server_block):
        name = m.group(1)
        if name not in names:
            names.append(name)
    return names


def _find_upstream_definitions(
    content: str,
    names: List[str],
    config_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Find upstream block definitions for the given names.

    Searches content first (the vhost file). If config_path is given and any
    names remain unresolved, scans sibling *.conf files in the same directory.
    Each entry gains a 'found_in' key: None means the vhost file, a path string
    means a sibling conf file, and raw=None means not found anywhere.
    """
    def _parse_upstream(text: str, name: str) -> Optional[Dict[str, Any]]:
        pattern = re.compile(
            rf'upstream\s+{re.escape(name)}\s*\{{([^}}]+)\}}',
            re.MULTILINE | re.DOTALL
        )
        m = pattern.search(text)
        if m:
            body = m.group(1)
            servers = [sm.group(1).strip() for sm in re.finditer(r'server\s+([^;]+);', body)]
            return {'servers': servers, 'raw': body.strip(), 'found_in': None}
        return None

    upstreams: Dict[str, Any] = {}
    for name in names:
        result = _parse_upstream(content, name)
        upstreams[name] = result if result else {'servers': [], 'raw': None, 'found_in': None}

    if config_path:
        unresolved = [n for n, d in upstreams.items() if d['raw'] is None]
        if unresolved:
            search_dir = os.path.dirname(os.path.abspath(config_path))
            norm_config = os.path.abspath(config_path)
            for cf in sorted(glob.glob(os.path.join(search_dir, '*.conf'))):
                if not unresolved:
                    break
                if os.path.abspath(cf) == norm_config:
                    continue
                try:
                    cf_content = Path(cf).read_text(errors='replace', encoding='utf-8')
                except OSError:
                    continue
                for name in list(unresolved):
                    result = _parse_upstream(cf_content, name)
                    if result:
                        result['found_in'] = cf
                        upstreams[name] = result
                        unresolved.remove(name)

    return upstreams


def _extract_cohosted_names(content: str, domain: str) -> List[str]:
    """Return server_names from OTHER server blocks in the same config file."""
    SERVER_BLOCK_RE = re.compile(
        r'(server\s*\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\})',
        re.MULTILINE | re.DOTALL
    )
    result: List[str] = []
    for m in SERVER_BLOCK_RE.finditer(content):
        block = m.group(1)
        sn_match = re.search(r'server_name\s+([^;]+);', block)
        if not sn_match:
            continue
        tokens = sn_match.group(1).split()
        if domain in tokens:
            continue
        for token in tokens:
            if token not in ('_', 'localhost') and token not in result:
                result.append(token)
    return result


def _check_upstream_reachability(upstream_def: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Check if upstream servers are TCP-reachable."""
    results = []
    for server_spec in upstream_def.get('servers', []):
        # Strip weight/backup/etc params
        addr = server_spec.split()[0]
        if ':' in addr:
            host, port_str = addr.rsplit(':', 1)
            try:
                port = int(port_str)
            except ValueError:
                port = 80
        else:
            host, port = addr, 80

        try:
            sock = socket.create_connection((host, port), timeout=3)
            sock.close()
            reachable = True
            error = None
        except (OSError, ValueError, OverflowError) as e:  # refused/timeout/DNS failure; ValueError for an unencodable host; OverflowError for a port outside 0-65535
            reachable = False
            error = str(e)  # boundary-ok: oserror-cause -- socket connect error, no filename

        results.append({
            'address': addr,
            'reachable': reachable,
            'error': error,
        })
    return results


def _extract_auth_directives(server_block: str) -> Dict[str, Any]:
    """Extract authentication directives from a server block."""
    auth: Dict[str, Any] = {
        'auth_basic': None,
        'auth_request': None,
        'locations_with_auth': [],
    }

    # Top-level auth_basic
    m = re.search(r'^[ \t]*auth_basic\s+"?([^";]+)"?\s*;', server_block, re.MULTILINE)
    if m:
        val = m.group(1).strip()
        auth['auth_basic'] = None if val.lower() == 'off' else val

    # Top-level auth_request
    m = re.search(r'^[ \t]*auth_request\s+([^;]+);', server_block, re.MULTILINE)
    if m:
        auth['auth_request'] = m.group(1).strip()

    # Location-level auth
    LOC_RE = re.compile(r'location\s+([^\{]+)\s*\{([^{}]*)\}', re.MULTILINE | re.DOTALL)
    for lm in LOC_RE.finditer(server_block):
        loc_path = lm.group(1).strip()
        loc_body = lm.group(2)
        loc_auth: Dict[str, Any] = {}
        ab = re.search(r'auth_basic\s+"?([^";]+)"?\s*;', loc_body)
        if ab:
            val = ab.group(1).strip()
            loc_auth['auth_basic'] = None if val.lower() == 'off' else val
        ar = re.search(r'auth_request\s+([^;]+);', loc_body)
        if ar:
            loc_auth['auth_request'] = ar.group(1).strip()
        if loc_auth:
            auth['locations_with_auth'].append({'path': loc_path, **loc_auth})

    return auth


def _extract_location_blocks(server_block: str) -> List[Dict[str, Any]]:
    """Extract location blocks with their targets."""
    locations = []
    # A server block's own locations: look inside the server wrapper if the text has one.
    bodies = [body for _, body in find_blocks(server_block, 'server')]
    scope = '\n'.join(bodies) if bodies else server_block
    for path, body in find_blocks(scope, 'location'):

        loc: Dict[str, Any] = {'path': path}

        pp = re.search(r'proxy_pass\s+([^;]+);', body)
        if pp:
            loc['target'] = pp.group(1).strip()
            loc['type'] = 'proxy'
        else:
            root = re.search(r'root\s+([^;]+);', body)
            alias = re.search(r'alias\s+([^;]+);', body)
            ret = re.search(r'return\s+([^;]+);', body)
            if alias:
                loc['target'] = alias.group(1).strip()
                loc['type'] = 'alias'
            elif root:
                loc['target'] = root.group(1).strip()
                loc['type'] = 'static'
            elif ret:
                loc['target'] = ret.group(1).strip()
                loc['type'] = 'return'
            else:
                loc['type'] = 'other'

        # Note auth overrides
        ab = re.search(r'auth_basic\s+"?([^";]+)"?\s*;', body)
        if ab:
            val = ab.group(1).strip()
            loc['auth_basic'] = None if val.lower() == 'off' else val

        locations.append(loc)

    return locations


def _detect_warnings(
    ports: List[Dict],
    upstreams: Dict,
    reachability: Dict,
    auth: Dict,
) -> List[str]:
    """Detect potential issues and return warning messages."""
    warnings = []

    # No HTTPS port
    has_https = any(p.get('is_ssl') for p in ports)
    has_http = any(not p.get('is_ssl') for p in ports)
    if has_http and not has_https:
        warnings.append("No HTTPS listener — traffic may be unencrypted")

    # Unreachable upstreams
    for name, reach_list in reachability.items():
        for srv in reach_list:
            if not srv['reachable']:
                warnings.append(f"Upstream '{name}' server {srv['address']} is not reachable: {srv['error']}")

    # auth_basic present (informational — user should verify it's intentional)
    if auth.get('auth_basic'):
        warnings.append(f"auth_basic active: \"{auth['auth_basic']}\" — verify this is intentional")

    return warnings


# A `listen` on port 443 or with the ssl parameter, on any port.
_TLS_LISTENER = r'\blisten\b(?=[^;]*(?:\b443\b|\bssl\b))[^;]*'

# Fleet audit check definitions
# (id, label, severity, per_site_pattern, consolidation_eligible, deprecated, action_template)
# consolidation_eligible: True if directive belongs in nginx.conf http{} and can be moved there
# deprecated: True if having this directive is the problem (inverted check, e.g. X-XSS-Protection)
_FLEET_CHECK_DEFS = [
    ('server_tokens', 'server_tokens off',         'MEDIUM',
     r'\bserver_tokens\s+off\b',     True,  False, 'Move to nginx.conf http{}'),
    ('hsts',          'Strict-Transport-Security', 'HIGH',
     r'\badd_header\s+Strict-Transport-Security\b', True, False, 'Move to nginx.conf http{}'),
    ('xcto',          'X-Content-Type-Options',    'MEDIUM',
     r'\badd_header\s+X-Content-Type-Options\b',  True,  False, 'Move to nginx.conf http{}'),
    ('xfo',           'X-Frame-Options',           'MEDIUM',
     r'\badd_header\s+X-Frame-Options\b',         True,  False, 'Move to nginx.conf http{}'),
    ('http2',         'http2 on 443 listener',     'LOW',
     _TLS_LISTENER + r'\bhttp2\b|\bhttp2\s+on\s*;', False, False,
     'Add per-site (certbot strips http2 on renewal)'),
    ('limit_req',     'limit_req applied',         'LOW',
     r'\blimit_req\s',                             False, False,
     'Add zones to nginx.conf, then limit_req per sensitive location'),
    ('xss_prot',      'X-XSS-Protection (depr.)', 'LOW',
     r'\badd_header\s+X-XSS-Protection\b',        False, True,
     'Remove — deprecated since 2019, ignored by Chrome'),
]


def _find_nginx_conf(main_configs: List[str]) -> Optional[str]:
    """Return the first readable nginx.conf path from the search list."""
    for path in main_configs:
        if os.path.isfile(path):
            return path
    return None


# Checks that apply only to some sites: a site whose config does not match the pattern is
# counted in neither sites_with nor sites_without of that row. http2 is set on a TLS
# listener (port 443 or the ssl parameter); a port-80-only site has none (BACK-2280).
# Browsers ignore an HSTS header sent over plain HTTP, so it is a TLS site's too (BACK-2322).
_FLEET_CHECK_APPLIES_TO = {
    'http2': _TLS_LISTENER,
    'hsts': _TLS_LISTENER,
}


def _audit_site_content(content: str) -> Dict[str, Optional[bool]]:
    """Check which fleet directives a single site config sets; a commented-out one is not set (BACK-2318).

    None for an unset directive that does not apply to the site (``_FLEET_CHECK_APPLIES_TO``).
    """
    content = strip_comments(content)
    checks: Dict[str, Optional[bool]] = {}
    for check_id, _label, _sev, pattern, _consol, _depr, _action in _FLEET_CHECK_DEFS:
        applies_to = _FLEET_CHECK_APPLIES_TO.get(check_id)
        if re.search(pattern, content, re.IGNORECASE):
            checks[check_id] = True
        else:
            checks[check_id] = None if applies_to and not re.search(applies_to, content, re.IGNORECASE) else False
    return checks


def _extract_includes(content: str) -> List[str]:
    """Return include directive paths from nginx config content."""
    return [
        m.group(1).strip()
        for m in re.finditer(r'\binclude\s+([^;]+);', strip_comments(content))
    ]


def _normalize_include(path: str) -> str:
    """Normalize an include path to a 2-component display key."""
    parts = path.replace('\\', '/').split('/')
    return '/'.join(parts[-2:]) if len(parts) > 1 else path


def _build_snippet_consistency(site_records: List[Dict], site_count: int) -> List[Dict]:
    """Find commonly-used include patterns and which sites are outliers."""
    if site_count == 0:
        return []
    from collections import Counter, defaultdict as _defaultdict
    counter: Counter = Counter()
    sites_having: Dict[str, List[str]] = _defaultdict(list)

    for record in site_records:
        label = record['domains'][0] if record['domains'] else os.path.basename(record['file'])
        seen: set = set()
        for raw in record['includes']:
            norm = _normalize_include(raw)
            if norm not in seen:
                seen.add(norm)
                counter[norm] += 1
                sites_having[norm].append(label)

    threshold = max(2, site_count * 0.25)
    all_labels = [
        (r['domains'][0] if r['domains'] else os.path.basename(r['file']))
        for r in site_records
    ]
    result = []
    for inc_norm, count in counter.most_common():
        if count < threshold:
            continue
        having = set(sites_having[inc_norm])
        missing = [l for l in all_labels if l not in having]
        result.append({
            'snippet': inc_norm,
            'sites_with': count,
            'sites_without': len(missing),
            'missing_from': missing,
        })
    return result


def _collect_site_records(search_dirs: List[str]) -> List[Dict]:
    """Read every enabled nginx site config under search_dirs into a record."""
    site_records: List[Dict] = []
    for search_dir in search_dirs:
        if not os.path.isdir(search_dir):
            continue
        for conf_file in _iter_nginx_configs(search_dir):
            try:
                content = Path(conf_file).read_text(errors='replace', encoding='utf-8')
            except OSError:
                continue
            site_records.append({
                'file': conf_file,
                'domains': _extract_domains_from_content(content),
                'checks': _audit_site_content(content),
                'includes': _extract_includes(content),
            })
    return site_records


def _read_global_directives(
        main_configs: List[str]) -> Tuple[Optional[str], Dict[str, bool], Optional[str]]:
    """Find nginx.conf and audit its global directives, if readable.

    Returns (path, checks, error): ``error`` says why a found nginx.conf was not
    audited, so its global checks read as "not checked", not as absent (BACK-1614).
    """
    nginx_conf_path = _find_nginx_conf(main_configs)
    global_checks: Dict[str, bool] = {}
    if nginx_conf_path:
        from ...analyzers.nginx import NginxAnalyzer
        try:
            analyzer = NginxAnalyzer(nginx_conf_path)
            for finding in analyzer.audit_global_directives():
                global_checks[finding['id']] = finding['present']
        except OSError as e:  # nginx.conf found but unreadable (permissions, as non-root)
            return nginx_conf_path, {}, failure_of(e).cause
    return nginx_conf_path, global_checks, None


def _fleet_site_label(r: Dict) -> str:
    return r['domains'][0] if r['domains'] else os.path.basename(r['file'])


def _fleet_action(deprecated: bool, any_site_has_it: bool, global_present: Optional[bool],
                  consolidation_opportunity: bool, http_block_eligible: bool, action_template: str) -> str:
    """The Action column of one fleet-audit row.

    Only checks that may live in nginx.conf http{} are ever sent there; per-site checks
    (http2 on a listener, limit_req) keep their own template even when no site has them.
    """
    if deprecated:
        return action_template if any_site_has_it else ''
    if global_present:
        return 'Globally set ✓'
    if consolidation_opportunity:
        return 'Move to nginx.conf http{}'
    if http_block_eligible and not any_site_has_it:
        return 'Add to nginx.conf http{}'
    return action_template


def _build_fleet_matrix(
    site_records: List[Dict], site_count: int, global_checks: Dict[str, bool]
) -> List[Dict]:
    """Cross-reference every fleet check against every site + the global config."""
    matrix = []
    for check_id, label, severity, _pattern, consol_eligible, deprecated, action_template in _FLEET_CHECK_DEFS:
        sites_with = [r for r in site_records if r['checks'].get(check_id) is True]
        sites_without = [r for r in site_records if r['checks'].get(check_id) is False]

        global_present = global_checks.get(check_id)  # None if nginx.conf not found

        consolidation_opportunity = (
            consol_eligible
            and global_present is False
            and bool(sites_with)
            and len(sites_with) >= len(sites_without)  # half of the sites the check applies to
        )

        action = _fleet_action(deprecated, bool(sites_with), global_present, consolidation_opportunity,
                               consol_eligible and site_count > 0, action_template)

        matrix.append({
            'id': check_id,
            'label': label,
            'severity': severity,
            'global_present': global_present,
            'deprecated': deprecated,
            'sites_with': len(sites_with),
            'sites_without': len(sites_without),
            'sites_not_applicable': site_count - len(sites_with) - len(sites_without),
            'sites_with_names': [_fleet_site_label(r) for r in sites_with],
            'sites_without_names': [_fleet_site_label(r) for r in sites_without],
            'consolidation_opportunity': consolidation_opportunity,
            'action': action,
        })
    return matrix


def _fleet_has_gaps(matrix: List[Dict]) -> bool:
    """Any missing directive that isn't a "deprecated header present" check."""
    return any(
        e['sites_without'] > 0 and not e['deprecated']
        for e in matrix
    ) or any(
        e['deprecated'] and e['sites_with'] > 0
        for e in matrix
    )


def _run_fleet_audit(
    search_dirs: List[str],
    main_configs: List[str],
) -> Dict[str, Any]:
    """Build the fleet consistency matrix across all enabled nginx site configs."""
    from datetime import date as _date

    site_records = _collect_site_records(search_dirs)
    site_count = len(site_records)

    nginx_conf_path, global_checks, nginx_conf_error = _read_global_directives(main_configs)

    matrix = _build_fleet_matrix(site_records, site_count, global_checks)

    return ResultBuilder.create(
        result_type='nginx_fleet_audit',
        source='nginx://',
        source_type='runtime',
        contract_version=CONTRACT_VERSION,
        data={
            'nginx_conf': nginx_conf_path,
            **({'nginx_conf_error': nginx_conf_error} if nginx_conf_error else {}),
            'site_count': site_count,
            'date': _date.today().isoformat(),
            'matrix': matrix,
            'snippet_consistency': _build_snippet_consistency(site_records, site_count),
            'has_gaps': _fleet_has_gaps(matrix),
        }
    )


@register_adapter('nginx')
@register_renderer(NginxRenderer)
class NginxUriAdapter(ResourceAdapter):
    """Adapter for domain-centric nginx vhost inspection (nginx://).

    Finds the nginx config file that handles a given domain and provides
    a structured summary: ports, upstreams, auth, location blocks.

    Usage:
        reveal nginx://app.example.com           # vhost summary
        reveal nginx://app.example.com/ports     # listening ports
        reveal nginx://app.example.com/upstream  # proxy_pass targets + reachability
        reveal nginx://app.example.com/auth      # auth directives
        reveal nginx://app.example.com/locations # location blocks
        reveal nginx://app.example.com/config    # raw filtered config
        reveal nginx://                            # overview of all enabled sites
    """
    HELP_CLUSTER = 'Infrastructure'

    # nginx CLI flags are valid on nginx config files (.conf/.ini/extensionless);
    # generic file routing rejects them on any other plain path. Example text is
    # generated uniformly from the flag name (unlike ssl://'s per-flag text).
    GUARDED_FLAG_CONTEXT = 'nginx config files'
    GUARDED_FLAG_HELP = 'nginx'
    GUARDED_FLAG_EXTENSIONS = frozenset({'.conf', '.ini', ''})

    LEGACY_INIT = False  # canonical (resource, query) signature — BACK-907
    CANONICAL_EMPTY_RESOURCE = ''  # bare nginx:// means "overview of all sites", not "."
    GUARDED_FLAGS = tuple(
        AdapterFlag(
            attr=attr,
            flag=flag,
            # nginx:// takes a domain, not a file, and ignores query parameters (BACK-2226),
            # so the only working form is the flag on a file path.
            examples=f"  reveal nginx.conf {flag}                    # with a .conf file",
        )
        for attr, flag in (
            ('check_acl', '--check-acl'),
            ('validate_nginx_acme', '--validate-nginx-acme'),
            ('check_conflicts', '--check-conflicts'),
            ('cpanel_certs', '--cpanel-certs'),
            ('diagnose', '--diagnose'),
            ('global_audit', '--global-audit'),
            # BACK-1207: 'audit'/'probe' are explicit named get_structure()
            # params (nginx-only per their own --help text) but were missing
            # from this list, so they were a silent no-op on a plain file path.
            ('audit', '--audit'),
            ('probe', '--probe'),
        )
    )

    @staticmethod
    def get_help() -> Dict[str, Any]:
        from ..help_data import load_help_data
        return load_help_data('nginx_uri') or {}

    @staticmethod
    def get_schema() -> Dict[str, Any]:
        """Machine-readable schema for nginx:// adapter — AI agent integration."""
        return {
            'adapter': 'nginx',
            'description': 'Domain-centric nginx vhost inspection — ports, upstreams, auth, locations',
            'uri_syntax': 'nginx://[<domain>[/<element>]]',
            'query_params': {},  # No query parameters
            'elements': {
                'ports': 'Listening ports (80/443, SSL, redirect)',
                'upstream': 'proxy_pass targets and reachability checks',
                'auth': 'auth_basic / auth_request directives',
                'locations': 'Location blocks with routing targets',
                'config': 'Full raw server block(s) for this domain',
            },
            'cli_flags': [],  # nginx:// has no extra CLI flags
            'supports_batch': False,
            'supports_advanced': False,
            'output_types': _SCHEMA_OUTPUT_TYPES,
            'example_queries': _SCHEMA_EXAMPLE_QUERIES,
            'notes': _SCHEMA_NOTES,
        }

    def __init__(self, resource: str = "", query: Optional[str] = None, **kwargs):
        """Initialize nginx adapter with domain (or empty for overview mode).

        Args:
            resource: domain[/element] — accepted with or without the nginx://
                prefix (_parse_connection_string strips it if present). May
                also carry an embedded '?query' when called directly with a
                full connection string (query=None in that case); router/
                canonical construction passes resource and query pre-split,
                so they're recombined here before parsing.
            query: Query string when resource and query arrive pre-split.
                nginx:// does not support query parameters — recombined only
                so the existing unsupported-query warning still fires.
        """
        connection_string = f"{resource}?{query}" if query else resource
        if not connection_string:
            connection_string = "nginx://"

        self.connection_string = connection_string
        self.domain: Optional[str] = None
        self.element: Optional[str] = kwargs.get('element')
        self._parse_connection_string(connection_string)

    def _parse_connection_string(self, uri: str) -> None:
        if uri.startswith('nginx://'):
            uri = uri[8:]

        # nginx:// with no domain → overview mode
        if not uri or uri == '/':
            self.domain = None
            return

        # Strip query params — nginx:// does not support them yet
        if '?' in uri:
            import sys
            uri, qs = uri.split('?', 1)
            print(f"Warning: nginx:// does not support query parameters (?{qs}) — ignoring", file=sys.stderr)

        parts = uri.split('/', 1)
        self.domain = parts[0] if parts[0] else None
        if len(parts) > 1 and parts[1]:
            self.element = parts[1]

    def _load_vhost(self) -> Tuple[Optional[str], Optional[str], Optional[str]]:
        """Find and load the nginx config for self.domain.

        Returns (config_path, content, server_block_content).
        """
        assert self.domain is not None
        config_path = _find_config_for_domain(self.domain)
        if not config_path:
            return None, None, None

        try:
            content = Path(config_path).read_text(errors='replace', encoding='utf-8')
        except OSError:
            return config_path, None, None

        server_block = _parse_server_block_for_domain(content, self.domain)
        return config_path, content, server_block

    def get_structure(
        self,
        audit: bool = False,
        only_failures: bool = False,
        probe: bool = False,
        **kwargs,
    ) -> Dict[str, Any]:
        """Get nginx vhost summary for the domain.

        Args:
            audit: Run fleet consistency audit across all enabled vhosts.
            only_failures: Filter to gap rows (used with audit=True).
            probe: Issue live HTTP probe to verify redirect chain and security
                   headers. Only applies when a domain is specified.
        """
        if self.domain is None:
            if audit:
                result = _run_fleet_audit(_NGINX_SEARCH_DIRS, _NGINX_MAIN_CONFIGS)
                result['only_failures'] = only_failures
                return result
            return self._get_overview()

        if self.element:
            result = self.get_element(self.element)
            if result is not None:
                return result
            raise ValueError(f"Unknown element: {self.element}. Use: ports, upstream, auth, locations, config")

        result = self._get_vhost_summary()
        if probe:
            result['http_probe'] = probe_http_redirect(self.domain)
        return result

    def _get_overview(self) -> Dict[str, Any]:
        """List all enabled nginx sites."""
        sites = []
        artifact_files: List[str] = []
        for search_dir in _NGINX_SEARCH_DIRS:
            if not os.path.isdir(search_dir):
                continue
            for conf_file in _iter_nginx_configs(search_dir):
                try:
                    content = Path(conf_file).read_text(errors='replace', encoding='utf-8')
                except OSError:
                    continue

                domains = _extract_domains_from_content(content)
                symlink_info = _resolve_symlink_info(conf_file)
                sites.append({
                    'file': conf_file,
                    'domains': domains,
                    'is_symlink': symlink_info['is_symlink'],
                    'enabled': symlink_info['exists'],
                })
            artifact_files.extend(_find_artifact_files(search_dir))

        next_steps = [
            "Inspect a specific domain: reveal nginx://DOMAIN",
            "Check SSL certs across all nginx: reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check",
        ]
        if artifact_files:
            next_steps.append(
                f"Housekeeping: {len(artifact_files)} backup/temp file(s) found — review and remove"
            )

        return ResultBuilder.create(
            result_type='nginx_sites_overview',
            source='nginx://',
            source_type='runtime',
            contract_version=CONTRACT_VERSION,
            data={
                'sites': sites,
                'artifact_files': artifact_files,
                'next_steps': next_steps,
            }
        )

    def _vhost_not_found(self, config_path: Optional[str]) -> Dict[str, Any]:
        """The failed result for a domain with no config, or none of whose server blocks match.

        A lookup miss fails like env://NAME's and help://TOPIC's (BACK-1523): the router
        exits 1 on its error; the rest is the detail its renderer adds. The vhost view and
        its elements (`nginx://<host>/upstream`) share it -- the element form returned a
        bare dict with no error and exited 0 (BACK-1592)."""
        assert self.domain is not None
        if config_path is None:
            data: Dict[str, Any] = {
                'error': f"No nginx config found for '{self.domain}'",
                'domain': self.domain,
                'searched': _NGINX_SEARCH_DIRS,
                'next_steps': [
                    "Check if nginx is installed: which nginx",
                    f"Manually find config: grep -r 'server_name {self.domain}' /etc/nginx/",
                    "Inspect a specific file: reveal /etc/nginx/conf.d/yourfile.conf",
                ],
            }
        else:
            data = {
                'error': f"No nginx server block matched '{self.domain}' in {config_path}",
                'domain': self.domain,
                'config_file': config_path,
                'note': 'Config file found but no server block matched this domain',
                'next_steps': [f"Inspect the file: reveal {config_path}"],
            }
        return ResultBuilder.create(
            result_type='nginx_vhost_not_found',
            source=f'nginx://{self.domain}',
            source_type='runtime',
            contract_version=CONTRACT_VERSION,
            errors=[{'code': 'element_not_found', 'message': data['error']}],
            data=data,
        )

    def _get_vhost_summary(self) -> Dict[str, Any]:
        """Build the main vhost summary."""
        assert self.domain is not None
        config_path, content, server_block = self._load_vhost()
        if config_path is None or server_block is None:
            return self._vhost_not_found(config_path)

        symlink_info = _resolve_symlink_info(config_path)
        ports = _extract_ports(server_block)
        upstream_names = _extract_upstreams_referenced(server_block)
        upstream_defs = _find_upstream_definitions(content, upstream_names, config_path=config_path)
        reachability = {name: _check_upstream_reachability(defn) for name, defn in upstream_defs.items()}
        auth = _extract_auth_directives(server_block)
        locations = _extract_location_blocks(server_block)
        warnings = _detect_warnings(ports, upstream_defs, reachability, auth)

        # BACK-258: warn when upstream is referenced but not found anywhere
        for name, defn in upstream_defs.items():
            if defn.get('raw') is None:
                search_dir = os.path.dirname(os.path.abspath(config_path))
                warnings.append(
                    f"Upstream '{name}' referenced by proxy_pass but definition not found"
                    f" — searched vhost file and {search_dir}/*.conf"
                )

        # BACK-259: surface other server names co-hosted in the same config file
        also_serves = _extract_cohosted_names(content, self.domain)

        result = ResultBuilder.create(
            result_type='nginx_vhost_summary',
            source=f'nginx://{self.domain}',
            source_type='runtime',
            contract_version=CONTRACT_VERSION,
            data={
                'domain': self.domain,
                'config_file': config_path,
                'symlink': symlink_info,
                'ports': ports,
                'upstreams': {
                    name: {
                        'definition': defn,
                        'reachability': reachability.get(name, []),
                    }
                    for name, defn in upstream_defs.items()
                },
                'auth': auth,
                'locations': locations,
                'warnings': warnings,
                'next_steps': [
                    f"reveal nginx://{self.domain}/upstream  # upstream health detail",
                    f"reveal nginx://{self.domain}/config    # full compiled config",
                    f"reveal ssl://{self.domain} --check     # cert detail",
                ],
            }
        )
        if also_serves:
            result['also_serves'] = also_serves
        return result

    def get_element(self, element_name: str, **kwargs) -> Optional[Dict[str, Any]]:
        assert self.domain is not None
        config_path, content, server_block = self._load_vhost()

        if config_path is None or server_block is None:
            return {**self._vhost_not_found(config_path), 'element': element_name}

        handlers = {
            'ports': self._element_ports,
            'upstream': self._element_upstream,
            'auth': self._element_auth,
            'locations': self._element_locations,
            'config': self._element_config,
        }

        handler = handlers.get(element_name)
        if handler:
            return handler(config_path, content, server_block)
        return None

    def _element_ports(self, config_path: str, content: str, server_block: str) -> Dict[str, Any]:
        ports = _extract_ports(server_block)
        return {
            'type': 'nginx_vhost_ports',
            'domain': self.domain,
            'config_file': config_path,
            'ports': ports,
            'next_steps': [
                f"reveal nginx://{self.domain}           # full vhost summary",
                f"reveal ssl://{self.domain} --check     # SSL cert detail",
            ],
        }

    def _element_upstream(self, config_path: str, content: str, server_block: str) -> Dict[str, Any]:
        upstream_names = _extract_upstreams_referenced(server_block)
        upstream_defs = _find_upstream_definitions(content, upstream_names, config_path=config_path)
        reachability = {name: _check_upstream_reachability(defn) for name, defn in upstream_defs.items()}
        upstream_warnings = []
        for name, defn in upstream_defs.items():
            if defn.get('raw') is None:
                search_dir = os.path.dirname(os.path.abspath(config_path))
                upstream_warnings.append(
                    f"Upstream '{name}' not found in vhost file or {search_dir}/*.conf"
                )
        result = {
            'type': 'nginx_vhost_upstream',
            'domain': self.domain,
            'config_file': config_path,
            'upstreams': {
                name: {
                    'definition': defn,
                    'reachability': reachability.get(name, []),
                }
                for name, defn in upstream_defs.items()
            },
            'next_steps': [
                f"reveal nginx://{self.domain}  # full vhost summary",
            ],
        }
        if upstream_warnings:
            result['warnings'] = upstream_warnings
        return result

    def _element_auth(self, config_path: str, content: str, server_block: str) -> Dict[str, Any]:
        auth = _extract_auth_directives(server_block)
        return {
            'type': 'nginx_vhost_auth',
            'domain': self.domain,
            'config_file': config_path,
            'auth': auth,
            'next_steps': [
                f"reveal nginx://{self.domain}  # full vhost summary",
            ],
        }

    def _element_locations(self, config_path: str, content: str, server_block: str) -> Dict[str, Any]:
        locations = _extract_location_blocks(server_block)
        return {
            'type': 'nginx_vhost_locations',
            'domain': self.domain,
            'config_file': config_path,
            'locations': locations,
            'next_steps': [
                f"reveal nginx://{self.domain}           # full vhost summary",
                f"reveal nginx://{self.domain}/upstream  # upstream health",
            ],
        }

    def _element_config(self, config_path: str, content: str, server_block: str) -> Dict[str, Any]:
        return {
            'type': 'nginx_vhost_config',
            'domain': self.domain,
            'config_file': config_path,
            'server_block': server_block,
            'next_steps': [
                f"reveal nginx://{self.domain}  # structured summary",
                f"reveal check {config_path}    # run N-rules on full file",
            ],
        }

    def get_available_elements(self) -> List[Dict[str, str]]:
        domain = self.domain or 'example.com'
        return [
            {'name': 'ports', 'description': 'Listening ports (80/443, SSL, redirect)',
             'example': f'reveal nginx://{domain}/ports'},
            {'name': 'upstream', 'description': 'proxy_pass targets and reachability',
             'example': f'reveal nginx://{domain}/upstream'},
            {'name': 'auth', 'description': 'auth_basic / auth_request directives',
             'example': f'reveal nginx://{domain}/auth'},
            {'name': 'locations', 'description': 'Location blocks with targets',
             'example': f'reveal nginx://{domain}/locations'},
            {'name': 'config', 'description': 'Full server block(s) for this domain',
             'example': f'reveal nginx://{domain}/config'},
        ]
