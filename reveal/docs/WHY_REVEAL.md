---
title: Why Reveal
category: reference
help_topic: why
help_description: "Why reveal exists and what problems it solves"
help_category: getting_started
beth_topics:
  - reveal
  - capabilities
  - architecture
  - power-user
---
# Why Reveal

**What makes it genuinely powerful — and what you can do with it**

---

Reveal is not a linter. Not a code browser. Not a metrics tool.

It's a **semantic query layer** — a unified interface for asking questions about code, infrastructure, documentation, and data using a single consistent syntax. You don't run ten separate tools; you compose one.

---

## The Core Idea: Everything Is a URI

Most tools expose features as subcommands (`git log`, `git blame`). Reveal exposes *resources* as URIs with query parameters:

```bash
reveal ast src/ --where 'complexity>10' --sort=-complexity
reveal calls src/ --callers validate_token --depth 3
reveal ssl://api.example.com
reveal 'mysql://prod/?type=replication'
reveal markdown docs/ --view aggregate --field type
```

Same syntax. Same operators. Same output format. Whether you're querying code, certificates, databases, or docs — the mental model doesn't change. New capabilities don't require new syntax; they drop in as new adapters.

---

## The Top Capabilities

### 1. Cross-File Call Graph Analysis (`calls://`)

Who calls this function? What does it call? What are the most-coupled functions in the project?

```bash
# Who calls validate_token? (anywhere in the project)
reveal calls src/ --callers validate_token

# Callers-of-callers — full impact radius before a refactor
reveal calls src/ --callers validate_token --depth 3

# What does process_payment call?
reveal calls src/ --callees process_payment

# Architectural coupling: what functions are called the most?
reveal calls src/ --sort=-callers --limit 20

# Colon shorthand — same as ?callers=
reveal calls src/auth.py:validate_token

# Visual call graph (pipe to graphviz)
reveal calls src/ --callers main --format dot   # Graphviz: | dot -Tsvg > callgraph.svg
```

**What you get:** Static cross-file call graph analysis from the CLI — no IDE, no language server, no configuration, measured against per-language oracles in [VALIDATION.md](../../VALIDATION.md). The index is name-based: it finds callers by function name, so a call to `run()` counts as a caller of every `run` in the language (the callee walk, `?callees=NAME&depth=N`, keeps definitions apart and marks ambiguous callees). Runtime dispatch (reflection, `getattr`, computed member access) won't appear. `?rank=callers` is reliably useful even with these constraints — you're looking for relative coupling, not exact provenance. For "is this function used?" ask `?callers=NAME`; it lists every caller the index sees, and an empty answer is a prompt to check dynamic use, not proof of dead code.

---

### 2. Deep-Dive Code Navigation (Nav Flags)

A family of flags for inspecting one function or line range without reading the whole file. Works on Python, PHP, and the other tree-sitter languages (`reveal help://languages`) — including flat procedural files.

```bash
# Boundary contract for an unfamiliar code range — single highest-value flag
reveal app.py process_order --view boundary
# → INPUTS (undefined reads) + ENVIRONMENT (superglobals on PHP) + EFFECTS (db/http/fs/log/...)

# Classified side-effect calls, in line order
reveal flat_legacy.php :120-340 --view effects
# → L130  db   mysql_query("..."), L142  http  curl_exec(...), L150  log  error_log("...")

# Refactor pre-flight: what would become parameters / return values?
reveal app.py process_batch --inputs        # → parameters
reveal app.py process_batch --outputs   # → return values

# Each return path + the condition chain that leads to it
reveal app.py process_order --view exits

# Verbatim context around a stack-trace line number
reveal app.py :123 --around 10
```

**What you get:** A direct equivalent for the most useful parts of dedicated forensic-analysis tools (boundary contracts, side-effect auditing, var-flow tracing, exit-path analysis) — but driven from the same CLI as the rest of Reveal, indexed by the same progressive-disclosure model. Especially strong on flat procedural PHP, where most static-analysis tooling assumes class-based code. See [`NAV_GUIDE.md`](guides/NAV_GUIDE.md) for the full flag list, or `reveal help://nav`.

---

### 3. Token-Budgeted Context Snapshots (`reveal pack`)

