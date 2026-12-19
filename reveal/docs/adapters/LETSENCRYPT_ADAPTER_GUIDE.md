---
title: "Let's Encrypt Adapter Guide (letsencrypt://)"
type: guide
beth_topics:
  - reveal
  - letsencrypt
  - ssl
  - certificate
  - nginx
---
# Let's Encrypt Adapter Guide (`letsencrypt://`)

> **Moving to reveal-ops.** The hosting-operations schemes (`ssl://`, `domain://`, `mysql://`, `cpanel://`, `autossl://`, `letsencrypt://` and the `nginx://` probes) move to a separate `reveal-ops` package after 1.0. Until then they ship with reveal, outside the 1.0 freeze: their options and exit codes may still change. `reveal health` stays in core.

Inspect your Let's Encrypt certificate inventory, find orphaned certs no longer
referenced by nginx, and detect duplicate-SAN certs that waste renewal cycles.

---

## Overview

The `letsencrypt://` adapter reads `/etc/letsencrypt/live/*/cert.pem` — the
standard certbot live directory — and surfaces:

- **Inventory**: all managed certs with SANs, expiry, and common name
- **Orphan detection** (`--check-orphans`): certs present on disk but not
  referenced by any `ssl_certificate` directive in nginx
- **Duplicate-SAN detection** (`--check-duplicates`): certs that cover identical
  hostnames — usually left-over from a rename or migration

> **Requirements**: read access to `/etc/letsencrypt/live/` (usually requires
> `root` or the `ssl-cert` group). Orphan detection also requires read access to
> `/etc/nginx/sites-enabled/` and `/etc/nginx/conf.d/`.

---

## Quick Start

```bash
# Full cert inventory
reveal letsencrypt://

# Find certs not in use by any nginx vhost
reveal letsencrypt:// --check-orphans
reveal 'letsencrypt://?check-orphans'      # URI query param form (preferred for pipelines)

# Find certs covering duplicate hostnames
reveal letsencrypt:// --check-duplicates
reveal 'letsencrypt://?check-duplicates'   # URI query param form

# Run both checks at once
reveal letsencrypt:// --check-orphans --check-duplicates
reveal 'letsencrypt://?check-orphans&check-duplicates'

# Machine-readable output
reveal letsencrypt:// --format json
```

---

## Example Output

### Cert inventory

Certs are sorted by `days_until_expiry` ascending — imminent expirations and expired certs appear first.

```
  name                 common name          expiry   SANs
  ───────────────────────────────────────────────────────
  old-app.example.com  old-app.example.com  EXPIRED (12d ago)  1 name(s)
  soon.example.com     soon.example.com     ⚠️  5d    1 name(s)
  seven.example.com    seven.example.com    ⚠️  7d    1 name(s)
  api.example.com      api.example.com      ~14d      1 name(s)
  example.com          example.com          87d       3 name(s)
  example.com-old      example.com          87d       3 name(s)

  ⚠️  No certbot renewal timer or cron file found — certs may expire without automatic renewal (checked systemd unit and cron dirs; run `systemctl list-timers` to confirm)

  reveal letsencrypt:// --check-orphans    # find unreferenced certs
  reveal letsencrypt:// --check-duplicates # find duplicate-SAN certs
  # 1 cert(s) are EXPIRED — renew with: certbot renew
```

A renewal-timer line follows the table: `✅` with the unit or cron path when a `*certbot*` systemd timer, snap timer or cron file exists, otherwise the warning shown. A `cert.pem` that cannot be parsed is listed last, with its error in place of the common name.

### Orphan check

```
Orphan check (nginx dirs: /etc/nginx/sites-enabled, /etc/nginx/conf.d)
  ssl_certificate paths found in nginx: 4
  ❌ 1 orphaned cert(s) (not referenced by any ssl_certificate):
    old-app.example.com  (EXPIRED (12d ago))  /etc/letsencrypt/live/old-app.example.com/cert.pem
```

### Duplicate-SAN check

When no duplicates are found, only the summary line is printed (no full cert table):
```
Duplicate SAN check
  ✅ No duplicate-SAN certs found.
```

When duplicates exist:
```
Duplicate SAN check
  ⚠️  1 group(s) with identical SANs:
    SANs: example.com, www.example.com
      example.com-old                  87d
      example.com                      87d
```

---

## Expiry Labels

| Label | Meaning |
|-------|---------|
| `87d` | Healthy — more than 30 days remaining |
| `~14d` | Warning — 8–30 days remaining |
| `⚠️  5d` | Urgent — 7 days or fewer remaining |
| `EXPIRED (3d ago)` | Certificate has expired |

---

## Flags Reference

| Flag | URI query param | Description |
|------|----------------|-------------|
| `--check-orphans` | `?check-orphans` | Cross-reference certs against nginx `ssl_certificate` directives |
| `--check-duplicates` | `?check-duplicates` | Find certs with identical SAN sets |
| `--format json` | — | JSON output (full structured result) |

Both checks can be combined in a single call. The URI query param form is preferred for pipelines and scripting because the option travels with the resource string.

---

## How Orphan Detection Works

When `--check-orphans` is passed, the adapter:

1. Scans `/etc/nginx/sites-enabled/` and `/etc/nginx/conf.d/` for all
   `ssl_certificate` directives
