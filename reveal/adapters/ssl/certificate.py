"""SSL certificate fetching and analysis."""

import http.client
import re
import socket
import ssl
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple

from cryptography import x509
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.backends import default_backend

from ...errors import RequestValidationError
from ...utils.severity import filter_by_severity

_EXPIRING_WITHIN_RE = re.compile(r'^[0-9]+[dD]?$')


def parse_expiring_within(value: object) -> Optional[int]:
    """Parse ``--expiring-within`` / ``?expiring-within=`` into non-negative whole days (BACK-2929).

    Accepts ``None`` (unset), whole-day integers or strings with an optional single ``d`` suffix
    (e.g. ``30``, ``'30'``, ``'30d'``). Raises ``RequestValidationError`` naming the bad value
    for anything else so CLI exits 2 instead of silently falling back to the default threshold.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        raise RequestValidationError(
            f"invalid --expiring-within value {value!r}: expected non-negative whole days (e.g. 30 or 30d)"
        )
    text = str(value).strip()
    if not _EXPIRING_WITHIN_RE.match(text):
        raise RequestValidationError(
            f"invalid --expiring-within value {value!r}: expected non-negative whole days (e.g. 30 or 30d)"
        )
    digits = text[:-1] if text[-1] in ('d', 'D') else text
    return int(digits)

# Named failures of a live TLS check: socket and TLS errors (OSError covers
# ssl.SSLError, socket.timeout, socket.gaierror), a bad hostname or an
# unparseable certificate (ValueError covers ssl.CertificateError and
# UnicodeError), and a reply http.client cannot parse (the --probe-http leg).
# check_ssl_health turns these into a 'failure' result; callers that wrap it
# catch the same set.
SSL_CHECK_ERRORS = (OSError, ValueError, http.client.HTTPException)

# cryptography's named failures while reading a certificate: undecodable DER
# (ValueError) and the x509 errors it raises lazily on a malformed version,
# a duplicated extension or a SAN entry type it does not know. None of these
# subclasses ValueError except the first.
_CERT_PARSE_ERRORS = (
    ValueError, x509.InvalidVersion, x509.DuplicateExtension,
    x509.UnsupportedGeneralNameType,
)


@dataclass
class CertificateInfo:
    """Parsed SSL certificate information."""

    subject: Dict[str, str]
    issuer: Dict[str, str]
    not_before: datetime
    not_after: datetime
    serial_number: str
    version: int
    san: List[str]  # Subject Alternative Names
    signature_algorithm: Optional[str] = None
    ocsp_url: Optional[str] = None

    @property
    def days_until_expiry(self) -> int:
        """Days until certificate expires."""
        now = datetime.now(timezone.utc)
        delta = self.not_after - now
        return delta.days

    @property
    def is_expired(self) -> bool:
        """Check if certificate is expired."""
        return self.days_until_expiry < 0

    @property
    def common_name(self) -> str:
        """Get the common name from subject."""
        return self.subject.get('commonName', 'Unknown')

    @property
    def issuer_name(self) -> str:
        """Get issuer organization or common name."""
        return (
            self.issuer.get('organizationName')
            or self.issuer.get('commonName')
            or 'Unknown'
        )

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            'subject': self.subject,
            'issuer': self.issuer,
            'not_before': self.not_before.isoformat(),
            'not_after': self.not_after.isoformat(),
            'days_until_expiry': self.days_until_expiry,
            'is_expired': self.is_expired,
            'serial_number': self.serial_number,
            'version': self.version,
            'san': self.san,
            'signature_algorithm': self.signature_algorithm,
            'ocsp_url': self.ocsp_url,
            'common_name': self.common_name,
            'issuer_name': self.issuer_name,
        }


class SSLFetcher:
    """Fetch and parse SSL certificates from remote hosts."""

    def __init__(self, timeout: float = 10.0):
        """Initialize SSL fetcher.

        Args:
            timeout: Connection timeout in seconds
        """
        self.timeout = timeout

    def _get_peer_cert(self, ssock) -> dict:
        """Get peer cert dict from an open SSL socket, with binary fallback."""
        cert = ssock.getpeercert(binary_form=False)
        binary_cert = ssock.getpeercert(binary_form=True)
        if cert:
            # ssl.getpeercert() doesn't include signatureAlgorithm; extract from binary
            if binary_cert:
                try:
                    x509_cert = x509.load_der_x509_certificate(binary_cert, default_backend())
                    cert = dict(cert)
                    sig_hash = x509_cert.signature_hash_algorithm
                    if sig_hash:
                        cert['signatureAlgorithm'] = sig_hash.name.upper()
                    cert['ocspUrl'] = self._extract_ocsp_url(binary_cert)
                except (ValueError, UnsupportedAlgorithm):  # undecodable DER or an unknown hash: augmentation is optional
                    pass
            return cert
        if binary_cert:
            return self._parse_binary_cert(binary_cert)
        raise ssl.SSLError("No certificate received from server")

    def fetch_certificate(
        self, host: str, port: int = 443
    ) -> Tuple[CertificateInfo, List[CertificateInfo]]:
        """Fetch SSL certificate from host.

        Args:
            host: Hostname to connect to
            port: Port number (default 443)

        Returns:
            Tuple of (leaf certificate, chain certificates)

        Raises:
            ssl.SSLError: On SSL/TLS errors
            socket.error: On connection errors
            socket.timeout: On timeout
        """
        context = ssl.create_default_context()
        # We want to fetch even if there are issues, for diagnostic purposes
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE

        with socket.create_connection((host, port), timeout=self.timeout) as sock:
            with context.wrap_socket(sock, server_hostname=host) as ssock:
                leaf = self._parse_certificate(self._get_peer_cert(ssock))
                # Note: Python's ssl module doesn't easily expose the full chain
                # We'd need PyOpenSSL for that. For now, just return the leaf.
                return leaf, []

    def fetch_certificate_with_verification(
        self, host: str, port: int = 443
    ) -> Tuple[CertificateInfo, List[CertificateInfo], Dict[str, Any]]:
        """Fetch certificate with full verification status.

        Args:
            host: Hostname to connect to
            port: Port number

        Returns:
            Tuple of (leaf cert, chain, verification_result). ``verified`` is true only when the
            default-context handshake succeeded (chain and hostname); ``hostname_match`` is
            whether the leaf's SANs cover ``host``, also when the chain failed.
        """
        verification: Dict[str, bool | str | None] = {
            'verified': False,
            'error': None,
            'hostname_match': False,
        }

        # First try with verification enabled
        try:
            context = ssl.create_default_context()
            with socket.create_connection((host, port), timeout=self.timeout) as sock:
                with context.wrap_socket(sock, server_hostname=host) as ssock:
                    # _get_peer_cert adds signatureAlgorithm and ocspUrl, which the
                    # getpeercert() dict lacks even on a verified connection.
                    leaf = self._parse_certificate(self._get_peer_cert(ssock))
                    verification['verified'] = True
                    verification['hostname_match'] = True
                    return leaf, [], verification
        except ssl.SSLError as e:
            # ssl.CertificateError is SSLCertVerificationError: an untrusted chain lands here
            # too, so the exception cannot say whether the name is covered (BACK-2316).
            verification['error'] = str(e)

        # Fallback to unverified fetch for diagnostics
        leaf, chain = self.fetch_certificate(host, port)
        verification['hostname_match'] = _hostname_matches_san(host, leaf.san)
        return leaf, chain, verification

    def _parse_certificate(self, cert: Dict) -> CertificateInfo:
        """Parse certificate dict into CertificateInfo.

        Args:
            cert: Certificate dict from getpeercert()

        Returns:
            Parsed CertificateInfo
        """
        # Parse subject
        subject = {}
        for rdn in cert.get('subject', ()):
            for key, value in rdn:
                subject[key] = value

        # Parse issuer
        issuer = {}
        for rdn in cert.get('issuer', ()):
            for key, value in rdn:
                issuer[key] = value

        # Parse dates
        not_before = self._parse_cert_date(cert.get('notBefore', ''))
        not_after = self._parse_cert_date(cert.get('notAfter', ''))

        # Parse SANs
        san = []
        for san_type, san_value in cert.get('subjectAltName', ()):
            if san_type == 'DNS':
                san.append(san_value)

        return CertificateInfo(
            subject=subject,
            issuer=issuer,
            not_before=not_before,
            not_after=not_after,
            serial_number=str(cert.get('serialNumber', '')),
            version=cert.get('version', 0),
            san=san,
            signature_algorithm=cert.get('signatureAlgorithm'),
            ocsp_url=cert.get('ocspUrl'),
        )

    @staticmethod
    def _extract_san_from_cert(cert: Any) -> List[Tuple[str, str]]:
        """Extract Subject Alternative Names from a parsed x509 cert object."""
        san: List[Tuple[str, str]] = []
        try:
            san_ext = cert.extensions.get_extension_for_oid(
                x509.oid.ExtensionOID.SUBJECT_ALTERNATIVE_NAME
            )
            for name in san_ext.value:  # type: ignore[attr-defined]
                if isinstance(name, x509.DNSName):
                    san.append(('DNS', name.value))
                elif isinstance(name, x509.IPAddress):
                    san.append(('IP Address', str(name.value)))
        except x509.ExtensionNotFound:
            pass
        return san

    @staticmethod
    def _extract_ocsp_url(binary_cert: bytes) -> Optional[str]:
        """Extract OCSP responder URL from certificate AIA extension.

        Returns the URL string, or None if no OCSP entry is present (common
        for Let's Encrypt ECDSA certs issued mid-2025+).
        """
        try:
            cert = x509.load_der_x509_certificate(binary_cert, default_backend())
            aia = cert.extensions.get_extension_for_oid(
                x509.oid.ExtensionOID.AUTHORITY_INFORMATION_ACCESS
            )
            for desc in aia.value:  # type: ignore[attr-defined]
                if desc.access_method == x509.oid.AuthorityInformationAccessOID.OCSP:
                    return desc.access_location.value
        except (x509.ExtensionNotFound, ValueError):  # no AIA extension (common), or undecodable DER
            pass
        return None

    def _parse_binary_cert(self, binary_cert: bytes) -> Dict:
        """Parse binary certificate when getpeercert() returns None.

        This happens when verify_mode is CERT_NONE.
        Uses cryptography library to properly parse DER-encoded certs.

        Args:
            binary_cert: DER-encoded certificate bytes

        Returns:
            Certificate dict matching ssl.getpeercert() format

        Raises:
            ValueError: The bytes are not a parseable DER certificate.
        """
        try:
            cert = x509.load_der_x509_certificate(binary_cert, default_backend())

            # Extract subject components
            subject = []
            for attr in cert.subject:
                oid_name = attr.oid._name
                subject.append(((oid_name, attr.value),))

            # Extract issuer components
            issuer = []
            for attr in cert.issuer:
                oid_name = attr.oid._name
                issuer.append(((oid_name, attr.value),))

            # Extract SANs
            san = self._extract_san_from_cert(cert)

            # Format dates like ssl module does: 'Jan  5 12:00:00 2026 GMT'
            not_before = cert.not_valid_before_utc.strftime('%b %d %H:%M:%S %Y GMT')
            not_after = cert.not_valid_after_utc.strftime('%b %d %H:%M:%S %Y GMT')

            sig_algo = None
            try:
                sig_hash = cert.signature_hash_algorithm
                if sig_hash:
                    sig_algo = sig_hash.name.upper()
            except UnsupportedAlgorithm:  # a hash cryptography doesn't know: leave it unset
                pass

            result = {
                'subject': tuple(subject),
                'issuer': tuple(issuer),
                'notBefore': not_before,
                'notAfter': not_after,
                'serialNumber': format(cert.serial_number, 'X'),
                'version': cert.version.value + 1,  # x509 version is 0-indexed
                'subjectAltName': tuple(san),
            }
            if sig_algo:
                result['signatureAlgorithm'] = sig_algo
            return result
        except _CERT_PARSE_ERRORS as e:
            # Not an empty cert: an empty dict reaches _parse_certificate as
            # "expires now" and reads as a certificate that just expired.
            raise ValueError(f"Could not parse certificate: {e}") from e

    def _parse_cert_date(self, date_str: str) -> datetime:
        """Parse certificate date string.

        Args:
            date_str: Date in format 'Mon DD HH:MM:SS YYYY GMT'

        Returns:
            Parsed datetime (UTC)
        """
        if not date_str:
            return datetime.now(timezone.utc)

        try:
            # Format: 'Jan  5 12:00:00 2026 GMT'
            dt = datetime.strptime(date_str, '%b %d %H:%M:%S %Y %Z')
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            # Fallback
            return datetime.now(timezone.utc)


# Helper functions for SSL health checks

def _check_certificate_expiry(
    days: int, warn_days: int, critical_days: int
) -> Dict[str, Any]:
    """Check certificate expiry status.

    Args:
        days: Days until certificate expires
        warn_days: Warning threshold
        critical_days: Critical threshold

    Returns:
        Certificate expiry check result dict
    """
    if days < 0:
        status = 'failure'
        message = f'Certificate expired {abs(days)} days ago'
    elif days < critical_days:
        status = 'failure'
        message = f'Certificate expires in {days} days (critical threshold: {critical_days})'
    elif days < warn_days:
        status = 'warning'
        message = f'Certificate expires in {days} days (warning threshold: {warn_days})'
    else:
        status = 'pass'
        message = f'Certificate valid for {days} days'

    return {
        'name': 'certificate_expiry',
        'status': status,
        'value': f'{days} days',
        'threshold': f'{warn_days}/{critical_days} days',
        'message': message,
        'severity': 'high',
    }


def _check_chain_verification(verification: Dict[str, Any]) -> Dict[str, Any]:
    """Check certificate chain verification status.

    Args:
        verification: Verification result dict

    Returns:
        Chain verification check result dict
    """
    if verification['verified']:
        return {
            'name': 'chain_verification',
            'status': 'pass',
            'value': 'Valid',
            'threshold': 'Trusted chain',
            'message': 'Certificate chain verified by system trust store',
            'severity': 'high',
        }
    else:
        return {
            'name': 'chain_verification',
            'status': 'warning',
            'value': 'Unverified',
            'threshold': 'Trusted chain',
            'message': f'Chain verification failed: {verification["error"]}',
            'severity': 'high',
        }


def _hostname_matches_san(host: str, san_list: List[str]) -> bool:
    """Check if hostname matches any SAN entry.

    Wildcard SANs (``*.example.com``) match exactly one subdomain level
    per RFC 6125 §6.4.3 — ``sub.example.com`` matches but
    ``deep.sub.example.com`` does not.

    Args:
        host: Hostname to check
        san_list: List of Subject Alternative Names

    Returns:
        True if hostname matches any SAN entry
    """
    if host in san_list:
        return True
    for san in san_list:
        if san.startswith('*.'):
            # Wildcard matches one level only: host must be <label>.<san_suffix>
            suffix = san[1:]  # e.g. ".example.com"
            if host.endswith(suffix) and '.' not in host[:-len(suffix)]:
                return True
    return False


def _check_hostname_match(
    host: str, leaf: CertificateInfo, verification: Dict[str, Any]
) -> Dict[str, Any]:
    """Check if certificate is valid for the hostname.

    Args:
        host: Hostname to verify
        leaf: Certificate information
        verification: Verification result dict

    Returns:
        Hostname match check result dict
    """
    if verification['hostname_match']:
        return {
            'name': 'hostname_match',
            'status': 'pass',
            'value': 'Match',
            'threshold': f'Matches {host}',
            'message': f'Certificate valid for {host}',
            'severity': 'high',
        }

    # Check if hostname is in SANs
    if _hostname_matches_san(host, leaf.san):
        return {
            'name': 'hostname_match',
            'status': 'pass',
            'value': 'Match (SAN)',
            'threshold': f'Matches {host}',
            'message': f'Certificate valid for {host} via SAN',
            'severity': 'high',
        }

    # Hostname mismatch — enrich with wildcard hint and cert store path (BACK-133)
    result = {
        'name': 'hostname_match',
        'status': 'failure',
        'value': 'Mismatch',
        'threshold': f'Matches {host}',
        'message': f'Certificate not valid for {host}',
        'severity': 'high',
    }

    # Wildcard coverage hint: could *.parent.tld cover this host?
    parts = host.split('.')
    if len(parts) >= 2:
        wildcard = '*.' + '.'.join(parts[1:])
        # Check if cert already has the wildcard but it still didn't match
        # (e.g. *.example.com won't cover sub.sub.example.com)
        has_wildcard = wildcard in leaf.san
        result['wildcard_candidate'] = wildcard
        if has_wildcard:
            result['wildcard_note'] = (
                f'Cert has {wildcard} but it does not cover {host} '
                f'(wildcards match one level only)'
            )
        else:
            result['wildcard_note'] = (
                f'A wildcard cert for {wildcard} would cover this domain'
            )

    # cPanel cert store path hint
    result['cert_store_path'] = f'/var/cpanel/ssl/apache_tls/{host}/'

    return result


def _determine_overall_ssl_status(checks: List[Dict[str, Any]]) -> str:
    """Determine overall SSL health status from check results.

    Args:
        checks: List of check result dicts

    Returns:
        Overall status (failure, warning, or pass)
    """
    statuses = [c['status'] for c in checks]
    if 'failure' in statuses:
        return 'failure'
    elif 'warning' in statuses:
        return 'warning'
    else:
        return 'pass'


def _calculate_ssl_check_summary(checks: List[Dict[str, Any]]) -> Dict[str, int]:
    """Calculate summary counts from SSL check results.

    Args:
        checks: List of check result dicts

    Returns:
        Summary dict with total, passed, warnings, failures counts
    """
    return {
        'total': len(checks),
        'passed': sum(1 for c in checks if c['status'] == 'pass'),
        'warnings': sum(1 for c in checks if c['status'] == 'warning'),
        'failures': sum(1 for c in checks if c['status'] == 'failure'),
    }


def _build_ssl_health_success_result(
    host: str,
    port: int,
    overall_status: str,
    leaf: CertificateInfo,
    checks: List[Dict[str, Any]],
    summary: Dict[str, int],
    advanced: bool,
) -> Dict[str, Any]:
    """Build successful SSL health check result.

    Args:
        host: Hostname checked
        port: Port checked
        overall_status: Overall status
        leaf: Certificate information
        checks: List of check results
        summary: Summary counts
        advanced: Whether advanced checks were run

    Returns:
        SSL health check result dict
    """
    return {
        'type': 'ssl_check_advanced' if advanced else 'ssl_check',
        'host': host,
        'port': port,
        'status': overall_status,
        'certificate': leaf.to_dict(),
        'checks': checks,
        'summary': summary,
        'exit_code': status_exit_code(overall_status),
    }


_STATUS_EXIT_CODES = {'pass': 0, 'warning': 1, 'failure': 2}


def status_exit_code(status: str) -> int:
    """Exit code for an ssl:// check status: 0 pass, 1 warning, 2 failure (or anything else).

    Every ``--check`` mode (one host, nginx batch, cert file, ``--local-certs``) uses this so the
    0/1/2 contract holds the same way in each.
    """
    return _STATUS_EXIT_CODES.get(status, 2)


def _build_ssl_health_error_result(
    host: str, port: int, error: Exception, advanced: bool
) -> Dict[str, Any]:
    """Build SSL health check error result.

    Args:
        host: Hostname checked
        port: Port checked
        error: Exception that occurred
        advanced: Whether advanced checks were requested

    Returns:
        SSL health check error result dict
    """
    return {
        'type': 'ssl_check_advanced' if advanced else 'ssl_check',
        'host': host,
        'port': port,
        'status': 'failure',
        'error': str(error),  # boundary-ok: oserror-cause -- a TLS connection error, no filename
        'checks': [{
            'name': 'connection',
            'status': 'failure',
            'value': 'Failed',
            'threshold': 'Successful connection',
            'message': str(error),  # boundary-ok: oserror-cause -- as above
            'severity': 'critical',
        }],
        'summary': {
            'total': 1,
            'passed': 0,
            'warnings': 0,
            'failures': 1,
        },
        'exit_code': 2,
    }


def _check_http_redirect(host: str) -> Dict[str, Any]:
    """Check that HTTP redirects to HTTPS for host.

    Args:
        host: Hostname to probe (port 80)

    Returns:
        Check result dict with name 'http_redirect'
    """
    from .probe import probe_http_redirect
    probe = probe_http_redirect(host)
    redirects = probe.get('redirects_to_https', False)
    error = probe.get('error')
    hops = probe.get('hop_count', 0)

    if error and not probe.get('redirect_chain'):
        status = 'warning'
        message = f'HTTP probe failed: {error}'
    elif redirects:
        status = 'pass'
        message = f'HTTP redirects to HTTPS ({hops} hop{"s" if hops != 1 else ""})'
    else:
        final = probe.get('final_url', '')
        status = 'failure'
        message = f'HTTP does not redirect to HTTPS (final: {final})'

    return {
        'name': 'http_redirect',
        'status': status,
        'value': 'redirects' if redirects else 'no-redirect',
        'message': message,
        'severity': 'high',
        'probe': probe,
    }


def check_ssl_health(
    host: str, port: int = 443, warn_days: int = 30, critical_days: int = 7,
    advanced: bool = False, probe_http: bool = False, severity: Optional[str] = None
) -> Dict[str, Any]:
    """Run SSL health checks on a host.

    Args:
        host: Hostname to check
        port: Port number
        warn_days: Days until expiry to trigger warning
        critical_days: Days until expiry to trigger critical
        advanced: Include advanced checks (TLS version, key strength, etc.)
        probe_http: Check that HTTP redirects to HTTPS
        severity: Minimum severity to include in the returned `checks` list
            (low/medium/high/critical). Display-only -- `status`/`summary`/
            `exit_code` are computed from the full unfiltered check set before
            this filter is applied (BACK-1205).

    Returns:
        Health check result dict
    """
    fetcher = SSLFetcher()

    try:
        leaf, chain, verification = fetcher.fetch_certificate_with_verification(host, port)

        # Run all checks
        checks = []
        checks.append(_check_certificate_expiry(leaf.days_until_expiry, warn_days, critical_days))
        checks.append(_check_chain_verification(verification))
        checks.append(_check_hostname_match(host, leaf, verification))

        # Add advanced checks if requested
        if advanced:
            advanced_checks = _run_advanced_checks(host, port, leaf, timeout=fetcher.timeout)
            checks.extend(advanced_checks['checks'])

        # Add HTTP redirect check if requested
        if probe_http:
            checks.append(_check_http_redirect(host))

        # Calculate overall status and summary
        overall_status = _determine_overall_ssl_status(checks)
        summary = _calculate_ssl_check_summary(checks)

        # Build result (status/summary/exit_code already computed from the full
        # `checks` above; next_steps also uses the unfiltered list -- severity
        # only trims what's returned in result['checks'])
        result = _build_ssl_health_success_result(
            host, port, overall_status, leaf, checks, summary, advanced
        )

        # Add next steps for advanced mode
        if advanced:
            result['next_steps'] = _generate_remediation_steps(checks, host)

        if severity:
            result['checks'] = filter_by_severity(result['checks'], severity)

        return result

    except SSL_CHECK_ERRORS as e:
        return _build_ssl_health_error_result(host, port, e, advanced)


def _check_tls_version(host: str, port: int, timeout: float) -> Tuple[Dict[str, Any], bool]:
    """Connect to host and return a TLS version check dict and a has_failures flag."""
    try:
        context = ssl.create_default_context()
        with socket.create_connection((host, port), timeout=timeout) as sock:
            with context.wrap_socket(sock, server_hostname=host) as ssock:
                tls_version = ssock.version()
                cipher_info = ssock.cipher()  # (name, protocol, bits) or None
        cipher_name = cipher_info[0] if cipher_info else 'Unknown'
        cipher_bits = cipher_info[2] if cipher_info else None
        cipher_suffix = f' / {cipher_name} ({cipher_bits}-bit)' if cipher_bits else ''
        if tls_version in ('TLSv1.3',):
            status, message, failed = 'pass', f'Using {tls_version}{cipher_suffix} (recommended)', False
        elif tls_version in ('TLSv1.2',):
            status, message, failed = 'pass', f'Using {tls_version}{cipher_suffix} (acceptable)', False
        else:
            status, message, failed = 'warning', f'Using {tls_version}{cipher_suffix} (outdated, upgrade to TLS 1.2+)', True
        return {'name': 'tls_version', 'status': status, 'value': tls_version,
                'threshold': 'TLS 1.2+', 'message': message, 'severity': 'medium',
                'cipher_name': cipher_name, 'cipher_bits': cipher_bits}, failed
    except (OSError, ValueError) as e:  # connect/handshake errors, or a bad hostname
        return {'name': 'tls_version', 'status': 'warning', 'value': 'Unknown',
                'threshold': 'TLS 1.2+', 'message': f'Could not determine TLS version: {e}',  # boundary-ok: oserror-cause -- a connect or handshake error names a host and port, never a filesystem path
                'severity': 'low'}, False


def _check_self_signed(cert: CertificateInfo):
    """Return (check_dict, is_failed) for self-signed detection."""
    is_self_signed = cert.subject.get('commonName') == cert.issuer.get('commonName')
    if is_self_signed:
        return {'name': 'self_signed', 'status': 'warning', 'value': 'Self-signed',
                'threshold': 'CA-signed', 'message': 'Certificate is self-signed (not trusted by browsers)',
                'severity': 'high'}, True
    return {'name': 'self_signed', 'status': 'pass', 'value': 'CA-signed',
            'threshold': 'CA-signed', 'message': 'Certificate signed by trusted CA',
            'severity': 'info'}, False


def _check_cert_type(cert: CertificateInfo, is_wildcard: bool) -> Dict[str, Any]:
    """Return check_dict for wildcard vs single-domain detection."""
    if is_wildcard:
        return {'name': 'certificate_type', 'status': 'info', 'value': 'Wildcard',
                'threshold': 'N/A', 'message': f'Wildcard certificate (covers *.{cert.common_name.lstrip("*.")})',
                'severity': 'info'}
    return {'name': 'certificate_type', 'status': 'info', 'value': 'Single domain',
            'threshold': 'N/A', 'message': f'Single domain certificate ({len(cert.san)} SANs)',
            'severity': 'info'}


def _check_issuer_type(cert: CertificateInfo) -> Dict[str, Any]:
    """Return check_dict for issuer type (Let's Encrypt detection)."""
    if "let's encrypt" in cert.issuer_name.lower():
        return {'name': 'issuer_type', 'status': 'info', 'value': "Let's Encrypt",
                'threshold': 'N/A', 'message': "Let's Encrypt certificate (auto-renews every 90 days)",
                'severity': 'info'}
    return {'name': 'issuer_type', 'status': 'info', 'value': cert.issuer_name,
            'threshold': 'N/A', 'message': f'Issued by {cert.issuer_name}', 'severity': 'info'}


def _check_signature_algorithm(cert: CertificateInfo):
    """Return (check_dict, is_failed) for signature algorithm strength."""
    sig_algo = cert.signature_algorithm or ''
    sig_lower = sig_algo.lower()
    if 'sha256' in sig_lower or 'sha384' in sig_lower or 'sha512' in sig_lower:
        return {'name': 'signature_algorithm', 'status': 'pass', 'value': sig_algo,
                'threshold': 'SHA-256+', 'message': f'Using secure signature algorithm ({sig_algo})',
                'severity': 'medium'}, False
    if 'sha1' in sig_lower:
        return {'name': 'signature_algorithm', 'status': 'warning', 'value': sig_algo,
                'threshold': 'SHA-256+', 'message': f'Using weak signature algorithm ({sig_algo}), should upgrade to SHA-256+',
                'severity': 'medium'}, True
    return {'name': 'signature_algorithm', 'status': 'info', 'value': sig_algo or 'Unknown',
            'threshold': 'SHA-256+', 'message': f'Signature algorithm: {sig_algo or "Unknown"}',
            'severity': 'low'}, False


def _check_ocsp_availability(cert: CertificateInfo) -> Dict[str, Any]:
    """Return an info check for OCSP stapling feasibility.

    Surfaces absence of OCSP URL, which is common for Let's Encrypt ECDSA certs
    issued mid-2025+ after LE retired their OCSP service for these certs.
    """
    if cert.ocsp_url:
        return {
            'name': 'ocsp_stapling',
            'status': 'info',
            'value': 'Available',
            'threshold': 'N/A',
            'message': f'OCSP responder available ({cert.ocsp_url})',
            'severity': 'info',
        }
    is_le = "let's encrypt" in cert.issuer_name.lower()
    if is_le:
        message = (
            "No OCSP responder URL in certificate (Let's Encrypt ECDSA certs "
            "issued mid-2025+ omit OCSP). Remove ssl_stapling from nginx config "
            "to suppress reload warnings."
        )
    else:
        message = "No OCSP responder URL in certificate AIA extension."
    return {
        'name': 'ocsp_stapling',
        'status': 'info',
        'value': 'No OCSP URL',
        'threshold': 'N/A',
        'message': message,
        'severity': 'info',
    }


def _run_advanced_checks(
    host: str, port: int, cert: CertificateInfo, timeout: float = 10.0
) -> Dict[str, Any]:
    """Run advanced SSL health checks."""
    tls_check, tls_failed = _check_tls_version(host, port, timeout)
    is_wildcard = any(san.startswith('*.') for san in cert.san)
    self_signed_check, self_signed_failed = _check_self_signed(cert)
    sig_check, sig_failed = _check_signature_algorithm(cert)

    checks = [
        tls_check,
        self_signed_check,
        _check_cert_type(cert, is_wildcard),
        _check_issuer_type(cert),
        sig_check,
        _check_ocsp_availability(cert),
    ]
    return {
        'checks': checks,
        'has_failures': tls_failed or self_signed_failed or sig_failed,
    }


def _detect_ssl_issues(checks: List[Dict[str, Any]]) -> Dict[str, bool]:
    """Detect SSL issues from check results.

    Args:
        checks: List of check results

    Returns:
        Dict of issue flags
    """
    return {
        'expiry': any(c['name'] == 'certificate_expiry' and c['status'] in ('failure', 'warning') for c in checks),
        'chain': any(c['name'] == 'chain_verification' and c['status'] != 'pass' for c in checks),
        'hostname': any(c['name'] == 'hostname_match' and c['status'] == 'failure' for c in checks),
        'self_signed': any(c['name'] == 'self_signed' and c['value'] == 'Self-signed' for c in checks),
        'tls': any(c['name'] == 'tls_version' and c['status'] == 'warning' for c in checks)
    }


def _add_remediation_for_issues(issues: Dict[str, bool], host: str) -> List[str]:
    """Add remediation steps for detected issues.

    Args:
        issues: Dict of issue flags
        host: Hostname

    Returns:
        List of remediation steps
    """
    steps = []

    if issues['expiry']:
        steps.append("Renew certificate before expiry (use certbot for Let's Encrypt)")

    if issues['chain']:
        steps.append("Verify certificate chain includes intermediate certificates")
        steps.append("Check server configuration includes full certificate chain")

    if issues['hostname']:
        steps.append(f"Verify certificate includes {host} in SANs")
        steps.append("Consider obtaining a new certificate with correct hostname")

    if issues['self_signed']:
        steps.append("Replace self-signed certificate with CA-signed certificate (e.g., Let's Encrypt)")

    if issues['tls']:
        steps.append("Upgrade server to support TLS 1.2+ (disable TLS 1.0/1.1)")

    # Add general inspection steps if any issues found
    if steps:
        steps.append(f"View full certificate: reveal ssl://{host}")
        steps.append(f"Check certificate chain: reveal ssl://{host}/chain")

    return steps


def load_certificate_from_file(path: str) -> Tuple[CertificateInfo, List[CertificateInfo]]:
    """Load and parse a PEM or DER certificate file from disk (S2).

    Args:
        path: Filesystem path to a .pem, .crt, .cer, or .der file.
              cPanel combined files (/var/cpanel/ssl/apache_tls/DOMAIN/combined) are PEM.

    Returns:
        Tuple of (leaf CertificateInfo, chain list).  Chain is extracted from
        PEM files that contain multiple certificates (combined format).

    Raises:
        FileNotFoundError: If path does not exist.
        ValueError: If file cannot be parsed as a certificate.
    """
    from pathlib import Path as _Path
    data = _Path(path).read_bytes()

    # PEM may contain multiple certs (combined = leaf + chain)
    if b'-----BEGIN CERTIFICATE-----' in data:
        pem_blocks = []
        current: List[bytes] = []
        for raw_line in data.splitlines(keepends=True):  # boundary-ok: splitlines -- PEM blocks, no line numbers
            current.append(raw_line)
            if b'-----END CERTIFICATE-----' in raw_line:
                pem_blocks.append(b''.join(current))
                current = []
        if not pem_blocks:
            raise ValueError(f"No PEM certificate blocks found in {path}")

        certs = []
        fetcher = SSLFetcher()
        for block in pem_blocks:
            try:
                x509_cert = x509.load_pem_x509_certificate(block, default_backend())
                cert_dict = fetcher._parse_binary_cert(
                    x509_cert.public_bytes(
                        __import__('cryptography.hazmat.primitives.serialization',
                                   fromlist=['Encoding']).Encoding.DER
                    )
                )
                certs.append(fetcher._parse_certificate(cert_dict))
            except ValueError as exc:  # load_pem and _parse_binary_cert both raise ValueError
                raise ValueError(f"Failed to parse PEM block in {path}: {exc}") from exc

        return certs[0], certs[1:]
    else:
        # Try DER
        try:
            fetcher = SSLFetcher()
            cert_dict = fetcher._parse_binary_cert(data)
            leaf = fetcher._parse_certificate(cert_dict)
            return leaf, []
        except ValueError as exc:  # _parse_binary_cert raises ValueError on undecodable DER
            raise ValueError(f"Failed to parse certificate file {path}: {exc}") from exc


def _generate_remediation_steps(checks: List[Dict[str, Any]], host: str) -> List[str]:
    """Generate remediation steps based on check results.

    Args:
        checks: List of check results
        host: Hostname

    Returns:
        List of remediation steps
    """
    issues = _detect_ssl_issues(checks)
    return _add_remediation_for_issues(issues, host)


def _warning_state(checks: list) -> tuple:
    """('warning', message) for a warning result: empty message when the expiry check is the
    warning (the days say it), else the message of the check that warned."""
    warned: Dict[str, Any] = next((c for c in checks if c.get('status') == 'warning'), {})
    if warned.get('name') in (None, 'certificate_expiry'):
        return 'warning', ''
    return 'warning', warned.get('message') or warned.get('name') or 'ssl check warning'


def _failure_state(ssl_result: dict, checks: list, days: Any) -> tuple:
    """('critical' | 'error', message) for a failed result. A failure other than expiry
    (hostname, connection) wins over an expiry failure on the same certificate."""
    failures = [c for c in checks if c.get('status') == 'failure']
    other = next((c for c in failures if c.get('name') != 'certificate_expiry'), None)
    failing: Dict[str, Any] = other or (failures[0] if failures else {})
    message = failing.get('message') or ssl_result.get('error') or 'ssl check failed'
    if other is None and days is not None and failing.get('name') == 'certificate_expiry':
        return 'critical', message
    return 'error', message


def live_cert_state(ssl_result: dict) -> tuple:
    """Map a check_ssl_health() result to (state, message) for audit tables.

    state is one of 'healthy', 'warning', 'critical', 'expired', 'error'; 'critical',
    'expired' and 'error' are failures, as they are for `reveal ssl://HOST --check` (exit 2).
    check_ssl_health reports pass/warning/failure, so audits need this to tell an expired or
    expiring certificate from an unreachable host. message is empty for healthy and for an
    expiry warning; otherwise it names the check that caused the state.
    """
    days = (ssl_result.get('certificate') or {}).get('days_until_expiry')
    status = ssl_result.get('status')
    if days is not None and days < 0:
        return 'expired', 'expired'
    if status == 'pass':
        return 'healthy', ''
    checks = ssl_result.get('checks', [])
    if status == 'warning':
        return _warning_state(checks)
    return _failure_state(ssl_result, checks, days)
