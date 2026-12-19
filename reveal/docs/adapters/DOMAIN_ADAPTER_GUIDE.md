---
title: Domain Adapter Guide (domain://)
category: guide
---
# Domain Adapter Guide (domain://)

> **Moving to reveal-ops.** The hosting-operations schemes (`ssl://`, `domain://`, `mysql://`, `cpanel://`, `autossl://`, `letsencrypt://` and the `nginx://` probes) move to a separate `reveal-ops` package after 1.0. Until then they ship with reveal, outside the 1.0 freeze: their options and exit codes may still change. `reveal health` stays in core.

**Last Updated**: 2026-02-14
**Version**: 1.0
**Adapter Version**: reveal 0.1.0+

---

## Table of Contents

1. [Overview](#overview)
2. [Quick Start](#quick-start)
3. [Core Features](#core-features)
4. [Elements Reference](#elements-reference)
5. [CLI Flags](#cli-flags)
6. [Progressive Disclosure Pattern](#progressive-disclosure-pattern)
7. [Health Check System](#health-check-system)
8. [DNS Validation](#dns-validation)
9. [Cross-Adapter Integration](#cross-adapter-integration)
10. [Detailed Workflows](#detailed-workflows)
11. [Performance Considerations](#performance-considerations)
12. [Limitations](#limitations)
13. [Error Messages](#error-messages)
14. [Tips & Best Practices](#tips--best-practices)
15. [Integration Examples](#integration-examples)
16. [Related Documentation](#related-documentation)
17. [FAQ](#faq)

---

## Overview

The **domain://** adapter provides comprehensive domain infrastructure inspection, including DNS records, SSL certificates, domain health validation, and registrar information. It's designed for DevOps, SRE teams, and anyone managing domain infrastructure.

**Primary Use Cases**:
- Domain health monitoring and validation
- DNS troubleshooting and propagation verification
- Domain migration validation
- Infrastructure auditing
- SSL certificate monitoring (integrated with ssl:// adapter)
- DNS record inspection and analysis

**Key Capabilities**:
- DNS record inspection (A, AAAA, MX, TXT, NS, CNAME, SOA)
- DNS propagation validation across nameservers
- SSL certificate status checking (delegates to ssl:// adapter)
- Domain health checks with actionable remediation
- Registrar and nameserver information
- Progressive disclosure (overview → elements → health checks)
- Cross-adapter integration (seamless ssl:// delegation)

**Design Philosophy**:
- **Token-efficient**: Progressive disclosure prevents overwhelming AI agents
- **Actionable**: Every check includes next steps and remediation guidance
- **Cross-functional**: Integrates DNS + SSL for complete domain health
- **Zero config**: Works without configuration files
- **Composable**: Integrates with jq, monitoring tools, CI/CD pipelines

---

## Quick Start

### 1. Domain Overview

Get high-level domain status (DNS summary, SSL health, nameservers):

```bash
reveal domain://example.com
```

**Returns**: Domain overview with DNS summary, SSL status, nameservers, next steps

### 2. DNS Records

Get all DNS records (A, AAAA, MX, TXT, NS, CNAME, SOA):

```bash
reveal domain://example.com/dns
```

**Returns**: Complete DNS record set for the domain

### 3. SSL Certificate Status

Check SSL certificate health:

```bash
reveal domain://example.com/ssl
```

**Returns**: SSL certificate status (delegates to ssl:// adapter)

### 4. Domain Health Check

Run comprehensive health validation:

```bash
reveal domain://example.com --check
```

**Returns**: DNS resolution check, nameserver response, propagation validation, SSL certificate expiry

### 5. Registrar Information

Get nameserver and registrar info:

```bash
reveal domain://example.com/registrar
```

**Returns**: Nameservers and registrar details (registrar name, creation/expiry dates)

### 6. Advanced Health Check

`--advanced` is accepted with `--check` but does not change `domain://` results today:

```bash
reveal domain://example.com --check --advanced
```

**Returns**: The same 9 checks and values as plain `--check`. For certificate chain and trust detail run `reveal ssl://example.com --check --advanced`.

### 7. Show Only Problems

Filter to show only warnings and failures:

```bash
reveal domain://example.com --check --only-failures
```

**Returns**: Only checks with issues (warnings/failures)

### 8. Batch Domain Checks

Check multiple domains in parallel:

```bash
echo -e "domain://example.com\ndomain://google.com" | reveal health --stdin
```

**Returns**: Aggregated health check results for all domains

---

## Core Features

### 1. Progressive Disclosure

Start with overview, drill down as needed:

```bash
# Step 1: Overview (token-efficient)
reveal domain://example.com

# Step 2: Deep dive into DNS
reveal domain://example.com/dns

# Step 3: Validate health
reveal domain://example.com --check

# Step 4: Check SSL details
reveal ssl://example.com --check
```

**Why**: Prevents token waste, provides exactly the detail level needed

### 2. DNS Record Inspection

Complete DNS record support:

| Record Type | Description | Use Case |
|-------------|-------------|----------|
| **A** | IPv4 address | Website hosting, API endpoints |
| **AAAA** | IPv6 address | Modern network infrastructure |
| **MX** | Mail exchange | Email routing, spam analysis |
| **TXT** | Text records | SPF, DKIM, domain verification |
| **NS** | Nameservers | DNS delegation, propagation checks |
| **CNAME** | Canonical name | Alias resolution, CDN validation |
| **SOA** | Start of authority | Zone configuration, serial numbers |

**Example**: Extract specific record types with jq:

```bash
reveal domain://example.com/dns --format json | jq '.records.mx'
```

### 3. DNS Propagation Validation

Verify DNS changes have propagated across all nameservers:

```bash
reveal domain://example.com --check
```

**How it works**:
1. Query all authoritative nameservers for the domain
2. Validate consistent responses across nameservers
3. Check for resolution issues
4. Detect propagation delays

**Exit codes**:
- `0` = All checks passed
- `1` = Warnings (e.g., slow propagation)
- `2` = Failures (e.g., resolution errors, SSL expired)

### 4. Health Check System

Comprehensive domain health validation:

**Checks performed**:
- **DNS resolution**: Can the domain be resolved?
- **Nameserver response**: Are nameservers responding?
- **DNS propagation**: Are records consistent across nameservers?
- **SSL certificate**: Is certificate valid and not expiring soon?
- **HTTP response**, **HTTP redirect**: Do HTTP/HTTPS answer, and does port 80 redirect to HTTPS?
- **MX, SPF, DMARC**: Email deliverability records

**Check statuses**:
- **pass**: Check succeeded, no issues
- **warning**: Non-critical issue (e.g., SSL expires in 20 days)
- **failure**: Critical issue (e.g., domain doesn't resolve, SSL expired)

**Example output structure**:
```json
{
  "type": "domain_health_check",
  "domain": "example.com",
  "status": "warning",
  "checks": [
    {
      "name": "dns_resolution",
      "status": "pass",
      "value": "4 IPs",
      "threshold": "Resolves",
      "message": "Domain resolves to 4 IP(s): 192.0.2.10, 192.0.2.11, 2001:db8::1",
      "severity": "high",
      "details": {"ips": ["192.0.2.10", "192.0.2.11", "192.0.2.12", "2001:db8::1"]}
    },
    {
      "name": "ssl_certificate",
      "status": "warning",
      "value": "28 days",
      "threshold": "30+ days",
      "message": "SSL certificate expires in 28 days"
    }
  ],
  "summary": {
    "total": 9,
    "passed": 8,
    "warnings": 1,
    "failures": 0
  },
  "next_steps": [
    "View DNS records: reveal domain://example.com/dns",
    "View SSL certificate: reveal ssl://example.com"
  ],
  "exit_code": 1
}
```

### 5. Cross-Adapter Integration

Seamless integration with ssl:// adapter:

```bash
# Domain overview includes SSL summary
reveal domain://example.com

# SSL element delegates to ssl:// adapter
reveal domain://example.com/ssl

# For deep SSL inspection, use ssl:// directly
reveal ssl://example.com --check --advanced
```

**Why delegation matters**:
- domain:// provides SSL overview in context
- ssl:// provides deep certificate inspection
- Avoid feature duplication
- Clear adapter responsibilities

### 6. Actionable Next Steps

Every response includes contextual next steps:

**Example**: After domain overview:
```
Next Steps:
  • DNS details: reveal domain://example.com/dns
  • WHOIS details: reveal domain://example.com/whois
  • SSL details: reveal ssl://example.com
  • Email DNS: reveal domain://example.com/mail
  • HTTP redirect chain: reveal domain://example.com/http
  • Health check: reveal domain://example.com --check
```

**Example**: After a health check (JSON `next_steps`), steps depend on what failed or warned:
- `dns_resolution` failure: `Check DNS configuration with registrar`, `View DNS records: reveal domain://HOST/dns`
- `dns_propagation` warning: `DNS propagation in progress - wait and check again` (or, when lookups failed, `Investigate failed nameserver lookups and retry the DNS consistency check`)
- `ssl_certificate` warning or failure: `Inspect SSL certificate: reveal ssl://HOST --check --advanced`
- `http_response` failure: `Check nginx config: reveal nginx://HOST` and `Verify nginx upstream is reachable: reveal nginx://HOST/upstream`
- Nothing to suggest (or only `http_redirect`/mail warnings): `View DNS records: reveal domain://HOST/dns`, `View SSL certificate: reveal ssl://HOST`

---

## Elements Reference

The domain:// adapter supports seven elements for progressive disclosure (`/dns`, `/whois`, `/ssl`, `/registrar`, `/mail`, `/http`, `/ns-audit`); the first four are documented below:

### 1. dns

**Description**: All DNS records (A, AAAA, MX, TXT, NS, CNAME, SOA)

**Syntax**:
```bash
reveal 'domain://<domain>/dns'
```

**Example**:
```bash
reveal domain://google.com/dns
```

**Output**:
```json
{
  "type": "domain_dns_records",
  "domain": "google.com",
  "records": {
    "A": ["142.250.185.46"],
    "AAAA": ["2607:f8b0:4004:c07::71"],
    "MX": ["smtp.google.com"],
    "TXT": ["v=spf1 include:_spf.google.com ~all"],
    "NS": ["ns1.google.com", "ns2.google.com"],
    "CNAME": [],
    "SOA": ["ns1.google.com"]
  },
  "next_steps": [
    "Check DNS propagation: reveal domain://google.com --check",
    "View SSL certificate: reveal ssl://google.com"
  ]
}
```

**Use when**: Need complete DNS record set for analysis, migration, or troubleshooting

---

### 2. whois

**Description**: WHOIS registration data (registrar, expiry, nameservers). Requires `pip install "reveal-cli[whois]"`; without it `/whois` exits 1 with an install hint, and `/registrar` returns the nameservers plus a `note`.

**Syntax**:
```bash
reveal 'domain://<domain>/whois'
```

**Example**:
```bash
reveal domain://example.com/whois
```

**Status**: ✅ Implemented

**Output**:
```json
{
  "type": "domain_whois",
  "domain": "example.com",
  "registrar": "RESERVED-Internet Assigned Numbers Authority",
  "creation_date": "1995-08-14",
  "expiration_date": "2026-08-13",
  "name_servers": ["elliott.ns.cloudflare.com", "hera.ns.cloudflare.com"],
  "status": ["clientDeleteProhibited"],
  "dnssec": "unsigned"
}
```

**Capabilities**:
- Registrar information
- Registration and expiry dates
- Nameserver delegation
- Domain status codes

---

### 3. ssl

**Description**: SSL certificate status (delegates to ssl:// adapter)

**Syntax**:
```bash
reveal 'domain://<domain>/ssl'
```

**Example**:
```bash
reveal domain://example.com/ssl
```

**Output**:
```json
{
  "type": "domain_ssl_status",
  "domain": "example.com",
  "ssl_check": {
    "type": "ssl_check",
    "host": "example.com",
    "port": 443,
    "status": "pass",
    "certificate": {
      "subject": {"commonName": "example.com"},
      "issuer": {"countryName": "US", "organizationName": "Example CA", "commonName": "Example TLS CA 1"},
      "not_before": "2026-09-01T00:00:00",
      "not_after": "2026-12-01T23:59:59",
      "days_until_expiry": 45,
      "is_expired": false,
      "common_name": "example.com",
      "issuer_name": "Example CA"
    },
    "checks": [],
    "summary": {"total": 3, "passed": 3, "warnings": 0, "failures": 0},
    "exit_code": 0
  },
  "next_steps": [
    "Full SSL details: reveal ssl://example.com",
    "Advanced SSL checks: reveal ssl://example.com --check --advanced"
  ]
}
```

`ssl_check` is the whole `ssl://` check result. `subject` and `issuer` are objects (certificate name fields); `common_name` and `issuer_name` hold the plain strings. `checks` lists the individual certificate checks (elided here).

**Use when**: Need SSL status in domain context (for deep SSL inspection, use `ssl://` directly)

**Delegation pattern**:
- `domain://example.com` → SSL summary in overview
- `domain://example.com/ssl` → SSL status check
- `ssl://example.com` → Full certificate details
- `ssl://example.com --check` → Deep SSL validation

---

### 4. registrar

**Description**: Registrar and nameserver information

**Syntax**:
```bash
reveal 'domain://<domain>/registrar'
```

**Example**:
```bash
reveal domain://example.com/registrar
```

**Output**:
```json
{
  "type": "domain_registrar",
  "domain": "example.com",
  "nameservers": [
    "a.iana-servers.net",
    "b.iana-servers.net"
  ],
  "creation_date": "1995-08-14",
  "expiration_date": "2026-08-13",
  "next_steps": [
    "View DNS records: reveal domain://example.com/dns"
  ]
}
```

**Use when**: Need nameserver information for DNS troubleshooting or migration

---

## CLI Flags

### --check

**Description**: Run domain health checks (DNS resolution, propagation, SSL certificate)

**Syntax**:
```bash
reveal 'domain://<domain>' --check
```

**Example**:
```bash
reveal domain://example.com --check
```

**Checks performed**:
1. **DNS resolution**: Can the domain be resolved to IP addresses?
2. **Nameserver response**: Are authoritative nameservers responding?
3. **DNS propagation**: Are DNS records consistent across all nameservers?
4. **SSL certificate**: Is the certificate valid and not expiring soon?
5. **HTTP response** (`http_response`): Do HTTP and HTTPS answer with 2xx/3xx?
6. **HTTP redirect** (`http_redirect`): Does port 80 redirect to HTTPS?
7. **MX records** (`mx_records`), 8. **SPF record** (`spf_record`), 9. **DMARC record** (`dmarc_record`): Can the domain receive and protect email? (the `/mail` element)

**Exit codes**:
- `0` = All checks passed (status: pass)
- `1` = Some checks have warnings (status: warning)
- `2` = Some checks failed (status: failure)

**Use in automation**:
```bash
# CI/CD validation
reveal domain://staging.example.com --check --format json > /dev/null
EXIT_CODE=$?
if [ $EXIT_CODE -eq 0 ]; then
  echo "Domain health: OK"
elif [ $EXIT_CODE -eq 1 ]; then
  echo "Domain health: WARNING (exit 1; test -eq 2 to fail only on failures)"
else
  echo "Domain health: FAILED (exit code: $EXIT_CODE)"
  exit 1
fi
```

---

### --advanced

**Description**: Run advanced checks (use with --check for deeper validation)

**Syntax**:
```bash
reveal 'domain://<domain>' --check --advanced
```

**Example**:
```bash
reveal domain://example.com --check --advanced
```

The same checks run with or without `--advanced`; for certificate chain and trust detail use `reveal ssl://HOST --check --advanced`.

---

### --only-failures

**Description**: Hide healthy results, show only warnings and failures

**Syntax**:
```bash
reveal 'domain://<domain>' --check --only-failures
```

**Example**:
```bash
reveal domain://example.com --check --only-failures
```

Only `checks` is filtered. `summary`, `status` and the exit code still describe all 9 checks, so `summary.total` stays 9 while `checks` lists only the warnings and failures.

**Use cases**:
- Production monitoring (focus on problems)
- Log analysis (reduce noise)
- Alerting systems (only show issues)

**Example output** (when all checks pass):
```json
{
  "type": "domain_health_check",
  "domain": "example.com",
  "status": "pass",
  "checks": [],
  "summary": {"total": 9, "passed": 9, "warnings": 0, "failures": 0},
  "next_steps": ["View DNS records: reveal domain://example.com/dns", "View SSL certificate: reveal ssl://example.com"]
}
```

**Example output** (when SSL expiring):
```json
{
  "type": "domain_health_check",
  "domain": "example.com",
  "status": "warning",
  "checks": [
    {
      "name": "ssl_certificate",
      "status": "warning",
      "value": "15 days",
      "threshold": "30+ days",
      "message": "SSL certificate expires in 15 days"
    }
  ],
  "summary": {"total": 9, "passed": 8, "warnings": 1, "failures": 0},
  "next_steps": ["Inspect SSL certificate: reveal ssl://example.com --check --advanced"]
}
```

---

### A list of domains: `reveal health --stdin`

**Description**: Health-check a list of URIs piped on stdin, one per line: one report and one exit code
for the list (`reveal --stdin --batch --check` was removed; it exits 2 naming this).

**Syntax**:
```bash
<domains> | reveal health --stdin [--only-failures] [--summary] [--format json]
```

**Example**:
```bash
printf 'domain://example.com\ndomain://no-such-host.invalid\n' | reveal health --stdin
```

**Output**:
```

  ⚠️   domain://example.com
       domain: warnings found
  ❌  domain://no-such-host.invalid
       domain: checks failed (8 failing)

Health: FAIL — see failed checks above

```

**Output structure** (`--format json`, entries abbreviated):
```json
{
  "type": "health",
  "results": [
    {"target": "domain://example.com", "verdict": "finding", "severity": "warning", "exit_code": 1,
     "summary": "domain: warnings found", "outcome": "ok"},
    {"target": "domain://no-such-host.invalid", "verdict": "finding", "severity": "failure", "exit_code": 1,
     "summary": "domain: checks failed (8 failing)", "outcome": "ok"}
  ],
  "summary": {"healthy": 0, "finding": 2, "not_applicable": 0, "unavailable": 0, "incomplete": 0, "failed": 0},
  "overall_exit": 1
}
```

The run exits with `reveal health`'s codes: 0 when every target is healthy, 1 for a finding (a domain
whose DNS says it does not exist is one: DNS resolution is one of the domain check's rows), 3 when a
target could not be checked. `--only-failures` lists only the targets that are not healthy and
`--summary` none; `summary` still counts every target.

**Use cases**:
- Monitor multiple domains in parallel
- Infrastructure audits
- Compliance validation
- Migration verification

---

## Progressive Disclosure Pattern

The domain:// adapter uses **progressive disclosure** to provide exactly the level of detail needed, preventing token waste in AI-assisted workflows.

### Level 1: Overview (Token-Efficient)

**Command**:
```bash
reveal domain://example.com
```

**Token cost**: ~200-400 tokens

**Returns**:
- Domain name
- DNS summary (nameservers, A records, MX status)
- SSL summary (certificate status, expiry)
- Next steps

**Use when**: Initial domain assessment, quick status check

---

### Level 2: Element Details (Moderate Detail)

**Command**:
```bash
reveal domain://example.com/dns
reveal domain://example.com/ssl
reveal domain://example.com/registrar
```

**Token cost**: ~400-800 tokens per element

**Returns**: Complete data for requested element (all DNS records, SSL certificate details, registrar info)

**Use when**: Need specific domain aspect details

---

### Level 3: Health Checks (Comprehensive Validation)

**Command**:
```bash
reveal domain://example.com --check
reveal domain://example.com --check --advanced
```

**Token cost**: ~600-1200 tokens

**Returns**:
- All health check results
- Check statuses (pass/warning/failure)
- Summary metrics
- Actionable next steps
- Exit code for automation

**Use when**: Domain validation, migration verification, production readiness

---

### Level 4: Deep Inspection (Cross-Adapter)

**Command**:
```bash
reveal ssl://example.com --check --advanced
reveal ssl://example.com/chain
```

**Token cost**: ~800-2000 tokens

**Returns**: Deep SSL certificate inspection (use ssl:// adapter directly)

**Use when**: SSL troubleshooting, security audits, certificate chain issues

---

### Pattern Summary

```
Overview (200 tokens)
   ↓
Element details (400 tokens)
   ↓
Health checks (600 tokens)
   ↓
Deep inspection (1000+ tokens)
```

**Rule**: Start shallow, drill down only when needed

---

## Health Check System

### Overview

Health checks validate domain infrastructure across DNS, propagation, and SSL:

```bash
reveal domain://example.com --check
```

**Exit codes**:
- `0` = Pass (all checks healthy)
- `1` = Warning (non-critical issues)
- `2` = Failure (critical issues)

---

### Check Types

**Note**: `--check` runs 9 checks: the four documented below plus `http_response` (HTTP/HTTPS reachable), `http_redirect` (port 80 → HTTPS), and `mx_records`, `spf_record`, `dmarc_record` (the `/mail` element). The NS authority cross-check is the separate `/ns-audit` element and is not part of `--check`. See the `/mail`, `/http` and `/ns-audit` elements listed in `reveal 'domain://<domain>'` output.

#### 1. DNS Resolution Check

**What it validates**: Domain resolves to IP addresses

**Pass criteria**: Domain resolves to at least one A or AAAA record

**Failure scenarios**:
- Domain doesn't resolve (`Domain does not resolve: [Errno -2] Name or service not known`)
- DNS timeout
- No A/AAAA records found

**Example result**:
```json
{
  "name": "dns_resolution",
  "status": "pass",
  "value": "4 IPs",
  "threshold": "Resolves",
  "message": "Domain resolves to 4 IP(s): 192.0.2.10, 192.0.2.11, 2001:db8::1",
  "severity": "high",
  "details": {"ips": ["192.0.2.10", "192.0.2.11", "192.0.2.12", "2001:db8::1"]}
}
```

---

#### 2. Nameserver Response Check

**What it validates**: Authoritative nameservers are responding

**Pass criteria**: The domain has NS records and the first listed nameserver answers an A query. Only that one nameserver is queried; use the propagation check for the others. A subdomain is skipped (pass, `Skipped (subdomain)`).

**Failure scenarios**:
- No NS records found (`No nameservers found for domain`)
- The first nameserver does not answer, or the lookup errors (`Nameserver query failed: <error>`)

**Example result**:
```json
{
  "name": "nameserver_response",
  "status": "pass",
  "value": "2 nameservers",
  "threshold": "Responsive",
  "message": "Nameservers respond (2 found)",
  "severity": "medium"
}
```

---

#### 3. DNS Propagation Check

**What it validates**: DNS records are consistent across all nameservers

**Pass criteria**: Every queried nameserver responds successfully and returns the same A records

**Warning scenarios**:
- Inconsistent records across nameservers (propagation in progress)
- One or more nameserver lookups fail, including when none respond. This is incomplete observation, not evidence of propagation in progress.
- DNS support is unavailable because dnspython is not installed (check skipped)

**Failure scenarios**:
- No authoritative nameservers found
- The initial authoritative-nameserver lookup fails

**Example result**:
```json
{
  "name": "dns_propagation",
  "status": "warning",
  "value": "Partial",
  "threshold": "Consistent",
  "message": "Incomplete DNS observation: 1 of 2 nameservers responded; 1 lookup(s) failed; consistency could not be established",
  "severity": "medium",
  "details": {
    "nameservers_checked": 2,
    "nameservers_responded": 1,
    "nameservers_failed": 1,
    "responses": {
      "ns1.example.com": ["192.0.2.1"],
      "ns2.example.com": "Error: network unreachable"
    }
  }
}
```

`nameservers_checked` counts attempted nameservers. The responded and failed counts distinguish successful observations from lookup failures; `responses` retains each answer or error. Investigate failed lookups before retrying the consistency check. Subdomains retain the explicit `Skipped (subdomain)` pass because this check applies to the apex.

**Performance note**: Propagation check queries all authoritative nameservers (slower than basic checks)

---

#### 4. SSL Certificate Check

**What it validates**: SSL certificate is valid and not expiring soon

**Pass criteria**: Certificate valid for 30+ days

**Warning criteria**: Certificate expires in 7-30 days

**Failure scenarios**:
- Certificate already expired
- Certificate expires in <7 days
- No valid certificate found
- Certificate validation failed

**Example result**:
```json
{
  "name": "ssl_certificate",
  "status": "warning",
  "value": "15 days",
  "threshold": "30+ days",
  "message": "SSL certificate expires in 15 days",
  "severity": "high"
}
```

---

### Check Status Interpretation

| Status | Meaning | Action Required | Exit Code |
|--------|---------|-----------------|-----------|
| **pass** | Check succeeded, no issues | None | 0 |
| **warning** | Non-critical issue detected | Monitor, plan remediation | 1 |
| **failure** | Critical issue, immediate action needed | Fix immediately | 2 |

---

### Check Summary

Health check results include summary metrics:

```json
{
  "summary": {
    "total": 9,
    "passed": 8,
    "warnings": 1,
    "failures": 0
  }
}
```

**Overall status calculation**:
- If any check failed → overall status: **failure**
- Else if any check has warning → overall status: **warning**
- Else → overall status: **pass**

---

### Actionable Next Steps

Every health check includes contextual next steps based on results:

**Example** (SSL expiring soon):
```
Inspect SSL certificate: reveal ssl://example.com --check --advanced
```

**Example** (DNS propagation issue):
```
DNS propagation in progress - wait and check again
```

The full rules are listed under "Actionable Next Steps" in the feature overview above.

---

## DNS Validation

### DNS Record Types

Complete DNS record support via dnspython:

| Record Type | Description | Validation |
|-------------|-------------|------------|
| **A** | IPv4 address | Validates resolution to IPv4 |
| **AAAA** | IPv6 address | Validates IPv6 support |
| **MX** | Mail exchange | Checks email server configuration |
| **TXT** | Text records | Validates SPF, DKIM, domain verification |
| **NS** | Nameservers | Identifies authoritative nameservers |
| **CNAME** | Canonical name | Checks alias configuration |
| **SOA** | Start of authority | Validates zone configuration |

---

### DNS Propagation Validation

**How propagation checking works**:

1. Query NS records to find all authoritative nameservers
2. Query each nameserver for domain's A records
3. Compare responses across all nameservers
4. Detect inconsistencies (propagation in progress)
5. Report propagation status

**Example scenario**: Domain migration

```bash
# Before migration: Old IP
reveal domain://example.com --check
# Status: pass, IP: 1.2.3.4

# During migration: Some nameservers updated
reveal domain://example.com --check
# Status: warning, message: "Inconsistent records across 2 nameservers (propagation in progress)"

# After migration: All nameservers updated
reveal domain://example.com --check
# Status: pass, IP: 5.6.7.8
```

---

### DNS Troubleshooting

**Common DNS issues and solutions**:

#### Issue: Domain doesn't resolve

```bash
reveal domain://example.com --check
# Status: failure, message: "Domain does not resolve: [Errno -2] Name or service not known"
```

**Diagnosis**:
```bash
reveal domain://example.com/dns
# Check if A/AAAA records exist

reveal domain://example.com/registrar
# Check nameserver configuration
```

**Solutions**:
- Verify domain registration is active
- Check nameserver configuration at registrar
- Verify DNS records are configured correctly

---

#### Issue: Nameservers not responding

```bash
reveal domain://example.com --check
# Status: failure, message: "Nameserver query failed: <error>"
```

**Diagnosis**:
```bash
reveal domain://example.com/registrar
# Check which nameservers are configured

dig @ns1.example.com example.com
# Test each nameserver directly
```

**Solutions**:
- Verify nameserver hostnames are correct
- Check nameserver availability
- Contact DNS provider

---

#### Issue: DNS propagation delays

```bash
reveal domain://example.com --check
# Status: warning, message: "Inconsistent records across 3 nameservers (propagation in progress)"
```

**Diagnosis**:
```bash
reveal domain://example.com/dns
# Check current records

# Query each nameserver directly
dig @ns1.example.com example.com
dig @ns2.example.com example.com
dig @ns3.example.com example.com
```

**Solutions**:
- Wait for propagation to complete (typically 5-15 minutes)
- Verify all nameservers are accessible
- Re-check after waiting: `reveal domain://example.com --check`

---

## Cross-Adapter Integration

### SSL Delegation Pattern

The domain:// adapter integrates seamlessly with ssl:// for certificate inspection:

**Integration levels**:

1. **Overview** (domain:// includes SSL summary):
```bash
reveal domain://example.com
# Returns: domain overview + SSL status summary
```

2. **SSL Element** (domain:// delegates to ssl://):
```bash
reveal domain://example.com/ssl
# Returns: SSL check result with next steps to use ssl://
```

3. **Deep SSL** (use ssl:// directly):
```bash
reveal ssl://example.com
reveal ssl://example.com --check
reveal ssl://example.com --check --advanced
```

---

### When to Use Which Adapter

| Need | Use | Example |
|------|-----|---------|
| Domain overview | `domain://` | `reveal domain://example.com` |
| DNS records | `domain://domain/dns` | `reveal domain://example.com/dns` |
| Domain health | `domain:// --check` | `reveal domain://example.com --check` |
| SSL status in context | `domain://domain/ssl` | `reveal domain://example.com/ssl` |
| Deep SSL inspection | `ssl://` | `reveal ssl://example.com` |
| SSL health checks | `ssl:// --check` | `reveal ssl://example.com --check` |
| Certificate chain | `ssl://domain/chain` | `reveal ssl://example.com/chain` |
| Certificate elements | `ssl://domain/san` | `reveal ssl://example.com/san` |

**Rule**: Use domain:// for DNS + domain health, use ssl:// for deep certificate inspection

---

### Combined Workflow Example

Complete domain + SSL audit:

```bash
# Step 1: Domain overview
reveal domain://example.com

# Step 2: Domain health check
reveal domain://example.com --check

# Step 3: Full DNS records
reveal domain://example.com/dns

# Step 4: Deep SSL inspection
reveal ssl://example.com --check --advanced

# Step 5: Certificate chain validation
reveal ssl://example.com/chain

# Step 6: SAN (Subject Alternative Names)
reveal ssl://example.com/san
```

---

## Detailed Workflows

### Workflow 1: Domain Health Check

**Scenario**: Validate domain is correctly configured and healthy

**Steps**:

```bash
# Step 1: Quick overview
reveal domain://example.com
# Returns: DNS summary, SSL status, nameservers

# Step 2: Comprehensive health check
reveal domain://example.com --check
# Validates: DNS resolution, nameserver response, propagation, SSL

# Step 3: Review DNS records (if issues found)
reveal domain://example.com/dns
# Returns: All DNS records (A, AAAA, MX, TXT, NS, CNAME, SOA)

# Step 4: Deep SSL inspection (if SSL issues)
reveal ssl://example.com --check
# Returns: Certificate details, expiry, validation status
```

**Automation example** (CI/CD):
```bash
#!/bin/bash
reveal domain://staging.example.com --check --format json > /dev/null
EXIT_CODE=$?
if [ $EXIT_CODE -eq 2 ]; then
  echo "Domain health check failed (exit code: $EXIT_CODE)"
  reveal domain://staging.example.com --check --only-failures
  exit 1
fi
echo "Domain health: OK"
```

---

### Workflow 2: DNS Troubleshooting

**Scenario**: Debug DNS propagation or resolution issues

**Steps**:

```bash
# Step 1: Run health check (includes propagation validation)
reveal domain://example.com --check
# Status: warning, message: "Inconsistent records across 2 nameservers (propagation in progress)"

# Step 2: View all DNS records
reveal domain://example.com/dns
# Returns: Current A, AAAA, MX, TXT, NS, CNAME, SOA records

# Step 3: Extract specific record types
reveal domain://example.com/dns --format json | jq '.records.a'
# Output: ["192.0.2.10"]

# Step 4: Check nameserver configuration
reveal domain://example.com/registrar
# Returns: Authoritative nameservers

# Step 5: Query nameservers directly (if needed)
dig @ns1.example.com example.com
dig @ns2.example.com example.com
```

**Common diagnoses**:
- **All nameservers return same records** → Propagation complete
- **Nameservers return different records** → Propagation in progress, wait and re-check
- **Some nameservers timeout** → Nameserver availability issue, contact provider

---

### Workflow 3: Domain Migration Validation

**Scenario**: Verify DNS changes have propagated correctly after domain/hosting migration

**Pre-migration**:

```bash
# Document current state
reveal domain://example.com --check > pre-migration.json
reveal domain://example.com/dns >> pre-migration.json
```

**During migration**:

```bash
# Monitor propagation every 5 minutes
watch -n 300 'reveal domain://example.com --check'
```

**Post-migration validation**:

```bash
# Step 1: Verify DNS propagation
reveal domain://example.com --check
# Expected: status=pass, new IP addresses

# Step 2: Verify all DNS records updated
reveal domain://example.com/dns
# Check: A, AAAA, MX, TXT records match new configuration

# Step 3: Verify SSL certificate still valid
reveal ssl://example.com --check
# Expected: status=pass, certificate valid

# Step 4: Compare pre/post migration
diff <(jq -S . pre-migration.json) <(jq -S . post-migration.json)
```

---

### Workflow 4: Domain + SSL Audit

**Scenario**: Comprehensive domain and SSL health check for compliance/security audit

**Steps**:

```bash
# Step 1: Domain health check
reveal domain://example.com --check
# Validates: DNS resolution, nameserver response, propagation, SSL status

# Step 2: Advanced SSL inspection
reveal ssl://example.com --check --advanced
# Validates: Certificate validity, chain, expiry, trust

# Step 3: Full DNS records
reveal domain://example.com/dns
# Returns: All DNS records for audit documentation

# Step 4: Certificate chain validation
reveal ssl://example.com/chain
# Returns: Full certificate chain (leaf → intermediate → root)

# Step 5: SAN validation
reveal ssl://example.com/san
# Returns: All domains covered by certificate
```

**Generate audit report**:

```bash
#!/bin/bash
DOMAIN="example.com"
REPORT="audit-report-$(date +%Y%m%d).json"

{
  echo '{"domain": "'$DOMAIN'", "audit_date": "'$(date -Iseconds)'",'
  echo '"health_check":'
  reveal domain://$DOMAIN --check --format json
  echo ','
  echo '"ssl_check":'
  reveal ssl://$DOMAIN --check --advanced --format json
  echo ','
  echo '"dns_records":'
  reveal domain://$DOMAIN/dns --format json
  echo '}'
} > $REPORT

echo "Audit report saved: $REPORT"
```

---

### Workflow 5: Production Monitoring

**Scenario**: Continuous domain health monitoring for production infrastructure

**Setup monitoring script**:

```bash
#!/bin/bash
# monitor-domains.sh

DOMAINS=(
  "example.com"
  "api.example.com"
  "app.example.com"
)

ALERT_EMAIL="ops@example.com"

for domain in "${DOMAINS[@]}"; do
  reveal domain://$domain --check --only-failures --format json > /dev/null
  EXIT_CODE=$?
  if [ $EXIT_CODE -eq 2 ]; then
    MESSAGE=$(reveal domain://$domain --check --only-failures)

    echo "ALERT: Domain health check failed for $domain (exit code: $EXIT_CODE)"
    echo "$MESSAGE"

    # Send alert
    echo "$MESSAGE" | mail -s "Domain Alert: $domain" $ALERT_EMAIL
  fi
done
```

**Cron setup** (check every 15 minutes):
```bash
*/15 * * * * /opt/scripts/monitor-domains.sh >> /var/log/domain-monitor.log 2>&1
```

**Integration with monitoring tools**:

```bash
# Prometheus exporter
reveal domain://example.com --check --format json | jq -r --arg d example.com '
  .checks[] |
  "domain_health{domain=\"\($d)\",check=\"\(.name)\",status=\"\(.status)\"} \(if .status == "pass" then 1 elif .status == "warning" then 0.5 else 0 end)"
' > /var/lib/prometheus/domain-health.prom
```

---

### Workflow 6: Batch Domain Validation

**Scenario**: Validate health of multiple domains in parallel

**Create domain list**:

```bash
cat > domains.txt <<EOF
example.com
google.com
github.com
stackoverflow.com
EOF
```

**Batch health check**:

```bash
cat domains.txt | sed 's/^/domain:\/\//' | reveal health --stdin
```

**Filter to only problems**:

```bash
cat domains.txt | sed 's/^/domain:\/\//' | reveal health --stdin --only-failures
```

**Generate CSV report**:

```bash
#!/bin/bash
echo "Domain,Status,Issues" > report.csv

cat domains.txt | while read domain; do
  RESULT=$(reveal domain://$domain --check --format json)
  STATUS=$(echo "$RESULT" | jq -r '.status')
  ISSUES=$(echo "$RESULT" | jq -r '.checks[] | select(.status != "pass") | .message' | tr '\n' '; ')
  echo "$domain,$STATUS,$ISSUES" >> report.csv
done

echo "Report saved: report.csv"
```

---

## Performance Considerations

### Operation Timing

| Operation | Typical Duration | Notes |
|-----------|-----------------|-------|
| Overview | 0.5-1s | Fast (single DNS query + SSL summary) |
| DNS records | 0.3-0.8s | Fast (single DNS lookup) |
| SSL element | 1-2s | Moderate (SSL handshake required) |
| Health check (basic) | 2-4s | Moderate (multiple DNS + SSL queries) |
| Health check (advanced) | 4-8s | Slower (deep SSL validation) |
| Propagation check | 3-6s | Slower (queries all nameservers) |

---

### Optimization Strategies

#### 1. Progressive Disclosure

Start with cheap operations, drill down only when needed:

```bash
# ❌ Expensive: Always use full health check
reveal domain://example.com --check --advanced

# ✅ Efficient: Start with overview, check only if issues
reveal domain://example.com
# If issues detected, then:
reveal domain://example.com --check
```

---

#### 2. Batch Processing

Check multiple domains in parallel instead of sequentially:

```bash
# ❌ Slow: Sequential checks (10 domains = 30-40 seconds)
for domain in $(cat domains.txt); do
  reveal domain://$domain --check
done

# ✅ Fast: Parallel batch processing (10 domains = 5-8 seconds)
cat domains.txt | sed 's/^/domain:\/\//' | reveal health --stdin
```

**Performance gain**: 4-5x faster

---

#### 3. Caching Strategy

Cache domain health results when appropriate:

```bash
#!/bin/bash
CACHE_FILE="/tmp/domain-cache-$(date +%Y%m%d-%H).json"
CACHE_TTL=3600  # 1 hour

if [ -f "$CACHE_FILE" ] && [ $(($(date +%s) - $(stat -c %Y "$CACHE_FILE"))) -lt $CACHE_TTL ]; then
  cat "$CACHE_FILE"
else
  reveal domain://example.com --check --format json | tee "$CACHE_FILE"
fi
```

**Use case**: Dashboards, frequent checks, CI/CD pipelines

---

#### 4. Filter Early

Use `--only-failures` to reduce output processing:

```bash
# ❌ Large output: All checks (even passing)
reveal domain://example.com --check | process-results.sh

# ✅ Minimal output: Only problems
reveal domain://example.com --check --only-failures | alert.sh
```

**Benefit**: Reduced output size (especially for monitoring systems)

---

### Parallel Execution

Check multiple domains simultaneously with xargs:

```bash
cat domains.txt | xargs -P 10 -I {} sh -c 'reveal domain://{} --check'
```

**Parameters**:
- `-P 10`: Run 10 parallel processes
- Adjust based on system resources and network bandwidth

---

## Limitations

### Current Limitations

1. **No DNS record modification**
   - **Limitation**: Read-only (inspection only)
   - **Design**: Intentional (inspection tool, not DNS manager)
   - **Workaround**: Use DNS provider's API or control panel

2. **Propagation check performance**
   - **Issue**: Queries all nameservers (3-6 seconds)
   - **Impact**: Slower than basic checks
   - **Workaround**: Use basic overview for quick checks, propagation check only when needed

3. **SSL check delegates to ssl://**
   - **Design**: ssl:// adapter owns certificate inspection
   - **Impact**: domain:// provides SSL summary only
   - **Workaround**: Use ssl:// directly for deep SSL inspection

4. **Requires dnspython**
   - **Dependency**: `pip install "reveal-cli[dns]"`
   - **Impact**: Won't work without dnspython
   - **Workaround**: Install dependency

5. **No batch mode for elements**
   - **Limitation**: Batch mode only supported for health checks
   - **Impact**: Can't batch `domain://*/dns` queries
   - **Workaround**: Use bash loops with xargs for parallel element queries

---

### Design Limitations (Intentional)

1. **No DNS modification**: Inspection only (by design)
2. **No WHOIS caching**: Fresh queries every time (accuracy over speed)
3. **No custom nameserver queries**: Uses system resolver + authoritative nameservers
4. **SSL delegation required**: Avoids feature duplication with ssl:// adapter

---

## Error Messages

### Common Errors and Solutions

#### Error: "Domain does not resolve: ..."

**Meaning**: Domain doesn't exist or has no DNS records (the text after the colon is the resolver's error)

**Solutions**:
```bash
# Verify domain registration
whois example.com

# Check nameserver configuration
reveal domain://example.com/registrar

# Verify DNS records are configured
reveal domain://example.com/dns
```

---

#### Error: "Nameserver query failed: ..."

**Meaning**: Authoritative nameservers are unreachable or timing out

**Solutions**:
```bash
# Check which nameservers are configured
reveal domain://example.com/registrar

# Test each nameserver directly
dig @ns1.example.com example.com

# Verify nameserver hostnames are correct at registrar
```

---

#### Warning: "Inconsistent records across N nameservers (propagation in progress)"

**Meaning**: DNS change in progress, the nameservers return different answers. (A different warning, "Incomplete DNS observation: X of N nameservers responded", means some lookups failed, so consistency could not be established.)

**Status**: Warning (not failure)

**Solutions**:
```bash
# Wait 5-15 minutes for propagation
sleep 300

# Re-check propagation status
reveal domain://example.com --check

# Query specific nameserver to verify
dig @ns1.example.com example.com
dig @ns2.example.com example.com
```

---

#### Error: "SSL certificate expired"

**Meaning**: Certificate expired (days_until_expiry < 0)

**Solutions**:
```bash
# Check certificate details
reveal ssl://example.com --check

# View expiry date
reveal ssl://example.com/dates

# Renew certificate (provider-specific)
```

---

#### Error: "dnspython is required for DNS operations"

**Meaning**: dnspython package not installed. `/dns` returns this as an `error`, and `--check` skips the nameserver and propagation checks with a warning (exit at least 1).

**Solution**:
```bash
pip install "reveal-cli[dns]"
```

---

## Tips & Best Practices

### 1. Start with Overview, Then Drill Down

```bash
# ❌ Wasteful: Jump to expensive operations
reveal domain://example.com --check --advanced

# ✅ Efficient: Progressive disclosure
reveal domain://example.com              # Overview (200 tokens)
# If issues detected:
reveal domain://example.com --check      # Validation (600 tokens)
# If deeper SSL inspection needed:
reveal ssl://example.com --check --advanced
```

**Token savings**: 50-70% in typical workflows

---

### 2. Use --only-failures in Production

```bash
# ❌ Noisy: All checks (passing + failing)
reveal domain://example.com --check

# ✅ Focused: Only problems
reveal domain://example.com --check --only-failures
```

**Benefit**: Cleaner logs, easier alerting

---

### 3. Combine with ssl:// for Complete Coverage

```bash
# Domain health (DNS + basic SSL)
reveal domain://example.com --check

# Deep SSL inspection
reveal ssl://example.com --check --advanced

# Certificate chain validation
reveal ssl://example.com/chain
```

**Why**: domain:// provides SSL summary, ssl:// provides deep inspection

---

### 4. Use Batch Mode for Multiple Domains

```bash
# ✅ Parallel: Fast batch processing
cat domains.txt | sed 's/^/domain:\/\//' | reveal health --stdin
```

**Performance**: 4-5x faster than sequential loops

---

### 5. Cache Results When Appropriate

```bash
# Cache for 1 hour (dashboards, frequent checks)
CACHE_FILE="/tmp/domain-cache.json"
if [ ! -f "$CACHE_FILE" ] || [ $(($(date +%s) - $(stat -c %Y "$CACHE_FILE"))) -gt 3600 ]; then
  reveal domain://example.com --check --format json > "$CACHE_FILE"
fi
cat "$CACHE_FILE"
```

**Benefit**: Reduced load on DNS servers, faster dashboards

---

### 6. Monitor Exit Codes in Automation

```bash
reveal domain://example.com --check > /dev/null
EXIT_CODE=$?
if [ $EXIT_CODE -eq 1 ]; then
  echo "Warning: Non-critical issues detected"
elif [ $EXIT_CODE -eq 2 ]; then
  echo "Error: Critical issues detected"
  exit 1
fi
```

**Exit codes**:
- `0` = Pass (all healthy)
- `1` = Warning (non-critical)
- `2` = Failure (critical)

---

### 7. Use jq for Advanced Filtering

```bash
# Extract only failed checks
reveal domain://example.com --check --format json | \
  jq '.checks[] | select(.status == "failure")'

# Get SSL expiry days
reveal domain://example.com --check --format json | \
  jq '.checks[] | select(.name == "ssl_certificate") | .value'

# Count checks by status
reveal domain://example.com --check --format json | \
  jq '.summary'
```

---

### 8. Validate Propagation After DNS Changes

```bash
# After making DNS changes, monitor propagation
watch -n 60 'reveal domain://example.com --check'

# When status changes from "warning" to "pass", propagation complete
```

---

### 9. Document Domain Configuration

```bash
# Generate domain documentation
reveal domain://example.com --format json > docs/domain-config.json
reveal domain://example.com/dns --format json > docs/dns-records.json
reveal ssl://example.com --check --format json > docs/ssl-certificate.json
```

**Use case**: Onboarding, disaster recovery, compliance

---

### 10. Combine with Monitoring Tools

```bash
# Prometheus exporter
reveal domain://example.com --check --format json | jq -r '
  .checks[] |
  "domain_health{domain=\"example.com\",check=\"\(.name)\"} \(if .status == "pass" then 1 else 0 end)"
'

# Grafana alerting
if [ $(reveal domain://example.com --check --format json | jq '.exit_code') -ne 0 ]; then
  curl -X POST https://grafana.example.com/api/alerts \
    -d '{"message": "Domain health check failed"}'
fi
```

---

## Integration Examples

### 1. jq Integration

**Filter to failed checks**:
```bash
reveal domain://example.com --check --format json | \
  jq '.checks[] | select(.status != "pass")'
```

**Extract SSL expiry**:
```bash
reveal domain://example.com --check --format json | \
  jq -r '.checks[] | select(.name == "ssl_certificate") | .value'
```

**Generate summary table**:
```bash
reveal domain://example.com --check --format json | \
  jq -r '.checks[] | [.name, .status, .value] | @tsv'
```

---

### 2. Python Integration

```python
import subprocess
import json

def check_domain_health(domain):
    """Check domain health and return results."""
    result = subprocess.run(
        ['reveal', f'domain://{domain}', '--check', '--format', 'json'],
        capture_output=True,
        text=True
    )

    if result.returncode != 0:
        print(f"Warning: Domain {domain} has issues (exit code: {result.returncode})")

    data = json.loads(result.stdout)
    return data

# Check single domain
health = check_domain_health('example.com')
print(f"Status: {health['status']}")
print(f"Summary: {health['summary']}")

# Check multiple domains
domains = ['example.com', 'google.com', 'github.com']
for domain in domains:
    health = check_domain_health(domain)
    if health['status'] != 'pass':
        print(f"⚠️  {domain}: {health['status']}")
```

---

### 3. Shell Script Integration

**Domain monitoring script**:

```bash
#!/bin/bash
# monitor-domain.sh - Check domain health and alert on failures

DOMAIN="$1"
ALERT_EMAIL="ops@example.com"

if [ -z "$DOMAIN" ]; then
  echo "Usage: $0 <domain>"
  exit 1
fi

RESULT=$(reveal domain://$DOMAIN --check --format json)
EXIT_CODE=$?

if [ $EXIT_CODE -ne 0 ]; then
  STATUS=$(echo "$RESULT" | jq -r '.status')
  ISSUES=$(echo "$RESULT" | jq -r '.checks[] | select(.status != "pass") | .message')

  echo "ALERT: Domain $DOMAIN has issues (status: $STATUS)"
  echo "$ISSUES"

  # Send email alert
  echo "$ISSUES" | mail -s "Domain Alert: $DOMAIN ($STATUS)" $ALERT_EMAIL

  exit $EXIT_CODE
fi

echo "Domain $DOMAIN: OK"
```

---

### 4. GitHub Actions Integration

```yaml
name: Domain Health Check

on:
  schedule:
    - cron: '0 */6 * * *'  # Every 6 hours
  workflow_dispatch:

jobs:
  check-domains:
    runs-on: ubuntu-latest
    steps:
      - name: Install reveal
        run: pip install "reveal-cli[dns]"

      - name: Check production domain
        run: |
          reveal domain://example.com --check
          EXIT_CODE=$?
          if [ $EXIT_CODE -ne 0 ]; then
            echo "::error::Domain health check failed (exit code: $EXIT_CODE)"
            exit $EXIT_CODE
          fi

      - name: Check staging domain
        run: |
          reveal domain://staging.example.com --check

      - name: Generate report
        if: always()
        run: |
          reveal domain://example.com --check --format json > domain-health.json

      - name: Upload report
        if: always()
        uses: actions/upload-artifact@v3
        with:
          name: domain-health-report
          path: domain-health.json
```

---

### 5. Prometheus Exporter

```bash
#!/bin/bash
# domain-exporter.sh - Export domain health metrics for Prometheus

DOMAINS=("example.com" "api.example.com" "app.example.com")
OUTPUT_FILE="/var/lib/prometheus/domain-health.prom"

> $OUTPUT_FILE

for domain in "${DOMAINS[@]}"; do
  RESULT=$(reveal domain://$domain --check --format json)

  # Overall health (1=pass, 0.5=warning, 0=failure)
  STATUS=$(echo "$RESULT" | jq -r '.status')
  if [ "$STATUS" == "pass" ]; then
    HEALTH=1
  elif [ "$STATUS" == "warning" ]; then
    HEALTH=0.5
  else
    HEALTH=0
  fi

  echo "domain_health{domain=\"$domain\"} $HEALTH" >> $OUTPUT_FILE

  # Individual checks
  echo "$RESULT" | jq -r --arg domain "$domain" '
    .checks[] |
    "domain_check{domain=\"\($domain)\",check=\"\(.name)\",status=\"\(.status)\"} \(if .status == "pass" then 1 elif .status == "warning" then 0.5 else 0 end)"
  ' >> $OUTPUT_FILE

  # SSL expiry days
  SSL_DAYS=$(echo "$RESULT" | jq -r '.checks[] | select(.name == "ssl_certificate") | .value | match("[0-9]+") | .string')
  if [ -n "$SSL_DAYS" ]; then
    echo "domain_ssl_expiry_days{domain=\"$domain\"} $SSL_DAYS" >> $OUTPUT_FILE
  fi
done

echo "Metrics exported to $OUTPUT_FILE"
```

---

### 6. Grafana Dashboard Query

```promql
# Domain health status (1=pass, 0.5=warning, 0=failure)
domain_health{domain="example.com"}

# Alert when health drops below 1
domain_health < 1

# SSL certificate expiry days
domain_ssl_expiry_days{domain="example.com"}

# Alert when SSL expires in <30 days
domain_ssl_expiry_days < 30
```

---

### 7. Slack Alerting

```bash
#!/bin/bash
# slack-alert.sh - Send domain health alerts to Slack

DOMAIN="$1"
WEBHOOK_URL="https://hooks.slack.com/services/YOUR/WEBHOOK/URL"

RESULT=$(reveal domain://$DOMAIN --check --format json)
EXIT_CODE=$?

if [ $EXIT_CODE -ne 0 ]; then
  STATUS=$(echo "$RESULT" | jq -r '.status')
  ISSUES=$(echo "$RESULT" | jq -r '.checks[] | select(.status != "pass") | "• " + .message' | tr '\n' '\\n')

  MESSAGE="{
    \"text\": \"⚠️ Domain Alert: $DOMAIN\",
    \"attachments\": [{
      \"color\": \"$([ \"$STATUS\" == \"warning\" ] && echo \"warning\" || echo \"danger\")\",
      \"fields\": [
        {\"title\": \"Status\", \"value\": \"$STATUS\", \"short\": true},
        {\"title\": \"Domain\", \"value\": \"$DOMAIN\", \"short\": true},
        {\"title\": \"Issues\", \"value\": \"$ISSUES\", \"short\": false}
      ]
    }]
  }"

  curl -X POST -H 'Content-type: application/json' --data "$MESSAGE" $WEBHOOK_URL
fi
```

---

### 8. Docker Integration

```dockerfile
FROM python:3.11-slim

RUN pip install "reveal-cli[dns]"

COPY check-domains.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/check-domains.sh

CMD ["/usr/local/bin/check-domains.sh"]
```

```bash
# Run domain checks in container
docker run --rm domain-checker reveal domain://example.com --check
```

---

## Related Documentation

### Reveal Adapter Guides
Related adapters are shown live via `reveal help://domain` (see its `## Next`
section) — sourced from reveal's adapter-relationship registry, so this
list can't go stale the way a hand-maintained one did.

### Reveal Core Documentation

- **[REVEAL_ADAPTER_GUIDE.md](REVEAL_ADAPTER_GUIDE.md)** - Reveal adapter reference
- **[ADAPTER_AUTHORING_GUIDE.md](../development/ADAPTER_AUTHORING_GUIDE.md)** - How to create adapters

### External Tools

- **dnspython documentation**: https://dnspython.readthedocs.io/
- **DNS record types**: https://en.wikipedia.org/wiki/List_of_DNS_record_types
- **SSL/TLS certificates**: https://letsencrypt.org/docs/

---

## FAQ

### General Questions

**Q: What's the difference between domain:// and ssl://?**

A: **domain://** focuses on DNS records, domain health, and registrar info. It provides an SSL summary but delegates deep SSL inspection to **ssl://**. Use domain:// for DNS + domain health, use ssl:// for deep certificate inspection.

---

**Q: How do I check if my DNS changes have propagated?**

A: Use `reveal domain://example.com --check`. For an apex domain with DNS support installed, the propagation check passes only when all queried authoritative nameservers respond with consistent A records. A warning can mean observed disagreement, incomplete observation due to failed lookups, or skipped checking because dnspython is unavailable. Read the message and per-nameserver responses before inferring propagation progress. Subdomains are explicitly skipped.

---

**Q: Can I use domain:// to modify DNS records?**

A: No. domain:// is read-only (inspection only). Use your DNS provider's API or control panel to modify records.

---

**Q: Why is the propagation check slower than other operations?**

A: Propagation validation queries all authoritative nameservers (typically 2-4 servers) and compares results. This takes 3-6 seconds vs 0.5-1s for basic queries. Use `--check` only when you need propagation validation.

---

**Q: Do I need to install dnspython?**

A: Yes. Run `pip install "reveal-cli[dns]"`. Without it, `/dns` returns an `error` and the nameserver and propagation checks in `--check` are skipped with a warning.

---

### Health Checks

**Q: What do the exit codes mean?**

A:
- `0` = Pass (all checks healthy)
- `1` = Warning (non-critical issues, e.g., SSL expires in 20 days)
- `2` = Failure (critical issues, e.g., domain doesn't resolve, SSL expired)

---

**Q: How often should I run health checks?**

A: Depends on context:
- **Production monitoring**: Every 15-30 minutes
- **Development**: As needed (after DNS changes)
- **CI/CD**: Before/after deployments
- **Manual validation**: After infrastructure changes

---

**Q: What's the difference between basic and advanced checks?**

A: Basic checks (`--check`) validate DNS resolution, nameserver response, propagation, and SSL status. Advanced checks (`--check --advanced`) add deeper SSL validation (certificate chain, extended validation). Advanced checks take 2-3x longer.

---

**Q: Can I check multiple domains at once?**

A: Yes, use batch mode:
```bash
cat domains.txt | sed 's/^/domain:\/\//' | reveal health --stdin
```

---

**Q: How do I show only problems (hide passing checks)?**

A: Use `--only-failures`:
```bash
reveal domain://example.com --check --only-failures
```

---

### DNS Questions

**Q: How do I extract specific DNS record types?**

A: Use jq:
```bash
reveal domain://example.com/dns --format json | jq '.records.a'
reveal domain://example.com/dns --format json | jq '.records.mx'
```

---

**Q: Can I query specific nameservers?**

A: Not directly in reveal. The propagation check queries all authoritative nameservers automatically. For manual nameserver queries, use:
```bash
dig @ns1.example.com example.com
```

---

**Q: Why does DNS propagation take so long?**

A: DNS propagation depends on TTL (Time To Live) values and nameserver update cycles. Typical propagation:
- Between authoritative nameservers: 5-15 minutes
- Global DNS resolver cache: Up to TTL value (often 1-24 hours)

---

**Q: What DNS record types are supported?**

A: A, AAAA, MX, TXT, NS, CNAME, SOA. These cover 99% of common use cases.

---

### SSL Questions

**Q: Can I check SSL certificate chain with domain://?**

A: domain:// provides SSL status only. For certificate chain, use:
```bash
reveal ssl://example.com/chain
```

---

**Q: Why does my SSL check fail even though the certificate is valid?**

A: Common causes:
- Certificate expired (check expiry date)
- Certificate doesn't match domain (check SAN)
- Certificate chain incomplete (check issuer)
- Port 443 not accessible (firewall/network issue)

Run `reveal ssl://example.com --check --advanced` for detailed diagnosis.

---

**Q: How do I monitor SSL certificate expiry?**

A: Use health checks with monitoring:
```bash
# Cron job (daily check)
0 9 * * * reveal domain://example.com --check --only-failures | mail -s "Domain Health" ops@example.com

# Prometheus metric
domain_ssl_expiry_days{domain="example.com"} < 30
```

---

### Integration Questions

**Q: How do I integrate with CI/CD?**

A: Use exit codes for validation:
```bash
reveal domain://staging.example.com --check
if [ $? -eq 2 ]; then   # exit 1 is a warning, 2 is a failure
  echo "Domain health check failed"
  exit 1
fi
```

See [GitHub Actions Integration](#4-github-actions-integration) for complete example.

---

**Q: Can I export metrics to Prometheus?**

A: Yes, see [Prometheus Exporter](#5-prometheus-exporter) example. Generates metrics like:
```promql
domain_health{domain="example.com"} 1
domain_ssl_expiry_days{domain="example.com"} 45
```

---

**Q: How do I parse results with Python?**

A: Use json output:
```python
import subprocess
import json

result = subprocess.run(
    ['reveal', 'domain://example.com', '--check', '--format', 'json'],
    capture_output=True, text=True
)
data = json.loads(result.stdout)
print(data['status'])
```

See [Python Integration](#2-python-integration) for complete example.

---

### Troubleshooting

**Q: Error "Domain does not resolve: ..." - what does this mean?**

A: The domain doesn't exist or has no DNS records. Check:
1. Domain registration is active (`whois example.com`)
2. Nameservers are configured at registrar
3. DNS records exist (`reveal domain://example.com/dns`)

---

**Q: Error "Nameserver query failed: ..." - how do I fix this?**

A: The first listed nameserver did not answer. Check:
1. Nameserver hostnames are correct (`reveal domain://example.com/registrar`)
2. Nameservers are online (`dig @ns1.example.com example.com`)
3. Network connectivity to nameservers

---

**Q: Warning "Inconsistent records ... (propagation in progress)" - how long should I wait?**

A: Propagation between authoritative nameservers typically takes 5-15 minutes. Wait and re-check:
```bash
sleep 300  # Wait 5 minutes
reveal domain://example.com --check
```

If status is still "warning" after 30 minutes, investigate specific nameserver issues.

---

**Q: My domain health check is slow - how can I speed it up?**

A: Optimization strategies:
1. Use overview instead of `--check` for quick status
2. Cache results (for dashboards/frequent checks)
3. Use batch mode for multiple domains
4. Skip advanced checks unless needed

See [Performance Considerations](#performance-considerations) for details.

---

### WHOIS Questions

**Q: How do I get WHOIS data?**

A: Use `reveal domain://example.com/whois` (or `/registrar` for the short form). Returns registrar, creation/expiry dates, nameservers, and status codes.

---

---

**Last Updated**: 2026-02-14
**Adapter Version**: reveal 0.1.0+
**Documentation Version**: 1.0