Giving an AI agent codebase context is usually "read everything" or "let the agent figure it out." Pack makes an opinionated decision: *entry points first, then focus-matched files, then key directories, sized to fit a budget.*

```bash
# Snapshot the whole project — fit in 8000 tokens
reveal pack src/ --budget 8000

# Focus on authentication files specifically
reveal pack src/ --focus "authentication" --budget 6000

# PR review context: changed files first, fill with key dependencies
reveal pack src/ --against main --budget 8000

# Since a specific commit
reveal pack src/ --against HEAD~3 --budget 4000

# JSON for programmatic consumption
reveal pack src/ --budget 8000 --format json
```

**What you get:** The right code in the right order at the right size. Complexity and recency determine priority; token budget determines the ceiling. `--since <ref>` boosts changed files to priority tier 0 — above entry points — so a PR review context leads with what actually changed, not what's biggest. The problem it solves — agents burning their context window on stub `__init__.py` files before reaching actual logic — is constant and real.

---

### 4. Unified Health Checks (`reveal health`)

One command. SSL certificates + MySQL replication + domain DNS + nginx configs — all in the same invocation, all exit-code-governed. Code quality is `reveal check`.

```bash
# `reveal health --all` checks the `health.targets` list in .reveal.yaml; with no list it
# falls back to the detected source dir, a code path, and points you at `reveal check`.

# Check specific resources (SSL + domain in one pass)
reveal health ssl://api.example.com domain://example.com

# CI/CD pipeline: exit 0 pass, 1 findings, 3 a check was lost or incomplete
reveal health ssl://api.example.com && deploy.sh || alert_oncall.sh

# JSON output for monitoring
reveal health ssl://api.example.com --format json | jq '.overall_exit'
```

**What you get:** A category collapse. No other single tool runs certificate expiry checks, DNS validation, and database health under unified exit codes and JSON output. The value isn't any individual check — it's that you stop switching tools.

---

### 5. Composable Pipelines

Reveal outputs structured data that becomes the next query's input. This is Unix philosophy applied to semantic queries.

```bash
# nginx config → extract all domains → check each SSL cert
reveal nginx.conf --extract domains | \
  sed 's/^/ssl:\/\//' | \
  reveal --stdin --check

# Structural diff between two branches
reveal diff://git://main/.:git://HEAD/.

# Find circular imports across a project
reveal imports src/ --circular

# Batch SSL check from a file of domains
reveal @domains.txt --check
```

**What you get:** Adapters compose. The output of `nginx://` feeds `ssl://`. The output of `diff://` feeds `ast://`. Infrastructure becomes queryable data that pipes into the next analysis.

---

### 6. Docs as a Queryable Graph (`markdown://`)

Documentation isn't text files — it's a graph. Reveal treats it that way.

```bash
# What document types exist across the knowledge base?
reveal markdown docs/ --view aggregate --field type

# Find all docs tagged with a topic
reveal markdown docs/ --where 'beth_topics~=authentication'

# Which docs link to auth.md?
reveal markdown docs/ --view links | grep 'auth.md'

# Find isolated docs (no links in or out)
reveal markdown docs/ --view links | grep -A 20 'Isolated'

# Full-text search combining with frontmatter filters
reveal markdown docs/ --where type=procedure --match retry
```

**What you get:** Bidirectional link graphs, taxonomy frequency tables, full-text search combined with structured metadata filtering. Knowledge graph functionality in a code tool.

---

### 7. Automated Code Review (`reveal check --changed`)

```bash
# Quality rules on the files the PR changed → pass/fail
reveal check --changed main..HEAD

# Fast: security and bug rules only
reveal check --changed main..HEAD --select B,S

# Find functions that got meaningfully more complex in this PR
reveal diff://git://main/.:git://HEAD/. --format json | \
  jq '.diff.functions[] | select(.complexity_delta > 5)'

# JSON for automated processing
reveal check --changed main..HEAD --format json

# Use as a CI gate (exit codes: 0=clean, 1=findings, 2=invalid range, 3=incomplete)
reveal check --changed main..HEAD || exit 1
```

**What you get:** Quality checks scoped to the changed files plus a structural diff, under consistent exit codes. Every changed function carries `complexity_before`, `complexity_after`, and `complexity_delta` — enabling the CI gate: "did this PR make anything meaningfully more complex?" Drop it in a PR check; the baseline is the same whether a human or agent runs it.

