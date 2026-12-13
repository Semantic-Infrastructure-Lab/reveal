# Reveal Roadmap
> **Last updated**: 2026-12-13

Where reveal is going and what will change for the people who use it. What has already
shipped is in [CHANGELOG.md](CHANGELOG.md); measured accuracy per language is in
[VALIDATION.md](VALIDATION.md); how to help is in [CONTRIBUTING.md](CONTRIBUTING.md).

---

## What reveal is for

Reveal shows the structure of code, docs and data before their content, so an AI agent or
an engineer reads only what a question needs. It is for agents and engineers who need to
understand a codebase, and it works as a set of primitives that due-diligence and review
work can build on.

Everything reveal does sits on one ladder, and the docs teach it in this order:

| Rung | Question | Code | Docs and data |
|---|---|---|---|
| 0. Orient | What is here? | `reveal DIR`, `reveal overview DIR` | `reveal DIR --ext md` |
| 1. Structure | What does this contain? | `reveal FILE` | `reveal DOC.md` |
| 2. Content | Show me this one thing | `reveal FILE NAME`, `reveal FILE :N-M`, `--grep` | `reveal DOC.md "Heading"` |
| 3. Relations | What connects to it? | `calls`, `imports`, `git` | `markdown` links and backlinks |
| 4. Behaviour | What does this function touch? | `--view boundary\|effects\|flow\|exits` | |
| 5. Judgment inputs | Where are risk, debt and boundaries? | `metrics`, `check`, `surface`, `contracts`, `patches`, `diff` | `check` (links, front matter) |

### The core tier: a promise

About 90% of real use is five operations: extract an element (`reveal FILE NAME`), extract
a markdown section (`reveal DOC.md "Heading"`), `--grep`, outline a file (`reveal FILE`), and
read a line range (`reveal FILE :N-M`). A bug in one of them outranks all other work. An
element read is the whole unit: the comment block directly above a declaration (a doc comment,
a Rust attribute, a Python `#` block) is part of it, `line_start` names its first line, and the
new `decl_line` names the declaration the outline points at (BACK-2836). A markdown section read
likewise names its place: the header and JSON `heading_path` give `Guide::Upgrade::Notes`, and
that path selects it (BACK-2838); `:N --scope` names the sections enclosing a line (BACK-2839). Apart from those, the changes below leave their text output
alone; their `--format json` gains the same envelope every other answer carries, by addition
(BACK-2601).

Their bar is `tests/test_core_tier_golden.py`: text output pinned byte for byte across the
tier-1 languages and markdown, in three views (breadcrumbs off, a first run with
breadcrumbs on, and a later run once the show-once hints are spent), and each operation's
`--format json` carrying the same items as its text. A golden diff is a change agents will
see: accept an intended one with `REVEAL_UPDATE_GOLDEN=1 pytest tests/test_core_tier_golden.py -n0`
and review the diff like code.

---

## Current focus: one name per question, answers you can trust

Two problems shape the current work.

1. **Too many ways in, and some disagreed.** A newcomer met about 70 entry points for about
   15 capabilities: URI adapters, subcommands that were second spellings of adapters, 22
   element flags and 17 discovery entry points. In several places two names for the same
   question gave different numbers, because each counted with its own unstated rule.
2. **Most fixes were the same few bugs, repeated.** Across 0.122-0.129, fixes outnumbered
   features about five to one, and they fell into about 15 recurring classes with five
   causes: flags reaching adapters by seven different paths, results that could not say
   "failed" or "truncated" (so a failure read as a clean zero), shared code copied instead
   of called, per-language tables typed by hand, and help that nothing ever ran.

### How we work

- **Remove the cause, don't add a guard.** Removing a second implementation retired its bug
  class every time we did it; a guard over a listed set of cases leaked just outside its
  list. Each cause gets a ratchet first (a check that counts violations and lets the count
  only fall), then the removal.
- **Every number states its rule.** A count with a scope or counting choice names it in the
  text and the JSON output.
