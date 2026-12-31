"""Nginx configuration file analyzer."""

import os
import re
import shutil
import subprocess
from functools import cached_property
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
from ..base import FileAnalyzer
from ..registry import register
from ..utils.nginx_conf import (ConfBlock, block_header, block_statements, brace_delta, conf_blocks, is_balanced, line_statements, nginx_listens, strip_comments,
                                without_lua)
from ..utils.results import ResultBuilder
from reveal.reveal_types import CONTRACT_VERSION


# Pattern matching ACME challenge location paths
_ACME_PATH_RE = re.compile(r'^\.well-known[/\\]acme-challenge/?$')


def _check_nobody_access(path: str) -> Dict[str, Any]:
    """Check if the nobody user can read files at path.

    Checks standard Unix other-execute bits on every directory component
    and other-read on the final target.  Also tries getfacl for ACL entries
    that could grant access to nobody even without world bits.

    Returns:
        {'status': 'ok'|'denied'|'not_found'|'error',
         'message': str,
         'failing_path': str or None}
    """
    p = Path(path)
    if not p.exists():
        return {'status': 'not_found', 'message': f'Path not found: {path}',
                'failing_path': path}

    # Walk every directory component from / to target, checking execute (traverse) bit
    check = Path('/')
    for part in p.parts[1:]:
        check = check / part
        if not check.exists():
            return {'status': 'not_found',
                    'message': f'Component not found: {check}',
                    'failing_path': str(check)}
        if check.is_dir():
            mode = os.stat(check).st_mode
            can_traverse = bool(mode & 0o001)  # other-execute
            # Check extended ACL as fallback (Linux only)
            if not can_traverse:
                acl_grants = _acl_grants_nobody(str(check), 'x')
                if not acl_grants:
                    acl_note = 'getfacl unavailable or failed, ACL check skipped' if acl_grants is None else 'no ACL entry'
                    return {
                        'status': 'denied',
                        'message': (
                            f'nobody cannot traverse {check} '
                            f'(mode {oct(mode)[-3:]}, {acl_note})'
                        ),
                        'failing_path': str(check),
                    }

    # Final target: need read (+ execute for directories)
    mode = os.stat(p).st_mode
    if p.is_dir():
        can_read = bool(mode & 0o005)  # other r-x
    else:
        can_read = bool(mode & 0o004)  # other r--
    if not can_read:
        acl_grants = _acl_grants_nobody(str(p), 'r')
        if not acl_grants:
            acl_note = 'getfacl unavailable or failed, ACL check skipped' if acl_grants is None else 'no ACL entry'
            return {
                'status': 'denied',
                'message': (
                    f'nobody cannot read {p} '
                    f'(mode {oct(mode)[-3:]}, {acl_note})'
                ),
                'failing_path': str(p),
            }

    return {'status': 'ok', 'message': 'nobody has read access', 'failing_path': None}


def _acl_grants_nobody(path: str, perm: str) -> Optional[bool]:
    """Return True if getfacl shows nobody or other has the given permission.

    perm: 'r', 'w', or 'x'
    Returns None if getfacl is not installed or could not be run (ACL check
    skipped, not "checked, clean"). Returns False if getfacl ran but found no
    matching grant (BACK-1614: a timeout used to return False).
    """
    if shutil.which('getfacl') is None:
        return None
    try:
        result = subprocess.run(
            ['getfacl', '--omit-header', path],
            capture_output=True, text=True, timeout=3, encoding='utf-8', errors='replace',
        )
        if result.returncode != 0:
            return False
        for line in result.stdout.splitlines():  # boundary-ok: splitlines -- nginx -T subprocess stdout
            # Lines like: user:nobody:r-x  or  other::r-x
            if line.startswith(('user:nobody:', 'other::')) and perm in line.split(':', 2)[-1]:
                return True
    except (OSError, subprocess.SubprocessError):  # couldn't run, or timed out: not checked
        return None
    return False