---

### 8. Project Map (`reveal overview` and `reveal imports`)

Two commands for answering the orientation question before you start reading code.

```bash
# One-glance codebase dashboard
reveal overview .
# → file count, language breakdown, quality score, top hotspots, recent git activity

# Dependency health
reveal imports . --external              # third-party and stdlib packages by use
reveal imports . --circular              # circular import chains
reveal imports . --unused --format json  # unused imports, CI-friendly output
```

**What you get:** `reveal overview` gives a compact map of recognized code files, languages, components and static import relationships, with coverage and drill-down commands. Use metrics, checks and history queries for deeper assessment. `reveal imports` surfaces structural debt that `reveal check` doesn't: import-level coupling and circular dependency cycles that accumulate quietly over time. Use `reveal imports . --circular --fail-on findings` to exit 1 on a circular group (or `--unused` on unused imports); its default reports findings without failing. Required incomplete analysis or output failures exit 3. (`reveal deps`, which printed all three on one page, is retired and prints a note naming these.)

---

### 9. Session Archaeology (`claude://`)

Reveal can query AI session history as structured data — useful for workflows built on Claude Code.

```bash
# List recent sessions
reveal claude://sessions/

# What files did I touch in a session?
reveal claude://session/my-session-0316/files

# Search across all sessions
reveal claude://sessions/ --match validate_token
```

**What you get:** Your AI work history is queryable. The `/files` element shows every file read, written, and edited with operation counts — useful for auditing what a session actually changed.

---

## The Day-to-Day Core

The most-used pattern. Works across every language `reveal help://languages` lists, with zero configuration.

```bash
# What's in this directory?
reveal src/

# What's in this file? (outline: functions, classes, imports)
reveal src/auth.py

# What does this function do?
reveal src/auth.py validate_token

# What functions are most complex?
reveal ast src/ --sort=-complexity --limit 10

# Find all functions over complexity 10
reveal ast src/ --where 'complexity>10'

# Find all cached functions (wildcard decorator matching)
reveal ast . --where 'decorator=*cache*'

# Find large functions for refactoring candidates
reveal ast src/ --where 'lines>50' --sort=-lines

# Who wrote this function? (semantic blame)
reveal git src/auth.py --view blame --element validate_token
```

**What you get:** The `reveal file.py → reveal file.py function` loop trains a better workflow reflex than `cat`. The breadcrumbs mean you never have to remember syntax. Wildcard decorator matching (`*cache*` → matches `@lru_cache`, `@cached_property`, `@cache`) finds patterns without knowing exact names.

---

## The Architecture Point

| Design choice | What it enables |
|---|---|
| URI-as-language | Same query syntax across all resources — code, infra, data, docs |
| Universal operators (`=`, `~=`, `>`, `!`, `..`, `*`) | Filter expressions transfer across adapters without learning new syntax |
| `--stdin` piping | Output of one adapter is input to the next |
| Structured JSON output | Every query is composable with `jq`, scripts, and AI agents |
| Exit code discipline (0 clean, 1 findings, 2 invalid input, 3 incomplete) | Every check is a valid CI gate with no configuration |
| Token budgeting | First-class LLM context constraint, not a workaround |
| `reveal://` self-reference | The tool introspects itself using its own syntax |

---

## Things Nobody Else Does

1. **`?sort=-callers`** — coupling metrics from the CLI. Not "who calls this" but "what is most called across the project." Graph analysis, not search.

2. **`reveal health` spanning certs + DB + DNS** — a category collapse. One command, one JSON blob, one exit code.

3. **Native MCP server (`reveal-mcp`)** — exposes all reveal capabilities as MCP tools for Claude Code, Cursor, and Windsurf. One install, eleven tools: `reveal_structure`, `reveal_element`, `reveal_nav`, `reveal_run`, `reveal_query`, `reveal_pack`, `reveal_check`, `reveal_grep`, `reveal_trace`, `reveal_health`, `reveal_review` — with `reveal_run` taking any reveal command line (`reveal_run(["calls", "src", "--callers", "main"])`) beyond the convenience wrappers; `reveal_query`, `reveal_trace` and `reveal_review` are deprecated, replaced by `reveal_run`, and work until 1.0. Agents get progressive disclosure, deep-dive element views (boundary / effects / flow / exits), and call-graph analysis without subprocess overhead.

