"""SSL certificate adapter (ssl://)."""

import glob
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from ..base import AdapterFlag, ResourceAdapter, register_adapter, register_renderer
from ..help_data import load_help_data
from .certificate import (
    SSL_CHECK_ERRORS, SSLFetcher, CertificateInfo, check_ssl_health,
    load_certificate_from_file, parse_expiring_within, status_exit_code,
)
from ...utils.path_utils import failure_of
from .nginx_batch import nothing_to_check, with_skipped
from .probe import probe_http_redirect
from .renderer import SSLRenderer
from reveal.analyzers.nginx import NginxAnalyzer
from ...utils.query import parse_query_params
from ...utils.results import ResultBuilder
from ...utils.severity import filter_by_severity
from reveal.reveal_types import CONTRACT_VERSION
from ...utils.causes import failure_cause

_SCHEMA_ELEMENTS = {
    'san': 'Subject Alternative Names (all domain names)',
    'chain': "Leaf certificate + verification result; chain lists a file:// bundle's other certificates",
    'issuer': 'Certificate issuer details',
    'subject': 'Certificate subject details',
    'dates': 'Validity dates (not_before, not_after)',
    'full': 'Complete certificate dump (all fields)'
}

_SCHEMA_CLI_FLAGS = [
    '--check',
    '--advanced',
    '--only-failures',
    '--expiring-within=<days>',
    '--summary',
]


def _split_file_element(path: str) -> Tuple[str, Optional[str]]:
    """``/x/bundle.pem/chain`` -> ``('/x/bundle.pem', 'chain')`` for ssl://file:// (BACK-2286).

    The last segment is an element only when the whole path is not a file and the path before
    it is one, so a missing file keeps its own path and its error names it.
    """
    parent, sep, last = path.rpartition('/')
    if sep and parent and last and not os.path.isfile(path) and os.path.isfile(parent):
        return parent, last
    return path, None


def _ssl_output_type(type_name: str, description: str, props: dict) -> dict:
    return {'type': type_name, 'description': description, 'schema': {'type': 'object', 'properties': props}}

_SCHEMA_OUTPUT_TYPES = [
    {
        'type': 'ssl_certificate',
        'description': 'Certificate overview with health status',
        'schema': {'type': 'object', 'properties': {
            'type': {'type': 'string', 'const': 'ssl_certificate'},
            'host': {'type': 'string'}, 'port': {'type': 'integer'},
            'common_name': {'type': 'string'}, 'issuer': {'type': 'string'},
            'valid_from': {'type': 'string', 'format': 'date'},
            'valid_until': {'type': 'string', 'format': 'date'},
            'days_until_expiry': {'type': 'integer'},
            'health_status': {'type': 'string', 'enum': ['HEALTHY', 'WARNING', 'CRITICAL', 'EXPIRED']},
            'san_count': {'type': 'integer'},
            'verification': {'type': 'object', 'properties': {
                'verified': {'type': 'boolean'}, 'hostname_match': {'type': 'boolean'}, 'error': {'type': ['string', 'null']}
            }}
        }},
        'example': {
            'type': 'ssl_certificate', 'host': 'example.com', 'port': 443,
            'common_name': 'example.com', 'issuer': "Let's Encrypt",
            'valid_from': '2026-01-01', 'valid_until': '2026-04-01',
            'days_until_expiry': 54, 'health_status': 'HEALTHY', 'san_count': 2,
            'verification': {'verified': True, 'hostname_match': True, 'error': None}
        }
    },
    _ssl_output_type('ssl_san', 'Subject Alternative Names list', {
        'type': {'type': 'string', 'const': 'ssl_san'}, 'host': {'type': 'string'},
        'common_name': {'type': 'string'}, 'san': {'type': 'array', 'items': {'type': 'string'}},
        'san_count': {'type': 'integer'}
    }),
    _ssl_output_type('ssl_chain', _SCHEMA_ELEMENTS['chain'], {
        'type': {'type': 'string', 'const': 'ssl_chain'}, 'host': {'type': 'string'},
        'file_path': {'type': 'string'},
        'leaf': {'type': 'object'}, 'chain': {'type': 'array'},
        'chain_length': {'type': 'integer'}, 'verification': {'type': ['object', 'null']}
    }),
    _ssl_output_type('ssl_subject', 'Certificate subject details (CN, org, country)', {
        'type': {'type': 'string', 'const': 'ssl_subject'}, 'host': {'type': 'string'}, 'subject': {'type': 'object'}
    }),
    _ssl_output_type('ssl_issuer', 'Certificate issuer details (CA name, org)', {
        'type': {'type': 'string', 'const': 'ssl_issuer'}, 'host': {'type': 'string'}, 'issuer': {'type': 'object'}
    }),
    _ssl_output_type('ssl_dates', 'Validity dates (not_before, not_after, days remaining)', {
        'type': {'type': 'string', 'const': 'ssl_dates'}, 'host': {'type': 'string'},
        'not_before': {'type': 'string'}, 'not_after': {'type': 'string'},
        'days_until_expiry': {'type': 'integer'}, 'is_expired': {'type': 'boolean'}
    }),
    _ssl_output_type('ssl_full', 'Complete certificate dump (all fields)', {
        'type': {'type': 'string', 'const': 'ssl_full'}, 'host': {'type': 'string'}, 'certificate': {'type': 'object'}
    }),
    # What --check answers (and --expiring-within, which implies it); undeclared until BACK-1595.
    _ssl_output_type('ssl_check', 'Health check of one host: per-check results, status and exit code', {
        'type': {'type': 'string', 'const': 'ssl_check'}, 'host': {'type': 'string'},
        'port': {'type': 'integer'}, 'status': {'type': 'string', 'enum': ['pass', 'warning', 'failure']},
        'checks': {'type': 'array'}, 'summary': {'type': 'object'}, 'certificate': {'type': 'object'},
        'exit_code': {'type': 'integer'},
    }),
    _ssl_output_type('ssl_check_advanced', '--check --advanced: ssl_check plus tls_version, self_signed, '
                     'signature_algorithm and the info items certificate_type, issuer_type, ocsp_stapling', {
        'type': {'type': 'string', 'const': 'ssl_check_advanced'}, 'host': {'type': 'string'},
        'port': {'type': 'integer'}, 'status': {'type': 'string', 'enum': ['pass', 'warning', 'failure']},
        'checks': {'type': 'array'}, 'summary': {'type': 'object'}, 'certificate': {'type': 'object'},
        'exit_code': {'type': 'integer'},
    }),
    _ssl_output_type('ssl_nginx_domains', 'ssl://nginx:///path without --check: the SSL domains the config names', {
        'type': {'type': 'string', 'const': 'ssl_nginx_domains'}, 'source': {'type': 'string'},
        'files_processed': {'type': 'integer'}, 'domains': {'type': 'array'}, 'domain_count': {'type': 'integer'},
    }),
    _ssl_output_type('ssl_batch_check', 'ssl://nginx:///path --check: one ssl_check per domain under results', {
        'type': {'type': 'string', 'const': 'ssl_batch_check'}, 'source': {'type': 'string'},
        'domains_checked': {'type': 'integer'}, 'status': {'type': 'string'},
        'summary': {'type': 'object'}, 'results': {'type': 'array'}, 'next_steps': {'type': 'array'},
        'exit_code': {'type': 'integer'},
    }),
    _ssl_output_type('ssl_nginx_validation', 'ssl://nginx:///path --check --validate-nginx: nginx config '
                     'cross-checked against the served certificates', {
        'type': {'type': 'string', 'const': 'ssl_nginx_validation'}, 'source': {'type': 'string'},
        'domains_validated': {'type': 'integer'}, 'status': {'type': 'string'},
        'summary': {'type': 'object'}, 'results': {'type': 'array'}, 'next_steps': {'type': 'array'},
        'exit_code': {'type': 'integer'},
    }),
    _ssl_output_type('ssl_cert_file_validation', 'ssl://nginx://... --check --local-certs, or ssl://file://PEM --check: '
                     'the certificate files an nginx config names (or one file), validated on disk', {
        'type': {'type': 'string', 'const': 'ssl_cert_file_validation'}, 'source': {'type': 'string'},
        'certs_checked': {'type': 'integer'}, 'status': {'type': 'string'},
        'summary': {'type': 'object'}, 'results': {'type': 'array'}, 'exit_code': {'type': 'integer'},
    }),
]