- **Honest beats complete.** Failure, truncation and unsupported input are visible in the
  answer. No confidence is printed without a measurement behind it. A heuristic whose error
  rate cannot be bounded is narrowed or retired, not tuned: `calls ?uncalled` (dead-code
  candidates) is retiring for that reason, after labelled samples found 0 or 1 real dead
  function in 20 candidates on most libraries measured ([VALIDATION.md](VALIDATION.md)). Use
  `reveal calls PATH --callers NAME` to ask whether one function is used, and your language's
  own dead-code tool for the rest.
- **Every language, not just Python.** A change to an engine is measured per language
  before it ships, and no language may get worse. Each capability-language pair is in one
  of three tiers: *gated* (independent oracle, checked on change), *measured* (published
  figure) or *structure-only* (graph and judgment claims decline in the output).
- **The help moves with the code** and is run in CI.

Command mapping, the path/element JSON envelope, and the severity defaults for
`check` are implemented. First-call questions remain regression coverage. Reveal
quotes no comparative token-savings ratio (`BACK-1618`): progressive disclosure and
right-sized semantic context are the product.

**Next, in priority order**

1. **Reliable requests and shared controls.** One spelling: options are flags on the noun's
   subcommand (`reveal NOUN TARGET --option`), generated from one declaration, and a shared
   idea gets one option name with one meaning on every noun. A URI only names a
   resource (`git://app.py@main`, `diff://app.py:old.py/handle_request`) and takes the same
   flags, with the same answer and exit code. Old names, query-string options included, keep
   working with a note until the cut. Counting rules already print as one pointer line in
   text, with the full text in the JSON, and element views already take one `--view` option.
2. **One import graph.** The retired `depends`, `deps` and `calls ?modules` already answer
   through `imports`; finish per-language parity before the old names stop working (BACK-2079, BACK-2063);
   the public-path recall gate and the oracle-free graph invariants run in CI and stay green
   in every language.
3. **One quality family.** `metrics` absorbs the retiring `hotspots` noun (BACK-2149). Compact overview
   already uses one import analysis; the old dashboard assessment passes were removed.
4. **The rest of the result contract.** Typed outcomes at the remaining adapter and analyzer
   boundaries (BACK-1857), one rendering layer (BACK-916), one scan-budget policy
   (BACK-1052).
5. **Measure what is still judgment.** Each heuristic output is measured, narrowed or
   retired:
   precision oracles for the element views from independent tools (BACK-2203); rule precision beyond Python (BACK-1095); more languages
   in the recall gate (BACK-2079). Capability-by-language tiers (`gated` / `measured` / `structure-only`) are now generated from one live table (`meta.capability_tier` and `scripts/generate_scorecard.py`).
6. **Docs that cannot drift.** Every example in the README, the agent guide, the guides and
   `help://examples` now runs in CI; the ones that need a live host still skip until recorded
   host fixtures exist (BACK-1615). `--agent-help` and `help://quick` are generated from
   the command declarations, and the 17 discovery entry points answer as `help://` topics
   with replacement rows and JSON refusal documents.
   Consumers, the MCP tools included, move to the new names before the cut (BACK-2071).

**After 1.0.** 1.0 freezes names, exit codes and the JSON envelope. These follow it,
with semantic depth leading:

- **Deeper semantic analysis across languages.** Precision oracles and richer answers for
  Rung-4 element views (`--view boundary|effects|flow|exits`, BACK-2203), stronger
  cross-file `calls` target identity and false-positive attribution (BACK-2073, BACK-2611),
  and raising `surface`, `contracts`, `imports`, and `check` beyond Python (BACK-2079,
  BACK-1095).
- **A smaller core and a public adapter framework.** The hosting-operations adapters move
  to a separate `reveal-ops` package installed through pip entry points, with a "write your
  own adapter" guide and one contract test every adapter passes (BACK-2162, BACK-2165).
  Until then they ship in the default install, noted as moving and outside the 1.0 freeze.
- **Shared parses.** Commands share their requested parses instead of repeating them
  (BACK-1889, BACK-1885).

Not on this list: new adapters, new languages and new flags, which wait until the work
above lands.

---

## What changes for users

### One name per question

