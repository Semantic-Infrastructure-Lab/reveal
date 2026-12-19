---
title: SSL Adapter Guide
category: guide
---
# SSL Adapter Guide

> **Moving to reveal-ops.** The hosting-operations schemes (`ssl://`, `domain://`, `mysql://`, `cpanel://`, `autossl://`, `letsencrypt://` and the `nginx://` probes) move to a separate `reveal-ops` package after 1.0. Until then they ship with reveal, outside the 1.0 freeze: their options and exit codes may still change. `reveal health` stays in core.

**Created**: 2025-02-14
**Updated**: 2026-02-27 (v0.54.0 — on-disk certs, batch failure detail, expiry dates)
**Adapter**: `ssl://`
**Purpose**: SSL/TLS certificate inspection and health monitoring

---

## Table of Contents

1. [Overview](#overview)
2. [Quick Start](#quick-start)
3. [Core Concepts](#core-concepts)
4. [Progressive Disclosure Pattern](#progressive-disclosure-pattern)
5. [Health Check System](#health-check-system)
6. [Certificate Elements](#certificate-elements)
7. [Batch Processing](#batch-processing)
8. [Workflows](#workflows)
9. [Integration Examples](#integration-examples)
10. [Security Considerations](#security-considerations)
11. [Performance & Best Practices](#performance--best-practices)
12. [Limitations](#limitations)
13. [Troubleshooting](#troubleshooting)
14. [Tips & Tricks](#tips--tricks)
15. [Related Documentation](#related-documentation)
16. [FAQ](#faq)
17. [Version History](#version-history)

---

## Overview

The **ssl adapter** (`ssl://`) provides SSL/TLS certificate inspection with:

- **Progressive disclosure** - Overview → elements → health checks (token-efficient)
- **Health monitoring** - Expiry warnings, chain validation, hostname matching
- **Batch processing** - Check multiple domains from nginx configs or stdin
- **Zero dependencies** - Uses Python's built-in `ssl` module
- **Exit codes** - Machine-readable status for every `--check` mode (0=pass, 1=warning, 2=failure)

### Key Features

- ✅ **Progressive disclosure** - Start with overview, drill down to details
- ✅ **Health checks** - Expiry thresholds (30/7 days), chain validation, hostname match
- ✅ **Batch mode** - Check multiple domains at once; failure reason shown inline (DNS FAILURE, TIMEOUT, CONNECTION REFUSED, etc.)
- ✅ **On-disk cert inspection** - `ssl://file:///path` — inspect PEM/DER certs without a live connection
- ✅ **Expiry dates in batch output** - warnings and healthy rows both show human-readable date
- ✅ **Advanced checks** - TLS version, self-signed detection, signature algorithm
- ✅ **Zero external dependencies** - Pure Python `ssl` module
- ✅ **Exit codes** - 0=pass, 1=warning, 2=failure (CI/CD friendly)

### When to Use

**Use ssl:// when you need to**:
- Check certificate expiry before renewal
- Debug SSL/TLS connection issues
- Audit SSL certificates across infrastructure
- Monitor certificate health in production
- Validate nginx SSL configuration
- Troubleshoot browser certificate warnings

**Don't use ssl:// when**:
- You need OCSP/revocation checking (use openssl s_client)
- You need detailed cryptographic analysis (use openssl x509)
- You need to generate/modify certificates (use openssl req/x509)

---

## Quick Start

### Example 1: Certificate Overview

Get certificate summary (issuer, expiry, health):

```bash
reveal ssl://example.com
```

**Output**:
```
SSL Certificate: example.com

Status: ✅ HEALTHY (59 days until expiry)

Certificate:
  Common Name: example.com
  Issuer: SSL Corporation
  Valid: 2026-09-26 to 2026-12-25
  SANs: 2 domain(s)

Verification:
  Verified: ✅
  Hostname Match: ✅

Next Steps:
  reveal ssl://example.com/san  # View all domain names
  reveal ssl://example.com/issuer  # Issuer details
  reveal ssl://example.com --check  # Run health checks

📍 Available elements:
  /san          Subject Alternative Names (2 domains)
  /chain        Certificate chain (1 certificates)
  /issuer       Certificate issuer details
  /subject      Certificate subject details
  /dates        Validity dates (expires in 59 days)
  /full         Full certificate details

💡 Try: reveal ssl://example.com/san
```

### Example 2: Non-Standard Port

Check certificate on custom port:

```bash
reveal ssl://example.com:8443
```

### Example 3: Health Check

Run comprehensive health checks:

```bash
reveal ssl://example.com --check
```

**Output**:
```
SSL Health Check: example.com
Status: ✅ PASS

Summary: 3/3 passed, 0 warnings, 0 failures

Certificate: example.com
  Expires: 2026-12-25 (59 days)

✅ All Checks Passed:
  • certificate_expiry: Certificate valid for 59 days
  • chain_verification: Certificate chain verified by system trust store
  • hostname_match: Certificate valid for example.com


Exit code: 0
```

### Example 4: Advanced Health Check

Run advanced checks (TLS version, self-signed detection, signature algorithm):

```bash
reveal ssl://example.com --check --advanced
```

**Output**:
```
SSL Health Check: example.com
Status: ✅ PASS

Summary: 6/9 passed, 0 warnings, 0 failures

Certificate: example.com
  Expires: 2026-12-25 (59 days)

✅ All Checks Passed:
  • certificate_expiry: Certificate valid for 59 days
  • chain_verification: Certificate chain verified by system trust store
  • hostname_match: Certificate valid for example.com
  • tls_version: Using TLSv1.3 / TLS_AES_256_GCM_SHA384 (256-bit) (recommended)
  • self_signed: Certificate signed by trusted CA
  • signature_algorithm: Using secure signature algorithm (SHA256)

ℹ️  Additional Information:
  • certificate_type: Wildcard certificate (covers *.example.com)
  • issuer_type: Issued by SSL Corporation
  • ocsp_stapling: OCSP responder available (http://o.cf-i.ssl.com)


Exit code: 0
```

The `info` items count in the total but not in `passed`, so "6/9 passed" with no warnings or failures is a full pass. JSON output has `type: ssl_check_advanced`.

### Example 5: View Subject Alternative Names (SANs)

See all domains covered by certificate:

```bash
reveal ssl://example.com/san
```

**Output**:
```
SSL SANs for example.com
Common Name: example.com
Total SANs: 2

Wildcard Entries:
  *.example.com

Specific Domains:
  example.com
```

### Example 6: View Certificate Chain

Inspect the leaf certificate and its verification result:

```bash
reveal ssl://example.com/chain
```

**Output**:
```
SSL Chain for example.com
Chain Length: 1

Leaf Certificate:
  CN: example.com
  Issuer: SSL Corporation


Verified: Yes
```

For network hosts the intermediate and root certificates are not retrieved (`chain_length` is 1). Use `openssl s_client -showcerts -connect example.com:443` to see them.

### Example 7: Batch Check from File

Check multiple domains:

```bash
# Create domains list
cat > domains.txt <<EOF
ssl://example.com
ssl://google.com
ssl://github.com
EOF

# Batch check
cat domains.txt | reveal health --stdin
```

### Example 8: Nginx SSL Audit

Audit all SSL certificates from nginx config:

```bash
reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --summary
```

**Output**:
```
SSL Audit: 2 domains
✅ Healthy (>30d): 2
⚠️  Warning (<30d): 0
❌ Failed/Expired: 0

Exit code: 0
```

Without `--summary` the header is `SSL Batch Check: <path>` followed by `Status:`, `Domains Checked:` and `Summary: N passed, N warnings, N failures`, then the per-domain rows and next steps.

---

## Core Concepts

### 1. Progressive Disclosure

SSL adapter uses **progressive disclosure** to minimize token usage:

**Pattern**:
1. **Overview** (`ssl://example.com`) - ~200 tokens
2. **Element** (`ssl://example.com/san`) - 50-100 tokens
3. **Health check** (`ssl://example.com --check`) - 200-300 tokens

**Workflow**:
```bash
# Start with overview (quick assessment)
reveal ssl://example.com

# Drill down if needed
reveal ssl://example.com/san     # Check domain coverage
reveal ssl://example.com/chain   # Inspect chain

# Run health checks when issues found
reveal ssl://example.com --check --advanced
```

### 2. Health Status Levels

| Status | Threshold | Icon | Description |
|--------|-----------|------|-------------|
| **HEALTHY** | >30 days | ✅ | Certificate is valid and not expiring soon |
| **WARNING** | 7-30 days | ⚠️ | Certificate expires soon (renew recommended) |
| **CRITICAL** | 0-7 days | ❌ | Certificate expires very soon (urgent renewal) |
| **EXPIRED** | <0 days | ❌ | Certificate has expired (immediate action required) |

### 3. Exit Codes

SSL adapter returns machine-readable exit codes:

| Exit Code | Status | Use Case |
|-----------|--------|----------|
| `0` | Pass | CI/CD passed, no issues |
| `1` | Warning | Expires within the warning threshold (30 days), chain not verified by the trust store, TLS < 1.2, self-signed or SHA-1 (advanced) |
| `2` | Failure | Expired, under 7 days, hostname mismatch, connection error, or failed HTTP redirect (`--probe-http`) |

The same 0/1/2 codes apply to every `--check` mode: one host, `ssl://nginx:///… --check`, `--local-certs` and `ssl://file://… --check`. A plain `reveal ssl://host` (no `--check`) that cannot connect exits 1.

A list of hosts is `reveal health --stdin`, which answers with `reveal health`'s codes instead: 0 every host healthy, 1 a finding (a warning or a failure above; `--fail-on none` keeps it advisory), 3 a host it could not reach or check.

**CI/CD usage**:
```bash
if reveal ssl://example.com --check; then
  echo "✅ SSL certificate healthy"
else
  echo "❌ SSL certificate issues detected"
  exit 1
fi
```

### 4. Verification vs Diagnostics

SSL adapter fetches the certificate in **up to two steps**:

**1. Verified connection first**:
- Connects with the system trust store and hostname checking
- If that succeeds, the certificate is valid and matches the host

**2. Diagnostic fallback** (only if verification fails):
- Reconnects with verification disabled so the certificate can still be shown
- Reports the verification error separately

**Why this design?**
- Can inspect invalid certificates (debugging)
- Clear separation: "What cert exists?" vs "Is cert valid?"

---

## Progressive Disclosure Pattern

### Overview Level

**Command**: `ssl://example.com`

**Returns** (~200 tokens):
- Common name
- Issuer
- Validity dates
- Days until expiry
- Health status
- SAN count
- Next steps

**When to use**: Quick assessment, initial triage

### Element Level

**Commands**:
- `ssl://example.com/san` - Domain names (50 tokens)
- `ssl://example.com/chain` - Certificate chain (100 tokens)
- `ssl://example.com/issuer` - Issuer details (50 tokens)
- `ssl://example.com/subject` - Subject details (50 tokens)
- `ssl://example.com/dates` - Validity dates (30 tokens)
- `ssl://example.com/full` - Complete dump (~400 tokens)

**When to use**: Focused investigation (e.g., check if SAN covers subdomain)

### Health Check Level

**Commands**:
- `ssl://example.com --check` - Basic checks (200 tokens)
- `ssl://example.com --check --advanced` - Advanced checks (300 tokens)

**When to use**: Validation, CI/CD, monitoring

---

## Health Check System

### Basic Health Checks

**Enabled with**: `--check`

**Checks performed**:
1. **certificate_expiry** - `failure` if expired or under 7 days, `warning` under the warning threshold (30 days), else `pass`.
2. **chain_verification** - verified against the system trust store (`warning` if not).
3. **hostname_match** - CN/SAN covers the host (`failure` if not).

**Example**:
```bash
reveal ssl://example.com --check
```

### Advanced Health Checks

**Enabled with**: `--check --advanced`

**Additional checks**:
1. **tls_version** - TLS 1.3 `pass` (recommended), 1.2 `pass` (acceptable), older `warning`. Reports negotiated cipher name and key bits (e.g., `TLS_AES_256_GCM_SHA384 (256-bit)`).
2. **self_signed** - subject CN equals issuer CN -> `warning`.
3. **signature_algorithm** - SHA-256 or stronger `pass`, SHA-1 `warning`.
4. **certificate_type** (`info`) - wildcard vs single-domain.
5. **issuer_type** (`info`) - the issuer organization; notes Let's Encrypt.
6. **ocsp_stapling** (`info`) - Does the AIA extension include an OCSP responder URL? Never a failure. Note: Let's Encrypt ECDSA certs removed OCSP stapling in 2024; the field may be absent on valid LE certs.

Key size is not checked.

**Example**:
```bash
reveal ssl://example.com --check --advanced
# → tls_version: Using TLSv1.3 / TLS_AES_256_GCM_SHA384 (256-bit) (recommended)
```

### HTTP→HTTPS Redirect Check

**Enabled with**: `--probe-http`

Makes a real HTTP request to port 80 and follows the redirect chain. Reports the full chain, final URL, hop count, and security headers at the HTTPS endpoint.

**Works standalone or combined with `--check`**:
```bash
# Redirect check only
reveal ssl://example.com --probe-http

# Full TLS + redirect audit in one pass
reveal ssl://example.com --check --probe-http

# With advanced checks too
reveal ssl://example.com --check --advanced --probe-http
```

**Output includes**:
- Redirect chain with HTTP status codes at each hop
- `✅ Redirects to HTTPS` / `❌ Does NOT redirect to HTTPS`
- Security headers at the HTTPS endpoint: `Strict-Transport-Security`, `X-Content-Type-Options`, `X-Frame-Options`, `Content-Security-Policy`

**A failing redirect elevates exit code** to 2 when combined with `--check`.

Headers are only shown when the redirect chain ends on HTTPS. `hop_count` counts every URL in the chain, including the first.

### Custom Expiry Thresholds

**Warn on certs expiring within N days** (`--expiring-within` runs the health check, so it implies `--check`):

```bash
# Health check with a 60-day warning threshold (exit 1 if it expires sooner)
reveal ssl://example.com --expiring-within 60

# Same, spelled out
reveal ssl://example.com --check --expiring-within 30
```

**Default thresholds** (used by `--check`):
- Warning: 30 days (`--expiring-within N` replaces it)
- Critical: 7 days (hardcoded, not overridable via CLI flag)

---

## Certificate Elements

### san - Subject Alternative Names

**Description**: All domain names covered by certificate

**Command**:
```bash
reveal ssl://example.com/san
```

**Output**:
```json
{
  "type": "ssl_san",
  "host": "example.com",
  "common_name": "example.com",
  "san": ["example.com", "www.example.com", "*.example.com"],
  "san_count": 3,
  "wildcard_entries": ["*.example.com"]
}
```

**Use cases**:
- Check if subdomain is covered
- Verify wildcard coverage
- Audit domain list

### chain - Certificate Chain

**Description**: The leaf certificate's CN and issuer plus the verification result. For network hosts the intermediate/root chain is not retrieved (`chain` is empty, `chain_length` is 1). On a PEM bundle, `ssl://file:///path/bundle.pem/chain` lists the file's other certificates in `chain` (`chain_length` counts the leaf too); its result names `file_path` instead of `host`, and `verification` is `null` (text: `Verified: not checked`) because nothing was connected to. Every element on this page works on `ssl://file://` the same way; the file overview counts the extra certificates (`Chain certificates in file: N`, JSON `chain_certs`) and suggests `/chain`.

**Command**:
```bash
reveal ssl://example.com/chain
```

**Output** (`--format json`, `available_elements` omitted):
```json
{
  "type": "ssl_chain",
  "host": "example.com",
  "leaf": {
    "common_name": "example.com",
    "issuer": "SSL Corporation"
  },
  "chain": [],
  "chain_length": 1,
  "verification": {
    "verified": true,
    "error": null,
    "hostname_match": true
  }
}
```

`verified` is true only when the default handshake succeeded, so the chain and the hostname both passed (the overview, `/chain` and `/full` spell it the same way). `hostname_match` is whether the certificate's SANs cover the host, and it is computed even when the chain is untrusted: `untrusted-root.badssl.com` reads `verified: false, hostname_match: true`, `wrong.host.badssl.com` reads `verified: false, hostname_match: false`.

**Use cases**:
- Confirm the certificate verifies against the system trust store
- See which issuer signed the leaf
- To see intermediates, use `openssl s_client -showcerts -connect example.com:443`

### issuer - Issuer Details

**Description**: Certificate issuer information

**Command**:
```bash
reveal ssl://example.com/issuer
```

**Output**:
```json
{
  "type": "ssl_issuer",
  "host": "example.com",
  "issuer_name": "Let's Encrypt",
  "issuer": {
    "commonName": "R3",
    "organizationName": "Let's Encrypt",
    "countryName": "US"
  }
}
```

`issuer_name` is the issuer's organization (CN if absent).

**Use cases**:
- Verify CA identity
- Check issuer organization
- Audit certificate sources

### subject - Subject Details

**Description**: Certificate subject information

**Command**:
```bash
reveal ssl://example.com/subject
```

**Output**:
```json
{
  "type": "ssl_subject",
  "host": "example.com",
  "common_name": "example.com",
  "subject": {
    "commonName": "example.com"
  }
}
```

### dates - Validity Dates

**Description**: Certificate validity period

**Command**:
```bash
reveal ssl://example.com/dates
```

**Output**:
```json
{
  "type": "ssl_dates",
  "host": "example.com",
  "not_before": "2026-01-01T00:00:00+00:00",
  "not_after": "2026-04-01T23:59:59+00:00",
  "days_until_expiry": 54,
  "is_expired": false
}
```

### full - Complete Certificate

**Description**: Full certificate dump (all fields)

**Command**:
```bash
reveal ssl://example.com/full
reveal ssl://example.com/full --format=json
```

**Output**: the parsed certificate (subject, issuer, validity, serial, version, SANs, signature algorithm, OCSP URL) plus the verification result, as labelled sections in text and as about 65 lines of JSON (including the elements list). A certificate read with `ssl://file://` has no verification: the text view says `Verification: not performed (read from a file)`.

---

## Batch Processing

### Method 1: Nginx Config Mode

**Syntax**: `ssl://nginx:///path/to/config`

**Description**: Automatically extract SSL domains from nginx config and check them.

**Examples**:

**Basic batch check**:
```bash
reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check
```

**Summary only** (counts, no details):
```bash
reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --summary
```

**Show only failures**:
```bash
reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --only-failures
```

**Validate nginx config against actual certificates**:
```bash
reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --validate-nginx
```

### Method 2: Stdin Mode

**Syntax**: `cat file.txt | reveal health --stdin`

**Description**: Read `ssl://` URIs from stdin (one per line).

**Examples**:

**From file**:
```bash
cat domains.txt | reveal health --stdin
```

**From command**:
```bash
echo -e "ssl://example.com\nssl://google.com" | reveal health --stdin
```

**With preprocessing**:
```bash
# Extract domains, convert to ssl:// URIs, check
cat nginx.conf | grep server_name | awk '{print $2}' | sed 's/^/ssl:\/\//' | reveal health --stdin
```

**Filter expiring certificates**:
```bash
cat domains.txt | reveal health --stdin --expiring-within=30
```

### Method 3: Composable Pipeline

**Syntax**: `reveal nginx.conf --extract domains | reveal health --stdin`

**Description**: Two-stage pipeline (extract → check) for custom filtering.

**Examples**:

**Basic pipeline**:
```bash
reveal nginx.conf --extract domains | reveal health --stdin
```

**Filter between stages**:
```bash
# Check only production domains
reveal nginx.conf --extract domains | grep prod | reveal health --stdin

# Exclude staging domains
reveal nginx.conf --extract domains | grep -v staging | reveal health --stdin
```

**Combined with other filters**:
```bash
reveal nginx.conf --extract domains | sort | uniq | reveal health --stdin --only-failures
```

### Batch Output Options

| Flag | Effect |
|------|--------|
| `--check` | `ssl://nginx:///…` only: run the health checks on all domains (`reveal health` always does) |
| `--summary` | Show aggregated counts only (no per-domain details) |
| `--only-failures` | Hide healthy results, show warnings/failures only |
| `--expiring-within=N` | A certificate expiring within N days is a finding |
| `--advanced` | `ssl://nginx:///… --check` only: run advanced checks (TLS version, self-signed, signature algorithm, etc.); `reveal health` always runs them |

---

## Workflows

### Workflow 1: Monitor Certificate Expiry

**Scenario**: Regular monitoring to catch expiring certificates.

**Steps**:

1. **Check all certificates**:
   ```bash
   reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check
   ```

2. **Filter to expiring certificates**:
   ```bash
   reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --expiring-within=30
   ```

3. **Show only problems**:
   ```bash
   reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --only-failures
   ```

4. **Inspect specific certificate**:
   ```bash
   reveal ssl://expiring-domain.com --check --advanced
   ```

**Automation** (cron job):
```bash
#!/bin/bash
# /etc/cron.daily/check-ssl-certs

REPORT="/var/log/ssl-check-$(date +%Y-%m-%d).txt"

reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --only-failures > "$REPORT"

if [ -s "$REPORT" ]; then
  mail -s "SSL Certificate Warnings" admin@example.com < "$REPORT"
fi
```

### Workflow 2: Debug SSL Connection Issues

**Scenario**: Users reporting "Certificate error" in browser.

**Steps**:

1. **Quick overview**:
   ```bash
   reveal ssl://example.com
   ```

2. **Run basic health check**:
   ```bash
   reveal ssl://example.com --check
   ```

3. **Check certificate chain** (most common issue; `chain_verification` in the health check reports whether the chain verifies):
   ```bash
   reveal ssl://example.com --check
   openssl s_client -showcerts -connect example.com:443 </dev/null   # list the intermediates
   ```

4. **Check hostname match** (if SAN mismatch suspected):
   ```bash
   reveal ssl://example.com/san
   ```

5. **Run advanced checks** (if TLS version or signature algorithm suspected):
   ```bash
   reveal ssl://example.com --check --advanced
   ```

**Common findings**:
- Expired certificate → Renew immediately
- Chain invalid → Missing intermediate certificate
- Hostname mismatch → SAN doesn't cover subdomain
- TLS 1.0/1.1 → Outdated protocol (upgrade required)

### Workflow 3: Pre-Deployment SSL Validation

**Scenario**: Validate SSL configuration before deploying new site.

**Steps**:

1. **Check certificate exists**:
   ```bash
   reveal ssl://new-site.com
   ```

2. **Validate health**:
   ```bash
   reveal ssl://new-site.com --check --advanced
   ```

3. **Verify SAN coverage**:
   ```bash
   reveal ssl://new-site.com/san
   # Confirm www., api., and other subdomains are covered
   ```

4. **Check nginx config alignment**:
   ```bash
   reveal ssl://nginx:///etc/nginx/sites-enabled/new-site.conf --check --validate-nginx
   ```

5. **Test from multiple locations** (geographic DNS):
   ```bash
   ssh server-us "reveal ssl://new-site.com --check"
   ssh server-eu "reveal ssl://new-site.com --check"
   ssh server-asia "reveal ssl://new-site.com --check"
   ```

### Workflow 4: SSL Certificate Audit

**Scenario**: Quarterly audit of all SSL certificates.

**Steps**:

1. **Generate inventory**:
   ```bash
   reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --format=json > ssl-audit.json
   ```

2. **Extract statistics**:
   ```bash
   jq '.summary' ssl-audit.json
   ```

3. **List expiring certificates** (<60 days):
   ```bash
   reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --expiring-within=60 --format=json | \
     jq '.results[] | select(.certificate.days_until_expiry < 60) | {domain: .host, days: .certificate.days_until_expiry}'
   ```

4. **Check issuer diversity**:
   ```bash
   jq -r '.results[] | .certificate.issuer_name' ssl-audit.json | sort | uniq -c
   ```

5. **Identify weak certificates** (old TLS, SHA-1 signatures, self-signed):
   ```bash
   reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --advanced --only-failures
   ```

### Workflow 5: CI/CD SSL Validation

**Scenario**: Validate SSL certificates in deployment pipeline.

**Steps**:

**GitHub Actions workflow** (`.github/workflows/ssl-check.yml`):
```yaml
name: SSL Certificate Check

on:
  schedule:
    - cron: '0 0 * * *'  # Daily at midnight
  workflow_dispatch:

jobs:
  check-ssl:
    runs-on: ubuntu-latest
    steps:
      - name: Install reveal
        run: pip install reveal-cli

      - name: Check production certificates
        run: |
          echo "ssl://example.com" > domains.txt
          echo "ssl://www.example.com" >> domains.txt
          echo "ssl://api.example.com" >> domains.txt

          cat domains.txt | reveal health --stdin

      - name: Check expiring soon
        run: |
          if cat domains.txt | reveal health --stdin --expiring-within=30; then
            echo "✅ No certificates expiring within 30 days"
          else
            echo "⚠️  Certificates expiring soon!"
            exit 1
          fi
```

### Workflow 6: Bulk Certificate Renewal Planning

**Scenario**: Plan certificate renewals for infrastructure.

**Steps**:

1. **Get all certificates with expiry dates**:
   ```bash
   reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --format=json > certs.json
   ```

2. **Group by expiry window**:
   ```bash
   # Expiring in 0-7 days (urgent)
   jq '.results[] | select(.certificate.days_until_expiry >= 0 and .certificate.days_until_expiry < 7)' certs.json

   # Expiring in 7-30 days (soon)
   jq '.results[] | select(.certificate.days_until_expiry >= 7 and .certificate.days_until_expiry < 30)' certs.json

   # Expiring in 30-60 days (plan ahead)
   jq '.results[] | select(.certificate.days_until_expiry >= 30 and .certificate.days_until_expiry < 60)' certs.json
   ```

3. **Generate renewal schedule**:
   ```bash
   jq -r '.results[] | select(.certificate.days_until_expiry < 60) |
     "\(.host)\t\(.certificate.days_until_expiry) days\t\(.certificate.not_after)"' certs.json | \
     sort -t$'\t' -k2 -n > renewal-schedule.txt
   ```

4. **Send report**:
   ```bash
   mail -s "SSL Renewal Schedule" ops@example.com < renewal-schedule.txt
   ```

---

## Integration Examples

### 1. jq - JSON Processing

**Extract specific fields**:
```bash
# Get all domains and expiry dates
reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --format=json | \
  jq -r '.results[] | "\(.host): \(.certificate.days_until_expiry) days"'

# Count by status
reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --format=json | \
  jq '.summary'

# List only critical certificates
reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --format=json | \
  jq '.results[] | select(.status == "failure")'
```

### 2. Python - Certificate Analysis

**Example: Generate HTML report**:
```python
import json
import subprocess
from datetime import datetime

# Get SSL check results
result = subprocess.run(
    ['reveal', 'ssl://nginx:///etc/nginx/conf.d/*.conf', '--check', '--format=json'],
    capture_output=True, text=True
)
data = json.loads(result.stdout)

# Generate HTML report
html = f"""
<html>
<head><title>SSL Certificate Report</title></head>
<body>
  <h1>SSL Certificate Report</h1>
  <p>Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>

  <h2>Summary</h2>
  <ul>
    <li>Total: {data['summary']['total']}</li>
    <li>Passed: {data['summary']['passed']}</li>
    <li>Warnings: {data['summary']['warnings']}</li>
    <li>Failures: {data['summary']['failures']}</li>
  </ul>

  <h2>Certificates</h2>
  <table border="1">
    <tr>
      <th>Domain</th>
      <th>Status</th>
      <th>Days Until Expiry</th>
      <th>Issuer</th>
    </tr>
"""

for cert in data['results']:
    status_icon = '✅' if cert['status'] == 'pass' else ('⚠️' if cert['status'] == 'warning' else '❌')
    html += f"""
    <tr>
      <td>{cert['host']}</td>
      <td>{status_icon} {cert['status']}</td>
      <td>{cert.get('certificate', {}).get('days_until_expiry', 'n/a')}</td>
      <td>{cert.get('certificate', {}).get('issuer_name', 'n/a')}</td>
    </tr>
    """

html += """
  </table>
</body>
</html>
"""

with open('ssl-report.html', 'w') as f:
    f.write(html)

print("Report generated: ssl-report.html")
```

### 3. Prometheus - Monitoring Integration

**Example: Export metrics**:
```bash
#!/bin/bash
# /usr/local/bin/ssl_exporter.sh

# Get SSL check results
RESULTS=$(reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --format=json)

# Extract metrics
TOTAL=$(echo $RESULTS | jq '.summary.total')
PASSED=$(echo $RESULTS | jq '.summary.passed')
WARNINGS=$(echo $RESULTS | jq '.summary.warnings')
FAILURES=$(echo $RESULTS | jq '.summary.failures')

# Export Prometheus metrics
cat <<EOF > /var/lib/node_exporter/ssl_certificates.prom
# HELP ssl_certificates_total Total SSL certificates
ssl_certificates_total $TOTAL

# HELP ssl_certificates_passed Healthy SSL certificates
ssl_certificates_passed $PASSED

# HELP ssl_certificates_warnings SSL certificates with warnings
ssl_certificates_warnings $WARNINGS

# HELP ssl_certificates_failures SSL certificates with failures
ssl_certificates_failures $FAILURES
EOF
```

### 4. Slack - Alert Integration

**Example: Send Slack notifications**:
```bash
#!/bin/bash
# /etc/cron.daily/ssl-check-slack

WEBHOOK_URL="https://hooks.slack.com/services/YOUR/WEBHOOK/URL"

# Check certificates
RESULTS=$(reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --only-failures --format=json)

FAILURES=$(echo $RESULTS | jq '.summary.failures')
WARNINGS=$(echo $RESULTS | jq '.summary.warnings')

if [ "$FAILURES" -gt 0 ] || [ "$WARNINGS" -gt 0 ]; then
  # Build message
  MESSAGE="SSL Certificate Alert\n\n"
  MESSAGE+="Failures: $FAILURES\n"
  MESSAGE+="Warnings: $WARNINGS\n\n"

  # Add failed domains
  FAILED_DOMAINS=$(echo $RESULTS | jq -r '.results[] | "\(.host): \(.certificate.days_until_expiry // "n/a") days remaining"')
  MESSAGE+="$FAILED_DOMAINS"

  # Send to Slack
  curl -X POST "$WEBHOOK_URL" \
    -H 'Content-Type: application/json' \
    -d "{\"text\": \"$MESSAGE\"}"
fi
```

### 5. Grafana - Dashboard Visualization

**Example: InfluxDB data collector**:
```bash
#!/bin/bash
# /etc/cron.hourly/ssl-metrics

# Get SSL check results
RESULTS=$(reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --format=json)

TIMESTAMP=$(date +%s)
TOTAL=$(echo $RESULTS | jq '.summary.total')
PASSED=$(echo $RESULTS | jq '.summary.passed')
WARNINGS=$(echo $RESULTS | jq '.summary.warnings')
FAILURES=$(echo $RESULTS | jq '.summary.failures')

# Write to InfluxDB
curl -XPOST "http://localhost:8086/write?db=monitoring" \
  --data-binary "ssl_certificates,host=nginx total=$TOTAL,passed=$PASSED,warnings=$WARNINGS,failures=$FAILURES $TIMESTAMP"
```

---

## Security Considerations

### 1. Unverified Fallback on Verification Failure

**Why**: SSL adapter connects with the system trust store and hostname checking first. Only if verification fails does it reconnect with verification disabled, so the certificate can still be shown for diagnostics.

**Risk**: In that fallback the certificate shown may come from an untrusted server.

**Mitigation**:
- The verification error is reported alongside the certificate
- Results include verification status
- Hostname match checked independently

**Best practice**: Always run with `--check` to see verification results.

### 2. No Certificate Pinning

**Limitation**: SSL adapter does NOT perform certificate pinning.

**Implication**: Cannot detect certificate replacement attacks.

**Use case**: For pinning, use application-level implementation.

### 3. Trust Store Dependency

**Behavior**: Chain validation uses system trust store (`/etc/ssl/certs`, etc.).

**Implication**: Results depend on system's trusted CAs.

**Consideration**: Ensure system trust store is up-to-date.

---

## Performance & Best Practices

### Performance Tips

**1. Use batch mode for multiple domains**:
```bash
# ❌ Slow: Multiple invocations
reveal ssl://example.com --check
reveal ssl://google.com --check
# ...

# ✅ Fast: Single batch invocation
cat domains.txt | reveal health --stdin
```

**2. Use --summary for large batches**:
```bash
# ❌ Verbose output (100+ domains)
reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check

# ✅ Concise summary
reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --summary
```

**3. Filter early with --only-failures**:
```bash
# ❌ Shows all results (noisy)
reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check

# ✅ Shows only problems
reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --only-failures
```

### Best Practices

**1. Monitor regularly**:
- Daily cron job: Check for expiring certificates
- Threshold: Warn at 30 days, critical at 7 days
- Alert: Slack/email notifications for failures

**2. Use CI/CD validation**:
- Pre-deployment: Validate SSL configuration
- Post-deployment: Verify certificates accessible
- Continuous: Daily SSL health checks

**3. Document certificate inventory**:
- Track all domains with SSL certificates
- Document renewal procedures
- Maintain certificate metadata (issuer, expiry, purpose)

**4. Automate renewals**:
- Use Let's Encrypt with auto-renewal
- Validate after renewal with `--check`
- Alert on renewal failures

**5. Progressive investigation**:
- Start with overview (`ssl://example.com`)
- Drill down to elements (`/san`, `/chain`) if needed
- Run health checks (`--check --advanced`) when issues found

---

## Limitations

### 1. No OCSP Revocation Status Checking

**Limitation**: SSL adapter checks for an OCSP responder URL in the certificate's AIA extension (`--check --advanced`) but does NOT query the OCSP responder to verify revocation status.

**Workaround**: Use `openssl s_client -status` to perform a live OCSP revocation check.

### 2. Leaf Certificate Only

**Limitation**: The adapter inspects the leaf certificate the server presents. It does not walk or validate the intermediate/root chain, and no optional dependency adds that.

**Impact**: Chain contents are not listed. A chain that fails to verify (for example a missing intermediate) is reported by `--check` as a `chain_verification` warning, but reveal does not say which certificate is missing.

**Workaround**: Use `openssl s_client -showcerts -connect host:443`.

### 3. No Certificate Generation/Modification

**Limitation**: Read-only adapter, cannot create or modify certificates.

**Workaround**: Use OpenSSL tools (`openssl req`, `openssl x509`).

### 4. Timeout on Slow Servers

**Limitation**: Default 10-second connection timeout.

**Impact**: May fail on slow/distant servers.

**Workaround**: Not currently configurable (use openssl s_client with custom timeout).

### 5. No SNI Override

**Limitation**: Uses hostname as SNI value (cannot override).

**Impact**: Cannot test certificates with different SNI values.

**Workaround**: Use `openssl s_client -servername` for custom SNI.

---

## Troubleshooting

### Issue 1: Connection Failed

**Symptom**:
```bash
reveal ssl://nonexistent-host.invalid
# Error (ssl://): [Errno -2] Name or service not known   (exit 1; exit 2 with --check)
```

**Causes**:
- Firewall blocking port 443
- Server not responding
- DNS resolution failure

**Solutions**:
```bash
# Check DNS
nslookup example.com

# Check connectivity
telnet example.com 443

# Check firewall
curl -v https://example.com
```

### Issue 2: Chain Validation Failed

**Symptom**:
```bash
reveal ssl://example.com --check
# ⚠️  chain_verification: Chain verification failed: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate
```

A chain that does not verify is a warning (exit 1), not a failure.

**Causes**:
- Missing intermediate certificate
- Self-signed certificate
- Untrusted CA

**Solutions**:
```bash
# Check issuer
reveal ssl://example.com/issuer

# Verify intermediate cert installed on server
openssl s_client -connect example.com:443 -showcerts
```

### Issue 3: Hostname Mismatch

**Symptom**:
```bash
reveal ssl://subdomain.example.com --check
# ❌ hostname_match: Certificate not valid for subdomain.example.com
```

**Cause**: Certificate SAN doesn't include subdomain

**Solution**:
```bash
# Check SANs
reveal ssl://subdomain.example.com/san

# Verify expected domain is present
# If missing, obtain new certificate with correct SANs
```

### Issue 4: Batch Check Returns No Results

**Symptom**:
```bash
reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check
# No domains found
```

**Causes**:
- Incorrect path pattern
- Nginx config has no SSL servers
- Glob pattern not matching files

**Solutions**:
```bash
# Verify files exist
ls /etc/nginx/conf.d/*.conf

# Check nginx config
reveal /etc/nginx/conf.d/site.conf

# Use absolute path
reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check
```

---

## Tips & Tricks

### Tip 1: Quick Multi-Domain Check

```bash
# Check multiple specific domains
echo -e "ssl://example.com\nssl://google.com\nssl://github.com" | \
  reveal health --stdin --summary
```

### Tip 2: Find Expiring Certificates

```bash
# Find certificates expiring within 30 days
reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --format=json | \
  jq '.results[] | select(.certificate.days_until_expiry < 30)'
```

### Tip 3: Compare Certificates Across Environments

```bash
# Production
ssh prod-server "reveal ssl://example.com --format=json" > prod-cert.json

# Staging
ssh staging-server "reveal ssl://example.com --format=json" > staging-cert.json

# Compare
jq -s '.[0].common_name as $prod | .[1].common_name as $staging |
  {prod: $prod, staging: $staging, match: ($prod == $staging)}' \
  prod-cert.json staging-cert.json
```

### Tip 4: Generate Renewal Calendar

```bash
# Generate certificate renewal calendar
reveal 'ssl://nginx:///etc/nginx/conf.d/*.conf' --check --format=json | \
  jq -r '.results[] | "\(.certificate.not_after)\t\(.host)\t\(.certificate.days_until_expiry) days"' | \
  sort > renewal-calendar.txt
```

### Tip 5: Check Certificate After Renewal

```bash
# Verify certificate renewed successfully
OLD_EXPIRY=$(reveal ssl://example.com/dates --format=json | jq -r '.not_after')
echo "Old expiry: $OLD_EXPIRY"

# ... perform renewal ...

NEW_EXPIRY=$(reveal ssl://example.com/dates --format=json | jq -r '.not_after')
echo "New expiry: $NEW_EXPIRY"

if [ "$OLD_EXPIRY" != "$NEW_EXPIRY" ]; then
  echo "✅ Certificate renewed successfully"
else
  echo "❌ Certificate not renewed"
fi
```

---

## Related Documentation

### Reveal Adapters
Related adapters are shown live via `reveal help://ssl` (see its `## Next`
section) — sourced from reveal's adapter-relationship registry, so this
list can't go stale the way a hand-maintained one did.

### Reveal Core
- **[Quick Start](../QUICK_START.md)** - Getting started with reveal
- **[Field Selection Guide](../guides/FIELD_SELECTION_GUIDE.md)** - Token reduction with --fields
- **[Agent Help](../AGENT_HELP.md)** - AI agent usage patterns
- **[Output Contract](../development/OUTPUT_CONTRACT.md)** - Result structure standards

---

## FAQ

### Q1: Does ssl:// check certificate revocation?

**A**: Partially. `reveal ssl://example.com --check --advanced` checks whether the certificate's AIA extension contains an OCSP responder URL (and notes Let's Encrypt ECDSA certs that no longer include one). However, it does NOT query the OCSP responder to verify actual revocation status — that requires external service calls and adds latency. Use `openssl s_client -status` for a live revocation check.

### Q2: Can I check certificates from a load balancer?

**A**: Yes, just use the load balancer's hostname/IP:
```bash
reveal ssl://loadbalancer.example.com
```

### Q3: How do I check certificates for multiple subdomains?

**A**: Create a list and use batch mode:
```bash
cat > domains.txt <<EOF
ssl://api.example.com
ssl://www.example.com
ssl://staging.example.com
EOF

cat domains.txt | reveal health --stdin
```

### Q4: Why does health check pass but browser shows warning?

**A**: Possible reasons:
- **Browser uses stricter validation** (e.g., CT log requirements)
- **Client-side certificate pinning** (browser has different pinned cert)
- **HSTS violations** (browser cached previous connection)

Try `--check --advanced` for more details.

### Q5: Can I use ssl:// adapter for internal certificates?

**A**: Yes, but chain validation may fail if using internal CA:
```bash
# Check will fail validation
reveal ssl://internal.example.com --check

# But you can still inspect certificate
reveal ssl://internal.example.com
reveal ssl://internal.example.com/san
```

### Q6: How do I automate certificate renewal notifications?

**A**: See [Workflow 1: Monitor Certificate Expiry](#workflow-1-monitor-certificate-expiry) for cron job example.

### Q7: Can I check certificates on non-standard ports?

**A**: Yes:
```bash
reveal ssl://example.com:8443
```

### Q8: Why is batch mode faster than individual checks?

**A**: Batch mode:
- Single process initialization
- Aggregated output
- Parallel connection handling (future enhancement)

### Q9: How do I validate wildcard certificate coverage?

**A**: Check SANs for wildcard entry:
```bash
reveal ssl://example.com/san --format=json | jq '.wildcard_entries'
```

### Q10: Can ssl:// adapter export metrics to monitoring systems?

**A**: Yes, see [Integration Examples](#integration-examples) for Prometheus, Grafana, and InfluxDB examples.

---

## Version History

### Version 1.3.0 (2026-04-11, v0.76.3)

**Cipher suite reported in `--check --advanced`**:
The TLS version check now captures and reports the negotiated cipher suite alongside the protocol version. Output example: `Using TLSv1.3 / TLS_AES_256_GCM_SHA384 (256-bit) (recommended)`. Fields `cipher_name` and `cipher_bits` also present in JSON output.

**`--probe-http` now combinable with `--check`**:
Previously `--probe-http` was silently ignored when `--check` was also passed (routing exited early for check mode). Now `SSLAdapter.check()` accepts and passes `probe_http=True` to `check_ssl_health()`, which runs `_check_http_redirect()` and appends it as a first-class check item. A failing redirect elevates exit code to 2.

---

### Version 1.2.0 (2026-02-27, v0.54.0–v0.54.3)

**S2 — On-disk certificate inspection** (`ssl://file:///path`):
```bash
reveal ssl://file:///var/cpanel/ssl/apache_tls/example.com/combined
reveal ssl://file:///etc/letsencrypt/live/example.com/fullchain.pem
```
Loads and inspects PEM/DER certificates without a live connection. PEM combined files (leaf + chain) are split automatically; chain length surfaced. Same health/expiry/SAN display as live cert.

**S1 — Batch failure detail** (`reveal health --stdin`, and `reveal health FILE.conf` for an nginx config):

Failure reason now shown inline on each row:
- Expired: `EXPIRED N days ago (Mon DD, YYYY)`
- DNS: `DNS FAILURE (NXDOMAIN)`
- Port: `CONNECTION REFUSED`
- Firewall: `NETWORK UNREACHABLE`
- Timeout: `TIMEOUT`
- Chain: `CERT VERIFY FAILED`

**S5 — Expiry dates in batch output**:
- Warnings: `expires in N days  (Mon DD, YYYY)`
- Healthy: `N days  (Mon DD, YYYY)`

**U6 — `--dns-verified` (cpanel ssl)**:
Domains with no DNS record (NXDOMAIN) are tagged `[nxdomain]`, and domains that resolve to an IP not on this server are tagged `[→ elsewhere]`; both are excluded from the summary counts. Prevents false alarms from former-customer domains whose DNS has moved away. Uses `socket.getaddrinfo` (stdlib only). Available via `cpanel://USERNAME/ssl --dns-verified`.

---

### Version 1.0.0 (2025-02-14)
- ✅ Comprehensive SSL adapter documentation
- ✅ Progressive disclosure pattern explained
- ✅ Health check system detailed (basic + advanced)
- ✅ Batch processing modes (nginx, stdin, composable)
- ✅ 6 detailed workflows (monitoring, debugging, validation, audit, CI/CD, renewals)
- ✅ 5 integration examples (jq, Python, Prometheus, Slack, Grafana)
- ✅ Security considerations documented
- ✅ 10 FAQ entries

### Related Documentation
- Based on `adapters/ssl/adapter.py` (current version)
- Based on `adapters/help_data/ssl.yaml` (current version)
- Consolidates 111 references across 10 documentation files

---

**End of SSL Adapter Guide**