@register('.conf', name='Nginx', icon='')
class NginxAnalyzer(FileAnalyzer):
    """Nginx configuration file analyzer.

    Extracts server blocks, locations, upstreams, and key directives.
    """

    @cached_property
    def _conf_lines(self) -> List[str]:
        """The file's lines as the line readers below take them: the Lua of a ``*_by_lua_block`` blanked (BACK-3162)."""
        return without_lua('\n'.join(self.lines)).split('\n')

    @cached_property
    def _blocks(self) -> Dict[Tuple[str, int], ConfBlock]:
        """The file's blocks by name and first line; of two of one name on a line, the first."""
        return {(block.name, block.line): block for block in reversed(conf_blocks('\n'.join(self._conf_lines)))}

    def _apply_server_block_line(self, line: str, info: Dict[str, Any]) -> None:
        """Apply one line's directives to server_info in-place."""
        if line.startswith('server_name '):
            m = re.match(r'server_name\s+(.*?);', line)
            if m:
                domains = [d.strip() for d in m.group(1).split() if d.strip()]
                info['domains'] = domains
                info['name'] = domains[0] if domains else 'unknown'
        elif line.startswith('ssl_certificate_key '):
            m = re.match(r'ssl_certificate_key\s+(.*?);', line)
            if m:
                info['key_path'] = m.group(1).strip()
        elif line.startswith('ssl_certificate '):
            m = re.match(r'ssl_certificate\s+(.*?);', line)
            if m:
                info['cert_path'] = m.group(1).strip()

    def _parse_server_block(self, line_num: int) -> Dict[str, Any]:
        """Parse server block starting at line_num."""
        server_info = {
            'line': line_num,
            'name': 'unknown',
            'port': None,
            'ports': [],
            'domains': [],
            'is_ssl': False,
            'cert_path': None,
            'key_path': None,
        }
        for j in range(line_num, min(line_num + 30, len(self._conf_lines) + 1)):
            next_line = self._conf_lines[j-1].strip()
            self._apply_server_block_line(next_line, server_info)
            if next_line == '}' and j > line_num:
                break
        self._apply_listens(line_num, server_info)
        return server_info

    def _apply_listens(self, line_num: int, info: Dict[str, Any]) -> None:
        """The server's ``listen`` directives: ``ports`` is the number of each that has one, ``port`` the first of them, and
        ``is_ssl`` whether one is a TLS listener (``NginxListen.tls``). The text label is the first one's address as written."""
        block = self._blocks.get(('server', line_num))
        listens = nginx_listens(block) if block else []
        info['ports'] = [listen.port for listen in listens if listen.port is not None]
        info['port'] = next(iter(info['ports']), None)
        info['is_ssl'] = any(listen.tls for listen in listens)
        label = listens[0].args.split()[0] if listens else 'unknown'
        info['signature'] = f" [{label}{' (SSL)' if label == '443' else ''}]"

    def _parse_location_block(self, line_num: int, path: str, current_server: Optional[Dict]) -> Dict[str, Any]:
        """Parse location block starting at line_num."""
        loc_info = {
            'line': line_num,
            'name': path,
            'path': path,
            'server': current_server['name'] if current_server else 'unknown'
        }
        # The first proxy_pass or root inside this block; a one-line block counts, and the
        # next block's directive is not this one's (BACK-2246)
        for _, _, directive in block_statements(self._conf_lines, line_num - 1):
            match = re.match(r'(proxy_pass|root)\s+(.*)', directive)
            if match:
                proxy, value = match.group(1) == 'proxy_pass', match.group(2).strip()
                loc_info['target'] = value if proxy else f"static: {value}"
                break
        return loc_info

    @staticmethod
    def _accumulate_pending(
        stripped: str, pending_key: str, pending_parts: List[str], directives: Dict[str, str]
    ) -> tuple:
        """Accumulate one continuation line into a multi-line directive.

        Returns (pending_key, pending_parts) — both reset to (None, []) when ';' terminates.
        """
        pending_parts.append(stripped.rstrip(';').rstrip())
        if ';' in stripped:
            directives[pending_key] = ' '.join(pending_parts)
            return None, []
        return pending_key, pending_parts

    @staticmethod
    def _try_capture_direct_directive(
        stripped: str, depth: int, directives: Dict[str, str], pending_key: Optional[str], pending_parts: List[str]
    ) -> tuple:
        """Capture a direct-child directive at depth 1, starting multi-line if needed.

        Returns updated (pending_key, pending_parts).
        """
        if depth != 1 or stripped.count('{') > 0 or stripped.startswith('}'):
            return pending_key, pending_parts
        m = re.match(r'^([\w_-]+)\s+(.+)', stripped)
        if not m:
            return pending_key, pending_parts
        key, rest = m.group(1), m.group(2)
        if ';' in stripped:
            directives[key] = rest.rstrip(';').rstrip()
        else:
            pending_key = key
            pending_parts = [rest.rstrip()]
        return pending_key, pending_parts

    def _parse_block_directives(self, block_name: str) -> Dict[str, str]:
        """Parse key-value directives from a top-level named block (e.g. http, events).

        Collects only direct-child directives (depth 1 inside the block),
        skipping nested blocks like server{}, map{}, upstream{}.
        Handles multi-line directives (e.g. log_format spanning multiple lines).

        Returns:
            Dict mapping directive name -> value string (without trailing semicolon).
        """
        directives: Dict[str, str] = {}
        depth = 0
        in_block = False
        block_pattern = re.compile(r'^' + re.escape(block_name) + r'\s*\{')
        pending_key: Optional[str] = None
        pending_parts: List[str] = []

        for line in self._conf_lines:
            stripped = line.strip()
            if not stripped or stripped.startswith('#'):
                continue

            if not in_block and depth == 0 and block_pattern.match(stripped):
                in_block = True
                depth += stripped.count('{') - stripped.count('}')
                continue

            if not in_block:
                continue

            if pending_key is not None:
                pending_key, pending_parts = self._accumulate_pending(stripped, pending_key, pending_parts, directives)
                continue

            pending_key, pending_parts = self._try_capture_direct_directive(
                stripped, depth, directives, pending_key, pending_parts
            )
            depth += stripped.count('{') - stripped.count('}')
            if depth <= 0:
                break

        return directives

    def _try_capture_main_directive(
        self, stripped: str, opens: int, directives: Dict[str, str]
    ) -> Tuple[Optional[str], List[str]]:
        """Capture a top-level directive at main context (depth 0).

        Returns (pending_key, pending_parts) if a multi-line directive was started,
        else (None, []).
        """
        if opens != 0:
            return None, []
        if ';' in stripped:
            match = re.match(r'^([\w_-]+)\s+(.+?)\s*;', stripped)
            if match:
                directives[match.group(1)] = match.group(2)
            return None, []
        # Multi-line start
        match = re.match(r'^([\w_-]+)\s+(.+)', stripped)
        if match:
            return match.group(1), [match.group(2).rstrip()]
        return None, []

    def _parse_main_directives(self) -> Dict[str, str]:
        """Parse key-value directives at the main (outermost) context — depth 0.

        Captures directives like user, worker_processes, error_log, pid in
        nginx.conf, and ssl_protocols, client_max_body_size, etc. in vhost
        include files. Skips block openers (events{}, http{}, map{}, etc.)

        Returns:
            Dict mapping directive name -> value string (without trailing semicolon).
        """
        directives: Dict[str, str] = {}
        depth = 0
        pending_key: Optional[str] = None
        pending_parts: List[str] = []

        for line in self._conf_lines:
            stripped = line.strip()
            if not stripped or stripped.startswith('#'):
                continue

            if pending_key is not None:
                # Continuation of multi-line directive
                pending_parts.append(stripped.rstrip(';').rstrip())
                depth += stripped.count('{') - stripped.count('}')
                if ';' in stripped:
                    directives[pending_key] = ' '.join(pending_parts)
                    pending_key = None
                    pending_parts = []
                continue

            opens = stripped.count('{')
            closes = stripped.count('}')

            if depth == 0 and not stripped.startswith('}'):
                pending_key, pending_parts = self._try_capture_main_directive(
                    stripped, opens, directives
                )

            depth += opens - closes

        return directives

    def _parse_upstream_servers(self, line_num: int) -> Dict[str, Any]:
        """Parse upstream block body, extracting server entries and key settings.

        Args:
            line_num: 1-based line number where the upstream block starts.

        Returns:
            Dict with 'servers' (list of dicts with 'address' + optional 'params')
            and 'settings' (dict of other directives like keepalive).
        """
        servers: List[Dict[str, str]] = []
        settings: Dict[str, str] = {}
        depth = 0

        for i in range(line_num - 1, len(self._conf_lines)):
            line = self._conf_lines[i]
            stripped = line.strip()
            depth += stripped.count('{') - stripped.count('}')

            if depth <= 0 and i >= line_num:
                break

            if not stripped or stripped.startswith('#') or '{' in stripped:
                continue

            if stripped.startswith('server '):
                entry = self._build_upstream_server_entry(stripped)
                if entry:
                    servers.append(entry)
            elif ';' in stripped:
                m = re.match(r'^([\w_-]+)\s+(.+?)\s*;', stripped)
                if m:
                    settings[m.group(1)] = m.group(2)

        return {'servers': servers, 'settings': settings}

    @staticmethod
    def _build_upstream_server_entry(stripped: str) -> Optional[Dict[str, str]]:
        """Parse an upstream server directive into an entry dict, or None."""
        match = re.match(r'server\s+(\S+)(.*?)\s*;', stripped)
        if not match:
            return None
        addr = match.group(1)
        params = match.group(2).strip()
        entry: Dict[str, str] = {'address': addr}
        if params:
            entry['params'] = params
        return entry

    def _try_parse_map_block(self, stripped: str) -> Optional[Dict[str, str]]:
        """Try to parse map block source/target variables from line."""
        match = re.match(r'map\s+(\S+)\s+(\S+)\s*\{', stripped)
        if match:
            return {'source': match.group(1), 'target': match.group(2)}
        return None

    def _is_top_level_comment(self, stripped: str, line_num: int) -> bool:
        """Check if line is a top-level comment header."""
        return stripped.startswith('#') and line_num <= 10 and len(stripped) > 3

    def _is_server_block_start(self, stripped: str) -> bool:
        """Check if line starts a server block."""
        return block_header(stripped, 'server') is not None

    def _try_parse_location_block(self, stripped: str) -> Optional[str]:
        """Try to parse location path from line."""
        return block_header(stripped, 'location') or None

    def _try_parse_upstream_block(self, stripped: str) -> Optional[str]:
        """Try to parse upstream name from line."""
        match = re.match(r'upstream\s+(\S+)\s*\{', stripped)
        return match.group(1) if match else None

    def _process_comment(self, comments: List, stripped: str, line_num: int) -> None:
        """Process and add comment to list if it's a top-level header."""
        if self._is_top_level_comment(stripped, line_num):
            comments.append({'line': line_num, 'text': stripped[1:].strip()})

    def _process_server_block(self, servers: List, line_num: int) -> tuple:
        """Process server block and return (server_info, should_enter_server)."""
        server_info = self._parse_server_block(line_num)
        servers.append(server_info)
        return server_info, True

    def _process_location_block(self, locations: List, stripped: str, line_num: int,
                                 in_server: bool, brace_depth: int, current_server: Optional[Dict]) -> None:
        """Process location block if inside server context."""
        if in_server and brace_depth > 0 and 'location ' in stripped:
            location_path = self._try_parse_location_block(stripped)
            if location_path:
                loc_info = self._parse_location_block(line_num, location_path, current_server)
                locations.append(loc_info)

    def _process_map_block(self, maps: List, stripped: str, line_num: int) -> None:
        """Process map block if detected, appending to maps list."""
        if 'map ' not in stripped or '{' not in stripped:
            return
        map_info = self._try_parse_map_block(stripped)
        if map_info:
            maps.append({
                'line_start': line_num,
                'line_end': line_num,
                'name': f"{map_info['source']} → {map_info['target']}",
                'source_var': map_info['source'],
                'target_var': map_info['target'],
            })

    def _process_upstream_block(self, upstreams: List, stripped: str, line_num: int) -> None:
        """Process upstream block if detected, extracting server entries and settings."""
        if 'upstream ' in stripped and '{' in stripped:
            upstream_name = self._try_parse_upstream_block(stripped)
            if upstream_name:
                detail = self._parse_upstream_servers(line_num)
                servers = detail['servers']
                settings = detail['settings']
                if servers:
                    first = servers[0]['address']
                    sig = f" [{first}]" if len(servers) == 1 else f" [{first}, +{len(servers)-1} more]"
                else:
                    sig = ''
                upstreams.append({
                    'line': line_num,
                    'name': upstream_name,
                    'servers': servers,
                    'settings': settings,
                    'signature': sig,
                })

    def get_structure(self, **kwargs) -> Dict[str, Any]:
        """Extract nginx config structure."""
        servers: List[Dict[str, Any]] = []
        locations: List[Dict[str, Any]] = []
        upstreams: List[Dict[str, Any]] = []
        maps: List[Dict[str, Any]] = []
        comments: List[Dict[str, Any]] = []

        current_server = None
        in_server = False
        brace_depth = 0

        for i, line in enumerate(self._conf_lines, 1):
            stripped = line.strip()
            self._process_comment(comments, stripped, i)

            # Block structure comes from the code on the line: a commented-out
            # `# server {` opens nothing and a quoted "}" closes nothing (BACK-1725).
            code = strip_comments(stripped).strip()
            brace_depth += brace_delta(code)

            if self._is_server_block_start(code):
                current_server, in_server = self._process_server_block(servers, i)
            else:
                self._process_location_block(locations, code, i, in_server, brace_depth, current_server)
                self._process_upstream_block(upstreams, code, i)
                self._process_map_block(maps, code, i)

            # Reset server context when we exit server block
            if in_server and brace_depth == 0:
                in_server = False
                current_server = None

        unbalanced = not is_balanced(self.content)
        main_directives = self._parse_main_directives()
        http_directives = self._parse_block_directives('http')
        events_directives = self._parse_block_directives('events')

        result: Dict[str, Any] = ResultBuilder.create(
            result_type='nginx_structure',
            source=self.path,
            data={'comments': comments},
            contract_version=CONTRACT_VERSION,
            parse_mode='regex',
            confidence=0.5 if unbalanced else 1.0,
            warnings=[{
                'type': 'unbalanced_braces',
                'code': 'unbalanced_braces',
                'message': 'Braces do not balance (an unterminated block or an extra "}"); '
                           'the servers and locations listed may be incomplete',
            }] if unbalanced else None,
        )
        if unbalanced:
            result['_has_errors'] = True  # `check` must not read this as a clean bill (BACK-3089)
        if main_directives:
            result['main_directives'] = main_directives
        result['servers'] = servers
        result['locations'] = locations
        result['upstreams'] = upstreams
        if maps:
            result['maps'] = maps
        if http_directives:
            result['directives'] = http_directives
        if events_directives:
            result['events_directives'] = events_directives

        # N3: filter to a single server block if requested (--server-name)
        domain_filter = kwargs.get('server_name')
        if domain_filter:
            result = self._filter_structure_by_domain(result, domain_filter)

        return result

    def _filter_structure_by_domain(self, structure: Dict[str, Any], domain: str) -> Dict[str, Any]:
        """Return structure filtered to server blocks matching domain (N3)."""
        all_servers = structure.get('servers', [])
        matching = [
            s for s in all_servers
            if domain in s.get('domains', []) or s.get('name') == domain
        ]
        if not matching:
            filtered = dict(structure)
            filtered['servers'] = []
            filtered['locations'] = []
            filtered['_domain_filter'] = domain
            filtered['_domain_not_found'] = True
            filtered['_total_server_blocks'] = len(all_servers)
            return filtered

        matching_names = {s['name'] for s in matching}
        matching_locs = [
            loc for loc in structure.get('locations', [])
            if loc.get('server') in matching_names
        ]
        filtered = dict(structure)
        filtered['servers'] = matching
        filtered['locations'] = matching_locs
        filtered['_domain_filter'] = domain
        return filtered

    def extract_ssl_domains(self, canonical_only: bool = False) -> List[str]:
        """Extract all SSL-enabled domains from nginx config.

        Args:
            canonical_only: When True, return only the first valid domain per
                server block (the primary server_name) instead of all aliases.
                Eliminates the 5× URI expansion from www/mail/alias variants.

        Returns:
            List of unique domain names from SSL server blocks.
            Filters out: localhost, _, wildcards (*.example.com),
            IP addresses, and non-FQDN values.
        """
        structure = self.get_structure()
        domains: List[str] = [] if canonical_only else []
        seen: set = set()

        for server in structure.get('servers', []):
            # Only process SSL-enabled server blocks
            if not server.get('is_ssl'):
                continue

            if canonical_only:
                # Take only the first valid domain per server block
                for domain in server.get('domains', []):
                    if not domain or domain == '_' or domain == 'localhost':
                        continue
                    if domain.startswith('*.'):
                        continue
                    if re.match(r'^\d+\.\d+\.\d+\.\d+$', domain):
                        continue
                    if '.' not in domain:
                        continue
                    if domain not in seen:
                        seen.add(domain)
                        domains.append(domain)
                    break  # first valid domain only
            else:
                for domain in server.get('domains', []):
                    # Skip non-domain values
                    if not domain or domain == '_' or domain == 'localhost':
                        continue
                    # Skip wildcards (can't SSL check *.example.com)
                    if domain.startswith('*.'):
                        continue
                    # Skip IP addresses
                    if re.match(r'^\d+\.\d+\.\d+\.\d+$', domain):
                        continue
                    # Skip non-FQDN (no dot)
                    if '.' not in domain:
                        continue
                    if domain not in seen:
                        seen.add(domain)
                        domains.append(domain)

        return sorted(domains)

    def extract_ssl_cert_paths(self) -> List[Dict[str, Any]]:
        """Extract ssl_certificate and ssl_certificate_key paths from nginx config.

        Returns:
            List of dicts for each SSL server block with an ssl_certificate directive:
            [{'cert_path': '/path/to/cert.pem', 'key_path': '/path/to/key.pem', 'domains': [...]}]
            key_path is None if ssl_certificate_key is not present in that block.
        """
        structure = self.get_structure()
        results = []
        for server in structure.get('servers', []):
            cert_path = server.get('cert_path')
            if not cert_path:
                continue
            results.append({
                'cert_path': cert_path,
                'key_path': server.get('key_path'),
                'domains': server.get('domains', []),
            })
        return results

    def _parse_location_root(self, line_num: int) -> Optional[str]:
        """Return the root or alias directive value from a location block body."""
        for _, _, directive in block_statements(self._conf_lines, line_num - 1):
            m = re.match(r'(?:root|alias)\s+(.*)', directive)
            if m:
                return m.group(1).strip().strip('"\'')
        return None

    def _parse_server_root(self, server_line: int) -> Optional[str]:
        """Return the root directive value from a server block."""
        for _, depth, directive in block_statements(self._conf_lines, server_line - 1):
            m = re.match(r'root\s+(.*)', directive)
            if m and depth == 1:
                return m.group(1).strip().strip('"\'')
        return None

    def _find_server_start_for_location(self, location_line: int) -> Tuple[int, Dict]:
        """Find the server block that contains the given location line number."""
        best_start = 0
        best_info: Dict = {}
        depth = 0
        in_server = False
        current_start = 0
        current_info: Dict = {}

        for i, line in enumerate(self._conf_lines, 1):
            stripped = line.strip()
            depth += stripped.count('{') - stripped.count('}')
            if self._is_server_block_start(stripped):
                current_start = i
                current_info, _ = self._process_server_block([], i)
                in_server = True
            if in_server and i <= location_line:
                best_start = current_start
                best_info = current_info
            if in_server and depth == 0:
                in_server = False
        return best_start, best_info

    def extract_acme_roots(self) -> List[Dict[str, Any]]:
        """Find ACME challenge location blocks and check nobody ACL on each root.

        Returns a list of dicts (one per ACME location found):
            domain      – first server_name from the parent server block
            acme_path   – resolved root/alias path for the challenge location
            acl_status  – 'ok', 'denied', 'not_found', or 'unknown'
            acl_message – human-readable detail
            line        – line number in config
        """
        results: List[Dict[str, Any]] = []
        seen: set = set()

        for i, line in enumerate(self._conf_lines, 1):
            stripped = line.strip()
            # Match: location [modifier] /.well-known/acme-challenge[/] {
            m = re.match(r'^location\s+(?:=\s+|~\*?\s+|^~\s+)?(.+?)\s*\{', stripped)
            if not m:
                continue
            path = m.group(1).strip().lstrip('/')
            if not _ACME_PATH_RE.match(path):
                continue

            # Find parent server block
            server_start, server_info = self._find_server_start_for_location(i)
            domain = server_info.get('name', 'unknown') if server_info else 'unknown'

            # Resolve root: location-level first, then server-level
            root = self._parse_location_root(i)
            if not root and server_start:
                root = self._parse_server_root(server_start)

            key = (domain, root)
            if key in seen:
                continue
            seen.add(key)

            if root:
                acl = _check_nobody_access(root)
            else:
                acl = {'status': 'unknown', 'message': 'no root directive found',
                       'failing_path': None}

            results.append({
                'domain': domain,
                'acme_path': root or '(not found)',
                'acl_status': acl['status'],
                'acl_message': acl['message'],
                'acl_failing_path': acl.get('failing_path'),
                'line': i,
            })

        return results

    def extract_docroot_acl(self) -> List[Dict[str, Any]]:
        """Check nobody ACL for all root directives found in the config.

        Returns a list of dicts:
            domain      – first server_name from parent server block
            root        – root path
            acl_status  – 'ok', 'denied', 'not_found', or 'error'
            acl_message – human-readable detail
            line        – line number of the root directive
        """
        results: List[Dict[str, Any]] = []
        seen: set = set()

        current_server_info: Dict = {}
        current_server_start = 0
        depth = 0
        in_server = False

        for i, line in enumerate(self._conf_lines, 1):
            stripped = line.strip()
            depth += stripped.count('{') - stripped.count('}')

            if self._is_server_block_start(stripped):
                current_server_info, in_server = self._process_server_block([], i)
                current_server_start = i

            if in_server and depth == 0:
                in_server = False

            # Every root on the line, one inside `location /x/ { root ...; }` too (BACK-2246)
            for directive in line_statements(stripped):
                m = re.match(r'root\s+(.*)', directive)
                if not m:
                    continue
                root = m.group(1).strip()
                domain = current_server_info.get('name', 'unknown') if current_server_info else 'unknown'

                if root in seen:
                    continue
                seen.add(root)

                acl = _check_nobody_access(root)
                results.append({
                    'domain': domain,
                    'root': root,
                    'acl_status': acl['status'],
                    'acl_message': acl['message'],
                    'acl_failing_path': acl.get('failing_path'),
                    'line': i,
                })

        return results

    @staticmethod
    def _make_prefix_overlap_conflict(
        server_name: str, shorter_loc: Dict, longer_loc: Dict, shorter: str, longer: str
    ) -> Dict[str, Any]:
        """Build a prefix_overlap conflict dict."""
        note = (
            f'"{shorter_loc["path"]}" (line {shorter_loc["line"]}) is a '
            f'prefix of "{longer_loc["path"]}" (line {longer_loc["line"]}) — '
            f'nginx picks the longer match; requests to "{shorter}/" that '
            f'don\'t match "{longer}" fall through to the shorter block'
        )
        return {
            'server': server_name,
            'location_a': {'line': shorter_loc['line'], 'path': shorter_loc['path']},
            'location_b': {'line': longer_loc['line'], 'path': longer_loc['path']},
            'type': 'prefix_overlap',
            'severity': 'info',
            'note': note,
        }

    @staticmethod
    def _make_regex_shadow_conflict(
        server_name: str, ploc: Dict, rloc: Dict
    ) -> Dict[str, Any]:
        """Build a regex_shadows_prefix conflict dict."""
        note = (
            f'regex location "{rloc["path"]}" (line {rloc["line"]}) '
            f'may match requests also handled by prefix '
            f'"{ploc["path"]}" (line {ploc["line"]}) — '
            f'regex locations are evaluated after longest-prefix match; '
            f'verify intended priority'
        )
        return {
            'server': server_name,
            'location_a': {'line': ploc['line'], 'path': ploc['path']},
            'location_b': {'line': rloc['line'], 'path': rloc['path']},
            'type': 'regex_shadows_prefix',
            'severity': 'warning',
            'note': note,
        }

    @staticmethod
    def _regex_matches_prefix(raw_pattern: str, prefix_path: str) -> bool:
        """Return True if raw_pattern matches prefix_path or prefix_path+'/'."""
        try:
            test_paths = [prefix_path, prefix_path + '/']
            return any(re.search(raw_pattern, tp, re.IGNORECASE) for tp in test_paths)
        except re.error:
            return False

    def _check_prefix_conflicts(
        self, prefix_locs: List[Dict], server_name: str
    ) -> List[Dict[str, Any]]:
        """Return prefix-overlap conflicts among non-regex locations."""
        conflicts = []
        for i, loc_a in enumerate(prefix_locs):
            for loc_b in prefix_locs[i + 1:]:
                pa = loc_a['path'].rstrip('/')
                pb = loc_b['path'].rstrip('/')
                shorter, longer = (pa, pb) if len(pa) <= len(pb) else (pb, pa)
                shorter_loc = loc_a if loc_a['path'].rstrip('/') == shorter else loc_b
                longer_loc = loc_a if shorter_loc is loc_b else loc_b
                if shorter and longer.startswith(shorter) and shorter != longer:
                    conflicts.append(self._make_prefix_overlap_conflict(
                        server_name, shorter_loc, longer_loc, shorter, longer
                    ))
        return conflicts

    def _check_regex_prefix_conflicts(
        self, regex_locs: List[Dict], prefix_locs: List[Dict], server_name: str
    ) -> List[Dict[str, Any]]:
        """Return regex_shadows_prefix conflicts between regex and non-regex locations."""
        conflicts = []
        for rloc in regex_locs:
            raw_pattern = re.sub(r'^~\*?\s+', '', rloc['path'])
            for ploc in prefix_locs:
                prefix_path = ploc['path'].rstrip('/')
                if prefix_path and self._regex_matches_prefix(raw_pattern, prefix_path):
                    conflicts.append(self._make_regex_shadow_conflict(server_name, ploc, rloc))
        return conflicts

    def detect_location_conflicts(self) -> List[Dict[str, Any]]:
        """Detect nginx location blocks where prefix-overlap could cause routing surprises (N2).

        nginx uses longest-prefix-wins for non-regex locations, and regex locations
        are evaluated in order. Conflicts arise when:
          - Two non-regex locations where one is a strict prefix of the other
            (different servers, or same server from different include files)
          - A non-regex location and a regex location match the same prefix

        Returns a list of conflict dicts:
            server      – server_name of the affected server block
            location_a  – {line, path} of first location
            location_b  – {line, path} of second location
            type        – 'prefix_overlap' or 'regex_shadows_prefix'
            severity    – 'warning' or 'info'
            note        – human-readable explanation
        """
        from collections import defaultdict

        structure = self.get_structure()
        conflicts: List[Dict[str, Any]] = []

        by_server: Dict[str, List[Dict]] = defaultdict(list)
        for loc in structure.get('locations', []):
            by_server[loc.get('server', 'unknown')].append(loc)

        for server_name, locs in by_server.items():
            regex_locs = [loc for loc in locs if re.match(r'^~\*?\s+', loc['path'])]
            prefix_locs = [loc for loc in locs if not re.match(r'^~\*?\s+', loc['path'])]
            conflicts.extend(self._check_prefix_conflicts(prefix_locs, server_name))
            conflicts.extend(self._check_regex_prefix_conflicts(regex_locs, prefix_locs, server_name))

        return conflicts

    def _find_server_line(self, name: str) -> Optional[int]:
        """Find line number of server block with given server_name."""
        for i, line in enumerate(self._conf_lines, 1):
            if 'server {' in line or line.strip().startswith('server {'):
                block = self._conf_lines[i-1:min(i + 19, len(self._conf_lines))]
                if any(f'server_name {name}' in ln for ln in block):
                    return i
        return None

    def _find_block_line(self, pattern: str) -> Optional[int]:
        """Find line number matching given regex pattern."""
        for i, line in enumerate(self._conf_lines, 1):
            if re.search(pattern, line):
                return i
        return None

    def _find_closing_brace(self, start_line: int) -> int:
        """Find matching closing brace for block starting at start_line."""
        brace_depth = 0
        for i in range(start_line - 1, len(self._conf_lines)):
            line = self._conf_lines[i]
            brace_depth += line.count('{') - line.count('}')
            if brace_depth == 0 and i >= start_line:
                return i + 1
        return start_line

    def extract_element(self, element_type: str, name: str) -> Optional[Dict[str, Any]]:
        """Extract a server or location block.

        Args:
            element_type: 'server', 'location', or 'upstream'
            name: Name to find (server_name, location path, or upstream name)

        Returns:
            Dict with block content
        """
        start_line = None

        if element_type == 'server':
            start_line = self._find_server_line(name)
        elif element_type == 'location':
            pattern = rf'location\s+{re.escape(name)}\s*\{{'
            start_line = self._find_block_line(pattern)
        elif element_type == 'upstream':
            pattern = rf'upstream\s+{re.escape(name)}\s*\{{'
            start_line = self._find_block_line(pattern)

        if not start_line:
            return super().extract_element(element_type, name)

        end_line = self._find_closing_brace(start_line)
        source = '\n'.join(self.lines[start_line-1:end_line])

        return {
            'name': name,
            'line_start': start_line,
            'line_end': end_line,
            'source': source,
        }

    def get_error_log_path(self) -> Optional[str]:
        """Return the nginx error_log path from the config, or None if not specified.

        Checks main context directives first (nginx.conf).  For cPanel user
        vhost configs the error_log is not present inline; callers should fall
        back to common paths such as /var/log/nginx/error.log.
        """
        main = self._parse_main_directives()
        raw = main.get('error_log', '')
        if not raw:
            return None
        # error_log may be "path level" — strip the level token and whitespace
        parts = raw.split()
        return parts[0] if parts else None

    @staticmethod
    def _find_matched_domains(line_domain: Optional[str], domains: set, line: str) -> set:
        """Return the set of domains from *domains* that match this log line."""
        if line_domain and line_domain in domains:
            return {line_domain}
        return {d for d in domains if d in line}

    @staticmethod
    def _record_hit(hits: Dict, domain: str, pattern_key: str, timestamp: str, line: str) -> None:
        """Create or update a hit entry in the hits accumulator."""
        key = (domain, pattern_key)
        if key not in hits:
            hits[key] = {'domain': domain, 'pattern': pattern_key, 'count': 0,
                         'last_seen': timestamp, 'sample': line[:120]}
        hits[key]['count'] += 1
        if timestamp >= hits[key]['last_seen']:
            hits[key]['last_seen'] = timestamp
            hits[key]['sample'] = line[:120]

    @staticmethod
    def _scan_log_for_patterns(
        recent_lines: list, domains: set, patterns: list
    ) -> Dict[tuple, Dict]:
        """Scan log lines for ACME/SSL error patterns, grouped by (domain, pattern)."""
        hits: Dict[tuple, Dict] = {}
        for raw_line in recent_lines:
            line = raw_line.rstrip()
            server_match = re.search(r'server:\s+([^\s,]+)', line)
            line_domain = server_match.group(1).lower() if server_match else None

            for pattern_key, regex in patterns:
                if not regex.search(line):
                    continue
                matched_domains = NginxAnalyzer._find_matched_domains(line_domain, domains, line)
                if not matched_domains:
                    continue
                ts_match = re.match(r'^(\d{4}/\d{2}/\d{2}\s+\d{2}:\d{2}:\d{2})', line)
                timestamp = ts_match.group(1) if ts_match else ''
                for d in matched_domains:
                    NginxAnalyzer._record_hit(hits, d, pattern_key, timestamp, line)
        return hits

    def diagnose_acme_errors(
        self, log_path: str, tail_lines: int = 5000
    ) -> List[Dict[str, Any]]:
        """Scan an nginx error log for ACME / SSL failure patterns per domain.

        Reads the last *tail_lines* lines of *log_path* and groups error events
        by domain and pattern type.  Only SSL domains present in this config
        file are considered.

        Pattern types detected:
            permission_denied   – open() on /.well-known/ path returned 13
            not_found           – open() on /.well-known/ path returned 2 (ENOENT)
            ssl_error           – SSL_CTX_use_certificate or handshake failures

        Returns:
            List of dicts sorted by domain then pattern:
                domain      – server_name from this config
                pattern     – 'permission_denied' | 'not_found' | 'ssl_error'
                count       – number of matching log lines
                last_seen   – raw timestamp string of most recent match
                sample      – one representative log line (first 120 chars)
        """

        domains = set(self.extract_ssl_domains())
        if not domains:
            return []

        # Patterns: (pattern_key, compiled_regex)
        PATTERNS = [
            ('permission_denied', re.compile(
                r'open\(\)\s+"[^"]*\.well-known[^"]*"\s+failed.*Permission denied',
                re.IGNORECASE,
            )),
            ('not_found', re.compile(
                r'open\(\)\s+"[^"]*\.well-known[^"]*"\s+failed.*No such file',
                re.IGNORECASE,
            )),
            ('ssl_error', re.compile(
                r'(SSL_CTX_use_certificate|SSL handshake|ssl_handshake|'
                r'no "ssl_certificate"|cannot load certificate)',
                re.IGNORECASE,
            )),
        ]

        # Read last tail_lines lines from the log
        try:
            with open(log_path, 'r', encoding='utf-8', errors='replace') as fh:
                all_lines = fh.readlines()
        except OSError:
            return []

        recent_lines = all_lines[-tail_lines:]

        hits = self._scan_log_for_patterns(recent_lines, domains, PATTERNS)
        return sorted(hits.values(), key=lambda r: (r['domain'], r['pattern']))

    # ------------------------------------------------------------------
    # Global directive audit (BACK-091)
    # ------------------------------------------------------------------

    _GLOBAL_AUDIT_HTTP_CHECKS = [
        # (id, label, severity, regex_pattern)
        # Regex tested against each line in the http{} block at depth 1.
        ('server_tokens', 'server_tokens off',               'MEDIUM',
         r'^\s*server_tokens\s+off\s*;'),
        ('hsts',          'add_header Strict-Transport-Security', 'HIGH',
         r'^\s*add_header\s+Strict-Transport-Security\b'),
        ('xcto',          'add_header X-Content-Type-Options', 'MEDIUM',
         r'^\s*add_header\s+X-Content-Type-Options\b'),
        ('xfo',           'add_header X-Frame-Options',       'MEDIUM',
         r'^\s*add_header\s+X-Frame-Options\b'),
        ('ssl_protocols', 'ssl_protocols',                    'MEDIUM',
         r'^\s*ssl_protocols\s+'),
        ('resolver',      'resolver',                         'LOW',
         r'^\s*resolver\s+'),
        ('limit_req_zone','limit_req_zone',                   'LOW',
         r'^\s*limit_req_zone\s+'),
        ('client_max_body_size', 'client_max_body_size',      'LOW',
         r'^\s*client_max_body_size\s+'),
        ('gzip',          'gzip on',                          'INFO',
         r'^\s*gzip\s+on\s*;'),
    ]

    _GLOBAL_AUDIT_MAIN_CHECKS = [
        # (id, label, severity, regex_pattern) — tested against main-context lines (depth 0)
        ('worker_processes', 'worker_processes', 'INFO',
         r'^\s*worker_processes\s+'),
    ]

    def _extract_block_lines(self, block_name: str) -> List[str]:
        """Return lines that are direct children (depth 1) of the named top-level block."""
        lines: List[str] = []
        depth = 0
        in_block = False
        block_pattern = re.compile(r'^' + re.escape(block_name) + r'\s*[\{;]')

        for line in self._conf_lines:
            stripped = line.strip()
            if not stripped or stripped.startswith('#'):
                continue

            if not in_block and depth == 0 and block_pattern.match(stripped):
                in_block = True
                depth += stripped.count('{') - stripped.count('}')
                continue

            if not in_block:
                continue

            depth += stripped.count('{') - stripped.count('}')
            if depth <= 0:
                break

            if depth == 1:
                lines.append(line)

        return lines

    def _extract_main_lines(self) -> List[str]:
        """Return lines at the main context (depth 0, outside all blocks)."""
        lines: List[str] = []
        depth = 0
        for line in self._conf_lines:
            stripped = line.strip()
            if not stripped or stripped.startswith('#'):
                continue
            if depth == 0 and not stripped.startswith('}'):
                lines.append(line)
            depth += stripped.count('{') - stripped.count('}')
        return lines

    def audit_global_directives(self) -> List[Dict[str, Any]]:
        """Audit the http{} block and main context for security/operational directives.

        Returns a list of findings ordered by severity then directive label:
            id        – machine-readable check identifier
            label     – human-readable directive name
            severity  – HIGH | MEDIUM | LOW | INFO
            present   – bool: True if the directive was found
            context   – 'http{}' or 'main'
        """
        http_lines = self._extract_block_lines('http')
        main_lines = self._extract_main_lines()

        results: List[Dict[str, Any]] = []

        for check_id, label, severity, pattern in self._GLOBAL_AUDIT_HTTP_CHECKS:
            compiled = re.compile(pattern)
            present = any(compiled.search(ln) for ln in http_lines)
            results.append({
                'id': check_id,
                'label': label,
                'severity': severity,
                'present': present,
                'context': 'http{}',
            })

        for check_id, label, severity, pattern in self._GLOBAL_AUDIT_MAIN_CHECKS:
            compiled = re.compile(pattern)
            present = any(compiled.search(ln) for ln in main_lines)
            results.append({
                'id': check_id,
                'label': label,
                'severity': severity,
                'present': present,
                'context': 'main',
            })

        return results