| Question | Use | Replaces |
|---|---|---|
| Where do I start? | `reveal overview DIR` | retired `architecture` alias |
| Who calls this, what does it call? | `reveal calls DIR --callers F` / `--callees F --depth N [--detail full]` | `trace`, `trace://`, `?root=`, `?target=` |
| Who imports this, what does it import? | `reveal imports DIR --importers [FILE]`, `--external`, `--circular`, `--unused` | `depends://`, `deps`, `calls ?modules` |
| Per-file size, complexity, churn, provenance | `reveal metrics DIR`, `--view provenance` | `stats://`, `classify://`, file `hotspots` (retiring at 1.0) |
| Rule findings, including only what a diff changed | `reveal check PATH`, `--changed RANGE` | `--check`, `review`, `health` on code |
| How honest is the test suite? | `reveal patches DIR --view pressure` | `testability` |
| Find elements by name | `--name PATTERN` | `--search` |

`overview` provides a compact project map in text and JSON; `overview --against REF`
compares a tracked ref with the live working tree. Follow its drill-down commands
for detailed quality, complexity, import relationships and history.

Element views use one option: `reveal PATH ELEMENT --view
boundary|effects|flow|exits`. The first renames have shipped: `--deps` is replaced by
`--inputs`, `--mutations`/`--writes` by `--outputs`, and `--calls` by `--callsites`. Each
old flag keeps working with a note until the cut, and a view is checked in every
language before it absorbs a flag.

### How a name retires

- **Now:** the old spelling still works and prints one line naming its replacement. The
  retired-names table in `reveal/cli/invocation.py` is the one list; `reveal --adapters` and
  this page follow it.
- **At the cut release:** every old spelling exits 2 with its replacement named. The
  CHANGELOG entry for that release carries the full old-to-new table, generated from the
  same list. There is one breaking release, not one per change.
- **Hosting-operations adapters** (`cpanel`, `autossl`, `letsencrypt`, the nginx live probes,
  `mysql`, `ssl`, `domain`) ship in 1.0, noted as moving and outside its freeze. They move
  to a separate `reveal-ops` package in a later release, published before core drops them;
  an old scheme then exits 2 and says how to install it. nginx config analysis and its rules stay in core. `python://`
  is retired outright (removed, not moved); `env://` stays.

### Exit codes

One contract for every command: 0 completed, 1 completed with findings when a findings gate
is on, 2 invalid invocation or resource, 3 analysis or output failed or was incomplete.
Incomplete wins over findings. `check` gates on high-severity findings by default; `--fail-on none` reports them without exit 1.

---

## What We've Shipped

The release process adds an entry here for each version; the three most recent are kept.
Everything is in [CHANGELOG.md](CHANGELOG.md), and unreleased work on master is under its
`[Unreleased]` heading.

### v0.136.0 — One spelling: subcommands and flags; whole elements; MCP `reveal_run`; fewer silent answers

- ✅ Every analysis command is a subcommand whose options are flags, now including `codex`, `xlsx`, `sqlite`, `env`, `diff` and `help`; an old spelling still answers, with one note naming its replacement, until 1.0 (BACK-2716, 2598, 2626).
- ✅ Reading a function or class brings its doc comment, `const f = () => ...` reads with its name, and a markdown section says where it sits in the document (BACK-2836, 2837, 2838).
- ✅ MCP gains `reveal_run`, which runs a command line as the CLI does, and `reveal.api.query` takes the same command and options (BACK-2710, 2717).
- ✅ Options an answer does not read, invalid values and targets that match nothing exit 2 instead of being ignored (BACK-2656, 2873, 2690).
- ✅ Secret environment values are always redacted; the Python option that returned them unredacted is removed (BACK-2752).
- ⚠️ Scripts that read `calls` JSON line keys, relied on ignored options, or parsed bare `reveal` output need "Check your scripts first" in CHANGELOG.md.

### v0.135.0 — One option vocabulary per noun, unusable config fails the request, recovered parses are incomplete everywhere

