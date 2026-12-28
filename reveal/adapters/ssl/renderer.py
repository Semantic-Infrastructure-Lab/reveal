"""SSL certificate result rendering for CLI output."""

from datetime import datetime
from typing import Optional

from reveal.rendering import TypeDispatchRenderer


def _origin(result: dict) -> str:
    """The host an element was read from, or the file for ssl://file:// (BACK-2286)."""
    return result.get('host') or result.get('file_path') or '?'


def _readable_key(key: str) -> str:
    """An X.509 name attribute as words: `organizationName` -> `Organization Name`."""
    return ''.join(' ' + c if c.isupper() else c for c in key).strip().title()


def _verification_lines(result: dict) -> list:
    verification = result.get('verification')
    if verification is None:
        reason = 'read from a file' if result.get('file_path') else 'not available'
        return [f"Verification: not performed ({reason})"]
    lines = ["Verification:",
             f"  Verified: {'Yes' if verification.get('verified') else 'No'}",
             f"  Hostname Match: {'Yes' if verification.get('hostname_match') else 'No'}"]
    if verification.get('error'):
        lines.append(f"  Error: {verification['error']}")
    return lines


def _full_certificate_text(result: dict) -> str:
    """Every field of the certificate the /full element returns (BACK-2311)."""
    cert = result.get('certificate') or {}
    port = f":{result['port']}" if result.get('port') else ''
    lines = [f"SSL Certificate (all fields) for {_origin(result)}{port}", '']
    for title, names in (('Subject', cert.get('subject') or {}), ('Issuer', cert.get('issuer') or {})):
        lines.append(f"{title}:")
        lines.extend(f"  {_readable_key(k)}: {v}" for k, v in names.items())
        lines.append('')
    lines += ["Validity:",
              f"  Not Before: {cert.get('not_before')}",
              f"  Not After: {cert.get('not_after')}",
              f"  Days Until Expiry: {cert.get('days_until_expiry')}",
              f"  Expired: {'Yes' if cert.get('is_expired') else 'No'}",
              '',
              "Details:",
              f"  Serial Number: {cert.get('serial_number')}",
              f"  Version: {cert.get('version')}",
              f"  Signature Algorithm: {cert.get('signature_algorithm')}",
              f"  OCSP URL: {cert.get('ocsp_url') or 'none'}",
              '']
    sans = cert.get('san') or []
    lines.append(f"SANs ({len(sans)}):")
    lines.extend(f"  {san}" for san in sans)
    lines.append('')
    lines.extend(_verification_lines(result))
    return '\n'.join(lines) + '\n'