2. Collects the referenced cert paths (e.g.
   `/etc/letsencrypt/live/example.com/fullchain.pem`)
3. For each cert in the inventory, checks whether its parent directory appears
   in any referenced path — covering both `cert.pem` and `fullchain.pem` usage
4. Reports certs whose directory is never referenced

A cert is considered **in use** if any nginx `ssl_certificate` value starts with
`/etc/letsencrypt/live/CERTNAME/`. This handles all certbot-issued file variants
(`cert.pem`, `chain.pem`, `fullchain.pem`, `privkey.pem`) without requiring an
exact filename match.

---

## JSON Output

```bash
reveal letsencrypt:// --check-orphans --check-duplicates --format json | jq .
```

Key fields in the JSON response:

```json
{
  "type": "letsencrypt_inventory",
  "live_dir": "/etc/letsencrypt/live",
  "live_dir_exists": true,
  "cert_count": 3,
  "certs": [
    {
      "name": "example.com",
      "cert_path": "/etc/letsencrypt/live/example.com/cert.pem",
      "common_name": "example.com",
      "san": ["example.com", "www.example.com", "api.example.com"],
      "days_until_expiry": 87,
      "not_after": "2026-06-14T12:00:00+00:00",
      "is_expired": false,
      "issuer": "Let's Encrypt"
    }
  ],
  "orphan_check": {
    "nginx_dirs_scanned": ["/etc/nginx/sites-enabled", "/etc/nginx/conf.d"],
    "nginx_cert_paths_found": 4,
    "orphan_count": 0,
    "orphans": []
  },
  "duplicate_check": {
    "duplicate_group_count": 0,
    "groups": []
  },
  "renewal_timer": {
    "configured": true,
    "mechanisms": [{"path": "/etc/systemd/system/certbot.timer", "kind": "systemd"}],
    "warning": null
  },
  "next_steps": []
}
```

`renewal_timer.mechanisms` lists each timer or cron file found, with `kind` one of `systemd`, `snap` or `cron`. `duplicate_check.groups` is a list of groups, each a list of cert objects. A cert that cannot be parsed appears in `certs` as `{name, cert_path, error}`.

Both checks exit 0 even when they find orphans or duplicates; gate on `jq '.orphan_check.orphan_count'` or `jq '.duplicate_check.duplicate_group_count'`. The orphan scan reads only the top level of each nginx directory (it does not descend into `conf.d/users/`).

---

## Workflows

### Cert health sweep before deploying

```bash
# On the server — catch expired or near-expiry certs
reveal letsencrypt:// --check-orphans --check-duplicates

# JSON for automation / CI
reveal letsencrypt:// --format json | jq '.certs[] | select(.days_until_expiry < 30)'
```

### Clean up after a domain migration

After migrating a domain and updating nginx:

```bash
reveal letsencrypt:// --check-orphans
# → shows old-domain cert as orphaned
# → safe to delete: certbot delete --cert-name old-domain.example.com
```

### Find renewal candidates after a hostname consolidation

```bash
reveal letsencrypt:// --check-duplicates
# → two certs for example.com with identical SANs
# → one is a stale rename artifact → delete the older one
```

---

## Limitations

- **Read-only**: no cert issuance, renewal, or revocation. Use `certbot` directly.
- **certbot live dir only**: reads `/etc/letsencrypt/live/` — does not inspect
  ACME staging or custom cert stores.
- **nginx only**: orphan detection scans nginx config dirs. Apache, Caddy, or
  other servers are not checked.
- **cPanel + `--check-orphans`**: on cPanel servers, nginx `ssl_certificate` directives
  point to `/var/cpanel/ssl/apache_tls/DOMAIN/`, not `/etc/letsencrypt/`. All LE certs
  appear orphaned even when in active use. Use `reveal cpanel://USER/ssl` to check actual
  cert health on cPanel.
- **No OCSP revocation check**: expiry and SANs only. reveal has no revocation check; use `openssl s_client`
  or your CA's tooling.

---

## Troubleshooting

**`/etc/letsencrypt/live not found`**

The adapter prints a warning and exits cleanly. This is expected on a server
that doesn't use certbot. Run as `root` or a user with read access to that path.

**Cert shows no SANs / error field**

The cert.pem could not be parsed (corrupted, wrong format, or missing). The cert
entry will have an `error` key in JSON output instead of `san`/`expiry` fields.

**All certs show as orphaned**

nginx may be using a non-standard config directory or `fullchain.pem` at a custom
path (e.g. via `ssl_certificate_key` referencing a copied cert). Inspect the raw
nginx config to see what paths are in use:

```bash
grep -r ssl_certificate /etc/nginx/ | grep -v ssl_certificate_key
```

---

## See Also

- [SSL_ADAPTER_GUIDE.md](SSL_ADAPTER_GUIDE.md) — live TLS endpoint checks (expiry, chain, health)
- [NGINX_GUIDE.md](NGINX_GUIDE.md) — nginx config analysis, ACME validation, fleet audit
- [CPANEL_ADAPTER_GUIDE.md](CPANEL_ADAPTER_GUIDE.md) — cPanel AutoSSL and SSL disk health

---

**Navigation**: [Index](../README.md) | [Adapter Guides](../INDEX.md#adapter-guides)