4. **`reveal overview` + `reveal imports`** — codebase orientation map and dependency health. `reveal imports --circular` and `--unused` find circular import chains and unused imports across a full project, `--external` lists the packages it uses; `reveal overview` maps recognized code files, languages, components and static import relationships; it does not collect quality scores or Git activity.

5. **Quality rules via `reveal check`** — 14 categories: bugs (B), complexity (C), duplicates (D), errors (E), frontmatter (F), imports (I), links (L), maintainability (M), infrastructure/nginx (N), refactoring (R), security (S), types (T), URLs (U), and Reveal's own adapter contract validation (V). One CLI, no config file required. `reveal help://rules` lists them live; `--where internal=true` lists reveal's own dogfooding self-checks.

6. **`reveal pack --against <branch> --budget N`** — PR-aware codebase snapshots. Changed files boosted to priority tier 0; remaining budget fills with entry points and complexity leaders. Built for agents, not retrofitted.

7. **`reveal markdown docs/ --view links`** — bidirectional doc link analysis with orphan detection. Rare in any tool category.

8. **`?depth=N` transitive call graphs** — callers-of-callers up to 5 levels. Impact radius before a refactor, not just immediate callers.

9. **`complexity_delta` on every changed function** — `diff://` carries before/after complexity for each modified function. "Did this PR make anything harder to maintain?" is now a scriptable CI check.

10. **`?decorator=*cache*` wildcard matching** — surfaces patterns across a codebase without knowing exact names.

11. **`claude://sessions/` session archaeology** — AI work history as queryable structured data, for workflows built on Claude Code.

---

## Adapters at a Glance

| Adapter | What it queries |
|---|---|
| `ast://` | Functions, classes, complexity, decorators — every language `reveal help://languages` lists |
| `calls://` | Cross-file call graph with coupling metrics |
| `metrics://` | Codebase quality scores, hotspots, duplication (was `stats://`) |
| `imports://` | Dependency graph, circular imports, unused imports; `?importers` finds everything that depends on a module |
| `diff://` | Structural diff between branches, commits, or files |
| `git://` | Commits, blame, branches, tags, function-level history |
| `autossl://` | cPanel AutoSSL run logs — per-domain TLS outcomes, DCV failures |
| `ssl://` | Certificate expiry, chain validation, hostname match |
| `mysql://` | Schema, replication status, table analysis |
| `sqlite://` | Schema, query analysis |
| `domain://` | DNS, WHOIS, registrar, HTTPS availability |
| `nginx://` | Config parsing, ACL rules, upstream routing, ACME |
| `cpanel://` | User environment, domains, SSL, ACL health |
| `markdown://` | Frontmatter, headings, link graphs, body search |
| `json://` | JMESPath queries, nested navigation |
| `env://` | Environment variable analysis, `.env` validation |
| `xlsx://` | Excel data extraction and analysis |
| `codex://` | OpenAI Codex CLI session index and analysis |
| `patches://` | Mock/patch pressure in Python and TS/JS tests, grouped by target |
| `letsencrypt://` | Let's Encrypt certificate inventory — orphan and duplicate SAN detection |
| `claude://` | AI session history, tool usage, file access patterns |
| `reveal://` | Reveal introspects itself: adapters, rules, config |
| `help://` | Built-in documentation, searchable from the CLI |

---

**Navigation**: [INDEX.md](INDEX.md) | [QUICK_START.md](QUICK_START.md) | [What Reveal Is Good For](guides/WHAT_IS_REVEAL_GOOD_FOR.md) | [RECIPES.md](guides/RECIPES.md) | [AGENT_HELP.md](AGENT_HELP.md)

> **This doc vs. [What Reveal Is Good For](guides/WHAT_IS_REVEAL_GOOD_FOR.md):** this one is the *capability tour* (what the tool can do, adapter by adapter). That one is the *decision guide* — best-fit use cases, who benefits most, and when Reveal is **not** the right tool. Read that if you're deciding whether Reveal fits your situation.