class SSLRenderer(TypeDispatchRenderer):
    """Renderer for SSL adapter results.

    Uses TypeDispatchRenderer for automatic routing to _render_{type}() methods.
    """

    # Type dispatch methods (called automatically based on result['type'])

    @staticmethod
    def _render_ssl_certificate(result: dict) -> None:
        """Render main certificate overview."""
        if result.get('source_type') == 'file':
            SSLRenderer._render_ssl_certificate_file(result)
            return
        host = result['host']
        port = result['port']

        print(f"SSL Certificate: {host}" + (f":{port}" if port != 443 else ""))
        print()

        # Status line
        icon = result['health_icon']
        status = result['health_status']
        days = result['days_until_expiry']
        print(f"Status: {icon} {status} ({days} days until expiry)")
        print()

        # Certificate details
        print("Certificate:")
        print(f"  Common Name: {result['common_name']}")
        print(f"  Issuer: {result['issuer']}")
        print(f"  Valid: {result['valid_from']} to {result['valid_until']}")
        print(f"  SANs: {result['san_count']} domain(s)")
        print()

        # Verification
        v = result['verification']
        print("Verification:")
        verified_icon = '\u2705' if v['verified'] else '\u274c'
        host_icon = '\u2705' if v['hostname_match'] else '\u274c'
        print(f"  Verified: {verified_icon}")
        print(f"  Hostname Match: {host_icon}")
        if v.get('error'):
            print(f"  Error: {v['error']}")
        print()

        # Next steps
        if result.get('next_steps'):
            print("Next Steps:")
            for step in result['next_steps']:
                print(f"  {step}")
            print()

        # Available elements (Phase 5: Element Discovery)
        if result.get('available_elements'):
            print("📍 Available elements:")
            for elem in result['available_elements']:
                name = elem['name']
                desc = elem['description']
                print(f"  /{name:<12} {desc}")
            print()
            # Show example usage hint with first element
            if result['available_elements']:
                example = result['available_elements'][0]['example']
                print(f"💡 Try: {example}")

        # HTTP probe section (--probe-http)
        if result.get('http_probe'):
            print()
            from .probe import render_probe_text
            render_probe_text(result['http_probe'])

    @staticmethod
    def _render_ssl_certificate_file(result: dict) -> None:
        """Render a certificate read from a file: no host, port or live verification."""
        print(f"SSL Certificate: {result.get('file_path') or result.get('source')}")
        print()
        print(f"Status: {result['health_icon']} {result['health_status']} "
              f"({result['days_until_expiry']} days until expiry)")
        print()
        print("Certificate:")
        print(f"  Common Name: {result['common_name']}")
        print(f"  Issuer: {result['issuer']}")
        print(f"  Valid: {result['valid_from']} to {result['valid_until']}")
        print(f"  SANs: {result['san_count']} domain(s)")
        if result.get('chain_certs'):
            print(f"  Chain certificates in file: {result['chain_certs']}")
        print()
        if result.get('next_steps'):
            print("Next Steps:")
            for step in result['next_steps']:
                print(f"  {step}")
            print()

    @staticmethod
    def _render_ssl_san(result: dict) -> None:
        """Render Subject Alternative Names."""
        print(f"SSL SANs for {_origin(result)}")
        print(f"Common Name: {result['common_name']}")
        print(f"Total SANs: {result['san_count']}")
        print()

        # Group by wildcard vs specific
        wildcards = result.get('wildcard_entries', [])
        specifics = [s for s in result['san'] if not s.startswith('*.')]

        if wildcards:
            print("Wildcard Entries:")
            for san in sorted(wildcards):
                print(f"  {san}")
            print()

        if specifics:
            print("Specific Domains:")
            for san in sorted(specifics):
                print(f"  {san}")

    @staticmethod
    def _render_ssl_chain(result: dict) -> None:
        """Render certificate chain."""
        print(f"SSL Chain for {_origin(result)}")
        print(f"Chain Length: {result['chain_length']}")
        print()

        print("Leaf Certificate:")
        leaf = result['leaf']
        print(f"  CN: {leaf['common_name']}")
        print(f"  Issuer: {leaf['issuer']}")
        print()

        if result['chain']:
            print("Intermediate Certificates:")
            for i, cert in enumerate(result['chain'], 1):
                print(f"  [{i}] {cert.get('common_name', 'Unknown')}")
                print(f"      Issuer: {cert.get('issuer_name', 'Unknown')}")

        v = result['verification']
        print()
        if v is None:  # ssl://file:// has no live connection to verify (BACK-2286)
            print("Verified: not checked (certificates read from a file)")
            return
        print(f"Verified: {'Yes' if v.get('verified') else 'No'}")
        if v.get('error'):
            print(f"Error: {v['error']}")

    @staticmethod
    def _render_ssl_issuer(result: dict) -> None:
        """Render issuer details."""
        print(f"SSL Issuer for {_origin(result)}")
        print()

        issuer = result['issuer']
        print("Issuer Details:")
        for key, value in issuer.items():
            print(f"  {_readable_key(key)}: {value}")

    @staticmethod
    def _render_ssl_subject(result: dict) -> None:
        """Render subject details."""
        print(f"SSL Subject for {_origin(result)}")
        print()

        subject = result['subject']
        print("Subject Details:")
        for key, value in subject.items():
            print(f"  {_readable_key(key)}: {value}")

    @staticmethod
    def _render_ssl_full(result: dict) -> str:
        """Render every certificate field; it printed a JSON dump (BACK-2311)."""
        return _full_certificate_text(result)

    @staticmethod
    def _render_ssl_dates(result: dict) -> None:
        """Render validity dates."""
        print(f"SSL Validity for {_origin(result)}")
        print()
        print(f"Not Before: {result['not_before']}")
        print(f"Not After: {result['not_after']}")
        print(f"Days Until Expiry: {result['days_until_expiry']}")
        print(f"Expired: {'Yes' if result['is_expired'] else 'No'}")

    @staticmethod
    def _render_files_skipped(result: dict) -> None:
        """Name the nginx configs that could not be read: the answer leaves them out."""
        for skipped in result.get('files_skipped') or []:
            print(f"\u26a0 Skipped {skipped['file']}: {skipped['error']}")

    @staticmethod
    def _render_ssl_nginx_domains(result: dict) -> None:
        """Render SSL domains extracted from nginx config."""
        print("SSL Domains from Nginx Config")
        print(f"Source: {result['source']}")
        print(f"Files Processed: {result['files_processed']}")
        SSLRenderer._render_files_skipped(result)
        print(f"Domains Found: {result['domain_count']}")
        print()

        if result['domains']:
            print("Domains:")
            for domain in result['domains']:
                print(f"  {domain}")
            print()
            print("To check SSL certificates:")
            print(f"  reveal ssl://nginx://{result['source']} --check")
        else:
            print("No SSL-enabled domains found in config.")

    @staticmethod
    def _parse_expiring_within(expiring_within: Optional[str] = None) -> Optional[int]:
        """Parse expiring_within parameter to integer days (BACK-2929)."""
        from .certificate import parse_expiring_within
        return parse_expiring_within(expiring_within)

    @staticmethod
    def _render_single_host_header(host: str, port: int, status: str,
                                    summary: dict) -> None:
        """Render single host check header.

        Args:
            host: Hostname
            port: Port number
            status: Overall status
            summary: Summary dict with passed/total/warnings/failures
        """
        status_icon = '\u2705' if status == 'pass' else '\u26a0\ufe0f' if status == 'warning' else '\u274c'
        port_str = f":{port}" if port != 443 else ""
        print(f"\nSSL Health Check: {host}{port_str}")
        print(f"Status: {status_icon} {status.upper()}")

        print(f"\nSummary: {summary['passed']}/{summary['total']} passed, "
              f"{summary['warnings']} warnings, {summary['failures']} failures")
        print()

    @staticmethod
    def _render_certificate_info(result: dict) -> None:
        """Render certificate information if available.

        Args:
            result: Check result dict
        """
        if 'certificate' not in result:
            return

        cert = result['certificate']
        print(f"Certificate: {cert.get('common_name', 'Unknown')}")
        print(f"  Expires: {cert.get('not_after', 'Unknown')[:10]} "
              f"({cert.get('days_until_expiry', '?')} days)")
        print()

    @staticmethod
    def _group_checks_by_status(checks: list) -> tuple:
        """Group checks into failures, warnings, passes, and infos.

        Args:
            checks: List of check dicts

        Returns:
            Tuple of (failures, warnings, passes, infos)
        """
        failures = [c for c in checks if c['status'] == 'failure']
        warnings = [c for c in checks if c['status'] == 'warning']
        passes = [c for c in checks if c['status'] == 'pass']
        infos = [c for c in checks if c['status'] == 'info']
        return failures, warnings, passes, infos

    @staticmethod
    def _render_check_failures(failures: list) -> None:
        """Render failed checks section.

        Args:
            failures: List of failed checks
        """
        if not failures:
            return

        print("\u274c Failures:")
        for check in failures:
            print(f"  \u2022 {check['name']}: {check['message']}")
            # BACK-133: show cert store path and wildcard hint for hostname mismatch
            if check.get('cert_store_path'):
                print(f"    cert store: {check['cert_store_path']}")
            if check.get('wildcard_note'):
                print(f"    hint: {check['wildcard_note']}")
        print()

    @staticmethod
    def _render_check_warnings(warnings: list) -> None:
        """Render warning checks section.

        Args:
            warnings: List of warning checks
        """
        if not warnings:
            return

        print("\u26a0\ufe0f  Warnings:")
        for check in warnings:
            print(f"  \u2022 {check['name']}: {check['message']}")
        print()

    @staticmethod
    def _render_check_passes(passes: list, failures: list, warnings: list) -> None:
        """Render passed checks section (only if no failures/warnings).

        Args:
            passes: List of passed checks
            failures: List of failed checks (to check if empty)
            warnings: List of warning checks (to check if empty)
        """
        if not passes or failures or warnings:
            return

        print("\u2705 All Checks Passed:")
        for check in passes:
            print(f"  \u2022 {check['name']}: {check['message']}")
        print()

    @staticmethod
    def _render_check_infos(infos: list) -> None:
        """Render info checks section.

        Args:
            infos: List of info checks
        """
        if not infos:
            return

        print("\u2139\ufe0f  Additional Information:")
        for check in infos:
            print(f"  \u2022 {check['name']}: {check['message']}")
        print()

    @staticmethod
    def _render_check_next_steps(result: dict) -> None:
        """Render next steps section if available.

        Args:
            result: Check result dict
        """
        if not result.get('next_steps'):
            return

        print("\nNext Steps:")
        for step in result['next_steps']:
            print(f"  • {step}")

    @classmethod
    def render_check(cls, result: dict, format: str = 'text',
                     only_failures: bool = False, summary: bool = False,
                     expiring_within: Optional[str] = None) -> None:
        """Render SSL health check results.

        Args:
            result: Check result dictionary from SSLAdapter.check()
            format: Output format ('text' or 'json')
            only_failures: Only show failed/warning results
            summary: Show aggregated summary only
            expiring_within: Filter to certs expiring within N days
        """
        expiring_days = cls._parse_expiring_within(expiring_within)

        # Handle JSON format
        if cls.should_render_json(format):
            filtered = cls._filter_results(result, only_failures, expiring_days)
            cls.render_json(filtered)
            return

        # Route to batch check renderer
        result_type = result.get('type', 'ssl_check')
        if result_type == 'ssl_batch_check':
            cls._render_ssl_batch_check(result, only_failures, summary, expiring_days)
            return

        # Route to cert file validation renderer
        if result_type == 'ssl_cert_file_validation':
            cls._render_ssl_cert_file_validation(result, only_failures)
            return

        # Route to nginx SSL validation renderer
        if result_type == 'ssl_nginx_validation':
            cls._render_ssl_nginx_validation(result)
            return

        # Single host check
        cls._render_single_host_header(result['host'], result['port'],
                                        result['status'], result['summary'])
        cls._render_certificate_info(result)

        # Group and render checks
        checks = result.get('checks', [])
        if only_failures:
            checks = [c for c in checks if c['status'] in ('failure', 'warning')]
            if not checks:
                print("No failures or warnings.\n")
        failures, warnings, passes, infos = cls._group_checks_by_status(checks)

        cls._render_check_failures(failures)
        cls._render_check_warnings(warnings)
        cls._render_check_passes(passes, failures, warnings)
        cls._render_check_infos(infos)
        cls._render_check_next_steps(result)

        print(f"\nExit code: {result['exit_code']}")

    @staticmethod
    def _expires_within_days(r: dict, expiring_days: int) -> bool:
        """Return True if result cert expires within N days (or is an error)."""
        days = r.get('certificate', {}).get('days_until_expiry')
        if days is None:
            return bool(r['status'] == 'failure')  # Include errors
        return bool(days <= expiring_days)

    @staticmethod
    def _filter_results(result: dict, only_failures: bool = False,
                        expiring_days: Optional[int] = None) -> dict:
        """Filter check results based on criteria.

        Args:
            result: Original result dict
            only_failures: Only include failed/warning results
            expiring_days: Only include certs expiring within N days

        Returns:
            Filtered result dict (copy)
        """
        if result.get('type') != 'ssl_batch_check':
            if only_failures and 'checks' in result:
                single = result.copy()
                single['checks'] = [c for c in result['checks']
                                    if c['status'] in ('failure', 'warning')]
                return single
            return result

        filtered = result.copy()
        results = result.get('results', [])

        # Apply filters
        if only_failures:
            results = [r for r in results if r['status'] in ('failure', 'warning')]

        if expiring_days is not None:
            results = [r for r in results
                       if SSLRenderer._expires_within_days(r, expiring_days)]

        filtered['results'] = results
        return filtered

    @staticmethod
    def _filter_batch_results(all_results: list, only_failures: bool,
                               expiring_days: Optional[int] = None) -> list:
        """Apply filters to batch check results.

        Args:
            all_results: List of check results
            only_failures: Only include failed/warning results
            expiring_days: Only include certs expiring within N days

        Returns:
            Filtered list of results
        """
        filtered = all_results

        if expiring_days is not None:
            filtered = [r for r in filtered
                        if SSLRenderer._expires_within_days(r, expiring_days)]

        if only_failures:
            filtered = [r for r in filtered if r['status'] in ('failure', 'warning')]

        return filtered

    @staticmethod
    def _group_results_by_status(all_results: list) -> tuple:
        """Group results into failures, warnings, and passes.

        Args:
            all_results: List of check results

        Returns:
            Tuple of (failures, warnings, passes)
        """
        failures = [r for r in all_results if r['status'] == 'failure']
        warnings = [r for r in all_results if r['status'] == 'warning']
        passes = [r for r in all_results if r['status'] == 'pass']
        return failures, warnings, passes

    @staticmethod
    def _render_batch_summary_mode(result: dict, passes: list, warnings: list,
                                    failures: list, expiring_days: Optional[int] = None) -> None:
        """Render summary mode output (aggregated counts only).

        Args:
            result: Batch check result dict
            passes: List of passed results
            warnings: List of warning results
            failures: List of failed results
            expiring_days: Filter value if applied
        """
        original_summary = result.get('summary', {})
        print(f"\nSSL Audit: {result.get('domains_checked', len(result.get('results', [])))} domains")
        print(f"✅ Healthy (>30d): {original_summary.get('passed', len(passes))}")
        print(f"⚠️  Warning (<30d): {original_summary.get('warnings', len(warnings))}")
        print(f"❌ Failed/Expired: {original_summary.get('failures', len(failures))}")
        if expiring_days:
            print(f"\n(Filtered to ≤{expiring_days} days)")
        print(f"\nExit code: {result.get('exit_code', 0)}")

    @staticmethod
    def _render_batch_header(source: str, status: str, result: dict,
                             expiring_days: Optional[int] = None, only_failures: bool = False) -> None:
        """Render batch check header with status and summary.

        Args:
            source: Source identifier (e.g., 'stdin')
            status: Overall status ('pass', 'warning', 'failure')
            result: Batch check result dict
            expiring_days: Filter value if applied
            only_failures: Whether filtering to failures only
        """
        status_icon = '\u2705' if status == 'pass' else '\u26a0\ufe0f' if status == 'warning' else '\u274c'
        print(f"\nSSL Batch Check: {source}")
        print(f"Status: {status_icon} {status.upper()}")

        summary = result['summary']
        print(f"\nDomains Checked: {result['domains_checked']}")
        print(f"Summary: {summary['passed']} passed, "
              f"{summary['warnings']} warnings, {summary['failures']} failures")

        if expiring_days:
            print(f"Filter: showing certs expiring within {expiring_days} days")
        if only_failures:
            print("Filter: showing failures and warnings only")
        print()

    @staticmethod
    def _classify_error(error: str) -> str:
        """Convert a raw exception message to a clean failure label."""
        e = error.lower()
        if any(x in e for x in ('name or service not known', 'name does not resolve',
                                 'nxdomain', 'getaddrinfo failed', 'nodename nor servname',
                                 'errno -2', 'errno -3')):
            return 'DNS FAILURE (NXDOMAIN)'
        if any(x in e for x in ('connection refused', 'errno 111')):
            return 'CONNECTION REFUSED'
        if any(x in e for x in ('timed out', 'timeout')):
            return 'TIMEOUT'
        if any(x in e for x in ('network is unreachable', 'no route to host')):
            return 'NETWORK UNREACHABLE'
        if any(x in e for x in ('certificate verify failed', 'certificate_verify_failed')):
            return 'CERT VERIFY FAILED'
        return f'ERROR: {error[:60]}'

    @staticmethod
    def _format_expiry_date(not_after: str) -> str:
        """Format an ISO datetime string as 'Mon DD, YYYY'."""
        try:
            dt = datetime.fromisoformat(not_after)
            return dt.strftime('%b %d, %Y')
        except (ValueError, TypeError, AttributeError):
            return ''

    @staticmethod
    def _render_failed_domains(failures: list) -> None:
        """Render failed domains section.

        Args:
            failures: List of failed check results
        """
        if not failures:
            return

        max_host = max(len(r['host']) for r in failures)
        print("\u274c Failed:")
        for r in failures:
            host = r['host']
            cert = r.get('certificate', {})
            days = cert.get('days_until_expiry')
            not_after = cert.get('not_after', '')
            if days is not None and days < 0:
                date_str = SSLRenderer._format_expiry_date(not_after)
                date_part = f'  ({date_str})' if date_str else ''
                label = f'EXPIRED {abs(days)} days ago{date_part}'
            elif 'error' in r:
                label = SSLRenderer._classify_error(r['error'])
            else:
                label = 'FAILED'
            print(f"  {host:<{max_host}}  {label}")
        print()

    @staticmethod
    def _render_warning_domains(warnings: list) -> None:
        """Render warning domains section.

        Args:
            warnings: List of warning check results
        """
        if not warnings:
            return

        max_host = max(len(r['host']) for r in warnings)
        print("\u26a0\ufe0f  Expiring Soon:")
        for r in warnings:
            host = r['host']
            cert = r.get('certificate', {})
            days = cert.get('days_until_expiry', '?')
            not_after = cert.get('not_after', '')
            date_str = SSLRenderer._format_expiry_date(not_after)
            date_part = f'  ({date_str})' if date_str else ''
            print(f"  {host:<{max_host}}  expires in {days} days{date_part}")
        print()

    @staticmethod
    def _render_healthy_domains(passes: list, only_failures: bool) -> None:
        """Render healthy domains section (if not filtering to failures only).

        Args:
            passes: List of passed check results
            only_failures: Whether filtering to failures only
        """
        if not passes or only_failures:
            return

        max_host = max(len(r['host']) for r in passes)
        print("\u2705 Healthy:")
        for r in passes:
            host = r['host']
            cert = r.get('certificate', {})
            days = cert.get('days_until_expiry', '?')
            not_after = cert.get('not_after', '')
            date_str = SSLRenderer._format_expiry_date(not_after)
            date_part = f'  ({date_str})' if date_str else ''
            print(f"  {host:<{max_host}}  {days} days{date_part}")
        print()

    @staticmethod
    def _render_next_steps(result: dict) -> None:
        """Render next steps section if available.

        Args:
            result: Batch check result dict
        """
        if not result.get('next_steps'):
            return

        print("Next Steps:")
        for step in result['next_steps']:
            print(f"  • {step}")
        print()

    @staticmethod
    def _render_ssl_batch_check(result: dict, only_failures: bool = False,
                                 summary_only: bool = False,
                                 expiring_days: Optional[int] = None) -> None:
        """Render batch SSL check results.

        Args:
            result: Batch check result dict
            only_failures: Only show failed/warning results
            summary_only: Show aggregated summary without details
            expiring_days: Filter to certs expiring within N days
        """
        if 'error' in result:
            print(f"\nSSL Batch Check: {result['source']}\nError: {result['error']}")
            print(f"Exit code: {result['exit_code']}")
            return
        status = result['status']
        source = result.get('source', 'stdin')
        all_results = result.get('results', [])

        # Apply filters
        all_results = SSLRenderer._filter_batch_results(all_results, only_failures, expiring_days)

        # Group by status
        failures, warnings, passes = SSLRenderer._group_results_by_status(all_results)

        # Summary mode - aggregated counts only
        if summary_only:
            SSLRenderer._render_batch_summary_mode(result, passes, warnings, failures, expiring_days)
            return

        # Full output
        SSLRenderer._render_batch_header(source, status, result, expiring_days, only_failures)
        SSLRenderer._render_files_skipped(result)
        SSLRenderer._render_failed_domains(failures)
        SSLRenderer._render_warning_domains(warnings)
        SSLRenderer._render_healthy_domains(passes, only_failures)
        SSLRenderer._render_next_steps(result)

        print(f"Exit code: {result['exit_code']}")

    @staticmethod
    def _render_nginx_validation_failures(failures: list) -> None:
        """Render nginx validation failures."""
        print("\u274c Failed Validations:")
        for r in failures:
            print(f"\n  Domain: {r['domain']}")
            for issue in r['issues']:
                severity_icon = '\u274c' if issue['severity'] == 'critical' else '\u26a0\ufe0f'
                print(f"    {severity_icon} {issue['type']}: {issue['message']}")
        print()

    @staticmethod
    def _render_nginx_validation_passes(passes: list) -> None:
        """Render nginx validation passes."""
        print("\u2705 All Validations Passed:")
        for r in passes:
            print(f"  • {r['domain']}")
        print()

    @staticmethod
    def _render_ssl_nginx_validation(result: dict) -> None:
        """Render nginx SSL validation results."""
        if 'error' in result:
            print(f"\nError: {result['error']}")
            return

        source = result.get('source', 'unknown')
        status = result['status']
        status_icon = '\u2705' if status == 'pass' else '\u274c'

        print(f"\nSSL/Nginx Configuration Validation: {source}")
        print(f"Status: {status_icon} {status.upper()}")

        summary = result['summary']
        print(f"\nDomains Validated: {result['domains_validated']}")
        print(f"Summary: {summary['passed']} passed, {summary['failed']} failed")
        print()

        # Show failures or passes
        failures = [r for r in result['results'] if r['status'] == 'failure']
        if failures:
            SSLRenderer._render_nginx_validation_failures(failures)
        else:
            passes = [r for r in result['results'] if r['status'] == 'pass']
            SSLRenderer._render_nginx_validation_passes(passes)

        # Show next steps
        if result.get('next_steps'):
            print("Remediation Steps:")
            for step in result['next_steps']:
                print(f"  • {step}")
            print()

        print(f"Exit code: {result['exit_code']}")

    @staticmethod
    def _render_cert_file_failures(failures: list) -> None:
        if not failures:
            return
        print('\u274c Failed:')
        for r in failures:
            domains_str = ', '.join(r.get('domains', [])) or '(no server_name)'
            print(f"  {r['cert_path']}")
            print(f"    Domains: {domains_str}")
            if 'error' in r:
                print(f"    Error: {r['error']}")
            elif 'issue' in r:
                print(f"    Issue: {r['issue']}")
        print()

    @staticmethod
    def _render_cert_file_warnings(warnings: list) -> None:
        if not warnings:
            return
        print('\u26a0\ufe0f  Expiring soon:')
        for r in warnings:
            domains_str = ', '.join(r.get('domains', [])) or '(no server_name)'
            print(f"  {r['cert_path']}")
            print(f"    Domains: {domains_str}")
            print(f"    Expires: {r.get('not_after', '?')} ({r.get('days_until_expiry', '?')} days)")
            print(f"    Issue: {r.get('issue', '')}")
        print()

    @staticmethod
    def _render_cert_file_passes(passes: list, only_failures: bool) -> None:
        if not passes or only_failures:
            return
        print('\u2705 Healthy:')
        for r in passes:
            domains_str = ', '.join(r.get('domains', [])) or '(no server_name)'
            cn = r.get('common_name', '?')
            days = r.get('days_until_expiry', '?')
            print(f"  {r['cert_path']}")
            print(f"    CN: {cn}  |  Expires: {r.get('not_after', '?')} ({days} days)  |  Domains: {domains_str}")
        print()

    @staticmethod
    def _render_ssl_cert_file_validation(result: dict, only_failures: bool = False) -> None:
        """Render local SSL cert file validation results from nginx config."""
        if 'error' in result and 'results' not in result:
            print(f"\nError: {result['error']}")
            return

        source = result.get('source', 'unknown')
        status = result.get('status', 'unknown')
        status_icon = '\u2705' if status == 'pass' else ('\u26a0\ufe0f' if status == 'warning' else '\u274c')
        print(f"\nSSL Certificate File Validation: {source}")
        print(f"Status: {status_icon} {status.upper()}")

        summary = result.get('summary', {})
        total = summary.get('total', result.get('certs_checked', 0))
        passed = summary.get('passed', 0)
        warnings = summary.get('warnings', 0)
        failures = summary.get('failures', 0)
        print(f"Certs checked: {total}  ({passed} passed, {warnings} warnings, {failures} failed)")
        SSLRenderer._render_files_skipped(result)
        print()

        all_results = result.get('results', [])
        if only_failures:
            all_results = [r for r in all_results if r['status'] in ('failure', 'warning')]

        SSLRenderer._render_cert_file_failures([r for r in all_results if r['status'] == 'failure'])
        SSLRenderer._render_cert_file_warnings([r for r in all_results if r['status'] == 'warning'])
        SSLRenderer._render_cert_file_passes([r for r in all_results if r['status'] == 'pass'], only_failures)
        print(f"Exit code: {result['exit_code']}")