_SCHEMA_EXAMPLE_QUERIES = [
    {'uri': 'ssl://example.com', 'description': 'Get certificate overview with health status', 'output_type': 'ssl_certificate'},
    {'uri': 'ssl://example.com:8443', 'description': 'Check certificate on non-standard port', 'output_type': 'ssl_certificate'},
    {'uri': 'ssl://example.com/san', 'description': 'List all domain names in certificate', 'output_type': 'ssl_san'},
    {'uri': 'ssl://example.com/chain', 'description': 'Leaf certificate and verification result', 'output_type': 'ssl_chain'},
    {'uri': 'ssl://example.com/subject', 'description': 'Certificate subject (CN, org, country)', 'output_type': 'ssl_subject'},
    {'uri': 'ssl://example.com/issuer', 'description': 'Certificate issuer (CA name, org)', 'output_type': 'ssl_issuer'},
    {'uri': 'ssl://example.com/dates', 'description': 'Validity dates (not_before, not_after, days remaining)', 'output_type': 'ssl_dates'},
    {'uri': 'ssl://example.com/full', 'description': 'Complete certificate dump (all fields)', 'output_type': 'ssl_full'},
    {'uri': 'ssl://example.com --check', 'description': 'Run health checks (expiry, validation)', 'cli_flag': '--check', 'output_type': 'ssl_check'},
    {'uri': 'ssl://example.com --expiring-within=30', 'description': 'Check if certificate expires in 30 days', 'cli_flag': '--expiring-within', 'output_type': 'ssl_check'},
]

_SCHEMA_NOTES = [
    'Default port is 443; use ssl://host:PORT for non-standard ports',
    '--expiring-within=N warns on certs expiring within N days; it runs the health check (implies --check)',
    '--check uses exit codes for CI in every mode (one host, --stdin, nginx batch, --local-certs, file://): '
    '0=pass, 1=warning, 2=failure (expired, under 7 days, hostname mismatch, connection error)',
    'Reads live certificate from TLS handshake — requires network access',
    'For offline validation from nginx config path: reveal ssl://nginx:///path --check --local-certs',
]