- ✅ Every declared noun takes the same options on its subcommand, URI and Python API (`--limit/--offset`, `--sort`, `--where`, `--match`, `--detail`, `--view`, `on|off` switches); an unknown key, flag or field exits 2 naming what the noun takes (BACK-2621, 2654, 2655).
- ✅ A config that cannot be found, read or validated fails the request (exit 2 or 3) instead of a defaults-built answer with a warning (BACK-2677).
- ✅ A file read only through parser recovery is one `parse_recovered` warning on every noun and makes the answer incomplete (exit 3); `check` names its lost evidence in `meta.warnings`, and a rule module that does not load makes it incomplete (BACK-2664, 2682, 2668).
- ✅ One answer on every transport: an MCP JSON answer is exactly the CLI's JSON, and a `--stdin` line answers and exits as the direct command (BACK-2659, 2325).
- ✅ `git://` commit times carry their UTC offset; `metrics` gains `--view hotspots` and `--where` (BACK-2643).
- ⚠️ Scripts that passed unknown keys, relied on a broken config being ignored, matched `partial_parse`/`parse_degraded`, or parsed `git://` dates without a zone need the changes under "Behavior changes" in CHANGELOG.md.

### v0.134.0 — Exit 2 for "not there", exit 3 for incomplete, accurate imports for Kotlin, Scala, Java, Go and Rust

- ✅ Commands agree on exit codes: `2` means the path, element, topic or request is not there or cannot be answered, `3` means the answer is incomplete, including an unreadable file under `--grep` (BACK-2528, 2527, 2492, 2533).
- ✅ Function nesting depth reads one lower in every language; `check`'s I002 reports one finding per file in a cycle, and I005 and D001 stop flagging correct Rust and cross-function code (BACK-2490, 2491, 2156).
- ✅ Import analysis is more accurate: Java full-package resolution and Maven modules, Kotlin and Scala names and packages, Go `go.work` and `replace` modules, Rust workspace crates and one-segment `use`, GDScript project roots (BACK-1712, 2549, 2557, 2552, 2562, 2155).
- ✅ `calls ?callees=` no longer credits an external call (`json.loads`) to a same-named project function, and `?callers=` names every definition of an ambiguous name (BACK-2553, 2479).
- ✅ A fresh install reads Zig correctly on `tree-sitter-language-pack` 1.25.0, and an outline that comes back empty says so instead of printing a bare header (BACK-2540, 2541).
- ⚠️ reveal needs Python 3.11 or newer, `python://` is removed, and scripts that tested for exit 1 on a missing path or relied on the old nesting depth need the changes under "Behavior changes" in CHANGELOG.md.

## Validation