@register_adapter('ssl')
@register_renderer(SSLRenderer)
class SSLAdapter(ResourceAdapter):
    """Adapter for inspecting SSL certificates via ssl:// URIs.

    Progressive disclosure pattern for SSL certificate inspection.

    Usage:
        reveal ssl://example.com              # Certificate overview
        reveal ssl://example.com:8443         # Non-standard port
        reveal ssl://example.com --check      # Health checks (expiry, chain)
        reveal ssl:// --from-nginx config     # Batch check from nginx config

    Elements:
        reveal ssl://example.com/san          # Subject Alternative Names
        reveal ssl://example.com/chain        # Certificate chain
        reveal ssl://example.com/issuer       # Issuer details
    """
    HELP_CLUSTER = 'Infrastructure'

    BUDGET_LIST_FIELD = 'results'

    LEGACY_INIT = False  # canonical (resource, query) signature — BACK-907
    CANONICAL_EMPTY_RESOURCE = ''  # bare ssl:// must stay empty so the explicit TypeError fires

    # ssl:// has no plain-file form, so these flags are never valid on a file
    # path — GUARDED_FLAG_EXTENSIONS stays empty and the guard always fires.
    # Example text is per-flag: --summary and --validate-nginx intentionally
    # omit the URI-param form (BACK-162).
    # A health threshold: it only means something to check() (BACK-1593).
    CHECK_IMPLIED_BY = ('expiring_within',)
    CHECK_IMPLIED_BY_PARAMS = ('expiring-within',)  # the URI-param spelling of the same flag (BACK-2288)
    GUARDED_FLAG_CONTEXT = 'the ssl:// adapter'
    GUARDED_FLAG_HELP = 'ssl'
    GUARDED_FLAGS = (
        AdapterFlag(
            attr='expiring_within',
            flag='--expiring-within',
            examples=(
                "  reveal ssl://example.com --expiring-within 30   # single domain (CLI flag)\n"
                "  reveal 'ssl://example.com?expiring-within=30'  # URI param form (preferred for pipelines; implies --check)\n"
                "  reveal ssl://nginx:///etc/nginx --check --expiring-within 30  # batch"
            ),
        ),
        AdapterFlag(
            attr='summary',
            flag='--summary',
            examples=(
                "  reveal ssl://nginx:///etc/nginx --check --summary   # batch summary counts\n"
                "  reveal ssl://example.com --check                    # single domain check"
            ),
        ),
        AdapterFlag(
            attr='validate_nginx',
            flag='--validate-nginx',
            examples=(
                "  reveal ssl://example.com --validate-nginx   # cross-validate cert vs nginx config"
            ),
        ),
        # BACK-1207: probe_http/local_certs were ssl-only per their own
        # --help text ("(ssl:// only)") but missing from this list, so they
        # were a silent no-op on a plain file path.
        AdapterFlag(
            attr='probe_http',
            flag='--probe-http',
            examples=(
                "  reveal ssl://example.com --probe-http   # live redirect-chain + security-header probe"
            ),
        ),
        AdapterFlag(
            attr='local_certs',
            flag='--local-certs',
            examples=(
                "  reveal ssl://nginx:///path/to/config --check --local-certs   # validate cert files locally, no network"
            ),
        ),
    )

    @staticmethod
    def get_help() -> Dict[str, Any]:
        """Get help documentation for ssl:// adapter.

        Help data loaded from reveal/adapters/help_data/ssl.yaml
        to reduce function complexity.
        """
        return load_help_data('ssl') or {}

    @staticmethod
    def get_schema() -> Dict[str, Any]:
        """Get machine-readable schema for ssl:// adapter.

        Returns JSON schema for AI agent integration.
        """
        return {
            'adapter': 'ssl',
            'description': 'SSL/TLS certificate inspection and health monitoring',
            'uri_syntax': 'ssl://<host>[:<port>][/<element>]',
            'query_params': {
                'expiring-within': 'Filter to certs expiring within N days (e.g., ssl://host?expiring-within=30)',
                'summary': 'Show aggregated counts instead of per-domain details (e.g., ssl://nginx://...?summary)',
            },
            'elements': _SCHEMA_ELEMENTS,
            'cli_flags': _SCHEMA_CLI_FLAGS,
            'supports_batch': True,
            'supports_advanced': True,
            'output_types': _SCHEMA_OUTPUT_TYPES,
            'example_queries': _SCHEMA_EXAMPLE_QUERIES,
            'notes': _SCHEMA_NOTES,
        }

    def __init__(self, resource: str = "", query: Optional[str] = None):
        """Initialize SSL adapter with host details.

        Args:
            resource: ssl://host[:port][/element] — accepted with or without
                the ssl:// prefix (_parse_connection_string strips it if
                present). May carry an embedded '?query' when called directly
                with a full connection string (query=None in that case);
                router/canonical construction passes resource and query
                pre-split, so they're recombined here before parsing.
            query: Query string when resource and query arrive pre-split
                (e.g. ?expiring-within=30).

        Raises:
            TypeError: If no connection string provided (allows generic handler to try next pattern)
            ValueError: If connection string is invalid
        """
        connection_string = f"{resource}?{query}" if query else resource
        # No-arg initialization should raise TypeError, not ValueError
        # This lets the generic handler try the next pattern
        if not connection_string:
            raise TypeError("SSLAdapter requires a connection string")

        self.connection_string = connection_string
        self.host: Optional[str] = None
        self.port: int = 443
        self.element: Optional[str] = None
        self._certificate: Optional[CertificateInfo] = None
        self._chain: List[CertificateInfo] = []
        self._verification: Optional[Dict[str, Any]] = None
        self._fetcher = SSLFetcher()
        self._nginx_path: Optional[str] = None  # For ssl://nginx:///path mode
        self._cert_file_path: Optional[str] = None  # For ssl://file:///path mode
        self.query_params: Dict[str, Any] = {}

        self._parse_connection_string(connection_string)

    def _parse_connection_string(self, uri: str) -> None:
        """Parse ssl:// URI into components.

        Args:
            uri: Connection URI (ssl://host[:port][/element] or ssl://nginx:///path)
        """
        if uri == "ssl://":
            raise ValueError("SSL URI requires hostname: ssl://example.com")

        # Remove ssl:// prefix
        if uri.startswith("ssl://"):
            uri = uri[6:]

        # Extract query params before path splitting (?expiring-within=N, ?summary, etc.)
        if '?' in uri:
            uri, query_string = uri.split('?', 1)
            self.query_params = parse_query_params(query_string)
            self._warn_unknown_query_params(self.query_params)  # BACK-507

        # Check for nginx:// special syntax (ssl://nginx:///path/to/config)
        # This syntax is useful for batch audits with built-in aggregation
        if uri.startswith("nginx://"):
            self._nginx_path = uri[8:]  # Remove nginx://
            self.host = None  # Indicates batch mode
            return

        # Check for file:// syntax (ssl://file:///path/to/cert[/element]) — S2
        if uri.startswith("file://"):
            self._cert_file_path, self.element = _split_file_element(uri[7:])
            self.host = None
            return

        # Split host:port from element
        parts = uri.split('/', 1)
        host_port = parts[0]
        self.element = parts[1] if len(parts) > 1 else None

        # Parse host:port
        if ':' in host_port:
            host, port_str = host_port.rsplit(':', 1)
            try:
                self.port = int(port_str)
            except ValueError:  # what stands there is often a password (user:password@host), so it is not quoted
                raise ValueError('Invalid port: what follows the last : of the ssl:// address is not a number (ssl://HOST[:PORT])') from None
            self.host = host
        else:
            self.host = host_port

        if not self.host:
            raise ValueError("SSL URI requires hostname: ssl://example.com")

    def _fetch_certificate(self) -> None:
        """Fetch certificate if not already fetched (network or file)."""
        if self._certificate is not None:
            return
        if self._cert_file_path:
            self._certificate, self._chain = load_certificate_from_file(self._cert_file_path)
            self._verification = None  # no network verification for file certs
        elif self.host:
            (
                self._certificate,
                self._chain,
                self._verification,
            ) = self._fetcher.fetch_certificate_with_verification(self.host, self.port)

    def _get_nginx_domains(self) -> Dict[str, Any]:
        """Extract SSL domains from nginx config.

        Returns:
            Dict with domain list and metadata
        """
        all_domains: set[str] = set()
        files_processed: List[str] = []

        if not self._nginx_path:
            return ResultBuilder.create(
                result_type='ssl_nginx_domains',
                source=self._nginx_path or 'ssl://nginx',
                source_type='nginx_config',
                contract_version=CONTRACT_VERSION,
                data={
                    'domains': list(all_domains),
                    'files_processed': files_processed,
                    'count': 0,
                }
            )

        scanned, skipped = self._scan_nginx_files(lambda a: a.extract_ssl_domains())
        for path, domains in scanned:
            all_domains.update(domains)
            files_processed.append(path)

        return ResultBuilder.create(
            result_type='ssl_nginx_domains',
            source=self._nginx_path,
            source_type='nginx_config',
            contract_version=CONTRACT_VERSION,
            data={
                'files_processed': len(files_processed),
                'domains': sorted(all_domains),
                'domain_count': len(all_domains),
                **({'files_skipped': skipped} if skipped else {}),
            }
        )

    @staticmethod
    def _health_status(days: int) -> tuple[str, str]:
        """Map days-until-expiry to a (health_status, health_icon) pair."""
        if days < 0:
            return 'EXPIRED', '\u274c'  # Red X
        if days < 7:
            return 'CRITICAL', '\u274c'
        if days < 30:
            return 'WARNING', '\u26a0\ufe0f'  # Warning
        return 'HEALTHY', '\u2705'  # Green check

    def _build_next_steps(self, cert: CertificateInfo, is_file_mode: bool) -> List[str]:
        """Suggest follow-up reveal commands based on file vs. network mode."""
        next_steps = []
        if is_file_mode:
            file_uri = f'ssl://file://{self._cert_file_path}'
            next_steps.append(f"reveal {file_uri} --check  # Validate expiry")
            if self._chain:
                next_steps.append(f"reveal {file_uri}/chain  # The {len(self._chain)} other certificate(s) in the file")
            if cert.san:
                primary = cert.san[0].lstrip('*').lstrip('.')
                next_steps.append(
                    f"reveal ssl://{primary} --check  # Compare with live cert"
                )
        elif self.element is None:
            next_steps.append(f"reveal ssl://{self.host}/san  # View all domain names")
            next_steps.append(f"reveal ssl://{self.host}/issuer  # Issuer details")
            next_steps.append(f"reveal ssl://{self.host} --check  # Run health checks")
        return next_steps

    def _build_verification(self) -> Dict[str, Any]:
        return {
            'verified': self._verification.get('verified', False) if self._verification else False,
            'hostname_match': self._verification.get('hostname_match', False) if self._verification else False,
            'error': self._verification.get('error') if self._verification else None,
        }

    def get_structure(self, probe_http: bool = False, **kwargs) -> Dict[str, Any]:
        """Get SSL certificate overview.

        Args:
            probe_http: When True, issue an HTTP probe to verify redirect chain
                        and security headers at the live HTTPS endpoint.

        Returns:
            Dict containing certificate summary (~150 tokens)
        """
        # Handle nginx batch mode - return domain list
        if self._nginx_path:
            return self._get_nginx_domains()

        # If element was specified in URI, delegate to get_element
        if self.element:
            element_data = self.get_element(self.element)
            if element_data:
                return element_data
            raise ValueError(f"Unknown element: {self.element}")

        self._fetch_certificate()
        cert = self._certificate

        is_file_mode = bool(self._cert_file_path)
        source_uri = (f'ssl://file://{self._cert_file_path}' if is_file_mode
                      else f'ssl://{self.host}')

        if not cert:
            result = ResultBuilder.create_error(
                result_type='ssl_certificate',
                source=source_uri,
                error='Failed to fetch certificate',
                contract_version=CONTRACT_VERSION,
            )
            result['source_type'] = 'file' if is_file_mode else 'network'
            if probe_http and self.host and not is_file_mode:
                result['http_probe'] = probe_http_redirect(self.host)
            return result

        days = cert.days_until_expiry
        health_status, health_icon = self._health_status(days)

        result = ResultBuilder.create(
            result_type='ssl_certificate',
            source=source_uri,
            source_type='file' if is_file_mode else 'network',
            contract_version=CONTRACT_VERSION,
            data={
                'common_name': cert.common_name,
                'issuer': cert.issuer_name,
                'valid_from': cert.not_before.strftime('%Y-%m-%d'),
                'valid_until': cert.not_after.strftime('%Y-%m-%d'),
                'days_until_expiry': days,
                'health_status': health_status,
                'health_icon': health_icon,
                'san_count': len(cert.san),
                'next_steps': self._build_next_steps(cert, is_file_mode),
            }
        )
        if is_file_mode:
            result['file_path'] = self._cert_file_path
            chain_count = len(self._chain)
            if chain_count:
                result['chain_certs'] = chain_count
        else:
            result['host'] = self.host
            result['port'] = self.port
            result['verification'] = self._build_verification()

        if probe_http and self.host and not is_file_mode:
            result['http_probe'] = probe_http_redirect(self.host)

        return result

    def get_element(self, element_name: str, **kwargs) -> Optional[Dict[str, Any]]:
        """Get specific certificate element.

        Args:
            element_name: Element to retrieve (san, chain, issuer, subject)

        Returns:
            Element data or None if not found
        """
        self._fetch_certificate()

        element_handlers = {
            'san': self._get_san,
            'chain': self._get_chain,
            'issuer': self._get_issuer,
            'subject': self._get_subject,
            'dates': self._get_dates,
            'full': self._get_full,
        }

        handler = element_handlers.get(element_name)
        if handler:
            return handler()

        return None

    def get_available_elements(self) -> List[Dict[str, str]]:
        """Get list of available certificate elements.

        Returns:
            List of available elements with descriptions
        """
        self._fetch_certificate()
        cert = self._certificate

        if not cert:
            return []
        base = f'ssl://file://{self._cert_file_path}' if self._cert_file_path else f'ssl://{self.host}'

        return [
            {
                'name': 'san',
                'description': f'Subject Alternative Names ({len(cert.san)} domains)',
                'example': f'reveal {base}/san'
            },
            {
                'name': 'chain',
                'description': f'Certificate chain ({len(self._chain) + 1} certificates)',
                'example': f'reveal {base}/chain'
            },
            {
                'name': 'issuer',
                'description': 'Certificate issuer details',
                'example': f'reveal {base}/issuer'
            },
            {
                'name': 'subject',
                'description': 'Certificate subject details',
                'example': f'reveal {base}/subject'
            },
            {
                'name': 'dates',
                'description': f'Validity dates (expires in {cert.days_until_expiry} days)',
                'example': f'reveal {base}/dates'
            },
            {
                'name': 'full',
                'description': 'Full certificate details',
                'example': f'reveal {base}/full'
            },
        ]

    def _element_origin(self) -> Dict[str, Any]:
        """Where an element's certificate came from: the host, or the file for ssl://file:// (BACK-2286)."""
        if self._cert_file_path:
            return {'file_path': self._cert_file_path}
        return {'host': self.host}

    def _get_san(self) -> Dict[str, Any]:
        """Get Subject Alternative Names."""
        cert = self._certificate
        if not cert:
            return {'type': 'ssl_san', 'error': 'Certificate not available'}
        return {
            'type': 'ssl_san',
            **self._element_origin(),
            'common_name': cert.common_name,
            'san': cert.san,
            'san_count': len(cert.san),
            'wildcard_entries': [s for s in cert.san if s.startswith('*.')],
        }

    def _get_chain(self) -> Dict[str, Any]:
        """Get certificate chain information."""
        cert = self._certificate
        if not cert:
            return {'type': 'ssl_chain', 'error': 'Certificate not available'}
        return {
            'type': 'ssl_chain',
            **self._element_origin(),
            'leaf': {
                'common_name': cert.common_name,
                'issuer': cert.issuer_name,
            },
            'chain': [c.to_dict() for c in self._chain],
            'chain_length': len(self._chain) + 1,  # +1 for leaf
            'verification': self._verification,
        }

    def _get_issuer(self) -> Dict[str, Any]:
        """Get issuer details."""
        cert = self._certificate
        if not cert:
            return {'type': 'ssl_issuer', 'error': 'Certificate not available'}
        return {
            'type': 'ssl_issuer',
            **self._element_origin(),
            'issuer': cert.issuer,
            'issuer_name': cert.issuer_name,
        }

    def _get_subject(self) -> Dict[str, Any]:
        """Get subject details."""
        cert = self._certificate
        if not cert:
            return {'type': 'ssl_subject', 'error': 'Certificate not available'}
        return {
            'type': 'ssl_subject',
            **self._element_origin(),
            'subject': cert.subject,
            'common_name': cert.common_name,
        }

    def _get_dates(self) -> Dict[str, Any]:
        """Get validity dates."""
        cert = self._certificate
        if not cert:
            return {'type': 'ssl_dates', 'error': 'Certificate not available'}
        return {
            'type': 'ssl_dates',
            **self._element_origin(),
            'not_before': cert.not_before.isoformat(),
            'not_after': cert.not_after.isoformat(),
            'days_until_expiry': cert.days_until_expiry,
            'is_expired': cert.is_expired,
        }

    def _get_full(self) -> Dict[str, Any]:
        """Get full certificate details."""
        cert = self._certificate
        if not cert:
            return {'type': 'ssl_full', 'error': 'Certificate not available'}
        return {
            'type': 'ssl_full',
            **self._element_origin(),
            **({} if self._cert_file_path else {'port': self.port}),
            'certificate': cert.to_dict(),
            'verification': self._verification,
        }

    def check(self, **kwargs) -> Dict[str, Any]:
        """Run SSL health checks.

        Args:
            **kwargs: Check options (warn_days, critical_days, advanced, only_failures,
                      validate_nginx, local_certs, probe_http)

        Returns:
            Health check result dict
        """
        warn_days = kwargs.get('warn_days', 30)
        critical_days = kwargs.get('critical_days', 7)
        advanced = kwargs.get('advanced', False)
        only_failures = kwargs.get('only_failures', False)
        validate_nginx = kwargs.get('validate_nginx', False)
        local_certs = kwargs.get('local_certs', False)
        probe_http = kwargs.get('probe_http', False)
        severity = kwargs.get('severity')

        # --expiring-within=N (or ?expiring-within=N in URI) overrides warn_days (BACK-2929)
        expiring_within = kwargs.get('expiring_within')
        if expiring_within is None:
            expiring_within = getattr(self, 'query_params', {}).get('expiring-within')
        parsed_days = parse_expiring_within(expiring_within)
        if parsed_days is not None:
            warn_days = parsed_days

        # Handle local cert file validation from nginx config (no network)
        if local_certs:
            if not self._nginx_path:
                return {
                    'type': 'ssl_cert_file_validation',
                    'error': 'No nginx config path specified. Use ssl://nginx:///path/to/config --check --local-certs',
                    'exit_code': 2,
                }
            return self._check_nginx_cert_files(warn_days, critical_days)

        # Handle nginx validation mode
        if validate_nginx:
            return self.validate_nginx_ssl(**kwargs)

        # Handle nginx batch mode
        if self._nginx_path:
            return self._check_nginx_domains(
                warn_days, critical_days, advanced, only_failures, severity
            )

        if self._cert_file_path:
            return self._check_cert_file(self._cert_file_path, warn_days, critical_days)

        if not self.host:
            return {'type': 'ssl_check', 'error': 'No host specified', 'exit_code': 2}

        return check_ssl_health(
            self.host, self.port,
            warn_days=warn_days,
            critical_days=critical_days,
            advanced=advanced,
            probe_http=probe_http,
            severity=severity,
        )

    def _check_nginx_domains(
        self, warn_days: int = 30, critical_days: int = 7,
        advanced: bool = False, only_failures: bool = False,
        severity: Optional[str] = None
    ) -> Dict[str, Any]:
        """Check SSL certificates for all domains in nginx config.

        Args:
            warn_days: Days until expiry to trigger warning
            critical_days: Days until expiry to trigger critical
            advanced: Run advanced checks
            only_failures: Only include failures/warnings in results
            severity: Minimum severity to include in each domain's `checks`
                list (display-only, see _batch_check_domains)

        Returns:
            Batch check results
        """
        # Get domains from nginx config
        domain_info = self._get_nginx_domains()
        nothing = nothing_to_check(self._nginx_path or '', domain_info, 'ssl_batch_check')
        if nothing:
            return nothing
        return with_skipped(self._batch_check_domains(
            domain_info['domains'], warn_days, critical_days, advanced, only_failures,
            source=self._nginx_path, severity=severity
        ), domain_info)

    def _scan_nginx_files(
            self, extract: Callable[[NginxAnalyzer], Any]
    ) -> Tuple[List[Tuple[str, Any]], List[Dict[str, str]]]:
        """Run ``extract`` over each nginx config the path (or glob) names.

        Returns ``(scanned, skipped)``: ``(path, extract result)`` per file read, and
        ``{file, error}`` per file that could not be read or parsed, so a skipped
        config is reported instead of shrinking the answer unseen (BACK-1614).
        """
        nginx_path = self._nginx_path or ''
        paths = glob.glob(nginx_path) if '*' in nginx_path else [nginx_path]
        scanned: List[Tuple[str, Any]] = []
        skipped: List[Dict[str, str]] = []
        for path in paths:
            try:
                scanned.append((path, extract(NginxAnalyzer(path))))
            except Exception as e:  # boundary-ok: broad-except -- NginxAnalyzer parses arbitrary user nginx configs and its failure set is not bounded; one bad file must not hide the others' results, and each failure is returned in `skipped` as {file, error} (BACK-1614)
                skipped.append({'file': path, 'error': f'{failure_cause(e)}'})
        return scanned, skipped

    def _collect_cert_entries(self) -> Tuple[List[Dict[str, Any]], List[Dict[str, str]]]:
        """ssl_certificate entries across all matching files, and the files skipped."""
        scanned, skipped = self._scan_nginx_files(lambda a: a.extract_ssl_cert_paths())
        return [entry for _, found in scanned for entry in found], skipped

    @staticmethod
    def _build_cert_validation_summary(results: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Build summary counts from a list of validated cert results."""
        total = len(results)
        failures = sum(1 for r in results if r['status'] == 'failure')
        warnings = sum(1 for r in results if r['status'] == 'warning')
        passed = total - failures - warnings
        overall = 'pass' if failures == 0 and warnings == 0 else (
            'warning' if failures == 0 else 'failure'
        )
        return {
            'total': total,
            'passed': passed,
            'warnings': warnings,
            'failures': failures,
            'overall': overall,
        }

    def _check_nginx_cert_files(
            self, warn_days: int = 30, critical_days: int = 7
    ) -> Dict[str, Any]:
        """Validate SSL cert files referenced in nginx config (local, no network)."""
        all_entries, skipped = self._collect_cert_entries()
        if not all_entries:
            unread = '; '.join(f"{s['file']}: {s['error']}" for s in skipped)
            return {
                'type': 'ssl_cert_file_validation',
                'source': self._nginx_path,
                'error': (f'No nginx config could be read ({unread})' if skipped else
                          'No ssl_certificate directives found in nginx config'),
                'certs_checked': 0,
                'exit_code': 1,
                **({'files_skipped': skipped} if skipped else {}),
            }

        seen: set = set()
        results = []
        for entry in all_entries:
            cert_path = entry['cert_path']
            if cert_path not in seen:
                seen.add(cert_path)
                results.append(self._validate_cert_file(cert_path, entry['domains'], warn_days, critical_days))

        summary = self._build_cert_validation_summary(results)
        return {
            'type': 'ssl_cert_file_validation',
            'source': self._nginx_path,
            'certs_checked': summary['total'],
            'status': summary['overall'],
            'summary': {k: v for k, v in summary.items() if k != 'overall'},
            'results': results,
            'exit_code': status_exit_code(summary['overall']),
            **({'files_skipped': skipped} if skipped else {}),
        }

    def _check_cert_file(self, cert_path: str, warn_days: int, critical_days: int) -> Dict[str, Any]:
        """ssl://file://PEM --check: validate the one certificate file on disk (no network)."""
        results = [self._validate_cert_file(cert_path, [], warn_days, critical_days)]
        summary = self._build_cert_validation_summary(results)
        return {
            'type': 'ssl_cert_file_validation',
            'source': f'ssl://file://{cert_path}',
            'certs_checked': summary['total'],
            'status': summary['overall'],
            'summary': {k: v for k, v in summary.items() if k != 'overall'},
            'results': results,
            'exit_code': status_exit_code(summary['overall']),
        }

    def _validate_cert_file(
            self, cert_path: str, domains: List[str], warn_days: int, critical_days: int
    ) -> Dict[str, Any]:
        """Validate a single SSL certificate file from disk.

        Args:
            cert_path: Absolute path to the certificate file
            domains: Domain names from the nginx server_name directive
            warn_days: Days until expiry to trigger warning
            critical_days: Days until expiry to trigger critical

        Returns:
            Validation result dict with status, cert metadata, and optional issue/error
        """
        if not Path(cert_path).exists():
            return {
                'cert_path': cert_path,
                'domains': domains,
                'status': 'failure',
                'error': f'Certificate file not found: {cert_path}',
            }

        try:
            cert, _chain = load_certificate_from_file(cert_path)
            days = cert.days_until_expiry
            if days < 0:
                status = 'failure'
                issue = f'EXPIRED {abs(days)} days ago'
            elif days < critical_days:
                status = 'failure'
                issue = f'Expires in {days} days (CRITICAL)'
            elif days < warn_days:
                status = 'warning'
                issue = f'Expires in {days} days (WARNING)'
            else:
                status = 'pass'
                issue = None
            result: Dict[str, Any] = {
                'cert_path': cert_path,
                'domains': domains,
                'common_name': cert.common_name,
                'issuer': cert.issuer_name,
                'not_after': cert.not_after.strftime('%Y-%m-%d'),
                'days_until_expiry': days,
                'status': status,
            }
            if issue:
                result['issue'] = issue
            return result
        except (ValueError, OSError) as e:
            return {
                'cert_path': cert_path,
                'domains': domains,
                'status': 'failure',
                'error': failure_of(e).cause,
            }

    def _check_all_domains(self, domains: List[str], warn_days: int,
                           critical_days: int, advanced: bool,
                           severity: Optional[str] = None) -> List[Dict[str, Any]]:
        """Check SSL health for all domains.

        Args:
            domains: List of domain names to check
            warn_days: Days until expiry to trigger warning
            critical_days: Days until expiry to trigger critical
            advanced: Run advanced checks
            severity: Minimum severity to include in each domain's `checks` list

        Returns:
            List of check results for all domains
        """
        all_results = []
        for domain in domains:
            result = check_ssl_health(
                domain, 443, warn_days, critical_days, advanced, severity=severity
            )
            all_results.append(result)
        return all_results

    def _filter_failure_results(self, all_results: List[Dict[str, Any]],
                                 only_failures: bool) -> List[Dict[str, Any]]:
        """Filter results to only failures/warnings if requested.

        Args:
            all_results: All check results
            only_failures: Whether to filter to failures/warnings only

        Returns:
            Filtered results (or all results if not filtering)
        """
        if only_failures:
            return [r for r in all_results if r['status'] in ('failure', 'warning')]
        return all_results

    def _calculate_summary_counts(self, all_results: List[Dict[str, Any]]) -> Dict[str, int]:
        """Calculate summary counts from all results.

        Args:
            all_results: All check results

        Returns:
            Dict with total, passed, warnings, failures counts
        """
        return {
            'total': len(all_results),
            'passed': sum(1 for r in all_results if r['status'] == 'pass'),
            'warnings': sum(1 for r in all_results if r['status'] == 'warning'),
            'failures': sum(1 for r in all_results if r['status'] == 'failure'),
        }

    def _generate_batch_next_steps(self, all_results: List[Dict[str, Any]],
                                    failures: int, warnings: int, advanced: bool,
                                    only_failures: bool, source: Optional[str] = None) -> List[str]:
        """Generate contextual next steps based on results.

        Args:
            all_results: All check results
            failures: Number of failures
            warnings: Number of warnings
            advanced: Whether advanced checks were run
            only_failures: Whether results are filtered to failures
            source: Source description

        Returns:
            List of next step suggestions
        """
        next_steps = []
        if failures > 0 or warnings > 0:
            failed_domains = [r['host'] for r in all_results if r['status'] == 'failure']
            if failed_domains and not advanced:
                next_steps.append(f"Inspect first failure: reveal ssl://{failed_domains[0]} --check --advanced")
            if not only_failures and (failures > 0 or warnings > 0):
                next_steps.append("Show only problems: ... --only-failures")
            if source:
                next_steps.append(f"Validate nginx config: reveal 'ssl://nginx://{source}' --check --validate-nginx")
        return next_steps

    def _determine_overall_status(self, failures: int, warnings: int) -> str:
        """Determine overall batch check status.

        Args:
            failures: Number of failures
            warnings: Number of warnings

        Returns:
            Status string: 'pass', 'warning', or 'failure'
        """
        if failures == 0 and warnings == 0:
            return 'pass'
        return 'warning' if failures == 0 else 'failure'

    def _batch_check_domains(
        self, domains: List[str], warn_days: int = 30, critical_days: int = 7,
        advanced: bool = False, only_failures: bool = False, source: Optional[str] = None,
        severity: Optional[str] = None
    ) -> Dict[str, Any]:
        """Core batch checking logic for SSL certificates.

        Args:
            domains: List of domain names to check
            warn_days: Days until expiry to trigger warning
            critical_days: Days until expiry to trigger critical
            advanced: Run advanced checks
            only_failures: Only include failures/warnings in results
            source: Source description (e.g., file path, nginx config)
            severity: Minimum severity to include in each domain's `checks`
                list -- display-only; summary/status/exit_code below are always
                computed from ALL results, same as only_failures (BACK-1205)

        Returns:
            Batch check results
        """
        # Check all domains
        all_results = self._check_all_domains(domains, warn_days, critical_days, advanced, severity)

        # Filter results if requested
        results = self._filter_failure_results(all_results, only_failures)

        # Calculate summary (based on ALL results, not just filtered)
        summary = self._calculate_summary_counts(all_results)

        # Generate next steps
        next_steps = self._generate_batch_next_steps(
            all_results, summary['failures'], summary['warnings'],
            advanced, only_failures, source
        )

        # Determine overall status
        status = self._determine_overall_status(summary['failures'], summary['warnings'])

        return {
            'type': 'ssl_batch_check',
            'source': source or 'batch',
            'domains_checked': summary['total'],
            'status': status,
            'summary': summary,
            'results': results,  # May be filtered
            'next_steps': next_steps,
            'exit_code': status_exit_code(status),
        }

    def _validate_single_domain(self, domain: str, severity: Optional[str] = None) -> Dict[str, Any]:
        """Validate SSL configuration for a single domain.

        Args:
            domain: Domain to validate
            severity: Minimum severity to include in the returned `issues` list.
                Display-only -- `status` below is decided from the full
                unfiltered issues list before this filter is applied (BACK-1205).

        Returns:
            Validation result with status and issues
        """
        issues = []

        # Get SSL cert for this domain
        try:
            cert_result = check_ssl_health(domain, 443)
        except SSL_CHECK_ERRORS as e:
            issues = [{
                'type': 'connection_error',
                'message': f'Could not connect to {domain}: {e}',
                'severity': 'critical',
            }]
            return {
                'domain': domain,
                'status': 'failure',
                'issues': filter_by_severity(issues, severity),
            }

        # Validates via live SSL connection only
        if cert_result['status'] in ('failure', 'warning'):
            for check in cert_result.get('checks', []):
                if check['status'] in ('failure', 'warning'):
                    issues.append({
                        'type': 'ssl_check_failed',
                        'message': f"{check['name']}: {check['message']}",
                        'severity': 'high' if check['status'] == 'failure' else 'medium',
                    })

        status = 'pass' if not issues else 'failure'
        return {
            'domain': domain,
            'status': status,
            'issues': filter_by_severity(issues, severity),
        }

    def _build_validation_summary(self, validation_results: list) -> Dict[str, Any]:
        """Build summary from validation results.

        Args:
            validation_results: List of domain validation results

        Returns:
            Complete validation summary with statistics and next steps
        """
        total = len(validation_results)
        passed = sum(1 for r in validation_results if r['status'] == 'pass')
        failed = sum(1 for r in validation_results if r['status'] == 'failure')

        # Generate remediation steps
        next_steps = []
        if failed > 0:
            failed_domains = [r['domain'] for r in validation_results if r['status'] == 'failure']
            next_steps.append(f"Inspect failures: reveal ssl://{failed_domains[0]} --check --advanced")
            next_steps.append("Check nginx config for certificate paths")

        return {
            'type': 'ssl_nginx_validation',
            'source': self._nginx_path,
            'domains_validated': total,
            'status': 'pass' if failed == 0 else 'failure',
            'summary': {
                'total': total,
                'passed': passed,
                'failed': failed,
            },
            'results': validation_results,
            'next_steps': next_steps,
            'exit_code': 0 if failed == 0 else 2,
        }

    def validate_nginx_ssl(self, **kwargs) -> Dict[str, Any]:
        """Validate nginx SSL configuration matches actual certificates.

        Cross-validates:
        - Nginx cert paths exist
        - Nginx cert matches served cert
        - All SAN domains have nginx configs

        Returns:
            Validation results with issues and remediation steps
        """
        if not self._nginx_path:
            return {
                'type': 'ssl_nginx_validation',
                'error': 'No nginx path specified (use ssl://nginx:///path/to/config)',
                'exit_code': 2,
            }

        severity = kwargs.get('severity')

        # Get domains from nginx config
        domain_info = self._get_nginx_domains()
        nothing = nothing_to_check(self._nginx_path or '', domain_info, 'ssl_nginx_validation')
        if nothing:
            return nothing
        domains = domain_info['domains']

        # Validate each domain -- status is decided per-domain from the full
        # issue set before severity trims what's returned (see _validate_single_domain)
        validation_results = [self._validate_single_domain(d, severity=severity) for d in domains]

        # Build and return summary
        return with_skipped(self._build_validation_summary(validation_results), domain_info)


def _extract_ssl_domains_from_nginx(structure: Dict[str, Any]) -> set:
    """Extract SSL-enabled domains from nginx structure.

    Args:
        structure: Parsed nginx structure

    Returns:
        Set of domain names
    """
    domains = set()
    servers = structure.get('servers', [])

    for server in servers:
        signature = server.get('signature', '')
        # Look for SSL servers (port 443 or SSL indicator)
        if '443' in signature or 'SSL' in signature:
            # Extract domain from signature (format: "domain.com [443 (SSL)]")
            domain = signature.split()[0] if signature else None
            if domain and domain != '_':  # Skip default server
                domains.add(domain)

    return domains


def _build_batch_summary(results: list, nginx_path: str) -> Dict[str, Any]:
    """Build batch check summary from results.

    Args:
        results: List of SSL check results
        nginx_path: Source nginx config path

    Returns:
        Complete batch check summary
    """
    total = len(results)
    passed = sum(1 for r in results if r['status'] == 'pass')
    warnings = sum(1 for r in results if r['status'] == 'warning')
    failures = sum(1 for r in results if r['status'] == 'failure')

    # Determine overall status
    if failures == 0 and warnings == 0:
        status = 'pass'
    elif failures == 0:
        status = 'warning'
    else:
        status = 'failure'

    return {
        'type': 'ssl_batch_check',
        'source': nginx_path,
        'domains_checked': total,
        'status': status,
        'summary': {
            'total': total,
            'passed': passed,
            'warnings': warnings,
            'failures': failures,
        },
        'results': results,
        'exit_code': status_exit_code(status),
    }


def batch_check_from_nginx(
    nginx_path: str, warn_days: int = 30, critical_days: int = 7
) -> Dict[str, Any]:
    """Check SSL certificates for all domains in an nginx config.

    Args:
        nginx_path: Path to nginx configuration file
        warn_days: Days until expiry to trigger warning
        critical_days: Days until expiry to trigger critical

    Returns:
        Batch check results
    """
    # Parse nginx config
    analyzer = NginxAnalyzer(nginx_path)
    structure = analyzer.get_structure()

    # Extract domains from SSL server blocks
    domains = _extract_ssl_domains_from_nginx(structure)

    # Check each domain
    results = [
        check_ssl_health(domain, 443, warn_days, critical_days)
        for domain in sorted(domains)
    ]

    # Build and return summary
    return _build_batch_summary(results, nginx_path)