*Supported* ("the command runs on this language") is not *validated* ("we have shown the
answer is right"). A silent false negative, such as a load-bearing module reported with zero
importers, is the failure a reviewer cannot detect, because a wrong answer looks like a
checked one. So each cross-file signal is measured per language against an independent
ground-truth oracle (the real toolchain where one exists, otherwise a from-spec oracle that
shares no code with reveal), on real open-source codebases pinned to exact commits, and every
miss is root-caused. The figures, which signal was measured in which language, and how to
re-run every measurement are in [VALIDATION.md](VALIDATION.md); the pinned corpora are in
`tests/corpus/manifest.yaml`.

---

## Distribution

- **Windows code signing.** pip generates `reveal.exe` unsigned at install time, so machines
  with application control enabled can break on upgrade. Plan: apply to the SignPath
  Foundation for free open-source Authenticode signing, then sign the PyInstaller `--onedir`
  build in GitHub Actions (the build side exists in `windows-binary.yml`) and document it as
  the recommended Windows install. Details:
  [WINDOWS_SIGNING.md](reveal/docs/development/WINDOWS_SIGNING.md).

---

## Scope Test (What Belongs in Reveal)

Reveal exposes **structural data**; the consumer applies **judgment**. Run every proposed feature through this test before filing it. Requests captured during a specific engagement drift toward that engagement's use-case — name and scope by the *data*, not the *verdict*.

A feature belongs in reveal when **all** of these hold:

1. **It reveals data that structurally exists** in the artifact (imports, calls, blame, complexity, cert dates) — not a derived opinion.
2. **It's named after the data, not the consumer's activity.** `imports`, `surface`, `ownership` name data; `audit`, `dd`, `debt-in-dollars` name what the consumer concludes. If the name describes a verdict or a workflow, stop.
3. **It applies no domain or business judgment.** Deterministic, domain-agnostic rules (complexity > N, circular imports, hardcoded-secret patterns) are fine — those are universal code properties. "Is this AI real," "is this a DD red flag," "what's the debt in dollars" are not.
4. **It extends an existing primitive** (`surface` category, `calls://` / `git://` query) where it can, rather than adding a top-level subcommand named after a use-case.
5. **It's a single reveal, not an orchestrated playbook.** Pipes compose; reveal does not run named multi-step sequences on the consumer's behalf.

**Smell words in a proposed name:** *audit, assess, score, grade, verdict, rate, `*-in-dollars`*, or any consumer's process name (`dd`, `onboarding-review`). When you see them, the feature is usually a *consumer* of reveal's output and belongs in that consumer's tooling. Reframe to the data primitive it would have to read, and ship that instead.

This is the positive form of the list below.

---

## Explicitly Not Planned

These violate reveal's mission ("reveal reveals, doesn't modify") or fail the [Scope Test](#scope-test-what-belongs-in-reveal):

| Feature | Why Not |
|---------|---------|
| `--fix` auto-fix | Mission violation. Use Ruff/Black for formatting/fixes. |
| `reveal dd` & other consumer-workflow composites | Named after a consumer's process, not the data; orchestrates a named multi-step playbook. Reveal composes via pipes. Due diligence is a recipe over the core commands (`help://examples/due-diligence`), each step one question answered by one command. Decision: BACK-384. |
| `reveal debt --rate N` / debt-in-dollars scoring | A business opinion (dollar rate) layered on structural metrics. The inputs (`metrics`, `check`, `imports --circular`, `overview`) are JSON-exportable; compute the valuation in the consumer's script. Decision: BACK-385. |
| Vendor-specific `surface` sub-categories (`ai-provider`, `agent-framework`, etc.) | A curated vendor list names the *vendor identity*, not the *coupling type* — breaking the pattern of every other category (`network`, `db`, `sdk`, `env`). The data is already in `surface --kind sdk`; the list would be stale the week a new framework ships. Use `reveal surface . --kind sdk \| grep -E 'openai\|anthropic\|litellm'`. Decision: BACK-381/382. |
| A `--no-fail` flag on every command | Exit policy is one contract: `--fail-on none` reports findings without failing where a command gates on findings, and `\|\| true` is the Unix idiom elsewhere. |
| `calls ?uncalled` dead-code lists | Retiring: bare-name matching cannot reach useful precision across languages. Use `--callers NAME` for one function and the language's own tools (vulture, knip, staticcheck, rustc's `dead_code`) for the rest. |
| `semantic://` embedding search | Requires ML infrastructure; over-engineered |
| Runtime execution traces (recorded runs) | Wrong domain (debugging tools). `calls --callees F --detail` is a static call-graph narrative, not a runtime trace. |
| `live://` real-time monitoring | Wrong domain (observability tools) |
| `ssh://user@host/adapter://` meta-adapter (SSH proxy mode) | Wrong layer: SSH is a transport, not a resource. Use `ProxyJump` in `~/.ssh/config`. |
| PostgreSQL, Docker and LSP adapters, `--watch` mode | Diminishing returns or other tools do it well (`docker inspect`, IDEs, `watch reveal file.py`). Not before the current focus lands. |
| Parquet/Arrow | Binary formats, not human-readable. Use pandas. |

---

## Languages and adapters

These lists change with every release, so this page does not copy them:
- `reveal help://languages`: every language, with explicit analyzers vs tree-sitter fallback.
- `reveal --adapters` (and `help://adapters`): every URI scheme, with retired ones marked.
- [VALIDATION.md](VALIDATION.md): which signal is measured in which language.

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for how to add analyzers, adapters, or rules. Good
first contributions: language analyzer improvements, pattern detection rules, documentation
and examples. A proposal for a new feature should pass the [Scope Test](#scope-test-what-belongs-in-reveal)
first.
