---
title: Reveal Changelog
type: documentation
category: changelog
date: 2026-02-20
---

# Changelog

All notable changes to reveal will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Releases 0.128.0 through 0.130.0 were condensed on 2026-10-26 to what a user of the tool needs: the original task-by-task entries are in git (`git show 2ca56184:CHANGELOG.md`).

## [Unreleased]

### Removed

- **The retired nouns are removed: `trace`, `depends`, `deps`, `architecture`, `classify`, `stats`, `testability` and `scaffold`.** Each exits 2 naming its replacement, as a command and as a URI scheme, and `help://NAME` and `help://schemas/NAME` refuse the same way. Use `reveal calls PATH --callees FUNC --depth N --detail full`, `reveal imports PATH --importers|--external|--circular|--unused`, `reveal overview PATH`, `reveal metrics PATH [--view provenance]`, `reveal patches PATH --view pressure` or `reveal dev new-adapter` (BACK-2939).
- **`help://adapters`, `reveal help://` and `help://schemas` no longer carry a "Retired adapters" group.** Nothing is left to list there, so `retired_adapters` and the `retired` and `replaced_by` markers are gone from their JSON; the testability pressure guide (`help://testability`) is part of `help://patches` (BACK-2939).
- **`reveal hotspots` and `hotspots://` are removed.** Both exit 2 naming the replacements: `reveal metrics PATH --view hotspots` ranks files (and takes `--fail-on findings`), and `reveal ast PATH --where 'complexity>=10' --sort=-complexity` ranks functions. The `has_test_hint` field, an unmeasured test-name heuristic, has no replacement (BACK-2149).
- **`reveal calls --uncalled` / `?uncalled` and `--type` / `?type=` are removed.** They exit 2: use `--callers NAME` for one function, and your language's own dead-code tool for a project-wide list. Bare-name matching measured too imprecise to list candidates. The `.reveal.yaml` key `adapters.calls.entry_points.decorators`, read only by that answer, no longer has an effect (BACK-2200).
- **The MCP tools `reveal_query`, `reveal_trace` and `reveal_review`, `reveal review` and `api.element(..., element_type=)` are removed** (BACK-2939). The server lists eight tools; `reveal_run` takes every command line the three took (`reveal_run(['calls', PATH, '--callees', 'FUNC'])`, `reveal_run(['check', '--changed', RANGE])`). `reveal review` exits 2 naming `reveal check --changed RANGE` and `reveal diff`. `api.element(PATH, NAME, element_type=KIND)` raises `UnsupportedOverrideError` (a `TypeError`) naming `api.element(PATH, NAME)`.

### Behavior changes

- **`reveal imports PATH --external` and `--unused` read only the files under PATH.** They built the whole project's import graph first: 115 VS Code files took 28 s and now take 1.5 s, with the same rows and exit codes. Their JSON `meta` no longer has `has_cycles`, `cycles_lazy` or `files_failed_outside_target_count`, and its other counts cover PATH's files, so `--unused` no longer lists scripts elsewhere in the project as not analyzed. For cycles use `--circular` or the default listing. Neither counts edges, so both now refuse `--lazy` (exit 2) instead of ignoring it (BACK-2440).
- **Project-local plugins load only when you trust the project.** `.reveal/adapters`, `.reveal/analyzers` and `.reveal/rules` in the directory you run reveal from were imported and run without asking, so `cd`-ing into a clone and running `reveal` executed that clone's code. They now load only when `REVEAL_TRUST_PROJECT_PLUGINS` names the project root (or `all`) or the root is listed in `~/.config/reveal/trusted-projects`; otherwise one `project_plugins_untrusted` warning names the opt-in. Your own `~/.reveal` and XDG plugin directories still load (BACK-1056).
- **`contracts` JSON uses one vocabulary for every language.** `abcs`, `protocols`, `typeddicts` and `basemodels` are now `abstract_classes`, `interfaces`, `typed_dicts` and `models`; the non-Python types that implement or include an interface are `implementers` (they were under `dataclasses`, which now holds only Python dataclasses). A single-language report names its language in `language`, replacing the `_ts_mode`/`_go_mode`/... keys. Update scripts that read the old keys (BACK-1281).
- **`env://` masks every secret name and token the rest of reveal does.** `GITLAB_PAT`, `*_BEARER` names and values such as `glpat-...`, `ghp_...`, `sk-...` printed in clear; they now print `***` (BACK-1622). `AUTHOR` and `AUTHORITY` are still not secrets.
- **`--validate-schema` rejects a bad schema once.** An unknown schema or a rule without `field` and `check` is one JSON error and exit 2, for a file and for `--stdin`, instead of one F005 finding per file (BACK-2291).
- **`surface` names an http route by its handler.** Go routes named the router variable (`r`, `http`) and Sinatra block routes the verb; they now name the handler, or `<anonymous>` when there is none (BACK-3056). Zig functions report `called_by`, so `ast --where callers>0` matches them (BACK-2126). `imports --unused` on a language with no detector says "not checked" instead of `0` (BACK-1781).

- **`reveal --stdin --check --format json` prints one JSON document.** It printed one document per file back to back, which a JSON parser refuses. Each file's result is now under `files`, with the totals and the exit code in `summary` and the rule coverage across the files in `coverage`: the document `--output json=PATH` already wrote. Migrate `jq 'select(...)'` to `jq '.files[] | select(...)'` (BACK-1907, BACK-2260).

- **A text file with no analyzer reads as plain text.** `reveal notes.txt`, `LICENSE` or `README.adoc` exited 2; they now show their lines, with `:N-M` and `--grep` (binary files, `--fallback off` and walks unchanged) (BACK-3027). `api.query('git://F', detail=True)` and `view='log'` are refused, as on the CLI (BACK-2737).

- **`meta.warnings` holds only what happened on this request.** `calls` put five caveats true of every answer (dynamic dispatch is not resolved, ...) in `meta.warnings`, and `patches` its advisory, so a healthy answer never had an empty list. They are now `meta.known_limits` sentences, as `surface`, `markdown` and `git` already did, and the text's Rules line names that field. A script reading these caveats by `code` (W-CALLS-1..4, 7, 8, W-PATCHES-1, W-TESTABILITY-1, 2) reads `meta.known_limits` (BACK-3023).
- **A scan that could read nothing fails; one that read something is incomplete, on every noun.** When lost directories or files left nothing analyzed, `imports`, `metrics` and `patches` answered as if usable, `ast`, `calls`, `markdown` and `pack` failed with no `error` in their JSON, and MCP said `Internal error executing tool`. And `surface`, `contracts` and `calls` failed when the files they did read held nothing to report. Now nothing analyzed fails with `error: Required analysis failed: no required input could be analyzed`, the loss named once (MCP gives that reason); anything analyzed is an incomplete answer. Exit 3 either way (BACK-3019, BACK-3020, BACK-3001).
- **An answer that could not read a directory says so.** `reveal DIR` and `reveal DIR --files` showed an unreadable directory as empty and exited 0; they now name it in an `analysis_incomplete` warning and exit 3, as `--grep` does, and an unreadable `DIR` no longer prints a traceback (BACK-3015). An incomplete `check` carries that warning in JSON too, also under `--exit-zero`; its `meta.warnings` was empty (BACK-3016).
- **A Helm chart's templates are skipped, not read as broken YAML.** Files under a chart's `templates/` (beside `Chart.yaml`, subcharts too) are Go templates, so `reveal check` and `reveal metrics` exited 3 on any repository with a chart. They are now skipped like other files reveal does not analyze (`metrics` counts them as `Helm chart template (N)`), and reading one directly exits 2 saying why (BACK-2902).
- **A file or directory read refuses a control it never reads.** `reveal FILE --limit 5`, `--since`/`--until`, `--desc` or `--asc` with nothing to order, and `reveal DIR --head N` printed "has no effect" and exited 0; each now exits 2 naming what works there (`--head N`/`:N-M`, `--max-entries N`, `reveal git PATH --view history`, `--sort FIELD`). A directory `--sort` takes `name`, `size` or `mtime`, and `--sort=-FIELD` now sorts descending (it was ignored); another field exits 2 (it was ignored too). `reveal FILE --sort=-complexity --limit 5` caps the rows, as `reveal ast` does (BACK-3041).
- **A path read refuses every flag it never reads.** `reveal app.py --links`, `reveal app.py --exclude X`, `reveal DIR --section X`, `reveal DIR --depth 2 --files` and `--head` on an HTML file printed "has no effect" and exited 0; each now exits 2 naming what reads the flag. `reveal DIR --all` and `-q` answer silently when there is nothing to lift or quiet (BACK-3046, BACK-3044).
- **`reveal check --stdin` is the quality check of a list of files; `reveal --stdin --check` exits 2.** `git diff --name-only | reveal --stdin --check` becomes `git diff --name-only | reveal check --stdin` (same report, one JSON document, same exit codes). A list of URIs keeps `reveal --stdin --batch --check`; a URI line on `check --stdin` exits 2 naming it (BACK-3042).
- **Help says how each adapter is asked, and which ones are leaving core.** `help://adapters` and `help://schemas/all` head an analysis-only noun by its command (`## reveal ast`, not `## ast://`, whose request was removed) and count resource URIs and commands apart; every `--discover`/`help://schemas` entry carries `form` (`uri` or `command`). The hosting-ops schemes' group heading and guides say they move to `reveal-ops` after 1.0, outside the 1.0 freeze. `health --help` no longer offers `./src`, and `--agent-help` heads the health line "Resource health" (BACK-3052, BACK-3053).
- **`reveal --stdin --format json` answers a list as one `batch` document; `--stdin --batch` exits 2 naming it.** Any mix of paths, URIs and command lines gives one envelope document (`type` `batch`, `source` `stdin`): each entry is the line's own answer under `data`, with its `exit_code` and an `outcome` (`ok`, `failed` or `not_applicable`); `summary.by_exit` counts the entries per exit code and `overall_exit` is the exit of the command. `--only-failures` keeps the entries that exited non-zero and `--summary` drops them. The JSON used to print one document per line, and `--batch` called its document `batch_check` and left out the envelope. `jq` recipes read `.results[].data` (BACK-3054).
- **`reveal health --stdin` health-checks a list of URIs; `reveal --stdin --batch --check` exits 2 naming it.** `cat hosts.txt | reveal health --stdin` gives one report and `reveal health`'s exit codes (0, 1, 3) for the list, with `--only-failures`, `--summary` and `--expiring-within DAYS`; the JSON adds a `summary` count per verdict over every target. `reveal --stdin --batch` without `--check` still answers a list as one document. Breadcrumbs that suggested the removed `FILE --check` now suggest `reveal check FILE` (BACK-3049).
- **`reveal health` exits 3 for a target it could not reach.** A refused connection or a host that does not resolve (`health mysql://H`, `health ssl://H`) exited 1 as a finding, and `--fail-on none` turned it into 0, though `health --help` promised 3. It is now `unavailable`, exit 3; an expired certificate stays a finding (1). Each JSON entry's `exit_code` is that target's own (0, 1 or 3), not the child check's 2, and its new `severity` (`warning` or `failure`) says how bad a finding is (BACK-3051).
- **Two flags that each pick the answer exit 2 naming both.** `reveal DIR --files --meta`, `--grep X --meta`, `--grep X --files`, `--name X --grep Y` and `reveal FILE --show-ast --grep X` printed "has no effect" (or "ignored") and exited 0 with one answer; each now exits 2: give one. `reveal check --stdin --fail-on none` reads the gate `check` declares (it exited 2 "not supported") (BACK-3047, BACK-3048).
- **`--verbose` on a file, a directory, an element or `check` exits 2.** Every noun and element view has refused it since the cut (it is `--detail full`); these four still said "has no effect" and exited 0. They now exit 2 saying the answer has no detail levels: drop the flag. `reveal check --help` stops listing the removed `--verbose`, `--also-json`, `--no-breadcrumbs` and `--no-gitignore` (BACK-2961).
- **A `--where` value is one filter, compared as typed.** `ast`, `json`, `markdown` and `git` split a value on `&`, so `--where 'title=R&D'` became two filters and matched nothing; and `git` percent-decoded values (`%20` read as a space, `%26` as `&`). Each value is now one filter whose value is the literal text; repeat `--where` to AND. A git filter written with `%20`/`%26` escapes needs the plain characters (BACK-2945). A filter also splits at the first operator in its text: `--where 'n=a>b'` read the field `n=a` and answered nothing, and now compares `n` with `a>b`; `=>`/`=<` still mean `>=`/`<=` (BACK-3009).
- **A refused old spelling says it "was removed", not that it "is deprecated".** Since the cut these spellings exit 2, and "deprecated" read as still working: `metrics --head` now says `metrics --head was removed; use --limit N.`, as removed nouns already did. A replacement that ends in the path `.` no longer gets a second full stop (`use reveal ast .`, not `..`, which named the parent directory). A script matching `is deprecated` in a refusal needs `was removed` (BACK-3008).
- **A removed noun's refusal names your target, and a flag's refusal names the flag.** `reveal stats://src` said `use reveal metrics <path>`; it now says `use reveal metrics src`, shell-quoted when needed (also `trace`, `hotspots`, `testability`, `health` on a code path, `calls --modules`). `reveal calls . --top 5` said `calls ?top=N (--top N) was removed`, naming a URI key nobody typed; it now says `calls --top N was removed`. A URI request still names its URI key (BACK-2971).
- **JSON keys renamed or removed before 1.0 freezes them.** Payload keys are frozen names at 1.0: `calls --sort=-callers` `top` is `shown`, `calls --callees` `_builtins_hidden` is `builtins_hidden`, `pack --against` `since` is `against`, `patches` `query.group` is `query.view`, `patches --view pressure` `tests` is `test_paths` and `_patch_note` `patch_note`; `surface`, `markdown` and `git --view ownership` move `_meta` into `meta`; `claude` drops `_display` (its receipt says `query.match`); `imports` drops `metadata`, a copy of `meta`. Text is unchanged (BACK-2991, BACK-2939, BACK-2996, BACK-3021).
- **The 1.0 cut: every retired spelling exits 2 and names its replacement.** Query-string options (`ast://src?complexity>10`), the analysis-only URI schemes, the element flags (`--boundary` is `--view boundary`) and the folded discovery flags printed a note and answered; each now refuses with that same text. Resource URIs (`git://`, `json://`, `env://`, `help://`, `sqlite://`, `xlsx://`, `claude://`, `codex://`, `diff://`) stay and take their subcommand's flags. Every old spelling and its replacement is in [MIGRATING_TO_1.0.md](MIGRATING_TO_1.0.md). A deprecation after 1.0 answers with a note until 2.0 (BACK-2718).
- **`reveal git://REPO NAME` names flags, not a query string, in its refusal.** The exit-2 message ended `git://<path>[/<subpath>][@<ref>][?<query>]`, a form that exits 2 at 1.0; it now ends `[--view VIEW] [--where EXPR]...`, as `json://` already did, and `help://schemas/git` and the git guide show the same syntax (BACK-2998).
- **`--view boundary` and `--view effects` no longer say "none" without saying what was checked.** A function that starts a process (`subprocess.run`, `os.system`) read `EFFECTS: none`, like a pure function: no kind covers process starts. An empty answer now reads `none of the classified kinds (cache, db, env, file, hard_stop, http, log, sleep) in L3–L4; 1 other call not classified`, and the JSON `meta` carries `effect_kinds` and `unclassified_calls` on every answer. A script matching the old `No classified side effects` text needs the new wording (BACK-2969).
- **`reveal://` exits 2 for a control it does not read, as it already did for `--where`, `--limit` and `--since`.** `reveal reveal://analyzers --kind function` printed the list as if `--kind` had applied, and `--depth`, `--exclude` and `--respect-gitignore off` exited 0 with a "has no effect" note; each now exits 2 with `supported controls: (none)`. Drop the flag, or use `--format`, `--max-items` or `--check` (BACK-2983).
- **`reveal overview PATH --bogus` no longer lists `--no-git` and `--tests` as supported controls.** Both were always refused; `--no-git` now points to `reveal git PATH --view history` (it said `git://`, which retires) (BACK-2977).
- **`reveal:// --head`, `--tail` and `--range` are deprecated; use `--max-items N`.** They print a note now and exit 2 at 1.0. `--max-items N` already cuts each of `reveal://`'s lists (analyzers, adapters, rules) and says how many it left out (BACK-2963).
- **Four JSON `type` values are named after the noun that answers.** `metrics` on a directory answers `metrics_summary` (was `stats_summary`), on a file `metrics_file` (was `stats_file`), `metrics --view provenance` answers `metrics_provenance` (was `classify_report`) and `patches --view pressure` answers `patches_pressure` (was `testability_report`). Only the `type` value changes; a script that tests it needs the new name (BACK-2962).
- **`--exclude` answers that judge who imports or calls something now say files were left unread.** With `--exclude scripts`, a module used only by `scripts/` read as unimported (an entry point, fan-in 0, no callers) with no warning. `imports` (importers, fan-in, entry points, cycles, components), `calls` (callers, caller ranking) and `overview` now carry an `excluded_unread` warning counting the excluded source files and directories, and an empty importer or caller list reads "observed ... may be incomplete". (BACK-2949).
- **`claude://sessions/ --match TERM` and `claude://files/PATH` list only degraded read receipts.** `meta.session_content.sources` held one receipt per scanned session, about 3 MB of JSON for a no-match search over ~9,000 sessions; it now lists only the sessions whose read was degraded, and the new `decisions` field counts every session by decision (`sources_listed` says which). `--detail full` lists every receipt as before; `--detail` summary or raw on these answers exits 2 (BACK-2927).
- **A first-party file's `provenance` is `"first_party"` in every answer, never `null`.** `ast` results, `pack` files and `metrics --view hotspots` entries spelled first party `null` while `metrics --view provenance` and its `summary.by_provenance` keys spelled it `first_party`; all now say `first_party`. A script that tested `provenance == null` (or `is None`) for first-party files needs `== "first_party"`; text output is unchanged (BACK-1776).
- **`calls` JSON no longer puts the view name in `query`.** `reveal calls --callees`, `--rank callers` and the retiring `?modules` answer set `query` to a string (`"callees"`, `"rank_callers"`, ...), although the output contract reserves `query` for a dict of applied filters. The field is gone; read the view from `type` (`calls_callees`, `calls_ranking`, `calls_module_graph`), which every answer already carried. Text and dot output are unchanged (BACK-2791).
- **Reserved envelope fields `query` and `next_steps` now have one JSON type everywhere.** `ast`, `markdown`, `help --match`, `claude` composite/ambiguous lookups and `codex` search now emit `query` as a dict of applied filters (was a string or list), and `overview` now emits `next_steps` as a list of command strings with its `{question, command}` pairs under `drill_down`; text output is unchanged (BACK-2887).
- **`ast` rows name a member by the address that reads it back.** A method or nested type row reads `ColorFormatter.format` (the `reveal FILE Owner.name` address the outline uses) where it printed the bare `format`, also in `--format grep` (`file:145:ColorFormatter.format`); the JSON row gains `qualified_name` and keeps `name`. A script matching the bare name in ast text or grep output needs the new form (BACK-2719).
- **Unusable config values now fail closed across remaining readers.** Invalid `architecture.layers`, `rules`, `health.targets`, `profiles`, `display.breadcrumbs`, or `.reveal/stats-quality.yaml` sections/thresholds now exit 2 naming the file and key (unloadable `.reveal/stats-quality.yaml` exits 3); I003 and `.reveal/stats-quality.yaml` honor `REVEAL_NO_CONFIG=1`, and currently unread keys (`cache`, `extends`, `include`, `imports`, `output`) warn that they are unread instead of claiming their defaults were used (BACK-2681).
- **MCP `reveal_check` and declared `api.query(URI)` answer as the CLI does.** `reveal_check` returns `reveal check`'s text, as `reveal_pack`, `reveal_grep` and `reveal_run` do, and `api.query()` takes the CLI's URI route (BACK-2921).

- **A `claude` or `codex` session search no longer exits 3 over a transcript that cannot match.** A damaged transcript or rollout whose bytes lack the term is not read (`codex --match` byte-scans rollouts in parallel first and records `decision: source-absent`), and a `.jsonl` symlink whose transcript is gone is counted in `meta.session_catalog.dangling_links`, not as a failure. A transcript that cannot be read still exits 3 (BACK-2918, BACK-2924, BACK-2926).
- **`claude://` refuses a `--snippet` or `--key` it cannot honour.** `claude://sessions --match TERM --snippet 5` used 60 (and `abc` 120), exit 0; it now exits 2 naming the range 60..500. `claude://config --key MISSING` printed `not found` and exited 0 with `value: null`; it now exits 2 with `Key not found: MISSING`, as `claude://settings` does, and a key present as `null` prints `null`; `codex://config` drops the quotes its message had (`'Config key not found: X'`) (BACK-2928, BACK-2594, BACK-3037).
- **`tree-sitter-language-pack` requirement is now `>=1.25.0,<=1.29.0`.** Raising the floor from `1.8.1` drops legacy `Node` accessor shims and the `V040` internal rule; raising the ceiling from `1.25.0` adapts Python (`type_parameters`, `docstring`, `except_group_clause`), Rust (nested `attributes`), Java (`modifier` nodes), and SQL grammar updates (`2.0.0+` stays capped until upstream API and stability regressions are resolved) (BACK-2917, BACK-2867, BACK-2904).
- **`reveal help://` no longer lists a removed noun.** From 1.0 a retired noun's help topic exits 2 (`help://trace`, `help://testability`, `help://deps` ...), so the index (text, JSON and `help://schemas`) and the pointers on the patches and subcommand guides stop naming those topics; until then the index is unchanged. (BACK-2968)

- **`reveal DOC.md --related` exits 3 when a related document cannot be read.** A document listed under `related:` that exists but could not be read (permissions, too large) was listed with its error and the answer exited 0, although it was built without that document. It now exits 3, as a directory listing or `--grep` that lost a file does. A related document that does not exist is still listed as missing, exit 0 (BACK-2920).
- **Single-file `reveal check FILE` skips project-wide cycle detection (`I002`) by scope and exits 0 (or 1 on findings) instead of exiting 3 on large repos.** Previously `reveal check ONE_FILE` built a whole-project import graph and exited 3 past the cycle-detection limit; it now discloses the scope skip and directs you to `reveal check <dir>`, `--select I002`, or `reveal imports <dir> --circular`. The directory `REVEAL_I002_CYCLE_LIMIT` default rises from 2,000 to 5,000 source files, matching `D005`/`T006` (BACK-2853).
- **Text that lists a row per file, definition or caller stops at 100 rows, and `--limit N` caps every listing.** `calls --callers`/`--callees` (199 KB for `--callers get`), `metrics`, `metrics --view provenance`, the `imports` and `markdown` listings printed every row; `contracts` prints 25 of each kind. Each says how many it left out; `--limit N` sets the cap, `--limit 0` or `--all` lifts it, and JSON keeps every row unless a cap is given. `--limit` no longer exits 2 on those answers. A script that parses this text needs `--format json` (BACK-2986, BACK-2947, BACK-2988).
- **`calls` now supports the shared `--tests include|exclude` control.** `reveal calls PATH --callers NAME --tests exclude` (and `--callees`) excludes test and support files using the shared `TestLayout` policy (conventional names plus `.reveal.yaml` `test_layout.additional_paths`), matching `imports`, `surface`, and `metrics` (BACK-2919).
- **`calls` rows now print `Owner.method` names matching `ast` rows, and shadowed top-level `ast` rows carry `:START-END` addresses.** `reveal calls --callers` and `--sort=-callers` now print `Owner.method` in text output and carry `caller_qualified_name` / `qualified_name` in JSON (keeping bare `caller`/`name` for compatibility) (BACK-2912). Top-level `ast` functions sharing a name with a method in the same file now carry `:START-END` as `qualified_name` so every row reads back uniquely (BACK-2913).
- **Discovery and `--output typed=PATH` retirement parity.** `--output typed=PATH` now prints the same retirement note as `--format typed`, pathless discovery flags emit a JSON `invalid_request` document at error stage under `--format json`, and `--schema` delegates directly to `help://output` (BACK-1055).
- **`metrics --view hotspots` now ranks code files only and bounds git churn multiplicatively.** Documentation/config files and clean code files with churn alone no longer appear as code hotspots; churn above 20 commits amplifies an existing quality/complexity hotspot score logarithmically up to a 2.5× cap (at 160+ commits) instead of adding an uncapped linear term (BACK-2593).

### Fixed

- **A repeated `reveal calls` no longer re-parses every Java, Go, Rust, C, C# or Kotlin file.** With a warm cache, `calls --callers` on Guava (3,285 files) drops from 13.3 s to 4.1 s; the answer is unchanged (BACK-3063, BACK-3066).
- **The first `reveal calls` or `reveal ast` on a large tree parses files in several processes.** With an empty cache, `calls --callers` drops from 7.6 s to 1.9 s on curl, from 6.0 s to 2.4 s on Celery and from 39 s to 10 s on Guava (3,285 files), with the same answer. Trees under about 125 files still use one process, and `REVEAL_MAX_WORKERS=1` keeps every tree there (BACK-3067, BACK-3069).
- **`reveal imports` on a Maven project resolves faster.** Guava drops from 11.9 s to 7.7 s, with the same answer (BACK-3068).
- **`reveal check DIR --format json` prints the same bytes for the same files.** The parts of a rule's `coverage` `reason` came out in the order worker processes finished, so two identical runs could differ (BACK-3064).
- **`reveal check DIR` uses up to 8 worker processes, not 4.** 9-25% less wall time on five projects with 12 cores, at more total CPU; `REVEAL_MAX_WORKERS` still sets the number (BACK-3065).
- **PowerShell classes are outlined, and Zig and Elixir members are qualified.** A PowerShell 5+ `class` lists as a class with its methods and constructor (`Widget.Describe()`, extractable by that name); a Zig struct method prints `A.m` and an Elixir module function `App.Shop.total` in the default view, as Python's `A.m` does (BACK-2914).
- **Runtime hints name the live spellings.** The `help://capabilities` and `help://languages` pages, the `--varflow` trust caveat and two usage errors no longer suggest the retired `--explain-file`, `--language-info`, `--deps` or `--calls`; the retired-names ratchet now reads the package's printed string literals too, so a stale hint fails it (BACK-3060).
- **`--boundary` INPUTS lose two more false reads.** A qualified path (C++ `std::max`, `FileAccess::READ`; Rust `std::cmp::Ordering::Less`, `Vec::new`) names no local, so none of its segments is listed; `cache[k] = v` in Go, Java, PHP, Kotlin, Rust, C++ and others now lists `cache` as read and written and `k` as read only (BACK-1408).
- **TS/JS decorator arguments report their calls.** `@dec(helper()) class D` is a `<module>` call and a method's `@dec(helper())` is the method's, as in Python (BACK-1844).
- **A `--format json` failure is complete without stderr.** `calls --callers/--callees NAME` with no definition now puts the failure in `meta.errors` (`invalid_request`), as every other refusal does; `reveal FILE NAME` that matches nothing lists `available_elements`, as the URI form did. The one `Error (...)` line stays on stderr (BACK-3025).
- **Honest scope.** `check` text counts files no analyzer reads (BACK-3014); one lost directory is one loss, in your spelling (BACK-3026); a glob in a layer's `paths` exits 2 (BACK-2989); `calls` on a non-source file exits 2 (BACK-2807); an extractor crash is not cached (BACK-2475); a second in-process `main()` reads the edited tree (BACK-2523, BACK-2054).
- **Output controls work.** `--max-items N` cuts text lists of `imports`, `markdown`, `metrics`, `calls`, `contracts` and `claude` (BACK-2689, BACK-2670); `FILE --format grep` prints rows only (BACK-2281); long callee labels print `(...)` (BACK-3003); a retired URI key teaches in either spelling (BACK-2743).
- **`reveal --help` is about a quarter shorter and names `--agent-help` first.** The agents' pointer is above the options; the Display group, `--with-stats` and `--base-path` collapse like the other specialized groups (`help://flags` or `--help-all` lists them), and the long examples moved to the full help (BACK-3030).
- **`reveal help://search --match` answers plain questions.** It needed every word, filler included, on one line of a guide, so "find the direct callers of load in src" found nothing. It now drops filler words, matches word stems (callers finds calls), weighs rare words more, searches each guide by section and the adapter guides and recipe commands too, and ranks a page whose name you typed first; a query with no meaningful word still finds nothing (BACK-3028).
- **Smaller fixes.** `diff git://DIR@REF DIR` compares directories (BACK-2825); `pack --against` sees non-UTF-8 names (BACK-1763); import records gain `lazy` and `loader` (BACK-2091); `reveal git` without pygit2 names the extra in one line (BACK-2320).

- **`pack` no longer leads with `__init__.py` files.** With no `--focus`, `--architecture` or `--since`, a package's `__init__.py` outranked the modules beside it; it now comes after them at an equal score (BACK-2993).
- **An import is not an input.** `--view boundary`, `--inputs` and `--varflow` read every name in an import as an undefined read: a function's own `import subprocess`, the module path (`json`, `xml.etree`), the name behind an alias, a Rust `use` path. An import now binds its names (the alias if any) and reads nothing, in Python, Rust and JS/TS (BACK-2970).
- **A dotted key path reads a nested key, as the help teaches.** `reveal config.json service.mode`, `reveal config.yaml service.limits.cpu` and `reveal pyproject.toml project.version` exited 2, though `--agent-help` lists `key.path` as an element; they now return that key's lines, and a key holding a dot (`"a.b"`) is still read whole first (BACK-3011).
- **`sqlite` opens the file you named, read-only.** A name holding `#` answered as an empty database (exit 0) and created a file named by the text before `#`; `%41` opened another file; `sqlite:////abs/path.db` failed "invalid uri authority" (exit 3). Every path now opens as typed (BACK-2953).
- **`reveal.api.query` names the keywords it takes.** A Python keyword is the flag's words joined by underscores (`api.query('metrics', '.', code_only=True)`). A hyphenated keyword such as `code-only` was refused with a list of command-line flags; the refusal now adds `('code-only' is code_only=)` and lists every control as its keyword (BACK-2959).
- **`help://schemas` pages teach flags, not query strings.** The `calls`, `claude`, `json` and `metrics` answer descriptions still said `?rank=callers`, `builtins=true`, `?callees=X&depth=N`, `/messages?detail=raw`, `?type` and `?tests=`, spellings that exit 2 since the cut; they now say `--sort=-callers`, `--builtins`, `--callees X --depth N`, `--detail raw`, `--view type` and `--tests` (BACK-2995).
- **A subcommand's usage error names the subcommand.** `reveal ast src --limit 1 --limit 2`, `reveal metrics . extra` and their siblings said `Error (ast://): ...`, a URI nobody typed; they now say `Error (reveal ast): ...`, as every other refusal of a subcommand does. A URI request still says `Error (ast://)` (BACK-2957).
- **`reveal reveal:// --max-items N` headers count every analyzer, adapter and rule.** With `--max-items 1` they read `Analyzers (1):` beside a note saying 37 were left out; a header now counts the whole list (BACK-2994).
- **`reveal markdown DIR --view links --limit N` answers.** It printed the cut link graph, then reported an internal consistency error and exited 3; it now exits 0 and says how many documents it left out (BACK-3000).
- **`reveal imports --violations` lists its rows in one order on every run.** The files one module imports were kept in a set, so two runs (or `--limit 0` beside the plain request) could list one importer's violations in a different order; rows are now ordered by importing file, then imported file (BACK-3007).
- **`reveal check`, `health`, `dev` and `offline` refuse an unknown flag with the sentence every noun uses,** `unsupported control '--against'; supported controls: ...`, exit 2, in text and in `--format json`, not argparse's usage block. `check --against RANGE` also names `--changed RANGE`, check's own flag for the files a git range changed; `--agent-help` now says so where it teaches check (BACK-3004).
- **`reveal surface src --view env` names the control it meant.** `view must be one of dir, got 'env'` now continues `; 'env' is a --kind value: use --kind env`, for every noun whose `--view` and `--kind` share a word (BACK-3005).
- **`reveal json data/config.json/service.mode` names the slash spelling.** When a missing key written with dots exists as a slash path, `Key not found: service.mode` continues `; did you mean data/config.json/service/mode`. The path means what it did (BACK-3006).
- **Common first guesses name the command that works.** `reveal callers NAME [PATH]` (and `usages`, `callees`), `reveal grep PATTERN [PATH]` (and `search`) and `--callers`/`--callees` on a file or directory read failed as "not found" or "unrecognized arguments"; they still exit 2, and now say `use: reveal calls PATH --callers NAME` or `reveal PATH --grep PATTERN`, also in the JSON error document (BACK-2990).
- **`reveal help calls`, `imports`, `overview`, `patches` and `contracts` are titled by the noun,** not by the `calls://`-style scheme that retires at 1.0; their opening lines and examples use `reveal NOUN PATH` (BACK-2992).
- **Element views take `--max-items` and `--max-snippet-chars`.** `reveal FILE NAME --view boundary --max-items 3` (and `effects`, `flow`, `exits`) exited 2 "unsupported control", although these output budgets apply on every answer; it now answers as without them, exit 0, with the one-line note that the view does not use them (BACK-2984).
- **`reveal health` answers `source_type: "runtime"`.** Its JSON said `"multi"`, a value the output contract does not define; a script that read it needs `"runtime"` (BACK-2979).
- **`reveal imports PATH --external` keeps its test-path rule behind the `Rules:` pointer,** as the other `imports` views do; `--detail full` prints it, and a basis that departs from the project default (no project boundary, a declared `test_layout`) still prints (BACK-2981).
- **`imports` text no longer suggests retired spellings.** A single-file scan said `use imports://dir/` and `--circular` said `add &detail=full`; they name the directory form and `--detail full` (BACK-2947).
- **`api.query('json://FILE', view='keys')` answers.** Any `view=` keyword on a `json://` URI (`keys`, `length`, `schema`, `type`, `flatten`, `gron`) raised `AnalysisFailedError: Adapter returned an invalid required answer envelope`; it now returns what `api.query('json', 'FILE', view='keys')` and `reveal json://FILE --view keys` do (BACK-2985).
- **`reveal check` refuses a request as every command does.** A missing path, a URI, an unusable `--changed` range or an unknown `--profile` printed nothing on stdout under `--format json`; it is now the `invalid_request` document, exit 2 as before, and the text line reads `Error (reveal check): ...` (BACK-2980).
- **`reveal health TARGET --all` checks the target you name** and then the ones `.reveal.yaml` lists; it dropped the named one and checked only the detected source directory. `reveal health` with no target names the resources it takes (BACK-2982).
- **`--provenance` works on path reads.** With `--format json`, `reveal FILE` put the `execution` block inside `structure`, and an element read, a directory, `--files` and `--grep` left it out without saying so; it is now the answer's top-level `execution` on each (BACK-2976).
- **`api.query(NOUN, ...)` accepts a setting given twice with equal values** (`limit=[1, 1]`), as `--limit 1 --limit 1` already did; different values still raise (BACK-2975).
- **Two suggested commands run as printed.** `patches --head`'s replacement note names `--limit N` (it also named `--top`, which itself retires), and the example `reveal calls PATH` prints without a question quotes a path with spaces (BACK-2973, BACK-2974).
- **`reveal health metrics://PATH` prints the same replacement note as every other analysis URI** (`use reveal metrics PATH`); it said nothing, although the spelling retires at 1.0 (BACK-2955).
- **MCP `reveal_nav` refuses a `flag_value` given without `flag`.** It was ignored and the view answered as if it had been read (BACK-2956).
- **`reveal imports FILE --importers --exclude DIR` now honours `DIR` anywhere in the project.** The patterns were applied from the file's own directory, so an importer in a sibling tree stayed listed while `reveal imports . --importers FILE` left it out. A pattern that would hide the named file itself is still applied from its directory (BACK-2954).
- **`reveal ast`, `reveal overview` and the other noun commands now check for updates.** Only the path, URI and `check` forms did, so someone using the noun commands was never told a newer version exists. The check is the same: at most once a day, on stderr, off with `REVEAL_NO_UPDATE_CHECK=1` or `reveal offline --disable-update-check` (BACK-2951).
- **`reveal patches --limit`/`--min` refuse values that only round to a whole number.** `1.0000000000000000001` and `3e0` were accepted and large integers lost precision; they now exit 2, and `2.0` is still read (BACK-2942).
- **One unreadable directory no longer costs the whole `imports` answer.** On Python 3.11 and 3.12, an import pointing into it made `imports`, `deps`, `overview` and `depends://` print a raw `[Errno 13]` with no results, in every language; they now answer from what could be read, name the directory and exit 3 (BACK-2946).
- `check` rules and other commands that met an unreadable file or directory printed its absolute host path in the failure text (`PermissionError: [Errno 13] Permission denied: '/home/…'`); they now print the error class and reason only (BACK-2948).
- `imports` rankings, `--importers`, entry points, components and the `overview` map no longer list a file hidden by `--exclude` (naming it directly, as in `imports FILE --importers`, still answers); Python and JavaScript imports of a file hidden by config or `REVEAL_IGNORE` `ignore` now resolve to nothing, as Lua's did, where they resolved from disk (BACK-2704).
- On Python 3.14, `check` B005 reported an import into an unreadable directory as a missing module, telling you to remove a good import; the rule now fails on that file and `check` exits 3, as on earlier Pythons (BACK-2950).
- **`reveal metrics --where` refuses a number field compared with a word** (`lines>x`, `quality=good`) with exit 2, as `ast` does; it answered "Files: 0" (BACK-2943).
- **Help pages, hints and errors teach flags.** Query-string and `--check` forms that 1.0 refuses are gone from the help of the nouns that stay, from `claude` and `calls` next-step hints and from the `check` cycle note; `ast` names `nesting_depth` as typed and `help://rules` says how to list internal rules (BACK-2943).
- **`reveal imports --importers` takes `--limit N`,** as `depends://?top=N` capped its lists; the total is kept and the cut is disclosed (BACK-2944).
- **`reveal overview --against REF --limit 0` reports its centroid population as `top_n: 0`** ("all functions" in text), not `1000000000` (BACK-2944).
- **Replacement notes no longer promise "the same answer" where exit codes differ.** `stats://`, `classify://` and `depends://` say the replacement exits 3 on a partial scan, and `trace` says `calls` resolves across the project (BACK-2944).
- **`reveal imports` states what `depends://` and `deps://` stated about a short answer.** Every view now prints the Rails/Django/Laravel autoloading warning, and `--importers` says when an in-project import did not resolve, no project marker was found, Ruby relies on autoloading, or a Swift list is module-level. JSON carries them in `meta.warnings`, exit codes are unchanged, and an empty list under them no longer reads "No importers found." (BACK-2944).
- **A constructor reads as its own unit on every route.** In Java, C#, Swift and Kotlin, `reveal FILE :N` on a constructor's line printed the whole class and the outline's own address was not found; a Kotlin secondary `constructor(...)` was missing from the outline and is now `Box.constructor`. A line inside a C++ `class`, TypeScript `abstract class`, Java/C# `record`, Go struct or Ruby `class` reads that class; operators, Dart getters/setters and JS generators read by line and by `Owner.name`; `:N --scope` on a multi-line Dart signature spans its body (BACK-2933).
- **Invalid `REVEAL_*` integer tuning knobs now disclose a `config_env_invalid` warning instead of falling back silently.** `REVEAL_MAX_WORKERS`, `REVEAL_IMPORTS_CACHE_MAX_FILES`, `REVEAL_I002_MAX_FILES`, `REVEAL_I002_CYCLE_LIMIT`, `REVEAL_D005_MAX_FILES`, `REVEAL_T006_MAX_FILES`, and `REVEAL_STRUCTURE_CACHE_MAX_FILES` now share one reader that records a `config_env_invalid` warning once per invocation on non-integer or out-of-range values (BACK-2930).
- **Unsupported-file errors omit the misleading `fallback_enabled: True` context line, and `cpanel`/`mysql`/`nginx`/`office` error records no longer embed host paths from `OSError`.** `AnalyzerNotFoundError` now prints `fallback_enabled: False` only when `--fallback off` actually suppressed fallback (BACK-2901), and 9 `OSError` handlers caught via module-level exception tuples now format messages with `failure_message()` (BACK-2923).
- **`ssl:// --expiring-within` refuses non-day values with exit 2.** Invalid values such as `--expiring-within abc` or `-5` previously fell back silently to the 30-day default warning threshold; both flag and URI forms now exit 2 naming the bad value (BACK-2929).
- **`ast` now counts analyzed files with no definitions as scanned.** A valid code file containing only comments or constants previously reported `total_files: 0` / `Files scanned: 0`; it now counts as scanned in both text and JSON (BACK-2894).
- **Unread-control refusals and depth-control error messages are now accurate and consistent.** Unread-control messages omit retired/flag-only controls and say `this answer reads no controls` instead of `(none)` (BACK-2699); `--nesting-depth 0` no longer cites legacy structural flags, `surface --dir-depth -1` says `non-negative integer`, and `effects --transitive --format json` now records `meta.depth` (BACK-2794).
- **Dead parallel grep workers no longer print a duplicate `WARNING` on stderr.** Callers already report lost files in `meta.warnings`, so `grep_files` logs worker loss at `DEBUG` instead of polluting JSON stderr (BACK-2754).
- **Warm `imports` and `calls --callers` queries skip redundant root walks and full-index re-keying.** Validated host-request `imports` memo hits now return without re-walking the directory tree or re-fingerprinting every file, and `find_callers` resolves import bindings lazily for the queried BFS keys instead of re-keying every record in the callers index (BACK-2579).
- **Java, Kotlin, and Scala imports now record their bound simple name (and alias).** `import java.util.Optional`, Kotlin `import a.b.Foo as Bar`, and Scala `import a.b.{X, Y => Z}` populate `imported_names` (wildcards `*`/`_` stay unbound), allowing `calls` import bindings to classify external JVM calls such as `Optional.empty()` as external instead of matching project-local methods by bare name (BACK-2568).
- **Rust `imports` now resolves module paths through each Cargo target's `mod` declaration tree instead of filesystem convention.** `#[path = "..."]` modules (including opposite `#[cfg]` alternatives), inline `mod x { }` blocks, repeated `super::super::` paths, and module-level `pub use` re-exports resolve to their declared files, raising the pinned Rust recall/precision gates to 100%/100% on both Meilisearch (2,268/2,268 edges, 0 false edges) and ripgrep (177/177 edges) (BACK-2560).
- **D001 no longer flags identical methods across separate Java enum-constant bodies, Java anonymous classes, or Kotlin object expressions as duplicates.** Function structure records carry `owner_body_line` for methods inside unnamed class bodies so D001 scopes each unnamed body separately while still catching duplicates within the same body (BACK-2495).
- **A removed spelling on one `--stdin` line no longer ends the run.** With `--batch` or `--check`, a line such as `python://` stopped the whole run: `--batch` printed nothing and the lines after it were never answered. That line now answers as it does alone (exit 2, naming what to use instead) and the remaining lines are answered (BACK-2810).
- **A plain directory diff names a file it could not analyze.** `reveal diff DIR_A DIR_B` with a file whose analyzer failed (an invalid notebook or workbook) or that cannot be read names it in an `analysis_failed` warning, compares the other files and exits 3, as git directory sides already did; it dropped the file without a word, or answered an unreadable file with no comparison at all. An element diff across two directories (`reveal diff D1 D2/NAME`) names such a file and exits 3 too (BACK-2680, BACK-2910).
- **Stderr notes from the API are in `meta.warnings`.** An element view (`reveal f.py NAME --view boundary --format json`, and the other views) on a name defined twice gives an `ambiguous_element` entry listing each definition's address, and `api.query('surface', DIR, top=3)` an `unused_flag` entry for `--top`, which caps only the text; `api.query`'s URI form names an unread `?respect_gitignore=` as an `unused_query_param`, as the CLI does. `api.element` and `api.query` print nothing on the caller's stderr (BACK-2826, BACK-2742).
- **`calls` (Python) reports a decorator argument's call once,** under the decorated function; it also listed `<module>` at the same line (BACK-2782).
- **A chained call written over several lines is named on one line** without its comments in `calls`, `ast` and outlines (`l.map(f).filter`); the name carried the source's newlines and `//` comments (BACK-1489).
- **`calls` warm and cold walkers avoid redundant AST parses and upward tree-sitter `.parent` climbs.** `build_class_attribute_aliases` pre-filters Python files before `ast.parse` (BACK-2915), and `range_calls`, `_declared_names`, and Python import symbol extraction carry decorator/parent context downward instead of climbing `.parent` to the root (BACK-2916).
- **`reveal codex UUID` reads a sub-agent thread** (it exited 2 "Session not found"); a prefix matches sub-agent threads only when no user thread does, and the session list counts the ones it leaves out (`hidden_subagent_threads`) (BACK-1952).
- **Cross-session search reads only the transcripts that can hold the term.** `reveal claude://sessions/ --match TERM` and `reveal claude://files/PATH` byte-scan the transcripts in parallel and decode only those sessions: a rare term over 9,000 sessions took about two minutes, since every record was parsed in one process. Matches are unchanged; the JSON marks each skipped session `source-absent`, a session a dead scan worker lost is a `worker_lost` warning, and `REVEAL_MAX_WORKERS=1` scans serially (BACK-2918).
- **`--since`/`--until` with a time zone on `claude` and `codex`** (`2026-05-10T17:00:00+05:00`) name that instant, as on git; the zone was ignored. A space-separated time no longer admits the whole day, and `claude history --since` with a time keeps later prompts of that day (BACK-2757).

- **Error text no longer carries the absolute host path of an unreadable file.** `--related`, the Claude and Codex readers, `ssl://`, `letsencrypt://`, AutoSSL logs, the cPanel nginx audit, `--stdin --check`, a config that fails to load, help guides and a declared noun's unreadable target printed `[Errno 13] Permission denied: '/abs/path'`; they now give the cause alone (`PermissionError: Permission denied`), and a declared noun names the file as you spelled it. The guard also catches `str()`, `repr()`, `.format()` and `%` spellings (BACK-2920).
- **The JSON failure lists of `claude` and `codex` answers give the cause without the host path.** `meta.session_catalog` of `claude://sessions`, Claude session lookup, Claude installation and Codex configuration reads, and Codex session lists, lookups, goals and `codex://info` listed `[Errno 13] Permission denied: '/abs/path'` as a failure's `message`; it is now `Permission denied`, and the path stays in the `source` field (BACK-2925).
- **An unknown URI scheme under `--format json` prints an `invalid_request` JSON document** (`reveal bogus://x --format json`), exit 2; it previously printed nothing on stdout (BACK-2808).
- **Plain `reveal --help` hides retired flags, and declared subcommand `--help` lists the noun's own options before compact `Shared options`.** Retired flags (`--also-json`, `--no-breadcrumbs`, `--no-fallback`, `--no-gitignore`, `--verbose`, `--hotspots`) and `--format typed` stay parseable and listed in `--help-all` until 1.0, while each subcommand's `--help` now puts its own controls first followed by one-line shared options (BACK-2931).
- **`reveal pack` no longer promotes test-support or deeply nested `app.py`/`main.py` files as project entry points.** Files under `tests/`, `contrib/`, `testing/`, `fixtures/`, `examples/`, or `vendor/` no longer claim the entry-point bonus, and convention entry-point names only get the full root bonus at depth `<= 2`, keeping core high-fan-in modules ahead of test helpers (BACK-2907).
- **`reveal claude session/NAME` and `reveal claude sessions` with `--base-path` on a symlinked session directory now see sibling transcripts.** When a session directory links `conversation.jsonl` into a multi-transcript project directory, reading the session emits the same `other_transcripts` disclosure as the default layout and session listings date the session by its newest sibling transcript (BACK-2869).
- **Every answer-declaring control now publishes canonical `ParamSpec.examples` backed by an applied-backstop test.** All 133 answer-declaring controls across declared nouns now include executable examples in `help://schemas`, and a rich-fixture applied backstop verifies each canonical control changes the rendered answer when applied (BACK-2695).
- **Capability × language tiers (`gated` / `measured` / `structure-only`) are now generated from one live table and reported in `meta.capability_tier`.** `reveal.capabilities.capability_tier_table()` derives each language's tier across `ast`, `imports`, `calls`, `surface`, `contracts`, `patches`, and `check` from the live registries, attaches `meta.capability_tier` (reporting the weakest tier in scope) to `calls`, `imports`, `surface`, `contracts`, and `patches` JSON answers, and drives `scripts/generate_scorecard.py` (BACK-1900).
- **Surviving MCP tools (`reveal_pack`, `reveal_health`, `reveal_grep`) now route through the single CLI argv owner (`_run_command`).** Removes duplicated argument-namespace construction so those MCP tools match `reveal_run` and the CLI byte-for-byte (BACK-2921).
- **Hints, schemas and refusals no longer teach what fails.** `help://schemas/NOUN` lists a refused control as "Removed: use ...", no example (`--top 20` exited 2; BACK-3018); a refused URI request that is itself invalid says why, not a replacement that also exits 2 (BACK-2999); a path with a space or `&` stays one shell word in suggested commands (BACK-2978); a markdown file refused a control names its own reads (BACK-3010); a URI request's usage lists its noun's formats (BACK-2972); `imports --importers` says "at least N" when a directory was unreadable (BACK-2952); `help://schemas/claude` and the session-search footer stop naming the removed `--range`/`--head` (BACK-3036).
- **Refusals and `reveal --help` name what works now.** Two modes given together say "give one of --callers, --callees, --sort", not `calls`' removed `root`/`modules` (BACK-3038); `reveal FILE --kind function` adds "use reveal ast PATH --kind function" (BACK-3039); `reveal --help` stops listing the removed `--search` and describing `--head`, `--limit`, `--sort` and `--check` as they worked before the cut (BACK-3040).
- **`reveal FILE NAME` on a file whose parse recovered around a syntax error says so when the name is not found.** The miss said only "Element not found", though the name may be in the part the parse lost; it now prints the recovery line the outline prints, and its JSON carries `meta.parse_recovered: true` (BACK-3059).
- **`reveal claude://sessions/ --match TERM` run inside Claude Code marks the session you are in.** Your own prompt holds the term, so that session was listed like any other; its rows now say `(this session)` and carry `current_session: true` (BACK-2088).
- **`reveal README.rst` lists the document's sections, and `reveal README.rst Install` reads one.** A `.rst` file was plain text; it now has headings with levels (in the order adornment styles first appear), `--outline` nests them, and a section reads by its title, subsections included. Its JSON `type` is `rst` (BACK-2901).
- **`reveal calls PATH --callers NAME` follows JS/TS default imports.** After `import Btn from './Button'`, `Btn()` and `<Btn />` are callers of `Button` (the name `export default function Button`, `class` or `export default Button;` binds); they were missed. A caller that renders a name through one spelling and calls it through the other keeps both lines (BACK-1821).

## [0.136.0] - 2026-12-07

The last step before 1.0. Old spellings keep working with a note naming the replacement; 1.0 turns those notes into errors. If you run reveal from scripts or CI, read "Check your scripts first" below.

- **One spelling:** every analysis command is a subcommand whose options are flags (`reveal calls src --callers main`), now including `codex`, `xlsx`, `sqlite`, `env`, `diff` and `help`.
- **Whole elements:** reading a function or class brings its doc comment, `const f = () => ...` reads with its name, and a markdown section says where it sits in the document.
- **Agents and Python:** MCP gains `reveal_run`, which runs a command line as the CLI does, and `reveal.api.query` takes the same command and options.
- **Fewer silent answers:** many options reveal used to ignore, invalid values and targets that match nothing now exit 2.

### Security

- `reveal.api.query('env://', show_secrets=True)` returned secret environment values unredacted. `show_secrets` is removed without a deprecation period and raises `UnsupportedOverrideError`, `env://?show_secrets=1` exits 2, and `raw_value` is always `null` (BACK-2752).

### Behavior changes

#### Check your scripts first

- `calls` JSON renames its line keys: `line`, `caller_line` and `callee_line` become `caller_def_line` and `callee_def_line`, with the call sites in `call_lines`.
- `imports --limit` outside a ranking, `calls --limit` on a callers or callees walk, and other options an answer does not read now exit 2; they were ignored.
- `metrics` `summary.avg_quality_score` and `summary.avg_complexity` are `null` when nothing was measured; they were `0`.
- `REVEAL_CONFIG` naming a missing file exits 2 and an unparseable config exits 3; both answered from the defaults.
- A failed SQLite integrity check exits 1 (was 2), and an invalid file under `json:// --check` exits 3 (was 1).
- `diff` exits 3 when a compared file did not fully parse; it exited 0.
- `reveal FILE ELEMENT` starts at the comment above the declaration, so JSON `line_start` moves up.
- Bare `reveal` prints a short help screen, not the `--discover` JSON.
- In Python, `api.element` raises on a missing element instead of returning `None`.
- `pack --since REF` with a ref that does not resolve (a shallow CI clone without the base branch) exits 2; it exited 0 with an ordinary pack.
- An empty `check --select` (an unset variable) exits 2; it ran every rule.
- Long options must be spelled in full: `--lim` for `--limit` now exits 2.
- In the `scope.languages` JSON of `overview`, `check` and `surface`, `.tsx` files are `TSX`, no longer a second `TypeScript` row.
- `help://schemas` JSON moves the retired schemes out of `available_adapters` into `retired_adapters`.

#### One spelling: subcommands and flags (old spellings note until 1.0)

- `reveal check --config FILE` leaves `check --help` and now notes `REVEAL_CONFIG=FILE reveal check`: check never read the file, so a script passing it got the default configuration and still does until 1.0 (BACK-2885).
- The discovery flags fold into `help://` and note their replacement until 1.0: `--adapters`, `--discover`, `--languages`/`--list-supported`, `--language-info`, `--rules`, `--explain`, `--profiles`, `--schema`, `--list-schemas`, `--explain-file`/`--capabilities`, `--help-all` and `--format typed` (`--typed --format json`). Each answers as before, JSON answers carry the note in `meta.warnings`, and `--help` no longer lists them. `--rules --all` and `--adapters --all` are now two requests: `help://rules` and `help://rules --where internal=true` (the internal rows alone). `help://adapters` rows gain `internal` (BACK-1055).
- A URI request to an analysis-only scheme (`calls://`, `ast://`, `imports://`, `markdown://`, `metrics://`, `overview://`, `patches://`, `surface://`, `contracts://`, `pack://`) or with a query string answers with one note naming its replacement in the caller's form: `reveal calls src --callers main`, `reveal_run([...])` on MCP, `api.query("calls", "src", callers="main")`. The subcommand form prints nothing (BACK-2716, BACK-2797).
- A resource URI with a query string whose target is a plain path names the subcommand in its note: `json://data.json?schema` says `use reveal json data.json --view schema`; git, sqlite and xlsx alike. A URI that names more than a path keeps it (`git://app.py@main --view history`) (BACK-2734).
- A retired spelling's note (stderr and JSON `replacement`) names only the flag form: `calls ?top=5` says `use --limit N; 0 is uncapped` (it said `use ?limit=N (--limit N)`); a script matching the old text needs the new wording. `reveal stats PATH` (and `classify`, `depends`) names its replacement; `api.query('python://')` names its removal (BACK-2716, BACK-2803, BACK-2800).
- The import counting rule (`edge_rule.text`, the `Rule:` line) of `imports`, `overview`, `pack` and `depends://` names the flag form: `(--lazy exclude)`, `other views: --lazy include, --lazy only`, edges of unknown scope `retained by --lazy include and --lazy exclude`, and `overview takes no --lazy; the same counts by view: reveal imports PATH --lazy include|exclude|only` (it taught `&lazy=` and `imports://`). JSON `edge_rule.lazy_source` for a given view is `--lazy MODE` (was `&lazy=MODE`); `imports`' scan-cap warning says `raise --scan-limit N or narrow --root` (BACK-2852).
- `reveal metrics` on a directory that analyzed no file (empty, gitignored, no analyzer, or `--where` kept none) prints `Quality: n/a (no files)` and `Complexity: n/a (no functions)`, and its JSON `summary.avg_quality_score` and `summary.avg_complexity` are `null`; they were `0.0/100` and `0`, the worst score with nothing measured. Files that declare no function give `avg_complexity: null` too. A script doing arithmetic on them must handle null (BACK-2850).
- A failed request's error line names the spelling typed: `reveal metrics nope` prints `Error (reveal metrics): Path not found` (it printed `Error (metrics://)`, the retiring form, on every declared subcommand); the URI form keeps `Error (metrics://)`. A script matching the label on stderr needs the new text (BACK-2749).
- A flag after a command's URI binds as on its subcommand (`reveal ast://src --offset 1`); a flag and a URI key with different values, or a main-parser flag the command does not take, exit 2 naming them. `--head`/`--tail`/`--range` answer alike on both forms: where they slice rows they note `--limit`/`--offset`, elsewhere they exit 2; two together exit 2 (BACK-2673, BACK-2709).
- Claude's `--type`, `--name` and `--search`, and `--check` (`--lint`) on Claude, Git and JSON, note their replacement; `reveal json://bad.json --check` on an invalid file exits 3, not 1. Hotspots and Testability take `--limit N` as their cap, `top` noting it (BACK-2673).
- `overview --limit N` caps each map section as `--top N` did, and `--limit 0` is uncapped (it showed no graph rows); with `--against REF` the compared population is four times the limit. `--top` notes `--limit` (beside a different `--limit` it exits 2); `--imports off` replaces `--no-imports` (BACK-2622).
- `patches --view target|test|file` replaces `--group`, `--suppress on|off` replaces `--no-suppress`, `--limit N` caps each pressure hotspot list (`--top` is its old word), and pressure minimums are `--where 'patches>=N'` / `'categories>=N'` (default 3), replacing `--min-patches`/`--min-categories`. `--test-paths PATHS` names the pressure report's test roots, so `--tests` is the shared `include|exclude` policy (`--tests PATHS` notes it) (BACK-2625, BACK-2774).
- `contracts --implementations on|off` replaces `--no-implementations`, `--implementations-limit N` replaces `--impls N` (BACK-2624). `surface`: `--kind` replaces `--type`, `--tests exclude` replaces `--source-only`, `--view dir` replaces `--by dir`, `--dir-depth N` replaces `--depth N` (now exit 2 without the rollup); `--limit N` caps each category, `--all` is `--limit 0`, and the text-only `--top N` exits 2 beside them (BACK-2623).
- `markdown`: `--view links|lint` replace `--link-graph`/`--lint`, `--view aggregate --field F` replaces `--aggregate F`, `--match` replaces `--body-contains` and `--columns` replaces `?fields=`; two different selections exit 2 (the first won). `--where` uses the shared filter parser: equality and `*` case-insensitive, `*` matches anywhere; `--explain` without `--match`, `--backlinks DOC` naming no document and `aggregate` without `--field` exit 2 (BACK-2614).
- `reveal codex [RESOURCE]` is a subcommand (`reveal codex sessions --match auth`, `reveal codex UUID --view last`), also through `api.query` and MCP; list answers take `--limit`/`--offset`. Options take the shared names: `--where 'session~=TEXT'` (was `?filter=`), `--match`, `--detail full` (was `?full`), `--view` for `last`, `tokens`, `goal` and path views; a path view beside another view, `?last=false` and `?tokens=0` exit 2 (BACK-2598, BACK-2618).
- `reveal xlsx FILE`, `reveal sqlite DB[/TABLE]`, `reveal env [NAME]` and `reveal diff LEFT RIGHT[/ELEMENT]` are subcommands answering as their URIs. xlsx options are flags (`--sheet`, `--cells` for `?range=`, `--match` for `?search=`, `--limit` where 0 and `--all` give every row, `--formulas on|off`, `--format csv`; two views, an unknown or repeated key exit 2). sqlite's integrity check is `--view health` and gates on findings (exit 1; it was 2; `--fail-on none` reports with 0; unreadable exits 3, not a database 2; both were 1); keys it never reads exit 2. env and diff take no options but diff's `--exclude`; a missing diff side or an unset variable exits 2 (BACK-2626, BACK-2753, BACK-2214).
- To compare one element, write `reveal diff A B/NAME` (or `diff://A:B/NAME`), for files, directories and git trees. The two-argument form `diff://A:B NAME` still answers, with a note (BACK-2812, BACK-2813, BACK-2817, BACK-2823).
- Git: `?type=VIEW` is `--view VIEW`, `?no_merges`/`--no-merges` is `--merges off` (ownership too), `?raw=1` is `--detail raw`, `--view log` is `--view history` and `--detail summary` is `--detail normal`. The legacy aggregate `limit` (ownership, bucketed history) is `--scan-limit N`. Blame's `--ignore` splits into `--ignore-commits SHA` and `--auto-ignore on|off`. Spellings that agree are one setting; ones that disagree, or two different `since`/`until` dates, exit 2 (BACK-2616, BACK-2733).
- JSON's bare `?schema`, `?flatten`, `?gron`, `?type`, `?keys`, `?length` are spellings of `--view`; `?gron&data-only` notes `--view flatten --detail raw`, and `data-only` with another view exits 2 (BACK-2725). `ast`: `show=` notes `--view`, `--where type=`/`'depth>N'` the fields `kind`/`nesting_depth`, and `--view calls` and the `calls`/`callee_of` fields `reveal calls PATH --callers NAME` (BACK-2613).
- Help search: `reveal help --match TERM` (repeat to require every term) with `--limit N`, and `reveal help [TOPIC]` is a subcommand; `?search=`, `--search`, `?top=` and `help://search/TERM` note it. `reveal calls --detail full|normal` takes a level; a valueless `--detail` notes it and other values exit 2 (BACK-2773, BACK-2787, BACK-2798, BACK-2774).
- An unsupported control's refusal names the command's current controls by flag and leaves out retired ones (each still answers with its own note): `reveal calls src --bogus` lists `--callers, --callees, --depth, ...` and says `Use --callers NAME` (it listed `callers, ..., uncalled, modules, external` and said `Use callers=NAME`); fields read `--where 'FIELD OP VALUE'`. The text is the same from `api.query` and MCP; a script matching it needs the new wording (BACK-2855).
- `reveal COMMAND --help` lists only current flags; replaced ones still work with their note and are listed by `help://schemas/COMMAND`. `--max-items`, `--max-snippet-chars` and `--breadcrumbs` keep answering on every command (BACK-2755, BACK-2744).
- `reveal pack PATH --against REF` names the git ref whose changed files rank first, as on the other ref comparisons; `--since REF` (a time window everywhere else), `pack://?since=` and `api.query('pack', ..., since=)` answer as before with a note naming it. pack's `--since` errors now start `--against:`; the JSON keys (`since`, `meta.since`) and the MCP `reveal_pack` argument are unchanged (BACK-2871).
- The MCP tools `reveal_query`, `reveal_trace` and `reveal_review` answer as before with a note naming their `reveal_run` form (in `meta.warnings` on a JSON answer) until 1.0; the server instructions and guides teach `reveal_run` (BACK-2872).
- `reveal check --rules` and `reveal check --explain CODE` answer as before with a note naming `reveal help://rules` and `reveal help://rules/CODE`, and `check --help` no longer lists them; the `help://rules` listing now shows each rule's `Files:` and `Verified:` lines. The I001 and I005 file patterns are listed in one order on every run (they differed between identical runs) (BACK-2874, BACK-2870).

#### Requests reveal cannot honour exit 2

- `reveal check` and `reveal health` answer a usage error under `--format json` (an unknown flag, a bad value, a retired spelling), and `check` an unusable or unreadable config, with the invalid-request document of their result type, exit codes unchanged; they printed nothing on stdout (BACK-2808).
- An option the selected answer does not read exits 2 before any analysis, on every command and form, naming the answers that read it (it answered exit 0 with a note or none); the API raises `UnreadControlError` (a `RequestValidationError`). Most likely to meet: `imports --limit` outside `--sort=-fan-in`; `calls --limit` on a walk; git `sort`/`limit`/`offset` on content, blame and diff; markdown result controls on links and lint; metrics `top`/`churn`/`since` outside hotspots; Claude `contains`/`full`/`raw` and Codex `filter` beside `search` outside the answers that read them (BACK-2656).
- Where only the data can tell (JSON `sort`/`limit`/`where` on a non-list value, metrics `since` without git history, a decline such as `patches://pkg?limit=0` with no tests) the answer stays exit 0 with one `control_unread_by_data` warning. `--all` lifts only the selected answer's cap; an option another leaves unread (`since` with `churn off`) exits 2 naming both. Typed keywords on `deps://`, `hotspots://`, `pack://`, `patches://`, `testability://` bind as their URI keys (BACK-2656, BACK-2696).
- Element views take one spelling, `reveal FILE ELEMENT --view boundary|effects|flow|exits`: flow selectors are `--kind if|loop|try`, structural depth `--nesting-depth`, `--depth` the 1..5 hops of `--transitive`; the old flags (`--boundary`, `--flow[=SEL]`, `--sideeffects`, `--ifmap`, ...) note their `--view` form. JSON `meta.flag` names the view (`effects`, with `meta.mode` `ordinary|loops|state`) (BACK-2627, BACK-2796).
- Element views exit 2 naming what was searched instead of an empty view: a request matching nothing, a file they cannot analyze (Markdown, data, config), two views, a modifier the view does not read, a directory, `--scope`/`--around` without a line, `--format grep|typed`. `--callsites --range A-B` selects the range. Path reads exit 2 for an invalid `--head`/`--tail`/`--range`/`--limit`, and `reveal DIR` that could not read a file exits 3 naming it (it exited 0); in JSON a flag the read did not use is an `unused_flag` warning, not a stderr note (BACK-2627, BACK-2599, BACK-2325).
- A refused path read in `--format json` answers the invalid-request document, not empty stdout; a named pipe, an invalid `--grep` pattern and a flag for another kind of file exit 2, not 1. A value flag missing its value before `--format json` answers the same document (BACK-2756, BACK-2765, BACK-2325, BACK-2627, BACK-2763).
- A `--where` field the command does not have exits 2 naming the fields on git, metrics, claude and patches (AST, JSON, Markdown keep the warning). An empty match term (`--match ''`, `?search=`, `?filter=`, `session~=`) exits 2. A depth outside 1..5 exits 2 (it clamped). A long option must be spelled in full (no `--lim`; on a URI `--no-git` meant `--no-gitignore`) (BACK-2731, BACK-2736, BACK-2793, BACK-2705).
- An option repeated with an equal value, or an equal `where`/`match`/`exclude` term, is one setting; different values exit 2. Whole-number options refuse true/false (`git://repo?limit`). `--all` and `--limit 0` are one setting, `--all` with another cap exits 2. `?verbose=false` is no longer a given option (BACK-2715, BACK-2727, BACK-2729).
- `--since`/`--until` take one form on claude, codex, git and metrics: `today`, `YYYY`, `YYYY-MM`, `YYYY-MM-DD` or `YYYY-MM-DDTHH:MM[:SS]` with optional zone; anything else exits 2 (it answered no rows or all). `git --since today` finds today's commits. `git --view history --bucket day` exits 2 naming `week`, `month` (it exited 3). `imports` `root` with `scope=path` exits 2 (it warned) (BACK-2728, BACK-2724, BACK-2697).
- `?exclude=PATTERN` excludes paths from the scan on every directory-scanning command (`calls`, `imports`, `surface`, `contracts`, `patches` exited 2); an empty pattern exits 2; on `ast://`/`markdown://` a bare `?exclude=V` stays the field filter with a note. git `merges=0` drops merges on every view (BACK-2730, BACK-2656).
- `help://`, `reveal://`, `diff://` and the retired `stats://` refuse an unknown key, flag or keyword with exit 2, `reveal reveal://NAME` for a missing section exits 2 naming the sections, and `codex://` exits 2 for an unknown resource, view, suffix, skill or plugin; several of these exited 1. `REVEAL_CONFIG` naming no file exits 2 on every path read, an unparseable config exits 3; `REVEAL_NO_CONFIG=1` skips config (BACK-2694, BACK-2767, BACK-2768, BACK-2761, BACK-2700, BACK-2756).
- `reveal pack PATH --since REF` exits 2 for a ref that names no commit (`Cannot resolve ref: main`, as in a shallow clone without the base branch) and outside a Git repository, and 3 when Git cannot compare it (no merge base); it exited 0 with `Changed files: 0` and an ordinary pack. JSON no longer carries `meta.since_error` (BACK-2857).
- Values that were accepted and misread now exit 2: an unknown or empty `check --severity` (it warned or used `medium`), a `pack --budget` that is not `N`, `N-lines` or `N-tokens` (`abc` packed the 2000-token default, `-5` nothing), and empty `pack --against`/`--focus`, `ast --reveal-type=` and `markdown --backlinks=`, which answered as if not given (BACK-2873, BACK-2882).
- An empty rule selection (`check --select ,` or `--select=`, also on `health`, `FILE --check` and MCP `reveal_check`) exits 2; it ran every rule, so a script passing an unset variable now fails instead. An empty `--ignore` still ignores nothing (BACK-2886).
- `reveal diff a.py` with one side, and a pair with an empty side (`diff://a.py:`), exit 2 saying `diff requires two sides: reveal diff LEFT RIGHT`; the empty side compared `a.py` with the whole current directory at exit 0 (BACK-2897).
- A negative `--max-items`, `--max-snippet-chars`, `--max-entries`, `--dir-limit`, `--related-depth`, `--related-limit`, `check --limit` or directory `--depth` exits 2; `--max-items -1` dropped the last row of each list (BACK-2883).

#### Failures, exit codes and output

- `reveal FILE ELEMENT` includes the comment block directly above the declaration, so its text, `--head`/`--tail`/`--range` over an element and JSON `line_start` start earlier than before; `decl_line` is the declaration. The block (Go `//`, Rust `///` and `#[attributes]`, `/** */`, C# `///`, Python `#` and others) ends at a blank line (BACK-2836).
- `reveal FILE ELEMENT` on a file that failed to parse exits 3 naming the error (it said "not found", exit 2), and on a file that is not its type (a `.docx` that is not a zip) exits 2; MCP path tools answer a parse failure as a tool error naming the cause, and an unreadable file as `cannot read F: Permission denied` (BACK-2775, BACK-2762, BACK-2325).
- Each `--stdin --batch` entry carries `exit_code`, its URI's exit alone, and the batch exits with the highest (a failed `stats://` or `nginx://` answer counts 1, not 2). A `--stdin` line starting with a command or URI answers as `reveal LINE` plus the batch's options (it was skipped as a missing file); a line flag conflicting with a batch option exits 2 for that line (BACK-2660, BACK-2707).
- `codex://` memories, rules, skills, plugins and pipeline: a missing directory or database is an empty answer; unreadable or malformed input exits 3 keeping what was read; the pipeline opens its database read-only. Claude and Codex name an unreadable workspace entry's cause without the host path (BACK-2618).
- `calls` records name each line one way: callers say `caller_def_line` (was `line`) with `call_lines`; callees edges `caller_def_line`/`callee_def_line` with `call_lines` (JSX: `reference_lines`). Text rows lead with the first call line; `<module>`'s line is 1 (BACK-2714, BACK-2781).
- `imports`, `metrics`, `overview --against`, `patches`, `pack`, `surface`, `ast`, git and element-view text print their counting rules and caveats as one `Rules: --format json (...)` line naming the JSON fields that hold them; git ownership drops its unmeasured `_meta.confidence: "high"`. `imports` says which scanned languages have unmeasured counts (BACK-2685, BACK-2599, BACK-2613, BACK-2616, BACK-2623).
- A value outside an option's choices lists them in plain words (`imports --sort` printed a Python tuple), and imports' sort refusal names `--sort=-fan-in` (BACK-2828).
- A missing JSON key says `Key not found: K` (it said `'Key not found: K'`) on every transport (BACK-2790).
- `diff` with a git side naming a ref or path that is not there exits 2 with `Cannot resolve ref: feature` or `Path not found in main: PATH`, as `reveal git FILE@REF` answers it; it exited 1 with `Git error: 'feature'` or `Failed to resolve git:// adapter URI: ...` (BACK-2824).
- `reveal diff` exits 3 and names the file in a `parse_recovered` warning (per side) when a compared file has syntax tree-sitter could not read, and when a git directory side cannot analyze a file (binary files such as workbooks are now read byte for byte there, where every git side skipped them); it exited 0 and said nothing, though `ast` over the same tree exited 3, so a broken file read as "no change". The elements that survived are still compared (BACK-2680).
- Bare `reveal` (and MCP `reveal_run([])`) prints the `--agent-help` screen; it printed the whole `--discover` JSON, about 67 KB. A script that read that JSON uses `reveal help://adapters --format json` (BACK-2879).

#### Python API

- `api.analyze(PATH, **flags)` returns what `reveal PATH --format json` prints (directories too; it raised `ValueError`), and `api.element(PATH, NAME, **flags)` what `reveal PATH NAME` prints; both raise as `api.query(COMMAND, ...)` does (a miss `ElementNotFoundError`; it returned `None`). `element_type=` still works until 1.0, with a note, and still returns `None` on a miss. `api.query(URI)` runs the command's request checks, matches the CLI on `verbose=True`, echoes `source` as spelled, answers `env://NAME`, `help://TOPIC` and `diff://L:R/ELEMENT` (diff notes in `meta.warnings`) (BACK-2325, BACK-2768, BACK-2627, BACK-2622, BACK-2720, BACK-2716, BACK-2626, BACK-2764).
- The URI is judged before typed overrides, so an override cannot hide an invalid request (`metrics://P?top=3` with `top=None` raises); a typed `None` is the default. `element_name=` on a command raises `RequestValidationError` naming the URI form (plugins and undeclared adapters unchanged). `params=` keys the command does not declare raise `UnsupportedOverrideError`, and a core command's `get_structure()` takes no keywords (`TypeError`). At 1.0, retired spellings raise `RequestValidationError` (BACK-2779, BACK-2687, BACK-2772, BACK-2214).

### Added

- New `help://` pages answer what the discovery flags answer: `help://rules/CODE` (`--explain`), `help://profiles` (`--profiles`), `help://languages/LANG` (`--language-info`), `help://capabilities/PATH` (`--explain-file`, and `--capabilities` under `--format json`) and `help://flags` (`--help-all`); a name or path that matches nothing exits 2. `help://schema` generates its built-in front-matter schema table from the schema files and lists them in JSON. The flags answer as before (BACK-1055).
- `reveal.api.query(COMMAND, TARGET, **keywords)` asks a command as its subcommand does: `api.query('calls', 'src', callers='main')` returns what `reveal calls src --callers main --format json` prints. An exit-2 request raises `RequestValidationError` (a missing path `PathNotFoundError`), a failed analysis its cause or `AnalysisFailedError`, a decline returns its `applicable: false` document; a command's URI form does the same (BACK-2717, BACK-2788, BACK-2789, BACK-2792).
- MCP `reveal_run(args)` runs any command line, one list item per word, answered as the CLI answers it (JSON mode: its JSON exactly); exit 2 is a tool error naming what the command accepts, a failed analysis (exit 3) a tool error in reveal's words; `--stdin`, `--copy`, `--output`, `dev` and `offline` are refused; `reveal_query(uri)` retires at 1.0. `reveal_nav` runs `reveal PATH ELEMENT` with typed `view`, `kind`, `depth`, `nesting_depth`, `range`. `reveal-mcp` serves `help://agent` as a resource (BACK-2710, BACK-2786, BACK-2627, BACK-1055).
- `reveal calls PATH --callers NAME --format dot` and `reveal imports PATH --importers --format dot` draw the Graphviz graph and exit 2 on views with none (BACK-2722).
- `reveal --agent-help` prints one screen of at most 150 lines built from the command list (the command model, path reads, one runnable line per command, options, exit codes); the old hand-written sections moved to `reveal help agent/full`, and a missing guide file no longer makes it exit 1. `reveal help quick` lists commands from first look to detail (BACK-1055, BACK-2819).
- The README, guides, AGENT_HELP, `help://quick`, recipes, MCP instructions, `--help`, help pages and printed hints teach `reveal COMMAND PATH --flags` (`reveal_run([...])` on MCP), keeping a URI where it names more than a path (`git://src/app.py@abc1234`); `help://schemas/NAME` lists no retired scheme, `help://python` names its removal (BACK-2726, BACK-2616, BACK-2614, BACK-2713, BACK-2769, BACK-2804, BACK-2771, BACK-2860).
- `help://schemas` lists the retired schemes (`deps`, `stats`, `hotspots`, ...) under their own heading with the command that replaces each, and `help://schemas/index` prints that command instead of the retiring syntax; JSON `retired_adapters` holds them, so `available_adapters` no longer includes them (BACK-2811).
- `help://imports` and `help://metrics` (examples, workflows, notes, and their `/full` guides' tables, CI snippets and prose), the adapter-authoring, help-system and adapter-consistency guides and the `xlsx` syntax line teach flags; the consistency guide no longer tells adapter authors that options belong in the URI query string, and the calls guide's `<module>` examples are `reveal calls src --callees '<module>'` (BACK-2815, BACK-2814).

### Fixed

- First-run rough edges: `reveal dev new-rule` wrote a rule file that did not parse (BACK-2889); every doc link on the PyPI page was dead (BACK-2890); `markdown --columns` with a name no document has was ignored, and now warns `unknown_column` (BACK-2891); `overview` listed `.ts` and `.tsx` both as `TypeScript`, and `.tsx` is now `TSX`, also in JSON `scope.languages` (BACK-2892); a code file with no definitions was called an unsupported file type (BACK-2893).
- `check --help` and the `help://schemas` pages no longer cite internal ticket numbers or a maintainer's own directory, and `reveal --agent-help` and every `reveal help TOPIC` guide start with their text, not an HTML `<!-- Source: ... -->` comment; JSON still names the guide's file in `file` (BACK-1894, BACK-2899).
- `reveal calls src/` with no question names the flags to add (`--callers NAME`, `--callees NAME`, `--sort=-callers`) and a `reveal calls src --callers NAME` example; it listed the retired `callers=<name> (or target=<name>) ... uncalled or modules` and a `calls://` example (BACK-2896).
- `stats://` and `classify://` note each query option with its replacement (`stats://src?min_lines=3` also says `use --where 'lines>=N'`); the scheme's note alone said `reveal metrics <path> (the same answer)` and dropped the filter (BACK-2898).
- `reveal pack --content` reads the structure of a Markdown or HTML key file (a `--focus` match, an `api/` README); it printed `structure analysis failed: AttributeError ...`, and JSON returned the file's content empty at exit 0 (BACK-2675).
- MCP no longer answers "Internal error executing tool" when `calls` found nothing and a file did not fully parse, or when `overview --against` names a missing ref or cannot compare: the error says why, in JSON mode as the CLI's document. `api.query` raises with the same sentence for `calls` (BACK-2878).
- `reveal check` names findings that meet `--fail-on` but are hidden by `--severity`: `--severity critical` over a high finding printed "No issues found" and exited 1. Text says `No findings shown` with the count, JSON adds a `findings_hidden` warning; exit codes are unchanged (BACK-2880).
- `reveal overview --against` without the git extra says to run `pip install "reveal-cli[git]"` instead of `No module named 'pygit2'` (BACK-2881).
- `reveal claude sessions` (and `claude://sessions?search=` and `claude://files/`) with no Claude Code data, or a `--base-path` that does not exist, says `No Claude Code session data: <path> does not exist` and exits 2; it printed a raw `[Errno 2]` and exited 3, and MCP answered "Internal error". An existing store that cannot be read still exits 3 (BACK-2884).
- `reveal-mcp` says a package is not installed only when `mcp` or `pydantic` is absent, and names which; any other import failure (a shadowed or broken dependency) shows its own error instead of telling you to reinstall (BACK-2868).
- `reveal surface` marks a Python env read whose key is not a literal: `os.getenv(key)` reads `key  m.py:6  [computed key: variable name unknown]` (JSON `computed_key: true`); it listed `key` as it lists a variable of that name (BACK-2858).
- A `reveal pack` that computed no graph signal says so in its text (`Ranked by file name and recency only; --architecture ranks by import fan-in, --focus PATTERN by graph relevance`) instead of pointing at a JSON field (BACK-2859).
- Element views find Elixir functions by name: `reveal x.ex process_order --view flow` exited 2 "could not find function or method" on a function `reveal x.ex process_order` read. Elixir views remain untested and say so (BACK-2747).
- `reveal surface` filesystem writes: Python counts `open(p, 'w+')`, `'wt'`, `'r+'`, `os.mkdir`, `os.makedirs` and `Path.mkdir`, and no longer counts `.write()` on an `aiohttp` response, `telnetlib.Telnet`, a socket or an in-memory buffer; PHP counts `fopen($path, 'w')`; expect higher counts where directories are created (BACK-2290, BACK-2266, BACK-2865).
- `reveal surface` reads Java and Kotlin names written with their package (`java.lang.System.getenv`, `java.nio.file.Files.write`) (BACK-2866).
- `reveal git --where 'date>=today'` means today, as `--since today` does; it matched nothing (BACK-2758).
- `reveal pack --since` counts as `Changed files` the ones it can pack and names the other changed paths apart (JSON `changed_files_not_candidates`); deleted and non-packable paths were counted (BACK-2294).
- Elixir `calls` no longer lists a function as calling itself because of its own `def` head, nor a field read (`order.id`) as a call (BACK-2107).
- A `calls://` URI answer's JSON no longer carries the internal `_query_format` key (BACK-2723).
- `reveal --discover --format text` and `reveal --help-all --format json` say the format has no effect (BACK-2821).
- `reveal surface` reads PHP double-quoted literals: `getenv("X")` and `$_ENV["X"]` answered "No external surfaces detected", `fopen($f, "w")` with a literal path was no write, and a Symfony `#[Route("/x", methods: ["POST"])]` read as `ANY ?` (BACK-2861).
- `reveal surface` counts a C# BCL call written with its namespace (`System.Environment.GetEnvironmentVariable`, `System.IO.File.WriteAllText`, `System.Diagnostics.Process.Start`, `new System.IO.StreamWriter`, `global::` too); only the short spelling counted (BACK-2864).
- The effects view classifies Elixir (`File.*`, `System` env, HTTPoison/Req/Tesla/Finch/:httpc, a `Repo` module's Ecto calls, `Logger`, sleeps, `System.halt`) and no longer reads a `def rename(a)` head as a file effect; a function doing `File.write!` answered "No classified side effects" (BACK-2863).
- `Module.function` addresses an Elixir definition (`reveal x.ex Shop.process_order`, views too), as the outline's hint teaches, and `reveal x.rb User.valid?` / `User.save!` read a Ruby predicate or bang method by that address; each exited 2 (BACK-2862).
- An empty `XDG_DATA_HOME` or `XDG_CACHE_HOME` (`XDG_DATA_HOME=`) falls back to `~/.local/share` / `~/.cache`, as the XDG spec says; reveal wrote its one-time hint files into the current directory (BACK-2766).
- `reveal DIR` lists an `.xlsx`/`.docx` with its size and type (`b.xlsx (4.7 KB, Excel Spreadsheet)`; JSON `size`, `language`) instead of a bare name and `"error": "KeyError: 'lines'"` (BACK-2783).
- The `AST parse failed` warning that `reveal metrics bad.py` (and `check`) prints on stderr for a Python syntax error names the file relative to where reveal runs, as the answer does; it printed the absolute host path (BACK-2846).
- `reveal imports PATH --importers FILE` says how many importers sit outside the requested path (`Importers of a.py: 28 (22 under celery, 6 outside it)`; JSON `count_under_path`, `count_outside_path`), and the importers views' rule says their rows are importers from anywhere under the scan root; it said "rows are files under the requested path" beside `../` rows. Who counts is unchanged (BACK-2778).
- `reveal diff DIR_A DIR_B` (also git trees) names every file both sides analyzed whose text differs although no reported change is in it (a body edit below the change thresholds, a module-level constant): `1 file(s) differ ... in nothing diff:// compares (...): pkg/m.py`, JSON `meta.warnings[].files`. It said "No structural changes detected" with no caveat, as only a single-file pair warned (BACK-2854).
- `calls --callers` reports two callers sharing a name in one file (Go's `NewCounterVec` and `Factory.NewCounterVec`, overloads) as two records, identified by file, name and `caller_def_line`; it merged them (BACK-2840).
- Function values read whole: `reveal f.ts g` on `const g = () => 2` printed `() => 2;` without the name, and class-field arrows, object members, `module.exports.x = function`, wrappers, `export`, `declare` and Lua `local f = function` lost their binding. `:N`, `@N` and `--scope` find them, and `--scope`/`--outline` list function expressions and closures (BACK-2837, BACK-2841, BACK-2842, BACK-2843).
- A markdown section read names where it sits: the header reads `doc.md:11-13 | Guide::Upgrade::Notes` and JSON gains `heading_path`; `reveal doc.md 'Upgrade::Notes'` selects by it, and `:17 --scope` lists the enclosing sections and the command that reads the innermost (BACK-2838, BACK-2839).
- xlsx `sheets_with_matches` counts every match's sheet, not only the shown ones, and `api.query('xlsx', ...)` binds its keywords. `markdown --sort FIELD` sorts by front matter without `--columns`; markdown text names its filter as flags, prints one orphan count, and no longer prints "Failed to read /abs/path" in JSON mode (BACK-2626, BACK-2614, BACK-2599).
- The daily "Update available" notice prints on stderr, so `--format json` output parses (BACK-2738). The `overview` comparison applies `exclude` on every transport (BACK-2693). `--respect-gitignore off` is judged like `--exclude`: it says it has no effect only where the answer never walks (BACK-2721).
- `ast` exits 2 where it guessed: an unknown or empty `--view`, list controls beside `--view`/`--reveal-type`, an option with no value, a `--reveal-type NAME` found nowhere; `api.query` raises `RequestValidationError` for an invalid filter value; ast text rows keep the answer's order (BACK-2613).
- Git: `FILE@REF --view diff` exits 3 when `git diff` fails (it printed "no changes"); two different refs exit 2; targets that match nothing (an element on a directory, an unknown element, a path no commit touched) exit 2 naming what was searched (BACK-2616, BACK-2690).
- The docs, help and MCP instructions quote no token-savings figure (3.9-15x and 10x to 100x on some adapter pages did not reproduce); `help://benchmarks` explains right-sized context and how to measure it on your own code (BACK-1618).
- MCP gives a parse failure of a file you named in reveal's own words (`json://` of malformed JSON, `metrics FILE`) instead of "Internal error executing tool", and `metrics` of an unreadable file names the path as typed, not absolute, on every transport (BACK-2831, BACK-2777).
- `--where 'message!~=x'` (the not-contains operator mistyped; read as a field named `message!`) exits 2 and names `!~` and `!=` on every command instead of answering none, and git `--where 'content!=x'` / `content!~x` exit 2 saying content takes only `=` or `~=`, instead of answering every commit under a false "not a field of a commit" warning or none (BACK-2746).
- `reveal imports src --sort -fan-in`, the spelling its usage line shows, exited 2 "argument --sort: expected one argument"; it answers as `--sort=-fan-in` does, as `--sort -FIELD` already did on every other command (BACK-2849).
- `reveal surface main.go --kind mcp`, a category no scanned language has a detector for, declines (exit 0, `applicable: false`, a reason naming the languages that do detect it) on the CLI, `api.query` and MCP; it answered `total: 0` with no warning in JSON, as if the code had no such surface (BACK-2745).
- A directory whose every file `.gitignore` hides says so ("No files left to analyze: N entries hidden by .gitignore (use --respect-gitignore off to show)", JSON `scope_hidden`) on every command that scans one, as `imports`, `overview`, `surface` and `calls` did: `ast`, `contracts`, `metrics`, `pack`, `patches --view pressure` and `diff` (per side) answered zero counts as if the code did not exist, `check` said "No supported files found", and `markdown` printed "Matched: 0 of 0 files" (markdown's other views too). A directory that `--exclude` or `REVEAL_IGNORE` (or config `ignore:`) empties is named the same way, with its cause (BACK-2834, BACK-2848, BACK-2851).

## [0.135.0] - 2026-11-18

Read "Behavior changes" first. Every declared noun now takes one vocabulary of options on its subcommand, its URI and `reveal.api.query` (`--limit/--offset`, `--sort`, `--where`, `--match`, `--detail`, `--view`, switches as `on|off`); old spellings still answer with a note until 1.0, and an unknown key, flag or field now exits 2 instead of being ignored. Configuration that cannot be used fails the request instead of answering from the defaults. A file read only through parser recovery is one `parse_recovered` warning on every noun, `check` included, and the answer is incomplete (exit 3). MCP, `--stdin` and the Python API now answer exactly as the CLI does.

### Behavior changes

- Config that cannot be used fails the request instead of answering from the defaults: `REVEAL_CONFIG` naming no file exits 2 on every noun; a config file that cannot be read or parsed exits 3 on every noun that reads configuration (every walk reads `ignore`); a schema-invalid value (`ignore: 5`) or a non-integer `REVEAL_C901_THRESHOLD` exits 2 naming the file or variable and key, on the nouns that read it. Each was a warning over a defaults-built answer, exit 0, so a broken `.reveal.yaml` walked the trees it hid. `reveal://config` lists `invalid_values`; the library raises `ConfigValidationError` or `ConfigLoadError` (BACK-2677).

- Every declared noun takes one vocabulary on its subcommand, its URI and `reveal.api.query` alike: `--limit/--offset`, `--sort`, `--where`, `--match`, `--detail`, `--view`, `--since/--until`, and switches as `on|off` (`--agent-help` lists the rules under "How options work"). Old spellings still answer until 1.0 with a note naming the replacement, and `reveal.api.query` now notes them as the CLI does. The entries below are the changes a script can see (BACK-2621, BACK-2654, BACK-2655).

- An unknown URI key, an unknown subcommand flag, an explicit `--since`/`--until` on a noun without dates, and a bare key or `where` term on a field Claude, Git or Metrics records do not have now exit 2 naming the controls and fields the noun takes; they were warnings with exit 0, or argparse errors. Markdown, JSON and AST, whose fields come from the data, still warn, as one `unknown_filter_field` warning in `meta.warnings` (AST's was `unknown_filter_key`, Markdown's was a hint). A typed `api.query` keyword a noun does not take raises `UnsupportedOverrideError`, still a `TypeError` (BACK-2654).

- A setting given two different values now exits 2 naming both, on every noun and form: a global flag against the URI (`ast://src?sort=name --sort complexity` let the URI win), a flag typed twice (`--format json --format text`, `--max-items 3 --max-items 7`), a repeated URI key, a legacy beside a current spelling. Equal values count once; filters such as `--where` and `--match` repeat and combine. Two answers in one request (`?hotspots=true&view=hotspots`, two views, a mode beside a view) also exit 2 naming both (BACK-2654, BACK-2655).

- `--verbose` follows each noun's own detail control. On ast, calls (callers view), codex, contracts, json, markdown, metrics, patches, surface, trace and the Claude session overview it exits 2 naming `--detail` or its levels (it printed a "no effect" note). On Claude it is `--detail full`, so `/messages`, `/message/N` and `/exchanges` JSON carry full content. On overview, architecture, hotspots, testability, deps and pack it is a legacy word with a note, and beside an explicit `--top` it exits 2 (verbose used to win) (BACK-2654).

- `limit=0` (`--limit 0`, `api.query(..., limit=0)`) on `ast://`, `git://`, `json://` and `markdown://` returned an empty page; it now returns every row, as on every other noun, and lifts AST's 200-result and each Git view's default cap. `deps` and `surface` `--top 0` (`?top=0`) now show every entry; they showed none. `--max-items 0` is still the empty output budget; for a count-only answer, page past the end with `offset` (BACK-2654).

- `reveal NOUN PATH --all` now answers as `NOUN://PATH --all` on every declared noun (14 of them exited 2 "unsupported control"); a noun without a cap notes `--all` unused on both forms, and `--all` beside a different `--limit` or `--top` exits 2 naming both. `metrics PATH --all --limit N` now exits 2 as on `ast` and `calls`, and plain `metrics PATH --all` no longer carries a false "no effect" note (BACK-2654).

- `--breadcrumbs`, `--fallback`, `--group`, `--snippets` and `--respect-gitignore` take `on|off`: `--group off` shows every check result, `--respect-gitignore off` includes ignored files, and `--breadcrumbs on` now overrides `REVEAL_BREADCRUMBS=0` and `display.breadcrumbs: false`. `--no-breadcrumbs`, `--no-fallback`, `--no-group`, `--no-snippets` and `--no-gitignore` still work with a note until 1.0, `-q` stays `--breadcrumbs off`, and a legacy and a current spelling with different values exit 2. The `.gitignore` hint and the `scope_hidden` `suggestion` now say `--respect-gitignore off` (BACK-2654).

- A bare `--respect-gitignore` typed before the path (`reveal --respect-gitignore DIR`) now reads DIR as its value and exits 2 teaching `on|off`; it was the default and changed nothing. Put it after the path, write `--respect-gitignore=on`, or drop it (BACK-2654).

- Notes, refusals and conflict errors name a flag as you typed it, short and alias spellings included: `--no-group has no effect`, `-i`, `-v`, `--lint`, `--search`, `--top` against `--limit` (they named the flag's first spelling) (BACK-2654).

- Claude echoes its match terms as a JSON list on every reader, one term included (`term`, `search`, the query receipt's `contains`, `meta.workflow_selection.match`); a script that read a string reads `term[0]`. Text still prints one term as itself (BACK-2654).

- `metrics` (subcommand, `metrics://`, `reveal.api.query`) takes `--view hotspots` (the ranked files as rows, capped by `--limit`), `--where` (repeatable; `min_lines`, `max_complexity` and the other thresholds are its terms), `--churn on|off`, `--merges on|off`, `--detail normal|summary` and `--code-only`; `--hotspots`, the thresholds, `--no-churn`, `no_merges` and `summary_only` still work with a note. `reveal PATH --hotspots` exits 2 and teaches `reveal metrics PATH --view hotspots`; a bad `since` date and a negative `limit`, `offset` or `top` exit 2 naming the problem (BACK-2621).

- With `--format json` (or `--output json=PATH`), a usage error on a declared noun's subcommand or URI and a malformed `--output` spec now answer with the invalid-request JSON document (exit 2, the message also on stderr) instead of argparse's text usage; a malformed spec writes no file (BACK-2654).

- `calls://` (and `reveal calls`) now names every file tree-sitter could read only through error recovery in a `parse_recovered` warning and exits 3, as `ast://` and `metrics://` do; scripts that took exit 0 as a complete call graph will see exit 3 on most C and C++ trees (about 27% of curl's files recover). On such a tree a name with no definition answers empty with exit 3, not exit 2 "not found", because the unread region may hold it (BACK-2658).

- `reveal pack --architecture`, `--focus` and `--content` (and `pack://` with `architecture=`, `focus=` or `content=`) now name a file parsed only through tree-sitter error recovery in a `parse_recovered` warning and exit 3, as `ast://` and `metrics://` do; they exited 0 and mentioned it only in the relevance advisory or the outline text. On most C and C++ trees `pack --architecture` now exits 3; a plain `reveal pack` parses nothing and is unchanged (BACK-2665).

- `reveal pack --architecture` and `--focus` (and `pack://` with `architecture=`/`focus=`) now rank by the import graph even when part of it could not be read (a recovered parse, an unreadable file or directory, a lost worker), naming each loss once in `meta.warnings` with exit 3, as `overview` does. Before, any such loss discarded the whole graph and files were ranked by name heuristics with only a `relevance_warning`, which on C and C++ trees was nearly always (BACK-2666, BACK-2047).

- A file tree-sitter read only through error recovery is now a `parse_recovered` warning on every noun: `imports`, `overview`, `deps`, `depends` and `calls?modules` said `partial_parse`, `metrics`, `hotspots` and `review` said `parse_degraded` (metrics rows now carry `parse_recovered: true`). Scripts matching the old names must match `parse_recovered`. `calls://?modules` and `reveal review` now exit 3 on such a file instead of 0, `hotspots://` names it once, and `metrics://` reports a notebook that is not JSON as `analysis_failed` with the parser's message (BACK-2664).
- `reveal check` now names what it could not check in `meta.warnings`, as the other nouns do: a recovered parse is `parse_recovered`, a file its analyzer could not read is `analysis_failed` with the cause, and a rule that raised is `check_rules_failed` (before, check exited 3 with `meta.warnings` empty and the files only in `files[].detail`). A user or project rule module that fails to import now makes `check` incomplete, exit 3, with a `check_rules_failed` warning (code `rule_module_not_loaded`) beside the `plugin_warning`; before, check printed "No issues found" and exited 0 while that rule checked nothing (BACK-2682, BACK-2668).
- `git://` commit times now end in the UTC offset of the machine running reveal (`Date:   2026-01-03 04:00:00 -0800`, and the same `date` in JSON, blame and diff); before, the host's local time printed with no zone, so it read as off by the host offset. The `date` filter still compares the local clock time, so filters are unchanged; a script that parses `date` as `YYYY-MM-DD HH:MM:SS` must drop the offset or read `timestamp` (BACK-2643).

- A retired spelling's `note: ... is deprecated; use ...` line is no longer printed on stderr beside a `--format json` answer, which already carries it as a `retired_spelling` warning; text answers print it once after the answer instead of before it. A script that read the note from stderr in JSON mode reads `meta.warnings` instead (BACK-2659).

- One answer on every transport. An MCP `reveal_query` JSON answer is now exactly the CLI's JSON, always one content block: stderr text and `[note: ...]` lines are no longer appended after it, which made it unparseable whenever a file failed to parse. Every answer built from partial input (exit 3) says so with one `analysis_incomplete` warning on the CLI (JSON and text), `reveal.api.query` and MCP alike. Metrics names the files it could not parse, and the line where known, instead of only counting them (BACK-2650, BACK-2657).

- A `reveal --stdin` URI line is now the same request as the direct command, with its answer and exit (an incomplete answer exited 0, a missing path 1), and the run exits with the most severe of them; `--stdin --batch` entries carry the same answer plus `exit_code`, report partial input as `incomplete`, and the batch exits with the highest entry code. Unsorted file lists and capped scans follow path order on every platform, so `imports ?scan-limit=N` keeps the same files on Linux, macOS and Windows (BACK-2650, BACK-2325, BACK-2652).

- `imports` takes `--sort=-fan-in`, `--limit N`, `--detail normal|full` and `--scan-limit N` (`sort=`, `limit=`, `detail=`, `scan-limit=` in URIs and `reveal.api.query` keywords); `rank=fan-in`, `top`, `verbose` (`--verbose`) and `max_files` still work with a replaced-by note. Two views in one request (`?circular&unused`), `offset`, `where`, `match`, `kind`, `depth`, `since` or `until`, and `--verbose` with `--detail normal` now exit 2; `?unused=false` selects no view instead of exiting 3; the global `--limit` now caps a URI ranking; the `scan_capped` warning's `field` is `scan-limit`, not `max_files` (BACK-2620).

- AST, Markdown, JSON, Git and Claude gain CLI/API controls shared with URI queries. Qualified inspections distinguish invalid requests (2) from source/output loss (3), preserving usable partial results. File and element JSON share an envelope: `source` identifies the file; extracted code moves to `content`. Check shows medium and above and gates on high by default. Metrics totals cover all filtered files; text renders the selected rows. Calls exposes syntax-derived parameters and import-target evidence. Python imports prefer packages over namespace candidates. Claude/Codex session readers disclose incomplete input. Pass Calls controls to query or its constructor, rather than get_structure.

- Incomplete required analysis now exits 3 even when findings exist; a findings-gate match cannot hide an incomplete answer (BACK-2588, BACK-2602).

- Retired spellings print a "replaced by" note naming their current replacement.

- Git gains a generated CLI over its existing owners, with request/source/output exits 2/3 and source evidence across direct views. Historical semantic blame uses the selected blob; element-parser failures, decoding loss, unreadable refs and failed content searches cannot become clean absence. Canonical aggregate `limit` caps authors/buckets after counting; `scan-limit` bounds commit input, while legacy `type=` aggregate windows keep their meaning. Earlier search failures no longer contaminate healthy followups. Original semantic URI constraints are validated before typed API overrides, including AST predicates (BACK-2616, BACK-2613).

- Git Python queries now bind declared controls before execution: `view`, repeated `where` and time bounds, pagination, ref, detail and merge policy reach the existing owners. Typed booleans and `merges=on/off` give an explicit positive switch; legacy numeric merges remains ownership-only. Original invalid predicates cannot be hidden by typed overrides (BACK-2616).

- JSON gains a generated CLI and typed API controls using the existing loader and predicate engine. `where` filters arrays; `view` selects inspection; raw flatten text keeps canonical JSON enveloped while the legacy data-only spelling keeps its array. All direct views carry execution evidence and use usage/source-failure exits 2/3. File-only commands reject walking flags (BACK-2615).

- Markdown gains a generated CLI and typed API controls over its existing operations. `where` filters frontmatter, repeated `match` terms search body text, and `view` selects links or aggregation. Listing columns use `columns` (`fields=` remains an alias); `--fields` keeps JSON projection. Every direct query view now records source decisions and exits 3 for required source loss, retaining partial evidence. Registered MCP rejects fully failed source and keeps partial answers (BACK-2614).

- AST gains a generated `reveal ast PATH` command and constructor-bound typed API controls over the existing filter parser. Repeated `--where`/`where=` constraints are ANDed; `kind` and `view` select element kinds and existing views. API overrides, including zero/false, now apply after URI validation; negative page controls reject before analysis (BACK-2613).

- Check now displays medium and above and gates on high by default. Low findings have one count; `--severity low` shows their rows. `--fail-on none|low|medium|high` controls the full-population gate independently of display filters and pagination; `--fail-on findings` keeps the displayed-findings gate. Incomplete analysis and required output failure still exit 3 (BACK-2602).

- File outlines and element views now carry the shared JSON envelope. Extracted code is `content`; `source` identifies the file, in CLI JSON and Python `element()`. Update code-reading consumers from `result["source"]` to `result["content"]`. Element-view envelopes preserve depth and ownership warnings alongside additional coverage notes (BACK-2630). Check file/directory JSON shares `files` and `summary`; Imports analysis metadata is in `meta`, with `metadata` retained as an additive-stage alias (BACK-2601).

- Python import resolution now continues past namespace-directory candidates to a regular package
  on a later import root, and prefers packages over same-named module files in `from` imports too.
  `reveal imports DIR` previously missed or misattributed these dependencies in monorepos. (BACK-2610)

- `reveal FILE` structure views now exit 2 for invalid Office archives or notebook document shapes,
  and 3 when required parsing, worksheet analysis or output fails; they previously exited 1.
  `xlsx://` overviews also preserve workbook parse failures instead of reporting an empty success,
  and oversized required sheets exit 3. Healthy empty answers, recovered file parses and display
  cuts remain successful. (BACK-2588)

### Added

- Calls accepts `sort=-callers`, `limit=N`, `kind=KIND` and `detail=normal|full` in CLI, URI and typed API requests; old rank/top/type spellings still work with replacement notes. URI global `--limit 0` uses exact uncapped zero when the native declaration supports it; `--max-items 0` still means an empty output page, URI DOT stays supported, and graph populations do not change (BACK-2619).

- `--agent-help` now routes questions about files importing a file, documents linking to a file, and abstract interfaces to Imports, Markdown backlinks, and Contracts (BACK-2640).

- `reveal claude` is generated from the same declarations as `claude://`: canonical view/detail/match/where and answer-row pagination use existing readers, preserve source-loss outcomes, and keep base-path configuration and optional session statistics. Composite query receipts describe applied bound filters, including API overlays (BACK-2617).

- A warning that names five files and counts the rest (`analysis_failed`, `analysis_incomplete`, `parse_recovered`, `worker_lost` and their siblings) also carries `failures`: every file with its cause class and full reason (for a broken `.py` file in `metrics`/`hotspots`, Python's parse message and line, also on the file's row as `parse_error`), so a `--format json` answer says which files failed and why, which only the text answer's per-file stderr lines said before (BACK-2659).

- `claude://` `match` repeats, and its terms must all appear per row of the answer (a message, turn, tool result, history entry, session, plan, agent or memory); one term answers as before. `pack` takes `detail=normal|full` (`--detail`), and its `verbose` notes `detail=full` (BACK-2654).

### Fixed

- `==` in a where expression is equality on every noun, as on `ast://`: `reveal markdown docs --where 'status==draft'`, `json://F?where=v==1`, `git://R?view=log&where=author==T` and `metrics PATH --where 'lines==9'` matched nothing and exited 0, because the value was read as `=draft`. A value that contains `==` (`hash=abc==`) keeps it (BACK-2662).

- A git-directory `diff://` now names a file whose analyzer reported failure in its result (a notebook that is not valid JSON) in its `analysis_failed` warning, as it already did for a file whose analyzer raised; the file was silently missing from that side, so its elements could read as added or removed with no warning (BACK-2672).

- The file view's JSON (`reveal FILE --format json`: structure, element, metadata and typed views) and the directory tree, `--files` and `--meta` JSON now carry the `retired_spelling` warning of a retired spelling they were given, like the URI and subcommand answers (BACK-2654).

- `--max-items` and `--head/--tail/--range` now restate the noun's own count of rows shown (Metrics `population.displayed_files`, Patches `displayed_groups`, Calls `?rank=callers` `top`, Testability's reported counts): `reveal metrics proj --max-items 2` showed 2 rows and said 11. When the noun's own limit and one of these both cut a list, the `truncated` warning names both: `cause` stays the cut that set `shown`, a new `causes` list names every cut, and the message gives each cut's hint. Population totals are unchanged (BACK-2653).

- `--max-items` and `--head/--tail/--range` now cut `git://<repo>` and `git://<repo>@<ref>` recent commits, a `json://` array value and `patches://<path>?view=pressure`'s patch and boundary hotspots, and disclose the cut as on other nouns; they returned every row and said nothing (BACK-2667).

- Over MCP, a URI answer is freed when its request ends: a `sqlite://` answer kept its connection open until a later garbage collection on another thread closed it, and the resulting `ProgrammingError` report appeared on stderr in a later, unrelated tool call (BACK-2674).

- Calls text replaces long counting rules and standing caveats with one pointer to their existing JSON fields; callees `--detail` keeps the full text. Request-specific warnings and JSON are unchanged (BACK-2599).

- A config problem that leaves the settings known (an unknown key or rule setting, a `.reveal/stats-quality.yaml` that cannot be loaded) is now part of the answer: a `config_warning` entry in `meta.warnings` of every `--format json`, `reveal.api.query` and MCP answer (MCP returns one block again), and one `warning:` line on stderr after a text answer, instead of a log line per config read that JSON never carried; `reveal health` no longer calls such a check incomplete. A setting the answer reads that cannot be used fails the request instead (see Behavior changes) (BACK-2659).

- A `--format json` answer no longer has per-file lines beside it on stderr that the JSON already states (`Warning: Failed to analyze`, `AST parse failed`, I003's `layer config ... could not be used`, `Check rules failed`, diff's `Skipping ... in directory scan`), from pool workers either, so an MCP `reveal_query` JSON result is one block on every command; a text answer still prints them (BACK-2659).

- A plugin that does not load is now part of the answer: an analyzer plugin, adapter plugin or rule module that raises on import, a rule module without its rule class, a rule with an unknown severity and the legacy `~/.reveal/rules/` directory are each a `plugin_warning` entry in `meta.warnings` of every `--format json`, `reveal.api.query` and MCP answer (on every MCP request, not only the first), and one `warning:` line after a text answer, instead of a log line on stderr (with a full traceback for a rule module) (BACK-2659).

- A config value that fails the schema (`ignore: 5`, an override's `files: 5`, the same in `[tool.reveal]` of `pyproject.toml`) no longer crashes: every walking command (`ast://`, `metrics://`, `calls://`, `imports://`, `check`) exited 1 with a traceback. It now fails the request naming the file and key (see Behavior changes). The documented `health.targets` key is no longer reported as unknown (BACK-2663).

- `reveal.api.query('imports://...', **keywords)` dropped every typed keyword except `unused`, `circular`, `violations` and `verbose` without saying so; each declared keyword now answers like its URI spelling, an unknown one raises `TypeError`, and `importers=None` gives the default view instead of the importer summary (BACK-2620).

- An empty `calls PATH --callers NAME` answer (also `calls://PATH?callers=NAME`) still suggests widening to the parent directory, but no longer prints `Warning: Failed to analyze` for files outside PATH, or twice for files inside it; over MCP those lines followed the JSON as `[stderr: ...]`, so `reveal_query` did not return one JSON document. When the parent scan skips a file it cannot analyze, the hint now reads "at least N potential caller(s)" (BACK-2649).

- `imports DIR --importers FILE` and `imports://DIR/?importers=FILE` now accept cwd-relative targets such as `src/storage.py` as well as directory-relative targets. Ambiguous spellings exit 2 and name both files; missing-target errors name the requested directory. Markdown backlinks and file-qualified Calls use the same resolution and ambiguity check (BACK-2642).

- `diff://` reports a missing local comparison file as an invalid resource (exit 2), matching direct path reads. Direct local single-file comparisons exit 3 when a required read fails; other comparison modes keep their existing policy (BACK-2639).

- On Windows, Calls and session-reader JSON now use portable path separators, and recursive Claude plan lookups work without treating wildcard paths as read failures. Git diff and content-history searches preserve recovered UTF-8 text and known matches when decoding is lossy, report incomplete analysis, and return usable partial MCP answers. Missing Calls targets keep exit 2 with Windows paths; genuinely incomplete input keeps exit 3. Windows-invalid filenames in declared commands give exit 2; denied or failed metadata reads remain exit 3 (BACK-2635, BACK-2636, BACK-2637).

- Codex installation inspection now distinguishes confirmed absence from unknown metadata, keeps directory counts reached before an interruption and values read from SQLite in read-only mode, and exits 3 for required inspection/output loss. Shared path inspection preserves Claude behavior; Codex shows unknown paths as `?` and keeps usable partial MCP inventory with source receipts (BACK-2618).

- Codex history now discloses parsing/decoding/read loss and keeps the records read before an I/O failure. Existing JSON scalars, nulls and raw malformed-line fallbacks are preserved through explicit shared-reader policies; transcript defaults remain object-only. Qualified history gives complete 0, missing input 2 and source/output loss 3, with usable partial MCP results and failed-analysis errors (BACK-2618).

- Codex TOML configuration reads now measure selection, loading and masking, distinguishing missing files/keys (2) from source/output loss (3). Masked data survives a close failure after parsing; falsy, nested, NaN and datetime values keep their types in the output. Native missing-key null dictionaries remain available, with public diagnostics on qualified CLI/MCP requests. Claude and Codex share one document-acquisition mechanism (BACK-2618).

- Codex content search now measures every selected rollout before snippet caps, retaining matches from interrupted reads and disclosing malformed records, decoding repairs and unavailable paths. Healthy empty results exit 0, missing indexes 2 and source/output loss 3; MCP preserves usable partial results and marks failed analysis as an error. Existing literal matching, date scope and snippet limits are retained (BACK-2618).

- Codex session catalogs and metadata filters now keep the SQLite rows read before an interruption, disclose timestamp/source failures, and distinguish healthy emptiness (0), a missing index (2), and required acquisition/output loss (3). Source and selection receipts survive presentation and display cuts; failed catalog analysis is an MCP error (BACK-2618).

- Direct Codex UUID transcript views now distinguish complete answers (0), healthy invalid targets or indices (2), and required SQLite/JSONL or output loss (3). Read-only index lookup preserves source decisions and acquired rows, and failed required analysis is an MCP error. Goal reads also qualify optional-database absence versus acquisition failure, keep goals already read when closing the database fails, and skip unrelated rollout reads. Memory and workspace resource transports keep their separate policies (BACK-2618).

- Claude plan, agent, hook, memory and file-tracking paths beginning with `chain` now reach their namespace reader instead of being intercepted as a session continuation chain (BACK-2617).

- Claude workspace catalogs now measure named-entry acquisition before content filters and disclose read, discovery, ordering and decoding loss. Missing roots give exit 2; required source loss gives 3 while retaining known entries and existing list fields. Singular lookups and hook-event detail keep their separate policies (BACK-2617).

- Claude installation `info` now distinguishes confirmed absence from denied metadata, keeps partial directory counts and known paths, and exits 3 for required inspection loss. Qualified partial MCP answers omit duplicate legacy stderr error announcements, keeping requested JSON parseable (BACK-2617).

- Claude settings/config reads now distinguish missing files and settings keys (exit 2) from unreadable, malformed or repaired source (exit 3), with public request diagnostics and acquisition receipts. Config keeps missing-key `null` and replacement-decoding behavior; valid `null`, `false` and zero values survive presentation and fresh MCP requests (BACK-2617).

- Claude prompt history now discloses malformed records, decoding repairs and required read or timestamp failures before filters and display cuts. Failed reads keep the entries read before the failure; missing history gives exit 2 with a public MCP diagnostic, while loss after opening remains an analysis failure (BACK-2617).

- Claude continuation chains now distinguish missing optional READMEs from failed discovery, decoding or frontmatter/link parsing. Source receipts keep known metadata, disclose the 50-session traversal cap as incomplete input and survive MCP follow-ups. Chains no longer depend on unrelated transcript lookup (BACK-2617).

- Claude indexed messages and conversation-turn ranges now preserve transcript source loss in their execution outcomes and MCP answers. Healthy invalid indices give exit 2; failed input cannot establish absence. Range display cuts keep source counts and raw record indices (BACK-2617).

- Claude cross-session search and file tracking now disclose malformed records, repaired decoding and required read failures, keep usable results and exit 3 for incomplete input. Search measures only the prefix through its first content match; display cuts preserve match counts and source receipts. Missing file-tracking paths are usage errors (exit 2) (BACK-2617).

- Claude store listings keep known entries when directory discovery or transcript metadata fails, and exit 3 even when filtering hides all acquired rows. Catalog receipts distinguish partial acquisition from a genuinely empty store and survive display cuts; content search and file tracking also keep catalog acquisition evidence (BACK-2617).

- Direct Claude transcript URI views now classify complete/empty/display-cut answers as 0, missing requests or rejected controls as 2, and required source/selection/output loss as 3. Source receipts preserve partial results, distinguish timestamp recovery from required loss and guard presentation cuts; MCP keeps usable partial data and rejects fully failed source. Store reconfiguration resets records and proof together. Other session resources and legacy transports keep separate policies (BACK-2617).

- AST and Git generated commands now accept legacy `--all` through the same declared limit value used by URI forwarding, retaining full-row parity above their default caps (BACK-2613, BACK-2616).

- Codex Python API query controls now bind before SQLite and JSONL reading, preserving literal search overrides, snippet zero, date bounds and explicit false/default controls (BACK-2618).

- Claude Python API query controls now bind before session reading, so typed tool/search overrides, false flags, explicit zero and `None` reach the existing readers instead of being ignored (BACK-2617).

- Calls and Imports rankings and Overview now accept `--limit` as an alias for their existing `--top` cap; help states which views apply it. Typing a URI-only noun as a subcommand now names its URI spelling instead of reporting a missing file (BACK-2603, BACK-2605).

- The README and first help screens now lead with file navigation and current code commands. Hosting operations and sessions are reached through the adapter index; retired subcommands leave the headline list, and `scaffold` names its `dev` replacement (BACK-2604).

- Calls reverse walks now keep definition sites and label explicit import targets at later levels, including calls to a different same-named definition. The disclosed name-candidate population stays unchanged; target identity is evidence alongside those candidates (BACK-2607).

- Calls `--detail` and Trace now use parameter names extracted from syntax, so commas or parentheses inside defaults cannot invent parameters. Unqualified language or binding forms report parameters as unavailable (`null` in JSON) (BACK-2591).

- `metrics` summary totals and averages now describe all analyzed files kept by the filters. Text output includes each selected file's lines and complexity, matching its displayed-row count. `--limit`, offset and summary-only output change displayed rows without changing those aggregates (BACK-2592, BACK-2628).

- Python `query("calls://…", callers="NAME", depth=2)` now applies declared keyword controls before choosing a mode. Unknown keywords raise `TypeError`; pass controls to `query` or the constructor instead of `CallsAdapter.get_structure` (BACK-2608).

## [0.134.0] - 2026-11-09

Read "Behavior changes" first. Commands now agree on exit codes: `2` means what you asked for is not there or the request cannot be answered, `3` means the answer is incomplete. Function nesting depth reads one lower in every language. reveal needs Python 3.11 or newer and pins its tree-sitter grammar pack. Import analysis is more accurate for Kotlin, Scala, Java, Go and GDScript, and a fresh install now reads Zig correctly.

### Behavior changes

**Exit codes**
- "Not there" is exit `2`, not `1` (`1` is the findings code). This now holds for a missing path, a file no analyzer reads, an element that is not in the file (also with `--effects`, `--boundary`, `--exits`, `--outline`), `env://NAME` for an unset variable, `help://TOPIC` for an unknown topic, a `sqlite://` file or table that is missing, a missing path under `markdown://`, `json://` and the other readers, an unknown URI scheme, and `git://` on a file not in the tree at the ref or on a ref that does not exist. Scripts that tested for exit 1 should test for 2 (BACK-2492, BACK-2521, BACK-2532, BACK-2533, BACK-2545).
- Still exit `1`: the retired `stats://` and `classify://`, `diff://`, and `git://` on a directory subpath. `git://` on a missing path outside every repository no longer answers "not applicable" with exit 0; it exits 2. A directory that exists outside a repository still gets that answer.
- Incomplete is exit `3`. A file that exists but cannot be read (`reveal FILE`, `FILE NAME`, the element flags, `--grep`) exits 3, as `reveal check` does; it exited 1. `reveal DIR --grep` now names each file it could not read and exits 3 instead of silently skipping it and exiting 0. An unreadable `sqlite://` database or `xlsx://` workbook exits 3 (the file spelling of a damaged Office file, `reveal book.xlsx`, still exits 1) (BACK-2527, BACK-2520, BACK-2521, BACK-2325).
- `--fail-on findings` on a view with no findings verdict now exits 2 and names the views that do gate. Before, `imports` without `--circular`, `--unused` or `--violations`, and `metrics` without `--hotspots`, exited 0 whatever they found, so a CI job missing the view flag always passed (BACK-2528).
- A request part that was ignored is now an error, exit 2, with what to type instead. `reveal sqlite://x.db users`, `json://f.json key` and `ast://src foo` printed the whole resource; name the element in the URI (`sqlite://x.db/users`). `ast://` filters that can never match (`complexity>abc`, `name>a`) said "No matches found" and are now rejected; `==` now means equality. `xlsx://` rejects query values it cannot apply (`?limit=abc`, `?powerpivot=bogus`) (BACK-2522, BACK-2526, BACK-2531, BACK-2525).
- `reveal FILE --range START-END` that selects no outline item now exits 2 and names how many headings or functions the file has and the line-range spelling, `reveal FILE :START-END`. `--range` counts items, not lines: `reveal README.md --range 40-60` on a 10-heading README printed an empty outline at exit 0 (BACK-2547).
- `check` on a file with a missing-token parse error (`def f(:`) now counts it as lost import-graph coverage: I002 and `imports://` exit 3 and name the file. Before, I002 exited 0 beside a broken Python file (BACK-2497).

**Counts and results**
- Function nesting depth is one lower in every language. A function with one `if` or loop reads `depth:1` (it read 2), and a Ruby modifier `if` or a conditional expression adds no level. C905 (depth above 4), `metrics`' deep-function count and the quality score flag one level later, so some functions leave those lists, and `ast://...?depth>3` matches one level deeper (BACK-2543).
- `check`'s I002 (import cycles) reports each file in a cycle once, as "group k of N", with a shortest cycle through it. A TypeScript repository went from 5,297 findings on 320 files to 362 on 362. It judges only Python, JavaScript/TypeScript, PHP, Lua and Ruby, where a load-time cycle breaks the program (BACK-2156).
- I005 (duplicate import) and D001 (duplicate function) no longer flag correct code outside Python: grouped Rust `use std::{a, b}`, the same trait method on two structs, repeats in different functions. Rust I005 findings on one repository fell from 4,229 to 16 (BACK-2490, BACK-2491).
- `imports` on Java now resolves `import a.b.C` only to the file whose full package path is `a/b/C.java`, so an import of an outside library no longer lands on an in-tree class of the same name. Kotlin has the same rule (BACK-1712, BACK-2505).
- Kotlin and Scala imports are much more complete. A Scala `import a.{X, Y => Z}` gives one edge per name, package objects, relative imports and chained `package` clauses resolve, and a Kotlin or Scala top-level type resolves to its declaring file even when the file is named for something else. Scala recall on GitBucket went from 39.94% to 100%, on cats-effect to 99.10%; a Kotlin app gained 288 edges and none were removed. Both languages are now recall-gated, and package wildcards (`import a.b.*`) are reported as left out (BACK-1237, BACK-2510, BACK-2515, BACK-2506, BACK-2507).
- Go: `imports://?entrypoints`, `overview` and `architecture` no longer list files of an imported Go package as entry points (18 of 32 on one client library were), and import components count an edge that ends at a directory or package. GDScript `res://` paths resolve inside the nearest `project.godot`, as Godot does (BACK-2498, BACK-2289, BACK-2155).
- `&lazy=exclude` and `&lazy=only` now split function-level imports in Rust, Lua, Zig, GDScript, Scala, PHP and Ruby; they were all unclassified. A cycle made only by function-level imports is left out of the default `?circular`, `has_cycles` and I002, as in Python; `&lazy=include` shows it (BACK-2079, BACK-2452, BACK-2470).
- Text output reads clearer. `imports://` prints `Files: N scanned, M with imports`. When `calls ?callers=NAME` or `imports ?importers=NAME` matches nothing it prints the error alone, not an empty answer after it. `overview` states the import counting rule once and ends with one plain line for shortened lists (BACK-2534, BACK-2538, BACK-2494, BACK-2537).
- `calls ?callees=` follows what a call is bound to. A call through an import from outside the tree (`json.loads`, `readFileSync` from `'fs'`, `ts.createProgram`) is listed as external; it used to resolve to a same-named project function (a false recursion when the caller had that name) or to "ambiguous among N definitions". On TypeScript 24,904 call sites move to external, 1,427 of them previously wrong; on Celery 490, 113 previously wrong. A call through an in-tree import picks that import's file by the resolution `imports` uses (BACK-2553).
- A call through a package that `imports` cannot place (`pytest.raises`, read as the project's one `raises`) reaches a project function only when that function's file sits where the import says, as in a monorepo. Of several same-named functions in the imported file, a call reaches the one the import names. `?callers=` and `?rank=callers` apply the same rule: `json.loads` or `os.path.join` is no caller of the project's `loads` or `join`, and with `builtins=true` the ranking lists such a call under its own spelling (BACK-2573, BACK-2569, BACK-2567).
- A callee or caller query on a sub-directory or a file resolves its imports from the project root, as `imports` does. It still lists the whole project's files, so in a large project it takes seconds where it took under one (Home Assistant's `components/hue`: 3.4 s, was 0.5 s) (BACK-2565).
- `imports` resolves a Python package's absolute imports from the package's own root, the parent of its top `__init__.py` directory, so a monorepo's `python_modules/<pkg>/<pkg>` and a `src/` layout get their edges: on a dagster checkout 6,024 of 7,022 `dagster.*` imports resolve, 1 did before. A scan rooted at a package directory itself (`scope=path`, `?root=`) still resolves at that root (BACK-2559).
- `ast://` no longer adds `resolved_calls` to functions, and its text no longer prints `(→ file::fn)` after a call. It was resolved per file, missed in-tree absolute imports and worked for Python only. Use `calls://PATH?callees=FILE:NAME&depth=2`: each `levels[].callees[]` edge names `callee_file` and `callee_line` (BACK-2566).
- In `calls`, a parameter or local variable named like an import is that value, not the import: Go `src.MapType()` with a `src` parameter beside `import "cmd/internal/src"`, Rust `iter.next()` on a `let iter` beside `use std::iter`, Python `json.loads()` in `def f(json)` now reach the project method, in `?callees=` and `?callers=` alike. A JS/TS call through a language global nothing imports (`Math.max`, `JSON.parse`) and a call to a class field holding an object (`static max = new OffsetPair()`) no longer resolve to a project definition (BACK-2580, BACK-2581).
- `--inputs` and `--boundary` list a parameter with a default value: Python `def f(a, b=None)` and keyword-only `k=2`, and JavaScript `function f(a, b = 1)`, dropped `b` and `k` (BACK-2555).
- Function provenance (`test`/`vendor`/`minified`) no longer depends on how the target is spelled: `reveal hotspots tests/fixtures/app` tagged every function as test code (BACK-2487).

**Retired and renamed**
- `reveal hotspots` and `hotspots://` print a "replaced by" note and still answer. Use `reveal metrics PATH --hotspots` for files and `reveal 'ast://PATH?complexity>=10&sort=-complexity&limit=10'` for functions. `reveal metrics PATH --hotspots --fail-on findings` is the gate (exit 1 on a file with quality below 70 or a function above complexity 20; it exited 2). `has_test_hint` is gone (BACK-2149).
- The `python://` adapter is removed; every spelling exits 2 and points to `python -m site` and `python -m pip list`/`show`. `help://python` is gone (BACK-2225).
- `--effects`, `--effects --in-loops` and `--effects --state` replace `--sideeffects`, `--fanout` and `--statewrites`. The old spellings still run with a note (BACK-2461).

**Requirements**
- reveal needs Python 3.11 or newer. pip on 3.10 keeps installing the last release that supports it (BACK-2481).
- reveal requires `tree-sitter-language-pack<=1.25.0`, the newest pack it has been tested on: the pack ships a new grammar twice a week and one release changed Zig without notice. If another tool needs a newer pack, install reveal in its own environment (for example with `pipx`) (BACK-2544).

### Added

- `markdown://DIR/?link-graph` lists orphans, the docs no other doc links to, as its help promised: JSON `orphans`, and an `Orphans` section in text. Before, a doc that links out but is never linked to was named nowhere (BACK-2519).
- `reveal check` accepts text and grep file sinks alongside JSON (`--output text=PATH`), including with `--stdin` (BACK-2446).

### Fixed

**Wrong or silent answers**
- A code file whose outline comes back with every category empty (a grammar that parses but matches none of the language's node kinds, as Zig did on the newer language pack) now says "No structure available" like any structure-less file. It printed only the file header at exit 0 (BACK-2541).
- `calls`, `imports`, `ast` and the other commands that look for a project root now find it from a relative target too: `calls://.?callees=` run inside a package read only `.` and missed a tsconfig alias or a sibling package above it, while `imports://.` found them (BACK-2572).
- Rust: a one-segment `use serde;` or `pub use reqwest_eventsource;` (and `use tokio as rt;`) is now an import; it yielded no statement, so a crate-to-crate re-export edge was missed (BACK-2562).
- Rust: `imports` now resolves a workspace crate named bare, such as `use grep_matcher::Matcher`, to that crate's files. This covers a path dependency (also one inherited with `workspace = true` or renamed with `package =`) and the package's own library used from an integration test. It also resolves `crate::` paths in a target outside `src/`, such as a `[[bin]]` or `[[test]]` path. Before, each such crate's `lib.rs` read 0 importers with no warning; on one 27-package workspace, 1,732 such statements resolved, none before (BACK-2549, BACK-2559).
- Go: `imports` now follows a module that a `go.work` file uses or a go.mod `replace => ./dir` points to. Before, an import of a sibling module was external with no warning: in Kubernetes, the 997 files under `pkg/` that import `k8s.io/api/core/v1` read as 0 importers. An import path now matches a module only on a `/` boundary, so `k8s.io/apimachinery/...` no longer counts as part of module `k8s.io/api` (BACK-2557, BACK-2558).
- Java: `imports` now reads Maven `pom.xml` files, so a type declared in several source trees resolves to the copy the importing file is built with: its own module first, then the modules it depends on. Before, every such import got no edge, and the only warning blamed parse errors. Scanning Guava from the repository root kept 20 edges; it now finds 13,082, the same edges a scan of each tree finds on its own. Gradle builds are not read yet (BACK-2552).
- `imports`: an import with no edge gets its `classification`, and its row in `?external`, from the importing file's own project (its go.mod, Cargo.toml, pyproject or JavaScript workspace and tsconfig paths), the same answer that resolution counts. Before, it was judged again from the scanned directory, so a scan above several projects gave one project's imports another's verdict. In Prometheus client_golang, 15 imports in example modules that require a published client_golang release read `intra_project`. In Discourse, imports of its own `pretty-text` workspace package read `unresolved` (BACK-2550).
- `imports://?external` names a third-party package the way its language does. Go counts a module path (`github.com/prometheus/common`, `golang.org/x/net`, `go.uber.org/zap`), Rust a crate (`serde`), and Java, Kotlin and Scala the first two segments (`com.google`). Before, every language was cut at the first dot: Go read `github` and `google`, Java `com` and `org`, and Rust listed one row per item path (47 rows for 81 uses in ripgrep, now 16). Java still groups by prefix, not by the pom's declared dependency (BACK-2551).
- Zig now reads correctly on `tree-sitter-language-pack` 1.25.0. With its new grammar reveal found almost no Zig functions (383 of 6,731 on Ghostty) and printed empty outlines with exit 0. Zig `for` loops used as expressions now count toward complexity (BACK-2539, BACK-2540).
- A TypeScript decorator before `export class` now belongs to the class, so Angular and NestJS components and controllers are found by `?decorator=Component`. `contracts://` lists decorators by name (`Component`, `ApiController`) rather than source text (BACK-2535, BACK-2263).
- A Go method on a generic receiver (`func (s St[K]) Len()`) now belongs to its type in the outline and `reveal FILE St.Len` finds it (BACK-1682).
- `--output json=PATH` now writes the file even when stdout is JSON; it silently wrote nothing. An unwritable destination exits 3 (BACK-2447).
- `reveal FILE --grep P --format grep` prints `path:line:text` rows, not the text view (BACK-2530).
- `overview --against` text no longer prints Python `None` for a file only one side has (it reads `new` or `removed`), names `overview://` instead of the retired `architecture://` in its rule line, and prints a caveat both snapshots raise once (BACK-2554).
- M104 no longer labels a list of numbers (`[]float64{.005, .01, ...}`) as DIRECTORIES or `"."`/`".."` as FILE_EXTENSIONS: it labels a list from its string values, and a dot entry must be a dot and a name (BACK-2556).
- The first download of a tree-sitter grammar retries a failed fetch twice, so a GitHub 504 no longer fails every parse of that language for the run; an offline machine waits once per language (BACK-2235).
- `imports://PATH?unused` counts failed inputs under the requested path, and incomplete zero-unused text no longer claims a clean result. Every `imports://` view that exits 3 now names the failed files once, in text and in JSON `meta.warnings` (BACK-2441, BACK-2524, BACK-2502).
- `check --select M102` says when importer files could not be read and that orphan findings may be false positives (BACK-2454).
- A C file ending in `#include` with no final newline parses cleanly (BACK-2501). D001 and D002 no longer report minified JavaScript functions as duplicates of their parent (BACK-2500).
- Python standard-library recognition uses the running interpreter's module list, so a local file shadowing `zoneinfo` or `opcode` is now flagged by I004 (BACK-2483).

**Crashes, help and library**
- `--boundary`, `--inputs`, `--outputs`, `--varflow` and `--flow` on very deeply nested code (generated parsers) printed a `RecursionError` traceback; they now exit 3 with one line naming the flag and the element (BACK-2529).
- `reveal ssl://HOST/full` prints the certificate as labelled sections in text mode instead of JSON (BACK-2311).
- `calls ?callers=NAME` names every definition (`Defined in: 2 places (a.py:1, b.py:2)`, JSON `definitions`) when NAME is defined in more than one place, since its callers are matched by name and merge; it said nothing (BACK-2479). When the import analysis behind call resolution stopped at its 20,000-file scan cap, `calls` callers, rank and callee walks now say so (`W-CALLS-13`) instead of quietly matching the remaining files by bare name (BACK-2570).
- `reveal help://` lists the retired adapters (`stats://`, `hotspots://`, `depends://` and the rest) in their own "Retired adapters" section with what to use instead, as `--adapters` already did, and the adapter counts in `--adapters`, `help://adapters`, the README and the guides now say 26, the live adapters, not 34. `--limit` and `--sort` help no longer name retired adapters; `help://quick` shows one "other tooling" row and a working `markdown://` example (BACK-2587).
- `--help` for `metrics`, `overview`, `surface`, `trace`, `contracts`, `testability`, `pack`, `calls`, `patches` and `architecture` no longer offers `--fail-on findings`, which they reject. `reveal review` no longer suggests `hotspots <path> --all`, which exited 2. An unsupported-file error no longer suggests another language's extension (`.rs` for `.rst`) (BACK-2486, BACK-2488).
- `reveal overview DIR --against REF` outside a repository names the target as typed, not your absolute path; JSON `source` uses `/` on Windows (BACK-2310).
- Library and MCP: `find_callers`, `find_uncalled` and `rank_by_callers` see an in-place file edit instead of reusing an earlier index; MCP checks and `reveal.api.check` pick up edited custom rule files without a restart; `reveal_nav` reports read failures and unknown functions as tool errors; `--effects --transitive` (and the retired `--sideeffects --transitive`) shows the file of each callee; Scala `--flow` gives the same `line_end` on every supported pack (BACK-2474, BACK-2473, BACK-2464, BACK-2458, BACK-2485).

## [0.133.0] - 2026-11-01

A large reliability release. Read "Behavior changes" first: exit codes of `json://`, `ast://`, `markdown://` queries and of `imports DIR` changed, `overview` became a compact map, `calls ?rank=callers` ranks only your own definitions, and several element-navigation flags have new names (the old ones still work with a note).

### Behavior changes

**Exit codes**
- `imports DIR` and `imports DIR?external` no longer exit 3 because a file *outside* DIR failed to parse; both list only the imports of the files under DIR, so those failures cannot change the answer. They are counted in `metadata.files_failed_outside_target_count`, and failures under DIR still exit 3 and are named. When any file in the scan failed and no cycle was seen, `metadata.has_cycles` is now `null` (text: `Cycles Found:  Unknown`) instead of `false`; a cycle that was found stays `true`. `?importers`, `?circular` and fan-in still exit 3 on any failed file (BACK-2438, BACK-2439).
- `json://FILE` and `ast://` queries exit 2 for an invalid request or a missing path and 3 when a required read, parse or output step failed; both used to exit 1 or 0. Empty, null and no-match answers still exit 0, and MCP marks fully failed requests as errors (BACK-2361, BACK-2367, BACK-2338, BACK-2341, BACK-2342).
- `markdown://DIR?aggregate=FIELD` and `?body-contains=` exit 3 when files or directories could not be read, where they reported success with matches missing; invalid requests exit 2. A healthy empty search still exits 0, and partial results are still shown (BACK-2414, BACK-2415, BACK-2406, BACK-2408).

**Counts, rules and output shape**
- `calls ?rank=callers` ranks only functions, methods and classes defined under the path, counted as `?callers=NAME` counts them. It used to rank every called name, so `dict.get` and `list.append` topped the list. JSON adds `rule` and `undefined_callees`; `builtins=true` restores the old ranking (BACK-2433).
- Which files count as tests now follows the project's test layout, including `test_layout.additional_paths`, in `patches`, pressure reports, `metrics` hotspots and `surface`. `surface` no longer treats a directory that merely starts with `test` (such as `testimonials`) as tests. Declare nonstandard test directories in `.reveal.yaml`; `test_scope` in the answer shows the policy applied (BACK-2417, BACK-2402, BACK-2403).
- `overview` is now a compact project map in text and JSON: code-file and language counts, components, import relationships, entry-point candidates and cycles, plus drill-down commands. Quality, complexity and history live in their own commands; `no_git` and test-ranking options are rejected with guidance (BACK-2374, BACK-2375).
- `architecture` and `architecture://` are retired aliases for `overview` and print a replaced-by note. The `risks` and `next_commands` brief is gone; use the map, targeted drill-downs and `overview --against REF` (BACK-2377).
- Element navigation: `--flow` replaces the old branch maps (optional `--flow=if,loop,try`), and `--exits` now reports recorded syntactic gates instead of reachability verdicts. `--outline` on an element, `--returns` and `--flowto` still run with a replacement note. `--inputs`, `--outputs` and `--callsites` replace `--deps`, `--mutations`/`--writes` and `--calls`; old spellings work with a note, and MCP `reveal_nav` takes the new names (BACK-2364, BACK-2363).
- JSON answers carry ignored flags and query parameters in `meta.warnings` rather than a separate stderr note, so output stays parseable (BACK-1998).
- `surface` no longer emits the unmeasured `meta.confidence` / `_meta.confidence` values; read scope, coverage and warnings. Missing confidence means unavailable (BACK-2357).

**Python API**
- `reveal.api.query` now applies `type`, `source_only`, `by`, `depth`, `top` (Surface), `abstract_only`, `implementations`, `impls` (Contracts) and `from`, `depth` (Trace) instead of ignoring them; invalid values and unknown keywords are rejected. Calling Surface, Contracts or Trace `get_structure` with those keywords now raises `TypeError`; pass `params=` to the constructor (BACK-2343, BACK-2344, BACK-2345, BACK-2346, BACK-2348).
- Adapter warnings need a nonempty string `type`; result builders raise `ValueError` for a malformed warning (BACK-2324).

### Added

- `reveal overview PATH --against REF` (also `overview://PATH?against=REF`) compares a tracked ref with your working tree and returns an `overview_diff`, with per-side completeness and the working tree labelled (BACK-2376).
- Project configuration accepts `test_layout.additional_paths` to mark test or support files and subtrees. Imports, entry points, `overview`, comparisons and `patches` use it; an invalid value exits 2 (BACK-2398, BACK-2399).
- `codex://<UUID>/exchanges?full` shows complete prompts and answers; the default text view points to it (BACK-1953).

### Fixed

- `check DIR` no longer exits 3 over Python files it never checked. A target with no `.py` files used to exit 3 whenever the project held a Python file that did not parse, but only on runs of four or more files. A Python target with an unparsed sibling still exits 3 (BACK-2437).
- `overview PATH --against REF` no longer reports false changes on Go, Rust and TypeScript projects. A comment-only edit to a Go repository showed dozens of fan-in, fan-out and entry-point changes because the base snapshot lacked `go.mod`, `Cargo.toml` and `tsconfig.json` (BACK-2436).
- `overview PATH --against REF` no longer exits 3 on every repository that holds one file tree-sitter cannot fully parse. A file identical at both refs is left out and named; a changed or one-sided file, or more than five, still makes it incomplete, and the error names them and suggests `--exclude` (BACK-2432).
- `markdown://DIR?aggregate=FIELD` text gives the counts on the headline line (`Files: 78 of 78 matched; 11 have 'type', 67 do not`) (BACK-2434).
- `markdown://DIR?link-graph` and `?backlinks=FILE` report directories they could not read instead of silently dropping documents, and an incomplete backlink answer no longer claims a rename is safe (BACK-2416, BACK-2420).
- Markdown body searches find Unicode case matches (`CAFÉ` for `café`) and multiline matches across CRLF line endings. `claude://` and `codex://` session searches match escaped text and paths, and no longer return empty hits for a field name alone (BACK-2409, BACK-2410, BACK-2411, BACK-2412).
- Git commit queries AND repeated filters, search the full subject and body, and no longer let the ownership-only `merges` parameter filter other views. Percent-encoded filter values decode once, and zoned fractional date bounds work on Python 3.10 and newer (BACK-2312, BACK-2313, BACK-2314, BACK-2317).
- `patches` pressure reports on a single file no longer crash, and the text names the test-suite policy that was applied (BACK-2418, BACK-2419).
- Single-file `metrics` results warn about an unknown sort field, as directory results do (BACK-2317).
- `ast://` queries keep `0` and `1` in the filter echo instead of `False` and `True`, and a zero-result query with extra filters no longer claims an existing function name is absent (BACK-2273).
- `ast://` opens percent-encoded paths, including spaces and a literal `?`, and `overview` links to them work. A real path containing `%` still wins; missing Windows drive paths get the normal missing-path message (BACK-2382, BACK-2397, BACK-2385).
- Empty code scans no longer call Markdown or JSON an unsupported source language (BACK-1585).
- `help://quick` describes the compact `overview`, separates HTTP routes from broader boundary inspection, and shows how to read a Markdown section (BACK-2428).
- M102 exempts declared test and support files, and no longer exempts production modules because a checkout is named or nested under `tests` or `specs` (BACK-2421).
- Imports no longer hide production code because the project is cloned beneath a `tests` directory or is itself named `tests`. Entry-point labels survive relative display (BACK-2391).
- `--exits`, `--returns` and `--flowto` on a named function separate its own code from nested bodies and name the scope; unresolved candidates are marked (BACK-2389).
- Code navigation on structure-only formats such as SQL rejects with guidance instead of returning an empty success, and a zero or negative depth on an element exits 2 (BACK-2390).
- Element `--outline`, `--loopmap` and `--fanout` keep same-depth alternative branches when deeper bodies collapse, and say what the depth limit left unexpanded (BACK-2388).
- Nested `.reveal.yaml` and TOML overrides apply consistently instead of reusing whichever directory was queried first (BACK-2387).
- A cold MCP `metrics` request with provenance returns parseable JSON instead of a rule-discovery log after it (BACK-2404).
- `overview --against` and comparison reports say when a capped import scan makes the comparison incomplete, instead of showing deltas (BACK-2386).
- `overview` on a single file labels it relative to its folder, matching directory maps (BACK-2384).
- `health` no longer labels a clean answer incomplete because it passed a filter its metrics step does not support; real parse loss still does (BACK-2379).
- Python D001 no longer calls different strings duplicates after stripping `#`, URLs or whitespace, and keeps `//` intact. Real duplicates still match (BACK-2360).
- In long-lived processes (the MCP server, Python API), repeated `architecture`, `overview`, `hotspots`, `deps`, `trace`, `calls` and `xlsx://` calls no longer carry warnings, errors or confidence over from an interrupted earlier call (BACK-2329, BACK-2333, BACK-2337).

## [0.132.0] - 2026-10-27

This release is larger than usual: 1,569 commits since 0.131.0. Every old spelling still works. It prints a "replaced by" note and carries a `retired_spelling` warning in JSON and MCP output, and becomes an error at a later release. Read **Behavior changes** first: it lists what can break a script.

### Behavior changes

**Exit codes** (one contract: 0 complete, 1 findings you gated on, 2 invalid invocation, 3 required analysis or output failed or incomplete)
- Declared commands (`calls`, `imports`, `metrics`, `patches`, `pack`, `overview`, `hotspots`, `contracts`, `architecture`, `surface`, `deps`, `trace`) exit 2 for a request rejected before analysis and 3 when analysis loss leaves the answer incomplete. `calls` used to exit 0 with a loss warning. A bad `depth=`, `top=` or `type=` used to exit 1 with a Python error or be ignored; two modes in one request (`?target=X&callees=Y`) now exit 2 instead of answering one of them (BACK-2066, BACK-1959, BACK-1960, BACK-1965, BACK-1970, BACK-1975, BACK-1979, BACK-1981, BACK-1996, BACK-2003, BACK-2045).
- `reveal review` exits 1 for a high or critical finding (it was 2), and lost or capped analysis exits 3 even then. A script that tested `$? -eq 2` should read `overall_status` or test for non-zero (BACK-2051).
- `reveal health` exits 3, not 1, for a missing local path (it was a warning), and 3 when a check failed, could not reach its target or was incomplete (these used to exit 1 or 2). With no target it exits 2 (BACK-2051).
- `reveal check` exits 2, not 1, for a request it rejects before scanning (a missing path, a URI given as a path, an unknown `--profile`), and 3 when a requested `--also-json PATH` cannot be written (it used to keep the scan's code) (BACK-2051, BACK-1939).
- A name that matches nothing exits 2 and says what was searched: `imports://DIR?importers=NAME`, and `calls` with `?callers`, `?target`, `?callees` or `?root` (3 when evidence was lost). These printed an empty or summary answer with exit 0; MCP still returns the empty answer for `calls` (BACK-2161, BACK-2167, BACK-2102).
- `imports` exits 2 on a usage error and 3 on an incomplete analysis (a file parsed with errors or lost, a capped walk, a lost directory), where it exited 1 and 0 (BACK-1054).
- `patches` exits 3 for a test file it could not read or parse (it exited 0 with a warning), and 2 for a missing path (it exited 1) or an unknown `group` or `view` (BACK-2160).
- `--top` with a negative, fractional or non-numeric value exits 2 on `overview`, `deps`, `architecture` and `surface`; `overview --top -1` used to drop rows silently (BACK-1839).
- `calls` with `format=dot` exits 2 on a view with no graph (`?callees=` at depth 1, `?rank=`, `?uncalled`) and names the views that draw one; it printed text and exited 0 (BACK-2108).
- `ssl://HOST?expiring-within=N` runs the certificate check, as `--expiring-within N` always did; it used to print a certificate view and a note that the parameter had no effect. A script that relied on the old no-op now gets the check's exit code (0, 1 or 2) (BACK-2288).
- `.reveal.yaml` `overrides.files`: `*`, `?` and `[...]` no longer match `/`, as the guide always said. `src/*.py` covers `src/b.py` but not `src/a/b.py`, `*.py` covers the project root only, and `**/test_*.py` no longer reaches files inside a `test_x/` directory; before, they matched at any depth. Write `**/*.py` or `src/**/*.py` to keep the old reach. `ignore:` (`.gitignore` rules) is unchanged (BACK-2274).
- `pack --since REF` counts only the changed files at or under PATH in `meta.changed_files_count` (it counted the whole repository), and a changed file the budget dropped is named in a `changed_files_over_budget` warning; the exit code stays 0 (BACK-2271).
- `autossl://` counts a cPanel `TLS Status: Ready for Renewal` domain as `ready_for_renewal` (JSON `tls_status` and `summary`), where it was counted as `incomplete`; a status text reveal does not recognise is `unknown`, no longer `incomplete`. `autossl://latest` skips 0-byte run directories and says so in `meta.warnings`; an empty run asked for by timestamp is an error, where it answered 0 domains (BACK-2296).
- New: `--fail-on none|findings` on `check`, `review` and `health`. `hotspots` and `deps` default to no findings gate and take `--fail-on findings` to opt in. `--help` prints every command's exit codes from one table (BACK-2051, BACK-2052).

**Counts and rules** (every count now states its rule: a `Rule:` line in text, `edge_rule` in JSON)
- `imports` keeps function-level imports as edges (Python, JS, TS and TSX record the scope), so fan-in and importer counts rise: `imports://reveal?rank=fan-in` reads 86 importers of `registry.py` where it read 69 (`&lazy=exclude` gives the old figure). `?circular` and I002 still read load-time edges only (BACK-2076, BACK-2077, BACK-2078).
- `imports` resolves at the project root by default (`&scope=root`); `&scope=path` keeps the requested path as the scan root. `architecture`, `overview`, `pack` and `deps` use `scope=path`, so their numbers do not change (BACK-1054).
- `depends://`, `deps` and `calls ?modules` read the `imports` engine, so their numbers can differ. A Go file is no longer its own dependent, `deps` on PHP finds more files and cycles, and `calls ?modules` counts an import that is never called and drops `call_count` (BACK-1054, BACK-1808, BACK-1809, BACK-1818, BACK-1819).
- The issue count in `stats`, `overview` and `hotspots` counts file-local rules only; cross-file rules are left to `reveal check`. `quality.check_issues` is now `quality.local_check_issues` (the old name works with a deprecation warning). Scores move: on a 659-file Rust workspace 160 files score higher, average 80.9 to 82.6 (BACK-1884).
- `calls` confidence per language comes from the committed recall snapshot (ruby 1.00 to 0.9771, dart 0.9755 to 0.9986). `?uncalled` withholds confidence for JS, TS, TSX, Java and PHP, because reviewed samples found most claims in VS Code and Elasticsearch were not dead (BACK-2105, BACK-1899).
- JS, TS and TSX: `const NAME = xs.map(fn)` and `const NAME = setTimeout(fn)` are no longer listed as functions named NAME (VS Code: 1,503 such declarators to 53). Outlines, `callers` and `?uncalled` change for those files (BACK-2169, BACK-2174).
- A function with no tree-sitter complexity gets one keyword estimate in `ast://`, `stats://` and C901. One fixture read 5, 73 and 49 in the three; it reads 49 in each (BACK-1519).
- I002 no longer reports a Rust module tree as import cycles (659-file workspace: 650 detections to 151) (BACK-2129).
- `calls` withholds `meta.confidence` when the scope holds no source file (an empty directory, or everything hidden by .gitignore) and says why (W-CALLS-12); it reported the 0.85 default (BACK-2106).
- `claude://` session overview counts messages, not JSONL records: `user_messages` is typed prompts, the new `tool_result_messages` is tool-result turns, and `assistant_messages` counts each API reply once (`message_count` is still the record count). `readme_present` appears only when a README sits beside the transcript (BACK-1624).
- `imports://` counts only edges whose target is under the scan root, as its `Rule:` line always said. Under a pinned `&root=` or `&scope=path`, an import that resolves above the root (`../assets/x.css`) no longer gets a row in `?rank`, `?importers` or `?entrypoints` and no longer counts in the importer's fan-out; `edge_rule.outside_root_edges` and the rule text give the number left out, and the statement view still shows the resolved path (BACK-2251).
- An unreadable directory or file is named once, in the path spelled from the requested path, and its cause is the error class and the system's reason: `PermissionError: Permission denied`, no longer `PermissionError: [Errno 13] Permission denied: '/abs/dir'`. Five directories lost to one error are one entry in `causes`, not five (BACK-2249).
- The absolute path no longer reaches `causes` and `message` of the `analysis_incomplete` warning in `imports`, `check`, `overview`, `architecture`, `calls`, `ast`, `stats`, `patches`, `contracts`, `surface`, `pack` and the I002, I007, M102, T006 and D005 rules, and the `reveal check` line "discovery under ..." names the directory relative to the working directory (BACK-2249). `imports://DIR?importers=NAME` that matches nothing, or matches two files, spells the scan root and the candidates from the requested path, not as host paths (BACK-2250).
- `calls ?rank=callers` prints the caveats that explain an empty ranking, as `?callers=` does: the tree `.gitignore` hid ("No files left to analyze") and the dispatch caveats; a ranking with entries prints what it did (BACK-2247). W-CALLS-12 says the language census "could not be taken" and names the error when the census failed outside directory enumeration, no longer "counted no source file" (BACK-2248).
- Component cohesion is `n/a` for a directory whose files are mostly Go, Java, Kotlin, C#, Scala or Swift, where files of one package use each other without an import; it printed 0.00 for every such component. JSON gives `cohesion: null` with `cohesion_reason` and one `cohesion_rule`; these rows rank after measured ones in `overview`, `architecture` and `imports ?components`, and `architecture` diffs no longer read them as a drop to 0 (BACK-1428).
- `overview` Hotspots and Complex functions leave out test files (the shared `is_test_path` rule) and say how many; `--tests include` (`?tests=include`) ranks them as before. The top N complex functions are N non-test functions when there are that many. Totals and other sections still count tests. `metrics --hotspots` takes the same `tests=`, default `include`; JSON reports `stats.test_scope` and `complex_test_scope` (BACK-1428, BACK-2257).
- `patches` declines a tree whose test files are all in a language it does not read (Go, Java, Rust, ...) and names the language, where it reported 0 uses with exit 0; a tree with no test files at all declines too. A mixed tree is scanned for its Python and JS/TS tests, and when unread test files outnumber them, JSON gives `test_scope.unscanned` and a `language_not_scanned` warning. `patches --view pressure` declines the same way (BACK-2224).
- `imports://DIR?violations` and rule I003 fail on a layer config in the wrong shape instead of reporting no violations: a key under `architecture` other than `layers` (`rules:`), an unknown key in a layer (`can_import`, a misspelled `allow_imports`, with a "did you mean"), or a layer with neither a non-empty `allow_imports` nor `deny_imports`. The command exits 3 and names the config file and the key. A config that passed with exit 0 and enforced nothing now needs fixing; `CONFIGURATION_GUIDE.md` showed such a config and now shows the shape that loads (BACK-2258).
- `ast://DIR?decorator=NAME` finds C# `[HttpGet]`, PHP `#[Route]` and Rust `#[derive]` by name (it returned 0), and a bare name now matches a qualified one: `decorator=fixture` finds `@pytest.fixture` (reveal's `tests/`: 0 to 495), `Test` finds `@org.junit.Test`; nothing that matched before is lost. `[HttpGet, Authorize]` holds two attributes, a comma list is OR (it raised `AttributeError`), and the documented `!=` and `~=` operators work (they returned nothing). `calls ?uncalled` no longer lists a C# action with `[HttpPost, Authorize]` as dead code (BACK-1777).

**Retired spellings** (still answer, print a replaced-by note, carry `retired_spelling`; one table, `RETIREMENTS`)
- `reveal trace` and `trace://` (use `calls ?callees=NAME&depth=N&detail`), `calls ?root=` and `?target=` (use `?callees=` and `?callers=`), ast `?calls=`, `?callee_of=` and `?show=calls`, `reveal deps` and `deps://` (use `imports --external`, `--circular`, `--unused`), `stats://` and `classify://` (use `metrics://`), `testability://` (use `patches --view pressure`), `reveal health` on a code path (use `reveal check`), `--also-json` (use `--output json=PATH`). The `reveal_trace` MCP tool keeps its name (BACK-2066, BACK-2069, BACK-2160, BACK-2089).
- The rule pass of `reveal review` moves to `reveal check --changed RANGE`; `review` prints a note and still answers as before. Migrating a CI gate from `reveal review RANGE` to `reveal check --changed RANGE` changes its exit codes to `check`'s: 0 clean, 1 any finding, 2 bad range, 3 incomplete (BACK-2068).

**Python internals** (only for code that imports reveal directly)
- `reveal.utils.path_utils.failure_of(error)` records an exception as a `PathFailure(path, cause)` (`reveal.reveal_types`), the one shape `traversal_failed_warning` takes; a plain `(path, cause)` tuple of `str(OSError)` no longer type-checks (BACK-2249).
- The nine `reveal.cli.commands.<noun>` modules are gone; import from `reveal.adapters.<noun>`. `is_test_path_any_sep` and the two `_is_test_file` aliases are gone, and `is_test_path` reads backslashes as separators on every host (BACK-2060, BACK-2103).

**Output a script may parse** (found by the public docs review, BACK-2213)
- `ssl://HOST --check` exits 1 on a warning in every mode: the nginx batch, `ssl://file://` and `--local-certs` checks exited 0. An expired or failing live certificate now exits 2 in `--validate-nginx-acme`, `--cpanel-certs` and `cpanel://USER/full-audit` (they passed); their `ssl_status` words are `healthy`, `warning`, `critical`, `expired` or `error`, not `pass`, `warning` or `failure`.
- `diff://` names a method `Class.method` (it was `method`) and every directory-diff entry carries `file`, so `select(.name=="save")` stops matching methods. sqlite JSON drops `configuration.foreign_keys_enabled` (it read Disabled for every database) and a view entry carries `kind`.
- `~=` and `!~` now ignore case on json, markdown, git and metrics (they were case-sensitive there); ast stays case-sensitive, so a pattern such as `name~=^[A-Z]` changes meaning (BACK-2279).
- `--validate-schema NAME` exits 2, not 1, for an unknown schema on a single file. A custom schema rule without `field` and `check` is reported as F005 instead of being skipped.
- `.reveal.yaml` layers: `allow_imports: []` forbids every import outside the layer (it enforced nothing) and a layer's own files are always allowed. A key written with no value is an error, and a layer needs `allow_imports` or a non-empty `deny_imports` (BACK-2267).
- `surface` reports the path a handle's `.write(...)` writes to (the `open()` or temp file that made it) as the `target`; it reported the data written.
- `env://` also redacts by value (a URL with `user:pass@`, or a `password=` parameter), so `sensitive` and `sensitive_variables` can rise. Markdown code-block `line_end` is the closing fence, and xlsx `?range=` numbers rows by Excel row; xlsx rows are padded to the sheet width, so CSV no longer has short rows.
- `git://` date bounds cover whole days and months: `date>D` excludes day D, `date>=D`, `date<=D` and `until=D` include it (`until=D` dropped it), `date>2026-01` starts in February, and a bare `?date>D` is a filter, not a ref. A bare `?author` means present (BACK-2277, BACK-2300).
- Moved or reshaped output: `next_cursor` continues from the request's `?offset=`; json:// warnings are in `meta.warnings`, not top-level `warnings`; `?sort=` puts null last on markdown:// and metrics://, and json:// `?sort=-f` no longer fails on a null; xlsx `rows_count` counts blank rows; `depends` JSON has no `_format`, and `?format=dot` beats `--format json` (BACK-2276, BACK-2297, BACK-2298, BACK-2284, BACK-2282).
- Moved or reshaped output: non-methods carry `method: false`; `ssl://file://PEM` takes elements and names `file_path`; `diff://` counts directory imports per file and marks a moved-only function `moved`; a corrupt office file's `error` is a string (BACK-2283, BACK-2286, BACK-2281).
- A filter key given more than once ANDs every condition on `ast://` (BACK-2307). `git://` dates name whole periods (`date=2026-02-06`, `date>2026`), zoned timestamps convert to local time, and an unknown field with an operator warns `unknown_filter_field` (BACK-2309).
- `ssl://HOST` JSON `verification.chain_valid` is now `verified` (chain and hostname both pass), and `hostname_match` reads the certificate, not the handshake error. Fleet audit rows add `sites_not_applicable` (BACK-2280, BACK-2316).
- nginx rules N002, N008 and N009 now report a server that lacks the certificate, HSTS header or `server_tokens off` when only another server or an included file sets it; a config that looked clean can gain findings (BACK-2280).
- `--scope` and `--around` exit 2 on a line range (`:100-110`) instead of using its first line (BACK-2272).

### Added
- `reveal NOUN PATH` answers exactly what `NOUN://PATH` answers (equal JSON and exit code) for `calls`, `imports`, `metrics`, `patches`, `pack`, `overview`, `hotspots`, `contracts`, `architecture`, `surface`, `deps` and `trace`. Every parameter is a typed flag, so a bad value exits 2 naming the parameter (BACK-2146, BACK-2160, BACK-2045).
- `imports --importers [FILE]` answers the module and directory forms `depends://` answered, with line, module and cascade stage. `--external` gives the package table `deps` printed in text only, as JSON (`external_packages`). `--fail-on findings` exits 1 when `--circular`, `--unused` or `--violations` has a row (BACK-1054).
- `imports` row views accept `--head`, `--tail` and `--range`, and say when they cut (a corpus can have 660,716 edges). `imports://DIR?importers&format=dot` draws the module graph as Graphviz (BACK-2192, BACK-2194).
- `calls` gains `?callers=NAME`, `?callees=NAME|FILE:NAME&depth=N` (2 to 5 walks the callee graph) and `--detail` (parameters and side effects per callee). Answers state their counting rule (`walk_rule`). W-CALLS-9 and W-CALLS-10 decline what is not measured: walks beyond depth 1, and languages with no recall snapshot (BACK-2066).
- `reveal check --changed RANGE` checks only the files a git range changed (`main..HEAD`; a single ref such as `HEAD` means uncommitted changes), with `scope.changed` in JSON. An unknown revision or a directory outside a repository exits 2 before any scan (BACK-2068).
- `reveal health` is the ops entry point (ssl, domain, mysql, sqlite, nginx `.conf`). A local code path still answers but prints a note: use `reveal check` (BACK-2068).
- `--output FORMAT[=PATH]` (repeatable) names an output sink: `json`, `text` or `grep`. A bad sink exits 2 before any scan; a file sink that cannot be written exits 3 and the answer still prints. `reveal check DIR` takes every sink from one scan. Migration: `--also-json out.json` becomes `--output json=out.json` (BACK-2089, BACK-2095, BACK-2145).
- `reveal metrics PATH` (`metrics://`): file and directory metrics, `--view provenance` (what `classify://` returned) and `--hotspots` with named filters. `limit` and `offset` now page a ranking of the whole filtered population, and `?hotspots=true&lines>N` no longer returns zero files (BACK-2146, BACK-2069).
- `patches --view pressure` is testability's report: patch hotspots joined with production boundary fan-out (BACK-2160).
- `calls` callers text names each kind of site (`[call line 3, JSX line 4]`; JSON adds `call_lines`), labels a name that is only rendered `(JSX reference)`, and credits module-level calls to `<module>` with their first call line (BACK-1778, BACK-1784, BACK-1834).

### Changed
- `deps` and `depends://` are faster: `deps` builds the import graph once instead of three times (python-reveal 10.5 s to 5.1 s, php 30.6 s to 12.9 s), and `depends://` uses the `imports` engine's cache and pool (python-reveal 18.5 s to 8.0 s cold, 3.8 s to 1.7 s warm) (BACK-1054, BACK-2181).
- Repeated queries re-parse far less. Module-level and JSX call sites are cached with the structure, so a warm `overview`, `hotspots`, `calls`, `testability` or `contracts` no longer re-parses every Python, JS, PHP and Ruby file (celery: 400 parses to 0, warm time -9% to -20%) (BACK-1889, BACK-1890).
- More warm-path speedups, output unchanged: a warm depth-2 `calls` callee query on a large Java tree 7.5 s to 2.1 s, a Zig tree 34-52 s to 0.3 s, `surface` repeat runs scan only changed files, D002 on celery 13.1 s to 4.2 s, repeated MCP `reveal_check` on this repo 10-14 s to 0.35 s, and cache writes no longer list the whole cache (BACK-2114, BACK-2121, BACK-2109, BACK-2123, BACK-2124, BACK-2131, BACK-2132, BACK-2151, BACK-1825).
- A long-lived host (MCP, `reveal.api`) now sees edits between requests: `git init`, `.gitignore` and `info/exclude` changes, new files, a broken I002 cycle, and `.reveal.yaml` changes without a restart (BACK-2117, BACK-2093, BACK-1572).
- `pack` shares one path across CLI, URI and MCP: a literal `--focus` or `--since` value can no longer rewrite the budget, a missing path exits 2, and MCP `reveal_pack` computes the real fan-in and relevance for `architecture` and `focus` (they were silently skipped) (BACK-2045).
- Text output from `deps`, `contracts`, `pack`, `architecture` and `hotspots` shares one renderer: `pack` lists say when they omit items, `pack://` text honors `content` and `architecture`, and `hotspots` text states the McCabe complexity caveat (BACK-916, BACK-1811, BACK-1812, BACK-1813, BACK-1814).
- `reveal check` prints "No issues found (some rules skip this language)" and exits 0 for a language gap, and still exits 3 when a project-wide rule could not index a sibling file (BACK-1826).
- Stdin schema-validation batches return one envelope with per-file outcomes (BACK-1714).
- `architecture` and `overview` state how many files have fan-in 0 and how many are active entry points, with the rule between them, so "331 entry points" and "78 active" no longer read as a contradiction (BACK-1891). Entry points on reveal's own package read 121 where they read 147, because of the function-level import change above (BACK-2087).
- Agent help teaches one orientation path and current spellings, states static-analysis limits, and drops unsupported performance claims. Deprecated direct file `--check`/`--lint` and `--search` print replacement notes on stderr (BACK-1894, BACK-1906).
- Code and markdown extension sets follow analyzer registration, so a plugin's extension is seen by `ast://` (BACK-2120).
- Every `meta.warnings` entry has a `type`; `code` is the optional id (BACK-2148, BACK-2282).

### Fixed
- `overview` on an install without `pygit2` exits 0 with a `git_unavailable` warning, not 3 (BACK-2319).
- Wrong or silent answers: `nav --deps` listed keyword-argument labels as inputs; `reveal://config` showed the wrong sources; `mysql --check` warned of a deprecation every run; `metrics://` range filters warned while applying, and a filter on a field no file has returned nothing silently (BACK-2272, BACK-2275, BACK-2270, BACK-2278, BACK-2299).
- Wrong or silent answers: one-line nginx `location` blocks lost their root; `architecture --against` showed an absolute path; HTML links reported the first tag's line; `surface` missed `os.environ[k]`; a final markdown fence kept its backticks (BACK-2246, BACK-2282, BACK-2287, BACK-2285, BACK-2281).
- Wrong or silent answers: nginx N002, N008 and N009 missed a vhost's missing certificate, HSTS or `server_tokens` when another server or file set it, and the fleet http2 row counted port-80-only sites (BACK-2280); `metrics://file.py?lines>99999` ignored the filter, and a failed metrics sort was silent (BACK-2308).
- `architecture://` writes `path` and `source` with `/` on Windows (BACK-2302).
- `reveal mysql://HOST --check` prints a percent sign on every percentage check: "Max Used Connections %", "Open Files %" and "Current Connection %" printed a raw float such as `85.33333333333333` next to a threshold written as `<80%`. `help://schemas/mysql` and `help://schemas/domain` now declare the output types the adapters return (`mysql_server`, `domain_dns_records`, `domain_ssl_status`, `domain_health_check`) and `domain` lists all seven elements. The git, domain, mysql, imports, metrics and claude adapter guides match live output (BACK-2213).
- `env://` no longer prints secrets it claimed to redact (`AWS_CREDENTIALS`, `DATABASE_URL`, any `user:pass@host` URL). Markdown `!~`, json `?!field` and frontmatter date `>`/`<` no longer match nothing silently; an unknown `--validate-schema` exits 2. Many adapter guides and `docs/guides/` now match live output (BACK-2213).
- Running reveal with the current directory set to `reveal/adapters` on `sys.path` (`python -m reveal`, or an empty `PYTHONPATH` entry) now says why it cannot start instead of failing with "attempted relative import beyond top-level package"; the five adapters named like a top-level module (`ast`, `json`, `reveal`, `ssl`, `trace`) refuse to load under that name (BACK-987).
- `calls ?uncalled` lists fewer false dead-code claims. JS/TS/TSX: a class-field arrow method called from an unnamed scope, and a value that is the result of a call, are no longer reported (VS Code 1,250 to 1,149, Excalidraw 84 to 46). Java and PHP: files that define nothing are read for references, a Java `@Test` below another annotation counts, and computed PHP callbacks (`'wp_ajax_' . $action`) and reflectively read annotations count as uses (WordPress 2,571 to 2,473, Guava 715 to 562) (BACK-2170, BACK-2171, BACK-2175, BACK-2176, BACK-2177, BACK-2180).
- JS/TS/TSX outlines and callers: a declarator whose value is a call result (`derived(fn)`, `setTimeout(fn)`, `xs.map(fn)`) is not a function (Excalidraw 69 to 8, three.js 465 to 309; about 8,500 `.map`-style values in VS Code). A method's own name no longer hides a same-named `const NAME = Fn(...)` (BACK-2198). JSX inside test callbacks, or inside `list.map(cb)` and `useCallback`, is credited to the enclosing component (1,285 of 1,444 anonymous uses in three corpora gain an owner) (BACK-1829, BACK-1831, BACK-1832).
- Swift `calls` no longer reports subscripts, functions passed by name, `defer` blocks or immediately-invoked closures as calls (depth-2 false-positive edges 398 to 0 on the pinned corpus) (BACK-2074).
- `calls ?root` and `reveal trace` lose no answers: a function reached at two depths is expanded once at the shallowest level, every call site is listed, and `?root` accepts `FILE:NAME`. On `find_callers` at depth 3, `trace` lists 59 functions where it listed 55 (BACK-2096).
- Commands that scan a directory now report a directory they could not read (permission, I/O) instead of presenting a complete-looking result: counts and rankings are labelled as observed, numeric confidence is withheld, and gating commands exit 3. Covers `check`, `stats`, `hotspots`, `overview`, `pack`, `calls`, `imports`, `depends`, `contracts`, `surface`, `architecture`, `deps`, `classify`, `trace`, `testability` and rules I002, I007, D005, T006 and M102 (BACK-2005, BACK-2006, BACK-2011, BACK-2014, BACK-2019, BACK-2040).
- A failed read no longer sticks. Caches do not keep an answer built from an unreadable file, a lost worker or a grammar that did not load, so recovery shows on the next request (`imports`, `depends`, `calls`, I002, I007, structure outlines) (BACK-2083, BACK-2084, BACK-2093, BACK-2136, BACK-2138, BACK-2139).
- Caches are keyed on what the answer depends on: `imports://w` and `imports://w/sub` no longer share a graph, a same-mtime edit that changes the size is not served stale, a `respect_gitignore=false` request does not poison the next one, and an import starting to resolve to an empty directory is noticed (BACK-1755, BACK-2082, BACK-2085, BACK-2116, BACK-2118, BACK-2119).
- `reveal-mcp` no longer hangs a client on `tree-sitter-language-pack` 1.8.1 (a tree built on one worker thread was walked on another), and a native panic returns a tool error instead of silence (BACK-2050, BACK-2115).
- `imports`, `depends`, `calls` and `surface` say "No files left to analyze: N entries hidden by .gitignore" instead of printing a clean zero, including when `--exclude` hides the target (BACK-2065, BACK-2075).
- An unreadable file (`chmod 000`) is reported as unreadable with its error, not as "parsed with errors", in `overview`, `architecture`, `pack` and I002 (BACK-2099, BACK-2190).
- `imports` default and `--unused` JSON no longer print a folded PHP include's module (`require ABSPATH . 'x.php'`) as an absolute host path: 1,138 of 2,586 statements on a WordPress tree leaked it (BACK-1096).
- `imports://?rank=` rejects an undeclared value instead of returning the unranked graph. `ast://x --output json=PATH` with an unwritable PATH exits 3 with the answer printed (BACK-1908, BACK-2089).
- Windows: the Graphviz view and `calls` records write `/` in file paths, a closed stdout pipe no longer prints a traceback and exits 120 (BACK-2049, BACK-2188, BACK-2189, BACK-1586).
- Markdown heading anchors resolve the way GitHub renders them: `[x](#onboarding--exploration)` verifies for "Onboarding & Exploration", and the collapsed `#onboarding-exploration`, which GitHub does not resolve, is reported broken. L001 no longer logs errors for a `code.ts#L42` link (BACK-2228, BACK-2130).
- Rules: B006 decides forwarding by the callee's role, so reporting calls and test assertions that receive an exception count as disclosure (83 fewer detections on VS Code `src/`). I001 counts quoted annotations as uses. D001 and D002 start a body after the whole signature. A rule that cannot read its input records `unavailable`, so `check` exits 3 where it passed silently (BACK-1734, BACK-1835, BACK-1810, BACK-1799, BACK-1798, BACK-1800, BACK-1837, BACK-1059).
- Failures that read as a clean empty result now fail loudly: `ssl://` on an unparseable DER file exits 1 with the reason, `claude://` lists carry an `entries_skipped` warning, `git://` history and element reads fail with the git error, and `imports://?violations` with a bad `.reveal.yaml` layer exits 3 naming the file and the entry (BACK-1059).
- Navigation fixes across languages: Dart, Zig, Lua and GDScript declaration spans, field writes and flow; C++ struct and template bases; Ruby `include`/`extend` and method ranges; Python files with a second UTF-8 BOM are reported invalid (BACK-1935, BACK-1937, BACK-1938, BACK-1940, BACK-1941, BACK-1943, BACK-1945, BACK-1946, BACK-1948, BACK-1949, BACK-1950, BACK-2150).
- `reveal check` on a file or directory says which rules could not run, where a rule that was unavailable or not applicable read like a clean pass. Text prints a `Checks:` block for an unavailable or crashed rule, and under `--select` for a selected rule that did not apply (`L001 not applicable to 8: target does not match`); default output is otherwise unchanged. JSON adds `coverage` with per-rule file counts (run, skipped, unavailable, failed), as `reveal reveal:// --check` already had (BACK-2137).
- `--sideeffects --transitive` and `--boundary --transitive` follow the function a call names (its import included) and walk both of two same-named helpers, where they followed whichever definition came first and could attribute another file's effects. A call that stays ambiguous (`x.get()` with several project `get`s) is not followed and is listed in one warning, and an empty answer then says the analysis is incomplete (BACK-2098).
- Go `--sideeffects` classifies `os.WriteFile` as a file effect (it listed `os.ReadFile` and `os.Create` but not the write), with the other `os`, `ioutil` and `filepath` file-tree calls (`os.RemoveAll`, `os.Chmod`, `filepath.Walk`); `os.Stat` and `os.DirFS` stay unlisted. Python `surface` reports `shutil.copy`, `copyfile`, `move` and the like with their destination, and `Path.write_text` and `write_bytes` with the path written, not the payload (BACK-2259, BACK-1697).
- Python `surface` reports a file handle's `.write`/`.writelines` with the file it writes to, where `target` was the data written (`json.dumps(record) + '\n'`): the path of the `with open(PATH) as f`, `f = open(PATH)` or `p.open('w')` that bound the handle in the same function, `tempfile.NamedTemporaryFile(...)` for a temporary file, or the handle expression (`f`, `self.fh`) when it cannot be traced. On reveal's own tree 8 rows change (BACK-2268).
- `calls ?uncalled` on a tree with a Windows batch file (`make.bat`) no longer prints "tree-sitter grammar for '' not yet downloaded ... fetch from the network" on every run; a grammar that really is missing still warns (BACK-1887).
- `--statewrites` detects module-bound container writes and Python/PHP `global` and `nonlocal` assignments; `--returns` negates preceding `elif`/`else` conditions and marks exception exits; `--boundary` includes assignment effects (BACK-1896, BACK-1897, BACK-1898, BACK-1693).
- `reveal health` runs its children with the interpreter that started it, not a bare `reveal` from PATH, and reads each target's current check report instead of defaulting to healthy. `review` reports `incomplete` (exit 3) instead of "Ready for review" when a scan was capped (BACK-2125, BACK-1823, BACK-1824, BACK-1793, BACK-1794, BACK-1795).
- `git://` reports a repository libgit2 refuses to open with that reason, times out diff and content search after 30 s, and `?type=history&bucket=` reports `source_type: directory` for a directory (BACK-1845, BACK-1762, BACK-1761, BACK-1691).
- DNS consistency checks require an answer from every queried nameserver before claiming agreement; MySQL health reads measured scan, thread-cache and disk-temp ratios instead of treating missing fields as zero; nginx fleet gaps exit consistently (BACK-1964, BACK-1963, BACK-1758).
- `ssl://file://PEM` prints the certificate (it raised `KeyError: 'host'`) and `--check` validates its expiry; `ssl --check` with no host exits 2 (it exited 0). `mysql://HOST/health` returns the overview (it recursed) and `mysql --check` on an unreachable server exits 2 with the reason (it exited 1, the warning code) (BACK-2243, BACK-2241).
- `imports` prints no host paths: every path is spelled from the requested directory (a file target's own), and a file outside it as `../`. This covers a file target's siblings, a target outside a pinned `&root=` or a `&scope=path` root, and `metadata.files_failed`, `files_lost` and `extraction_diagnostics` (BACK-2183, BACK-2184, BACK-2157, BACK-2185).
- `calls` no longer names a closure invoked in place (Go `defer func(){...}()`, Rust, C++, Kotlin and PHP) by its whole source text; on the Go compiler's sources 107 such junk names go (BACK-2097).
- `claude://…/agents` reads token usage (always zero before) and a background agent's type (`unknown` before); `/timeline` lists prompts stored as plain strings (a 9-prompt session showed none); `help://schemas/claude` lists `/agents`, `/chain` and every output type (BACK-2239, BACK-2240).
- `imports://DIR?violations` lists each violation (text crashed with exit 3). `python://debug/bytecode` flags a `.pyc` built from different source, not every `.pyc` newer than its source (3,598 false hits on reveal's own tree). Hints suggest `--check --advanced` (not the nonexistent `--check-advanced`), and the nginx guard drops an `nginx://` query form that never worked (BACK-2236, BACK-2244, BACK-2242, BACK-2226).
- A check rule that fails on one file prints one error line, not a Python traceback ahead of the output of `check`, `overview` or `stats`; the failure is still counted in the caveats. M104 no longer fails on a very deep expression such as a long string-concatenation table in Go (BACK-2256, BACK-2252).
- `reveal check` on reveal-style code: I001 names the unused import (`Unused import detected: typing.List`); V023 no longer flags an adapter whose result comes from a builder function, and M102 no longer calls a module orphaned when a loader imports it by name from a declared table (BACK-2221).
- Smaller fixes: `pack --since` works on a single file; `contracts` text shows implementation rows when the scanner count is zero; `calls ?target=` finds `self.X()` callers when a class body rebinds an import alias (celery callers back to 1046/1046); `overview` no longer warns about its own query; `hotspots --functions-only` reports the same coverage as the default (BACK-2036, BACK-2021, BACK-1846, BACK-1839).
- Docs and packaging: the imports guide's layer examples use the keys the code reads; its Workflow 3 config (`rules:`/`can_import`) reported no violations on any tree and its CI step never failed, and the `?violations` JSON schema now matches the output. A build without git history (a GitHub zip) ships the `help://` topic files and frontmatter schemas. `--language-info` no longer lists the fixed Kotlin and Dart grammar bugs as open (BACK-1858, BACK-2154, BACK-2141).
- Smaller fixes, tooling: `reveal check DIR` resolves each project root once (reveal repo: about 53 s to 47 s) (BACK-1827); `health --help` and `review --help` no longer list `--also-json`, which they reject (BACK-2094); MCP tool failures return actionable diagnostics and log crash details server-side (BACK-1992, BACK-1994).
- An invalid regex in a `~=` or `!~` filter (`ast://DIR?name~=(`, `decorator~=(`, and `markdown://` filters) now fails the query and names the pattern and the regex error; it printed `Results: 0` and exited 0, the same as a valid pattern that matches nothing. A pattern over 200 characters is rejected the same way (BACK-2264).
- `ast://` with `decorator=` that matches nothing now says so when the scan included JavaScript, C++, Dart or GDScript files, whose analyzers do not extract decorators or attributes; the zero may be a gap, not an absence (BACK-2265).
- `calls ?callers=` finds a call made inside a Python `lambda` or a PHP closure or arrow function at module level (`register(lambda: helper())`); it reported no caller, where the same call in JS/TS, or in a Ruby block, already had `<module>` (BACK-2232).
- Go `--sideeffects` reports `req.Header.Get(...)`, `Header.Set`, `Add`, `Values` and `Del` as `http` again. They stopped counting when the bare `header` pattern became PHP-only (BACK-1406, which fixed `header.lower()` reading as http in every language), taking `client-go` http recall from 15/18 to 13/18; the Go-only rule restores the published 96.3% (BACK-2269, BACK-2261).
- `reveal check reveal` (reveal's own source) no longer reports false V017 highs ("0 function node types found") that `reveal reveal:// --check` did not. Rules that judge reveal's source as a whole (every internal rule except the per-file B007) now run on a `reveal://` target only, not on each file of a directory check, which also stops them being counted as run on every file (BACK-2253).
- Markdown anchor links verify the way GitHub resolves them, in both `--links` and rule L001, which now share one slugger. No longer flagged `[BROKEN]`: a heading with an underscore in a code span (`` `Quectel_BG77.cs` ``), `_emphasis_` or a link in it, a duplicate heading (`#dup-1`), and an explicit `<a id="x">` anchor (a 58-file firmware docs tree: 31 findings to 21). Now flagged, correctly: a link that drops the hyphen GitHub keeps for a leading or trailing emoji (`## 🎓 Intro` is `#-intro`, not `#intro`); a 1,424-file docs tree gained 35 such table-of-contents links, and the suggestion explains the rule (BACK-1901).
- `metrics://` reads `.reveal/stats-quality.yaml` from the project root, as the guide says: `metrics://src` and `metrics://src/a.py` ignored a root config that `metrics://.` applied, so one file scored 100 or 10 depending on the path you gave. The nearest file from the scanned directory up to the project root wins, then `~/.config/reveal/`; a score that was computed without your root config will change. `help://schemas/metrics` no longer calls complexity "average functions per 100 lines": it is cyclomatic, from the tree-sitter AST (BACK-2238).
- A flag the URI overrides says so: `reveal "ast://DIR?sort=name" --sort complexity` now prints "--sort ignored on ast:// -- the URI already sets sort=name." where it said `--sort` was "not supported by this adapter", although `--sort` works on `ast://` when the URI has no `sort=` (BACK-1685).
- `help://claude` shows `claude://session/NAME/exchanges` (each prompt next to the final answer it got) and `/digest` in its Quick Start; both were reachable only deep in the Elements Reference (BACK-2208).
- An adapter whose `get_help()` or `get_schema()` raises (a broken plugin, say) is now named, with its error, in `meta.warnings` (type `adapter_help_failed`) of the `help://<adapter>` guide that lost its See Also, and of the `help://schemas` menu or the unknown-adapter list that left it out; the text page prints the warning too. Before, only a log line on stderr said so, and `--format json` read as complete (BACK-2254).
- `help://imports` and `help://patches` no longer send you to retired pages: See Also and Next named `help://depends`, `help://stats` and `help://testability`, and the imports schema note called `deps://` and `depends://` live views. They now point to `help://metrics`, `?importers` and `?external`, and `reveal patches --view pressure`; a test checks every live adapter's See Also (BACK-2213).

## [0.131.0] - 2026-10-07 (sessions azure-glaze-1005, doroxa-1005, fierce-current-1005, divine-giant-1005, prairie-sirocco-1005, monsoonal-downdraft-1005, vivid-gleam-1005, beige-chroma-1006, glossy-fresco-1006, roaring-zephyr-1006, elliptical-blackhole-1006, awakened-banshee-1006, chrome-chroma-1007, contracting-cargo-1007, merging-parsec-1007, coastal-steam-1007, togupevi-1007)

### Added
- **`pip install "reveal-cli[all]"` installs every runtime extra (BACK-1117)** — `git`, `database`, `dns`, `whois`, `mcp` and `html` in one install. `powerpivot` stays opt-in (~100 MB of pandas/numpy, and `xpress9` ships prebuilt wheels for x86_64 Linux only): `"reveal-cli[all,powerpivot]"`. See `reveal help://install`.
- **`help://install`, and `--language-info` for fallback languages (BACK-1116, BACK-1650)** — install and optional-extra guidance has its own help topic; `reveal --language-info <lang>` now answers for languages served by the fallback analyzer instead of only the tier-1 set.
- **`surface://` sees `import.meta.env` and Swift `getenv` (BACK-1349)** — both read the environment and were missing from the env category.
- **`help://search?top=N` and `codex://` `?matches=N` widen a capped list, and the cut says how (BACK-1383, BACK-1384)** — `help://search` stopped at 20 hits and a Codex session search at a fixed snippet cap; `top=0` returns every hit, a negative or fractional value is an error, and a cut names the parameter that widens it.
- **Seven self-check rules in `reveal reveal:// --check` (V036-V042) catch cross-platform test hazards locally (BACK-1705, BACK-1707, BACK-1720, BACK-1739, BACK-1441, BACK-1661)** — fork-dependent and POSIX-only tests, raw subprocess bytes asserted on newlines, POSIX path literals, tree-sitter accessors the 1.8.1 floor lacks, text I/O without `encoding=`, POSIX-only env vars, and a `.relative_to()` result rendered with `str()`. The self-check now also reports an unavailable prerequisite or partial coverage instead of a clean pass, and V030 checks the language count again (it had matched nothing).

### Changed
- **A mode that reads no path refuses one, and `--section` refuses a second element (BACK-1751, BACK-1728)** — `reveal a.py b.py --rules` (also `--adapters`, `--languages`, `--list-schemas`, `--explain`, `--stdin` and 7 more) printed its normal output, dropped both paths and exited 0; `reveal a.md b.md --section X` dropped X and looked for `b.md` inside `a.md`. Both now exit 2 and name the ignored argument.
- **Line numbers count `\n` only, matching `grep -n`, `wc -l` and compilers (BACK-1722)** — reveal split file content with `str.splitlines()`, which also breaks at form feed, vertical tab, NEL, U+2028/U+2029 and the file/group/record separators, so on any file containing one, stats line counts, M101 and every later line number were 1-2 lines off. `stats://` on a C file with two form feeds reported 364 lines where `wc -l` says 362; it now says 362. Numbers on such files shift by design.
- **A flag that reads no element refuses a second path (BACK-1687, BACK-1715)** — `reveal a.md b.md --validate-schema X` validated only `a.md` and said nothing about `b.md`; the same held for 13 element-less flags. They now exit 2 naming the ignored path and pointing at `--stdin`, which validates every path it is given.
- **`diff://` declines resources it cannot compare instead of reporting them clean (BACK-1689)** — a diff of two SQLite databases, env files, JSON or YAML documents answered "No structural changes detected" whatever changed. It now declines.
- **`diff://` compares every element category the analyzer emits, and never reports a silent clean (BACK-1732)** — a Go interface, a Rust struct/enum/trait or a TS interface/type added between two files read "No structural changes detected", exit 0, because only functions, classes and imports were compared. Every other category (interfaces, structs, enums, types, ...) is now compared by name, in file, git and directory diffs and in `reveal review`'s structural summary; a size change counts as a modification. Two files that differ only outside every compared element (a Python module-level constant) carry a `not_compared` warning instead of a clean result.
- **Default outline labels name the owner, `Owner.Name`, in every language (BACK-1652)**; Go named non-struct types join `types` (BACK-1651).
- **`meta.budget.total_available` is the disclosed total, not the page size (BACK-1645)** — `ast://reveal/adapters` reported 200 (one page) where 2,276 elements exist.
- **`REVEAL_MAX_WORKERS` is the one worker-count knob for every pool, and `reveal check` honors values above 4 (BACK-1436)**; `=1` runs serially.
- **B006 accepts a handler that forwards the exception (`listener.onFailure(e)`, `reject(e)`) (BACK-1430)**, and D002 drops low-similarity candidates (BACK-1062): on reveal's own source D002 went from 1,666 to 469 candidates. An inserted guard plus a swapped statement no longer hides a real near-copy from D002: a pair also matches when 70% of its literal tokens line up (BACK-1733; 490 candidates on reveal's own source). Known gap: B006's forwarding test accepts some calls that do not handle the error (BACK-1734).
- **`--stdin` refuses path-reading modes and `--section`, and a closed pipe is quiet (BACK-1764, BACK-1765, BACK-1767, BACK-1774)** — `--stdin --section X` ignored the section; it now exits 2. Special modes (`--rules`, `--adapters`, `--languages`, ...) flush before exiting, so `reveal --rules | head` no longer prints a traceback. Fifteen modes are pinned.
- **Per-file flags refuse a second path (BACK-1773)** — 23 flags that read one file (the HTML, markdown, typed and check families) answered for the first path and dropped the second. They now exit 2 naming the ignored argument, when the second argument is an existing file; a named element keeps working with them.
- **A large markdown section with subsections returns its own text and an outline (BACK-1626)** — `reveal doc.md "Title"` on an H1 returned the whole document (60-132 KB). Past 150 lines it shows the text under the heading, then a numbered Subsections outline, and discloses the `:N-M` range that returns everything. `--head`, `--tail`, `--range` and `:N-M` are never collapsed; leaf and small sections are unchanged.
- **`patches://` rejects a negative or fractional `limit` or `min` (BACK-1671)** — `limit=-1` returned every group, `min=-1` meant no minimum and `limit=1.5` was cut to 1. They are errors now, naming the parameter; `0` keeps its meaning.
- **`reveal check <dir> --max-items` discloses its cut once, in every format (BACK-1545)** — JSON gains a `meta.warnings` truncation entry only when something was cut; the text footer is gone. `patches://` examples disclose their cap through the same renderer (BACK-1662).
- **`stats://`, `overview` and `check` build the M102 import scan once in the parent instead of once per worker (BACK-1429, BACK-1437)** — D005 and T006 ceiling warnings no longer repeat once per worker.

### Fixed
- **`git://` on an absolute directory inside a repo answers for that directory (BACK-1690)** — `git:///abs/repo/src?type=ownership` (and history, log, blame, diff, the file view, `overview://`'s git log) reported the whole repository, labelled as the repository; it now scopes like the relative `git://src`.
- **A UTF-8 BOM no longer breaks Python analysis (BACK-1729)** — a BOM-prefixed `.py` printed "AST parse failed U+FEFF", `reveal check` then reported no issues (a bare `except:` was missed), `stats://` scored it 100 instead of 95 and `surface` listed it unparsed.
- **A recovered tree-sitter parse no longer claims clean-parse trust (BACK-1729)** — JSON, YAML, TOML, HCL, GraphQL, Protobuf and Zig structures said `parse_mode: tree_sitter_full`, `confidence: 1.0` beside `parse_recovered: true`; they now say `tree_sitter_partial`, at most 0.5. The private `_has_errors` key no longer appears in `--format json`.
- **Every install hint names `reveal-cli` and a real extra, double-quoted (BACK-1699)** — hints said `pip install reveal[whois]` (wrong package), `reveal-tool`, or bare `dnspython`/`pygit2`/`pymysql`/`pbixray`; `MCP_SETUP.md` said a base install includes `reveal-mcp` (it needs `[mcp]`). Unquoted `reveal-cli[git]` fails in zsh. A test now checks every hint against `pyproject.toml`.
- **`pack --since` and the `git://` `content~=` search read file names with U+2028, NEL or form feed (BACK-1731)** — git output was split with `str.splitlines()`; `pack` now reads `git diff -z`.
- **`imports://?circular` and I002 find a cycle through `from pkg import submodule` (BACK-1723)** — the import loads `pkg/submodule.py`, but only `depends://` drew that edge, so such a cycle read "No circular dependencies". I002 now resolves through the same import service as `imports://` (it previously missed even `import pkg.b` cycles inside a package); on the pinned corpora the only new findings are 4 real Java cycles.
- **A dead pool worker costs only its own files in `imports://`, I002 and grep (BACK-1726)** — the whole `imports://` run failed, I002 silently re-ran every file in the parent (culprit included), and grep raised; lost files are now reported through each one's failure channel.
- **Text lists say how many items they cut (BACK-1550, first sites)** — `architecture`'s Entry Points, Core Abstractions and Components, `overview`'s core abstractions, `deps`'s top importers and `git://` blame's key hunks showed their first 5 and nothing else (Core Abstractions: 5 of 371 on reveal's own tree). Each now ends `... and N more (--format json lists all)`.
- **nginx: commented-out directives and quoted braces no longer change the answer (BACK-1725)** — `adapters/nginx` read `# server_name old.example.com;` and `# location /ghost` as real domains and locations, and `NginxAnalyzer` listed a server for a commented `# server {` and dropped a `location` that follows a nested `if {}`. Both now read one shared grammar (`utils/nginx_conf.py`): comments, quoted strings and brace matching agree. A regex location with a `{n}` quantifier must be quoted, as nginx itself requires.
- **Rust: an aliased item inside a use-list yields its import edge (BACK-1710)** — `use crate::{d::Thing as T};` produced no edge; `use crate::d::Thing as T;` did.
- **A file lost to a dead pool worker is reported as that, everywhere (BACK-1752, BACK-1753, BACK-1754)** — `imports://`, `architecture`, `overview` and I002 said such files were "parsed with errors"; they now carry a `worker_lost` warning (`files_lost` in `imports://` metadata). A lost script with no import extractor (`.sh`, `.sql`) was counted "unsupported", so `architecture` dropped its structure silently; it is now a lost file. `markdown://` `body-contains` and `claude://` `?search=` add the same warning for files they could not scan, instead of returning only the matches.
- **`reveal review` names the files its hotspot step could not analyze, and is then `incomplete`, exit 3 (BACK-1738)** — they dropped out of the ranking silently. A blocking issue still exits 2.
- **`git://` and `diff://` element source for a blob with a lone `\r`, and CRLF blobs on Windows (BACK-1736)** — `diff://git://m.py@HEAD:m.py target` called an identical file modified and element history missed a commit, because the blob was sliced by line numbers counted with a different newline rule.
- **`reveal a.py b.py --decorator-stats` refuses the second path instead of covering only `a.py` (BACK-1735)**; the refusal hint shows a flag's value (`--stdin --validate-schema SCHEMA`).
- **C# parses on a fresh install with tree-sitter-language-pack 1.21 (BACK-1746)** — the pack knows the grammar only as `csharp`; reveal asked for `c_sharp`, which resolved only after something had already downloaded `csharp`, so on an empty grammar cache every C# file failed to parse. `--explain-file` also stops calling a cached C# grammar "not yet downloaded".
- **Checking a lone file in the OS temp dir or `$HOME` no longer indexes that whole directory (BACK-1744)** — with no project marker, D005 and T006 treated the file's parent as the project: `reveal /tmp/x.py --check` on a 5-line file took 5.8 s (0.49 s elsewhere). Two loose scripts in an ordinary folder still see each other.
- **`reveal check` reports a file lost to a dead pool worker as errored, exit 3, in text, JSON and grep output (BACK-1681, BACK-1717)** — a worker killed by OOM or a native crash dropped its files from the text report (exit 1, `files_errored` 0), and `--format json/grep` re-ran every file in the parent, the culprit included. A worker dying while files were still being handed to the pool sent every format back to that serial re-run; that case, seen only on macOS under fork, is fixed too.
- **`stats://` (and `overview`/`hotspots`) keeps the run when a pool worker dies (BACK-1718)** — the lost files are reported as `analysis_failed` instead of the whole scan failing.
- **YAML keeps its top-level keys after a trailing syntax error; TOML and Dockerfile names with non-ASCII text are no longer cut mid-character (BACK-1096).**
- **`git://` resolves a relative target to its own repository (BACK-1654), discloses the `?limit` window (BACK-1552), and names the `safe.directory` fix when libgit2 refuses a repository's ownership (BACK-1118).**
- **Language fixes:** Ruby's implicit last-expression return (BACK-1482); C++ `TT::probe` names and multi-line Rust signatures (BACK-1655); Swift files that forced parse recovery, 158 to 27 of 2,051 in the corpus (BACK-1484); PHP surface names matched case-insensitively (BACK-1455); a C++ call after a bare macro line (BACK-1320); `--boundary` INPUTS noise for Go, Java, C# and Scala (BACK-1408).
- **`git://repo` given from its parent directory answers for that repository (BACK-1760)** — a relative directory that is a repository root returned 0 commits.
- **An invalid CSS selector given as an HTML element is a non-match, not a traceback (BACK-1766).**
- **`git://` ownership uses the history sort's same-second tie-break (BACK-1426).**
- **nginx: an unbalanced config no longer claims full confidence (BACK-1768)** — an unterminated `server {` or an extra `}` returned confidence 1.0 and no warning; it now returns 0.5 and an `unbalanced_braces` warning.
- **C: a bare `#include "x.h"` resolves to the only nested header of that name (BACK-1669)** — on Redis, import edges went from 584 to 603 of 603 against the GCC oracle; a name with two candidates stays unresolved.
- **D001 skips no-op extension-point hook bodies (BACK-1049)** — 12 detections on reveal's own source became 1.
- **Paths in `tree_view`, `diff://` directory element files, layers and markdown links render with forward slashes on Windows (BACK-1739)** — five sites printed a `.relative_to()` result through `str()`.
- **The cached import analysis is complete and warm runs print the same diagnostics (BACK-1491), and one policy replaces the silent exception handlers (BACK-1638).**
- **Help matches behavior (BACK-1613, BACK-1055)** — `claude://` declares the output types it returns, `markdown://` `?explain` prints its per-term breakdown in text, `help://relationships` describes trace and stats correctly, and four `help://examples` task descriptions now name what their recipes cover.
- **Install and scaffold hints are true (BACK-1770, BACK-1771, BACK-1772)** — the SSL guide no longer recommends installing PyOpenSSL (nothing uses it; the adapter inspects the leaf certificate); the scaffold, analyzer template and guide stop telling you to `pip install tree-sitter-<language>` (grammars come from `tree-sitter-language-pack`); the XLSX guide sample matches the code; the build requires `setuptools>=61`, which the `[project]` table needs.

## [0.130.0] - 2026-10-02

A reliability release. Reveal now has one definition of a failed result, one way to say a list was cut, one file walk, and one place that notes a flag had no effect. Several commands that used to exit 0 on an error now exit 1. Read **Behavior changes** first.

### Behavior changes
- **Errors exit 1.** `reveal calls://src` (no `?target=`), `json://f.json/nokey`, `codex://typo`, and `claude://` or `codex://` on a machine without those tools returned an error result and exited 0. A URI that fails under `--stdin` or `@file` was skipped with exit 0; the run now exits with the worst URI's code. `trace://` with a mistyped path, `nginx://host/upstream` (and `/ports`, `/auth`, `/locations`, `/config`) on a host with no config, a malformed XML file or notebook, and `reveal diff://a.py:b.py/nope` for an element neither side has all exit 1 (BACK-1059, BACK-1520, BACK-1525, BACK-1526, BACK-1556, BACK-1524, BACK-1592, BACK-1590, BACK-1639).
- **On a failure, text mode prints nothing on stdout.** The error appears once on stderr, JSON gets its full envelope, and `--also-json` is written. `render_error` is gone from renderers, so a third-party renderer that defines it is unaffected (BACK-1553).
- **Element diffs:** `reveal diff://a.py:b.py/foo --format json` answers `"type": "diff_element"` and puts the verdict in `change` (`modified`, `added`, `removed`, `unchanged`). Scripts that read `.type` should read `.change`. `not_found` is gone (BACK-1637, BACK-1639).
- **`--fields` selects by one rule on every adapter:** a top-level key first, else a key of the items of every list that has it. The envelope (`contract_version`, `type`, `source`, `source_type`, `meta`) is always kept, and a name that matches nothing gets a `fields_unmatched` warning. JSON only; text output stays whole (BACK-1607).
- **Paths are spelled as you typed the target, with `/` on every OS.** `reveal 'stats://src' --format json` said `"source": "/home/<user>/.../src"` and now says `src`. A relative input gives relative paths; an absolute input stays absolute. JSON consumers that read `source` or file fields as absolute paths should resolve them from their cwd (BACK-1366, BACK-1586).
- **Cut lists say so in one way:** a `meta.warnings` entry `{"type": "truncated", "field", "shown", "total", "cause"}`, printed once after the result as `⚠ Truncated functions: showing 2 of 12`. `stats://`, `markdown://` and `json://` moved their truncation from a top-level `warnings` list into `meta.warnings`, and `structure._budget` is replaced by the same entry (BACK-1059, BACK-1564, BACK-1548).
- **`--exclude`, `REVEAL_IGNORE` and config `ignore:` use gitignore syntax in every command:** a bare name matches at any depth, a slash anchors to the analysed path, `**` spans directories, `!` re-includes. Narrower than before: `*` no longer crosses a slash, so write `src/**/*.py` (BACK-1576).
- **`--grep` shows `LINE: text` for each hit** and the text view stops at the first 100 hits, with `⚠ Truncated hits: showing 100 of N — use --all or --max-items N`. JSON groups gain `hits: [{line, text}]` (BACK-1602).
- **`--head`, `--tail` and `--range` on a file** cut its lists and say so. `reveal page.html --head N` no longer prints the first N raw lines (use `reveal page.html :1-N`). `get_structure()` callers now get every jsonl record, csv row and xml child, so `reveal f.jsonl @15` works (BACK-1548).
- **`reveal ssl://host --expiring-within 30`** now runs the health check and exits 1 on a certificate expiring in that time. An SSL batch exits 2 on any failure and 1 on any warning, like the per-host check (BACK-1593, BACK-1557).
- **`--select` or `--ignore` with an unknown rule code** exits 2 naming it; it used to report "No issues found". MCP returns an error (BACK-1605).

### Added
- `sqlite://DB --check` runs `PRAGMA integrity_check` and `foreign_key_check` and answers `sqlite_health` (exit 0 clean, 1 foreign-key violations, 2 integrity failure). The schema and overview already offered it, but the flag was dropped (BACK-1637).
- `reveal doc.md "Section" --outline` lists the headings inside a markdown section, so a big section can be surveyed before it is read (BACK-1625).
- Options may come before a subcommand's name (`reveal --format json overview .`). The command line is parsed once, so `-qc` copies correctly and MCP provenance records the equivalent CLI command (BACK-1058).
- `--stdin --batch` answers each URI exactly as `reveal <uri>` does. An entry's status is `error` when that exits 1 and `not_applicable` when the query declines, counted in `summary.not_applicable` (BACK-1554).
- `--limit` appears under Navigation in `reveal --help`. `--rules`, `--languages` and `--adapters` print JSON for `--format json` (BACK-1613, BACK-1606).

### Changed
- `--grep` over a directory is 3-8x faster and repeat runs no longer re-parse (Home Assistant tests, 11,897 files: 13.8 s to 3.6 s, 1.4 s warm; 1,420 markdown files 6.7 s to 0.86 s warm). Output is byte-identical (BACK-1558, BACK-1559, BACK-1560, BACK-1562, BACK-1563).
- One file walk. The tree, `--files`, `--grep`, `pack://`, `markdown://`, `diff://`, `surface://`, `contracts://`, `patches://`, `depends://`, `imports://` and the project-wide rules each had their own skip rules, and none honoured `REVEAL_IGNORE`. They now share one walker, so `reveal DIR --grep X` searches what `reveal DIR` shows. `markdown://` no longer lists `node_modules/` or `.venv/` (BACK-1577, BACK-1581, BACK-1580, BACK-1516, BACK-1223, BACK-1578).
- Subcommands honour `REVEAL_IGNORE`. Every subcommand that walks a tree accepts `--exclude` (`architecture`, `contracts`, `deps`, `pack`, `surface`, `testability`, `trace` gained it) (BACK-1539, BACK-1517).
- A flag or query key the command did not use now gets one note on stderr (`Note: --limit has no effect on sqlite:// queries -- not supported by this adapter.`), on the URI, bare-path and subcommand forms alike. Notes that wrongly said a working flag was ignored (`--name`, `git://…&element=`, `claude:// --since`, `help://search?search=`, `json://?keys`) are fixed (BACK-1514, BACK-1537, BACK-1634, BACK-1604, BACK-1542, BACK-1549, BACK-1569).
- Cut lists are now disclosed in places that showed a partial list as the whole: `hotspots`, `stats://`, `overview://`, `patches://`, `testability://`, `calls://`, `imports://`, `depends://`, `xlsx://`, `help://search`, `reveal review`, the `git://` branch and tag lists, and `--max-items` on a result with several lists (BACK-1543, BACK-1544, BACK-1551, BACK-1498).
- `git://` history walks once: `?sort=` is applied to all of history before the cut, `reveal git://.` honours `?limit` and `--all`, a walk that fails partway exits 1, and a cut history says `showing 3 of 4+` (BACK-1547).
- Help matches what ships. MCP tool descriptions, `help://` pages, the README and BENCHMARKS were corrected (`reveal_check` lists all 14 rule series; structure costs ~150-750 tokens and an element ~100-600; `pack` returns names and structure, not a raw-content dump). Counts and token costs now come from the live tool or are tested against it (34 URI adapters, 10 MCP tools). Documented flags that did nothing (`deps://?top`, `--only-failures`, `--advanced`) were fixed or removed (BACK-1606, BACK-1608, BACK-1609, BACK-1610, BACK-1612, BACK-1613).
- The outline nests Go receiver methods and Rust `impl` methods under their type, and a member on its container's line under the right owner (BACK-1632, BACK-1649).
- Maintainers: CI now counts violations that may only fall (re-implemented walkers, tree-sitter imports, `exit` and `print` outside their seam, over-complex functions, broad exception handlers), and adds golden-text tests for the five core operations and an adapter contract harness (BACK-1512, BACK-1601).

### Fixed
**Outline and element extraction**
- Hidden or mislisted: C/C++ enums, unions and namespaces; Rust `mod`; PHP and C# `namespace`; Ruby `module`; GraphQL operations and fragments. They are listed, nest their members, and extract by name (`App.Models`, `Outer.shared`). A nested type resolves as `Parent.Child` in every language (BACK-1648, BACK-1636, BACK-1629, BACK-1416).
- C/C++ no longer lists every `struct X` mention as a definition, an extracted struct keeps its closing `;`, and `#include` lines no longer split the outline (BACK-1627, BACK-1630, BACK-1323).
- An extracted method keeps its first line's indentation and a decorated Python definition starts at its first decorator (BACK-1597, BACK-1478). Decorated definitions list in source order. An empty file prints `(empty file)`, and a one-line element reads `1 line` (BACK-1416, BACK-1631).
- Control-flow views (`--outline`, `--loopmap`, `--catchmap`, `--exits`) now show Kotlin, Swift, Scala, Lua, Ruby and Bash body-first loops, Go switches and `select`, PHP `match` (now scored per arm), Java try-with-resources, Kotlin and Scala `try`, Rust and Kotlin `return`/`break`/`continue`, and print the whole exit statement. Swift `do/catch` and Lua `do … end` are no longer counted as loops (BACK-1527, BACK-1528, BACK-1529, BACK-1530, BACK-1541).
- Markdown section extraction uses one heading matcher: `## Install`, `## 2026` and `A|B` with a repeated heading work, `:500` past the end is an error, and a miss offers "Did you mean". `--head`, `--tail` and `--range` now cut an extracted element or section (BACK-1625, BACK-1626).
- `reveal page.html` prints the document summary instead of only the header, a header-only CSV lists its columns, and invalid JSON, YAML, TOML, HCL, GraphQL, Protobuf, Zig and Dockerfile files now say "Parse recovered" instead of printing a clean outline (BACK-1416, BACK-1589).

**Failures that read as clean results**
- Reading failures are now disclosed instead of hidden. `stats://` names files whose analysis crashed (`stats://one_file.py` reported 0 files with exit 0), `xlsx://` reports unreadable workbook parts, `reveal pack --content` shows `unreadable` or `structure analysis failed` for a file, `python://doctor` names a check that crashed, and `ssl://`/`nginx://` audits list configs they could not read (BACK-1614).
- Self-check rules that could not read their data no longer report a clean result, and 123 broad `except` handlers now catch only what their body can raise or report what they skipped (BACK-1614, BACK-1083).
- `surface://` and `contracts://` list a file whose grammar is missing under `unparsed_files` instead of reporting "no surface" or "0 contracts" (BACK-1045, BACK-1588).
- An unknown `?sort=` field gets an `unknown_sort_field` warning, and `json://?sort=` reports `sort_failed` for mixed types. `reveal DIR --grep X` says how many entries `.gitignore` hid instead of "No matches found" (BACK-1644, BACK-1614, BACK-1546).
- A partial parse printed 364 stderr lines on a cold run and none on a warm one. `overview` and `architecture` now carry one `partial_parse` warning, cold or warm (BACK-1598).
- `reveal check <dir> --also-json` wrote `scan_disclosures: []` (complete) for a capped scan; the artifact now matches `--format json` (BACK-1587).

**Wrong answers**
- `claude://` was validated against 10,021 sessions: token totals were wrong in about 95% of them (usage is now grouped by message), bash-mode output and meta records no longer count as prompts, `/exchanges` no longer drops answers, and a directory with several transcripts names the others. `codex://` was validated against 138 sessions: `codex://config` printed secrets in `args`, `--api-key=…` and URL credentials (now redacted), shell commands were read as 0 in 76 sessions, and 29 sessions crashed on `"info": null`. Current Codex CLI sessions (since 2026-08-09) read 0 turns before this fix (BACK-1623, BACK-1566).
- `xlsx://…&format=csv` stopped at row 20 and stripped leading numbers. It now exports every row, `?sheet=` counts from 0 and prefers an exact name, `?range=` takes `B:D`, `5:7` and `B2`, and `?formulas=true` works (BACK-1608).
- `reveal hotspots <package-dir>` marked every function "no test found" in a `src` layout, `deps` listed every name on an import line as unused, and C/C++ standard-library headers were counted as third-party packages (BACK-1370, BACK-1371, BACK-1427).
- `reveal check <file>` gave different answers depending on how the path was spelled and where it ran (423 of 639 files differed); I002 missed real cycles in a project with an in-tree `.venv`; D005 found nothing in a project under a dot-directory; a package named `env` or `venv` was skipped as a virtualenv; M102 named orphans by the wrong module; and a `go.mod`, `Cargo.toml` or `Gemfile.lock` above the project became its module root (BACK-1571, BACK-1579, BACK-1578, BACK-1582, BACK-1372, BACK-1054).
- `reveal check` listed detections in a different order on different checkouts; rules now register in path order (BACK-1540). Config, tsconfig, workspace and schema caches no longer answer for the first directory a process used after a `chdir` (BACK-1568, BACK-1571).
- `overview`'s text language census contradicted its JSON (`.h` files counted as C). `depends://` and `imports://` use one walk and gained 68 resolved imports on Elasticsearch (BACK-1428, BACK-1580).
- `help://schemas/help` failed though the index listed it, `reveal reveal://<file> <element>` never extracted, element results from `env://` and `python://` carried no `type` or `contract_version`, and `--language-info` called every explicit analyzer "Full Language Support" (BACK-1643, BACK-1565, BACK-1591, BACK-1421).
- `reveal hotspots`, `reveal pack --format json` and the other subcommands now print cut lists and use the same contract version as their URI forms (BACK-1544).
- `reveal DIR --grep X --ext md` searched every file type; `--ext` now keeps the files `reveal DIR --ext` lists (BACK-1633). With breadcrumbs on, every run after the first ended in orphaned hint lines under no lead (BACK-1628).
- `python://doctor` reported "clean" for a project under a directory named `venv`, `env` or `.cache` (BACK-1583). `reveal reveal://analyzer` (a typo) printed the full structure and exited 0; an unknown section now exits 1 and names the real ones (BACK-1521, BACK-1522, BACK-1523).
- A large guide's first screen could show no command at all; the first screen now runs until it shows one (BACK-1613).
- The CHANGELOG had no 0.94.0 or 0.103.0 heading because two release preps renamed the previous heading; both are restored (BACK-1477).

## [0.129.0] - 2026-09-25

A fixes release. Reveal stopped analysing files git ignores, stopped silently dropping flags it could not apply, and stopped listing only the first of several same-named definitions. Read **Behavior changes** first.

### Behavior changes
- **Git-ignored files are no longer analysed.** `ast://`, `calls://`, `hotspots`, `imports://`, `depends://`, `surface`, `contracts`, `pack`, `markdown://` and the tools built on them counted generated code, build output and scratch trees as source, and `--no-gitignore` did nothing there. They now ask git itself (`git ls-files --others --ignored --exclude-standard --directory`), so a tracked file is never skipped, nested `.gitignore` files, `.git/info/exclude` and the global excludes file are honoured, and `--no-gitignore` works everywhere. `stats://` on tia stopped dropping 19,292 committed files and now walks in 3.7 s instead of 17.3 s (BACK-1386, BACK-1485).
- **An explicit `--format` is honoured or rejected.** `--format grep` and `typed` printed the text rendering on most adapters and subcommands; each adapter's declared `output_formats` is now enforced and anything else exits 2 with the supported list. `--also-json PATH` wrote nothing for the file view, directory listings, `--grep` and most subcommands; those now exit 2 pointing at `--format json` (BACK-1425).
- **`--limit N` becomes the adapter's own `top=N`** on `hotspots://`, `calls://`, `depends://` and `testability://` (it answered "Unknown query param 'limit'"). `--limit 0` and `top=0` mean no cap, and `hotspots --top 0` no longer prints "Code quality looks good". `--limit`, `--head` and `--tail` reject negative values, and `calls://?rank=callers&top=N` no longer clamps N to 100 (BACK-1496, BACK-1505, BACK-1345).
- **A huge file's text outline is capped.** `reveal FILE` lists at most 500 items per category and ends with `Truncated: functions 500 of 150000`; a minified or bundled file is capped at 50. JSON, `--typed` and `pack` are never capped implicitly (BACK-1424).
- **Errors exit 1 instead of printing a traceback or answering anyway:** `reveal FILE :N` past the end of the file (its "Next element" hint now points at the next outline item), an unreadable (`chmod 000`) file, and `--language-info` with an unknown language (it also resolves slugs now, so `--language-info csharp` finds C#). `reveal check` on an unreadable file exits 3 (BACK-1422, BACK-1424, BACK-1426, BACK-1421).
- **The published language count is 51, not 81.** `reveal --languages` printed one row per extension. It now prints one row per language (44 explicit analyzers plus 7 tree-sitter fallbacks, counting formats such as CSV, JSON and XLSX). In `help://languages` JSON, each `explicit` entry is one language with an `extensions` list (BACK-1441).
- **`diff://a.py:b.py foo` compares the element's source,** so `return 1` to `return 10` is a `body` change, shown as a unified diff, not "identical". The documented `diff://a.py:b.py/element` form now works (BACK-1492, BACK-1473).
- **A name defined twice lists every definition.** `reveal a.py pop` with `A.pop` and `B.pop` showed `A.pop` and never mentioned `B.pop`. The pick is unchanged, but a stderr note, JSON `candidates` and MCP now list all matches with an address that selects each (a qualified name, or an exact `:START-END` span). Across 15 languages 1,349 of 10,488 outline names were ambiguous (BACK-1400).

### Fixed
**Outline and element extraction**
- Whole declaration kinds were missing from the outline and from by-name extraction: C# enums, properties, indexers and delegates; Dart mixins, extensions, enums and typedefs; Scala traits, objects, enums and type aliases; Java enums and `@interface`; PHP traits and enums; Rust enums and `type` aliases; Swift and Kotlin type aliases. A 400-file sample gains 621 C# properties, 155 Scala objects and 239 Rust enums (BACK-1409).
- JS/TS: `#private` methods, object-literal methods, `module.exports`/`exports.x`, `A.prototype.m = …` and `var f = function () {}` are listed and extract (`Svc.#normalize`, `api.load`, `A.m`) (BACK-1410).
- Forms that returned "not found" now resolve: Rust `Foo.bar` when a `struct Foo` precedes the `impl Foo`, `Type.method` for trait impls, C++ out-of-line `FileAccess::get_bytes` as `FileAccess.get_bytes` or the bare name, C++ operators and destructors, `Outer.Inner.method`, members of enums, traits, protocols and Scala objects, and a dotted YAML/JSON key or markdown heading (BACK-1400).
- Config, data and schema files listed elements that `reveal FILE NAME` could not return (INI and systemd sections, notebook cells, JSONL records, protobuf messages, GraphQL types, HCL blocks, XML tags). They now return the whole element; 984 of 2,345 listed elements failed before and 0 after. `reveal log.jsonl 42` returns record 42 (BACK-1411, BACK-1511).
- Go listed an `Interfaces` entry named `string` for every `map[string]interface{}` (900 Kubernetes files: 15 bogus entries to 0), and `reveal f.go FIFO` printed `struct {` without its name (BACK-1415).
- Outline signatures no longer keep a same-line body or stop at the first line: C, Kotlin, Swift and C++ constructor initializer lists. Signatures containing a brace or `=>` fell from 3,267 to 277 across 22,000 functions (BACK-1415).
- Markdown setext headings (`Title` over `====`) were invisible to the outline, section extraction and L001 anchor checks; a `# comment` inside a code fence could match a section name (BACK-1412). SQL objects were all named after their schema (`public`); they are now `public.users` and extract by that name (BACK-1413).
- Python `.pyi` stubs open with the Python analyzer, and `import X as X` counts as a re-export, not an unused import (BACK-1467).
- C/C++ `--boundary` and `--deps` reported every uninitialised local (`int rv; char buf[6];`) as a function input (BACK-1407).
- `--sideeffects` and `--boundary`: a variable named `header` or `cursor` made any call HTTP or database I/O in every language (about 7,000 non-PHP call sites), `exit`, a bare `die` and Ruby's bare `raise`, `exit` and `abort` were not exits, and `surface` listed `process.env.hasOwnProperty` as an env var. Measured recall is unchanged (BACK-1406).
- `reveal testability` labelled functions with boundaries they do not touch (Elasticsearch functions with 3+ categories: 78 to 0; reveal itself 532 to 29). Categories now come from the function's own calls, and the `notification` category is gone (BACK-1402).

**Routes and surface**
- `surface` listed routes without their controller's prefix (ASP.NET `[Route]`, Spring `@RequestMapping`), dropped stacked `[HttpHead]` and extra route templates, and gave `ANY` or `?` for explicit verbs. Prefixes now join (including from a base class in another file), tokens are substituted, and Jellyfin's 21 `?` paths went to 0 (BACK-1418).
- WordPress REST routes: 84 of 86 were missing from `surface`. Namespaces and routes are now evaluated through `.`, `sprintf`, `$this->namespace` and constants (2 routes to 86). Rails: Discourse went from 9 of 1,120 routes to 1,120 of 1,120, interpreting `resources`, `namespace`/`scope`, `member`/`collection`, `mount` and engine routes, with a `condition` on routes inside `if`/`unless` (BACK-1417).
- Regions where tree-sitter lost sync were reported as real code. Files with error recovery are now listed (`recovered_files`, `W-SURFACE-3`) and affected entries are tagged `[parse-recovered]`: 1,402 of 2,978 Godot C++ files parse with recovery (BACK-1480).

**Calls, trace and dead code**
- `calls://?root=X&depth=N` merged same-named functions into one walk (Home Assistant: 301 merged entries). It now walks each definition, lists an unresolved name as `ambiguous` with its candidates, and `trace --from poll` finds a C++ out-of-line `Cls::poll` (BACK-1442, BACK-1400).
- `calls://?uncalled` listed PHP magic methods (`__wakeup`, `__clone`, `__call`, …) as dead code, 64 of WordPress `wp-includes`' entries (BACK-1443).
- `calls://path:name` always failed with "Path not found" since 0.128.0, `calls://?callees` with no name crashed, and `?callees=X&depth=3` silently ignored `depth` and now warns (BACK-1499, BACK-1488, BACK-1504).

**Flags and parameters that did nothing**
- `--head`, `--tail` and `--range` do nothing on results with several lists; `hotspots://` and `reveal://` now slice each declared list and say which. `--sort` and `--limit` no longer break `env://`, `python://`, `help://`, `cpanel://`, `domain://` and `diff://` (BACK-1497, BACK-1385).
- `--exclude` patterns containing `,` were split and excluded nothing; `,`, `&`, `=` and `%` are now escaped. `overview`'s Architecture section ignored `--exclude` (BACK-1380, BACK-1495).
- `ssl://host --check --only-failures` ignored the flag for a single host, `autossl://DOMAIN --all` never lifted the 20-row cap, and `--grep 'A\|B' --format json` returned zero hits with no explanation (it now carries a `hint`) (BACK-1220, BACK-1381, BACK-1490).
- Three queries answered as if a parameter had been applied: `git://f.py?message~=X` (needs `?type=history`), `surface --type routes` typos (now an error listing valid types), and `git://` history returning `limit - offset` commits (BACK-1504, BACK-1506).

**Caches and processes**
- The disk cache served results computed by old code after an extractor edit or a `tree-sitter-language-pack` upgrade. It is now keyed on a fingerprint of the code that builds each entry, so no `rm -rf ~/.reveal/cache` is needed; only the 4 most recent builds are kept (BACK-1294, BACK-1328).
- Worker processes outlived a killed reveal (a CI timeout piled up 272 of them); each worker now exits when its parent does (BACK-1501).
- A repository nested in another project was scanned as that project: `reveal review HEAD~1..HEAD` in a vendored repo ran I002 and T006 over the parent's 4,368 files. A package marker now counts only inside the nearest repository (BACK-1434).

**Output and help**
- `git://` history listed same-second commits out of order, and directory history and timelines printed raw JSON in text mode (BACK-1426, BACK-1502).
- `reveal check` exited 3 on every Dockerfile because a file was parsed without its final newline (BACK-1500).
- Help examples: an audit ran 716 of the 812 printed examples. About 600 left a URI with `?`, `&`, `>` or `[` unquoted, so pasting `reveal json://data.json?age>25` wrote a file named `25`. Examples are quoted and a test keeps them shell-safe; `--agent-help` opens with a task-to-command table (about 1,200 tokens, down from 2,500); every stated help cost now matches the live size (BACK-1509, BACK-1510).
- `help://<guide>/<heading-words>` opens that guide section; headings inside fenced code are no longer headings, and the error lists only the sections that adapter has (BACK-1507).
- Hints that did not run now do: `overview` and `hotspots` print a path that runs from the cwd, `imports://reveal/` keeps its scope, a file outline suggests extracting the first function by name, and a failed `diff://` between git refs prints runnable next steps (BACK-1508, BACK-1503).
- `reveal FILE fn | head` printed `BrokenPipeError` and exited 120; `import reveal.rendering` failed with a circular import when it was the first reveal import; `--languages` no longer promises "functions, classes, imports" for the 7 fallback languages (BACK-1510, BACK-1447).
- `surface` on one file by absolute path printed locations as `.:N`, and `imports://` on a directory holding one file called it a "single-file scan" (BACK-1488).

### Known gaps carried forward
- `diff://a.py:git://f@ref/elem` does not split the element off a `git://` right side; use `diff://a.py:git://f@ref elem` (BACK-1494).
- The 7 tree-sitter fallback languages (elm, erlang, haskell, objc, ocaml, r, verilog) have a best-effort outline that may be empty or misnamed (BACK-1447).
- `classify://` reports provenance as `'first_party'` where every other adapter uses `null`; 4 tests are still skipped on Windows CI only (BACK-1271).

## [0.128.0] - 2026-09-24

A large release. It fixes a regression that shipped in 0.121.0 through 0.127.0 (a file with any syntax error lost all of its imports), makes `calls ?uncalled` far more accurate outside Python, unifies complexity scoring, and stops about 20 CLI flags from being silently ignored. Read **Behavior changes** first.

### Behavior changes
- **Complexity scores moved.** C901 now uses the same per-function score as `ast://` and `stats://` in every language (Python was re-scored with `mccabe`, which ignores boolean operators and ternaries; the dependency is gone). `&&`, `||`, `??` and `?:` count everywhere and a catch-all arm (`default`, `else`, `_`) never does. Switch arms no longer double-count (JS switch with 2 cases 5 to 3, Python `match` with 2 cases 6 to 4), Go switch and `select` arms count, and a Ruby `if` scores 2 not 3. Thresholds tuned against the old numbers may need a nudge: about 50 of 3,900 functions in reveal's source cross its threshold differently (BACK-1081, BACK-1289, BACK-1298, BACK-1301, BACK-1284).
- **`reveal review` can be trusted as a CI gate.** An unknown revision (`main..nonexistentbranch`) or running outside a git repository printed "Ready for review ✅" with exit 0; both now exit 2 with the reason. A quality check that crashed or could not analyse files now exits 3 (`incomplete`). Severity `high` now exits 2 like `error`, so a gate that accepts exit 1 for bare excepts, circular imports or S001 findings will now fail. JSON gains `overall_status` (`pass`/`warn`/`fail`/`incomplete`) and `exit_code`, and the CI gates in SUBCOMMANDS_GUIDE are rewritten and tested (BACK-1401).
- **A mistyped path exits 1.** `imports`, `ast`, `surface`, `calls`, `depends`, `deps`, `overview`, `hotspots`, `testability`, `architecture`, `contracts` and `pack` read a nonexistent path as a clean, empty result with exit 0. They now print "Path not found" (BACK-1321).
- **`reveal check` no longer reports "No issues found" for checks that never ran.** Single-file `check` and the MCP `reveal_check` tool now print the W-CAP disclosures that recursive `check` already printed (JSON: `scan_disclosures`). Malformed JSON, YAML, TOML, XML, notebooks and JSONL report "file did not parse cleanly" and exit 3 on a recursive check. `imports://?unused` and `deps` print "Unused imports not checked" for the 12 languages with no unused-import detection instead of a ✅ (BACK-1466, BACK-1404, BACK-1398).
- **`REVEAL_FORMAT` works.** It was documented but never read; it now sets the default `--format` everywhere, and an explicit `--format` still wins (BACK-1362).
- **`depends://` JSON paths are relative to the scan root:** a file target's `source` and `target`, a directory target's `source`, and a PHP include dependent's `module` leaked the local filesystem layout and username (BACK-1462).
- **The supported-language count is 81, not 89.** `reveal --languages` listed ten languages reveal could not open (Julia, Perl, Nim, Crystal, Scheme, VHDL, Nix, Thrift, GLSL, CUDA) and left out Objective-C and SystemVerilog. It now lists exactly what routes (BACK-1255).
- **`ast://?sort=-lines` sorts** (it matched nothing and returned an arbitrary 200), and a sort field no result has adds an `unknown_sort_field` warning (BACK-1423).

### Added
- Python-only features are declared. `ast://?show=dict-heatmap`, `?show=dict-schemas`, `?reveal_type=`, rule T006 and `--typed` silently analysed only the `.py` files of a mixed tree; they now add a `W-CAP-1` warning naming what was skipped. `reveal --language-info <lang>` lists the Python-only features that language lacks (BACK-1283).
- `ast://?show=dict-schemas` clusters untyped-dict reads across functions into shapes read in 2+ places, and names any TypedDict that already covers a shape plus the keys its readers use that it does not declare. On reveal's source the top result is the analyzer element record: 39 readers in 27 files, `ASTElement` covering 71% (BACK-1288).
- `surface://` finds subprocess calls in 8 more languages (Go 228 sites, Ruby 162, Python 34, C# 32, Java 27, Rust 5 on the pinned corpora), socket clients (Go `net.Dial*`, Rust `TcpStream::connect`, Ruby `TCPSocket`, C# `TcpClient`, Swift `URLSession.shared`), and Ruby and Swift file writes. Each language and category is `rules`, `scanner`, `not_applicable` or `not_implemented`, so an empty category is distinguishable from a clean one (BACK-1319, BACK-1332, BACK-1333, BACK-1334).
- `reveal surface --by dir` (`surface://?by=dir`) counts entries per directory and category, showing which layer owns database access, shells out or reads the environment (BACK-1337).
- `pip install reveal-cli[dns]` installs `dnspython`, which `domain://` needed but never declared; `domain://` prints that hint when it is missing.

### Changed
- `calls ?uncalled` reports far fewer false dead-code entries outside Python. A function used as a value (a C `qsort` comparator, C++ `&Class::method`, Go `wg.Go(l.run)`, Java `X::m`, a C# `+= OnEvent` handler, a JS callback or export, a PHP hook string, a Ruby `before_action :x` symbol) counts as used. Measured with 0 entries added: Godot `scene/2d` 805 to 20, VS Code `src/vs/base` 1,125 to 189, Redis 1,372 to 757, Discourse `app` 2,519 to 1,423 (BACK-1391).
- `calls ?uncalled` knows more entry points. Constructors, overrides (`override`, `@Override`) and framework-invoked methods are excluded for Java, C#, C++, Kotlin, Swift and Dart; NestJS, Angular, Spring and JAX-RS decorators and `main` in Java, Kotlin and C# count; JUnit3 `test*` methods and Rust trait-impl methods are skipped; Go and Rust `main`, `init` and test functions are excluded; JS/TS test callbacks and `get`/`set` accessors no longer count (VS Code 3,631 to 1,124). Out-of-line C++ methods (`Foo::run`) now match their bare call sites (Godot `scene/2d` 1,779 to 976) (BACK-1273, BACK-1274, BACK-1286, BACK-1290, BACK-1291, BACK-1390, BACK-1392).
- `ast://` `--calls`, `--sideeffects` and `--boundary` now agree with `calls://`: Ruby paren-less calls, Java `new Foo()`, Dart constructors and receivers, Kotlin, Swift and Zig first arguments, Lua calls inside anonymous-function arguments, Rust calls inside macro arguments (`format!`, `vec!`, `assert_eq!`), Ruby calls used as a receiver (`params.require(:key)`), and parenthesised JS/TS callees. Nav-versus-analyzer agreement on real corpora: Dart 0.44 to 0.997, Java 0.86 to 0.9996, Swift 0.95 to 0.994, PHP and Kotlin to 1.0 (BACK-1297, BACK-1299, BACK-1302, BACK-1305, BACK-1307, BACK-1308, BACK-1309, BACK-1310, BACK-1313, BACK-1393).
- `imports://` and `deps` classify stdlib imports for Go, Rust, Java, Kotlin, Scala, C# and JS/TS (Go kubeadm 972, Rust milli 539, Java 893, VS Code base 180 stdlib imports were `unresolved` third-party before), and scanning a directory named like a stdlib root (`src/main/java`) no longer hides stdlib imports (BACK-1275, BACK-1278).
- One shared "is this a test file?" rule serves `overview`, `architecture`, `imports ?entrypoints`, M102, `surface` and `testability`, and `hotspots` `has_test_hint` follows Go, Rust, JS/TS and JUnit test conventions; a language with no known convention reports `null` with a warning instead of a false "untested" (Go kubeadm top-10: 0/10 to 10/10) (BACK-1276, BACK-1277).
- `ast://?show=dict-heatmap` sees untyped dicts beyond annotated parameters (reveal's tree: 307 to 1,746 candidates), and T006 matches TypedDicts from anywhere in the project, not just the same module. A default `reveal check` of a directory reads each `.py` once more to build the index (0.4 s on 484 files) (BACK-1288).
- `pack`'s entry-point bonus and `architecture://` barrel filtering are per-language (`Main`, `Program.cs`, `go.mod`, `pom.xml`, JS/TS `index.*`, Rust `mod.rs`, Go `doc.go`), and `Makefile` and `Dockerfile` now earn the root-config bonus (BACK-1287).
- `import reveal.treesitter` loads 91 modules instead of 303 and takes 0.13 s instead of 0.31 s (library use only) (BACK-1359). `surface://` categories run on one rule-table engine; output is site-for-site identical except a few deliberate fixes (BACK-1329, BACK-1330, BACK-1331, BACK-1346).

### Fixed
- **A file with any syntax error lost all of its imports and symbols (regression, 0.121.0 to 0.127.0).** `depends://`, `imports://`, `deps`, `architecture` and I002 dropped every edge from it. Macro-heavy C and C++ hit this constantly: Redis `util.h` showed 4 importers instead of 11, and import recall fell to 47% on curl, 56% on Godot `core/` and 79% on TigerBeetle. Imports outside the error region are kept; the file is still marked as partially parsed, so I001, I002 and I008 skip it (BACK-1460).
- **Windows and non-UTF-8 locales: crashes and silent data loss.** On Windows (cp1252) or under `LC_ALL=C`, nginx rules N002/N003/N008-N010 crashed on non-ASCII includes, `git://` blame's ignore-revs file errored, `stats-quality.yaml` thresholds were dropped, `--grep` for a non-ASCII pattern found nothing, and `--help`, `check` and `git://` raised `UnicodeEncodeError`. All 51 text-I/O sites now use explicit UTF-8 and output falls back to `errors='replace'` (BACK-1350, BACK-1351, BACK-1352).
- **About 20 CLI flags were accepted and silently ignored.** `--copy` copied nothing on any subcommand; `--all` did not lift the default cap on `hotspots://`, `ast://`, `calls://`, `patches://`, `stats://`, `testability://`, `git://` or the `architecture` and `deps` reports; `--verbose` did nothing on several subcommands and URIs; `--since`/`--until` never reached `codex://` or `stats://`; `--no-gitignore` never reached `classify://`; `reveal <dir> --meta` counted `.git/` internals. Every flag is now honoured or classified not-applicable, and CI checks the matrix. `.reveal.yaml` `ignore:` and `REVEAL_IGNORE` now reach `imports://`, `deps` and `architecture://` (BACK-1229, BACK-1361, BACK-1362, BACK-1375, BACK-1379).
- Unused-import false positives: JS/TS (VS Code `src/vs/base`: 79 of 80 flags false, now 1; side-effect imports, `import()`, `{ a as b }`, inline `{ type Id }`, parameter defaults and shorthand properties), Rust (Meilisearch 51 flags to 7; parameter types, `impl Trait for T`, `use X as _`, trait imports used for methods) and Go (versioned imports like `k8s.io/api/core/v1` used as `v1.Pod`). I001 quotes the import as written for every non-Python language. `imports://?unused` and I001 now share one decision (BACK-1395, BACK-1396, BACK-1397, BACK-1066).
- C++: functions returning a reference were dropped or named after their return type (Godot: 0 of 282 right before, 282 now, 159 newly extracted, 557 names corrected), and a quoted `#include "x.h"` could resolve to another project's header (Redis `src/rand.h` dependents 10 to 2, the true count). `calls ?uncalled` no longer lists nearly every out-of-line method as dead (BACK-1432, BACK-1469, BACK-1390).
- `reveal trace` merged every same-named function into one frame. Frames are now one per definition in call order, a callee with several definitions resolves to the caller's file then its imports, and otherwise is marked `[ambiguous: N definitions]` (BACK-1399).
- Python 3.14 files (PEP 758 `except A, B:`, PEP 750 `t"..."`) silently disappeared from `surface`, `calls ?uncalled` and 9 other consumers (325 of Home Assistant's 9,687 files). They are now parsed, and an unparsable file is named in `surface` output (BACK-1394, BACK-1435).
- `reveal deps` printed "0 files · ✅ no circular deps" for 58 scanned PHP files and suggested commands that did not run. It now reads "58 files (0 with imports)", says nothing was checked, and lists failed and unsupported files (BACK-1405, BACK-1420).
- The outline says when it is unreliable. It prints "Parse recovered from syntax tree-sitter could not read" when the parse recovered around errors (63 of 248 Redis files), and "Partial outline: N of M code lines" when most of a file is top-level code outside any function (BACK-742, BACK-756, BACK-703, BACK-768, BACK-1113).
- Import lists agree: the outline and `ast://` now take imports from the same extractor as `imports://` for Ruby, Lua, GDScript, Zig, JavaScript, PHP and Go (a real 8,000-line Go file listed 1 import and has 24), and are ordered by line (BACK-1089).
- `surface://` sees real I/O in PHP, TypeScript, Kotlin, Java and C++ (PHP builtins by exact name, `fs`, `fs/promises` and `child_process` through their bindings, socket headers, `system`/`popen`), and precision fixes remove false hits: Python `urllib.parse`, relative imports, Go `exec` that is not `os/exec`, Rust brace-list imports now found. Surfaces in `.mjs`, `.cjs`, `.mts` and `.cts` files are analysed (BACK-1090, BACK-1338, BACK-1339, BACK-1347, BACK-1403).
- Rust `trait` and Go `interface` declarations appear in `ast://` and the outline, with supertraits and embedded interfaces as `bases`, and struct `bases` now include Go embedded types and the traits of Rust `impl Trait for T`. `ast://?type=interface`, `trait` and `test` normalise (BACK-1088).
- Extension lists were hand-kept in many places and skipped registered extensions (`.h++`, `.mts`, `.cts`, `.hxx`, `.kts`, `.bash`, `.markdown`, `.cjs`); they now derive from the analyzer registry (BACK-1255).
- `--sideeffects` missed Node `fs.stat`, `fs.promises.realpath` and VS Code `workspace.fs.stat` as file I/O (TypeScript `file` recall 24/31 back to 30/31) (BACK-1468).
- Smaller fixes: `reveal <file> --outline --format json` printed text; `reveal file.py --type function` printed a false "has no effect" note; multi-section Markdown extraction printed wrong line numbers (`License` at line 210 printed as 25); `reveal surface --help` listed no `subprocess` type; `--language-info` and `--explain-file` listed long-fixed C++ and Rust bugs as open; `.reveal.yaml` was re-parsed on every project-root lookup (serial D005 over 484 files 6.3 s to 2.3 s); and the `dict-heatmap` footer suggested a command that lists rules rather than running one (BACK-1322, BACK-1421).

### Known gaps carried forward
- `classify://` reports provenance as `'first_party'` where every other adapter uses `null`, and 4 tests are skipped on Windows CI only (BACK-1271).
- Python type stubs (`.pyi`) have no analyzer: `reveal x.pyi` prints "No analyzer found" (BACK-1467). Docstring extraction is Python-only but does not yet emit the `W-CAP-1` warning on other languages (BACK-1283).

## [0.127.0] - 2026-09-02 (sessions foggy-current-0901, desert-dusk-0902, crimson-wash-0902)

### Changed
- **`overview`/`deps`/`surface`/`contracts`/`architecture`/`hotspots`/`trace` subcommand-form JSON moves `contract_version` 1.0 → 1.1 and gains a `meta` key (BACK-1178)** — these seven subcommands stripped `meta`/`contract_version` from the adapter result before re-enveloping it, so the subcommand form reported 1.0 (no `meta`) for the same payload the `uri://` form already reports as 1.1. The payload change is additive, but the `contract_version` value itself moves for these seven — **consumer-visible if anything pins the literal `1.0`.** `check`/`health`/`review` (no adapter backing) are unchanged at 1.0.

### Fixed
- **12 items from the 2026-09-01 external handoff confirmed and fixed** — `--also-json` on `check` now writes a real artifact instead of warning it's a no-op (BACK-1248); `ProcessPoolExecutor` workers configure logging so their warnings keep the `WARNING:` prefix on spawn/forkserver platforms (macOS/Windows), not just fork/Linux (BACK-1231); `--exclude` now works on every `uri://` adapter, not just `check` and `overview`/`stats` (BACK-1257); `ast://` and `calls://?uncalled` now carry the vendor/test/minified provenance tag the other ranking adapters already had, and the minified-file and locale-fan-out detectors that fed it were undercounting (BACK-1258); M102's dead-import check resolved module names incorrectly on `src/` layouts and never looked past a project's own package root, producing a near-total false-positive rate wherever `from x.y import z` was the dominant style (BACK-1259); `surface://` missed AI-vendor SDK imports written as `from google import genai` (multi-segment catalog entries never matched) (BACK-1260); `meta.warnings` caveats present in JSON since they were added were silently dropped by the text renderer in three places — `overview://`'s complex-functions truncation, `patches://`'s scope-not-measured advisory, `deps://`'s Rails/Django/Laravel autoload-regime disclosure (BACK-1261); `deps://`'s unresolved-package list interleaved ecosystems with no label on a mixed Python+JS stack (BACK-1262); `imports://?entrypoints` excluded real entry points imported by their own test suite while flooding the list with untested leaf test files (BACK-1263); a `specs/` directory under a docs tree (OpenSpec-style) tagged every document under it `test` (BACK-1264); `calls://?uncalled` measured at 10% real-world precision — module-level calls, callback-by-reference registration (`Thread(target=fn)`, Flask `view_func=`, etc.), and framework route decorators were all invisible to it (BACK-1265).
- **2 gaps in the above batch, found and closed same-week by an adversarial re-review** — `trace.py` was missing the BACK-1178 fix applied to the other six subcommands (BACK-1178 follow-up); `ast://`'s new `unfiltered_ranking` warning never reached the text renderer, the exact defect BACK-1261 exists to close, reintroduced in the same batch that closed it (BACK-1258 follow-up).
- **`REVEAL_IGNORE` env var silently unhonored on every `uri://` adapter (BACK-1266)** — wired into `check`'s walker only; merged onto the same active-scope plumbing `--exclude` (BACK-1257) already uses.
- **File-shaped `--exclude` patterns didn't apply to `pack://` or `contracts://`'s non-Python collectors (BACK-1269)**.
- **Minified-filename detection missed webpack's 4-char content-hash digests (BACK-1258 follow-up)** — digest floor lowered 6 → 4 chars.
- **`pack://`'s candidate scoring didn't route its test/vendor penalty through the same provenance classifier it already computes for display (BACK-1267)** — a private, narrower hardcoded directory set (missing `spec`/`specs`) let Rails `spec/dummy/` harness files score identically to real application code.
- **A 3-layer import-cache bug silently suppressed partial-parse-failure warnings on any warm run (BACK-1270)** — `ImportsDiskCache`, `PythonExtractor`'s separate hand-rolled cache duplicate, and `ImportsAdapter._build_graph`'s whole-graph cache all cached bare import lists / omitted `_files_failed`, so a file that failed to parse on a cold run read as confirmed-clean, zero-imports on every subsequent warm run — the false negative `I001` (unused-import) most needs to avoid, since it deletes code based on the answer. `CACHE_SCHEMA_VERSION` bumped 1 → 2; old entries are simply never read, no migration needed.

### Added
- **`ast://?complexity` discloses that its score is unweighted McCabe (BACK-1268)** — a `complexity_is_unweighted` warning, surfaced only on a query that actually filters by complexity, notes that ~40 flat branches score identically to one 40-deep nested branch.

### Known gaps carried forward (disclosed, not fixed this release)
- `classify://`'s `'first_party'` string vs. every other adapter's `null` for the same provenance concept — a real output-contract change for external consumers, deferred pending an explicit version-bump decision.
- 4 tests skipped on Windows CI only (BACK-1271) — `subprocess.run(capture_output=True)` returns `stdout=None` for certain bare-text-output `reveal` CLI invocations on GitHub's Windows runners specifically (clean exit code, empty/benign stderr — not a reveal crash). Deterministic across 2 CI runs × 3 Python versions; root cause unconfirmed without direct Windows access. Linux/macOS unaffected.

## [0.126.0] - 2026-08-30 (session pimubu-0830)

### Fixed
- **11 external-reporter wishlist items confirmed and fixed (BACK-1241–1251)** — `classify://` now discloses files it silently excluded from its population instead of just dropping them (BACK-1241); `classify://`'s `vendor` tag false-positive on first-party i18n fixed, banner-detection scope documented as a deliberate limit rather than broadened (BACK-1242); `architecture://` cohesion was always `0.00` for JS/TS due to a relative-vs-absolute path mismatch, fixed generically at the comparison layer so it covers every language's resolver, not just JS/TS (BACK-1246); `check`'s `top_bridge`/text renderer were non-deterministic run to run, now verified byte-identical (BACK-1243); `surface://`'s Rails HTTP routes included RSpec test-spec calls with no way to tell them from real routes, now flagged with a `test_origin` field (BACK-1244); import-graph adapters (`imports://`/`architecture://`/`overview://`) now disclose Rails/Django/Laravel convention-autoloading blindness instead of silently under-reporting (BACK-1245); `reveal-mcp` gives a friendly error instead of a raw traceback when the `[mcp]` extra isn't installed, now documented in INSTALL.md (BACK-1247); `--also-json` no longer silently no-ops on `check` (BACK-1248); `--exclude 'dir/'` no longer silently no-ops for any multi-segment pattern beyond depth 2 (BACK-1249); `patches://` on a nonexistent path no longer returns a fake-empty result (BACK-1250); `spec.md` no longer wrongly tagged `test` (BACK-1251).
- **Test-detection primitives missed capitalized/PascalCase conventions across 5 languages (BACK-1252)** — found via a class-of-issue audit after the BACK-1241–1251 fixes: `is_test_dir()` was case-sensitive (missed Swift's `Tests/`), `is_test_filename()` had no PascalCase `Test`/`Tests` support (Java/Kotlin/C#/PHP/Swift's primary convention), and `surface.py`'s own duplicate test-file check had zero coverage for 3 of its 11 languages (PHP/Swift/Kotlin) — silently undermining the BACK-1244 fix for those languages. Consolidated `surface.py`'s check onto the shared `is_test_filename()` instead of hand-adding per-language branches.

## [0.125.0] - 2026-08-30 (sessions torrential-dewpoint-0829, contracting-station-0830)

### Added
- **New `I007`/`I008` check rules — declared-vs-imported dependency reconciliation (BACK-1191)** — `I007` flags a manifest-declared dependency that's never imported anywhere in the project; `I008` flags an import with no matching manifest declaration. Built on BACK-1189's manifest-declared-dependency inventories, scoped to Python (`pyproject.toml`/`requirements.txt`) and Rust (`Cargo.toml`) — Ruby/Go/JS-TS/PHP/C# deliberately out of scope for now (see `BACK-1240`; Ruby specifically is structurally unsound for I007 since `Gemfile.lock` only exposes the resolved transitive graph, not direct declarations). Dogfooded against reveal's own ~950-file corpus before shipping: fixed a pytest-`conftest`-import false-positive class, added two real PyPI alias gaps (`dnspython`/`dns`, `python-whois`/`whois`), confirmed three genuinely-dead entries in reveal's own `pyproject.toml` (`lxml`, `rich`, `tree-sitter`).

### Fixed
- **`classify://` (and `overview://`'s provenance tag) had no in-tree-vendoring signal — vendored files inside the app tree (not under a `vendor/`-named directory) classified `first_party` (BACK-1238)** — new content-based signals: a minifier-preserved `/*!`/`//!` license-banner + version token, and locale-file fan-out (≥5 same-extension siblings named after language codes in one directory). Deliberately scoped to `classify://` only, not folded into the shared path-only `classify_path_provenance()` used by `overview://`/`hotspots://`/`pack://`.
- **`WHY_REVEAL.md` claimed 85 quality rules; I007/I008 brought the real count to 87** — caught by CI's V029 self-validation check, fixed same-session.

## [0.124.0] - 2026-08-29 (sessions oceanic-demon-0828, mitama-0828, xenon-wolf-0829)

### Added
- **New `classify://` adapter (BACK-1233)** — one row of provenance (test/vendor/minified/first-party) per file across the full, unranked file population; `overview://`/`hotspots://`/`pack://` only ever tagged their own ranked/selected subsets, leaving "what fraction of this codebase is first-party" structurally uncomputable from any of them. Registered as adapter #35, with a due-diligence workflow recipe and `help://` reachability.
- **`--also-json PATH` writes a second JSON artifact alongside `--format`'s primary output (BACK-1184)** — one reveal call now produces both a human-readable report and a machine-readable file without a second, re-parsing invocation; wired into all three URI-adapter render paths (structure/element/check).
- **Manifest-informed `is_intra_project_import` for Python, Rust, and Ruby — completes BACK-1189** (Java/Kotlin/C#/Go already had a separate declared-namespace mechanism): Python resolves against `pyproject.toml`/`requirements.txt` (0%→83.5% of previously-unclassifiable imports on Home Assistant core); Rust against `Cargo.toml`, including workspace `path =` dependencies (0%→92.3% on Meilisearch); Ruby against `Gemfile.lock` + gemspec/`lib` (0%→45.4% on Discourse). All inventory builders `lru_cache`'d per project root after an uncached first draft hung past 5 minutes on a large corpus.
- **`imports://`/`deps://`'s public `classification` field now consults the same declared-namespace inventory `depends://` already builds (BACK-1234)** — previously Python-only, leaving Go/C#/Java/Kotlin/PHP's already-shipped namespace-matching signal invisible to this field; 24.3% of previously-`unresolved` imports on a real Java corpus now correctly show `intra_project`. `deps://`'s summary counters now honor the same field instead of re-deriving their own bucket (BACK-1236).

### Fixed
- **Directory tree silently hid gitignored/filtered entries with no indication anything was dropped (BACK-1224)** — text output gets a footer naming the cause (gitignore/noise/exclude) and the escape hatch (`--no-gitignore`); JSON output gains a parallel `suppressed_count` field.
- **`overview://<subdir>` errored on stderr and silently dropped its "Recent changes" section (BACK-1225)** — `GitAdapter`'s subpath dispatch didn't recognize `'log'` as an alias for `'history'`, so every directory-target overview fell through to a content-fetch branch that rejects directories. Directory-scoped git history now works and is labeled correctly (`directory` vs `file`).
- **`overview://`'s Components/Entry-points/Hotspots/Language-breakdown sections capped with no working escape hatch (BACK-1226)** — `--all`/`--verbose` parsed but were never forwarded to the renderer (and `--all` wasn't even a declared subcommand flag); all four capped sections now honor `--all`/`--verbose` and print "... and N more (use --all)".
- **`pack://`'s config-file entry-point bonus let a monorepo's per-package `package.json`/`Cargo.toml` files dominate a token budget (BACK-1206)** — only the shallowest occurrence of each recognized config filename keeps the unconditional bonus; deeper duplicates score normally.
- **`--show-ast` didn't visually distinguish tree-sitter MISSING/ERROR recovery nodes from ordinary nodes (BACK-1129)** — both now marked inline plus a summary banner.
- **`python://packages/<name>` and `module/<name>` missed the editable-install-conflict signal `python://doctor` already detects for the same installed state (BACK-1130)** — both endpoints now share the same detection.
- **Bare `reveal` invocation printed argparse usage instead of advertising capabilities (BACK-976)** — now routes to the same payload as `--discover`, per the agent-bootstrap bare-invocation contract; a no-path invocation *with* flags still falls back to usage.
- **A bare verb shadowed by a same-named path (e.g. `reveal overview` in a directory containing `./overview/`) resolved silently (BACK-1112)** — now prints a one-line stderr hint pointing at the unambiguous form; dispatch precedence itself is unchanged.
- **M102's `__init__.py` fallback flagged real files as dead code on a bare substring match (BACK-1101)** — short stems (`check`, `errors`) could incidentally match inside an unrelated docstring/comment; now requires a real reference (relative import, `from . import`, or a quoted `__all__` entry).
- **`logger.warning()` calls printed with no visible severity prefix on stderr (BACK-1231)** — nothing configured `logging.basicConfig()`, so ~2,900 unprefixed "Partial parse" lines (and every other warning) were invisible to `[WARN]`-based stderr filtering.
- **L001 heading-anchor slugification collapsed double-hyphen anchors produced by em-dashes, false-flagging correct links as broken (BACK-1232)**.
- Removed a genuinely-dead `CONTRACT_VERSION` import that I001 correctly flagged (BACK-1065), and confirmed M102 already fires correctly with no code change needed (BACK-1068) — both tickets' original hypotheses (a false positive; an inert rule) were stale and falsified by direct repro before any fix was written.
- `check.json`'s `items_truncated` field (shipped in 0.123.0 via BACK-1181) documented in that release's own changelog entry, retroactively (BACK-1230); `VALIDATION.md`'s stale "BACK-738 open" claim corrected in 3 spots (shape 1 shipped in 0.123.0).

## [0.123.0] - 2026-08-28 (sessions benevolent-muse-0823, divine-harbinger-0820, equatorial-aurora-0820, wovago-0819, pouring-typhoon-0819, vimekece-0826, hyper-vault-0826, heroic-nymph-0826, jikane-0826, eclipsing-nemesis-0826, mythical-angel-0827, woyifa-0827, dazzling-shade-0827, receding-plasma-0827, tragic-sage-0827, legendary-incinerator-0827, steel-moonbeam-0827, eternal-guardian-0827)

### Security
- **Absolute host-filesystem paths (analyst's username/directory layout) stopped leaking into `--format json` output across nine adapters, in three sweeps of the same bug class (BACK-1194, BACK-1212, BACK-1213/1214/1215, BACK-1178 follow-up, BACK-1222)** — `overview://`, `deps://` (including its embedded `ImportsAdapter` envelope's own `source` field), `imports://`, `architecture://`, `hotspots://` (`function_hotspots[].file`), `depends://` (both file- and directory-target branches), and `surface://` (all 9 categories: cli/http/mcp/env/network/db/sdk/fs/subprocess) all now relativize before returning. Root cause was consistent across every case: `Path.relative_to()` is lexical, and adapter `self.path` was `expanduser()`'d but never `resolve()`'d, so a relative CLI target left `base_path` relative while data assembled from a separately-resolved subsystem arrived absolute. Consolidated onto one shared `to_relative_display()` helper (`utils/path_utils.py`), replacing 9+ duplicated `relative_to()`-then-`except-ValueError` call sites. `pack://`'s superficially similar absolute `path` field was investigated and deliberately left alone — it's a documented drill-back anchor an agent hands straight to `reveal <path> <element>`, not a leak (BACK-1216, rejected).
- **`pack --content` no longer falls through to a raw `<=50`-line source dump for structure-less files (BACK-1183)** — a confidentiality-sensitive DD "key module" tier file (e.g. a 2-line `routes.rb`) previously defeated `--content`'s whole purpose via a shared fallback path; `pack.py` now opts out of it while the interactive `reveal file.py` default is unchanged.

### Added
- **4 MCP Resources for reveal's self-description surface (BACK-1171)** — `help://quick`, `help://adapters`, `help://rules`, and `help://schemas/{adapter}` (URI template), thin wrappers over the same dispatch `reveal_query` already used.
- **`reveal_pack` MCP tool gained `architecture=True` parity with the CLI's `--architecture` (BACK-1170)**.
- **Opt-in MCP access audit log: `REVEAL_MCP_ACCESS_LOG=1` writes one JSON line per tool call to `~/.reveal/mcp_access.jsonl` (BACK-1144)**, mirroring `REVEAL_PERF_LOG`.
- **`reveal check` gained `--exit-zero`, `--max-items`, `--max-snippet-chars`, and `--no-snippets` (BACK-1186, BACK-1181, BACK-1182)** — `--exit-zero` for `set -e`/CI safety; the other three cap/redact what's rendered while `total_issues`/exit code always reflect the true, unfiltered count. `--format json`'s `summary` gained a `items_truncated` boolean alongside these flags (true only when `--max-items` actually cut something off) — omitted from this entry at the time, documented retroactively as BACK-1230.
- **`imports://` records now carry a resolution-truth `classification` field (BACK-1190)** — `intra_project`/`stdlib`/`unresolved`/`unknown`, shared with `deps://`'s classifier via a new `reveal/analyzers/imports/classify.py`.
- **Ranked results across `overview://`/`hotspots://`/`pack://` now tag each entry with a `provenance` (BACK-1195)** — `VENDOR_DIR_NAMES`/`MINIFIED_FILE_SUFFIXES`-based classification so vendored/generated/minified code no longer silently buries genuine findings in top-N rankings.
- **New shared `reveal/analyzers/capability_table.py` (BACK-1093)** — consolidates `calls://`'s per-language extraction-confidence table and `depends://`'s honest-decline classifier, which had been two independently hand-built trust mechanisms; languages with zero real intra-project classification (Ruby, Rust, Zig, Dart, GDScript, Lua) now get an explicit `known_limits` disclosure.
- **`calls://` confidence is now a file-count-weighted average of measured per-language extraction reliability, not a flat hardcoded `0.85` (BACK-1198)**; `?uncalled`'s dynamic-dispatch exclusion vocabulary and disclosure warning are now language-aware (Ruby's `initialize`/`method_missing`/`send` vs. Python's, BACK-1197).
- **`help://quick`'s decision tree and `help://relationships`'s cluster membership now derive from each adapter class's own `HELP_CLUSTER`/`QUICK_RANK` attributes, not standalone dicts in `help.py` (BACK-1156)** — fixes the gap `BACK-1154` diagnosed (15 of 33 adapters unreachable from `help://quick`); a regression test now asserts every non-internal adapter is reachable (BACK-1157).
- **A distinct `NotApplicableError` for adapters like `testability://`/`git://` when there's genuinely nothing to check (BACK-1210)** — exits `0` with `meta.applicable=False`, no longer indistinguishable from a real crash; adapter errors now always emit a valid envelope with `meta.errors[]` instead of 0 bytes on either format (BACK-1209).

### Fixed
- **`reveal --stdin --check` now exits `3` (not `0`) when a piped-in file didn't parse cleanly (BACK-1099 follow-up)** — reuses `reveal check`'s own `check_exit_code()` contract, same as the directory-mode fix in `[0.122.0]`.
- **`REVEAL_IGNORE`/config.yaml `ignore:` — documented as always-on — silently did nothing for `reveal check`, `overview://`, or `stats://` (BACK-1201, BACK-1221)** — reveal has 4 independent directory-walker implementations; `should_ignore()` is now wired into the 3 that back user-facing commands (a 4th, behind `--files`/census listing, remains — filed as BACK-1223 along with full walker consolidation).
- **A class of CLI flags were silently accepted by argparse and then dropped on the floor, fixed one by one after a systematic audit (BACK-1192, BACK-1187, BACK-1202, BACK-1203, BACK-1204, BACK-1207, BACK-1205, BACK-1219)**: `--since`/`--until` (plus a deeper pre-existing bug where `git://`'s entire date filter matched zero commits regardless of date), `--exclude`, `--no-gitignore` on `overview://`/`stats://`, `--max-items`/`--max-snippet-chars` on bare file paths, `--head`/`--tail`/`--range` on URI-shaped directory results, 9 previously-unguarded flags across `ssl://`/`nginx://`/`cpanel://`/`letsencrypt://`/`autossl://`, and `--severity`/`--only-failures` for `ssl://`/`domain://`/`mysql://` `--check`.
- **TS/JS `depends://`/`imports://` returned a confident zero for a `baseUrl`-only tsconfig with no `paths` block (BACK-1188)** — now returns ambiguous rather than a confident false negative.
- **`deps://`'s package classifier was Python-only (stdlib list, `__init__.py` local-package detection) applied unconditionally to all 18 languages (BACK-1193)** — now resolution-result-driven, Python-only rules gated to `.py` files.
- **Three independently-drifting test-directory detectors consolidated (BACK-1199)** — `M102` (orphaned-file rule) didn't recognize `spec/`/`specs/`/`__tests__`, so real RSpec files could be flagged as dead code.
- **`pack://`'s entry-point scoring gave any `index.js`/`main.py`-named file a flat bonus regardless of size, letting near-empty barrel files dominate a budget (BACK-1196)** — measured barrel share on one real corpus: 84% → 8% after the fix; new `?exclude=` param added (inverse of `?focus=`).
- **`pack --budget 0` silently defaulted to 2000 instead of selecting nothing (BACK-1180)** — a `coerce_value()` '0'/'1'-to-bool coercion bug, documented as a systemic risk for other query params (BACK-1211).
- **`reveal offline --disable-update-check` wrote a config key the schema didn't declare, causing every subsequent invocation to print a spurious "Invalid config" warning (BACK-1185)** — measured at 54% of one clean DD batch's stderr output.
- **`ADAPTER_CONSISTENCY.md`'s CLI-flag taxonomy was factually wrong about which flags are universal (BACK-1200)** — rebuilt from the parser's real argument groups, with a regression test that derives group membership live so it can't drift again.
- **Windows CI fixes**: a `TestWalkFiles` OS-native-vs-posix path-separator comparison (BACK-1208); a `Path.stat` mock in `test_find_analyzable_files_code_only_handles_stat_errors` that also broke an unrelated plugin-discovery call (BACK-1218).

## [0.122.0] - 2026-08-23 (sessions obsidian-twilight-0819, pouring-typhoon-0819, wovago-0819, equatorial-aurora-0820, sparkling-beam-0822, acidic-zeppelin-0822, zepeni-0822, uncharted-telescope-0822)

### Security
- **`reveal-mcp` closed path-traversal and CLI-argument-injection gaps in `cpanel://`/`autossl://`/git-ref handling and the newly exposed health/review paths (BACK-1141, BACK-1137)** — string params that could be interpreted as CLI flags are rejected rather than forwarded. This closes specific traversal/injection gaps, not general root confinement — no MCP tool validates paths against a project root yet (tracked separately, `BACK-1144`).
- **Added `reveal_health` and `reveal_review` MCP tools (BACK-1138)** — previously only reachable via the CLI, not exposed to MCP clients.

### Added
- **All 10 `reveal-mcp` tools now signal genuine failures via `isError=True` (BACK-REVEAL-1)** — MCP clients can distinguish a real tool failure from a normal FAIL/violations-found verdict for the first time; legitimate nonzero-exit verdicts (`reveal_health`, `reveal_review`) still return as ordinary content.
- **`reveal_structure` gained `depth`/`ext`/`exclude`/`files` scoping params (BACK-REVEAL-2)** — brings the CLI's directory-triage pattern (`reveal <dir> --files --ext md`) to MCP clients for the first time.
- **`reveal_query` gained a `provenance: bool` param (BACK-1135)** — the one deliberate exception to `reveal_query`'s no-CLI-flag-passthrough design; attaches an `execution:{...}` chain-of-custody block to dict-shaped results.
- **All 10 `reveal-mcp` tools now set a human-readable client display title (BACK-1143)**.
- **Documented which CLI flags survive as `reveal_query` URI query params (BACK-1139)** — only `?limit=`/`?sort=`/`?offset=` work over MCP; `--severity`/`--select`/`--format`/`--provenance` have no argv for an MCP call to inject them from.
- **`ast://`'s `get_structure()` now discloses degraded per-language conformance (BACK-1086)** — previously reported `confidence:1.0`/`warnings:[]` uniformly regardless of how much a scanned language's analyzer actually extracts (Python tier1-verified looked identical to bash structure-only). Results that include a language below `CONFORMANCE_TIER1_VERIFIED` now carry a `degraded_language_conformance` warning in `meta.warnings`.
- **`I002`/`D005`'s scan caps now disclose skipped files, and `check`/`review` propagate the disclosure (BACK-1051)**.
- **CI compat-matrix job for `tree-sitter-language-pack` + Python 3.14 (BACK-1125)**.
- **`ast://` decorator/annotation extraction, previously Python-only, now also covers Java, C#, TypeScript (incl. method-level), Kotlin, PHP, Rust, and Swift (BACK-1087, partial — Dart/GDScript/Scala remain, blocked on `BACK-1162`'s conformance fixtures)**.

### Fixed
- **Python 3.14 support restored (GitHub #23, `BACK-573`/`BACK-620`)** — `requires-python` had been deliberately capped at `<3.14` since the pinned `tree-sitter-language-pack` produced silently broken/empty trees on 3.14 (`get_structure()` returning `{}` for every file, no error). The cap is lifted now that reveal's ~750 tree-sitter call sites are migrated onto the core `py-tree-sitter` accessor API (`BACK-620`/`BACK-1158`). Verified clean on Python 3.14.0: full suite (12,138 tests) passes against both ends of the supported `tree-sitter-language-pack` range (`1.12.5` and `1.14.3`). CI's compat-matrix job (`BACK-1125`) is promoted from visibility-only to a real merge gate on this basis.
- **`reveal-mcp`'s concurrent-tool-call crash from tree-sitter `Tree`/`Node` objects shared across `anyio` worker threads (BACK-1136, BACK-1146)** — made the parse cache thread-local, then root-caused the remaining crash to the pinned `tree-sitter-language-pack`'s vendored pyo3 parser declaring `Tree`/`Parser` objects thread-affine (`unsendable`); CPython's cyclic GC reclaiming one off its creating thread could abort the process, uncatchable from Python. Fixed by lifting the `<1.12.5` ceiling (`tree-sitter-language-pack>=1.8.1`, paired with a new `tree-sitter<0.26.0` core ceiling for an unrelated segfault, `BACK-1161`) so reveal gets the core `tree-sitter` C binding instead of the vendored pyo3 parser. Verified fixed: fresh venv, `tree-sitter-language-pack==1.14.3`, full 12,113-test suite clean, and the original concurrent-GC repro (previously ~4,900 errors + `SIGABRT`) now exits clean.
- **`_run_and_capture` was silently discarding `reveal_review`'s entire report on its normal FAIL/violations-found outcome (BACK-REVEAL-3)** — any nonzero-exit CLI verdict with stderr output lost its real stdout content, returning only an exit-code sentinel. Real stdout now always wins; the sentinel is a fallback only when there's no stdout at all. `capture_stderr=False` also drops `reveal_review`'s progress-noise duplication.
- **`TestUpdateCheckSuppressed` test flake root-caused and fixed (BACK-REVEAL-5)**.
- **`C902` warn-tier drift resolved — `defaults.py` was stale, not the rule (BACK-1050)**.
- **Git `content~=` pattern search and `stats://` churn scoring silently degraded when git/pygit2 were unavailable, producing wrong-but-clean-looking results (BACK-1166)** — `_commit_diff_contains()` now records the failure reason and surfaces it as a `content_search_unavailable` warning on `git_file_history`/`git_ref`/`git_repository` results; `StatsAdapter._compute_churn_counts()` now distinguishes "not a git repo" (legit, silent) from a real failure (pygit2 missing / walk error → `churn_unavailable` warning) — these were previously byte-identical JSON. `get_file_diff()` now raises an actionable `ValueError` on a missing git binary instead of a raw `FileNotFoundError`.
- **A syntactically-valid-zip-but-corrupt-internal-XML `.xlsx` sheet rendered as `{rows: 0, cols: 0}`, byte-identical to a genuinely empty sheet (BACK-1167)** — `XlsxAnalyzer._analyze_sheet()` now returns `parse_failed: True` on a corrupt XML part; `get_structure()` renders "could not parse (corrupt or malformed XML)" instead of "0 rows, 0 cols" and drops `confidence` to `0.0` with a `sheet_parse_failed` warning. That meta was previously discarded entirely because `XlsxAdapter._get_workbook_overview()` calls the analyzer directly, bypassing `compose()`'s meta-folding — fixed by factoring `ResourceAdapter.fold_meta()` out of `compose()` so any already-built meta dict can be folded, not just one obtained by constructing a sibling adapter.
- **`ast://` and `markdown://` couldn't distinguish a typo'd filter key from a genuine zero-match result (BACK-1111)** — both now disclose unknown filter keys instead of returning a silent, clean-looking empty result. `json://` had the identical gap (BACK-1165) and gets the same fix.
- **`B003`'s `MAX_PROPERTY_LINES` threshold had drifted from its documented value (8 vs. 15) (BACK-1063)** — added a `RuleDefaults`-consistency test so a rule's enforced threshold and its documented one can't silently diverge again.
- **`StatsAdapter.get_structure()` was missing the `type` field required by the output contract, causing false-positive `V023` violations (BACK-1064)**.
- **`reveal check <file-with-a-syntax-error>` exited `0` — byte-identical at the shell level to a genuinely clean file (BACK-1099)** — BACK-1083 had already added `warning`/`status`/`files_degraded` fields to the check output contract, but nothing threaded that signal through to the actual process exit code, so a script or CI step checking only the exit code couldn't tell a degraded scan from a clean one. `reveal check` now documents and enforces a real exit-code contract: `0`=clean, `1`=issues found, `2`=usage error, new `3`=scan incomplete (a file couldn't be parsed/checked, or a rule raised — takes priority over `1` since a degraded scan's issue count itself may be wrong). Full audit of all ~130 `sys.exit()` call sites documented in `internal-docs/design/EXIT_CODE_CONTRACT.md`; `--stdin --check`'s aggregate exit code has the same gap and is a tracked follow-up, not yet fixed.
- **`help://quick`'s top command block silently dropped ranked-but-overflow adapters (BACK-1155)** — `_QUICK_COMMAND_COUNT` was hardcoded to `10` while `_QUICK_RANK` already listed 10 adapters, so the 3 lowest-ranked (`nginx`, `sqlite`, `cpanel`) were ranked yet never rendered, contradicting the surrounding comment's own claim that this couldn't happen. Count now derives from `len(_QUICK_RANK)` so it can't silently fall behind again.

## [0.121.0] - 2026-08-18 (sessions merging-expedition-0818, godlike-phantom-0818, totuni-0818, frozen-beacon-0818, heating-snow-0818)

### Fixed
- **`S001` never scanned bare `.env`/`.env.local`/`.env.production` files (BACK-1104)** — `get_analyzer()` had no dispatch path for dotenv-named files (empty `pathlib` suffix), so they were silently skipped before `S001` ever ran; even after fixing dispatch, `S001`'s own file-pattern matching used exact suffix/name matching and still missed the `.env.*` variants. Both gaps fixed in `registry.py` and `S001.py`.
- **`imports://`/`depends://` fabricated phantom circular-dependency cycles (BACK-1080)** — a bare `import ssl`/`import json` inside reveal's own same-named local packages (`adapters/ssl/`, `adapters/json/`) resolved to the sibling local file instead of stdlib, reporting fake cycles. Bare absolute imports whose top-level component is a known stdlib module are no longer resolved locally. Also corrects `VALIDATION.md` (BACK-1092): its "never invents an edge not in the source" claim was falsified by this exact bug — now documented with a scope caveat instead of silently softened.
- **`I001` false-positived "unused import" on files with syntax errors (BACK-1082)** — tree-sitter's error-tolerant parser still returns a non-`None` tree for a partial parse, so the existing `not analyzer.tree` guard never caught a broken-syntax file; `I001` would confidently tell users to delete an import still in use elsewhere in the real file. Added `has_parse_errors()` and wired it into the lookup that gates `I001`.
- **`--links` silently dropped a valid link on some markdown documents (BACK-1119)** — tree-sitter-markdown's inline grammar can silently fail to produce a link node for a real link on certain documents, so the broken-link checker returned a false clean. Cross-checks the tree-sitter result against reveal's existing regex-based extractor and fills any gap, with code-fence/inline-code awareness so the regex fallback doesn't introduce its own false positives on link syntax written inside code spans.
- **`--explain-file` hid known conformance limits (BACK-1107)** — its "Full language-specific analysis" line only checked whether a tree-sitter grammar was downloaded, never the conformance tier / known-limitations data `--language-info` already surfaces, so a degraded-but-registered language (e.g. Scala, smoke-tested tier) read as unconditionally full support.
- **`--version`/`--provenance` could report a different version depending on cwd (BACK-1126)** — version resolution scanned `sys.path` by distribution name, so a stale `dist-info` left over from an old editable install elsewhere on `sys.path` could silently win over the metadata matching the code actually running. Now reads the install root sitting directly next to the running package.
- **`get_structure()` fabricated plausible structure for syntactically broken files with no error signal (BACK-1084)** — a specific tree-sitter recovery shape (an unclosed construct spliced in via a `MISSING` token rather than an `ERROR` node) went undetected by the existing `has_parse_errors()` check. Added a separate, wider recovery-artifact check surfaced additively as `get_structure()`'s `_has_errors` key.
- **`check` could report "0 issues" for a file that never parsed cleanly or whose rules crashed, indistinguishable from a genuinely clean file (BACK-1083)** — both swallow points (tree-sitter recovery parses, rule-crash exceptions) are now surfaced additively in the check contract (JSON and text, single-file and directory paths) via new `status`/`files_errored`/`files_degraded` fields.
- **`S001` false-positived on version-pinned dependencies whose name contains "token" (BACK-1105)** — e.g. `tiktoken-rs`, `jsonwebtoken`, `tokenizers` pinned to a plain semver in `Cargo.toml`/`pyproject.toml`. Added recognition of common dependency-manifest version specifiers as safe; known-bad secret prefixes still always flag.
- **nginx rules treated commented-out `server{}` blocks as live, and `N002` missed `http{}`-level certificate inheritance (BACK-1102, BACK-1103)** — `N002`/`N003`/`N008`/`N009`/`N012` had no comment-awareness, so a fully commented-out `server{}` (e.g. a disabled legacy vhost) read as a live SSL server missing cert/HSTS/headers/rate-limiting; a single commented-out `ssl_certificate` line inside an otherwise-live block was a false negative in the other direction. Separately, `N002` only checked the literal `server{}` block text for `ssl_certificate`/`ssl_certificate_key`, missing the common idiom of setting them once at `http{}` level and inheriting into every `server{}` — and the shared HTTP-block pattern only tolerated one level of brace nesting, silently matching zero blocks on a nested `server{location{}}` layout.
- **`git://` warned on unknown query params but stayed silent when a recognized param was inert on the resolved view (BACK-1127)** — e.g. `?merges=1` on the default log view, or any filter param on `?type=ownership` (which never receives query filters at all). The signal was inverted relative to risk: a typo shouted, a semantically-wrong-but-valid param said nothing. Now names the inert param, the view it was applied to, and the view it's actually valid for.
- **CLI `--limit` was silently ignored for URI-scheme resources (`ast://`, `git://`, etc.) (BACK-1108)** — argparse accepted `--limit` but `handle_uri()` never forwarded it into the adapter query; only a URI's own `?limit=N` worked. Already caused a real ~200-result truncation in a prior study. Now injected into the query string when explicitly typed, mirroring the existing `--sort` injection.
- **`pyproject.toml`'s `[database]` extra comment falsely claimed `postgres://` support (BACK-1115)** — no postgres adapter is registered; the extra only installs `pymysql`. Comment corrected.

### Added
- **Documented threat model: prompt injection via source content (BACK-1131)** — spike planting injection-styled comments/docstrings in a fixture, run through the CLI and every `reveal-mcp` tool function. Conclusion: reveal returns source content as plain, line-numbered/JSON-field text on every path, never elevated to a standalone message or reveal's own voice — no injection risk beyond any other code-reading tool; mitigation belongs at the consuming agent/harness layer.

## [0.120.0] - 2026-08-10 (sessions lethal-echo-0810 et al.)

### Fixed
- **Kotlin `@Composable (() -> Unit)`-style parenthesized annotated function-type parameters silently dropped the entire enclosing declaration (BACK-738)** — a fwcd/tree-sitter-kotlin grammar ambiguity cascaded the malformed parameter's ERROR node up to swallow the whole top-level `fun`/`class`/`interface`/`object`, with zero warning, out of `--outline`/`architecture`/`calls://`. `KotlinAnalyzer._recover_error_declarations()` now detects and recovers outermost ERROR nodes matching this exact fingerprint, flagging recovered entries `recovered_from_error: True`; anything unrecovered surfaces via `structure['parse_warnings']` instead of vanishing silently.
- **Silent/debug-level exception handlers bumped to visible warnings across 6 adapters (BACK-989)** — `diff/git.py`, `markdown/files.py`, `reveal/operations.py`, `stats/metrics.py`, `testability/patches.py`, and `utils/parallel.py` (the `--grep` parallel worker) each caught a crash and treated it identically to "nothing found," undercounting or silently excluding results with no signal. `adapters/git/files.py`'s element-content lookup separately conflated "not in tree" (expected) with a real decode/analyzer crash under one `except` clause.
- **`I002` preload root resolved from a bare directory instead of the target file, misfiring on some project layouts (BACK-1041)**.

### Added
- **`check`/`overview` gained `--exclude`, `--respect-gitignore`, and `--no-gitignore` (BACK-1042)** — explicit exclude patterns and gitignore-aware scoping, previously unavailable on these two subcommands.

## [0.119.0] - 2026-08-09 (session revealed-comet-0809)

### Fixed
- **`overview`'s scope census disagreed with `check`'s on the same target (BACK-1038)** — two separate root causes. First: `_walk_code_files` (shared by `overview`/`architecture`/`surface`/`contracts`) blanket-skipped every dot-directory, while `check`'s own file walk didn't — real source under e.g. `.fastlane/` was invisible to `overview`'s census but present in `check`'s. Fixed by relying solely on `is_skippable_dir()`/`SKIP_DIRECTORIES` in both walks. Second: `check` requires a working analyzer before a file enters its census, so a recognized-but-unanalyzable language (e.g. Objective-C) was silently absent from `check`'s `scope.languages` while present in `overview`'s; now merged into the reported census (`check`'s actual rule-checked file list is unchanged).
- **`check --format text` repeated full rule-remediation guidance once per occurrence, not once per rule (BACK-1039)** — a rule firing ~1x each across many files printed full suggestion+context per file; now printed once per rule code per run (699→226 lines on reveal's own repo, same 60/60 detections).

### Added
- **`reveal deps --format json --summary-only` (BACK-1040)** — strips `base.files` (the full per-file import graph) from the JSON output, replacing it with file/import totals; `circular`/`unused` unaffected (2,646,448→1,297 bytes on reveal's own repo).

## [0.118.0] - 2026-08-09 (sessions wicked-yager-0809, plum-iris-0809)

### Added
- **`check`'s JSON output flags rule categories with zero verified coverage for a scanned language (BACK-1021)** — `scope.unscoped_categories` lists `{language, category}` pairs among the active (`--select`/`--ignore`-filtered) rule set with no rule verified for a language actually present in the scan, so "0 issues" on an unported language is no longer indistinguishable from a genuinely clean result. Built on the existing per-rule `verified_languages` data (BACK-466); doc/config-format rules (nginx, Dockerfile) are excluded so they don't flag as a false gap for every code language.

### Fixed
- **`--provenance` silently no-op'd on every CLI subcommand (BACK-1034)** — root cause was the subcommand dispatcher bypassing the only code path that ever enabled the flag, so `architecture`, `check`, `contracts`, `deps`, `hotspots`, `overview`, `pack`, `surface`, `testability`, `trace`, `health`, and `review` all silently produced no `execution:{...}` chain-of-custody block despite `--provenance` being passed. Fixed in the dispatcher itself, plus a new `attach_provenance()` helper wired into every CLI subcommand's raw `json.dumps()` call site.
- **`pack --content` silently dropped whole languages (BACK-1032)** — `_walk_files()` hardcoded a 17-extension list instead of the full registry (58 extensions), so Dart/Lua/Zig/Haskell/etc. files never made it into the LLM-context snapshot. Same hardcoded-extension bug fixed in `ast://`'s colon-syntax heuristic (BACK-1033).
- **`check <directory> --format grep` was byte-identical to `--format text` (BACK-1035)** — now genuinely grep-formatted; `--format typed`, found to be unimplemented almost everywhere (not just `overview`/`check`), now fails with a clear error instead of silently rendering the wrong format.

## [0.117.0] - 2026-08-09 (sessions floating-trajectory-0808, chosen-cyclops-0808)

### Added
- **`help://search?search=<term>`, full-text search over the help corpus (BACK-1023)** — searches static guides, adapter descriptions, and `help://examples` recipes, returning structured JSON hits capped at 20. Token-AND matching (same convention as Beth's `explore`) with a 3-tier relevance rank (name match > description match > content-only), adapters breaking ties above guides above recipes. Referenced from all 4 top-level help entry points (bare `help://`, `--agent-help`, `reveal --help`'s epilog, `help://quick`'s `next_steps`). Param renamed from an initial `?q=` to `?search=` mid-development to join the established convention shared by `claude://`/`codex://`/`xlsx://` (unreleased rename, no deprecation shim needed).
- **`V032`, release-gap self-check (BACK-1022)** — `reveal check --select V` now flags when `origin/master` has sat ahead of the latest PyPI-published version for longer than a threshold (default 3 days, `REVEAL_RELEASE_GAP_DAYS` to override). Closes the exact blind spot that let ~19 DD-accuracy fixes (BACK-1002-1021) sit merged but unpublished for 36+ hours before v0.116.0's release, found only by manually diffing `git log` against `pip index versions`. Best-effort: any failure (offline, missing tag, no git) yields no detections rather than a false flag.

### Fixed
- **`git://` pickaxe/diff search silently dropped non-UTF-8 commits (BACK-1030)** — `?content~=` decoded strictly and skipped any commit whose diff wasn't valid UTF-8, with no warning. DD-relevant: a secrets-in-history scan built on this adapter before the fix would silently miss matches. Now decodes leniently.
- **`help://schemas/<CLI-subcommand>` dead-ended instead of redirecting (BACK-1028)** — `help://schemas/check` and similar CLI-only subcommands returned a generic "no adapter named X" error; now redirects to `reveal <name> --help`.
- **A guide's own stale "Token Cost" banner corrected only in a footer read after the fact (BACK-1027)** — `_truncate_to_first_section()` now rewrites the banner in place with the accurate shown-token count, so the correction is the first thing read, not the last.
- **Stale `INDEX.md` anchor references in 2 adapter guides (BACK-1031)** — `AUTOSSL_ADAPTER_GUIDE.md`/`LETSENCRYPT_ADAPTER_GUIDE.md`'s nav footers pointed at `#adapter-guides-19-files`/`#adapter-guides-22-files`; both now point at the current `#adapter-guides-29-files`. Doc-hygiene baseline ratcheted 92 → 91.

### Changed
- **`YamlAnalyzer`/`JsonAnalyzer.extract_element` deduped (BACK-993)** — cosmetic, no behavior change.

Also adds `--perf` (per-invocation `elapsed_s`/`peak_rss_kb`/`exit_code` log, `~/.reveal/perf.jsonl` by default) and the `OUTPUT_DIAGNOSTICS_GUIDE.md` / `help://output-diagnostics` topic disambiguating `--format` vs. the meta trust envelope vs. `--provenance` vs. `--perf`.

## [0.116.0] - 2026-08-08 (sessions maroon-jewel-0808 and prior DD-dogfood sessions — see internal-docs/planning/dogfood-findings/ for individual attributions)

### Added
- **Cross-language bug-rule ports, B001/B003/B005/B006 (BACK-1011)** — B-category rules were Python-only; triaged all 7 for portability and ported the 4 viable ones across 7 additional languages via tree-sitter, verified live against real open-source corpora (Jellyfin, Elasticsearch, VS Code, WordPress, Godot, Tivi, Kickstarter iOS):
  - **B006** (silent broad-exception handler) — now covers C#, Java, JS/TS, PHP, Kotlin, Swift, C++, on top of Python.
  - **B001** (bare except) — C#, C++.
  - **B003** (oversized `@property`) — C#, Kotlin, Swift.
  - **B005** (dead import) — JS/TS.
  - B002/B004 confirmed and documented as genuinely Python-only (compile-time impossible in the typed languages).
- **B007, adapter-scoped envelope-blind handler detector (BACK-1017)** — internal-only rule (doesn't fire on client code) closing the structural gap that let BACK-1016's sites survive the prior remediation sweep: a handler that logs but never calls `record_composed_error()` is invisible to `--format json`/`meta.errors` even though it "looks" visible.
- **`reveal --version` prints its resolved package directory (BACK-1014)** — permanent tripwire against a stale shadow install silently shadowing the editable dev checkout.
- **`stats://`/`overview` gain `summary_only` (BACK-1008)** — drops the per-file array (15.6MB on a 24K-file repo) when only the aggregate is wanted.
- **`pack` warns when relevance ranking didn't run (BACK-1006)** — `--budget N` without `--architecture`/`--focus` silently fell back to filename-only ranking with no signal to the caller.
- **`ResourceAdapter` gets a real `__init__` (BACK-1019, BACK-1020)** — matches the documented canonical signature; `composed_meta()` now clears its accumulators after read so a reused adapter instance doesn't re-report stale errors.

### Fixed
- **`~` not expanded in URI resource paths across most adapters (BACK-1024)** — only 15 of 44 adapters called `expanduser()` themselves; `markdown://`, `git://`, `imports://`, `stats://` (4 of the 10 DD-critical commands) did not. A single-quoted `scheme://~/dir?query` never reaches shell tilde expansion, and the unresolved `~` silently concatenated onto cwd instead of erroring with a hint. Centralized in `handle_uri()` so every scheme (CLI and MCP, which share the same entry point) behaves consistently.
- **Trust-envelope closure, round 3 (BACK-1016)** — `overview`/`architecture`'s `_run_scope`/`_run_git_log` crash paths logged to stderr but reported `meta.confidence=1.0`/`errors=0` — a crashed sub-scan rendering as fully trusted. Now routed through `record_composed_error()` like every other sibling-construction site.
- **`calls://?uncalled=true&top=N` reported the truncated count as the true total** — `top=30` said "Uncalled: 30" when the real count was 269. Now reports the true total with a "(showing top N)" qualifier.
- **S001 secret detection ignored value shape, matched name only (BACK-1010)** — flagged `${{ secrets.X }}` GitHub Actions refs and non-secret constants purely by variable name. Verified: Jellyfin workflows 34→0, Home Assistant 484→16 (all real).
- **Circular-import severity was language-blind (BACK-1005)** — C#/Java/Kotlin/Swift's idiomatic bidirectional entity references were flagged `severity:high`, the same signal that's a real bug in Python/JS. Now downgraded one notch with an explanatory note for tolerant languages.
- **TS/JS constructors misreported as dead code (BACK-1009)** — `new ClassName()` never matches the AST's literal `"constructor"` name; excluded from `calls://?uncalled`, was 18.5% of all hits on a VS Code sample.
- **`fetch_corpus.py --list` reported presence via `exists()`, not real state (BACK-1002)** — a stray unrelated repo sitting in the same cache dir masked 3 completely unfetched corpora as "present." Now checks SHA + `git ls-tree` for real content.
- **Interface extraction re-walked the tree uncached on every call (BACK-1003, perf)** — C#/Java/PHP paid this twice per file via `overview`; attributed 41% of `overview`'s wall time on a C# corpus. Now covered by the same disk cache as the rest of `get_structure()`.
- **`REVEAL_MAX_WORKERS` wasn't honored by `stats`'s directory-scan pool (BACK-1004)** — the only uncapped worker pool reachable from `overview`/`stats://`; concurrent engagement scans could push each other past timeout.
- **`?patches=` boolean coercion was case-sensitive (BACK-1018)** — `True`/`TRUE` silently ignored, unlike every other boolean query param.
- **xlsx powerpivot banner build failure invisible to the envelope** — found by B007's first real run; `_get_workbook_overview` never wired `composed_meta()` into its result at all.

### Changed
- **Doc-hygiene pre-release check now ratchets against a tracked baseline** (`.github/doc_hygiene_baseline.txt`, mirrors `.github/b006_baseline.txt`'s pattern) instead of failing on all pre-existing issues every release — most of that count is `VALIDATION.md` links into `internal-docs/`, intentionally moved out of the public repo. Also excludes `build/`/`dist/`/`*.egg-info` from the scan (was counting stale local build artifacts as shipped docs).

Known open items not addressed in this release: `BACK-1021` (no confidence signal for unsupported rule-category coverage) and `BACK-738` (Kotlin/Compose silent AST-drop) remain open, scoped, documented caveats.

## [0.115.0] - 2026-08-07 (sessions hidden-matter-0806, vivid-glint-0806, fugivo-0806, roaring-steam-0806, omniscient-shield-0806, tempestuous-breeze-0807, wiyomexi-0807)

### Added
- **`reveal offline` subcommand (BACK-980)** — pre-downloads tree-sitter grammars for offline/air-gapped use, surfacing download failures instead of letting them fail silently later mid-parse (BACK-979).
- **B006 CI regression gate (BACK-988)** — `reveal check reveal --select=B006` now runs in CI as a ratchet against `.github/b006_baseline.txt`, so a new silent broad-exception handler fails the build instead of landing unnoticed. Shipped broken (see Fixed) and repaired same-day once first validated live.

### Fixed
- **Silent-exception-swallowing audit, round 2 (BACK-979 through BACK-992, BACK-989 triage 200→79 tracked hits)** — a second full pass of the bug class from v0.113/0.114 (an infrastructure failure rendering as a clean/healthy/empty result instead of a visible error). Most user-facing: `reveal doc.md <element> --frontmatter` told users "No YAML frontmatter found" even when their block had a syntax error, pointing them at exactly the wrong fix (BACK-989). Also fixed: `reveal health`'s code-check silently reported `"code: healthy"` when its own `reveal check` subprocess produced unparseable output (BACK-989); composite adapters (`hotspots://`, `architecture://`, `deps://`, `overview://`) swallowed sub-scan crashes into an empty section indistinguishable from a genuinely clean result — added `ResourceAdapter.compose()` to attribute the failure into `meta.errors` instead (BACK-984); a corrupted git `HEAD` and a malformed local config file both silently behaved identically to "nothing there" (BACK-989); explicit `0` in a numeric query param was treated as absent, not as the value zero (BACK-985); tree-sitter parse failures in `imports://` and AST parse-cache misses now log at warning instead of debug (BACK-982, BACK-991); `reveal check()` crashes, xlsx power-query/power-pivot handlers, git diff/commit-diff helpers, session-search parsing, office XML-part reads, Claude workspace file handlers, and `nav_surface_*`/`nav_contracts_*` parsing all now surface failures instead of hiding them (BACK-981, BACK-983, BACK-989, BACK-990); `reveal review` sub-analyses now warn to stderr instead of failing silently.
- **B006 detector generalized (BACK-983, BACK-992, BACK-989)** — recognizes deferred error-variable use (captured in one statement, read back later in the same block), helper-call/dict-literal/`ResultBuilder.create_error` signals, and logged-but-silent handlers as visible failure signals. Cleared 121 false positives with zero per-site code changes; real tracked hits on reveal's own source: 200 → 79.
- **`help://` discoverability and payload-size fixes (BACK-996 through BACK-1000)** — bare `help://examples --format=json` now returns its own `query_recipes_index` type instead of overloading the "unknown task" error shape (BACK-998); `static_guides` in `help://` JSON deduped from ~110 alias/adapter-guide entries to the 33 index-worthy ones text already showed, cutting the raw payload 33,029 → 14,164 bytes (BACK-999); 11 previously-uncovered adapters (contracts, trace, hotspots, deps, testability, surface, architecture, json, autossl, cpanel, letsencrypt) now have a recipe under `help://examples/<task>`, sourced from their own live schema examples (BACK-1000); `deps://`/`depends://`/`imports://` descriptions and `help://tricks` ↔ `help://examples` cross-linked in both directions (BACK-996, BACK-997). Found mid-work: the regression test guarding recipe `output_type` correctness iterated a hardcoded 6-of-11 task list, missing 5 categories entirely — exactly how 15 pre-existing wrong `output_type` values (e.g. `data`'s `xlsx_overview`, not a real registered type) went undetected; fixed to iterate live, all 15 corrected, and `calls://`'s schema gained 3 result types it was actually returning but never declared.
- **B006 CI gate false-failure under `bash -e -o pipefail`** — the gate above (BACK-988) piped `reveal check`'s exit code (nonzero whenever any issue is found, which is expected — the baseline is nonzero by design) straight into `python3`, killing the step before the baseline comparison ever ran. Failed on every push since introduction; never validated live because the 24-commit batch push that introduced it only triggered CI on the final SHA. Fixed to discard the expected nonzero exit while still letting `pipefail` catch a genuine parse failure.

## [0.114.0] - 2026-08-06 (sessions whispered-demon-0802, noble-leviathan-0802, scorching-steam-0802, fuchsia-hue-0803, zealous-deathmarch-0803, dimubugu-0803, modipozo-0802, molten-mission-0802, oceanic-prophet-0802, invisible-gravity-0803, dukuni-0803, iridescent-ray-0803, neural-isotope-0803, toxic-kingdom-0804, meteoric-overlord-0804, undiscovered-neutron-0804, crackling-dawn-0804, fierce-grove-0804, hyper-knockout-0804, eclipsing-juggernaut-0804, astral-antimatter-0805, fopumamu-0805, indomitable-banshee-0805, breezy-blizzard-0805, burning-parsec-0805, yaeger-vampire-0805, rainbow-mural-0805)

### Added
- **CLI report envelope migration complete (BACK-904, BACK-905, BACK-955 through BACK-962, BACK-949)** — every remaining hand-rolled CLI report now emits through `ResultBuilder`/the Output Contract instead of ad-hoc dicts/prints: `surface://`, `contracts://`, `hotspots://`, `deps://`, `architecture://`, `overview://`, `testability://`, `trace://`, `pack://`, and `check`'s `--format json` output, plus `claude://`/`codex://`/`depends://`/`patches://`'s hand-rolled result dicts migrated to `ResultBuilder.create()`. `trace://` and `pack://` (highest-risk: `pack`'s output is load-bearing for downstream LLM consumption) were sequenced last and verified for CLI/MCP compatibility. Closes out the architecture initiative that Output Contract v1.1 (v0.113.0) started.
- **Help-system coherence pass (BACK-926 through BACK-936)** — unified `help://` signposting onto a single `next` field derived from adapter relationships (deleted the dead, mostly-unreachable breadcrumbs path); made `see_also` reachable through guide-shadow dispatch and repositioned it as external/cross-tool pointers (fixed 2 dead pointers, 2 `None` entries); added "Details: reveal help://x" affordance to guide-index entries (parity with adapter entries); marked ~40 alias help topics in `GuideEntry` so reachability audits can filter noise; cross-signposted `help://help` (meta guide) vs bare `help://` (topic index) so the identity collision no longer reads as circular; fixed a bug where `_summarize_schema` corrupted `/full` output in-process by unconditionally appending a redundant pointer; de-boilerplated 5 stale guide "Related Documentation" sections (ssl, env, domain, claude, diff — was ~37% accurate).
- **`claude://` `/user`+`/assistant` consolidated into `?raw` (BACK-939)** — 8 overlapping message-reading resources down to 6; `/prompts?raw` and `/messages?raw` reach full parity with the removed elements, no capability lost. Landed alongside two real defects found during the same full-corpus validation pass: `_is_real_prompt()` misclassified harness-injected text (async Agent-tool `<task-notification>` completions, bash-mode wrappers) as real human prompts — ~30% of `/prompts` entries in Agent-heavy sessions before the fix (BACK-937, fixes `/prompts`, `/digest`, `/exchanges` together); `/workflow` permanently marked every successfully-launched background Agent call as an error since `status='async_launched'` fell into the generic "not completed = error" branch — added a `pending` outcome and fixed the backgrounded-flag detection to also key off `isAsync`.
- **Canonical `ResourceAdapter.__init__` signature; construction try-chain retired for all adapters (BACK-907)** — all 25 registered adapters now implement `__init__(resource='', query=None, **kwargs)` directly (`LEGACY_INIT = False`), so `from_uri` constructs them in one call instead of guessing across `factory.py`'s 5-strategy try-chain (no-arg / query-parsing / resource-arg / keyword-args / full-uri). Two real latent bugs were caught and fixed as a byproduct of tracing the old try-chain to design each migration correctly: `letsencrypt://`'s wrong-scheme guard rejected a query-only resource under router construction (silently dropping `?check-orphans`), and `autossl://latest` silently behaved identically to bare `autossl://` (listed all runs instead of parsing the latest one) because the old chain's no-args strategy always won first. `git://` and `diff://` — flagged as needing the most invasive rework — turned out to already support the canonical 2-positional-arg call shape via pre-existing backward-compatibility logic; only `LEGACY_INIT = False` was needed. New `test_canonical_init_adapters_match_signature` contract test enforces the signature going forward.
- **`codex://` primitive-parity pass (BACK-943, BACK-944, BACK-945, BACK-946)** — closes the gap found by a codex:// vs claude:// primitive audit (BACK-942): `/digest`, `/exchanges` (each prompt paired with the agent's *final* reply, not first), `/message/<n>` (raw JSONL record by index, negative indexing supported); `?key=` dot-path drill-down on `codex://config` applied *after* secret masking; `?since=`/`?until=` date scoping on session filter/search; `codex://skills` and `codex://plugins` (parity with `claude://agents`/`claude://hooks`). `reasoning`/`thinking` and `goal` were investigated and found genuinely not portable (codex reasoning content is encrypted ciphertext at the source; `goal` has no `claude://` equivalent) — documented, not built.
- **M104: detect hardcoded collection literals in JS/TS/Go/Rust/Java (BACK-750)**.
- **Project-configurable entry-point decorators for `calls://?uncalled` (BACK-952)** — dead-code detection no longer flags a project's own framework entry points (route handlers, event listeners, etc.) as unreachable.
- **Dart map-subscript read/write detection for `--keys VAR` (BACK-582)**.

### Changed
- **`codex://` query params renamed (BACK-947, breaking)** — `?search=` (SQLite metadata match) and `?content=` (full-text JSONL scan) are now `?filter=` and `?search=` respectively, aligning with `claude://`'s established meaning where `?search=` always means content search. Not aliased — old names now surface via reveal's unknown-query-param warning instead of silently matching.
- **`factory.py`'s adapter construction try-chain retired to a documented, deprecated plugin-only shim (BACK-948)** — dead code for every production adapter now that BACK-907 (above) is complete; kept only as a fallback for third-party plugin adapters that haven't migrated to the canonical signature yet.

### Fixed
- **SQL injection: `mysql://`/`sqlite://` unescaped identifier interpolation (BACK-896, BACK-897)** — `mysql` storage.py interpolated `db_name` unescaped into a `WHERE` clause; `sqlite` adapter.py interpolated a table name unescaped across 6 queries. Both now parameterized/quoted.
- **`types.py` renamed to `reveal_types.py` (BACK-900)** — the repo-root module was shadowing Python's stdlib `types` module, a latent footgun for any code doing `import types` downstream of reveal on `sys.path`.
- **`analyzers/` → `adapters/` inverted import cycle broken (BACK-911)**.
- **MCP stdout/stderr capture serialized against concurrent tool calls (BACK-898)** — prevented output interleaving/corruption under concurrent `reveal-mcp` tool invocations.
- **`SQLiteAdapter` missing explicit `close()`/context-manager support (BACK-899)** — resource-leak fix.
- **`--grep` hints at the BRE `\|` alternation mistake instead of silently no-op'ing (BACK-921)**.
- **Mistyped/missing class-name keys in `get_file_type_from_analyzer` corrected (BACK-922)** — could misreport a file's detected type.
- **`patches://testability` boundary-join oracle: two real defects fixed (BACK-974)** — a false negative on Home-Assistant-style `__init__.py` entry points (`async_setup_entry` and friends; 49/49 misses on the corpus, now 0) and a false-positive class from an unanchored module-name match colliding with an unrelated same-named component (12 of 14 spurious matches fixed).
- **Go `contracts://` implementer matching required only method name, not signature (BACK-816)** — a struct method sharing a name but not a return/parameter type could falsely satisfy an interface (the `ObserverVec`/`*Vec` shape from `client_golang`); now requires a name+parameter/return-type-text match, not name alone.
- **Plain directory listing silently ignored `--format json`, always returning ASCII tree/file-list text (BACK-975)**.
- **`--rules` flag's summary line mislabeled the enabled count as "Total" (BACK-977)** — 57 real rules, 55 enabled, 2 opt-in; the flag said "Total: 55 rules". Aligned to `help://rules`'s already-correct phrasing.

Full test suite: 11,681 passing, 28 skipped, 2 xfailed. `reveal reveal:// --check`: 0 issues. I002 budget: 0/23.

## [0.113.0] - 2026-08-02 (sessions vigajuna-0731, airless-dwarf-0731, eclipsing-jammer-0731, orbiting-blackhole-0731, primordial-signal-0731, humid-downpour-0801, platinum-light-0801, malevolent-underworld-0801, howling-glacier-0801, approaching-matter-0801, nexobite-0801)

### Added
- **Output Contract v1.1 migration complete (BACK-885, BACK-891, BACK-892)** — the last analyzers/adapters still hardcoded at `contract_version: '1.0'` are migrated onto `ResultBuilder`: all 19 `analyzers/` files, all 31 `adapters/` files, and `xlsx.py`'s separate 20-call-site gap. Along the way, a systematic AST self-audit found and fixed several pre-existing bugs where error/edge-case branches returned bare dicts with no contract fields at all (`ini`/`csv`/`jupyter`/`xml` analyzers, `html.py`, office analyzers, `git://`'s silent 1.0 default).
- **`--provenance` flag (BACK-881)** — attaches an `execution` block (reveal_version, command, platform, python_version, analyzed-repo commit/dirty state, config digest) to JSON adapter output. Off by default. Required a prerequisite consolidation (BACK-893) of ~35 scattered JSON-emission call sites onto one funnel (`print_json_result()`), which also fixed a latent crash risk in the `git://`/`reveal://` renderers that had no JSON emission path at all.
- **Capability validation-status data (BACK-880)** — `LanguageCapability` extended with measured recall/precision/corpus/sample-caveats per (language, signal), sourced from `VALIDATION.md` and queryable via `--capabilities`/`--language-info` (71 entries across 19 languages).
- **Scope/completeness census block (BACK-884)** — `overview`/`architecture`/`surface`/`check` now report a `scope` block (files discovered/analyzed/skipped, excluded-by-reason, per-language capability tier). Built on four prerequisite fixes: `assess_language_coverage` skipping dirs context-sensitively like `surface`/`file_checker` does (BACK-887, a real correctness bug), a unified supported-language source of truth (BACK-888), skip-reason counts from `collect_files_to_check` (BACK-889), and a shared `LanguageCoverage.to_scope_dict()` deduping `surface.py`/`contracts.py` (BACK-890).
- **Custom-rule authoring guide (BACK-858)** — documents user-global (`~/.local/share/reveal/rules/`) and project-local (`<root>/.reveal/rules/`) custom rule authoring now that discovery actually works (BACK-856): category-subdirectory requirement, filename/class-name convention, severity/category coercion. New `RULE_AUTHORING_GUIDE.md`, every claim dogfooded end-to-end.
- **`tasks://` plugin-adapter worked example (BACK-878)** — a real, working third-party adapter under `examples/plugin-adapters/tasks-adapter/` demonstrating `.reveal/adapters/` plugin discovery (BACK-256), with a README walkthrough.
- **`reveal-mcp` migrated to mcp 2.0's `MCPServer` API (BACK-895)** — `FastMCP` → `MCPServer` (import/instantiation), `mcp.host`/`mcp.port` attribute assignment → `host=`/`port=` kwargs on `run()` (the one real API break beyond the rename). Verified against a real mcp 2.0.0 install: all 59 `test_mcp_server.py` tests pass, and `streamable-http` transport confirmed to actually bind and serve, not just import cleanly.

### Fixed
- **`markdown://` `--frontmatter` text-mode hint + `MARKDOWN_GUIDE.md` discoverability (BACK-894)** — text mode silently no-op'd instead of hinting that `--frontmatter` needs `--format json`; the guide taught a `find`/`jq` loop that `markdown://` already replaces.
- **Directory-truncation hint named the wrong flag (BACK-864)** — `show_directory_tree`'s truncation hint always said "use `--max-entries 0`" even when truncation was actually caused by the per-directory `dir_limit`, where that flag alone does nothing. Hint now names only the flag(s) that would actually help.
- **`STABILITY.md` refreshed (BACK-886)** — was ~4 months/70 releases stale (v0.36-0.40 era counts, a broken example, a false v1.0-blocker claim); drift-prone sections converted to live-command pointers.
- **Dead-code/DRY cleanup (BACK-DD-1, BACK-DD-2)** — `contracts.py` deduped against `surface.py`'s single-source-of-truth language set; `ResultBuilder.create_meta()`'s unreachable `return meta if meta else {}` simplified (warnings/errors are always set, so `meta` can never be empty).
- **`diff://`/`git://` error-message conflation (BACK-619 follow-up)** — `get_file_at_ref` caught ref-resolution and path-lookup failures in one `except` block, so a bad/transient ref surfaced as a misleading "File not found" instead of a ref-resolution error. Split into two blocks with distinct messages; also restored traceback chaining on `resolve_git_adapter`'s blanket `except Exception`, which had been discarding the original exception. The underlying BACK-619 report (a one-time `diff://` second-ref failure) still doesn't reproduce after 56+ stress-test runs across three investigations — rejected as no-repro — but a future recurrence will now actually be diagnosable.
- **CLI not-found hint no longer suggests a nonexistent path** — `reveal <path>`'s "Try: reveal `<cwd>/<path>`" hint was constructed by string-joining without checking the result exists; a mistyped path could get a "fix" that was equally wrong. Hint is now only shown when it actually resolves.
- Flaky test hang-guard timeout bumped 10s → 30s (check/hotspots tests under `-n auto`).

Full test suite: 11,700 passing. `reveal reveal:// --check`: 0 issues. I002 budget: 0/23.

## [0.112.0] - 2026-07-27 (sessions freezing-dewpoint-0726, icy-mistral-0727)

### Added
- **`markdown://` ranked `?body-contains=` search + `?explain` (BACK-869)** — results now rank best-first by `relevance_score` (term frequency + heading-proximity boost) instead of directory order; `?explain` adds a per-term `term_counts`/`heading_hits` breakdown for each match.
- **`markdown://` `--related` link-graph fallback (BACK-870)** — when a doc has no `related`/`related_docs`/`see_also`/`references` frontmatter, `--related` now falls back to the computed link graph (`build_link_graph`/`get_backlinks`, BACK-813) so undocumented docs still get a related-docs view.
- **`markdown://` `?lint`/`?lint-fields=` frontmatter maintenance queue (BACK-871)** — surfaces malformed YAML and files with no frontmatter block as a single issue list across a directory; `&lint-fields=f1,f2` additionally flags files missing configurable required fields. Mirrors Beth's `quality` frontmatter-lint view, closing one of the three Beth-parity gaps tracked under BACK-865.
- **Persistent disk cache for `build_link_graph` (BACK-866)** — mirrors BACK-536's import-graph cache pattern: fingerprints every markdown file's `(relpath, mtime_ns, size)`, caches the built graph on disk, invalidates on any edit/add/delete. `?link-graph`, `?backlinks=`, and `--related`'s link-derived fallback all benefit transparently — a warm cache hit replaces a full tree walk with a stat-only pass.

### Fixed
- **Windows path separators in `markdown://`'s related-links fallback (BACK-876)** — `_derive_related_paths_from_links` built relative paths with `str(path.relative_to(root))` plus a manual backslash replace; swapped to the canonical `to_posix()` helper.
- **CI regressions surfaced on first run against BACK-865/866/869-871 (BACK-877)** — those commits landed after v0.111.0's last CI run and sat local/unpushed for ~22h. Fixed two real, pre-existing bugs once CI actually ran: `?lint`'s result was hand-built as a raw dict instead of via `ResultBuilder.create()` (broke the hand-built-contract-literal ratchet test), and a related-links test compared against an unresolved `tempfile.mkdtemp()` path while the implementation correctly resolves symlinks — harmless on Linux, a real mismatch on macOS (`/var`→`/private/var`) and Windows (8.3 short-name aliasing).

Full markdown-adapter test surface: 333/333 passing. `reveal reveal:// --check`: 0 issues.

## [0.111.0] - 2026-07-26 (sessions epic-seraph-0724, unearthly-scout-0724, hidden-golem-0724, drizzling-humidity-0724, lingering-sleet-0724, steel-sheen-0724, emerald-rainbow-0724, elliptical-sun-0725, khaki-glaze-0725, crystalline-mosaic-0725, microgravity-portal-0725, arcane-cyclops-0725, coral-aurora-0725, nosecoru-0725, invisible-thruster-0725, rainy-dusk-0725, drizzling-gust-0725, rainy-iceberg-0726)

### Added
- **`pack --focus` relevance ranking via import-graph personalized PageRank (BACK-833)** — ranks files by structural relatedness to the focus term, not just literal substring match; `ImportsAdapter`'s resolved graph now disk-caches (BACK-834, 4.7x/3x speedup on repeat calls).
- **`markdown://` `?backlinks=<path>` targeted single-doc query (BACK-813)** — cheap "who references this doc" lookup without walking the whole link graph; verified against a real 438-file/2,168-edge doc tree.
- **`reveal_grep`/`reveal_trace` MCP tools + MCP tool annotations (BACK-839)** — closed the two CLI capability gaps genuinely unreachable via any existing MCP tool; added `readOnlyHint`/`idempotentHint`/`openWorldHint` annotations to all 8 tools.
- **`help://rules`/`help://languages` URI doors (BACK-846)** and **`help://schemas/all` + `help://schemas/index` thin rung (BACK-840)** — close the last flag-only holes MCP clients (URI-only) couldn't reach.
- **Progressive-disclosure pass on `--help`/`help://schemas` (BACK-837/838)** — `--help` output cut ~60% (new `--help-all` for the full flag reference); `help://schemas/<adapter>` tier 604–10,104 → 381–4,013 tokens, full JSON-Schema bodies moved behind `/<output_type>`/`/full`.

### Fixed
- **`contracts`/`cli`/`http` recall-oracle program complete across all 9 remaining languages (BACK-791)** — Go, Rust, C++, C#, PHP, Swift, Kotlin, Ruby, and Java each measured against an independently-derived ground-truth oracle on a large real corpus (Kubernetes, Meilisearch, Godot/Assimp, Jellyfin, WordPress, Kickstarter-iOS, Discourse, Elasticsearch, and others) and diffed against reveal's real CLI output. **15 real scanner defects found and fixed**, every one confirmed live before fixing and covered by a regression test; all 9 languages now 100%/100% recall+precision on every measured category. Highest-impact single fix: Java heritage clauses carrying type arguments or package qualification (`extends Bar<Baz>`, `extends pkg.Bar`) were silently dropped entirely — **517 of 2,527 real implementer relationships (20.5%)** missing on a real corpus before the fix (BACK-812). Full per-language breakdown: Go (BACK-792, no defects), Rust implementer same-name-across-files collision (BACK-793/794), C++ DLL-export-macro class invisibility plus `final`-specifier/preprocessor follow-ups (BACK-795/796), C# records/qualified-name bases/method-name-vs-return-type confusion (BACK-797–800), PHP anonymous-class bases (BACK-801/802), Swift `extension` conformance invisibility (BACK-803/804), Kotlin `object` declarations and interface-delegation-by-object bases (BACK-805–807), Ruby `prepend` mixin (BACK-808/809), Java record bases and generic/qualified heritage (BACK-810–812). Also closed alongside the same program: `http` framework-provenance checks for Python/TS so real Flask/FastAPI/Express usage is distinguished from decorator-shaped lookalikes (BACK-790); MCP tool-decorator provenance to stop a LangChain `@tool` collision (BACK-786) and TS `registerTool()`/typed-param/`server.tool()` provenance (BACK-785/787/788); TS class heritage silently dropping dotted/namespaced `extends` bases like `React.Component` (BACK-784); 5 further dd-validation gaps — subscripted generic `Protocol[T]` bases, `metaclass=ABCMeta` keyword-arg detection, pydantic `BaseModel` inheritance linking, `os.environ` subscript read/write, and a file-write false-positive/double-count (BACK-777/778/781/782/783); `contracts` silently dropping every non-winning language's output in polyglot repos instead of dispatching each independently (BACK-780); a db/network/sdk taxonomy sweep reclassifying `boto3` and adding 7 missing packages (BACK-779); and promoting `node_taxonomy.py` to the single source of truth for tree-sitter node-type constants, which caught a live C# record cross-taxonomy gap along the way (BACK-814).
- **`mysql://` CLI-routed connection strings silently dropped host/user/password (BACK-863)** — the CLI adapter factory strips the `mysql://` scheme before construction, and `urlparse()` on a scheme-less string has no netloc to work with; reveal's own primary documented example, `reveal mysql://localhost`, never actually used "localhost" and silently fell back entirely to `~/.my.cnf` with no warning. Found via BACK-859's dogfooding sweep.
- **`diff://` directory/git comparisons matched functions/classes by name alone (BACK-861)** — merged unrelated same-named functions in different files into phantom "modified" entries; `reveal diff://git://HEAD/.:.`, reveal's own suggested pre-commit/code-review command, showed 2000+ lines of noise on a clean tree. Fixed by keying on `(file, name)`.
- **`diff://` code-review breadcrumb's "deep dive" suggestion never printed (BACK-862)** — wrong dict key (`change` vs the actual `type`) meant the suggestion silently never fired and the numbered workflow list always started at "2." Also removed a duplicate, unreachable `'code-review'` breadcrumb handler.
- **`imports://?unused` cache-poisoning (BACK-848)** — stale cached `file_path` on cache hits broke `find_unused_imports()`'s dict lookup, producing 38 false positives on reveal's own codebase.
- **`reveal health` resilience (BACK-853)** — one bad target (e.g. a `PermissionError` on an unreadable `.gitignore`) no longer crashes the whole run and discards every other target's results; a crashed `check` subprocess no longer silently reports `code: healthy`.
- **Custom rule discovery was entirely dead (BACK-856)** — user-global and project-local custom rules failed with a silently-swallowed `ModuleNotFoundError` on every load; now actually works.
- **`reveal --rules` crashed on any rule category outside the ten known prefixes (BACK-855)**; **`reveal check <dir>` rendered every finding with the LOW severity icon regardless of real severity (BACK-857)**; **`reveal dev` scaffolds now tell users to register new adapters/analyzers (BACK-854)**, correcting a "works immediately" claim that wasn't true.
- **V016/V017/V023 false positives on test-path substring collisions (BACK-852)**, **`--sideeffects` missing the `os.fdopen`/`os.replace` atomic-write idiom (BACK-851)**, **V014's CI-red self-check false-positiving across unrelated help pages (BACK-849)**.
- **help:// navigation hygiene closed out (BACK-847/845/841/840/846/585)** — eliminated the remaining dead-end pages, deduped the topic listing (119→95 unique), cross-signposted `help://schema` vs `help://schemas`, completed breadcrumbs' related-adapter map.
- **reveal-mcp audited against MCP best practices (BACK-836/839)** — tool descriptions trimmed to discovery tier, read-only/idempotent/open-world annotations added to all tools, 2 real capability gaps closed.

## [0.110.0] - 2026-07-23 (sessions neural-venom-0715, infinite-meteorite-0715, sparkling-beam-0715, divine-crown-0715, sunny-barometer-0715, undiscovered-cluster-0715, sonic-grid-0715, pojuguse-0715, burning-belt-0716, amber-spectrum-0717, vomuxote-0717, silver-kaleidoscope-0717, garnet-tincture-0718, brewing-humidity-0718, mild-frost-0718, airless-nebula-0718, lohihozi-0718, rufiloro-0718, neon-impact-0718, yawning-pulse-0718, nuketuse-0718, yesaru-0718, maroon-chroma-0718, kinetic-goliath-0718, cobalt-dawn-0718, mighty-oracle-0718, foggy-vortex-0719, spinning-parsec-0719, gigantic-venom-0719, approaching-energy-0719, sultry-chinook-0719, rose-mosaic-0719, drizzling-tide-0718, dalesoko-0719, parched-tempest-0719, wild-chinook-0719, steel-fire-0719, mighty-herald-0719, temperate-shower-0719, gentle-haze-0719, summoned-wyvern-0719, pulse-crash-0719, colliding-quasar-0719, approaching-fog-0720, kilizu-0720, merging-universe-0720, whispered-pegasus-0720, fiery-warrior-0720, descending-trajectory-0720, aerial-fate-0720, stormy-avalanche-0720, volcanic-prophet-0720, pibapise-0720, extragalactic-gravity-0720, cavome-0720, habitable-observatory-0720, zehewo-0720, orbiting-quasar-0720, zero-galaxy-0721, receding-satellite-0721, elliptical-thruster-0721, thunderous-killswitch-0721, sienna-radiance-0721, slate-shade-0721, muted-stone-0721, revealed-quasar-0721, aqua-beam-0721, intergalactic-signal-0721, keduvive-0721, cursed-underworld-0721, coastal-derecho-0721, revealed-wyvern-0722, temaja-0722, polar-mistral-0722, sunny-zephyr-0722, thundering-storm-0722, frigid-permafrost-0722, heroic-phoenix-0722, vector-rampage-0723, holographic-uprising-0723, titanium-jackhammer-0723, binary-exoplanet-0723, ascending-signal-0723, twinkling-payload-0723, chilling-lightning-0723, stormy-mistral-0723, exploding-parsec-0723, super-overlord-0723, frigid-glacier-0723, magnetic-comet-0723, desert-tempest-0723)

### Added
- **`calls://` call-graph recall program complete across all 19 supported languages (BACK-730)** — Java, Ruby, PHP, C#, Kotlin, Swift, Scala, C++, JS/TSX, Zig, C, Lua, GDScript, and Dart each measured against an independent-oracle ground truth and brought to 89–100% recall, joining the previously-measured Python/TS/Go/Rust. Worst finding: **Dart had no dedicated call-expression node kind at all** — every call site in Dart source was invisible to `calls://` until a dedicated fix (BACK-760/761/763-767/769).
- **Side-effect taxonomy recall sweep closes BACK-718** — Zig 53.2%→98.4%, Scala 33.7%→66.3%, Dart 44.4%→84.9%, GDScript 20.0%→69.3%, plus cross-language `classify_call` false-positive fixes and a Lua taxonomy correction (BACK-720/721/722/723/724/725).
- **TypeScript/JS import resolution deepened** — tsconfig `extends` chains (BACK-705), `paths`/`baseUrl` aliases (BACK-694), project references (BACK-773), and monorepo `package.json` exports-map resolution (BACK-772) all now resolve correctly; nest-corpus recall held at 81.21%→99.93% across the arc.
- `pytest-xdist` parallel test execution on by default (~2.5x local speedup); `scripts/release.sh` now gates on GitHub Actions CI status for HEAD before shipping (BACK-578).

### Fixed
- **`stats://hotspots` honors per-project rule config (BACK-775)** — `long_functions`/`deep_nesting` previously read hardcoded C902/C905 thresholds instead of a project's own `.reveal.yaml` overrides, disagreeing with what `--check` reported for the same file. New `RuleRegistry.get_configured_rule()` helper resolves the same configured-threshold path `check_file()` already used.
- **C902 no longer counts docstrings/comments as function length (BACK-776)**, and two more instances of the C902 data-literal false positive (large `dict`/schema literals misread as function body) fixed by extracting to module constants (`cli/defaults.py`, `autossl/adapter.py`).
- **V023 (Output Contract) false positive on `super().get_structure()` delegation** — 7 language analyzers that delegate to the base class were flagged for "missing" contract fields the base class already supplies; the rule's delegation carve-out list was inconsistent with its own dispatcher-delegation exemptions for the identical reason. Fixed at the rule level with a regression test.
- **V030 unused `from pathlib import Path` removed**; dict-heatmap now distinguishes a non-Python project from a genuinely clean Python one instead of conflating the two (BACK-749); Dart bare-name extraction disambiguates abstract+override pairs that previously resolved to the wrong candidate (BACK-771).
- **CI red on every push since `pytest-xdist` went default** — `addopts` added `-n auto` but `pytest-xdist` was never added to `[dev]` dependencies, so CI's `pip install -e ".[dev]"` never installed it and every matrix job failed instantly with "unrecognized arguments: -n". Root-caused and fixed as part of this release's pre-flight.
- Repo-wide quality score 94.4→96.0/100 (`stats://reveal?hotspots=true`) from this cycle's dogfooding pass.

## [0.109.0] - 2026-07-15 (sessions floating-trajectory-0713, senarexe-0713, strong-emissary-0713, kotaca-0713, cloudy-coldsnap-0713, burning-moon-0713, spinning-cosmos-0714, enchanted-dragon-0714, frosty-typhoon-0714, ivory-paint-0714, vengeful-gargoyle-0714, rainy-haze-0714, nuclear-nemesis-0714, galactic-expedition-0714, cybernetic-apocalypse-0714, xapebaga-0714, onyx-patina-0714, jaberidi-0714, jade-hue-0714, violet-ray-0715, codofura-0715, oceanic-throne-0715, nebular-station-0715, glossy-spectrum-0715)

### Added
- **`contracts`/`surface` reach all 11 languages (BACK-403 pt 2 / BACK-588 closed)** — Go (interfaces as contracts, structural method-set implementer match — Go has no `implements`), Rust (traits as contracts, `impl Trait for Type` implementers), and C++ (pure-virtual abstract classes as contracts, cpp-httplib/Crow routes, `getenv`/`ofstream`/`int main`/`#include` taxonomy) added, matching the existing 8. Residual gaps closed same cycle: C++ `.h`-header-only classes now reached (BACK-630, registry's C/C++ content-sniff reused), plain JS/JSX contracts (BACK-631, previously `.ts`/`.tsx`-only).
- **Persistent disk-cache program** — `TreeSitterAnalyzer.get_structure()` (BACK-535/614, ~100x on repeat invocations), the import graph (BACK-536/608), `get_churn_counts()`'s whole-repo history walk (BACK-624, 78s→2.25s on a real corpus), and `extract_imports()` across Python then JS/Go/Rust/Zig/generic (BACK-625/626) all now persist to disk across invocations instead of re-walking on every call. I002 whole-project cycle detection auto-skips above 2,000 files with an honest decline instead of hanging silently (BACK-615); a related nondeterminism bug in `find_cycles()` (hash-seed-dependent neighbor iteration) fixed alongside (BACK-627).
- **`depends://` scan-root resolution rewrite** — explicit `.reveal.yaml root: true` (BACK-609) and a `?root=DIR` override (BACK-610) join the existing inferred markers; all 5 of reveal's previously-divergent project-root resolvers (`depends`, `config`, I002, D005) consolidated onto one shared `resolve_project_root` (BACK-612).
- **`collect_effects`/`--sideeffects` env property-access channel (BACK-644)** — bare property/subscript env reads with no call node (`process.env.FOO`, `ENV['FOO']`, `os.environ['FOO']`) are now classified; previously invisible to the call-only classifier.
- Git subsystem's remaining hand-built contract dicts migrated to `ResultBuilder.create` (BACK-577/511). `/exchanges` recipe added to `help://examples/sessions` (BACK-613).

### Fixed
- **`master` CI red 11h+ across 2 pushes, restored to green** — a treesitter-accessor ratchet violation from several sessions of new-language work (114 new raw `.kind()`/`.start_byte()`/`.end_byte()` sites not routed through the BACK-573 compat layer) migrated back to baseline (BACK-655); 3 tests with hardcoded line ranges that a prior fix shifted out from under them relocated (BACK-656); a Ruby `singleton_method` taxonomy-mirroring gap between extraction and scope taxonomies fixed (BACK-657); a dead eager `git config` read that only raised in CI's config-less environment removed (BACK-658).
- **BACK-547 `--sideeffects`/`--boundary` recall-oracle program continued across 8 more real-corpus measurement loops** (Go/Python ×2/Java/Ruby/PHP, plus cross-language false-positive sweeps) — Go 57.4%→96.3%, Python precision FPs 2→0, Java 81.0%→97.5%, Ruby db 13.5%→97.1%, PHP 78.7%→97.5%. Two real structural bugs found in the process, not just taxonomy gaps: Ruby `singleton_method` (`def self.foo`) was entirely missing from `FUNCTION_NODE_TYPES` — invisible to `--outline` and bare-name lookup outright (BACK-647, the single largest recall jump in the whole program); Java/C# `constructor_declaration` missing from the shared taxonomy caused a constructor's effects to silently leak its enclosing class's whole body (BACK-638). Cross-language false-positive fixes: bare-verb subsequence over-fire (BACK-635), unscoped receiver-name collisions — `conn`/`session`/`cache`/`requests` (BACK-594/640).
- **C++/Rust exit-detection tails closed (BACK-431 Issue A, parts 2/3)** — C++ macro-hidden early returns (`CHECK_OR_RETURN`, Godot's `ERR_FAIL_*`), out-of-line qualified method names (`Widget::compute`), and Rust implicit exits (`?`-propagation, bare tail expressions) (BACK-586/587).
- **`ast://` class `bases` populated for C++, Ruby, Scala, and Dart (BACK-645)** — each previously fell through to the Python/TS-shaped base dispatch and silently returned `[]` despite real inheritance in source.
- **C++ operator overloads no longer collide with constructors** — `operator_name`/`destructor_name` were missing from the name-extraction join list, so an overloaded operator was named as the bare class name (BACK-641). **C# bare-name element lookup** now prefers a block-bodied candidate over an abstract/expression-bodied sibling sharing the same name, instead of silently returning the wrong one's (often empty) range (BACK-650); **C# operator overloads** (`operator_declaration`) were entirely invisible to `--outline`/`--boundary`/`--sideeffects` — added to the shared taxonomy plus a dedicated name-extraction strategy (BACK-651).
- **`claude://` adapter drift** — session-overview `--range` was accepted and echoed but had no effect (silent no-op), now errors with a hint toward `/message?range=N-M` (BACK-652); `/assistant?full` was documented but not a recognized query param (BACK-653); `help://` "element not found" errors now hint `--section 'Name'` (BACK-654). `claude-adapter`'s `get_plans`/`get_agents` glob-resolution deduped (BACK-571).
- **Documentation accuracy** — language count (85→87) and quality-rule count (79→80) claims across README/QUICK_START/WHY_REVEAL had drifted silently; V012's floor semantics only catch overclaims, so an underclaim like this isn't self-gating. Coverage gap for rule-count claims (no V-rule equivalent to V012/V013) filed as BACK-659.

## [0.108.1] - 2026-07-13 (session enchanted-gargoyle-0713)

### Fixed
- **Critical: fresh installs of v0.108.0 got a broken parser on every language, every OS (BACK-573)** — `pyproject.toml` pinned only a floor on `tree-sitter-language-pack` (`>=1.8.1`), no ceiling. `tree-sitter-language-pack` 1.12.5 changed `Parser.parse()` to require `bytes` instead of `str` and `Tree.root_node` from a callable method to a property; `treesitter.py`'s broad exception handler around the parse call silently swallowed the resulting `TypeError` and returned an empty tree, so `get_structure()` came back `{}` for every file. Found via the CI "Tests" workflow, which had been red on every platform for ~2 days — the local dev environment's already-installed older pin masked the regression. Capped to `<1.12.5` (1.12.2 confirmed last-known-good via version bisection); real forward-compat work (the ~19 call sites using `.root_node()` as a method) filed as follow-up, not attempted under release pressure.
- **PHP `__DIR__`/constant-anchor import resolution silently failed on Windows (BACK-564/565 regression)** — the absolute module path built by `str(anchor / remainder)` renders native (backslash) separators on Windows, which collided with PHP's `\` namespace separator: `_resolve_module` checked for a namespace split before checking whether the string was a filesystem path, so an absolute Windows path got misparsed as bogus namespace components and resolved to `None` instead of the real file. Reordered the checks — path-shaped strings (absolute, `/`-containing, or source-extension-suffixed) now win over namespace-separator splitting on every platform.
- **`TestTier2Pbixray` (xlsx adapter tests) hard-failed instead of skipping** when the optional `pbixray` extra wasn't installed — which is always, in CI's `.[dev]` install. Added the same `pytest.importorskip` guard this test file already uses for `openpyxl`.

Verified in a venv reproducing CI's exact install (`pip install -e ".[dev]"`, no `pbixray`, dependency resolution matching `pyproject.toml`'s new ceiling): full suite green on all 6 CI platform/Python combinations (ubuntu/macos/windows × 3.10/3.12). Local suite (pinned to the older known-good `tree-sitter-language-pack==1.8.1`) unaffected throughout: 10,885 passed, 0 failed.

## [0.108.0] - 2026-07-13 (sessions glossy-luster-0711, gihudo-0711, rainy-eddy-0711, extragalactic-expedition-0711, titanic-kaiju-0711, ochre-gleam-0711, navy-tint-0711, weightless-horizon-0712, sacred-seraph-0713, merging-station-0713, drifting-neutron-0713, pearl-spark-0713, enchanted-gargoyle-0713)

### Added
- **`contracts`/`surface` extended from 2 to 8 languages (BACK-403 pt 2)** — added Java, C#, PHP, Swift, Kotlin, and Ruby, matching Python/TypeScript. `contracts` classifies interfaces/protocols/abstract classes per language (Ruby: `module` = contract, `include`/`extend` = implementation); `surface` detects CLI entry points, HTTP routes (Spring/ASP.NET/Laravel/Symfony/WordPress/Vapor/Ktor/Sinatra/Rails), env-var reads, and network egress per language's idioms.
- **`--sideeffects --transitive` and `--boundary --transitive` (BACK-545/546)** — follow calls into project-local helper functions instead of only the entry function's own body, for a real interprocedural blast-radius/agentic-exposure read. `--depth` controls hop count (default 2, max 5).
- **`reveal architecture <path> --against REF` (BACK-441)** — architectural diff against a git ref: fan-in/fan-out deltas, circular-dependency groups introduced/resolved, component-coupling changes, complexity-centroid shift, entry-point changes. Base materialized read-only via git; head is the working tree.
- **`VALIDATION.md`** — new external-facing artifact documenting the BACK-547 DD-correctness recall-oracle program: 11 independent-oracle measurement loops across TS, Java, Go, Python, Ruby, Kotlin, Scala, Rust, C#, PHP, and Swift, each diffed against a real-corpus ground truth (`swift package dump-package`, Zeitwerk conventions, etc.). All 11 found real false-negative bugs (silently missing dependents); all 11 fixed.

### Fixed
- **11-language `depends://`/import-graph recall-oracle program complete (BACK-547)** — closed real false-negative bugs found via independent-oracle measurement, most severe: Swift SwiftPM module-target resolution (BACK-567, ~0% → 100% of declared targets — `import Foo` names a whole build module, not a file, so bare-basename matching resolved almost nothing) and PHP require/include string-concatenation + framework-constant resolution (BACK-564/565, 0% → 100% recall on WordPress core). Also: Go single-file directory-keyed edges, Kotlin top-level function/property imports, Scala lowerCamelCase-object members, Rust `crate::`/`super::`/`self::` paths, C# namespace-spanning `using` and namespace-declaration indexing, Zeitwerk path→constant inference, Python package-dir sys.path-root fix (BACK-553/555/559/554/558/557/561-563).
- **`_build_graph` (`depends.py`) complexity 68 → 21 (BACK-566)** — behavior-preserving decomposition of the single worst complexity outlier in the repo into named phases (file discovery, resolution-index build, edge resolution, Zeitwerk convention pass).
- **`nav_surface_*.py` duplicate helpers removed (BACK-570)** — `_get_text`/`_get_line`/`_add_once` were byte-for-byte duplicated across 7 tree-sitter surface scanners; extracted to a shared `nav_surface_common.py`, −128 duplicate lines.
- **CLI unrecognized-argument errors no longer leak unrelated adapter flags (BACK-522)**, **TS/TSX test-callback labels now resolve by name (BACK-530/527)**, **HTML relative-link rewriting no longer mangles multi-level `../` (BACK-550)**, **`SKIP_DIRECTORIES` walk logic is context-sensitive for ambiguous names (BACK-552)**, **Go `Class.method` extraction now resolves receiver methods (BACK-451)**, **C# namespace-declaration indexing closes a circular-dependency false negative (BACK-544)**, **JS/TS bare `.`/`..` directory-barrel imports now resolve (BACK-556)**.
- **5 DD-signal correctness/discoverability gaps closed** — found during the BACK-547 validation pass, folded into the same fix cycle.
- **`AGENT_HELP.md` accuracy** — `surface`'s task section wrongly said "Python only" (stale since TypeScript support shipped); language-count claims for `contracts`/`surface` said "7 languages," missing Ruby; `--transitive` and `architecture --against` were live CLI flags undocumented in the guide. All corrected.

## [0.107.1] - 2026-07-11 (sessions golden-panther-0709, fuchsia-aurora-0710, gaseous-exoplanet-0710, olive-fire-0710, steel-kaleidoscope-0710, wise-shaman-0710, sultry-vortex-0710)

### Added
- **`check --limit N` caps unbounded text output on huge corpora (BACK-539)** — `check <dir>` (both the `check` subcommand and `<dir> --check`) printed full per-file detail for every file with issues, unbounded — 17MB/178K+ lines on a large Kubernetes-scale corpus. New `--limit N` (default 50, `--limit 0` disables) stops printing full detail past the cap and prints a `"… +N more files with M issues hidden"` footer naming `--select`/`--limit` as narrowing options; `total_issues`/`files_with_issues` still count every file. `--format json` is untouched — stays complete by design, since it's meant for programmatic consumption.
- **`check --profile-rules` — per-rule wall-time cost breakdown (BACK-540)** — filed after a prior investigation (BACK-536) burned hours on manual cProfile work (cumulative-vs-self misreads, cache-contaminated A/B comparisons) to find that a single rule dominated `check`'s cost. `RuleRegistry.check_file` now optionally times each rule's own `.check()` call and accumulates by rule code in a single real (serial) pass — no cross-run cache contamination possible, since there's only one run. Prints a `RULE  TIME  %  WHAT` table sorted by cost. Verified against the original BACK-536 case: correctly surfaces I002 as the dominant rule in one ~99s run instead of a multi-hour investigation.

### Fixed
- **0.107.0 crashed on every Windows invocation, including `--version` (BACK-541)** — an unconditional top-level `import resource` (POSIX-only, added by 0.107.0's `--perf` flag) made every Windows invocation fail with `ModuleNotFoundError` before argument parsing even ran. Import guarded (`resource = None` on `ImportError`), with `_log_perf` explicitly skipping RSS collection when unavailable. Regression test now runs the exact repro in a subprocess on Linux CI too, closing the gap that let an unguarded POSIX import ship.
- **I002 root-mis-detection warning printed once per worker instead of once total (BACK-531)** — `overview`/`stats://`'s quality-stats pass spins up to 8 `ProcessPoolExecutor` workers with no I002 import-graph cache preload, so each cold worker independently hit the 20,000-file root-detection ceiling and re-logged the same warning. Fixed by reusing `check`'s existing preload pattern: build the graph once in the main process, seed it into every worker via the pool initializer.
- **I002's whole-project import-graph build parallelized — 2.3x on large trees (BACK-536)** — `check`'s dominant cost on large trees (~97% on one measured corpus) was I002's serial per-file parse pass building the import graph. The parse loop now fans out across processes, verified byte-identical (sha256 of the resolved edge set + cycles) against the serial result at 2,792 and 6,030 files. Stays serial under 200 files; falls back to serial on pool failure.
- **`reveal review <git-range>` analyzed the whole auto-walked tree instead of just the diff (BACK-538)** — a 12-file PR reported 5,399 violations across 480 files (61s), including code the PR never touched, and could hang on large/nested trees. `_run_check`/`_run_hotspots`/`_run_complexity` are now scoped to `git diff --name-only`'s changed files; the same 12-file PR now reports 183 violations across the 10 changed files.
- **`surface` crashed on any bare-name decorator (e.g. `@property`) that string-matched a CLI/HTTP heuristic (BACK-533)** — `_extract_kwarg`/`_extract_first_arg` assumed every decorator was an `ast.Call` and indexed into it unconditionally, raising `AttributeError` on a bare `ast.Name`. Guarded both extractors.
- **`pack` misprioritized data/test files into the "Key Modules" tier (BACK-526)**, **arrow-function class properties (`private foo = () => {}`) weren't resolved by by-name element extraction (BACK-527)**, and **L004 raised `IndexError` on a docs directory containing only subdirectories (BACK-528)** — all three found and fixed during the 19-corpus due-diligence sweep.

## [0.107.0] - 2026-07-09 (sessions tazoxo-0709, topaz-ray-0709, bupowi-0709, apricot-tapestry-0709, crimson-zero-0709, cerulean-radiance-0709, epic-giant-0709, xadecita-0709, tempestuous-condensation-0709, maritime-shower-0709, mysterious-expedition-0709)

### Added
- **Import-graph coverage for Scala, Dart, GDScript, Lua, and Zig (BACK-514)** — these five languages were entirely absent from `analyzers/imports/`, so `architecture`, `overview`'s architecture section, `imports://`, and `pack` silently built a confidently-wrong graph out of whatever vendored/incidental files happened to be import-graph-supported (e.g. a Scala repo's graph came from its vendored JS, not the Scala itself), with no warning. Real-corpus verified against Kong (Lua), GitBucket (Scala), AppFlowy (Dart), Ghostty (Zig), and godot-demo-projects (GDScript).
- **Coverage-warning disclosure when a project's dominant language has no import-graph support (BACK-518, both parts)** — `surface`/`contracts` (part 1) and `architecture`/`overview` (part 2) now read the already-computed `unsupported_extensions` metadata and surface a coverage-warning line (text + JSON) instead of silently presenting a stray supported-language minority as the whole project, or rendering a blank Architecture section for an all-unsupported-language repo. `imports://` already covered this; `pack` was assessed and correctly left alone (ranking-only, makes no coverage claim).
- **`/digest` and `/exchanges` composed views added to `claude://` (BACK-513)** — plus a `/user` hint pointing at `/prompts`, a `turn` field on `get_message()`, and a stale-`claude_message`-schema fix.
- **`--perf` flag for CLI timing/RSS logging** — pre-argparse flag (works even before normal parsing), logs `elapsed_s`/`peak_rss_kb`/exit code per invocation as JSON lines to `~/.reveal/perf.jsonl` (path overridable via `REVEAL_PERF_LOG_PATH`), replacing manual `time`-wrapping for dogfood/profiling passes.

### Fixed
- **Class-field arrow-function methods (`private foo = () => {}`) invisible file-wide to structure extraction (BACK-519)** — `get_structure()`, `calls://`, `check`, `hotspots`, and element-nav all missed every class-field arrow-function method; originally filed as a localized ~900-line gap, investigation found it was file-wide. Fix: `TreeSitterAnalyzer._extract_class_field_functions()` in `reveal/treesitter.py`.
- **`depends://` "hung" on some files — actually an unbounded ancestor-repo scan, not an infinite loop (BACK-515, BACK-524, BACK-525)** — a target file with no nearby project-root marker climbed ancestors with no bound, scanning arbitrarily large unrelated trees (a Lua file's "hang" was a 30s scan of the wrong root; fixed to 0.5s). Landed in three passes: BACK-515 widened the project-root marker table (`build.sbt`, `pubspec.yaml`, `build.zig`, `project.godot`, `*.rockspec`, etc.); BACK-524 added a `_SCAN_FILE_CAP=5000` warn-and-continue safety net for the remaining marker-miss case; BACK-525 replaced the flat nearest-marker climb with tiered, ceiling-bounded scan-root resolution (package/build markers take priority over a nearer decoy `.git`; an inferred-project fallback with disclosure when no marker is found before the ceiling, rather than silently pulling in an unrelated ancestor) — the deterministic forward fix, with BACK-524's cap demoted to a last-resort layer behind it.
- **`overview`'s "Recent changes" silently showed the wrong (enclosing) repo's git history for directories with no `.git` of their own (BACK-516)** — new `_resolve_git_root()` compares the discovered repo root against the target path and discloses the mismatch (text warning + `git_foreign_root` JSON field) instead of rendering the enclosing repo's history as if it belonged to the target.
- **INI/TOML analyzer bugs (BACK-520, BACK-521, BACK-523)** — `configparser.ConfigParser(strict=True)` raised on any repeated key (e.g. systemd `Environment=` lines), silently collapsing all sections into one fake bucket (BACK-520, fixed via `strict=False`, with the known last-value-wins tradeoff accepted as strictly better than total data loss); the `sections` category rendered a literal `:?` instead of a real line number for INI/TOML because the renderer only read `item['line']`, not `item['line_start']` (BACK-521); `.service`/`.timer` files (identical INI syntax to already-supported `.conf`/`.cfg`/`.ini`/`.properties`) had no extension mapping to `IniAnalyzer` at all — the single largest "no analyzer for extension" failure cluster in the external dogfood corpus, 23 of 55 (BACK-523).

## [0.106.0] - 2026-07-08 (sessions resoyere-0707, mega-ninja-0707, hidden-helm-0707, sacred-dragon-0707, zuruhase-0707, olive-chroma-0708, warded-hammer-0708)

### Added
- **Churn folded into hotspot scoring (BACK-483)** — `reveal hotspots`/`stats://?hotspots=true` were complexity/quality-only, so a complex file under constant churn (where regressions are actually born) ranked the same as an equally complex file nobody touches. New `git/files.py:get_churn_counts()` tallies commit touches per file with a single repo-wide walk diffing each commit against its first parent (O(total historical file-touches), not O(files × commits) — the perf trap BACK-489/491 already paid down for `architecture`). `identify_hotspots()` gains a transparent additive churn term (`commit_count > 20` → `+= (commit_count-20)×0.2`, same shape as the existing quality/complexity/nesting terms) plus raw `commit_count` in `details`. New `churn`/`since`/`no_merges` query params; fails open (`None`/omitted) for non-git directories or missing `pygit2`, so complexity-only behavior is unchanged when git isn't available. Cross-checked against `git log --oneline -- <file>` on this repo's own `git/` directory (exact match); perf-verified on samples/java/elasticsearch (+30ms constant, not a multiplier).
- **V028: help_data yaml query-param guard (BACK-502/503)** — new `reveal://` self-check rule flagging any `adapters/help_data/*.yaml` that declares a top-level `query_params`/`query_parameters` block. Adapter query params have exactly two documented homes — the live `get_schema()` (source of truth) and the V027-checked markdown guide — and the yaml block was a third, unread copy that drifted from the schema unnoticed. The block was removed from all five files that carried it (plus the orphaned `xlsx.yaml` deleted); V028 keeps it from creeping back. No behavior change to served help: `help://schemas`, `help://<adapter>`, and `help://adapters` continue to source params from `get_schema()` and the markdown guide.
- **Git activity timelines: bucketed commit/author counts over time (BACK-484)** — `?type=history` returned only a flat commit list, so answering "is activity on this file/subsystem trending up or down" required either paging through the full list client-side or N separate date-filtered queries. Added `bucket=week|month` as a modifier on `?type=history`: works on a file, directory, or the whole repo (reusing the existing subtree-oid touch-check for directory scoping), composes with all existing filters (`author`, `email`, `message~=`, `since`, `no_merges`), and returns a new `git_timeline` output type — `buckets: [{period, commit_count, author_count}]` sorted chronologically, plus repo/file-wide `commit_count`/`distinct_author_count` totals. Rendering (bars, charts, trend lines) stays consumer-side; Reveal only produces the aggregated counts. Default scan limit raised to 20,000 commits for bucket mode (vs. 50 for the flat list) since a meaningful timeline needs the full matching range. 10 new tests (file/dir/repo scoping, week vs. month, filter composition, invalid-bucket-value error, limit capping); 173 git-adapter + 45 contract + 77 help-rendering tests green, 0 regressions.
- **V027: adapter guide / schema query-param coherence check (BACK-501)** — new `reveal://` self-check rule validates every URI adapter's live `get_schema()` query params against its `*_ADAPTER_GUIDE.md` prose, in both directions (undocumented live params, and stale params no longer in the schema). Reverse-direction detection uses real tree-sitter markdown table parsing (reads each table's header row to find the actual "Parameter" column) rather than backtick regex, which was shown to conflate a table's Parameter column with its Operator/Values/Example columns. Found and fixed 13 real bugs while building it: 10 undocumented-but-live query params added to `ast://`/`claude://`/`xlsx://` guides, 2 `get_schema()`-vs-`get_help()` internal-inconsistency bugs (`ast://`'s `show`, `git://`'s `context` — both live and described elsewhere but missing from the machine-readable schema), and 1 stale dead doc claim removed (`stats://`'s `?type=python` silently no-ops, was documented as working).

### Changed
- **Kotlin, Swift, Ruby, and PHP promoted to tier-1 verified conformance (BACK-477)** — all four now carry real fixtures + hand-written `expected.yaml` ground truth for every nav flag in `tests/test_conformance_matrix.py` (previously smoke-tier: non-crash/non-empty assertions only, no ground truth). Every catalogued nav-layer gap (`--sideeffects`/`--catchmap`/`--statewrites`/`--loopmap`/`--fanout` + `Class.method`) is closed and regression-pinned. `capabilities.py` now reports `conformance_level=tier1-verified` / `varflow=verified` for all four, growing the tier-1 set from 9 to 13 languages. Because per-rule verified-language coverage (`reveal --rules`/`--explain`, BACK-466) is *derived* live from the tier-1 set, every universal `--check` rule now honestly claims verification on 13 language families instead of 9. Remaining open per-language nav gaps are documented as `known_limitations` (Kotlin/Swift `--keys` subscript, BACK-458).

### Fixed
- **Closed-param adapters silently ignored unrecognized query params (BACK-507)** — a typo'd or unsupported param (`stats://?complexity=true`, where the real params are `min_complexity`/`max_complexity`) returned the base result with no signal, so an agent got a valid-looking-but-wrong-shaped response and no indication it asked for something unsupported. Adapters that read a *closed* param set now emit a stderr warning naming the unknown param and the valid ones, while still returning the result (a warning contract, not an error — existing queries that passed stray params keep working). Added `warn_unknown_query_params()` + a `ResourceAdapter._warn_unknown_query_params()` helper that derives the recognized set from each adapter's own `get_schema()['query_params']` (so it stays in sync automatically) and wired it into the fixed-param adapters (`ssl`, `calls`, `claude`, `codex`, `cpanel`, `letsencrypt`, `patches`, `depends`, `imports`, `xlsx`, `autossl`) plus `stats://` (which also parses the same string as filters and result-control, so filter expressions like `complexity>10` and `sort`/`limit`/`offset` are excluded). Filter-based adapters (`ast://`, `markdown://`, `json://`) and `git://` are intentionally *not* checked — they accept arbitrary field names, so a closed-set check would false-flag valid queries. Building this surfaced and fixed five pre-existing schema gaps — `calls://`'s `root`/`modules`/`external`/`test-framework` and `claude://`'s `patches` were live params missing from their machine-readable schemas (and now their guides too).
- **`reveal file.md --section NAME` dumped the whole file instead of the named section (BACK-508)** — every `--section` request on a markdown file silently degraded to a full-file dump banner-ed `# N sections matched "" — showing all`, with no error, making the flag unusable for the targeted extraction its own CLI help advertises. Root cause was a Liskov violation compounded by a caller workaround: `HTMLAnalyzer.extract_element(element_type, name="")` overloads its *first* positional to mean a CSS selector, and the display layer's `_try_grep_extraction` accommodated that by probing `extract_element(element, '')` (target in the type slot, empty name) before its normal `extract_element('section', name)` loop — but `MarkdownAnalyzer.extract_element` reads the second arg as the heading pattern, and an empty pattern substring-matches *every* heading (`'' in title` is always True), so the probe returned a truthy match-all result that shadowed the correct loop. Fixed by giving selector-based analyzers an honest `extract_by_selector()` method (HTML's `extract_element` is now a thin backwards-compatible shim), dispatching on that capability instead of the swapped-argument probe, and hardening `MarkdownAnalyzer.extract_element` to treat an empty/whitespace/pipe-only pattern as "no match" rather than "match all". CLI-only: the public `element()` API always used the correct `(element_type, name)` contract and was unaffected. Added end-to-end CLI regression coverage (`tests/test_section_cli_regression.py`), including a CLI↔API agreement test to catch any future divergence between the two paths.
- **`diff://REF/path` git resolution shelled out to the `git` CLI instead of `pygit2` (BACK-505)** — `adapters/diff/git.py` spawned a `git` subprocess per file (a directory listing spawned one `git show` per entry), which was simultaneously a perf cost, an undeclared runtime dependency on the `git` binary (`pygit2` was already a declared `[git]` extra and unused here), and an uncaught crash if `git` was missing from `$PATH`. Rewrote `resolve_git_ref`/`resolve_git_file`/`_fetch_and_analyze_git_file`/`_ls_tree_files` to resolve refs/blobs/trees via pygit2 in-process, matching the pattern `resolve_git_adapter()` already used; `subprocess` import removed from the file entirely. Same public signatures/return shapes, no caller changes needed.

### Docs
- **`--grep` surfaced in `help://quick`'s decision tree and `help://anti-patterns` (BACK-492)** — cross-file text/identifier search (`reveal <dir> --grep 'pattern'`, grouped by enclosing function/section) was previously mentioned only incidentally inside a `markdown://` example, so routing/discovery surfaces never pointed to it and agents (and the `reveal-router` pattern, which reads `help://quick`) defaulted to shell `grep -rn`. Added a dedicated decision-tree row and a "Mistake 5" anti-pattern entry (with `ast://?name=X` called out for definition-by-name lookups).

## [0.105.0] - 2026-07-07 (sessions extragalactic-journey-0706, gexode-0707, hologram-arsenal-0707)

### Added
- **`reveal architecture` now produces a real fan-in/fan-out graph for Java, PHP, Ruby, Swift, and Kotlin (BACK-487/488)** — previously only Python/JS/TS/Go/Rust (plus C/C++ `#include`) resolved import→file edges, so `architecture` returned a bare directory listing (no entry points, no core abstractions) for the rest of the language matrix. `analyzers/imports/generic.py`'s resolver was generalized beyond the C/C++ include case to two new shapes, each resolving **only to a file that exists in the tree** and skipping (never fabricating) otherwise: dotted type names (Java `import com.pkg.Type`, PHP `use App\Models\User`, Kotlin `import com.pkg.Bar`, Swift `import Foo`) via a longest-unique path-suffix match that tolerates the PSR-4 vendor-root prefix, and path literals (Ruby `require_relative './x'`, PHP `require 'lib/y.php'`). Swift/Kotlin gained import extraction from scratch. C# stays listing-only by design — `using` names a namespace (a directory of files), not a single file. Real-corpus verified: samples/kotlin 0→182 entry points; php/ruby/swift/java all now produce full architecture briefs within budget.
- **Elixir structure extraction (BACK-480)** — Elixir has no dedicated function/class grammar nodes (every `def`/`defmodule` is a macro *call*), so `reveal file.ex` extracted zero functions/modules — byte/line count only — despite claiming support. `ElixirAnalyzer` now matches on the leading macro keyword and reads the defined name from the call's `arguments`, handling `def`/`defp`/`defmacro`/`defguard`/`defdelegate`, `defmodule`/`defprotocol`, zero-arg defs, `when` guards, single-line `, do:` clauses, and nested modules. Element extraction (`reveal file.ex <name>`) works too. Stays `[untested]` tier (nav-flag fixtures still absent).

### Fixed
- **`reveal file.html "#id"` / ".class" / "nav ul li" / "title" all errored "Element not found" (BACK-481)** — HTML isn't a tree-sitter analyzer, so element lookup fell to a grep fallback that called `extract_element('function', '#id')`, which HTMLAnalyzer combined into the descendant selector `"function #id"` and matched nothing — breaking *all* positional HTML extraction, not just selectors. The dispatch now tries the raw-target form first; `HTMLAnalyzer.extract_element` returns the standard `line_start`/`line_end`/`source` display contract; and `_get_line_number` scans the opening tag plus a distinctive attribute value, fixing a line-0 bug for elements whose source attribute order differs from bs4's alphabetized serialization.
- **`reveal architecture` hung (>5 min) on large repos with a big dependency cycle (BACK-496)** — `ImportGraph.find_cycle_path`'s recursive DFS copied its `visited` set per branch with no global dead-end marking, enumerating every simple path in a strongly-connected component (exponential). Latent until BACK-487 gave a 30k-file Java repo its first large dense SCC (one 5,244-file cycle group); rewritten as BFS (O(V+E), returns the shortest representative cycle) — Elasticsearch sample >5 min → 45.9s.
- **`depends://` under-reported cross-package-directory dependents for Java/Kotlin/C#/PHP/Swift (BACK-498)** — file discovery diverged from `ImportsAdapter`'s `os.walk`+basename-index approach, and `find_project_root`'s marker list had no Gradle/Maven/dotnet/SPM/Composer entries, so a target file with no nearby `.git` fell back to scanning just its own directory and missed dependents in sibling package/module dirs. `depends.py` now converges onto the same walk+index path as `imports://` and widens its own root selection with ecosystem markers (`settings.gradle(.kts)`, `pom.xml`, `*.sln`, `Package.swift`, `composer.json`) plus a `src`-ancestor fallback before the bare parent dir. Verified against the real Kotlin (tivi) corpus: fan-in 0 → 65, matching `imports://?rank=fan-in` exactly.
- **Kotlin bare `throw` and Swift `throw_keyword` invisible to `--exits`/`--returns` (BACK-497)** — both languages wrap `throw` in a `jump_expression`/`control_transfer_statement` whose only distinguishing child is the bare keyword node; `THROW_NODES` held only the Java/Scala `throw_statement`/`throw_expression` shapes, so every Kotlin/Swift throw was silently missing from exit analysis. Also fixed: `--exits`/`--flowto` rendered these two bare-keyword throw kinds as just the word `"throw"` instead of the full expression — `collect_exits`/`collect_gate_chains` now render the parent node's text for them, matching every other `THROW_NODES` entry.
- **Ruby `if`/`unless` statement-modifiers and block `unless` invisible to gate analysis (BACK-500)** — `raise x if cond` / `return 0 unless x` and block `unless` were absent from `IF_NODES`/`GATE_NODES`, so `--returns`/`--exits` reported a guarded exit as `[unconditional]` (a correctness bug) and `--ifmap` showed no branch at all. Added, with `_get_condition` prefixing `unless ` so the inverted sense reads honestly, and complexity counting modifiers as a decision but not a nesting level (a guard clause must not inflate a flat function's depth), while block `unless` does nest.
- **Ruby `case`/`when`, `raise`, and compound instance-variable writes invisible to nav analysis (BACK-499)** — Ruby's `case`/`when` are bare-keyword nodes absent from `SWITCH_NODES`/`CASE_NODES` (so `--ifmap` saw only a trailing `else`); `raise`/`fail` are plain calls with no dedicated keyword node (so `--exits` missed them, now added to `_EXIT_CALL_NAMES`); and `@sum += x` parses to `operator_assignment`, absent from `nav_statewrites`'s assignment-node set (so `--statewrites` missed compound ivar writes).
- **Swift `NSLog`/`os_log` not classified as `log` effects (quick win, flagged during BACK-497/498 dogfooding)** — added to the Swift `nav_effects.py` taxonomy bucket; bare `print` stays deliberately unclassified, matching tier1 Java/C#/Python's treatment of plain stdout writes.

### Docs
- **git directory-scoping surfaced in the git adapter guide (BACK-482)** — `git://dir?type=history`/`?type=diff`/`?type=ownership` all work on directory paths (subtree-oid resolution); the File History / File Diff sections now lead with a directory example and scope line rather than implying file-only support.

## [0.104.0] - 2026-07-05 (sessions obsidian-paint-0702, yewicama-0703, pulse-lens-0703, mamukuko-0703, mysterious-probe-0703, fated-sea-0703, intergalactic-nebula-0703, fohapa-0705, passing-sunshine-0705, hidden-galaxy-0705, drizzling-vapor-0705, prairie-dusk-0705, explosive-overlord-0705, infinite-expedition-0705, jade-glow-0705, boundless-sun-0705, kinetic-nexus-0705, ruhuje-0705, zakobeso-0705, juggernaut-zephyr-0705, jafuxumo-0705)

### Fixed
- **`--loopmap`/`--fanout` silently blind to Ruby's `.each do` block-iteration idiom (BACK-477)** — Ruby's per-element iteration (`items.each do |x| ... end`, `list.map { |x| ... }`, `3.times do ... end`, `loop do`) has no dedicated loop AST node at all: it parses to a generic `call` node with a `do_block`/`block` child, structurally identical to block-taking calls that are *not* loops (`File.open(p) do |f|`, `mutex.synchronize do`, `transaction do`). `--loopmap` and `--fanout` (which route through `element_outline`'s node-kind loop taxonomy) therefore found nothing on any Ruby iteration, so N+1/per-item-side-effect review — the whole point of `--fanout` — was a silent no-op for Ruby. Fixed with a semantic recognizer (`nav_outline._block_loop_keyword`) rather than a node-kind add: a `call` with a block child whose called method is a known iterator (`RUBY_ITERATOR_METHODS` — `each`/`map`/`select`/`times`/… plus ActiveRecord batching, and `loop` labeled LOOP) is treated as a loop. The block-child requirement keeps it false-positive-free (no other grammar's `call` exposes a `do_block`/`block` child; the no-block callsites of the same names like `Model.find(id)` carry no block so never match). Brace blocks (`{ }`), integer iteration, `Kernel#loop`, and nested iterators (correct depth) all handled. 5 regression tests, fail pre-fix (confirmed via `git stash`); full suite green (10240 passed). **This closes the last open item of BACK-477's gap map.**
- **`--statewrites` blind to Ruby instance-variable field writes (`@total = ...`) (BACK-477)** — Ruby's `@ivar` is a single sigil-prefixed `instance_variable` token, not an "obj.attr" member-access shape like Python's `self.total`, so it was invisible to `_target_kind`'s `_MEMBER_ACCESS_NODES`/text-prefix classification — the field write silently vanished from `--statewrites` while an adjacent `cache.set(...)` call on the same line range was still caught. Verified via direct tree-sitter inspection that Ruby's `assignment` node already exposes `left`/`right` fields directly (unlike Kotlin/Swift's positional-only shape fixed in BACK-478), so `resolve_assignment_sides` was never the issue — only the target-kind classification was. Kotlin, Swift, and PHP's equivalent field-write/call-effect pairing on a hand-built `Batch` fixture were checked and confirmed already correct; this was Ruby-specific. 1 regression test, fails pre-fix (confirmed via `git stash`); full suite green (10235 passed).
- **Ruby `Class.method` extraction (`Batch.run`) always failed, unlike every other class-based language (BACK-451/477)** — `PARENT_NODE_TYPES` (the hierarchical `Class.method` lookup's parent-node set) was missing Ruby's `class` node kind entirely, so the parent lookup failed before the child method was even considered; `CHILD_NODE_TYPES` was also missing both of Ruby's method node kinds — `method` (instance methods, `def foo`) and `singleton_method` (class methods, `def self.foo`, the shape `Batch.run` uses). Verified via direct tree-sitter inspection that Ruby classes parse to kind `class` (already used correctly elsewhere in `CLASS_NODE_TYPES`, but never added to the separate hierarchical-extraction taxonomy) and that instance vs. class methods are two distinct node kinds, not one. 2 regression tests, both fail pre-fix (confirmed via `git stash`); full suite green (10234 passed).
- **Kotlin/Swift/Ruby `--catchmap` was completely empty despite real try/catch; Kotlin/Swift `--sideeffects` missed the dominant file-write idiom (BACK-477)** — `TRY_NODES`/`CATCH_NODES`/`FINALLY_NODES` lacked Kotlin's `catch_block`/`finally_block`, Swift's `catch_block`, and Ruby's `begin`/`rescue`/`ensure`; `nav_effects.py` had zero Kotlin/Swift entries in its side-effect taxonomy at all, so `File(...).writeText(...)` and `"...".write(toFile:...)` classified as nothing. Verified against real tree-sitter output before adding anything: Kotlin's outer try/catch/finally node (`try_expression`) was evaluated and deliberately **not** added to `TRY_NODES` — Rust's `?` operator parses to the exact same kind string for an unrelated construct, and adding it broke Rust's documented no-try/catch conformance-matrix contract (caught by the existing test suite before shipping). Kotlin's `catch_block`/`finally_block` alone still make its catchmap non-empty; Swift shows `CATCH` but not an outer `TRY` (its `do_statement` stays labeled `DO`, outside `--catchmap`'s keyword filter) — a documented partial fix, not a full one. Swift's `write` pattern is scoped to the `swift` language bucket only (a bare `write` callee is too generic to mean file I/O unscoped). 12 new/updated regression tests, fail pre-fix; full suite green (10232 passed).
- **Kotlin/Swift/Lua fluent method chains folded into one bogus callee in `--calls` (BACK-478)** — `nav_calls.py` kept its own independent copy of the member-access node-kind set (a third copy alongside `nav_varflow.py`/`nav_statewrites.py`, drifted from both), missing Java's `field_access`, Kotlin/Swift's `navigation_expression`, and Lua's `dot_index_expression`/`method_index_expression`. Its BACK-415 chain-collapse logic (`a().b().c()` → outer callee `.c`, not the whole chain) silently never fired for these languages, so `builder.setName(x).setValue(y).build()` rendered the outer call's callee as the entire chain's source text. Migrating onto a new shared `node_taxonomy.MEMBER_ACCESS_NODES` family (now the single source for all three nav modules) surfaced a second, adjacent bug: Kotlin/Swift wrap a member name in a `navigation_suffix` node whose text already includes the leading dot, so `_trailing_property_name` doubled it (`.build` → `..build`) until given an unwrap branch.
- **`--statewrites` blind to Kotlin/Swift field reassignment (BACK-478)** — `nav_statewrites.py` read `node.child_by_field_name('left')` directly, blind to Kotlin/Swift's fieldless `assignment` node (the same shape BACK-476 fixed for `--varflow`/`--keys`); migrated to the shared `resolve_assignment_sides`. That alone wasn't sufficient: Kotlin/Swift also wrap every assignment target — bare (`total = ...`) and member (`this.total = ...`/`self.total = ...`) alike — in a `directly_assignable_expression` node, indistinguishable without an unwrap that checks for a real `navigation_suffix`/`navigation_expression` descendant.
- **Go structs entirely invisible to `--structs`/`--outline`/`--scope` (BACK-478)** — `treesitter.py`'s struct extraction had a `struct_declaration` entry labeled "Go", but that's actually C#'s real struct node kind (verified via direct tree-sitter inspection); Go has no node of that kind. Go's real struct kind, `struct_type`, was absent from every taxonomy. Fixed with a dedicated `_get_node_name` branch, since `struct_type` carries no name of its own — it lives on a parent `type_spec`'s sibling `type_identifier`, not a descendant.
- **Rust structs double-counted under both `classes` and `structs` (BACK-478)** — `struct_item` was listed in both `CLASS_NODE_TYPES` and `STRUCT_NODE_TYPES`, so every Rust struct appeared twice in `get_structure()`/`--outline`. Removed from the class list; it's a struct, and `STRUCT_NODE_TYPES` already extracted it correctly.
- **Kotlin & Swift `--varflow` mis-classified a reassignment target as READ instead of WRITE (BACK-476)** — both grammars parse a plain reassignment (`x = expr`) as an `assignment` node with positional children (`directly_assignable_expression`, `=`, `<expr>`) and no `left`/`right` fields, unlike Python/JS/TS/C# whose assignment nodes expose those fields. `resolve_assignment_sides` returned `(None, None)`, so both the target and the RHS fell through to generic recursion and were labeled READ — the exact BACK-411 write-vs-read bug class the conformance matrix exists to catch. The declaration form (`var x = ...`) already worked via `_DECL_SHAPES`; only the bare reassignment was blind. One shared positional fallback (first named child = target/WRITE, last = value/READ) fixes both languages. Found while building conformance fixtures for the multi-language broadening effort.
- **`get_structure()['imports']` silently dropped every import for PHP and Kotlin (BACK-475)** — `treesitter.py`'s `IMPORT_NODE_TYPES` lacked PHP's `namespace_use_declaration` and Kotlin's `import_header`, so files full of `use`/`import` statements reported zero imports. Also fixed Dart, whose imports parse under a wrapper node kind (`import_or_export`) shared with `export` statements — a plain node-kind addition would have mislabeled exports as imports, so extraction now checks for a `library_import` child instead. Ruby and Zig audited and confirmed correctly out of scope: `require`/`@import` are call expressions with no dedicated import AST node. Closes the import half of BACK-431 Issue A's remaining scope, following BACK-474's class/struct/impl fix the same session prior.
- **`--scope` silently dropped the enclosing class/struct/impl for C++, PHP, TypeScript, and Rust (BACK-474)** — `node_taxonomy.CLASS_NODES` only recognized Python/Java/C#/JS/Ruby's plain `class` shapes; C++ `class_specifier`/`struct_specifier`, PHP `anonymous_class`, and TS `abstract_class_declaration` were already tracked in `treesitter.py`'s separate element-extraction taxonomy but never made it into the set `--scope`'s ancestor chain actually reads, and Rust's `impl_item` (where methods actually live, not `struct_item`) had no family at all. Confirmed live pre-fix: `reveal file.cpp :N --scope` on a line inside a class method showed only `DEF`, never the enclosing `CLASS` — Python's equivalent correctly showed both. Added the three missing kinds to `CLASS_NODES` plus two new families (`STRUCT_NODES`, `IMPL_NODES`) with matching `KEYWORD_LABEL` entries. Continuation of BACK-462/463's exact divergence class, this time on the class/struct/impl side of BACK-431 Issue A's documented remaining scope rather than the function side.
- **`--discover` advertised the `help://` adapter as "Schema not available" (BACK-473)** — `HelpAdapter.get_schema()` returns `None` by design (help is a meta-adapter with no machine-readable query schema), so `--discover`'s exception fallback emitted a degraded stub with no `uri_syntax`. An agent doing cold-start discovery saw reveal's own help system — the surface it's pointed to first — advertised as broken. `--discover` now falls back to `get_help()` for a schema-less adapter's description/URI-syntax/examples/notes, so `help://` reads honestly ("Explore reveal help system — discover adapters, read guides", `help://[topic]`, real example URIs). All 24 public `--discover` entries now share one uniform shape.

### Added
- **Per-rule verified-language coverage in `--rules` and `--explain` (BACK-466 part 1)** — each `--check` rule now shows which languages/formats it has been *correctness*-verified against (BACK-432 matrix), so a user or agent sees where a rule is trustworthy vs best-effort before relying on it. A `Verified:` line in `reveal --rules` and a `Verified on:` line in `reveal --explain <code>`; also carried in the rule metadata dict programmatic consumers read. The list is **derived** from each rule's `file_patterns` plus the tier-1 conformance set (read live from `capabilities.py`) — no hand-maintained per-rule table to drift. Universal rules honestly claim only the 9 tier-1-verified language families they were fixture-verified on (not all ~85 they run on); format rules (nginx/markdown/Dockerfile) claim their format. Rules may override via an optional `verified_languages` class attribute.
- **`--discover` entry-shape contract guard (BACK-453)** — the `--discover` registry dump agents consume is a distinct, coarser contract from raw `get_schema()`/`help://schemas` (it self-names via `scheme`, not `adapter`, and is normalized to a fixed key set). Only the raw-schema layer was guarded before. A new test asserts every `--discover` entry has the uniform 11-key discovery shape, self-names via `scheme`, carries an honest (non-stub) description, and emits bare `scheme://` example URIs — so a future adapter that drops a field or degrades its entry fails CI instead of silently breaking agent discovery.
- **DD-critical-surface regression guard (BACK-442)** — `tests/test_dd_surface_contract.py` asserts the ~10 Reveal commands a due-diligence playbook composes (`overview`/`architecture`/`surface`/`ast://`/`imports://`/`calls://`/`check`/`git://?type=ownership`/`stats://`/`pack`) all still exit 0 and emit valid, shaped JSON *as a set* on one fixture repo. Each was covered only in isolation before; a renamed schema field or dropped category would have broken the cross-repo playbook with no CI signal. Guards exit code + minimal shape (the fields the capability map reads, plus contract `type` strings), not exact values, so estimators stay free to evolve. 21 tests over the existing `pack` fixture repo.

### Fixed
- **MCP tool docstring hardcoded a stale adapter count (BACK-472)** — `reveal_query`'s docstring in `reveal/mcp_server.py` said "any of 23 adapters" while live `--discover` reports 24; the same doc-drift class as BACK-471, but in metadata an agent reads via MCP tool schemas, not human-facing prose. Reworded to drop the hardcoded number entirely ("any of reveal's adapters") rather than updating it to 24, since any fixed digit drifts again the next time an adapter is added or removed. Added a regression test asserting the `any of \d+ adapters` pattern never reappears in `mcp_server.py`; confirmed to fail pre-fix via `git stash`.
- **`autossl`/`cpanel`/`letsencrypt` schema `example_queries` advertised full CLI invocations, not URIs (BACK-471)** — their `help://schemas/<adapter>` `example_queries[].uri` fields contained strings like `'reveal cpanel://johndoe/ssl --dns-verified'` (a full CLI command) or a shell/jq pipeline, instead of a bare `<scheme>://...` URI like every other public adapter. An agent building a query from these examples — the exact contract `test_agent_workflow.py` protects — would get a malformed URI. Fixed by stripping the `reveal `/CLI-flag/pipeline parts from `uri`, moving that detail into `description`/`notes`. Also extended `test_agent_workflow.py`'s schema-validity and example-query well-formedness checks from 7 hardcoded `CORE_ADAPTERS` to all 24 public adapters (read live from the registry); 17 of 24 adapters had zero coverage for this contract before, and the new full sweep is what caught this bug (confirmed to fail pre-fix via `git stash`).
- **Stale "84 languages" claims across public docs, and a wrong `--discover` adapter-count claim (BACK-471)** — README, ARCHITECTURE, WHY_REVEAL, QUICK_START, and two adapter guides said "84 languages" while `reveal --languages` reports 85; ARCHITECTURE.md also claimed bare `--discover` returns 25 adapters when it returns 24 (25 needs `--all`, which includes reveal's internal self-check adapter). `V012` (the self-check rule built to catch exactly this) didn't flag it because it only flags overclaims by design — an underclaim like "84" when the true count is 85 passes silently, so this drift needed manual audit rather than `--check` to surface.
- **`--files --max-entries 0` (and any `--max-entries N`) was silently ignored (BACK-470)** — `show_file_list()` had a hardcoded `_MAX_FILE_LIST = 500` cap, and `cli/routing/file.py` never forwarded `args.max_entries` to it at all. Added a `max_entries` param (0 or negative = unlimited, matching `show_directory_tree`'s semantics) plus a truncation note (`... showing first N of M entries`) when the cap is hit; routing now passes `args.max_entries` through.
- **I003 (architectural layer violations) silently never fired outside Python despite claiming universal scope (BACK-432 tranche 4)** — `check()` unconditionally calls `extract_python_imports()`, which only recognizes Python's tree-sitter import node kinds, so any non-Python file with a `.reveal.yaml` layer config silently produced zero detections no matter how it violated the config. Not a false-positive risk, but a dead capability claim and wasted work on every non-Python file. Fixed by declaring `file_patterns=['.py']` so the rule engine stops routing other languages to it.
- **S701 (Docker `:latest` tag) missed the common `Dockerfile.dev`/`.prod`/`.test` variant-naming convention, and reveal's core file-analyzer registry couldn't resolve those filenames to any analyzer at all (BACK-432 tranche 6)** — S701's `file_patterns` only covered the bare `Dockerfile` name plus a `.dockerfile` suffix, missing the widely-used multi-environment convention. Fixing that alone wasn't enough: `reveal.registry`'s filename lookup only ever matched the exact string `dockerfile`, so `get_analyzer()` returned `None` for every variant — and `collect_files_to_check()` (the gate every directory-recursive `reveal check` runs through, upstream of any rule's routing) silently never saw these files at all. Fixed both: `S701.file_patterns` gained `Dockerfile.*` (via the `matches_target()` glob fix below), and the registry gained a `filename.startswith('dockerfile.')` fallback. Live-verified end-to-end against a real `Dockerfile.prod` with a `:latest` tag, both as a single-file check and a directory scan.
- **`BaseRule.matches_target()` had no glob support at all, silently killing every rule that declared a wildcard `file_patterns` entry — M105 and V009 (BACK-432 tranche 5)** — the routing logic only ever matched a bare suffix (`'.py'`) or an exact full filename (`'Dockerfile'`); a pattern like M105's `'reveal/cli/handlers_*.py'` or V009's `'*.md'` matched neither branch, so both rules returned zero detections on every input, in every real `--check` run, since the day they were written — the same silent-scope-mismatch failure class as I003/BACK-461/M501, but from the opposite direction (a real glob the router couldn't parse, not a narrow implementation under a `'*'` claim). Fixed generically via `Path.match()` (right-anchored, per-path-component glob matching) as a fallback whenever a pattern contains `*`. Unblocking M105 then surfaced a second, real bug: its own wiring check only ever searched `reveal/main.py`, but `main.py` now lazily delegates whole subcommands to `reveal/cli/commands/*.py` modules — a handler wired correctly through a delegated command module (e.g. `handle_scaffold_adapter` via `reveal/cli/commands/scaffold.py`) produced a false "not imported in main.py" positive the instant the rule started actually running. Fixed by also searching `reveal/cli/commands/*.py` and widening the import regex to accept the absolute `from reveal.cli import ...` form those modules use. Found via the "Python-only by design" honesty sweep — while spot-checking rules with narrow, non-universal `file_patterns` for I003-shaped bugs, this tranche instead found the inverse bug hiding in the two rules that used glob syntax.
- **U502 (canonical URL check) used `str.rstrip('.git')` — a character-set strip, not a suffix strip — to normalize repo URLs, so a canonical URL ending in any of the characters `.`/`g`/`i`/`t` got silently mangled and could be falsely flagged non-canonical (BACK-432 tranche 7)** — e.g. `'cli.git'.rstrip('.git')` produces `'cl'`, and `'tig.git'.rstrip('.git')` produces `''`, both wrong. Fixed by stripping the literal `.git` suffix via `.endswith('.git')` instead.
- **V017 (tree-sitter node-type coverage self-check) never fired in a real `reveal reveal:// --check` invocation — 100% dead, same shape as the BACK-461/M105 silent-scope-mismatch class (BACK-432 tranche 7)** — the rule declared no `uri_patterns`, so the rule engine never routed any real invocation to it. Fixed by having it load `treesitter.py` directly instead of relying on routing that never matched.
- **V021 (regex-vs-tree-sitter analyzer detector) false-positived on `reveal/analyzers/imports/go.py` (BACK-432 tranche 7)** — a tree-sitter-based Go import helper with one incidental regex got misclassified as the primary Go analyzer via naive filename-stem inference. Fixed by excluding the `imports/` submodule category from the check.
- **V022 (CLI-handler-path check) hardcoded a path that no longer exists, `reveal/cli/handlers.py` (now split into a `handlers/` package), so the check silently never ran; it also only ever validated the first path segment of a chained `Path(...) / 'a' / 'b'` expression (BACK-432 tranche 7)** — fixed both: updated the target path to the real `handlers/` package location, and widened the segment check to validate the full chained path expression instead of stopping after the first `/`.
- **L001 (broken internal link) was blind to reference-style links, silently passing broken ones (BACK-432 tranche 8)** — L001 sources its links from the markdown analyzer's `_extract_links()`, which only surfaces inline `[text](url)` links (the tree-sitter path matches the `inline_link` node; the regex fallback matches `\[..\]\(..\)`). Reference-style links — `[text][ref]` used with a `[ref]: url` definition, valid CommonMark and present in 117 files across the sample corpus — were never extracted, so a broken reference-style link produced zero detections despite the rule advertising "broken internal links" generally. Same silent one-dialect-only failure class as M501 (comment markers) and the BACK-461 import-extractor gap. Fixed minimally and L001-locally (blast radius zero for `--links`/L003) by adding `_extract_reference_definitions(content)`, which parses each `[label]: destination` definition — skipping fenced code blocks and external URLs — and validates it through the same broken-link logic inline links already use. Verified: a fixture with `[b]: ./missing.md` now flags the broken target while a sibling `[t]: ./target.md` (real file) stays silent; a corpus false-positive scan across all 13 sample files carrying `.md` reference definitions added exactly one new detection, hand-verified consistent with L001's existing anchor-resolution behavior (not a new false-positive class). Regression-pinned in `tests/test_back432_rule_matrix.py::TestL001ReferenceStyleLinks`.
- **`--language-info python` advertised a stale limitation that no longer held** — Python's capability profile still listed "no dedicated real-corpus dogfood clone exists" under `known_limitations`, but `hokezu-0705` closed exactly that gap (home-assistant/core added to the corpus manifest, completing the 19/19-language real-corpus record — BACK-431 Issue G). Removed the obsolete claim so the machine-readable capability contract stops under-selling a verified language; caught by the goals/priority assessment as an instance of the same validation-to-contract drift BACK-388 targets.

### Added
- **`recommended` built-in `--profile` (BACK-467)** — selects the 12 rules BACK-432 has confirmed correct on non-Python code (`I001`/`I002`/`I005` import health, `C901`/`C902`/`C905` complexity, `D001` duplicate functions, `M501` comment markers, `S001` secrets, `E501` line length, `U501` insecure URL, `M101` file size). A bare `--check` still runs the full ~75-rule set unchanged — no breaking change, no default switch — but a new non-Python adopter now has a documented, low-noise starting point instead of hitting rules (nginx-only, nginx-config-shaped nginx, Python-only-verified, etc.) that were never exercised outside reveal's own Python codebase. Precedent: Ruff/ESLint ship a small trusted default and gate the wider net behind explicit opt-in. Decision on changing the actual `--check` default remains open, tracked separately.

### Changed
- **`--rules`/`--adapters`/`--discover` now hide reveal's internal self-check entries by default (BACK-468)** — a new declared `internal: bool` flag on `BaseRule`/`ResourceAdapter` replaces V-rules' scattered hand-rolled `startswith('reveal://')` gates. 22 of 24 V-rules and the `reveal://` adapter are internal-only (they can never fire against an external user's codebase); the other 2 (V016, V023) genuinely validate a user's own custom adapter/analyzer files too, so they stay listed. Default `--rules` output drops from 77 to 55 rules and `--adapters` from 25 to 24 — pass `--all` to see everything, including reveal's own CI/dogfood self-checks. No change to `--check` behavior itself, only to what the introspection flags list/count.

### Added
- **BACK-422 cross-language conformance matrix (Tier 1 + Tier 2 complete)** — a hand-written fixture per supported language (python/c/cpp/csharp/go/java/javascript/rust/typescript), each exercising the same shape (a `validate()` helper, a used + unused import, one file-effect call, a declared/reassigned/read variable), run through every generic structural/control-flow/dataflow path: `calls://`, `imports://?unused`, `--varflow`, `--sideeffects`, name/signature extraction, `check`/`hotspots` bounded-scan (Tier 1); `--exits`, `--returns`, `--ifmap`, `--catchmap`, `--mutations`, `--deps`, `--flowto`, `--cross-calls` (Tier 2). 127 parametrized cases, all green (`tests/test_conformance_matrix.py`, `tests/fixtures/conformance/`). Turns the manual per-release dogfood sweep into a permanent regression suite — found 5 real bugs on first contact across the two tiers (BACK-425/426/427/429, plus BACK-421 confirmed and BACK-428 newly found).

### Fixed
- **Rust's `if`/`if let`/`while`/`for`/`match` were structurally invisible to `--outline`, `--ifmap`, and `--varflow`'s branch classification (BACK-427)** — Rust's tree-sitter grammar is expression-oriented (`if_expression`, `while_expression`, `for_expression`, `loop_expression`, `match_expression`, `match_arm`), never emitting the `_statement`/`_clause` node kinds these code paths matched on for every other language. A Rust function with a `while`/`for`/`match` showed nothing but its own signature in `--outline`; `if`/`if let` conditions were misclassified as plain `READ` instead of `READ/COND`. Fixed by adding Rust's expression-node kinds to `nav_outline.py`'s `SCOPE_NODES`/`KEYWORD_LABEL` and `nav_varflow.py`'s branch-dispatch tuple. Verified against real Rust source (Meilisearch) beyond the conformance fixture — correctly nested `IF`/`ELSE`/`FOR` output on genuine 150+ line functions.
- **`--varflow VAR --cross-calls --format json` crashed on every language (BACK-429)** — `TypeError: Object of type Node is not JSON serializable`. `cross_var_flow`'s per-frame events carried `var_flow`'s internal event dicts, which include a raw tree-sitter `Node` (needed only for internal sort/dedup); the plain `--varflow --format json` path already stripped this before serializing, but the `--cross-calls` branch didn't. Fixed in `nav_handlers.py`.
- **Kotlin/Scala declarations silently mislabeled WRITE-as-READ; Swift `--varflow` totally blind; Scala `throw` invisible to `--exits`/`--returns` (BACK-431 Issue G smoke tier)** — the first 5-language pass of the new smoke tier (Kotlin/Swift/Ruby/PHP/Scala, `tests/test_smoke_tier.py`) found 3 real bugs on first contact. Swift identifiers parse as `simple_identifier`, a node kind absent from every read/write/declared-name match site in `nav_varflow.py` — every `--varflow` query on every Swift variable silently returned no results. Kotlin's `property_declaration` (`val x = f()`) exposes no fields at all (unlike Swift's node of the same name, which has `name`/`value`) — the declared identifier fell into a generic fallback and was recorded as a READ instead of a WRITE; Scala's `val_definition`/`var_definition` had no dispatch case at all, same mislabeling. Scala's `throw` parses as `throw_expression`, not `throw_statement` — invisible to `--exits`/`--returns`, the same failure shape as BACK-427/430 in a fifth language. Fixed in `nav_varflow.py`/`node_taxonomy.py`; regression-pinned in `tests/adapters/test_ast_nav_probe_features.py`. Ruby/PHP needed no fix.
- **Dart nav flags saw only a function's one-line signature; Zig's function-based nav flags were completely unusable; Lua/GDScript declarations invisible or mislabeled (BACK-431 Issue G smoke tier B: Dart, Lua, Zig, GDScript, TSX)** — Dart's tree-sitter grammar splits a function into SIBLING `function_signature`/`function_body` nodes rather than nesting the body inside one function node like every other language; every nav flag's range resolution (`file_handler._resolve_func_node`) and `--outline`'s `line_end`/complexity/calls metrics used the signature node's own end position, silently truncating every Dart function to its declaration line and treating the entire body as out-of-range — `--varflow`, `--exits`, `--ifmap`, `--check` complexity, all blind. Fixed via a new `TreeSitterAnalyzer._function_end_node()` that pairs the two sibling nodes. Zig was worse: `--outline` used a bespoke `Decl`/`FnProto` extractor while every single-function nav flag (`--varflow`/`--exits`/`--ifmap`/etc.) resolved the target function by name through the generic `FUNCTION_NODE_TYPES` search, which never matched Zig's grammar at all — `reveal file.zig someFunc --varflow x` failed outright with "could not find function or method". Fixed via `ZigAnalyzer._get_node_name()` plus `Decl` added to `FUNCTION_NODE_TYPES`; Zig's `IfStatement`/`VarDecl` also needed their own taxonomy/varflow/complexity entries since its grammar is entirely fieldless (no `child_by_field_name` support anywhere), unlike every other supported language. Separately: Lua's `local ok, result = pcall(...)` (multi-assign) was tracked but recorded as READ instead of WRITE (`assignment_statement` exposes no fields); GDScript's `var x = f()` was invisible to `--varflow` entirely (the declared name is a `name`-kind leaf, disjoint from the `identifier` kind used at every read site). TSX needed no fix. Fixed in `treesitter.py`, `file_handler.py`, `zig.py`, `nav_varflow.py`, `node_taxonomy.py`, `complexity.py`; tier B folded into `tests/test_smoke_tier.py` (80 cases total across both tiers).
- **Real-corpus dogfood beyond tier B's synthetic fixtures found 4 more bugs, one of them in the already-shipped 9-language deep conformance matrix (BACK-431 Issue G tier B corpus pass)** — a ~20-line hand-written fixture per language necessarily can't exercise every idiom; cloning one real product per tier-B language (AppFlowy/Dart, Kong/Lua, Ghostty/Zig, godot-demo-projects/GDScript, excalidraw/TSX) surfaced what the fixtures missed: (1) **Dart class methods** still showed `[1 lines]` even after the top-level `function_signature`/`function_body` fix — methods wrap the signature in an extra `method_signature` node, so the body sibling is one level up; same-named methods across different classes (e.g. every widget's own `build()`) were also unresolvable at all, since `Class.method` syntax silently didn't support Dart. Both fixed (`TreeSitterAnalyzer._function_end_node()`/`CHILD_NODE_TYPES`). (2) **Lua's `function table.name(...)`** — a pervasive module-method idiom (Kong's entire public API uses it) — has a `dot_index_expression` name node, a kind `_get_node_name` never checked; the function had no name at all and was silently dropped from every flag. (3) **Zig's `switch` expression** (`SwitchExpr`/`SwitchProng`) was absent from `SWITCH_NODES`/`CASE_NODES` — `--ifmap` reported zero branches for a function whose only control flow was a switch. (4) **`const f = (...) => {}`** — arguably the most common function shape in modern JS/TS/TSX — was invisible to every nav flag in **all three** languages, not just TSX: JavaScript had no arrow-function extraction at all (not even in `--outline`), and TypeScript/TSX extracted it for `get_structure()` but never wired that logic into `file_handler._find_element_node`'s by-name lookup, so `reveal file.ts f --exits` failed with "could not find function" for a function `--outline` had just listed. Promoted the extraction (previously TypeScript-only) to the shared `TreeSitterAnalyzer` base plus a new `_find_named_arrow_function()` resolver used by both nav-flag and plain element-display lookup. All four confirmed against the real source they were found in (not just re-verified on synthetic fixtures) and regression-pinned (`test_dart.py`, `test_lua_analyzer.py`, `test_ast_nav_probe_features.py`, `test_new_analyzers.py`) — 9804 tests green, 0 regressions across the full suite.
- **Real-corpus dogfood on tier A (Kotlin/Swift/Ruby/PHP/Scala) found 5 more bugs — every one of the 5 languages had at least one (BACK-431 Issue G tier A corpus pass)** — tier A's original smoke-tier pass (mamukuko-0703) used only ~20-line synthetic fixtures; cloning one real product per language (tivi/Kotlin, kickstarter/ios-oss/Swift, discourse/Ruby, WordPress/PHP, gitbucket/Scala) surfaced what those fixtures missed, each a different failure class: (1) **Kotlin's `when (x) { ... }`** (`when_expression`/`when_entry`, fully fieldless like Zig's `switch`) was entirely absent from `SWITCH_NODES`/`CASE_NODES` — every `when` branch invisible to `--ifmap`/`--outline`. (2) **Swift's `switch x { case ... }`** case-arm node (`switch_entry`) was likewise absent — the switch itself showed up but with zero cases, on a real 7-case switch in Kickstarter's `AppDelegateViewModel.navigation(fromPushEnvelope:)`. (3) **Ruby's paren-less method defs** (`def human?` ... `end`, no `()` at all) — `TreeSitterAnalyzer._get_signature`'s last-resort fallback returned the bare first-line text when no parameter list existed, which for a paren-less method is just the name again; `display/outline.py`'s name+signature concatenation then rendered every such method as a duplicated name (`human?human?`) — found via Discourse's `app/models/user.rb`, where roughly a third of `User`'s own methods take this form. (4) **PHP's `switch ($x) { case ...: default: }`** uses `case_statement`/`default_statement` — distinct names from every other language's shape, and from the `switch_case`/`switch_default` placeholders already in the taxonomy that, it turns out, no language actually used — the entire switch body was invisible to `--ifmap` despite `--exits` correctly finding returns inside it (structural walking doesn't need the label; `--ifmap` does). (5) **Scala's for-comprehension `enumerator`** (`x <- expr` generator binding, `x = expr` value binding, or a bare `if cond` guard, all one fieldless node kind) had no dispatch case — the bound name was tracked but mislabeled READ instead of WRITE at its own binding site, found via gitbucket's `WebHookService.scala`. All five confirmed against the real source they were found in and regression-pinned (`test_ast_nav_probe_features.py`, `test_ruby_analyzer.py`); fixed in `node_taxonomy.py`, `nav_varflow.py`, `complexity.py`, `treesitter.py`. 9810 tests green, 0 regressions across the full suite.
- **Feature-breadth pass on `--calls`/`--deps`/`--boundary`/`--writes`/`--returns`/`imports://?unused` across all 10 tier A/B languages found 14 more bugs — every language had at least one (BACK-431 Issue G feature-breadth pass)** — prior real-corpus passes only exercised `--outline`/`--ifmap`/`--exits`/`--varflow`; widening to the untested flags surfaced a new dominant failure shape: `--deps`/`--boundary`'s candidate-name walker (`_collect_identifier_names`) and the read/write event walker (`VarFlowWalker`) both lacked per-language member-access exclusion, so a method/field name in a dotted chain (`obj.method()`) read as its own independent undefined variable — plus two languages (Dart, GDScript) whose grammars have no dedicated "call" node at all, invisible to `--calls` regardless of taxonomy contents. Per-language: **Kotlin** `navigation_expression` member access + own-function-name leak (fieldless `function_declaration`). **Swift** parameter external argument labels (`fromPushEnvelope`) and leading-dot implicit-member shorthand (`.someCase`) both misread as variables — a 7-case switch alone produced 7 bogus entries. **Ruby** `call` node's `receiver`/`method`/`arguments` fields needed their own branch (unlike every other language's single member-access node), and `--calls`' `_extract_callee` took only the bare receiver, rendering `DB.query_single(sql)` as `DB(sql)`. **Scala** a named call argument (`f(x = value)`) parses identically to a real reassignment, so `--deps` reported a function's own parameter as reassigned inside its body when it never was. **Dart** `obj.method(x)` has no member-access wrapper at all — flat sibling `selector` nodes — making `--calls` totally blind (9 real calls, 0 detected) until a dedicated sibling-reconstruction fix landed. **Lua** two member-access node kinds were missing, and fixing the candidate walker surfaced a pre-existing, language-agnostic gap: `VarFlowWalker` (used directly by `--varflow`) had no member-access exclusion of its own — confirmed present in every language including Python, fixed generally. **Zig** the worst blindness of the pass: `_collect_identifier_names` never recognized Zig's actual (all-caps) `IDENTIFIER` node kind, so `--deps`/`--boundary`/`--writes` found *nothing* in any Zig function; once fixed, `SuffixExpr`'s flat member-access chain and `--calls`' identical total blindness needed the same dedicated-reconstruction treatment as Dart. **GDScript** `--calls` partially blind — dotted method calls fold into the same `attribute` node Python's plain attribute access uses, via an `attribute_call` kind absent from every language's CALL_NODE_TYPES. **TSX** a lowercase JSX tag (`<div>`) parses as a bare identifier indistinguishable from a real reference; an uppercase tag (`<MyComponent>`) is a real component reference and must stay tracked — JSX's case convention is the only signal. **Shared**: `imports://?unused`'s text renderer showed the identical "✅ clean" message for an unsupported language and a real clean scan; fixed via `metadata.unsupported_extensions`, then corrected to gate on a new `scanned_files` count (not `total_files`, which undercounts a supported language with zero import statements). All fourteen confirmed against the real source they were found in; regression-pinned per language (`test_dart.py`, `test_lua_analyzer.py`, `test_zig_analyzer.py`, `test_gdscript_analyzer.py`, `test_imports.py`, `test_ast_nav_probe_features.py`). 9840 tests green, 0 regressions.
- **Same feature-breadth pass continued onto the 9 deep-9 languages found 8 more bugs — 5 of 8 languages had at least one (BACK-431 Issue G deep-9 feature-breadth pass)** — C, C++, and TypeScript were clean; every other language's bug was a distinct new failure shape, not the member-access-chain pattern that dominated tier A/B. **C#**: `object_creation_expression` is the exact node-kind name PHP's `new ClassName(args)` uses, but C#'s shape is unrelated (`identifier`/`generic_name` + `argument_list` + optional `initializer_expression`) — the PHP-only extraction returned no callee, which the renderer displays as `?(...)`; `new Dictionary<K, V>() { ... }` rendered as `?(...)` in `--calls`. **Go**: Go modules' semantic-import-versioning convention suffixes a v2+ import path with `/vN` (`k8s.io/klog/v2`), but the package's declared name (`package klog`) is the segment *before* the suffix — deriving the local name from the raw last segment read this as package "v2", which never matched real usage, falsely flagging every unaliased v2+ import as unused (a standardized, common Go ecosystem convention, not an edge case). **Java**: three stacked bugs — `marker_annotation`/`annotation` (`@Override`, `@SuppressWarnings("x")`) read their type name as a variable; `field_access` (`obj.field`, no call) was entirely absent from member-access handling; `method_invocation`'s `name` field leaked whenever a real `object` receiver was present (a bare, receiver-less call correctly keeps its own name as a read, matching every other language's parity). **JavaScript**: a *general, language-agnostic* bug, not JS-specific (reproduced in plain Python too) — `var_flow()`/`VarFlowWalker` never excluded a scope's own declaration-site name, so a function referencing itself for recursion (`setTimeout(checkThing, 10)`) showed a bogus extra read at its own `function checkThing()` declaration line. **Rust**: `pub use foo::{...};` re-exports (a common barrel-file pattern) are never locally "unused" by design, unlike a private `use` — falsely flagged as unused, 15 false positives in one real file; fixed via a new `skip_unused` flag on the Rust extractor. Separately documented but **not fixed**: Rust macro-invocation bodies (`token_tree`) are fully unstructured to tree-sitter (no `scoped_identifier`/`call_expression`/etc. grouping inside a macro like `lazy_static!`), causing noise for any identifier inside one — same class of hard, per-idiom-semantic gap as BACK-421 Part 3/BACK-428, not attempted this session. All eight confirmed against the real source they were found in; regression-pinned (`test_csharp_analyzer.py`, `test_go_imports_coverage.py`, `test_java_analyzer.py`, `test_ast_nav_probe_features.py`, `test_rust_imports_coverage.py`). 9860 tests green, 0 regressions.

### Refactored
- **`resolve_assignment_sides` table-driven via `_ASSIGN_SHAPES` (BACK-478 move 1 step 3)** — the Lua (`variable_list`/`expression_list`) and Kotlin/Swift (BACK-476 positional-pair) fallbacks were an if/elif ladder keyed on node kind; now two data rows mirroring `_DECL_SHAPES`'s pattern for declarations. Pure refactor, no bug: 4 regression tests pin the exact fallback behavior and pass identically before and after. Completes BACK-478/Prong 1 of the multi-language forward direction (all 3 steps now done) — unblocks BACK-477 (Prong 2) to start.

## [0.103.0] - 2026-07-01 (sessions cloudy-haze-0701, expanding-planet-0701, indigo-spectrum-0701)

### Added
- **`help://quick` derived from the adapter registry instead of hand-maintained (BACK-391 M4)** — the top command block used to be a static list skewed toward infra adapters (6 of 10 entries were ssl/domain/nginx/cpanel/check) and could never include project-local plugins. New `_get_quick_commands()` (`adapters/help.py`) iterates the live adapter registry, pulling each adapter's own `get_help()` description + first example URI, so the block can't drift from reality and automatically surfaces plugins. A `_QUICK_RANK` dict controls priority only (not content) to keep code/session/quality adapters ahead of the infra niche. This was the strategy doc's last open item — the M1–M4 onboarding sprint is complete. +4 tests.
- **Breadcrumbs teach the outline≠content mental model, not just mechanics (BACK-389 M1)** — `reveal doc.md` now frames its "Next:" hint honestly (`Outline only — headings show where, not what.`) and suggests `--section '<first heading>'` with the real heading name, the doc equivalent of the `Class.method` hint code files already get (`_suggest_doc_section_extraction`, `reveal/utils/breadcrumbs.py`). The once-per-install stderr nudge (`_show_breadcrumb_hint_once`) now leads with `New here? reveal --agent-help` instead of only advertising how to disable breadcrumbs — this is the one channel with ~100% agent exposure, so it's the best place to land the orientation lesson at first use. +7 tests.

### Fixed
- **`--agent-help` / `help://agent` now obey progressive disclosure (BACK-389)** — `_FULL_ONLY_TOPICS` no longer exempts `agent`, so `help://agent` truncates to a ~500-token preview + `help://agent/full` footer like every other guide. The CLI flag `--agent-help` was a second, separate implementation that bypassed `HelpAdapter` entirely (direct file read); rewired to go through the same code path so both doors behave identically. `--help` epilog now points to `help://quick`/`--agent-help` (previously zero pointer). Stale `~40K tokens` descriptions corrected across `AGENT_HELP.md`, `README.md`, `QUICK_START.md`, `HELP_SYSTEM_GUIDE.md`, `DUPLICATE_DETECTION_GUIDE.md`.

## [0.102.0] - 2026-06-30 (sessions zowefe-0630, coral-sunset-0630)

### Added
- **`ElementRenderMode` registry replaces render-mode if/elif chain (BACK-360)** — `_render_element` in `reveal/cli/routing/uri.py` dispatched `--outline`/`--links`/`--frontmatter` through an 87-line if/elif chain; replaced with an `_ELEMENT_RENDER_MODES` registry of `_handle_*_mode(result, args, text_field, label) -> bool` handlers and a 5-line dispatch loop. No behavior change.
- **Heading-aware markdown outline collapse in default text mode (BACK-387)** — markdown heading outlines now indent by level (H2/H3 visually distinct, was flush-left) and auto-collapse past 25 headings to the shallowest discriminating level with `(+N subheadings)` counts, deterministic via `_discriminating_level()`. `--depth N` doubles as an explicit collapse override. New `_format_markdown_headings()`/`_discriminating_level()` in `display/formatting.py`. Verified against 9 real docs (e.g. `AGENT_HELP.md` 107→24 lines); JSON and `--outline` modes unaffected. +9 tests.

### Fixed
- **E501 false-flags data/doc files (BACK-386)** — long-line rule now skips data/doc file categories via category-aware `BaseRule.skip_categories`.
- **Doc/help counts corrected across 13 docs + 3 code files** — README and friends claimed "305+ languages"; a passing integrity test enforced it, but reveal only routes/analyzes **84** languages by extension (305 is the underlying tree-sitter-language-pack grammar count, mostly unmapped). Corrected adapter count (22/23/24 → **25**), language count (35/37/50/80/185/305 → **84**), and AGENT_HELP token-cost estimate (~12K → **~40K**) everywhere they were hardcoded, including CLI `--help` and `help://` output. Rewrote `test_registry_integrity.py::test_language_count_in_readme_is_accurate` to assert against `reveal --languages` (the real gate) instead of the raw tree-sitter pack, with floor semantics (`actual >= claimed`) to tolerate benign registry-pollution leaks from test ordering. Filed BACK-388 to generate/lint these counts from the live registry instead of hand-typing them.

## [0.101.0] - 2026-06-30 (session electric-zenith-0630)

### Added
- **`surface --source-only` flag (BACK-380)** — excludes test files and directories from the surface scan so DD / security reads see only production surface. Prunes test dirs (names starting with `test`/`spec`, plus `__tests__`) and test files (`test_*.py`, `*_test.py`, `conftest.py`, `*.test.ts`, `*.spec.ts`, `*.test.tsx`, `*.spec.tsx`) during file collection. Single-file invocations are unaffected; `_meta.known_limits` records the exclusion. Dogfood: 2242 → 286 surface entries on reveal's own tree. +11 tests.
- **`git://<path>?type=ownership` — commit-share ownership query (BACK-383)** — aggregates git-log authorship over a file, directory, or whole repo, returning the primary author, per-author commit-share %, contributor count, and last-touch date. Works uniformly for files and directories (a directory resolves to a subtree oid, so one parent-vs-commit comparison detects any change beneath it). Merge commits are excluded by default (`?merges=1` to include); `?limit=N` caps the history walk. This is straight commit-log aggregation (commit-share, **not** surviving-line ownership — use `?type=blame` for that); the consumer applies the bus-factor / key-person judgment. Carries the BACK-379 `shallow_clone` warning. New `get_ownership()` + `commit_touches_path()` in `adapters/git/files.py`; `git_ownership` renderer. +10 tests.

### Fixed
- **`surface` Python: `mock.patch` / `mocker.patch` / `unittest.mock.patch` decorators misclassified as HTTP PATCH routes (BACK-377)** — Python sibling of BACK-375 (TS supertest). `_is_http_route()` in `nav_surface.py` now short-circuits via new `_is_mock_patch_decorator()` helper when the decorator is any known mock-patch form (`mock.patch(`, `mocker.patch(`, `patch(`, `unittest.mock.patch(`). Real `app.patch('/endpoint')` routes are unaffected. Repro: `reveal surface saleor/payment` was reporting 22 PATCH routes all pointing at test files; now 0 false positives. +10 tests.
- **`architecture` / `overview` / `imports://` flood on repos with committed `venv/` or `site-packages/` (BACK-378)** — `ImportsAdapter._build_graph()` used bare `rglob('*')` with no directory filtering. On a repo with a committed `venv/`, this pulled in all of scipy/joblib/sklearn — producing 239 false entry points and 49 false circular groups, and timing out `overview` at 90s. Replaced `rglob` with `os.walk` + `SKIP_DIRECTORIES` filter (the same canonical set from `reveal.defaults` already used by `surface`, `analysis.py`, etc.). No behavior change on normal repos; vendor-heavy repos now return clean structural analysis instantly.
- **`git://?type=blame` silently degraded on shallow clones (BACK-379)** — Blame on a `--depth 1` clone produced empty or limited attribution with no indication of why. `get_file_blame()` now checks `repo.is_shallow` (pygit2 native attr) and propagates `shallow_clone: true` to the result; the renderer prints a one-line warning before the blame output: `⚠ Shallow clone detected — blame attribution is limited to the fetched history. Run git fetch --unshallow for complete bus-factor / key-person data.`

## [0.100.2] - 2026-06-26 (sessions revealed-telescope-0624, burning-plasma-0626)

### Added
- **Confidence/limitation metadata on inference-heavy outputs (BACK-330)** — `calls://?uncalled`, `depends://`, and `surface` now carry explicit confidence caveats. `?uncalled` text output gains a "⚠ Static only — runtime dispatch may create hidden callers" line; `depends://` adds a `_meta` dict (`analysis_kind`, `confidence`, `known_limits`) and bumps `contract_version` to `1.1`; `surface` adds `_meta` to JSON + a text caveat. AGENT_HELP "Interpreting absence of evidence" notes added.
- **`contracts` for TypeScript (BACK-372)** — `reveal contracts` now classifies TypeScript files: `interface` → contract (Protocol/ABC analog), `abstract class` → abstract class analog, `type` alias → TypedDict analog, `class … implements I` → implementation edge. Upstream analyzer fixes reusable by all consumers: `_extract_class_bases` reads `class_heritage` → `extends_clause` + `implements_clause`; `abstract_class_declaration` added to `CLASS_NODE_TYPES`; interface `extends` captured via `extends_type_clause`. TS-flavored group labels in renderer. Dogfood: 94 contracts found in tia-chess. +11 tests.
- **`surface` for TypeScript (BACK-373)** — `reveal surface` now scans `.ts`/`.tsx` files for hidden dependencies. New `nav_surface_ts.py` tree-sitter walker detects 8 categories: `network` (axios/fetch/got/…), `db` (pg/prisma/knex/…), `sdk` (@anthropic-ai/sdk/openai/stripe/…), `env` (process.env.*), `fs` (fs.writeFile*/Bun.write/Deno.writeTextFile), `http` (express/fastify/koa route registrations), `subprocess` (child_process.*/execa — new category), `cli` (yargs/commander .command()/.option()). Python and TS results merged into one report. Dogfood: 116 surface entries on tia-chess. +23 tests.
- **`patches://` for Jest/Vitest (BACK-374)** — `patches://` and the testability patch-pressure signal now work on TypeScript. New `scan_patches_ts()` detects `jest.mock`/`vi.mock` (module path), `jest.spyOn`/`vi.spyOn` (object+method), `jest.fn`/`vi.fn`, and `jest.replaceProperty`/`vi.replaceProperty`. `iter_python_test_files` generalized to `iter_test_files` (dispatches by extension; backward-compat alias preserved). Dogfood: 31 vi.fn uses detected in tia-chess. +8 tests.

### Fixed
- **`surface` TypeScript supertest false positives (BACK-375)** — HTTP-route detection no longer counts supertest `request(app).get(...)` calls as routes. New `_callee_obj_is_call()` helper in `nav_surface_ts.py` skips nodes whose callee object is itself a call expression. tia-chess: 39 → 29 HTTP routes (10 false positives removed). +1 test.
- **`letsencrypt://` false "certs will expire" on snap-installed certbot (BACK-376)** — `_check_renewal_timer()` previously probed a fixed 5-path list that missed snap's unit (`/etc/systemd/system/snap.certbot.renew.timer`); since snap is certbot's official install method, this false-alarmed on most modern hosts. Replaced the fixed list with a glob scan of the standard systemd unit dirs (`*certbot*.timer`) and cron dirs (`*certbot*`) — catches snap (labelled `kind: snap`), apt (`certbot.timer`), and the `certbot-renew.timer` variant, still no-subprocess. Warning reworded to clarify it reflects a renewal *file*'s presence, not active state. +5 tests.

## [0.100.1] - 2026-06-19 (session spectral-armor-0619)

### Fixed
- **TypeScript class methods not extractable by name** — `reveal file.ts methodName` always failed with "Element not found" for class methods. `_get_node_name` didn't include `property_identifier` in its direct-child name lookup; TypeScript `method_definition` nodes use `property_identifier` for the method name (vs plain `identifier` for standalone functions). One-word fix; `method_definition` was already in `FUNCTION_NODE_TYPES`. +2 tests (TS + TSX).

## [0.100.0] - 2026-06-18 (sessions magical-valley-0618, electric-nightmare-0618, xopekone-0618, hidden-supernova-0618)

### Added
- **D005: cross-file hardcoded literal cluster detection** — New duplication rule catching the same list/set/tuple literal duplicated across multiple files — the pattern M104 (per-file) structurally cannot see. On first check per project it scans all `.py` files under the project root, indexes each literal by its order-independent value set, and flags clusters spanning 3+ distinct files (thresholds: literal ≥5 items, ≥3 files; stable names like `__all__`/`*_format`/fixtures exempt). Reuses I002's scan-once-cache-per-root strategy. Dogfooding reveal's own tree surfaced a real 3-file `_SECRET_PATTERNS` duplication that turned out to be dead code (see Refactored). +21 tests.
- **`--with-stats` for session listing (BACK-348)** — `reveal claude:// --with-stats` reads each displayed session's JSONL (the displayed set only, ≤20) and adds MSGS and DUR columns showing total message count and elapsed duration (`1h30m`, `45m`). Default listing is unchanged; a `--with-stats` hint appears in the count line. Also fixed a BACK-349 CLI gap: `--until` was missing from `parser.py` and `defaults.py` so the CLI flag had no effect (only `?until=` query param worked). +13 tests.
- **`?until=DATE` date range filtering for `claude://` session listings (BACK-349)** — `?since=2026-06-10&until=2026-06-12` now scopes session listing results. `?until=today` normalizes to today's date. +2 tests.
- **Sub-agent navigation from parent sessions (BACK-347)** — `reveal claude://session/<name>/agents` now resolves sub-agent JSOLs: shows step/status/type/duration/tokens/prompt and a `→ reveal <path>` navigation hint for each Agent tool invocation. +4 tests.

### Fixed
- **Help guides no longer leak YAML front matter** — Every `help://<topic>` guide rendered its raw `---` front-matter block (`title`, `help_topic`, `help_category`, `help_token_estimate`, `help_description`) ahead of the actual content, in both the default and `/full` views — noise for every human and agent. `_load_static_help` now strips the leading front-matter fence before section/truncation, so all render paths are clean; a bare doc or one merely using a `---` horizontal rule is untouched. +5 tests.
- **D005 wasted ~23s before bailing on oversized trees** — The file-count ceiling was checked only after `rglob` materialized the entire `.py` list, so a too-large root (e.g. a marker-less parent aggregating many projects) walked and parsed everything before skipping. Collection now aborts the moment the count crosses the ceiling (no materialization, no parsing) — an over-ceiling root bails in ~0s. The 5,000-file ceiling is now overridable via `REVEAL_D005_MAX_FILES` (mirrors I002's env var). +5 tests.
- **"No structure available" dead end now shows fallback hints (BACK-336)** — All three sites in `display/structure.py` that print "No structure available" now follow up with `Hint: reveal <path> --grep 'pattern'  |  reveal <path> --show-ast` so users have a clear next step instead of a dead end. +3 test assertions.
- **`claude://` `?summary` renderer reordered for usefulness (BACK-343)** — Files-changed list and final assistant snippet now lead the summary; tool success rates and message sizes are secondary. Renderer-only change.
- **`--until today` was a silent no-op; microsecond boundary excluded valid files (BACK-364)** — `--until today` now normalizes to today's ISO date before comparison (was appending `T23:59:59` to the literal string `'today'`, making every file pass). Boundary changed from `T23:59:59` to `T23:59:59.999999` so files modified in the last second of the day are included. Fixed in both `adapter.py` and `sessions.py`. +7 tests.
- **tree-sitter Node finalized off-thread no longer emits noise (BACK-368)** — A tree-sitter `Node` (a PyO3 *unsendable* object) created on the main thread could be swept by a cyclic-GC pass that fired on a `ThreadPoolExecutor` worker (L002 link checks, claude post-process stats), finalizing it off-thread and printing `RuntimeError: ... is unsendable, but is being dropped on another thread`. New `utils.threadsafe.main_thread_gc` keeps cyclic collection on the main thread for the duration of those pools (root-cause fix, not a warning filter). Full test suite now emits zero warnings. +4 tests.

### Changed
- **M104 detects set/tuple/frozenset collections (BACK-366)** — The hardcoded-list rule previously walked only `ast.List`, missing set/frozenset/tuple-based extension and skip-dir lists (the common de-duped form) — including reveal's own `code_exts` set. It now resolves list/set/tuple literals plus `frozenset()`/`set()`/`tuple()`/`list()` call-wrappers, counts set/tuple values in lookup-table dicts, and adds a `DIRECTORIES` classification so skip-dir lists no longer mislabel as `FILE_EXTENSIONS`. +8 tests.
- **`--with-stats` JSONL reads parallelized (BACK-362)** — Session stats are now fetched concurrently via `ThreadPoolExecutor(max_workers=min(8, N))` instead of sequentially, improving `reveal claude:// --with-stats` speed on large session corpora.

### Refactored
- **Removed dead `_mask_secrets` duplication in claude adapter (D005 finding)** — D005 flagged `_SECRET_PATTERNS` duplicated across 3 files; 2 of the 3 copies were dead (`claude/adapter.py`'s method is only self-recursive with no entry point; `claude/handlers/system.py`'s copy is never called by any handler). Git history confirms claude config masking was never wired up — the original `_get_config` never called it, and the BACK-241 handler split copied the dead code forward. No security regression: claude `_get_config` returns a curated summary (project paths, MCP names, allowed-tools, flag allowlist), not raw values; only codex (which dumps full parsed TOML) needs masking and keeps its single live copy. Replaced a fossil test (which exercised the dead helper in isolation) with one asserting the real no-leak property of `_get_config()`.
- **Registry-derived `is_code_file` — CATEGORY attribute on analyzers (BACK-369)** — Added `CATEGORY='code'|'data'|'doc'|'config'` to every registered analyzer via `@register()` (default `'code'`); 25 non-code extensions explicitly marked (JSON/YAML/XML/CSV/TOML → `data`; Markdown/HTML/office docs → `doc`; INI/TOML/HCL → `config`). New `registry.get_code_extensions()` (frozenset, `lru_cache`) replaces the 35-entry hardcoded set in `is_code_file()`. Side effects: drops ~12 un-analyzable extensions (.cr, .glsl, .jl, .nim etc) that were listed but had no analyzer; adds ~20 that were missing but are fully supported (.mjs, .cjs, .bat, .m, .mm, .r, .sv, .svh etc). +9 tests.
- **Directory skip-list centralized into `reveal.defaults` (BACK-367)** — The set of directories to skip during directory walks was redefined, with drifting contents, in 9 modules (ast/stats/surface/grep/pack/file_checker/patches/nav_*); one walker skipped `.ruff_cache`/`htmlcov` while another descended into it. A single canonical `SKIP_DIRECTORIES` superset now lives in `reveal.defaults` and every site aliases to it; M104 (BACK-366) guards against reintroducing a scattered literal. Net behavior change: narrower sites (notably `--grep`) now uniformly skip the full dependency/build/cache set.
- **`claude/adapter.py` split into focused modules (BACK-363)** — Extracted `schema.py` (all `_SCHEMA_*` constants, 261 lines) and `handlers/post_process.py` (all `_post_process_*` functions + `_slice_list`, 157 lines). `adapter.py` reduced from 1,383 → 1,011 lines (−27%).
- **`get_file_blame` helpers extracted (BACK-361)** — Five sub-concerns extracted from a 137-line cx:30 zero-coverage function into independently testable helpers: `_resolve_blame_commit`, `_read_blob_lines`, `_format_blame_hunks`, `_read_blame_ignore_revs`, `_detect_noise_commits`. +17 tests.

## [0.99.1] - 2026-06-18 (session fluorescent-pigment-0618)

### Fixed
- **`claude://` bare UUID sub-routes now work (B4)** — `reveal 'claude://UUID/workflow'` previously failed ("Conversation not found") because `_parse_session_name` didn't recognise UUID format with a trailing sub-path. Added `_UUID_SESSION_RE` pattern alongside `_SESSION_NAME_RE`; UUID sub-routes now extract the UUID exactly like named sessions do.
- **`--base-path` auto-detects `.claude` home directory (B1/B2)** — Passing a `.claude` home to `--base-path` used to trigger a false-positive `history.jsonl` detection and suggested `--base-path /tmp` (nonsense). `reconfigure_base_path` now auto-detects a `.claude` home (path has `projects/` subdir) and re-roots to `projects/` automatically. The remaining error message for actual session-dir paths now explicitly names `REVEAL_CLAUDE_HOME` as the correct alternative.
- **`--section` filter works on `help://` URIs (B3)** — `reveal help://claude/full --section "Install Introspection Resources"` previously returned the full 2767-line document with no error. `_render_element` now passes `section=` from CLI args to `get_element`, and `HelpAdapter._load_static_help` filters the markdown to the requested heading range. Missing headings return a clear error dict ("Section not found") instead of silently returning everything.
- **`?role=user` query param routes to `filter_by_role` (B5)** — `reveal 'claude://session/NAME?role=user'` previously ignored the param and returned the full overview. Now routes to `filter_by_role` (matching the `/user` path-segment route) for both `user` and `assistant`.

### Tests
- **+17 tests** — `TestUUIDSessionNameParsing` (4), `TestReconfigureBasePathAutoDetect` (3), `TestRoleQueryParam` (2) in `test_claude_adapter.py`; `TestHelpAdapterSectionFilter` (6) in `test_adapter_integration.py`; updated `test_back272.py` assertion to match new error text. Full suite: 8943 passed, 22 skipped.

## [0.99.0] - 2026-06-14 (sessions risen-scepter-0614, prairie-squall-0614)

### Added
- **`claude://session/<name>/prompts` — human-typed prompts only (BACK-340)** — `/user` encodes tool-result turns as `role: user`, so a session with ~15 real prompts shows ~170 "user" messages. The new `/prompts` resource filters to messages with at least one `type: text` block, excluding pure `tool_result` wrappers. New `get_human_prompts()` in `analysis/messages.py`, dedicated `_render_claude_user_prompts` renderer, `claude_user_prompts` output type in the schema. `/user` is unchanged for backward compatibility. (risen-scepter-0614)
- **`?snippet=N` for cross-session search context (BACK-342)** — `reveal 'claude://sessions/?search=term&snippet=300'` controls the characters of context around each match (default 120, clamped 60–500). Threaded `window_chars` through `search_sessions()` → `search_sessions_for_term()` → `_extract_first_snippet()` → `_collect_block_matches()` → `_search_block()` → `_find_excerpt()`. Removed the hard 200-char cap in the cross-session renderer (within-session search renderer cap unchanged). (risen-scepter-0614)
- **`claude://session/<name>/timeline` renderer (BACK-344)** — `/timeline` was routing correctly to `get_timeline()` data (events with timestamps, tool names, content previews) but had no renderer — every call fell back to a key/value dump of the list. New `_render_claude_timeline` shows `[idx] LABEL msg=N HH:MM preview` per event with distinct formatting for `tool_call` (shows tool name), `tool_result` (shows tool name + ok/err status + preview), `thinking` (shows token estimate), `assistant_message`/`user_message` (shows content preview). (prairie-squall-0614)

### Fixed
- **claude:// session titles: skip harness XML and single-word acks (BACK-341)** — UUID-named sessions (Windows / multi-user, no `session badge`) showed titles like `<local-command-caveat>...` or `aye`. `_parse_jsonl_line_for_title` now skips candidates matching `^<[a-z]` (harness-injected XML tags: `<local-command-caveat>`, `<command-name>`, `<bash-input>`, `<bash-stdout>`) and candidates shorter than 5 chars (`aye`, `ok`). A `<` mid-sentence (`Is x < y?`) is preserved. Additionally, `_scan_jsonl_for_title` now scans assistant Bash calls for `session badge "..."` and returns it when present — the listing path is now badge-aware, matching the detail view. (risen-scepter-0614)
- **claude:// `/thinking` emitted noise for encrypted sessions (BACK-345)** — Recent Claude Code versions write thinking blocks with an empty `thinking:` field (content redacted client-side before JSONL). A 173-turn session produced 141 lines of empty dividers. Fix: if all blocks have empty content, emit one summary line ("N thinking blocks — content unavailable (encrypted)"). If some blocks have content (older pre-encryption sessions), render only non-empty blocks silently skipping empty ones. (prairie-squall-0614)
- **claude:// `/messages` undiscoverable — missing from schema elements and help (BACK-346)** — `/messages` is the best resource for reading narrative turns (assistant text only, strips tool-call-only messages) but was absent from `_SCHEMA_ELEMENTS`, `_SCHEMA_EXAMPLE_QUERIES`, and `_get_help_examples`. Added `messages` and `prompts` to `_SCHEMA_ELEMENTS` with descriptions; added `/messages` example entry to both query lists. (prairie-squall-0614)

### Tests
- **+30 tests** in `tests/test_claude_adapter_gaps.py` — `TestGetHumanPrompts` (7), `TestPromptsRoute` (3), `TestParseJsonlLineForTitleXmlSkip` (6), `TestParseJsonlLineForTitleMinLength` (5), `TestScanJsonlForTitleBadge` (4), `TestSnippetWindowParam` (5). Full suite: 8951 passed, 22 skipped. (risen-scepter-0614)
- **+18 tests** — `TestBack344TimelineRenderer` (8), `TestBack345ThinkingEmptyBlocks` (5), `TestBack346MessagesDiscoverable` (5). Full suite: 8969 passed, 22 skipped. (prairie-squall-0614)

### Known gaps (filed, not yet fixed)
- BACK-347 no sub-agent session navigation. BACK-348 listing lacks duration/message-count columns. BACK-349 no `?until=DATE` range filter. See `internal-docs/feedback/CLAUDE_ADAPTER_RESOURCE_AUDIT_2026-06-14.md`.

## [0.98.0] - 2026-06-14 (sessions bright-singularity-0613, hehacapo-0613, voltaic-leviathan-0614)

### Fixed
- **Zig: doubled function names in display** — `_build_function_signature` returned `"sin(value)"` but the display layer renders `f"{name}{signature}"`, producing `sinsin(value)`. Changed to return params only: `"(value)"` or `""` for zero-param functions. (hehacapo-0613)
- **Zig: named extraction failing** — `reveal file.zig funcname` raised an error because base `extract_element` searches Python/Go/Rust node type names, none of which match Zig's `Decl`/`FnProto` tree. Added `ZigAnalyzer.extract_element` override walking `Decl` nodes. Verified against `/opt/zig/lib/std/math.zig`. (hehacapo-0613)
- **`reveal check`/`hotspots` hang on non-Python projects — BACK-338** — Three layered defects in I002's `_find_project_root` caused the import-graph build to scan the entire filesystem when a stray ancestor `__init__.py` existed above a non-Python project. **(A)** Pass-2 `__init__.py` walk rewritten to only ascend a contiguous chain rooted at the target's own dir — a non-package directory never ascends. **(B)** Pass-1 now checks `_PROJECT_MARKERS` (`pyproject.toml`, `setup.py`, `package.json`, `go.mod`, `Cargo.toml`) before falling back to the init-chain walk. **(C)** `_i002_preload` was unconditional — now skips the import-graph build when I002 is not in the effective rule set (e.g. `--select C901`). Hardening: `_collect_raw_imports` aborts to an empty graph + logged WARNING past `REVEAL_I002_MAX_FILES` (default 20 000) — future mis-detection degrades to a logged skip, never a hang. (bright-singularity-0613 filed, hehacapo-0613 fixed)

### Tests
- **+27 tests** — `TestI002ProjectRootBACK338` (8 tests) in `test_rules.py`; Defect C + preload-signature tests in `test_file_checker.py`; Zig display and named-extraction tests in `test_zig_analyzer.py`. Full suite: 8921 passed, 22 skipped. (hehacapo-0613)

---

## [0.97.0] - 2026-05-24 (sessions onyx-spectrum-0524, roaring-tide-0524, xerothermic-maelstrom-0524)

### Added
- **`codex://` adapter — full Claude Code session explorer** — Phase 1+2+3 complete. `reveal codex://` lists all sessions with token counts and summaries; `reveal 'codex://SESSION'` shows full overview (goal, memories, pipeline, config, rules); `reveal 'codex://SESSION/messages'` browses conversation with role/token/tool breakdowns; `reveal 'codex://SESSION/tools'` summarizes tool calls with success/failure counts; `reveal 'codex://SESSION/shell'` shows all bash commands run; `reveal 'codex://SESSION/errors'` surfaces failures and retries; `reveal 'codex://SESSION/workflow'` traces task creation and completion; `reveal 'codex://SESSION/timeline'` shows conversation arc with phase detection; `reveal 'codex://SESSION/?goal'` extracts session goal; `?search=TERM` filters to sessions containing a term with contextual snippets. Adapts to Claude Code's JSONL format with graceful handling of all message types (user, assistant, tool_result, tool_use). (onyx-spectrum-0524)
- **Agent discoverability — Sprint 1-3** — `claude://` schema gains `?params`, `?last`, `?tool`, `?turns`, `?since` query parameters; `help://` decision_tree and recipes entries guide agents to the right resource for common tasks; `MCP_SETUP.md` cross-resource workflow examples; `README.md` AI agents section; `AGENT_HELP.md` codex row added. 17 new tests across claude adapter schema parity and help registry. (roaring-tide-0524)

### Fixed
- **`codex://` Path(None) crash** — `dict.get('key', default)` returns `None` (not default) when the key is present with a NULL SQLite value; `rollout_path` column is sometimes NULL, causing `Path(None)` TypeError. Fixed with explicit `None` check. (roaring-tide-0524)
- **`help://` cli_flags renderer dropping descriptions** — Sprint 1-3 changed `cli_flags` from list to dict; `_render_schema_cli_flags` was iterating dict keys, silently dropping all flag descriptions. Fixed by iterating `.items()`. (roaring-tide-0524)
- **`codex://` `grand_total` tokens using per-request delta** — `grand_total` was reading last-turn per-request usage delta instead of cumulative session total. Added `get_grand_total_tokens()` to `analysis/messages.py`. (roaring-tide-0524)
- **`codex://` `tokens_used == 0` falsy guard** — `tokens_used or jsonl_total` silently replaced a legitimate `0` with the JSONL total. Changed to `is not None` guard. (roaring-tide-0524)
- **`codex://` content search false positives** — sessions where the search term appeared only in tool payloads (not user/agent turns) were included in results with empty snippet lists. Fixed by only appending sessions with at least one snippet. (roaring-tide-0524)

### Chore
- 7 mypy errors fixed in new codex adapter code: `str()` casts in `overview.py`, `messages.py`, `timeline.py`; explicit `last` typing in `_parse_token_usage`; `Callable` annotation on dynamic dispatch in `adapter.py`; removed dead `# type: ignore` in `handlers/system.py`. (roaring-tide-0524)

### Tests
- 13 regression tests added in `tests/adapters/test_codex_adapter.py`: `TestRegressionNullRolloutPath`, `TestRegressionContentSearchFalsePositive`, `TestRegressionGrandTotalCumulative`, `TestRegressionTokensUsedZero`, `TestRegressionCliFlags`, and 8 more covering schema parity and edge cases. (roaring-tide-0524)

---

## [0.96.1] - 2026-05-24 (session crackling-current-0524)

### Fixed
- **`--type <filetype>` on a directory now filters files instead of silently returning zero results** (crackling-current-0524) — `reveal . --type markdown` (and `--type python`, `--type yaml`, etc.) routed to the AST query handler (`ast://.?type=markdown`), which found no AST nodes of that name and returned 0 results with no error. Root cause: `_handle_directory_path` in `routing/file.py` unconditionally treated `--type` as an AST node-type filter even when the value was a file-format name. Fix: known file-type names (`markdown`→`.md,.markdown`, `python`→`.py`, `yaml`→`.yaml,.yml`, etc.) are translated to extension filters and applied to the directory display. Unknown values (AST node types like `class`, `function`) still route to the AST handler as before. Combination `--name Foo --type function` also continues to work — `--name` presence always triggers AST routing.

---

## [0.96.0] - 2026-05-24 (sessions invisible-sun-0524, distant-pulsar-0523, dipuhi-0523, twinkling-galaxy-0524, masuruko-0524)

### Added
- **`reveal check --profile NAME` — named rule presets** (invisible-sun-0524) — new `reveal/rules/profiles.py` with three built-in profiles: `maintenance` (complexity, duplication, structure rules), `security` (S001 secrets + link validity), `ci-strict` (all rules, strict thresholds). `--profile NAME` arg on `reveal check` resolves to `select`/`ignore` before running; explicit `--select`/`--ignore` take precedence. `reveal --profiles` lists all profiles with rule sets. `profiles:` key added to `.reveal.yaml` CONFIG_SCHEMA for project-defined presets.
- **S001 — hardcoded secrets rule** (invisible-sun-0524 / 6a845a1) — detects high-entropy strings and secret-named assignments in `.py`, `.env`, `.yaml`, `.toml`. Patterns: `sk-proj-`, `ghp_`, `AKIA*` key prefixes plus variable names matching `password`, `secret`, `api_key`, `token`, `private_key`. Opt-in by default (not in standard `reveal check` run); enable via `--select S001` or `--profile security`. Tests at `tests/test_rules.py::TestS001HardcodedSecrets`.
- **V025 — relationship drift detection** (distant-pulsar-0523) — `reveal:// --check` now fires V025 when any registered public adapter is absent from the `help://relationships` clusters map. Catches relationship-map drift automatically; previously required manual audits. `test_all_adapters_in_relationships` fixed to exclude `_INTERNAL_ADAPTERS` (was failing in full suite when demo adapter got registered).
- **`reveal surface --top N`** (distant-pulsar-0523) — limits entries shown per category with a truncation hint (e.g. "... and 12 more entry points").

### Fixed
- **PHP `calls://` cross-file call graph** (invisible-sun-0524) — two fixes: (1) `_get_callee_name` in `treesitter.py` now handles `member_call_expression` (`$obj->method()` → `$obj->method`) and `object_creation_expression` (`new ClassName()` → `new ClassName`); (2) `_index_callee` in `calls/index.py` splits on `->` as well as `.` so PHP method callers index under the bare method name. Cross-file `calls://src/?target=validate` now finds `$this->validate()` callers.
- **`reveal --rules` hid opt-in/disabled rules** (invisible-sun-0524) — `list_rules()` now returns all rules including `enabled=False` ones. `handle_rules_list` renders disabled rules with `○` status icon and `[opt-in]` tag; total line updated to `N rules (M opt-in, enable via --select <code>)`.
- **I002 false positives: 143 → 0** (twinkling-galaxy-0524) — `_resolve_graph_dependencies` in `I002.py` now skips both `is_type_checking` and `is_in_function` imports when building the cycle graph. Root causes: `if TYPE_CHECKING: import pygit2` in `git/files.py` was treated as a top-level edge generating cycles against all runtime deferred imports; deferred import inside `_get_nginx_analyzer_class()` created a false `registry → analyzers → registry` cycle (38 reports alone). `ImportStatement.is_in_function` field added to `reveal/analyzers/imports/types.py`.
- **I005 false positive — `if TYPE_CHECKING:` imports flagged as "first seen"** (twinkling-galaxy-0524) — `I005.py:check` now uses `extractor.extract_imports()` for on-disk Python files, skipping `is_type_checking` imports when building the first-seen set. Previously `if TYPE_CHECKING: import pygit2` at line 12 was "first seen", flagging all runtime deferred `import pygit2` at lines 22/126/223/418 as duplicates.
- **L001 resolves directory links to index file** (314b605) — `reveal/rules/links/L001.py` now resolves `[text](some/dir/)` and `[text](some/dir)` to `some/dir/index.md`/`README.md` before checking existence. Eliminates false positives on directory-relative links that resolve correctly in rendered docs.
- **L003 ignores local-file citations** (314b605) — L003 (external link rot) no longer fires on `[text](./local-file.md)` or `[text](../relative/path.md)` — local paths are always valid from a lint perspective.
- **Removed false `--show-secrets` guidance from env adapter** (60e6767) — `ENV_ADAPTER_GUIDE.md` "Show Secrets (Programmatic Only)" section removed; the programmatic `show_secrets=True` flag does not exist in the CLI. Replaced with "Audit Sensitive Variable Exposure" section clarifying redaction is enforced at all output layers.
- **`help://quick` carried dead `--pattern` flag** (dipuhi-0523) — removed from `help://quick` and replaced with a `patches://` example. Smoke test `test_command_flags_are_recognized_by_cli` added to `TestHelpQuick` — extracts all `--flags` from the quick-ref and asserts each is in the live argparse parser (catches future drift).
- **`hotspots`, `overview`, `testability` timeout on large codebases** (dipuhi-0523) — three root causes: (1) `find_analyzable_files` scanned gitignored dirs (`htmlcov/` alone was 730/1473 files on reveal's own tree); (2) `_collect_filtered_stats` was serial — parallelised with `ProcessPoolExecutor` (8 workers); (3) `testability` had O(N²) `_target_matches_profile` calls (3.4M on reveal's tree) each calling `Path.resolve()`. Fixes: gitignore-aware pruning, parallelism, `@lru_cache` on four path helpers. Results: `hotspots` 74s→10.5s; `testability` 3min→9s; `overview` from timeout to 21s wall.

### Chore
- **17 unused imports removed** (twinkling-galaxy-0524) — dogfood `reveal check` found stale typing generics (`Tuple`, `Optional`, `List`), unused stdlib (`os`, `sys`, `Path`), and dead module-level imports in `claude/adapter.py`. One real `import re` inside a function body removed from `git/files.py`.

### Tests
- 9 new regression tests for TYPE_CHECKING and function-body import handling: 3 in `test_imports.py` (extractor `is_in_function`/`is_type_checking` flag detection), 3 in `test_rules.py` (I002 cycle suppression), 3 in `test_I005.py` (real-file TYPE_CHECKING suppression). (twinkling-galaxy-0524)
- MCP guide tool count auto-validated: `test_tool_count_matches_guide` in `TestMCPServerIntegration` parses the first `N tools` phrase in `MCP_SETUP.md` and asserts it matches `len(mcp._tool_manager._tools)`. (invisible-sun-0524)

---

## [0.95.0] - 2026-05-22 (sessions lightning-sphinx-0522, floating-cluster-0522)

### Changed
- **tree-sitter-language-pack 1.x migration** (lightning-sphinx-0522) — pin lifted from `<1.0.0` to `>=1.8.1`. 1.x is a Rust/PyO3 rewrite that removed `node.children`, `node.prev_sibling`/`.next_sibling`, `node.text`, and node equality; turned properties (`type`, `start_byte`, `parent`, `is_named`, `child_count`, `root_node`) into methods. Migrated 28 production files (`treesitter.py`, `complexity.py`, all 11 tree-sitter analyzers, all 4 import analyzers, all 7 ast adapters, plus `file_handler.py`, `nav_handlers.py`, `cli/introspection.py`, `display/element.py`). Three helpers (`node_children`, `node_prev_sibling`, `node_next_sibling`) consolidated in `reveal/core/treesitter_compat.py` — `_prev_sibling`/`_next_sibling` walk parent children by `start_byte()` since 1.x node equality is unreliable. Gains: 305 languages (was ~165), single `abi3` wheel covering Python 3.10–3.14+. **Breaking**: Linux glibc floor is now `manylinux_2_34` (Ubuntu 22.04+, Debian 12+); Alpine/musl and Ubuntu 20.04/Debian 11 no longer supported. Two new regression tests: `tests/test_treesitter_compat.py` (14 tests against real 1.x nodes) and `tests/test_no_tree_sitter_0x_api_leak.py` (greps production tree for 0.x API patterns).

### Fixed
- **Markdown inline parser silently disabled on all files** (floating-cluster-0522) — `MarkdownAnalyzer.__init__` called `inline_parser.parse(self.content.encode('utf-8'))`, passing `bytes` to the 1.x parser which expects `str`. The resulting `TypeError` was swallowed by `except Exception`, leaving `self.inline_tree = None` for every markdown file. All link and inline-code extraction fell back to regex with no error signal. Fix: `inline_parser.parse(self.content)`.
- **Python `TYPE_CHECKING` import detection always returned `False`** (floating-cluster-0522) — `_is_inside_type_checking` called `_get_node_text_from_tree(node, current)` where `current` is a raw tree-sitter node. The 1.x migration correctly removed the `node.text.decode('utf-8')` fallback (gone in 1.x) but left no replacement — `hasattr(current, '_get_node_text')` is always `False`, so the function returned `""` and `'TYPE_CHECKING' in ""` was always `False`. Every `if TYPE_CHECKING:` block's imports were tagged `is_type_checking=False`. Fix: pass `analyzer` through to `_is_inside_type_checking` so `_get_node_text_from_tree` can use `analyzer._get_node_text(node)`.
- **`test_no_tree_sitter_0x_api_leak.py` missed `parser.parse(bytes)` regressions** (floating-cluster-0522) — the leak test greps for 0.x attribute-access patterns but did not check for `parser.parse(bytes)`, which is how the markdown bug escaped it. Added pattern `\.parse\(\s*\S+\.encode\(` to catch future regressions.

---

## [0.94.0] - 2026-05-22 (sessions pokawuko-0522, celestial-force-0522)

### Added
- **`reveal testability` — per-target patch pressure joined with production fan-out** (pokawuko-0522) — new `patches://` adapter and `reveal testability` subcommand. Scans Python tests for `mock.patch`/`monkeypatch` targets, groups by patched symbol, joins with `calls://` boundary data so each pressure target is annotated with its production caller count. Surfaces seams that look like single boundaries in tests but are actually fan-out hubs in production. Schema + URI: `patches://tests?group=target`; CLI: `reveal testability`. 10 new tests in `tests/test_testability.py`.
- **`patches://` suppresses sys.stdout/sys.stderr by default** (pokawuko-0522) — when scanning real test suites, `sys.stdout`/`sys.stderr`/`sys.stdin`/`builtins.print`/`builtins.input` dominated the top of the pressure list (94 patches in reveal's own suite — pure noise). `_SUPPRESSED_TARGETS` frozenset hides these by default; opt back in with `patches://tests?suppress=false`. Renderer prints a "Suppressed N targets" note. Fixes a subtle `False or 'true'` short-circuit bug in query-param bool parsing along the way.
- **Frontmatter-driven help metadata** (celestial-force-0522) — `help_topic`, `help_description`, `help_category`, `help_token_estimate` fields read from each guide's YAML frontmatter via `_read_help_frontmatter`. Replaces three parallel Python dicts in `reveal/rendering/adapters/help.py` (`descriptions`, `GUIDE_CATEGORIES`, `TOKEN_ESTIMATES`) — these are deleted. New `GuideEntry` dataclass in `reveal/adapters/help.py`; `_discover_and_merge_guides` returns `Dict[str, GuideEntry]` instead of `Dict[str, str]`. STATIC_HELP is now a routing/alias table only; metadata lives with the documents it describes (reveal eating its own dogfood). Five new enforcement tests in `tests/test_help_registry.py::TestHelpFrontmatterMetadata` turn the previous silent fallback ("Static guide") into structural failures.

### Changed
- **`help://` index entry for `anti-patterns` removed** (celestial-force-0522) — `anti-patterns` was an alias to `AGENT_HELP.md` that appeared in the Best Practices section of the help index. Under one-file-one-canonical-topic, AGENT_HELP.md is canonical for `agent` (ai_guides) — `anti-patterns` remains reachable via direct access (`reveal help://anti-patterns`) but no longer double-lists under Best Practices. To restore visibility, extract the anti-patterns content into its own file.

---

## [0.93.0] - 2026-05-19 (sessions burning-comet-0518, astral-void-0519, fiery-hammer-0519, kiyemesu-0519)

### Added
- **`--name PATTERN` — canonical name for the structural name filter** (BACK-310) — `--search` renamed to `--name`; `--search` remains a silent backwards-compat alias (argparse-native, zero stderr noise). `--name` aligns with reveal's noun-based file-flag convention (`--links`, `--frontmatter`, `--code`, `--section`) and eliminates confusion with `--grep` (text search). All `args.search` callsites updated to `args.name`; `cli/defaults.py` updated; docs updated throughout with `--name` as primary spelling. 5 new alias-parity tests in `tests/test_convenience_flags.py`. See `internal-docs/planning/SEARCH_VS_GREP_FLAG_DESIGN_2026-05-19.md`.
- **`--grep PATTERN` — universal text search with structural context** (BACK-309) — new `reveal/grep_handler.py` (~210 lines). Hits grouped by enclosing element: markdown → nearest preceding heading; code (Python/JS/etc) → enclosing function or class; flat/unknown → bare line numbers. Directory mode (`reveal src/ --grep TERM`) groups by file then element. `--ignore-case` / `-i` for case-insensitive match. `--format json` wired through. Module-level hits (imports, top-of-file code) sort by line position rather than bucketing at end. Wired into `cli/routing/file.py` before existing AST-query routing; `cli/defaults.py` extended with `grep=None, ignore_case=False`. 17 new tests in `tests/test_grep_handler.py`. Closes the long-standing "I want text search with structure" gap that previously forced agents out to shell grep. See `internal-docs/planning/SEARCH_VS_GREP_FLAG_DESIGN_2026-05-19.md`.

### Fixed
- **`ast://` reversed operators silently returned 0 results** (BACK-311) — `>=/<=` written as `=>/=<` or `=>=/=<=` produced 0 hits with no error. Fix: `utils/query_parser.py` `_try_parse_two_char_operators` and `_try_parse_single_char_operators` normalize reversed forms to canonical `>=`/`<=` before comparison. 6 new tests in `TestReversedOperatorNormalization`.
- **`reveal review` printed nothing for ~30s then exited silently** (BACK-312) — no feedback during the three slow phases (imports graph, complexity scan, quality lint) made it appear hung. Fix: `cli/commands/review.py::run_review` now prints a stderr progress header before each phase (e.g. `-- [1/3] building imports graph...`).
- **Gitignore directory-trailing-slash patterns excluded nothing** (BACK-313) — `should_skip_file` tested `fnmatch('htmlcov/index.html', 'htmlcov/')` which always returns False. Fix: `cli/file_checker.py` strips trailing slashes from directory patterns and checks `parts[0]` of the relative path, so `htmlcov/`, `dist/`, `.benchmarks/` all correctly exclude their entire trees. 9 new tests in `TestShouldSkipFile`.
- **Hotspot test-coverage heuristic missed `_leading_underscore` functions and `Test*` class names** (BACK-314) — `_build_test_name_index` in `cli/commands/hotspots.py` now (1) extracts bare names from `Test*` class names via `_camel_to_snake` (`TestClassifyGuard → classify_guard`), (2) strips leading underscores from private functions before matching, and (3) checks reverse word-containment (`get_file_blame ← file_blame`). False-negative count on reveal's own codebase: ~15 → ~4.
- **`reveal --grep` on directories scanned `__pycache__` and binary files** (BACK-315) — `handle_grep_directory` used `rglob('*')` which descended into `__pycache__` and returned `.pyc`/`.pyo`/`.so` files, causing 7s scans and garbled output. Fix: switched to `os.walk` with explicit skip lists for `__pycache__`, `node_modules`, `.tox`, `.venv`, `.mypy_cache`, `.ruff_cache` and common binary extensions (`.pyc .pyo .pyd .so .dylib .dll .exe .bin .o .a`). Gitignore pruning also wired in. Scan time on reveal's own tree: 7.3s → 0.8s (9×).
- **`--grep` + `--name` conflict silently dropped `--name`** (BACK-316) — when both flags were given, `_handle_file_path` in `cli/routing/file.py` routed to grep and silently ignored `--name`. Fix: emits a clear stderr note explaining the conflict and which flag was used, so users aren't confused by missing structural filtering.
- **`help://` index showed `~2,000` token estimate for `anti-patterns` but it dumps 36K tokens** (BACK-317) — `TOKEN_ESTIMATES['anti-patterns']` was stale (`~2,000`); `anti-patterns` is in `_FULL_ONLY_TOPICS` so it serves all 3,959 lines of AGENT_HELP.md. Fixed to `~12,000` (same as `agent`).
- **`help://ast/full` breadcrumb dropped the `/full` suffix** (BACK-318) — `_load_static_help` stored `topic='ast'` regardless of whether `/full` was the request, so the breadcrumb printed "Access: reveal help://ast" even when the full guide was served. Fix: `get_element` in `adapters/help.py` patches `result['topic']` to `'adapter_name/full'` before returning.
- **`nav` topic accessible but invisible — not listed in `help://` index** (BACK-319) — `GUIDE_CATEGORIES` covered only 15 of 87 accessible `help://` topics. The nav guide (`--outline`, `--boundary`, `--varflow`, `--sideeffects`) was accessible via `reveal help://nav` but undiscoverable from the index. Fixed: added `nav` to `feature_guides`, added description to `_get_guide_description`, added `nav: ~2,000` to `TOKEN_ESTIMATES`.
- **`--search` 0-results hint broader and correct for non-Python files** (BACK-308) — `_suggest_reveal_type_if_variable()` in `rendering/adapters/ast.py` had two narrow guards that prevented it firing on the common confusion case: (1) `fullmatch([A-Za-z_][A-Za-z0-9_]*)` rejected hyphenated terms (`BACK-308`, `EX-12h`, version strings); (2) it always suggested `ast://file?reveal_type=TERM` — a Python-introspection tool that's nonsensical for markdown. Fix: relaxed guard to "skip complex regex patterns" (pipes/quantifiers/brackets) rather than "Python identifier only"; branched suggestion by file extension — `.py`/`.pyi` → `reveal_type`, everything else → `--grep`. Original report: internal feedback doc (2026-05-18).

### Changed
- **`--search` → `--name` rename shipped** (BACK-310) — see Added section above.
- **`--name` `--help` text clarified** — was "Search for named code elements..."; now "Filter structural output to named elements... Does NOT search text content — use --grep for that." (`--search` is a deprecated alias.) The word "search" carries strong text-search connotations for users coming from grep/ripgrep/Google; the new wording is explicit about the structural-filter semantics.
- **`AGENT_HELP.md` updated** — "Search within a single file" task adds a `--grep` block with side-by-side comparison; "Work with Markdown documentation" task adds a single-file `--grep` example alongside the directory-scoped `body-contains` URI form; "When reveal Won't Help" softened from "text search across many files" to "hundreds of files at scale"; "When to Use grep/find" section now leads with `reveal --grep` (in-tool, structural context) and relegates shell grep to large-scale / binary / piping use cases.
- **`UX_GUIDE.md` updated** — Flag-to-Param table gains a `--grep` row (no URI equivalent); "`--search` vs `?name~=`" section now contrasts `--search` vs `--grep` with a comparison table.


---


## [0.92.0] - 2026-05-13 (sessions cukite-0512, garnet-palette-0513, peaceful-whirlwind-0513, desert-ice-0513)

### Added
- **Output Contract version policy doc** (BACK-305) — `docs/development/CONTRACT_VERSIONS.md` documents when to use `'1.0'` vs `'1.1'`, ResultBuilder auto-population semantics, parse_mode values, confidence bands, and field-add rules.
- **Capability metadata in `calls://` results** (BACK-307) — Every `calls://` v1.1 response now includes `meta: {parse_mode: 'tree_sitter_full', confidence: 0.85, warnings: [...]}` listing the four universal static-analysis limitations (dynamic dispatch, MRO, importlib, eval/exec). Agents can decide whether to act on call-graph results or escalate.

### Fixed
- **`ast` ↔ `calls` mutual import cycle broken** (BACK-299) — `ast/adapter.py` imported `PYTHON_BUILTINS` from `calls/index.py` via a deferred function-body import; `calls/index.py` already imported from `ast/analysis.py`. Fix: moved `PYTHON_BUILTINS` definition to `ast/analysis.py` (the shared analysis module). Both adapters now import it from the same neutral location; no cross-package cycle.

### Refactored
- **`reveal/nav_handlers.py` extracted from `file_handler.py`** (BACK-306) — All 13 `_nav_*` handler implementations, `_NavCtx`, `_NAV_DISPATCH` table, and nav-flag helpers moved to a focused 314-line module. `file_handler.py` reduced from 625 → 352 lines, now focused on file routing/orchestration only. Nav symbols re-exported from `file_handler.py` for test backward compat.
- **`find_callees_recursive` decomposed** (BACK-304) — `calls/index.py`'s 91-line BFS function (cx:27) split into `_build_forward_index()` (forward call index construction) and `_collect_level_entries()` (one BFS level with aliasing/dedup). The coordinator is now a clean 35-line BFS loop with cx:12.
- **`_handle_if` decomposed** (BACK-303) — `nav_narrow.py`'s 113-line type-narrowing state machine (cx:33) split: the 50-line elif/else chain walker extracted into `_walk_alternatives()`. `_handle_if` now <50 lines focused on guard classification and the if-body walk; cx dropped below 10.
- **`adapters/base.py` split into factory + registry + ABC** (BACK-301) — 598-line file (fan-in 27, 5 responsibilities) split into `adapters/factory.py` (constructor try-chain), `adapters/registry.py` (scheme registries + plugin discovery), and `adapters/base.py` (ResourceAdapter ABC only, ~250L). All existing importers unchanged via re-exports in `base.py`.
- **`_dispatch_nav` helpers extracted** (BACK-300) — Inline `--scope` and `--around` handler blocks and func_node resolution logic extracted into `_nav_scope`, `_nav_around`, and `_resolve_func_node`. `_dispatch_nav` reduced from 116 lines to ~35 lines of pure coordination.
- **`mcp_server.py` kernel cleanup** (BACK-296, BACK-297, BACK-298) — three structural fixes:
  - `_default_args` (104 lines, 93 CLI flag defaults) extracted from `mcp_server.py` into `reveal/cli/defaults.py`; MCP server now imports it. Every CLI flag definition lives in one place.
  - `reveal_pack` rendering logic (file-tier grouping, content section assembly) moved from `mcp_server.py` into `cli/commands/pack.py` as `_format_pack_result` + `_format_file_line`. `reveal_pack` reduced from 117 lines / cx:43 to ~25 lines of pure orchestration. `mcp_server.py` overall: 593 → 430 lines.
  - `import stringzilla as sz` deferred import inside `utils/parallel.py:_scan_one` replaced with the module-level `_sz` alias already imported in the `try/except ImportError` guard (B005 fix).

---

## [0.91.3] - 2026-05-10 (sessions burning-asteroid-0510, swift-massacre-0510)

### Added
- **`--search` zero-results hint for variables/constants** — when `reveal file.py --search "CONSTANT_NAME"` finds nothing and the term exists in the file as a plain identifier, emits a contextual hint: `For variables and constants: reveal 'ast://file?reveal_type=TERM'`. Silent for complex regex patterns and absent terms. `--search` help text updated to name the limitation explicitly. (BACK-294, burning-asteroid-0510)

### Fixed
- **`--search` and `--type` on directories were silently ignored** — `reveal src/ --search "MyClass"` showed the directory tree instead of searching across files. Now routes to `ast://` when `--search` or `--type` is present on a directory target. `--sort` alone still shows the directory tree. (swift-massacre-0510)
- **`import re` moved to module level** in `rendering/adapters/ast.py` — was inside two function bodies (I005 duplicate + I006 inline import regression from BACK-294 commit). (swift-massacre-0510)
- **Unused `Optional` import removed** from `adapters/ast/nav_dict_heatmap.py`. (swift-massacre-0510)

## [0.91.2] - 2026-05-06 (sessions enchanted-thunder-0506, mortal-oracle-0506, fierce-deity-0506)

### Added
- **Two new task patterns in `AGENT_HELP.md`** — *Inspect environment variables (`env://`)* and *Surface architectural seams (ABCs, Protocols, TypedDicts, dataclasses)*. Closes coverage gaps where `env://` had zero AGENT_HELP mentions and `contracts` had a Subcommands Reference row but no recipe. (BACK-293, mortal-oracle-0506)
- **Subcommand + adapter coverage sweep across `--help` and `AGENT_HELP.md`** — every subcommand and adapter that ships in 0.91.x is now discoverable from the help surfaces; previously several were under-documented or missing entirely. (BACK-292, enchanted-thunder-0506)

### Changed
- **Help-surface boundaries sharpened** — `--help` (humans at a terminal), `--agent-help` (agents loading 12K-token context once), and `help://<topic>` (progressive per-topic) now have explicit non-overlapping audience statements in `AGENT_HELP.md`'s "About This Guide" and "Agent Introspection" sections. (BACK-293, mortal-oracle-0506)
- **OSS hygiene — second-pass scrub of internal references in shipped surfaces** — Internal project-name mentions removed from `reveal/adapters/claude/analysis/messages.py` docstring and `ADAPTER_AUTHORING_GUIDE.md` example tree; internal domains (`*.mytia.net`, `tia-proxy`, `tia-security-headers`) and customer names replaced with generic `example.com`/`acme` placeholders across `nginx://` adapter docstrings and examples, `autossl://` help-data YAML, `nginx://` help-data YAML, `NGINX_GUIDE.md`, `LETSENCRYPT_ADAPTER_GUIDE.md`, `dns.py` real-world-use comment, and `N006.py` rule docstring. CHANGELOG/ROADMAP history mentions retained. (fierce-deity-0506)
- **Doc-quality findings cleared from `reveal check reveal/docs/`** — RECIPES.md broken anchor (`Spreadsheet & BI` → `Spreadsheet and BI`), NAV_GUIDE.md missing front matter, internal-docs dead pointer in `ADAPTER_AUTHORING_GUIDE.md`, and 5 × L005 low-cross-reference-density warnings (BENCHMARKS, CI_RECIPES, MCP_SETUP, SUBCOMMANDS_GUIDE, UX_GUIDE) all resolved by adding proper `[text](path/file.md)` See Also sections. (fierce-deity-0506)

### Removed
- **`--agent-help-full` flag** — was a no-op alias of `--agent-help` with actively misleading argparse text ("brief" vs "comprehensive"; `diff` returned 0). Removed end-to-end across 13 files including 3 obsolete tests. (BACK-293, mortal-oracle-0506)

## [0.91.1] - 2026-05-06 (sessions thunderous-fusion-0503, fluorescent-aurora-0505, seismic-viper-0505, descending-radiation-0506)

### Added
- **Probe-parity P0 + PHP/Python side-effects taxonomy** — initial side-effects classifier with receiver-based taxonomy (`db`, `http`, `fs`, `cache`, `queue`) covering Python and PHP. Foundation for nav probe parity work. (3d38c25)
- **`engine` receiver in universal `_RECEIVER_TAXONOMY` `db` list** — SQLAlchemy is the dominant Python ORM; `engine.execute`, `engine.connect` now classify as db. Non-final-segment guards (`template_engine.render`, `rules_engine.evaluate`) verified. (BACK-290, descending-radiation-0506)

### Fixed
- **`nav_effects.classify_call` segment-boundary matching** — receiver classification now compares full segments instead of substrings, eliminating false matches on names that happen to contain a taxonomy keyword. (BACK-283, thunderous-fusion-0503)
- **PHP `range_calls` detects `new X()` and `$var->method()`** — instantiation calls and member-call expressions on variables now register; previously only static and global calls were caught. (BACK-284, thunderous-fusion-0503)
- **Receiver-segment classification + BACK-286 false-positive cleanup** — improved receiver heuristics; removed taxonomy entries that produced false positives in real-world repos. (BACK-285a/BACK-286, fluorescent-aurora-0505)

### Changed
- **OSS hygiene — TIA-internal jargon scrubbed from shipped docs** — `--validate-schema beth` → `session` across `SCHEMA_VALIDATION_HELP.md` (~25 sites; code-level alias retained for back-compat); `PROBE_PARITY_GAPS.md` moved to internal-docs (un-packaged); doc claim that `beth_topics` was required corrected to `topics` (matches schema); project-specific examples in `RECIPES.md` and `AUTOSSL_ADAPTER_GUIDE.md` neutralized. (BACK-288, descending-radiation-0506)
- **Test fixtures scrubbed of personal-project names and hardcoded developer home paths** — 9 files; one always-skipped contributor-hostile test removed (equivalent coverage exists). (BACK-289, descending-radiation-0506)

## [0.91.0] - 2026-05-05 (sessions ionic-throne-0505, dafaso-0505)

### Fixed
- **YAML/JSON analyzer — multibyte UTF-8 characters corrupted subsequent key names** — tree-sitter returns byte offsets; slicing a Python `str` with byte offsets mangles names after any multibyte value (e.g. em-dash). `_get_key_info` now uses `_get_node_text()` instead of direct byte-slice. Same fix applied to `JsonAnalyzer`.

### Added
- **`git://` `?content~=string` pickaxe search in history** — scans `+`/`-` diff lines only (not context lines); works on file-scoped `?type=history` and repo-wide overview. Wired through `get_file_history`, `get_commit_history`, `get_recent_commits`. (BACK-279)
- **`git://` `?no_merges=1` filter** — excludes merge commits (`len(parents) > 1`) from all history paths. (BACK-280)
- **`git://` blame auto-ignore noise commits** — two layers: (1) honors `.git-blame-ignore-revs` if present in workdir; (2) heuristic — commit message matches noise pattern (`normalize|whitespace|format|prettier|black|...`) AND owns >50% of hunks. Each ignored entry tagged with `source` (`auto-detect`, `ignore-revs`, `explicit`). Renderer shows "Auto-ignored" section with source label + `?ignore=off` escape hatch. `?ignore=off` disables all auto-ignore and returns raw blame. (BACK-281)
- **`git://` `?element=L128-L162` line-range blame** — targets an explicit line range without a named-element lookup; analyzer is bypassed entirely. Accepts uppercase `L` or lowercase `l`; swapped range is auto-normalized. When a named `?element=` lookup fails on a file with no functions or classes (procedural file), stderr emits a clear warning suggesting the `L<start>-L<end>` form. (BACK-282)

## [0.90.1] - 2026-05-01 (sessions ancient-quasar-0501, coral-hue-0501, blazing-squall-0501)

### Added
- **`REVEAL_CLAUDE_BASE_PATH` env var** — persistent default for `--base-path`. Set once in your shell profile; `generic_adapter_handler` uses it when `--base-path` is absent. CLI flag still takes precedence. Reuses `reconfigure_base_path()` validation (session-dir check). 6 new tests. (BACK-272)
- **`claude://` path aliases for query-routed views** — `/errors`, `/summary`, `/timeline`, `/tokens` now work as path aliases for `?errors`, `?summary`, `?timeline`, `?tokens`. Both forms return identical results. `_route_by_resource` updated; schema reflects all alias paths. 9 new tests. (BACK-270)

### Fixed
- **`claude://` truncation bug #3 — `_format_tool_params` ignored `--verbose` and `--max-snippet-chars`** — Bash commands were always cut at 120 chars and Agent prompts at 100, regardless of display settings. `_format_tool_params` now accepts `max_chars: Optional[int] = 120`; `None` = no truncation (verbose), int = truncate at that length. `_render_raw_block` passes its `max_chars` through on `tool_use` blocks. 8 new tests. (BACK-263)
- **`claude://` thinking blocks always truncated at 200 chars** — `_render_raw_block`'s `thinking` branch hardcoded `[:200]` regardless of `max_chars`. Now respects the same `max_chars` param used for `tool_result` blocks. Verbose mode shows full thinking content. 6 new tests. (BACK-268)
- **`claude://SESSION-NAME/sub-path` failed without `session/` prefix** — omitting `session/` when a sub-path was present (e.g. `claude://ancient-quasar-0501/message/5`) mangled `session_name` to include the sub-path, causing `_find_conversation` to return `None`. `_parse_session_name` now detects the adjective-noun-MMDD session pattern and extracts only the session name, leaving sub-path routing intact. 5 new tests. (BACK-265)
- **`?last=N` ignored N and always returned 1 turn** — `_route_by_query` checked `'last' in self.query_params` without reading the value, so `?last=3` returned 1 turn instead of 3. Now reads the integer value when present; bare `?last` (no `=N`) still means 1. 3 new tests. (BACK-266)
- **Cross-session search results missing message index** — `_extract_first_snippet` now tracks `message_index` (0-based, counting all valid JSON lines). Renderer shows `→ claude://session/NAME/message/N` jump target on every match so agents can navigate directly to the hit. 8 new tests. (BACK-267)
- **`--base-path` set to a session directory silently failed** — `reconfigure_base_path` now detects `.jsonl` files at the root of the given path and raises `ValueError` with hint: "Try the parent directory instead: `--base-path <parent>`". `uri.py` catches the error and prints it cleanly to stderr before exiting 1. 4 new tests. (BACK-269)
- **`?tools=Bash,Read` comma-separated filter not supported** — `get_tool_calls` now parses comma-separated tool names; `_handle_composite_query` likewise. Multi-tool results include a `tool` field per call identifying which tool matched; single-tool mode is unchanged. 9 new tests. (BACK-271)

## [0.90.0] - 2026-04-30 (sessions savage-hunter-0426, fated-sword-0426, strong-scepter-0426, mighty-earth-0430, gapomiki-0430)

### Added
- **Adapter plugin discovery** — `discover_adapter_plugins(cwd=None)` in `adapters/base.py` scans `<cwd>/.reveal/adapters/` and `~/.reveal/adapters/` for package directories and imports them lazily on first `get_adapter_class()` call. Mirrors the analyzer plugin system (BACK-247) for the URI adapter side. Plugin adapters use `from reveal.adapters.base import register_adapter` (absolute import) rather than relative imports. `_reset_adapter_plugin_discovery()` exported for test isolation. 9 tests. (BACK-256)
- **`trades://` adapter** — structured view of a trading-bot SQLite database. Trade listing, outcome heatmap by signal × session, gate fire frequency from `gates_fired` JSON column, P&L percentiles, TP policy matrix, winning/losing cohort A/B pairs. (savage-hunter-0426 / heroic-hydra-0426)
- **`signals://` adapter** — static AST analysis of trading-bot signal gate architecture. Discovers all signal classes, extracts gate map (25 gates across 9 signals), default on/off per signal, param keys, function attribution. Modes: inventory, cross-gate map (`?gates`), per-signal detail, cross-signal filter (`?gate=X`). (savage-hunter-0426)
- **`git://` `?type=diff` — commit diff view** — `reveal 'git://file.py@abc1234?type=diff'` shows the unified diff of that commit vs its parent, with a structural summary (functions added/removed/modified) before the raw diff. `?context=N` controls diff context lines (default 3). `?element=func_name` scopes the diff to hunks that touch the named element. (BACK-GIT-3, mighty-earth-0430)
- **`git://file@ref` — structured view instead of raw dump** — `reveal git://file.py@abc1234` now runs the reveal analyzer on the blob content and returns the structural view (functions, classes, size). Pass `?raw=1` to get the previous raw content dump. (BACK-GIT-4, mighty-earth-0430)
- **`git://` `?type=history&element=func_name` — element-scoped history** — `reveal 'git://file.py?type=history&element=process_payment'` shows only commits that actually changed the named element, not all commits that touched the file. `commit_touches_element()` gates each commit by diffing element content at that commit vs its parent via temp-file + analyzer. Default limit 20; use `?limit=N`. (BACK-GIT-5, gapomiki-0430)
- **`git://` `?ignore=sha1,sha2` — noise-commit blame suppression** — `reveal 'git://file.py?type=blame&ignore=69b0093,f5fcac0'` strips mass-formatting commits from blame output. Suppressed hunks aggregate into a "Suppressed (N commits)" block above the key hunks; `result['ignored']` reports hash/message/lines per suppressed commit. Prefix matching (≥4 chars) supported. (BACK-GIT-6, gapomiki-0430)
- **`git://` date filtering documented in help** — `?date>2026-04-01`, `?date>2026-01-01&author=Name`, and `?since=YYYY-MM-DD` alias all documented in `help://git`. Date filtering already worked via `queries.py` `compare_values`; it was simply undocumented. (BACK-GIT-2, mighty-earth-0430)

### Fixed
- **`git://` blame percentage >100% on element blame** — `_apply_element_blame_filter` now stores `clipped_lines` (the intersection of each hunk with the element's line range) on each filtered hunk. Renderer uses `clipped_lines` instead of `hunk['lines']['count']` for contributor percentage. Eliminates "1274.1%" outputs when a large hunk spans the element. (BACK-GIT-1, mighty-earth-0430)

### Changed
- **`trades://` and `signals://` moved out of core** — both adapters removed from reveal core and relocated to a project-local plugin directory, where they belong. Reveal adapter count: 25 → 23. These are the first real-world use of the new plugin system.

### Refactored
- **`claude/adapter.py` handler split** — 12 resource handler methods extracted from the 2133-line monolith into `handlers/sessions.py`, `handlers/system.py`, and `handlers/workspace.py`. `adapter.py` reduced to 1248 lines of routing + thin wrappers. Class interface preserved via `staticmethod` aliases for zero test changes. (BACK-241, strong-scepter-0426)

## [0.89.0] - 2026-04-26 (session heroic-hydra-0426)

### Fixed
- **`reveal hotspots` test coverage false negatives** — functions in files covered by `test_<module>.py` (e.g. `test_liquidity_sweep.py`) now show ✅ instead of ⚪ even when no `test_<func>` function exists. `_build_test_name_index` now adds module names from test file names; `_render_function_hotspots` and `run_hotspots` fall back to module name check. 5 new tests. (BACK-253)
- **`reveal pack --architecture` Architecture Hint** — section renamed from "Architecture Brief" to "Architecture Hint"; entry point threshold lowered from `priority ≥ 10` to `≥ 8` (includes focus-matched files); "Top files" fallback added when neither entry points nor core abstractions qualify. 4 new tests. (BACK-255)

## [0.88.0] - 2026-04-26 (session fikirazi-0426)

### Fixed
- **`reveal surface` env-var false positives** — `_is_env_access()` was matching every dict `.get()` call (`trade.get`, `md.get`, etc.) as an env var read. Replaced 9-line pattern loop with 1-line membership test. 278/297 false positives on a trading-bot codebase eliminated. 8 new tests. (BACK-250)
- **`reveal trace --format json`** — trace was the only subcommand using `--json` instead of `--format {text,json}`. `reveal trace ... --format json` previously failed with `unrecognized arguments`. Parser, tests, SUBCOMMANDS_GUIDE, and AGENT_HELP all updated. (BACK-251)
- **`reveal architecture` Next Commands use absolute paths** — generated follow-up commands used `os.path.relpath(path, cwd)`, producing broken paths like `../home/user/.../file.py` when called from a different directory. All 5 templates now use `str(path.resolve())`. (BACK-252)
- **`reveal trace --from <unknown>` now errors** — previously silently produced `Resolved: 0` output when the named function didn't exist in the project. Now prints an actionable error to stderr and exits non-zero. (BACK-254)

## [0.87.0] - 2026-04-26 (sessions quantum-overlord-0425, divine-shrine-0426)

### Added
- **Plugin auto-discovery** — drop a `*_analyzer.py` containing a `@register`-decorated `FileAnalyzer` subclass into `.reveal/analyzers/` (project-local) or `~/.reveal/plugins/` (user-global) and it's live on the next `reveal` invocation with zero registration boilerplate. Discovery fires once per process, lazily on first `get_analyzer()` call. Bad plugin files emit a warning and are skipped without crashing. `discover_plugins(cwd=...)` and `_reset_plugin_discovery()` are exported for test isolation. (BACK-247)
- **`reveal pack --architecture`** — appends an architecture brief to pack output: fan-in-ranked entry points (fan-in=0, scored by fan-out) and top-5 core abstractions (highest fan-in, `__init__.py` excluded) with inbound import counts. Pulls graph via `ImportsAdapter`. (BACK-213)

### Refactored
- **`claude/renderer.py` split** — monolithic renderer split into 4 thematic submodules for maintainability. (BACK-241)

## [0.86.0] - 2026-04-25 (session radioactive-vortex-0425)

### Added
- **`reveal trace src/ --from <entrypoint>`** — execution narrative subcommand. Walks the call graph from a named entry point using `find_callees_recursive`, then augments each resolved function frame with its parameter list and classified side-effects (hard_stop, db, http, cache, file, log, sleep). Renders a depth-indented narrative: each frame shows function name + file:line, params, effects, and what it calls next. `--depth N` (1–5, default 2); `--format json` for machine-readable output. Unresolved (external/stdlib) callees appear with `[external]` marker. (BACK-216)

## [0.85.0] - 2026-04-25 (session amethyst-brush-0425)

### Added
- **`reveal hotspots` test coverage heuristic** — complex functions in hotspot output now show ✅/⚪ indicating whether a `test_<name>` exists in `tests/` or `test/`. JSON output gains `has_test_hint` per function. `_build_test_name_index` scans test dirs with a regex; no external deps. (BACK-246)
- **`calls://?root=<name>&depth=N`** — recursive callees walk. BFS forward from an entry-point function: shows what it calls, what those call, up to depth 5. Resolved (project-internal) vs unresolved (external/unknown) callees distinguished. `--format dot` produces a Graphviz digraph with dashed edges for externals. New `find_callees_recursive` in `calls/index.py`. (BACK-214)
- **`reveal contracts src/`** — contract and seam inventory. Finds ABCs, Protocols, TypedDicts, `@dataclass` classes, Pydantic BaseModels, and path-heuristic base classes (`base.py`, `schema.py`, etc.). Lists abstract methods per contract and which classes implement each one. `--abstract-only` flag. `--format json`. New `reveal/cli/commands/contracts.py`. (BACK-212)
- **`reveal surface src/`** — external boundary map. Scans for CLI arguments (`argparse`, `click`), HTTP routes (Flask/FastAPI decorators), MCP tool registrations, environment variables (`os.getenv`, `os.environ.get`), network I/O (import of `requests`, `httpx`, etc.), database/SDK imports, and filesystem writes (`open(…,'w')`, `Path.write_text`). `--type` filter. `--format json`. New `reveal/cli/commands/surface.py`. (BACK-215)
- **`calls://?modules=true`** — module-level dependency graph via cross-file call resolution. Uses `build_symbol_map` + `resolve_callees` to map function calls to their source files via the import graph, then collapses to unique module→module edges with call counts. `--format dot` produces a Graphviz digraph with edge labels. `?external=true` includes stdlib/third-party edges. New `build_module_dependency_graph` in `calls/index.py`. (BACK-217 + BACK-208)

### Changed
- `calls://` adapter `get_structure` now dispatches `modules=`, `root=` before other params.
- `calls://` missing-param error message updated to mention `root=` option.

## [0.84.0] - 2026-04-25 (sessions wise-hammer-0425, strong-pegasus-0425, nelilabo-0425, noble-altar-0425, fierce-pressure-0425)

### Added
- **`--varflow VAR --cross-calls`** — cross-function variable propagation. Follows a variable across in-module call boundaries: when a tracked var appears in a call's args, recursion enters the callee and tracks the corresponding param. DFS with `(func_name, var_name)` cycle guard. Renders as depth-indented frames with `↳ callee(param)` arrows. 25 tests. (BACK-220)
- **`--narrow VAR`** — type-narrowing path display. Parses `Optional[X]`, `Union[X,Y,None]`, `X|Y` annotations; classifies `isinstance`, `not isinstance`, `is None`, `is not None` guards; traces narrowed types per branch. New `nav_narrow.py`. No annotation → clear message. 45 tests. (BACK-226)
- **`ast://` `reveal_type=<var>`** — inline type query without editing source. Collects type evidence from param annotations, assignments (inferred RHS shape: dict literal keys, call return, etc.), and for-loops. New `nav_reveal_type.py`. 33 tests. (BACK-225)
- **`ast://` `show=dict-heatmap`** — bare-dict param ranking. Walks AST for `dict`/`Dict[...]` annotated params, counts subscript key accesses per param, renders ranked heatmap with suggested TypedDict name. Links to `--check --rules T006`. New `nav_dict_heatmap.py`. 22 tests. (BACK-227)
- **`ast://` `param_type=` and `return_type=` filters** — query functions by parameter or return annotation. Glob (`List*`) and regex supported. Registered in filter schema. (BACK-218)
- **`ast://` `has_decorator=` filter** — existing filter, now documented in schema.
- **`--varflow VAR` `dict.update({...})` expansion** — intercepts `.update({literal})` and `.setdefault(k, v)` calls on the tracked variable; expands to per-key `WRITE` events. (BACK-219)
- **T005 rule** — annotation coverage per-function. Fires on partially-annotated functions; emits param/return annotation gap with unannotated names. Skips fully-unannotated to avoid legacy flood. 17 tests. (BACK-224)
- **T006 rule** — TypedDict suggestion for bare-dict params. Detects `dict`/`Dict[...]` params with ≥3 subscript key accesses overlapping a defined TypedDict's fields. 21 tests. (BACK-221)
- **`calls://` empty-result hint** — when `find_callers()` finds 0 callers within the search root but callers exist in the parent directory, adds a `hint` field pointing upward. (BACK-222)
- **`--writes` alias for `--mutations`** — added to parser and dispatch. Empty-result message updated to "No read-after-write hazards in L{n}→L{m}." with `--varflow` hint. (BACK-223)

### Added (hidden-sage-0425)
- **`reveal/types.py`** — new module: `WarningEntry`, `RevealMeta`, `RevealResult` TypedDicts document the Output Contract envelope returned by all `get_structure()` implementations. `ASTElement` and `VarFlowEvent` TypedDicts document AST boundary shapes. Python 3.10-compatible via required/optional TypedDict inheritance split. `get_structure()` now annotated `→ RevealResult`; `create_meta()` returns `RevealMeta`; `get_element()` returns `Optional[RevealResult]`. `ResultBuilder.create`, `create_error`, `_create_meta`, and module-level convenience functions all updated. (BACK-232)
- **`_has_nav_flag` derived from `_NAV_DISPATCH`** — replaced 17-line hardcoded flag list with 3-line implementation: `scope` and `around` (pre-dispatch) are explicit; all dispatch flags derived via `any(check(args) for check, _ in _NAV_DISPATCH)`. Cannot drift from the dispatch table. (filed as follow-on to BACK-230)

### Added (waliwuke-0425)
- **`imports://` `?circular&verbose` cycle paths** — `--verbose` now shows the actual edge sequence (A→B→C→A) under each circular dependency group, not just the file list. New `ImportGraph.find_cycle_path()` DFS-traces a representative cycle within each SCC. Non-verbose output shows a tip hint. (BACK-237)
- **`ast://` `depth>N` filter** — filter by maximum nesting depth (same metric as C905 rule). Added `depth` field to element dicts via `create_element_dict`. (BACK-242)
- **`ast://` `has_annotations=false/true` filter** — find fully unannotated or annotated functions. Parses signature for `->` or `:` inside parens. Combine with `type=function` for codebase annotation coverage audits. (BACK-239)
- **`ast://` `callers>N` filter** — filter by inbound caller count (length of `called_by` list). Combine with `complexity>10` for prime refactor targets. (BACK-243)

### Fixed
- **`--narrow --format json` NameError** — `_resolve_range()` was not called before `_nav_json()` in the `--narrow` branch of `_dispatch_nav`. 3 new tests. (BACK-228)
- **`ResultBuilder.create` / `create_error`** — now raise `ValueError` if `**extra_fields` key collides with a contract field (`contract_version`, `type`, `source`, `source_type`, `meta`). Previously silently overwrote the contract. 2 new tests. (BACK-234)
- **Silent `except Exception` sites** — 14 sites across 8 files (`treesitter.py`, `api.py`, `utils/parallel.py`, `analyzers/imports/go.py` ×3, `analyzers/imports/javascript.py` ×2, `analyzers/imports/python.py`, `analyzers/imports/rust.py`, `adapters/claude/adapter.py`) now log `logger.debug("...: %s", e)`. Previously all were completely silent at DEBUG. (BACK-233)

### Refactored
- **`_dispatch_nav` dispatch table** — replaced 284-line if/elif chain (complexity 73) with 11 `_nav_*` handler functions + `_NAV_DISPATCH` dict at module level. Complexity 73→25, 284→116 lines. Adding a new nav flag is now 1 dict entry + 1 function. (BACK-230)
- **`VarFlowWalker` dataclass** — replaced `_walk_var` (8 nested closures, complexity 68) with `@dataclass class VarFlowWalker` in `nav_varflow.py`. Each closure promoted to an independently-testable method. Max remaining method complexity: 22. (BACK-231)

---

## [0.83.0] - 2026-04-21 (sessions expanding-moon-0421, seismic-fox-0421)

### Added
- **`reveal architecture <path>`** — new subcommand for targeted architectural briefings. Answers "what do I need to know before editing this directory?" Composes entry points (fan-in=0, active, sorted by fan-out), core abstractions (top fan-in, `__init__.py` excluded), component cohesion map, circular dependency groups, and derived risks into one output. Risks section surfaces: circular groups (severity high >10 files / medium otherwise), high-complexity entry points (cx ≥ 20), and load-bearing files (fan-in ≥ 8, top 5). Next Commands section generates follow-up `reveal` commands dynamically based on findings — closes the agent loop. `--format json` emits `{path, facts{entry_points, core_abstractions, components, circular_groups}, risks[], next_commands[]}`. `--no-imports` skips graph analysis. `--top N` controls per-section limits. Works on subdirectories. 56 new tests. (BACK-211)

### Docs
- **AGENT_HELP.md** — filled four gaps: added "Find dead code" task (`calls://?uncalled` all forms + `# noqa: uncalled` suppression + limitations); added `imports://?violations` layer enforcement block with full `.reveal.yaml` example; added `nginx:// --audit` fleet matrix block; updated `reveal overview` task to list Architecture in output sections and note `--no-imports`.
- **SUBCOMMANDS_GUIDE.md** — `reveal overview` description now mentions Architecture section; flags table gained `--no-imports` row.

---

## [0.82.0] - 2026-04-21 (session oceanic-dragon-0421)

### Added
- **`reveal overview` — Architecture section** — new section after Complex Functions. Entry points (fan-in=0, active, non-test, by fan-out), core abstractions (top-5 fan-in), component cohesion per directory (cohesion bar █░), circular import count, complexity centroid (avg top-10 complex functions). Builds graph once via `ImportsAdapter._build_graph` + 4 `_format_*` calls. `--no-imports` flag skips section. 24 new tests. (BACK-209)
- **`ImportGraph.find_cycle_groups()`** — Tarjan's SCC algorithm. Returns one entry per group of mutually-dependent files; N analyzers cycling through a shared hub collapse to 1 group instead of N simple paths. `find_cycles()` retained for the I002 rule (needs per-path output for file-level suggestions).

### Fixed
- **`imports://src?circular` cycle count** — was counting simple paths (e.g. 42 for reveal's analyzer registry pattern); now counts distinct SCC groups (4 for reveal). `_format_circular` and `get_metadata` both use `find_cycle_groups()`. JSON schema: `cycles` inner arrays are sorted SCC members with no repeated last node; `count` = groups.
- **`reveal overview` Architecture — `__init__.py` false entry points** — package init files appeared at the top of entry points when scanning a package subdirectory (scan-root resolution artifact). Now filtered from the entry-points display.
- **Circular renderer** — shows `N files  parent/__init__.py, b.py, ...` format; uses `parent/name` for `__init__.py` disambiguation across packages.

---

## [0.81.0] - 2026-04-19 (sessions majevebo-0417, approaching-void-0419, pazevaxe-0419, interstellar-void-0421, ethereal-zenith-0421)

### Added
- **`imports://src?components`** — component cohesion and coupling scores. Groups scanned files by immediate parent directory, scores each as a component: cohesion (internal/outgoing imports), coupling (incoming edges), top bridge file. High cohesion = well-encapsulated; low = files import heavily outside. Sorted cohesion-descending so real components surface first. 9 tests. (BACK-210)
- **`imports://src?entrypoints`** — lists files with fan-in=0, sorted by fan-out descending. High fan-out = real entry point (CLI, runner); low/zero = likely dead code or test scaffold. 8 tests. (BACK-207)
- **`imports://src?rank=fan-in`** — ranks every file by how many files import it. High fan-in = core abstractions; zero = entry points or dead code. `?top=N` to limit. 7 tests. (BACK-206)
- **Static analysis scope documented** — all import query modes cover static imports only. Dynamic dispatch (Python `importlib.import_module`, JS `require()`, Java `Class.forName`, Ruby `autoload`, plugin registries) is invisible to the graph. Documented in `_build_graph` docstring, both new renderers, `imports.yaml` notes, and `IMPORTS_ADAPTER_GUIDE.md` Limitations §2.
- **`--boundary` composite nav flag** — `collect_boundary()` composes `collect_deps` + `collect_effects`, splits PHP superglobals (`$_GET`, `$_POST`, `$_SESSION`, `$_SERVER`, `$_FILES`, `$_COOKIE`, `$_ENV`, `$GLOBALS`, `$_REQUEST`) into a separate ENVIRONMENT section. Emits three sections: INPUTS / ENVIRONMENT / EFFECTS. ENVIRONMENT omitted when empty. 21 new tests. (BACK-201)
- **`reveal_nav` MCP tool** — single MCP tool routing all nav flags (`--outline`, `--around`, `--scope`, `--ifmap`, `--catchmap`, `--exits`, `--flowto`, `--varflow`, `--deps`, `--mutations`, `--sideeffects`, `--returns`, `--boundary`) to agents. Boolean flags via `flag` string param; value-taking flags via `flag_value`. `_NAV_BOOLEAN_FLAGS` frozenset is the extension point — future boolean nav flags require zero MCP changes. 9 new tests. (BACK-204)
- **`--format json` for all nav flags** — `_nav_json()` helper in `file_handler.py` emits `{meta, findings, warnings}` envelope. All 12 nav dispatch blocks branch on `output_format == 'json'`. Consistent findings shapes across all flags; `varflow` event `node` field stripped (raw AST Node, not serializable). 13 new tests. (BACK-202)
- **`--sideeffects` and `--returns` nav flags** — `--sideeffects` classifies calls into db/http/cache/log/file/sleep/hard_stop categories. `--returns` shows return/exit paths with gate chains. Both work on Python and PHP. (BACK-199, BACK-200)

### Fixed
- **PHP `--varflow` tracking** — PHP variable flow was not correctly tracking assignments through certain PHP-specific constructs. Fixed; all variable-tracking flags now work on PHP as well as Python. (BACK-203)

### Maintenance
- **`reveal_structure` and `reveal_query` MCP tools off `_capture()`** — `reveal_structure` directory case now calls `show_directory_tree()` directly. File case and `reveal_query` use `_run_and_capture()`, a lock-free replacement. Global `_capture_lock` and `threading` import removed. All 5 MCP tools now off the global-lock capture helper. (BACK-193)

---

## [0.80.0] - 2026-04-17 (sessions fractal-zealot-0417, jade-beam-0417, vobage-0417, kotowiro-0417, butajiko-0417)

### Fixed
- **`help://schemas --format=json` now returns structured listing** — bare `help://schemas` with `--format=json` previously returned `{"error": "No adapter specified"}`. Now returns `{"type":"adapter_schema","available_adapters":[...],"usage":"..."}`. Text rendering unchanged. (BACK-188)
- **`claude://` help text shows all URI forms** — `help://claude` and `help://adapters` previously showed only `claude://session/{name}`. Now documents all 10 forms: bare listing, `?search=`, session-scoped, `info`, `config`, `history`, `plans`, `memory`, `agents`, `hooks`. (BACK-190)
- **`depends://` missing from `help://relationships` cluster** — adapter was registered but absent from all clusters, causing the dynamic count to read 22 instead of 23. Added to Code Analysis cluster with `imports↔depends` pair. (BACK-189)
- **Hardcoded "22 adapters" in `mcp_server.py` and `MCP_SETUP.md`** — updated to 23. (BACK-189)
- **`review.py` subprocess calls replaced with direct internal API** — `_run_check`, `_run_hotspots`, `_run_complexity`, `_run_diff` previously shelled out to `reveal` via subprocess. Now call `_check_files_json`, `StatsAdapter`, `AstAdapter`, `DiffAdapter` directly. Also fixed latent bug: `_run_check` was calling `data.get('violations', [])` but `reveal check --format=json` emits `{files, summary}`, so checks always returned `[]`. (BACK-181)
- **`reveal_check()` MCP tool no longer uses `_capture()`** — replaced `_capture(run_check, args)` with direct `_check_files_json` call. Violations serialized to human-readable text at the MCP boundary. No global lock, no stdout redirection, no `SystemExit` catching. Proof-of-concept for BACK-182; remaining 4 MCP tools need display-layer structured returns before the same refactor applies. (BACK-182 partial)
- **`reveal_pack()` MCP tool no longer uses `_capture()`** — calls `_parse_budget`, `_get_changed_files`, `_collect_candidates`, `_apply_budget`, `_collect_file_contents` directly. Content and file listing rendered as text at the MCP boundary. No global lock, no stdout capture. (BACK-193 partial)
- **`reveal_element()` MCP tool no longer uses `_capture()`** — calls `get_analyzer` + `_parse_element_syntax` + `_extract_by_syntax` directly; formats result dict at the MCP boundary. No global lock, no stdout redirection. 3 of 5 MCP tools now use direct APIs; only `reveal_structure` and `reveal_query` remain on `_capture()`. (BACK-182 partial)

### Added
- **Section extraction: match count prefix for multi-section results** — when a substring query matches N sections (e.g., `reveal book.md "CHAPTER"` matches 16 headings), output now begins with `# N sections matched "QUERY" — showing all`. Mirrors the `Matched: N of M files` pattern already used by `markdown://`. (BACK-191b, M1)
- **`--outline` shows section size in lines for markdown headings** — each heading in `reveal file.md --outline` now shows `, N lines` after the line number (e.g., `THE KERNEL (file.md:1347, 153 lines)`). Size is computed via `_section_end` — spans all content including sub-headings. Mirrors the `[N lines, depth:M]` already shown for code elements. (BACK-191c, M2)
- **`markdown://` listing: `?fields=f1,f2` param adds frontmatter columns** — `reveal 'markdown://primitives/?type=framework&fields=book,cohort'` appends `book=X cohort=Y` inline on each result row. Fields missing from a file's frontmatter are silently omitted. Combines with all existing filters. (BACK-191d, M3)
- **Section extraction: short-result warning with next-section hint** — when a single section returns ≤ 5 lines and a next heading follows immediately, stderr shows `⚠ Short result (N lines) — this section may be a label only. Next section: NAME (line L)`. Turns a dead end into a navigable suggestion. (BACK-191e, M4)
- **V024: Adapter guide coverage rule** — `reveal reveal:// --check` now flags any registered public adapter missing a guide file in `docs/adapters/`. Prefix-matched (NGINX_GUIDE.md satisfies nginx://). Exempts help://, demo, test. 7 tests. (BACK-191)
- **`AUTOSSL_ADAPTER_GUIDE.md`** — static guide for `autossl://` adapter. Covers defect codes (SELF_SIGNED_CERT, CERT_HAS_EXPIRED, etc.), DCV impediment codes (TOTAL_DCV_FAILURE, DNS_RESOLVES_TO_ANOTHER_SERVER, etc.), shared-host `--user` workflow, domain history, JSON output, combos with `ssl://`/`nginx://`/`cpanel://`/`letsencrypt://`. `reveal reveal:// --check` now fully clean (0 V024 violations). (BACK-192)

### Maintenance
- **I002 circular dependency ceiling documented** — `reveal check reveal/ --select I002 --format json` baseline is **23 violations**. Added to `RELEASING.md` pre-flight checklist. CI gate was evaluated and removed (12.5 min runtime). (BACK-183)
- **`utils/query.py` (762 lines) split into 3 focused modules** — `query_parser.py` (coerce/parse/QueryFilter), `query_eval.py` (compare_values/apply_filter), `query_control.py` (ResultControl/sort/budget). `query.py` is now a re-export shim; all 24 import sites unchanged. (BACK-184)
- **`treesitter.py` complexity metrics extracted** — `_calculate_complexity_and_depth` (79 lines, pure node function) moved to `reveal/complexity.py` as a standalone function. `_calculate_complexity` and `_get_nesting_depth` on `TreeSitterAnalyzer` become thin wrappers. (BACK-187)
- **`adapters/ast/nav.py` (1068 lines) split into 4 modules** — `nav_outline.py` (element_outline, scope_chain), `nav_varflow.py` (var_flow, _walk_var), `nav_calls.py` (range_calls), `nav_exits.py` (collect_exits, collect_deps, collect_mutations). `nav.py` is now a re-export shim. Cross-module deps explicit: nav_exits imports from nav_calls and nav_varflow. (BACK-185)

### Docs
- **RECIPES.md major expansion** — added "Start Here: Distinctive Capabilities" orientation section, "Large-Function Navigation" (all nav flags: `--outline`, `--around`, `--scope`, `--ifmap`, `--catchmap`, `--exits`, `--flowto`, `--varflow`, `--deps`, `--mutations`), "Spreadsheet & BI Inspection" (xlsx/PowerPivot/PowerQuery), "Inspect Claude Install State" (`claude://info/config/history/plans/memory/agents/hooks`), and "Cross-adapter orientation". All examples validated at runtime.

---

## [0.79.0] - 2026-04-14 (sessions orbital-shuttle-0414, ivory-dawn-0414)

### Breaking Changes
- **`--domain` renamed to `--server-name` for nginx** — `--domain` previously meant two unrelated things: filter markdown/HTML links by domain, and filter nginx server blocks by `server_name`. These are now separate flags. `--domain` unchanged for link filtering; `--server-name DOMAIN` is the new flag for nginx file analysis. (BACK-173)
- **`--quiet` alias removed from `--no-breadcrumbs`** — `--quiet` implied global quiet mode but only suppressed breadcrumbs; removed to avoid confusion. `-q` shorthand retained. (BACK-178)
- **`demo://` removed from public adapter registry** — scaffolding template only; was never intended as a user-facing adapter. `demo://` no longer appears in `--adapters`. File remains as a developer reference. (BACK-177)

### Added
- **URI query param support for `ssl://`, `cpanel://`, `letsencrypt://`, `autossl://`** — adapter-specific options now travel with the URI. `ssl://host?expiring-within=30`, `cpanel://USER/ssl?dns-verified`, `letsencrypt://?check-orphans`, `autossl://latest?only-failures` all work. Enables per-URI option control in batch/pipeline workflows. CLI flags still work. (BACK-164, BACK-165, BACK-170, BACK-175)
- **`help://ux` guide** — new static guide covering the CLI-vs-URI mental model: when to use file paths vs URIs, CLI flags vs query params, the `--search` = `?name~=` rename, `--head`/`--tail` vs `?limit=`/`?offset=` semantic difference, and the progressive escalation pattern. Accessible as `reveal help://ux`. (turbulent-wind-0413)
- **`cli_only_flags` in `--discover` schema** — `mysql://`, `domain://`, and `sqlite://` schemas now expose adapter-specific CLI flags (check-mode flags that can't be URI query params) to AI agents via `--discover`. (BACK-175)

### Fixed
- **`--sort` + `?sort=` duplicate injection** — URI-explicit sort takes precedence; CLI `--sort` only injects when URI has no sort param. (BACK-167)
- **`domain://` and `nginx://` URI query string stripping** — bare query params on adapters that don't support them no longer cause confusing DNS errors; both adapters strip `?...` and warn to stderr. (BACK-171)
- **cpanel `get_schema()` key rename** — `uri_query_params` → `query_params` for consistency with all other adapters. (BACK-167)
- **`--help` group label taxonomy** — all 12 argument groups now show scope tier (`[global — ...]`, `[file-specific — ...]`, `[adapter-specific — ...]`, `[universal — ...]`). Previously 6 of 12 groups had no scope hint.
- **`autossl` and `letsencrypt` `get_help()` migrated to YAML** — consistent with mysql/ssl/sqlite; includes `query_params` section and URI param examples. `reveal help://autossl` and `reveal help://letsencrypt` now show current examples.
- Various doc and schema fixes: `QUERY_PARAMETER_REFERENCE.md`, `LETSENCRYPT_ADAPTER_GUIDE.md`, `AGENT_HELP.md`, `INDEX.md`, `SCAFFOLDING_GUIDE.md`, `ADAPTER_CONSISTENCY.md`.

### Tests (+33 since v0.78.0)
- 8 new tests: `TestAutosslQueryParams`
- 10 new tests: letsencrypt/cpanel/domain URI param coverage (v0.78.3)
- 3 new tests: `--sort` dedup regression (v0.78.2)
- 12 new tests: `TestAutosslGetHelp` + `TestLetsEncryptGetHelp` YAML structure pins

---

## [0.78.7] - 2026-04-14 (session orbital-shuttle-0414)

### Fixed
- **`mysql://`, `domain://`, `sqlite://` schemas now expose adapter-specific CLI flags to `--discover`** — These adapters have check-mode flags (`--check`, `--advanced`, `--only-failures`) that can't be URI query params because they switch routing mode, not filter results. Added `cli_only_flags` dict (flag → description) to each schema; wired into `_get_schema_v1()` so `--discover` surfaces them for AI agents. (BACK-175 completion — the letsencrypt half shipped in v0.78.3; this closes the mysql/domain/sqlite half)
- **`AGENT_HELP.md` version header updated to 0.78.6** — was still showing 0.78.0.
- **`AGENT_HELP.md` `--quiet` reference removed** — comment on `-q` example still said `/ --quiet`; alias was removed in v0.78.6 (BACK-178).
- **`INDEX.md` `demo://` entry corrected** — said "example/testing adapter"; now clarifies it's an unregistered scaffolding template since BACK-177 (v0.78.6).
- **`SCAFFOLDING_GUIDE.md` demo example updated** — `reveal demo://` example replaced with `myapp://`; added note that `demo://` ships unregistered.
- **`QUERY_PARAMETER_REFERENCE.md` corrected for autossl:// and letsencrypt://** — both were listed as "none" in the quick-reference table and in the "Adapters Without Query Parameters" section, despite having query param support since v0.78.3/v0.78.4. Table updated; both added to "Already migrated" table. nginx:// note updated to mention param stripping.
- **`LETSENCRYPT_ADAPTER_GUIDE.md` updated with query param forms** — Quick Start and Flags Reference now show URI query param equivalents (`?check-orphans`, `?check-duplicates`) alongside CLI flags.
- **`autossl` and `letsencrypt` `get_help()` migrated from inline dicts to YAML** — both adapters now load from `help_data/autossl.yaml` and `help_data/letsencrypt.yaml`, consistent with mysql/ssl/sqlite. YAML files include URI query param forms in examples and a `query_params` section. `reveal help://autossl` and `reveal help://letsencrypt` now show up-to-date examples.

### Tests (12 new)
- `TestAutosslGetHelp::test_get_help_returns_dict` — YAML loads as dict
- `TestAutosslGetHelp::test_get_help_required_fields` — name/description/syntax/examples present
- `TestAutosslGetHelp::test_get_help_has_query_params_section` — only-failures/summary/user documented
- `TestAutosslGetHelp::test_get_help_examples_include_uri_param_forms` — ?only-failures/?summary/?user= in examples
- `TestAutosslGetHelp::test_get_help_examples_include_cli_flag_forms` — CLI forms still present
- `TestAutosslGetHelp::test_get_help_documents_tls_status_values` — ok/incomplete/defective documented
- `TestLetsEncryptGetHelp::test_get_help_returns_dict` — YAML loads as dict
- `TestLetsEncryptGetHelp::test_get_help_required_fields` — name/description/syntax/examples present
- `TestLetsEncryptGetHelp::test_get_help_has_query_params_section` — check-orphans/check-duplicates documented
- `TestLetsEncryptGetHelp::test_get_help_examples_include_uri_param_forms` — ?check-orphans/?check-duplicates in examples
- `TestLetsEncryptGetHelp::test_get_help_examples_include_cli_flag_forms` — CLI forms still present
- `TestLetsEncryptGetHelp::test_get_help_has_flags_section` — flags section present

### Files Changed
- `reveal/adapters/mysql/adapter.py` — added `cli_only_flags` to schema
- `reveal/adapters/domain/adapter.py` — added `cli_only_flags` to schema
- `reveal/adapters/sqlite/adapter.py` — added `cli_only_flags` to schema
- `reveal/cli/handlers/introspection.py` — `_get_schema_v1()` now includes `cli_only_flags`
- `reveal/docs/AGENT_HELP.md` — version header 0.78.0 → 0.78.7; removed `/ --quiet` from `-q` comment
- `reveal/docs/INDEX.md` — demo:// entry updated
- `reveal/docs/development/SCAFFOLDING_GUIDE.md` — demo example replaced; note added
- `reveal/docs/guides/QUERY_PARAMETER_REFERENCE.md` — autossl/letsencrypt rows corrected; section restructured
- `reveal/docs/adapters/LETSENCRYPT_ADAPTER_GUIDE.md` — query param forms added to Quick Start and Flags Reference
- `reveal/adapters/autossl/adapter.py` — `get_help()` migrated to `load_help_data('autossl')`
- `reveal/adapters/letsencrypt/adapter.py` — `get_help()` migrated to `load_help_data('letsencrypt')`; `load_help_data` import added
- `reveal/adapters/help_data/autossl.yaml` — new; comprehensive help with query_params section and URI param examples
- `reveal/adapters/help_data/letsencrypt.yaml` — new; comprehensive help with query_params section and URI param examples
- `tests/test_autossl_adapter.py` — `TestAutosslGetHelp` class (6 tests)
- `tests/test_letsencrypt_adapter.py` — `TestLetsEncryptGetHelp` class (6 tests)
- `internal-docs/planning/UX_CONSISTENCY_PLAN.md` — Priority 9/10/11 headings marked ✅ DONE; Priority 11 description updated to reflect two-track implementation

---

## [0.78.6] - 2026-04-14 (session cusiki-0414)

### Fixed
- **`demo://` removed from public adapter registry** — The demo adapter is a scaffolding template for developers and was never intended to be a user-facing adapter. Removed import from `adapters/__init__.py`; file stays as a reference template but `demo://` no longer appears in `--adapters`. (BACK-177)
- **`--quiet` alias removed from `--no-breadcrumbs`** — `--quiet` implied global quiet mode but only suppressed breadcrumbs. Removed the `--quiet` alias; `-q` shorthand retained. (BACK-178)
- **`--base-path` inline Windows note removed** — Stripped `Windows: do not wrap in quotes (...)` from the `--base-path` help text. Cross-platform flag; OS-specific guidance belongs in docs. (BACK-179)
- **`--summary` guard example no longer suggests URI param form** — `cli/routing/file.py` error message for `--summary`-on-plain-path now shows only CLI flag examples, not `?summary` URI param form. (pre-existing BACK-162 test gap)

### Files Changed
- `reveal/adapters/__init__.py` — removed `from .demo import DemoAdapter` and `'DemoAdapter'` from `__all__`
- `reveal/cli/parser.py` — removed `'--quiet'` from `--no-breadcrumbs` aliases; trimmed Windows note from `--base-path` help
- `reveal/cli/routing/file.py` — `summary` guard example: removed `?summary` URI param line

---

## [0.78.5] - 2026-04-14 (session garnet-palette-0414)

### Fixed
- **`--domain` overload resolved: nginx use renamed to `--server-name`** — `--domain` previously meant two unrelated things: filter markdown/HTML links by domain, and filter nginx server blocks by `server_name`. These are now separate flags. `--domain` remains for link filtering (unchanged); `--server-name DOMAIN` is the new flag for nginx file analysis. (BACK-173)

### Files Changed
- `reveal/cli/parser.py` — `--domain` help text cleaned to markdown/HTML-only; new `--server-name` flag added to extraction options group (nginx only)
- `reveal/display/formatting.py` — nginx N3 dispatch reads `args.server_name` instead of `args.domain`
- `reveal/analyzers/nginx.py` — `get_structure` reads `kwargs.get('server_name')` instead of `kwargs.get('domain')`
- `tests/test_nginx_analyzer_pytest.py` — `TestNginxDomainFilter` → `TestNginxServerNameFilter`; all `get_structure(domain=)` calls → `get_structure(server_name=)`; test method names updated
- `reveal/docs/adapters/NGINX_GUIDE.md` — `--domain` → `--server-name` throughout; section heading updated
- `reveal/docs/AGENT_HELP.md` — `--domain` → `--server-name` in nginx examples and quick reference table
- `reveal/docs/guides/RECIPES.md` — `--domain` → `--server-name` in nginx recipes

---

## [0.78.4] - 2026-04-14 (session garnet-palette-0414)

### Fixed
- **`autossl://` query param support** — `?only-failures`, `?summary`, and `?user=NAME` now work in URI form (e.g. `reveal 'autossl://latest?only-failures'`), matching the cpanel/ssl/letsencrypt pattern. CLI flags still work. Schema `query_params` updated from `{}` to documented entries. (BACK-170)

### Tests (8 new — `TestAutosslQueryParams`)
- `test_query_params_empty_by_default` — bare `autossl://latest` has empty query_params dict
- `test_only_failures_via_query_param` — `?only-failures` removes ok domains from run output
- `test_summary_via_query_param` — `?summary` strips per-domain detail (no `users` key)
- `test_user_via_query_param` — `?user=alice` filters to single user
- `test_combined_only_failures_and_summary` — both params compose correctly
- `test_query_param_does_not_corrupt_timestamp_parsing` — `autossl://2026-01-01_03-00-00?only-failures` sets timestamp, not domain
- `test_query_param_does_not_corrupt_latest_parsing` — `autossl://latest?summary` sets timestamp='latest'
- `test_schema_documents_query_params` — schema has `only-failures`, `summary`, `user` keys

### Files Changed
- `reveal/adapters/autossl/adapter.py` — added `parse_query_params` import; `__init__` parses query string into `self.query_params`; `_parse_connection_string` strips `?...` before path parsing; `get_structure()` ORs query params with CLI flags; `get_schema()` `query_params` populated; example queries expanded with 3 URI query param examples
- `tests/test_autossl_adapter.py` — 8 new tests in `TestAutosslQueryParams`

---

## [0.78.3] - 2026-04-14 (session warp-onslaught-0413)

### Fixed
- **cpanel `get_schema()` key rename** — `uri_query_params` → `query_params`. Any tooling iterating schemas (AI agents via `--discover`) previously saw cpanel as having no query params. (BACK-167)
- **LetsEncrypt renderer contract fixes** — `render_error(error: str)` → `render_error(error: Exception)` to match the adapter contract; `render_structure(output_format=)` → `render_structure(format=)` to match the calling convention in `uri.py:407`. Both worked by duck typing; now correct by contract. (BACK-168, BACK-169)
- **`letsencrypt://` query param support** — `?check-orphans` and `?check-duplicates` now work in URI form (e.g. `reveal 'letsencrypt://?check-orphans'`), matching the cpanel/ssl pattern. CLI flags still work. Schema `query_params` updated. (BACK-175)
- **`domain://` and `nginx://` URI stripping** — query params on adapters that don't support them (`domain://example.com?foo=bar`) previously tried to resolve `example.com?foo=bar` as a hostname, causing a confusing DNS error. Both adapters now strip `?...` from the resource and warn to stderr. (BACK-171)
- **`--section` guard error format** — `file.py` guard for `--section` on non-markdown files now uses the standard format: ❌ emoji + examples + "Learn more: reveal help://ux" hint. Previously used a bare `Error:` with no examples. (BACK-172)
- **`domain.yaml` TODO comments** — `"WHOIS data ... - TODO: requires python-whois"` replaced with `"... — not yet available (requires python-whois)"` in examples and elements dict. Raw TODO was visible to users via `reveal help://domain`. (BACK-174)
- **`xlsx.yaml` NOT YET IMPLEMENTED noise** — removed `(NOT YET IMPLEMENTED)` suffix from `search` and `formulas` entries in `query_parameters` section. These entries remain in `future_features`. (BACK-176)
- **`domain.yaml` `query_params:` section added** — aligns with all other help YAML files. (BACK-180)

### Tests (10 new)
- `TestCpanelSchema::test_schema_uses_query_params_key_not_uri_query_params` — BACK-167 schema key contract
- `TestCpanelSchema::test_schema_query_params_includes_expected_params` — domain_type/dns-verified/check-live present
- `TestLetsEncryptRenderer::test_render_error_accepts_exception` — BACK-168 signature contract
- `TestLetsEncryptRenderer::test_render_structure_format_kwarg` — BACK-169 parameter name contract
- `TestLetsEncryptRenderer::test_renders_json` — updated to use `format=` keyword (was `output_format=`)
- `TestLetsEncryptQueryParams::test_check_orphans_via_query_param` — BACK-175 URI param parsed
- `TestLetsEncryptQueryParams::test_check_duplicates_via_query_param` — BACK-175 URI param parsed
- `TestLetsEncryptQueryParams::test_no_query_params_by_default` — bare letsencrypt:// has empty query_params
- `TestLetsEncryptQueryParams::test_schema_documents_query_params` — BACK-175 schema documents both params

### Files Changed
- `reveal/adapters/cpanel/adapter.py` — `uri_query_params` → `query_params` in `get_schema()`
- `reveal/adapters/letsencrypt/renderer.py` — `render_error(str)` → `render_error(Exception)`; `output_format` → `format` in `render_structure`
- `reveal/adapters/letsencrypt/adapter.py` — added `parse_query_params` import + `self.query_params` init; `get_structure()` ORs query params with CLI flags; schema `query_params` populated
- `reveal/adapters/domain/adapter.py` — `_parse_connection_string` strips `?...` with stderr warning
- `reveal/adapters/nginx/adapter.py` — `_parse_connection_string` strips `?...` with stderr warning
- `reveal/cli/routing/file.py` — `--section` guard upgraded to standard format
- `reveal/adapters/help_data/domain.yaml` — TODO → "not yet available"; `query_params: {}` section added
- `reveal/adapters/help_data/xlsx.yaml` — `(NOT YET IMPLEMENTED)` suffix removed from query_parameters
- `tests/test_cpanel_adapter.py` — 2 new schema key tests
- `tests/test_letsencrypt_adapter.py` — existing json test fixed; 8 new tests in 2 classes

---

## [0.78.2] - 2026-04-13 (session turbulent-wind-0413)

### Added
- **`help://ux` guide** — new static guide covering the CLI-vs-URI mental model: when to use file paths vs URIs, CLI flags vs query params, the `--search` = `?name~=` rename, `--head`/`--tail` vs `?limit=`/`?offset=` semantic difference, and the progressive escalation pattern. Accessible as `reveal help://ux`. Added to "Best Practices" category in `reveal help://` index.

### Fixed
- **`ADAPTER_CONSISTENCY.md` "Current state vs target"** — `--dns-verified`, `--check-live`, `--expiring-within`, `--summary` all show ✅ (both CLI and URI form work). Previously showed aspirational "target" state. `claude://` remains 🔲 (CLI only).
- **`ADAPTER_CONSISTENCY.md` "Future Enhancements"** — item 1 updated to reflect ssl/cpanel done, only nginx/claude remain.
- **`ADAPTER_CONSISTENCY.md` head/tail note** — clarified that `--head`/`--tail` are output-stream slicing (post-run) while `?limit=`/`?offset=` are query result control (pre-output); they are not interchangeable.
- **`ADAPTER_CONSISTENCY.md` ssl "Adapter-Specific Features"** — URI query param forms added to the ssl example block.
- **`parser.py` ssl option help text** — `--summary` and `--expiring-within` now mention the URI query param equivalent in their `--help` output.

### Tests (3 new)
- `TestHandleUri::test_sort_injection_skipped_when_uri_has_sort` — URI `?sort=` takes precedence over `--sort` flag (regression test for dedup guard in `handle_uri:34`)
- `TestHandleUri::test_sort_injection_applied_when_uri_has_no_sort` — `--sort` injected when URI has no sort param
- `TestHandleUri::test_sort_desc_prefix_applied` — `--sort` + `--desc` produces `sort=-field` in injected URI

### Files Changed
- `reveal/docs/guides/UX_GUIDE.md` — new file (auto-registered as `help://ux`)
- `reveal/adapters/help.py` — `'ux': 'guides/UX_GUIDE.md'` added to `STATIC_HELP`
- `reveal/rendering/adapters/help.py` — `ux` added to `best_practices` category, token estimate, description
- `reveal/cli/parser.py` — `--summary` and `--expiring-within` help text now mentions URI form
- `reveal/docs/development/ADAPTER_CONSISTENCY.md` — 4 targeted updates (current state table, future enhancements, head/tail note, ssl features)
- `tests/test_routing.py` — 3 new tests in `TestHandleUri`

---

## [0.78.1] - 2026-04-13 (session turbo-zephyr-0413 / turbulent-wind-0413)

### Added
- **`ssl://` URI query params: `?expiring-within=N` and `?summary`** — adapter-specific options now travel with the URI. `ssl://host?expiring-within=30` is equivalent to `--expiring-within 30`; `ssl://nginx://...?summary` is equivalent to `--summary`. Enables per-URI option control in batch/pipeline workflows where a global CLI flag applies to all URIs. CLI flags still work (backward compat). (BACK-164)
- **`cpanel://` URI query params: `?dns-verified` and `?check-live`** — same URI-first architecture. `cpanel://USER/ssl?dns-verified` replaces `--dns-verified`; `cpanel://USER/ssl?check-live` replaces `--check-live`. Infrastructure (`parse_query_params` in `_parse_connection_string`) already existed; only the reading of these two params was added. (BACK-165)

### Fixed
- **`--sort` + `?sort=` duplicate injection** — `handle_uri` now skips `--sort` injection if `sort=` already appears in the URI query string. Previously both would be appended producing `?sort=X&sort=Y` with undefined behavior. URI-explicit sort takes precedence; CLI flag only injects when URI has no sort. (BACK-167 / Priority 4 from UX_CONSISTENCY_PLAN)

### Documentation
- `QUERY_PARAMETER_REFERENCE.md` Quick Reference: ssl now shows `expiring-within`, `summary`; cpanel now shows `dns-verified`, `check-live`. (BACK-166)
- `QUERY_PARAMETER_REFERENCE.md` cpanel section: `?dns-verified` and `?check-live` fully documented with examples.
- `QUERY_PARAMETER_REFERENCE.md` "Adapters Without Query Parameters": `ssl://` removed from CLI-flag table; "Already migrated" section added for ssl + cpanel.
- `ssl.yaml` help data: `query_params` block added; flag descriptions note URI equivalents; URI-form examples added.
- `ssl adapter get_schema()`: `query_params` dict populated (was `{}`).
- `cpanel adapter get_schema()`: `uri_query_params` expanded; `uri_syntax` updated.
- `cpanel adapter get_help()`: three URI query param examples added.

### Tests
- 9 new tests: 5 in `TestSSLAdapterInit` (expiring-within and summary query params, both URI and check() routing), 4 in `TestCpanelUriQueryParams` (dns-verified and check-live)

### Files Changed
- `reveal/adapters/ssl/adapter.py` — `parse_query_params` import, `self.query_params` in `__init__`, `?` split in `_parse_connection_string`, `expiring-within` fallback in `check()`, `get_schema()` query_params dict
- `reveal/cli/routing/uri.py` — `_build_render_opts` query_params kwarg, `_handle_check_mode` passes adapter.query_params; `handle_uri` sort dedup guard
- `reveal/adapters/cpanel/adapter.py` — `get_structure()` OR-merge for dns_verified/check_live; `get_schema()` and `get_help()` updated
- `reveal/docs/guides/QUERY_SYNTAX_GUIDE.md` — Step 4 inline comment: `--search` → `?name~=` rename note
- `reveal/docs/guides/QUERY_PARAMETER_REFERENCE.md` — Quick Reference, cpanel section, Adapters Without section
- `reveal/adapters/help_data/ssl.yaml` — query_params block, flag notes, URI examples
- `tests/test_ssl_adapter.py`, `tests/test_cpanel_adapter.py` — 9 new tests

---

## [0.78.0] - 2026-04-13 (session celestial-hydra-0413)

### Added
- **`--around N`: verbatim context centered on a line** — `reveal file.py :123 --around` prints ±20 lines (default) around the target with a `▶` pointer. `--around 10` adjusts the window. Eliminates the mental arithmetic of manually computing a line range. Requires a `:LINE` element; errors with a clear message otherwise.
- **`--ifmap`: branching skeleton for a line range** — `reveal file.php :878-2130 --ifmap` shows only IF/ELIF/ELSE/SWITCH nodes from `--outline`'s output, filtered by keyword. Works on named functions (`reveal file.py myfunc --ifmap`) and flat procedural files. Optionally scoped with `--range`.
- **`--catchmap`: exception skeleton for a line range** — Same as `--ifmap` but filtered to TRY/CATCH/EXCEPT/FINALLY keywords. Equivalent to `probe catchmap`.
- **`--exits`: exit-node list** — `reveal file.php :657-2200 --exits` collects all return/raise/throw/break/continue nodes in a range, plus `die()`/`exit()` language-construct calls (for PHP). Returns kind, line, and first-line text for each.
- **`--flowto`: exit-node list + reachability verdict** — Same output as `--exits` plus a verdict line: `✓ CLEAR` (no exits), `~ CONDITIONAL` (only break/continue), `⚠ BLOCKED` (hard return/raise/exit). Equivalent to `probe flowto`.
- **`--deps`: refactoring pre-flight — variables flowing in** — `reveal file.php :1136-1463 --deps` identifies variables whose first event in the range is a READ (meaning they were set before the range), making them candidates for function parameters on extraction. Shows first-read line and first-write line (or "never written in range").
- **`--mutations`: refactoring pre-flight — variables written and read after** — `reveal file.php :1136-1463 --mutations` identifies variables written in the range that are read after it — candidates for return values on extraction. Together with `--deps`, this is a complete function-extraction pre-flight.
- **Flat-file support for `--varflow` and `--calls`** — Previously these two flags required a named function element and failed with "Error: could not find function…" on flat procedural files (PHP, shell scripts, etc.). Now: (a) any `:LINE-RANGE` element falls back to `root_node` instead of erroring; (b) omitting the element entirely (e.g., `reveal file.php --varflow errormsg`) synthesizes `:1-N` covering the whole file. The `nav.py` functions already accepted any tree-sitter node — the limitation was purely in the CLI dispatch layer (`file_handler.py`).

### Changed
- **`--calls` is now optional-arg** (`nargs='?'`) — `reveal file.php :477-531 --calls` (no range after the flag) uses the element's line range as the scope. `reveal file.py myfunc --calls 89-120` (explicit range) continues to work unchanged.

### Tests (68 new)
- `TestCollectExits` (13) — return/raise/break/continue detection, range filtering, root-node acceptance, die/exit call detection
- `TestRenderExits` (8) — empty, formatted, verdict variants (CLEAR/CONDITIONAL/BLOCKED)
- `TestRenderBranchmap` (4) — empty, formatted, single-line range, depth indentation
- `TestAllVarFlow` (6) — dict return, known vars, event format, range limits, sorted events, root-node acceptance
- `TestCollectDeps` (8) — required fields, sorted order, param detection, non-param exclusion, write info, no-deps case, range limit
- `TestCollectMutations` (7) — required fields, sorted order, result detection, after-write ordering, no-mutations case, range limit
- `TestRenderDeps` (4) — empty, dep without write, dep with write, multiple deps
- `TestRenderMutations` (3) — empty, single, multiple
- `TestIfmapCatchmapFiltering` (4) — keyword exclusion for ifmap/catchmap, depth preservation, render output
- `TestFlatFileFallback` (7) — all six nav functions accept root_node as scope_node
- `TestCollectIdentifierNames` (4) — identifier discovery, range limiting, frozenset type, empty range

### Files Changed
- `reveal/adapters/ast/nav.py` — 8 new functions: `collect_exits`, `_collect_identifier_names`, `all_var_flow`, `collect_deps`, `collect_mutations`, `render_branchmap`, `render_exits`, `render_deps`, `render_mutations`
- `reveal/cli/parser.py` — 7 new flags: `--around`, `--ifmap`, `--catchmap`, `--exits`, `--flowto`, `--deps`, `--mutations`; `--calls` changed to `nargs='?'`
- `reveal/file_handler.py` — `_has_nav_flag()` extended; `_dispatch_nav()` extended with 6 new branches + Change A (root_node fallback); `handle_file()` Change B (flat-file element synthesis)
- `reveal/docs/AGENT_HELP.md` — nav task section fully rewritten; quick-reference table extended; version history updated
- `tests/adapters/test_ast_nav_probe_features.py` — new test file, 68 tests

---

## [0.77.2] - 2026-04-13 (session slate-shine-0413)

### Added
- **Bash/Shell: top-level variable assignments now extracted as structure** — `BashAnalyzer` previously only extracted function definitions, leaving flat worker scripts (no functions, just config vars + a loop) with "No structure available." Now overrides `get_structure()` to walk direct children of the program root for `variable_assignment` nodes. Values truncated at 60 chars. Only captures top-level vars — assignments inside functions, loops, and `if` blocks are excluded to avoid noise. Validated on 14 real-world `.sh` files across workers and bin/ tools. 3 new tests.
- **Small-file fallback: files ≤50 lines with no structure show full content** — Instead of "No structure available for this file type," files under 50 lines are rendered inline with line numbers using `format_with_lines`. Covers entrypoint scripts, minimal deploy scripts, and other tiny files where a `Read` round-trip would be pure overhead.
- **"No structure available" now includes line count** — For files >50 lines with no extractable structure, the message becomes `"No structure available for this file type (N lines)"` so agents can make an informed decision about whether a `Read` is worth it without a separate metadata call.

### Tests
- `test_extract_variables_no_functions` — flat script, vars extracted, inner-loop var excluded
- `test_extract_variables_with_functions` — both vars and functions present
- `test_variable_value_truncation` — 80-char value truncated to 60 with `...`
- `test_empty_structure_large_file_prints_no_structure_message` — line count in message
- `test_empty_structure_small_file_shows_content` — full content rendered, no "No structure" text

6 new tests. Existing `test_empty_structure_prints_no_structure_message` split into the two above.

---

## [0.77.1] - 2026-04-11 (sessions legendary-mountain-0411, hellfire-xenon-0411)

### Fixed
- **`ssl:// --check --probe-http` was silently ignored** — `probe_http` was missing from `_build_check_kwargs` in `cli/routing/uri.py`, so the flag was parsed by argparse but never forwarded to `SSLAdapter.check()`. The redirect check produced no output and no change in exit code. Fixed by adding `add_if_supported('probe_http')` alongside the other check kwargs (`advanced`, `validate_nginx`, `local_certs`, `expiring_within`). Regression test added: `test_routing_passes_probe_http_to_check`. Resolves BUG-155.

### Tests
- **B002/B003/B004 rule tests were entirely wrong** — test classes in `test_bug_rules.py` had inputs for the wrong violations (flake8 equivalents: None comparison, mutable defaults, unused loop vars) instead of the actual rules (`@staticmethod+self`, oversized `@property`, `@property` without return). All three only asserted `isinstance(list)` so they always passed. Replaced with correct detection and allows tests. B001 vacuous `isinstance` check tightened to assert count.
- **Tautological tests removed across 5 files** — deleted 13 `*_exist`/`*_types` tests in `test_defaults.py`, 4 redundant top-level import tests, 3 wrong initialization tests, 1 mock-only test, 1 no-assertion test; `test_env_overrides_count` tightened from `>= 6` to `== 6`; public API used instead of internal `_ADAPTER_REGISTRY` dict.

Net: -97 lines of test code, 7662 passing.

---

## [0.77.0] - 2026-04-11 (session turquoise-ember-0411)

### Added
- **`ssl:// --check --probe-http`: HTTP→HTTPS redirect is now a first-class check item** — Previously `--probe-http` was silently ignored when combined with `--check` (the routing layer exited early for check mode). Now `SSLAdapter.check()` accepts `probe_http=True` and passes it to `check_ssl_health()`, which runs `_check_http_redirect()` and appends it to the checks list. A failing redirect elevates overall exit code to 2. Redirect check reports full chain, hop count, and final URL. `--probe-http` continues to work standalone (structure mode) with its security header display (HSTS, CSP, X-Frame-Options, X-Content-Type-Options) unchanged.
- **`ssl:// --check --advanced`: cipher suite now reported alongside TLS version** — `_check_tls_version()` already opened a live TLS socket but discarded `ssock.cipher()`. Now captures cipher name and bits; message format: `Using TLSv1.3 / TLS_AES_256_GCM_SHA384 (256-bit) (recommended)`. Fields `cipher_name` and `cipher_bits` added to check result for JSON consumers.

### Documentation
- `ssl.yaml`: `--probe-http` added to flags, cli_flags, examples (standalone + combined with `--check`), new "Full TLS + Redirect Audit" workflow, two new anti-patterns, `--advanced` description updated to mention cipher.
- `AGENT_HELP.md`: new "Live TLS + redirect checks" block with example output for both features.
- `SSL_ADAPTER_GUIDE.md`: Advanced Health Checks section updated for cipher, new "HTTP→HTTPS Redirect Check" section, Version 1.3.0 entry.

9 new tests, 7682 passing.

---

## [0.76.3] - 2026-04-11 (session burning-nebula-0411)

### Fixed
- **BACK-145: `nginx://` bare URI now works** — `NginxUriAdapter.__init__` was raising `TypeError` on empty connection string, blocking the `_default_from_uri` dispatch chain before the overview path was reached. Empty string is now normalized to `"nginx://"`. `reveal nginx://` and `reveal nginx:// --audit` work as documented. 1 test updated (`test_empty_is_overview`). Resolves BACK-145.
- **BACK-146: `autossl://` bare URI now works** — Same root cause as BACK-145. `AutosslAdapter.__init__` now normalizes empty string to `"autossl://"` instead of raising `TypeError`. `reveal autossl://` lists available timestamps as documented. 1 test updated (`test_no_arg_is_list_runs`). Resolves BACK-146.
- **BACK-152: `reveal --check` deprecation hint removed** — The runtime `hint:` print to stderr is gone; `--check` still routes to `run_check`. The hint was already removed from help docs (BACK-142, zogipo-0410); now the runtime matches. Resolves BACK-152.
- **BACK-148: `letsencrypt:// --check-duplicates` clean result no longer shows full cert inventory** — When no duplicates are found and `--check-orphans` is not also requested, the full cert table is suppressed and only `✅ No duplicate-SAN certs found.` is printed. Resolves BACK-148.

### Changed
- **BACK-150: `letsencrypt://` inventory sorted by expiry** — Certs now sorted `days_until_expiry` ascending (imminent expirations first). Error certs (no expiry field) sort to the end. Previously alphabetical, which required scanning the full list to find near-expiry certs. Resolves BACK-150.

### Documentation
- **BACK-147: `letsencrypt://` JSON schema documented in `reveal help://letsencrypt`** — Added note listing cert object fields (`name`, `cert_path`, `common_name`, `san`, `days_until_expiry`, `not_after`, `is_expired`, `issuer`). Field is `days_until_expiry` (int), not `days_remaining` (which does not exist). Resolves BACK-147.
- **BACK-149: `--check-orphans` cPanel limitation documented** — Added note to `reveal help://letsencrypt` explaining that on cPanel servers, nginx `ssl_certificate` directives point to `/var/cpanel/ssl/apache_tls/`, not `/etc/letsencrypt/`. All LE certs appear orphaned even when active. Alternative: `reveal cpanel://USER/ssl`. Resolves BACK-149.
- **BACK-154: `--select`/`--ignore` already implemented** — `reveal check <path> --select N004 --ignore N011,E501` already works (added in prior session). Resolves BACK-154.
- **BACK-151: `cert_expiry_days` null for `incomplete` domains is correct** — `cert_expiry_days` is legitimately null when AutoSSL didn't process the cert (e.g., `incomplete` status — cert still valid, no renewal triggered). Field is `cert_expiry_days`, not `days_remaining`. Already documented as `['number', 'null']` in schema. Resolves BACK-151.

7673 tests passing, 0 new tests (all changes are docs/UX/routing).

---


## [0.76.2] - 2026-04-10 (session fiery-goddess-0410)

### Changed
- **`autossl://DOMAIN` row cap** — output capped at 20 most recent rows by default; `--all` flag bypasses cap. 300-row walls for chronic failures were obscuring the pattern. When truncated, shows "… N older runs not shown  (use --all to see full history)".
- **`autossl://DOMAIN` richer summary line** — always shows `✅ 0 ok` even when zero; the zero-ok count is the key signal for chronic failures. Other buckets shown only when non-zero. Also now counts `dcv_failed` entries (tls_status=None + impediments) in the summary dict.
- **`autossl://DOMAIN` failing-since line** — when ok==0, prints "Failing since: YYYY-MM-DD (oldest available run)" at top of output, derived from the true history floor pre-truncation. Previously required scrolling to the bottom of 300 rows.

6 new tests, 73 autossl tests total, 7,673 total passing.

---

## [0.76.1] - 2026-04-10 (session passing-breeze-0410)

### Fixed
- **`autossl://DOMAIN` renderer crash on `None` tls_status** — `_render_domain_history` now uses the same `tls_status or dcv_failed/unknown` fallback as `_render_domain_table`. Triggered on real gateway data where dcv_failed domains have `tls_status: None`. 1 new test.

---

## [0.76.0] - 2026-04-10 (session passing-breeze-0410)

### Added
- **BACK-144: `autossl://DOMAIN` domain history drill-down** — new URI mode that searches all AutoSSL runs for a specific domain and returns its full TLS history across runs. Answers "is this domain always failing or just this run?" `_parse_connection_string` detects dots to distinguish domain names from timestamps. New `_domain_history_structure` method, `autossl_domain_history` output type, `_render_domain_history` table renderer (run | user | status | expiry | detail). `get_schema` and `get_help` updated with new URI syntax, output type schema, and examples. 13 new tests in `TestAutosslDomainHistory`. 7,666 passing.

---

## [0.75.2] - 2026-04-10

### INF Investigation Feedback — Bug Fixes + UX (zogipo-0410)

#### Fixed
- **BACK-138: `letsencrypt://` bare URI now accepted** — `LetsEncryptAdapter.__init__` no longer raises `TypeError` on empty connection string. Matches `letsencrypt://` examples in all help docs and schema. 1 updated test (`test_empty_string_is_accepted`).
- **BACK-139: `autossl://` JSON `detail` field populated** — `_build_user_list` in `parser.py` now synthesizes `detail` from `defect_codes` + `impediments` (e.g. `"CERT_HAS_EXPIRED, DCV:TOTAL_DCV_FAILURE"`). Previously empty in JSON; text renderer built it on-the-fly. 4 new tests in `TestParseRunDetailField`.
- **BACK-136: `--cpanel-certs` alias noise eliminated** — `_handle_cpanel_certs` now uses `canonical_only=True` by default, skipping www/mail/alias server_name variants that never have individual disk certs. `--all` flag restores full alias output. `--only-failures` suppresses `missing` rows (no disk cert = not a failure). 3 new tests in `TestCpanelCerts`.

#### Documented / Exposed
- **BACK-140/141: `autossl://` `--user` and `--only-failures` surfaced** — both were already implemented in `get_structure`/`_apply_autossl_filters` but absent from `get_schema` cli_flags and `get_help` examples. Added to both, plus new `get_help` examples: `--user=USERNAME`, `--only-failures`, combined form.
- **BACK-143: `cpanel://USERNAME/full-audit` added to `get_help`** — was in `get_schema` and implemented, missing from `get_help` examples and elements dict. Added.

#### Help / Docs
- **BACK-142: nginx help updated to use `reveal check` form** — `nginx_uri.yaml` notes/workflow steps and nginx adapter next-step strings updated from deprecated `--check` to `reveal check <path>` / `reveal check ssl://domain`.


## [0.75.1] - 2026-04-10

### Doc Hygiene + Pre-Release Tooling (gladiator-overlord-0409)

#### Fixed
- **15 broken links** — wrong subdirectory paths from doc reorg (README, ROADMAP, CHANGELOG, HTML_GUIDE, XLSX_ADAPTER_GUIDE, SCAFFOLDING_GUIDE)
- **13 internal-docs references removed** — CONTRIBUTING, ROADMAP, CALLS_ADAPTER_GUIDE, OUTPUT_CONTRACT, DUPLICATE_DETECTION_GUIDE
- **10 TIA/personal leaks anonymized** — company names, CLI commands, hardcoded paths in ROADMAP, AGENT_HELP, CLAUDE_ADAPTER_GUIDE, NGINX_GUIDE
- **INDEX.md stale adapter count** — updated from "17 guides + 1 roadmap" to "22 files"

#### Added
- **`scripts/check_doc_hygiene.py`** — pre-release checker: broken links (via `reveal --links`), internal-docs references, TIA/personal leak patterns. Cross-file anchor validation to avoid false positives. Exits non-zero on issues.
- **Pre-release step 6/9** — `check_doc_hygiene.py` wired into `pre-release-check.sh`

## [0.75.0] - 2026-04-09

### cPanel Domain Types + SSL Mismatch UX + Security Fix (heroic-minotaur-0409, pavako-0409)

#### Added
- **BACK-128: Authoritative domain type detection** — `_parse_main_domain_types()` reads cPanel `main` file (`/var/cpanel/userdata/USER/main`) for `main_domain`, `addon_domains`, `sub_domains`, `parked_domains` lists. Parked domains now correctly detected instead of being invisible. Falls back to filename heuristic when main file absent. 12 new tests.
- **BACK-133: Cert store path + wildcard hint on hostname mismatch** — `_check_hostname_match` results now include `cert_store_path` (`/var/cpanel/ssl/apache_tls/DOMAIN/`), `wildcard_candidate` (`*.parent.tld`), and `wildcard_note` (explains coverage). Renderer shows hints inline. 6 new tests.

#### Fixed
- **RFC 6125 wildcard SAN matching** — `_hostname_matches_san` used `host.endswith(san[1:])` which let `*.example.com` incorrectly match `deep.sub.example.com`. Fixed to enforce single-level matching per RFC 6125 §6.4.3. 7 new tests.
- **BACK-129: Backtick heading match** — `_find_heading_match()` now matches headings containing inline code (backticks).
- **BACK-130: Code fence section truncation** — `_section_end()` tracks fence state; `#` inside code blocks no longer treated as headings.
- **BACK-131: `--domain` not-found message** — clear error when domain filter matches nothing.
- **BACK-132: `cpanel://help/api` reference** — help topic now documented and accessible.

#### Refactored
- Extracted `_find_heading_match()` from `extract_element()` (102→86 lines). Moved inline `import sys` to module top.

#### Tests
- 61 new tests across 4 commits (540 tests in cpanel/ssl/markdown test files; 7480 full suite).

## [0.74.0] - 2026-04-07

### Test Coverage + Doc Quality (revealed-sphinx-0407)
- **BACK-127 test coverage** (`tests/test_claude_adapter_gaps.py`, `tests/test_claude_renderer.py`): 22 new tests covering `get_message_range()` (type, metadata filtering, 1-indexed turns, raw message_index, total count, empty input), `_post_process_message_range` (no-slice, range slice, open-ended range, filtered_from, None guard), and `_render_claude_message_range` (header with/without range, open-ended header, user/assistant text, tool-only turns, truncation, `?full`/`--verbose` equivalence, filtered_from, tool_result count).
- **CLAUDE_ADAPTER_GUIDE.md doc fixes**: duplicate element numbering corrected (`agents` was mislabeled §11, now §12); new `### 13. chain` element added to Elements Reference documenting `/chain` route (syntax, example, output fields, notes on cycle detection and README frontmatter traversal, `--base-path` hint); header updated from "eleven" to "thirteen elements".

### claude:// UX Fixes (hologram-solar-0407)
- **N1 — Word-boundary search** (`?word`): cross-session `?search=ICT` no longer returns 2706 false positives from "picture", "critical", etc. Add `?word` to any `claude://sessions/?search=` query for `\bTERM\b` semantics. Phase 1 grep stays substring (speed); word-boundary filter applied in phase 2. (`analysis/search.py`, `analysis/messages.py`)
- **N2 — `?full` on `/assistant`**: `reveal claude://session/NAME/assistant?full` disables the 600-char per-message truncation. (`adapter.py`, `renderer.py`)
- **N3 — Tool-only turn display**: `/assistant` no longer shows dead-end `(tool calls only, no text)`. Tool-only turns now render one-line summaries: `Agent → research strategies`, `Write → STRATEGIES.md`. (`renderer.py`)
- **N4 — `message/N` tool_use params**: `message/N` now shows key input params for common tools — `file_path` + content size for Write, `file_path` + old→new char counts for Edit, `command` for Bash, `prompt` for Agent, `pattern` for Glob/Grep. (`renderer.py`)
- **N5 — `tool_result` content visible**: `message/N` now renders `tool_result` blocks (content preview, 500 chars). Per-session `?search=` now searches inside tool_result content. (`renderer.py`, `analysis/messages.py`)
- All 477 claude adapter tests pass; full suite 7,325 passed.

### BACK-127 + full/verbose UX consistency (intergalactic-moon-0407)
- **`/message --range` route**: `reveal claude://session/NAME/message --range 10-20` returns interleaved user+assistant turns. Open-ended `--range 300-` also supported. (`adapter.py`, `analysis/messages.py`, `renderer.py`)
- **`?full` and `--verbose` now equivalent** across `/assistant`, `/messages`, and `/message`: previously `/assistant` only respected `?full` and `/messages` only respected `--verbose`. Both flags now check both mechanisms. (`renderer.py`)
- **Parser: open-ended `--range N-`**: `--range 300-` stores `(300, None)`; `_slice_list` naturally handles it via `items[n-1:None]`. (`cli/parser.py`)
- **`test_check_flag` updated**: test was using `handle_file` + `args.check=True` (removed in ethereal-witch-0407 refactor); updated to call `run_check` directly. (`tests/test_routing.py`)
- **`CLAUDE_ADAPTER_GUIDE.md` updated**: §11 documents `/message --range` syntax, examples, range indexing rules, `?full`/`--verbose` equivalence note.

### Documentation (oceanic-sea-0407)
- **9 critical doc errors fixed**: CI_RECIPES exit codes unswapped, SSL pipeline double-prefix removed, NGINX N008–N012 descriptions added, SQLITE "planned feature" label stripped, OUTPUT_CONTRACT ghost commands removed, HELP_SYSTEM_GUIDE decorator API fixed, ANALYZER_PATTERNS import fixed (2 locations), AGENT_HELP token cost corrected (~12K→~26.5K)
- **Batch count/version sweep**: adapter count 22→23, language count "190+"→"80", N rules 7→12 in AGENT_HELP, line counts updated across INDEX/README, deprecated `--check` flag replaced with `reveal check` subcommand in RECIPES/CONFIGURATION_GUIDE, phase/session footers stripped from 3 guides
- **New doc**: `DEPENDS_ADAPTER_GUIDE.md` — first complete guide for `depends://` (Quick Start, URI syntax, 5 workflows, limitations, FAQ, Graphviz output)
- **Archived**: `CODEBASE_REVIEW.md` and `XLSX_POWERBI_EXPANSION.md` moved to `internal-docs/archived/guides/`; unique sections from CODEBASE_REVIEW extracted into RECIPES.md (multi-adapter patterns, token strategies, real-world scenarios)
- `depends://` registered in `help.py` STATIC_HELP
- Commit: `aa4e6f7` — 28 files, +707/-2075 lines; all 7,325 tests pass

### Schema Fixes (fubunu-0407)
- **7 adapter schema gaps closed** (Tier 3 from DOC_REVIEW_2026-04-06): `get_schema()` now matches implemented behavior for agents consuming machine-readable schemas
  - `claude://`: added `?tokens` param (token usage breakdown)
  - `xlsx://`: added `powerquery`, `names`, `connections` params
  - `ssl://`: added `--summary` to `_SCHEMA_CLI_FLAGS`
  - `mysql://`: added 5 missing elements (`errors`, `databases`, `indexes`, `slow-queries`, `health`)
  - `letsencrypt://`: added `common_name`, `issuer` fields to cert items in output type schema
  - `stats://`: added `check_issues` field to `stats_file` quality output schema
  - `json://`: added `sort`, `limit`, `offset` result control params (already documented in notes)
  - `markdown://`: `aggregate=field` confirmed present (pre-existing, DOC_REVIEW false positive)
- **QUERY_PARAMETER_REFERENCE.md expanded**: added `depends://`, `xlsx://`, `cpanel://` sections with full param docs; expanded `claude://` from 3 to 9 params; added `autossl://`, `letsencrypt://`, `nginx://` to no-params section; updated Quick Reference table from 14 to 21 adapters

### Check Exit Code Fix (ethereal-witch-0407)
- **`reveal check file.py` now exits 1 on violations** (`reveal/cli/commands/check.py`, `reveal/checks.py`): Single-file mode was silently bridging through `handle_file` → `_dispatch_special_flags` and ignoring the violation count. Fixed by routing single files directly through `run_pattern_detection` in `run_check`, matching directory-mode behavior. `run_pattern_detection` now returns `len(detections)`.
- **`--stdin --check` and `@file --check` now exit 1 on violations** (`reveal/cli/handlers/batch.py`): `handle_stdin_mode` accumulated no violation count from file paths — `_process_stdin_file` returned `None` and the function always ended with `sys.exit(0)`. Fixed: `_process_stdin_file` takes `is_check_mode` param, calls `run_pattern_detection` directly when set, returns violation count; `handle_stdin_mode` accumulates total and exits `1 if total_violations else 0`. Enables `git diff --name-only | reveal --stdin --check` as a CI gate.
- **Dead code removed**: `args.check` branch in `_dispatch_special_flags` (`file_handler.py`) — unreachable from all normal paths after above fixes. Removed.
- **Docs updated**: `SUBCOMMANDS_GUIDE.md` exit code table corrected (removed single-file always-exits-0 caveat); `CI_RECIPES.md` added "Changed-Files Quality Gate" recipe using `git diff --name-only | reveal --stdin --check`.
- **9 new tests**: `test_check_subcommand_exits_1_with_violations`, `test_check_subcommand_exits_0_no_violations`, `test_stdin_check_exits_1_with_violations`, `test_stdin_check_exits_0_no_violations`, `test_at_file_check_exits_1_with_violations`, `test_at_file_check_exits_0_no_violations` (+ 3 prior from toxic-force). Exit code 1 now consistent across all `reveal check` invocation forms.
- **Note**: The toxic-force-0407 CHANGELOG entry for `SUBCOMMANDS_GUIDE.md` ("exit code 1 is directory-mode only; single-file always exits 0") documented the behavior accurately at the time — it was a documentation-of-a-bug pass. This entry is the code fix.

### Documentation + Code (toxic-force-0407)
- **Doc audit Tier 2 complete**: all remaining 10 open items from DOC_REVIEW_2026-04-06 resolved
  - `AST_ADAPTER_GUIDE.md`: version heading v1.0→v1.1; stale "McCabe coming soon" limitation removed (tree-sitter implementation shipped)
  - `STATS_ADAPTER_GUIDE.md`: example quality score calculation now includes Penalty 5 (check_issues row)
  - `MARKDOWN_GUIDE.md`: removed `broken` from `--link-type` valid values (never a valid type)
  - `REVEAL_ADAPTER_GUIDE.md`: `reveal.py (310 lines)` → package reference; V001–V006 → V001–V023+
  - `IMPORTS_ADAPTER_GUIDE.md`: removed hardcoded `"version": "0.30.0"` from all doc examples
  - `SUBCOMMANDS_GUIDE.md`: exit code section now correctly states that code 1 is directory-mode only; single-file always exits 0
  - `ADAPTER_AUTHORING_GUIDE.md`, `ENV_ADAPTER_GUIDE.md`, `PYTHON_ADAPTER_GUIDE.md`, `ELIXIR_ANALYZER_GUIDE.md`: confirmed already correct (pre-existing fixes or false positives)
- **Code bug fix**: `reveals/adapters/imports.py` — removed hardcoded `'version': '0.30.0'` from metadata dict (was emitting stale release version in structured output)

## [0.73.0] - 2026-04-06 (liquid-carnage-0406)

### Added
- **`depends://` adapter — inverse module dependency graph** (`reveal/adapters/depends.py`): New 23rd adapter answering "what imports this module?" by inverting the same graph built by `imports://`. `depends://file.py` lists all files that import it with file/line/names/type. `depends://dir/` produces a ranked summary of most-imported modules in that directory. `?top=N` limits results. `?format=dot` emits GraphViz DOT for visualization. Scans from project root (via `find_project_root`) so cross-directory importers are visible. Reuses `ImportGraph.reverse_deps` which is already computed as a side effect of forward graph construction — no additional graph-walk cost. Added task section to AGENT_HELP.md and recipe to RECIPES.md.

### Fixed
- **`stats://` quality score now reflects check rule detections** (`reveal/adapters/stats/metrics.py`, `reveal/adapters/stats/queries.py`): Previously `calculate_quality_score` used only code metrics (complexity, function length, nesting), so a file with 30+ check issues would still score 100/100. Now `_count_check_issues` runs `RuleRegistry.check_file` with the already-computed `structure` and `content` (no re-parsing), counts detections by severity, and passes them to `calculate_quality_score` as `check_issue_counts`. Penalty formula: CRITICAL=10 pts, HIGH=5 pts, MEDIUM=2 pts, LOW=0.5 pts, capped at 40 total. The PHP probe file (30 issues) now scores 79 instead of 100.
- **`quality.check_issues` exposed in per-file stats output**: `calculate_file_stats` now includes `check_issues: int` in the `quality` dict, making the issue count visible in `stats://` output alongside the score.
- **`check_penalties` configurable** via `check_issues` section in `.reveal/stats-quality.yaml` or `~/.config/reveal/stats-quality.yaml`.
- **PHP anonymous class detection** (`reveal/treesitter.py`): Added `anonymous_class` to `CLASS_NODE_TYPES`. PHP 8's `new class extends Foo { ... }` syntax was invisible to `_extract_classes` — `stats://` reported `Classes: 0`, `--outline` showed methods without parent context, and class extraction by name failed. Now surfaces as `anonymous(Foo)@L{line}` (or `anonymous@L{line}` when no base class). Also added to `PARENT_NODE_TYPES` and `ALL_ELEMENT_NODE_TYPES`.
- **D001 false positives on same-named PHP class methods** (`reveal/treesitter.py`): Consequence of the anonymous class fix. D001's `class_for` lookup now finds the enclosing anonymous class, so identically-named methods in different anonymous classes are correctly scoped and not flagged as duplicates.
- **PHP function call detection** (`reveal/treesitter.py`): Added `function_call_expression` to `CALL_NODE_TYPES`. PHP uses this node type for bare function calls — previously `calls://` returned empty results for all PHP targets.
- **`stats://` complexity always 1.00 for tree-sitter languages** (`reveal/adapters/stats/metrics.py`): `estimate_complexity` was ignoring the pre-computed `func['complexity']` and re-computing from keyword counting using the wrong key (`end_line` instead of `line_end`). Fix: use `func['complexity']` when present. Fallback corrected to use `line_end`.
- **`--outline` empty for closure-heavy functions** (`adapters/ast/nav.py`): Functions whose body consists entirely of inner closures now emit a `DEF`/`CLASS` item and recurse into the body.
- **`--scope` excluded enclosing `def`/`class` nodes** (`adapters/ast/nav.py`): Function and class definitions now appear as `DEF`/`CLASS` entries in the scope chain, outermost first.
- **`--scope` marker shows actual source line** (`adapters/ast/nav.py`): `▶ L{N}: <line text>` instead of a bare `is here` marker.

### Tests
- **49 new tests total**: 27 for `depends://` adapter (`tests/test_depends_adapter.py`); 7 for stats quality check penalties (`TestStatsQualityCheckPenalty`); 15 for PHP fixes (`TestPhpAnonymousClasses`, `TestPhpCallDetection`, `TestStatsComplexityFix`). **Test count: 7,299 → 7,348**.

## [0.72.3] - 2026-04-06 (magical-shrine-0406)

### Fixed
- **PHP anonymous class detection** (`reveal/treesitter.py`): Added `anonymous_class` to `CLASS_NODE_TYPES`. PHP 8's `new class extends Foo { ... }` syntax was invisible to `_extract_classes` — `stats://` reported `Classes: 0`, `--outline` showed methods without parent context, and class extraction by name failed. Now surfaces as `anonymous(Foo)@L{line}` (or `anonymous@L{line}` when no base class). Also added `anonymous_class` to `PARENT_NODE_TYPES` and `ALL_ELEMENT_NODE_TYPES` for `Class.method` extraction and line-based navigation.
- **PHP anonymous class naming** (`reveal/treesitter.py`): Added `_get_anonymous_class_name` helper that reads the `base_clause` child to generate descriptive names like `anonymous(NodeVisitorAbstract)@L144`. Modified `_extract_undecorated_classes` to invoke this fallback when `_get_node_name` returns `None` for `anonymous_class` nodes instead of silently skipping them.
- **D001 false positives on same-named PHP class methods** (`reveal/treesitter.py`): Consequence of the anonymous class fix. D001's `class_for` lookup now finds the enclosing anonymous class, so identically-named methods in *different* anonymous classes (e.g., `isScope`, `leaveNode`) are correctly scoped and not flagged as duplicates.
- **PHP function call detection** (`reveal/treesitter.py`): Added `function_call_expression` to `CALL_NODE_TYPES`. PHP uses this node type for bare function calls — previously `_extract_calls_in_function` found 0 PHP calls and `calls://` returned empty results for all PHP targets. The existing `_get_callee_name` fallback correctly resolves PHP `name` nodes, so no further change was needed there.
- **`stats://` complexity always 1.00 for tree-sitter languages** (`reveal/adapters/stats/metrics.py`): `estimate_complexity` was ignoring the pre-computed `func['complexity']` from `_build_function_dict` and re-computing from keyword counting using the wrong key (`end_line` instead of `line_end`), so `start_line == end_line`, yielding a single-line body and complexity = 1. Fix: use `func['complexity']` when present (all tree-sitter languages). Fallback keyword path corrected to use `line_end`.

### Tests
- **15 new tests for PHP fixes** (`tests/test_php_analyzer.py`): `TestPhpAnonymousClasses` (7 tests — anonymous class with/without extends detected, multiple classes, correct line bounds, D001 false-positive suppression, D001 still fires for real dups, named+anonymous coexist); `TestPhpCallDetection` (3 tests — function_call_expression captured, multiple calls, `name` node callee resolved); `TestStatsComplexityFix` (5 tests — pre-computed complexity used, zero complexity returned, fallback uses `line_end`, wrong key gives minimal, PHP complexity non-zero end-to-end). **Test count: 7,299 → 7,314**.

## [0.72.2] - 2026-04-06 (infinite-satellite-0406)

### Fixed
- **`--outline` empty for closure-heavy functions** (`adapters/ast/nav.py`): `_collect_outline` and `_collect_scope_interior` previously skipped `FUNCTION_TYPES` entirely via `continue`, producing a blank outline for functions whose body consists entirely of inner closures (e.g. `_walk_var` in nav.py itself). Fixed by emitting a `DEF`/`CLASS` labeled item at the current depth and recursing into the body at the next depth level — same treatment as any other scope node.
- **`--scope` excluded enclosing `def`/`class` nodes** (`adapters/ast/nav.py`): `_find_ancestors` had `node.type not in FUNCTION_TYPES` in its inclusion guard, so calling `reveal file.py :LINE --scope` on a line inside a closure produced a chain with no enclosing function context. Fixed by removing the exclusion — function and class definitions now appear as `DEF`/`CLASS` entries in the scope chain, outermost first.
- **`--scope` marker shows actual source line** (`adapters/ast/nav.py`, `file_handler.py`): The `▶ L{N} is here` marker now shows the stripped source text of the target line (`▶ L{N}: <line text>`), eliminating the need to cross-reference the file. Falls back to `is here` / `top level` when line text is unavailable.

### Documentation
- **`KEYWORD_LABEL` extended with function/class node types** — `function_definition`, `method_definition`, `class_definition`, and related cross-language variants now map to `DEF` / `CLASS` / `LAMBDA`, enabling readable labels in both `--outline` and `--scope` output.

### Tests
- `test_nested_function_skipped` renamed `test_nested_function_shown_as_def` — assertion inverted: `DEF` must appear in outline keywords.
- `test_closure_only_function_not_empty` added — verifies a function composed entirely of closures produces a non-empty outline with `DEF` entries.
- `test_scope_includes_enclosing_def` and `test_scope_closure_chain` added — verify `DEF` appears in scope chains and that nested closure chains surface both outer and inner `def` nodes before control-flow nodes.
- `test_render_scope_chain_empty_with_line_text` and `test_render_scope_chain_with_line_text` added — verify line text rendering in both empty-chain and chained cases.
- `test_outermost_ancestor_first` updated — outermost ancestor is now `DEF` (enclosing function), not `FOR`.

## [0.72.1] - 2026-04-06 (flux-goliath-0406, nadela-0406, slate-gem-0405)

### Added
- **M501: TODO/FIXME/HACK/XXX comment marker detection** (`reveal/rules/maintainability/M501.py`, BACK-103): New rule in the M5xx reserved range. Scans all file types, emits one LOW-severity detection per marker line. Excludes `reveal/templates/` and `reveal/adapters/demo.py` (intentional scaffolds). Supports `ignore_patterns` config key in `.reveal.yaml` to suppress specific marker lines (e.g. `# TODO: remove in v2.0`). 16 new tests. (session flux-goliath-0406)

### Fixed
- **Adapter count corrected to 22** (README, ARCHITECTURE, AGENT_HELP, QUICK_START, ADAPTER_CONSISTENCY, MCP_SETUP): `demo://` is an internal adapter excluded from production counts; the correct number is 22, not 23.
- **`domain/adapter.py` docstring: stale `TODO:` removed** — `whois` element docstring said `TODO: requires python-whois`; updated to `optional: pip install reveal[whois]`
- **`L001.py` stale TODO comment replaced** — `# TODO: Handle in L003 with framework routing` → factual comment. L003 already handles absolute paths.
- **`--pattern` typo removed from AGENT_HELP.md** — `reveal src/ --pattern --severity high` is wrong (`--pattern` doesn't exist); corrected to `--check --severity high`
- **Removed `--max-bytes` and `--max-depth` budget flags** — `--max-bytes` measured JSON bytes (not tokens) and was unpredictable; `--max-depth` was never implemented. Removed from parser, `apply_budget_limits`, URI routing, MCP server, tests, and all docs. `--max-items` and `--max-snippet-chars` remain.
- **Stale `--max-bytes`/`--max-depth` references scrubbed from docs** — `FIELD_SELECTION_GUIDE.md`, `ADAPTER_CONSISTENCY.md`, `ARCHITECTURE.md`

### Removed
- **`test.py` adapter and `test_test_adapter.py` deleted** — unregistered scaffold, never wired to registry, redundant with `demo.py`. Net -377 lines.

### Documentation
- **AGENT_HELP.md: L/M/F/T rule sections added** — Complete Rules Reference was missing all Link (L001–L005), Maintainability (M101–M105, M501), Frontmatter (F001–F005), and Type (T004) rules — 18 rules undocumented for agents.
- **AGENT_HELP.md: nav flags added to Quick Reference Card** — `--outline`, `--scope`, `--varflow`, `--calls` were missing from the table
- **AGENT_HELP.md: undocumented markdown flags documented** — `--broken-only`, `--inline`, `--section NAME`
- **AGENT_HELP.md: budget flags section added** — `--max-items` and `--max-snippet-chars` with correct behavior notes
- **AGENT_HELP.md: `-q`/`--no-breadcrumbs` noted** for scripting/agent use
- **AGENT_HELP.md/RECIPES.md: nav version tag corrected** from `v0.71.0+` to `v0.72.0+`

## [0.72.0] - 2026-04-05 (bright-mech-0405)

### Changed
- **`_walk_var` decomposed into inner functions** (`nav.py`) — complexity 35 / 113 lines reduced by extracting each node-type handler into a named closure: `_walk_assignment`, `_walk_named_expression`, `_walk_for`, `_walk_with`, `_walk_if_while`. The outer function becomes a readable dispatch; each handler is independently comprehensible. Public signature unchanged.
- **`handle_file` special-flag guards extracted** (`file_handler.py`) — 9 early-exit routing guards (`--extract`, `--check-acl`, `--validate-nginx-acme`, `--global-audit`, `--check-conflicts`, `--cpanel-certs`, `--diagnose`, `--validate-schema`, `--check`) moved into `_dispatch_special_flags(analyzer, path, output_format, args, config) → bool`. `handle_file` is now setup + one dispatch call + element/structure routing.

---

## [0.71.3] - 2026-04-05 (bright-mech-0405)

### Fixed
- **`--outline` behavioral fork documented in help text** (`parser.py`) — `--outline` silently produces completely different output with vs. without an element argument. The help string now explicitly states both modes: file-level hierarchical outline (no element) vs. control-flow skeleton of the named function (with element).

### Tests
- **Integration tests for `handle_file` nav dispatch path** (`test_cli_commands_integration.py`) — 3 new integration tests exercising the full `_has_nav_flag → _dispatch_nav → printed output` chain: `:LINE --scope` success path, `--scope` without element exits-1 error path, and element `--outline` produces control-flow keywords.
- **`_parse_line_range` edge cases** (`test_cli_commands_integration.py`) — 7 new unit tests documenting: valid range, single number, negative number falls back to defaults, `START > END` returned as-is, out-of-bounds returned without clamping, invalid string falls back, empty string falls back.

---

## [0.71.2] - 2026-04-05 (coastal-hurricane-0405)

### Fixed
- **`--varflow`: augmented assignment now emits READ + WRITE** (`nav.py`) — `x += 1` previously only emitted WRITE; it now correctly emits READ (current value consumed) then WRITE (new value stored). Deduplication updated to key on `(line, col, kind)` to allow both events at the same position.
- **Pre-existing bug: `id()`-based `processed` sets in `_walk_var`** — tree-sitter returns new Python wrapper objects on each node access, so `id()` comparisons never matched. All three `processed` sets (`assignment`, `for_statement`, `if_statement`) now use `(start_byte, end_byte)` for correct identity.
- **Depth guard inconsistency in outline** (`nav.py`) — `ALTERNATIVE_NODES` used `depth <= max_depth` (off-by-one: recurses into `depth+1 == max_depth+1`); `SCOPE_NODES` correctly used `depth < max_depth`. Unified to `<` throughout.
- **UX: `--scope`/`--varflow`/`--calls` without element now exit with a clear error** (`file_handler.py`) — previously silently fell through to normal file output with no indication the flag was ignored.

### Removed
- Dead `_condition_text` function (`nav.py`) — never called; `_node_label` already inlines the same truncation logic.
- Dead `_find_func` test helper (`test_ast_nav.py`) — never called (all callers used `_find_func_with_text`); body was also broken.

### Changed
- `SCOPE_NODES` frozenset deduplicated (`nav.py`) — `if_statement`/`for_statement`/`while_statement`/`finally_clause` were listed twice; overlap with `ALTERNATIVE_NODES` documented with an explanatory comment.
- **`_find_element_node` now supports `Class.method` syntax** (`file_handler.py`) — `reveal file.py MyClass.my_method --outline` previously failed silently with "could not find function"; now correctly resolves the method within the class using existing `PARENT_NODE_TYPES` + `_find_child_in_subtree` infrastructure. "Not found" error now includes a `Class.method` hint.

---

## [0.71.0] - 2026-04-05 (warming-tempest-0405)

### Added
- **Sub-function progressive disclosure** (`adapters/ast/nav.py`): four new CLI flags that close the gap between "here's the function signature" and "here are all 200 lines":
  - `--outline` on an element — control-flow skeleton of a function (`DEF → FOR → IF → TRY → EXCEPT/ELSE`) at configurable depth (default 3, `--depth N` to go deeper). Alternative branches (else/elif/except/finally) render at the same visual depth as their parent scope node.
  - `--scope` on a line reference — ancestor scope chain for a specific line (`reveal file.py :123 --scope`), outermost first, with `▶ L123 is here` marker.
  - `--varflow VAR` on an element — all reads and writes of a named variable scoped to a function, classified as `WRITE`, `READ/COND`, or `READ` in document order.
  - `--calls START-END` on an element — all call sites within a line range, with callee name and first argument.
- **CLI flags** (`cli/parser.py`): `--scope`, `--varflow VAR`, `--calls RANGE` added to navigation options group. Existing `--outline` reused (unchanged behavior when no element; new skeleton behavior when element is present).
- **45 new tests** (`tests/adapters/test_ast_nav.py`) covering all four nav functions and renderers.

---

## [0.70.2] - 2026-04-05 (hologram-harbinger-0405)

### Fixed
- **`--section` misclassified headings containing `.` as `Class.method` hierarchical extraction** (`display/element.py`): `_parse_element_syntax` used an unanchored regex `^[A-Za-z_]\w*\.[A-Za-z_]` that matched any text starting with `identifier.letter` — including markdown headings like `"rr.php sentinel locking"`. The trailing ` sentinel locking` was silently ignored, causing the extraction to split on the last dot and look for `php sentinel locking` within `rr`, always returning an error. Fixed by anchoring the regex end (`\w*$`), requiring both sides to be complete bare identifiers with no spaces. `Class.method_name` still works; headings with dots followed by spaces now correctly fall through to name-based heading extraction.

### Tests
- Added `test_heading_with_dot_and_spaces_not_hierarchical` and `test_heading_with_dot_and_dash_words_not_hierarchical` to `tests/test_display_element.py`.

---

## [0.70.1] - 2026-04-03 (sleeping-goddess-0403)

### Fixed
- **`--base-path` with surrounding quotes on Windows** (`cli/parser.py`): On Windows `cmd.exe`, single quotes are not shell metacharacters — they pass through literally, making `--base-path 'C:/Users/...'` resolve to a nonexistent path and `claude://` return 0 sessions. Fixed by adding `_strip_path_quotes()` as the `type=` converter for `--base-path` in argparse, stripping surrounding `'` or `"` at the input boundary. Also updated the help string to warn Windows users not to quote the path. UUID-named sessions returning 0 results was purely downstream of this bug — once the path resolves, UUID sessions list correctly (already handled by `_collect_sessions_from_dir` and `_find_conversation`).

---

## [0.70.0] - 2026-03-31 (expanding-mission-0331)

### Added
- **Full Claude adapter telemetry (Phases A–E)** — major upgrade to `claude://` URI adapter:
  - **`?tokens` route** (`claude://session/NAME?tokens`): token usage summary with input/output/cache breakdown and percentage stats
  - **`toolUseResult` error detection** (`get_workflow()`): Bash steps use `returnCodeInterpretation`; Agent steps use `status == "completed"`; all tools fall back to `is_tool_error()`
  - **`filePath` and `patches` in `/files`**: Edit/Write tool calls now surface the file path and patch content
  - **Glob/Grep call tracking**: `get_all_tools()` and `get_tool_calls()` now count and surface Glob/Grep calls with their patterns
  - **`/agents` sub-route** (`claude://session/NAME/agents`): lists all Agent tool calls with per-agent telemetry — `agent_type`, `status`, `duration_ms`, `token_count`, `tool_count`, `usage` (input/output/cache tokens), plus session-level `total_agent_tokens` and `total_agent_duration_ms`
  - **Agent support in `get_workflow()`, `get_all_tools()`, `get_files()`**: Agent steps gain `agent_type`, `duration_ms`, `token_count`, `tool_count` fields from TUR
  - **`result` block on `?tools=ToolName` calls**: Bash (`stdout`, `stderr`, `return_code_interpretation`), Edit/Write (`file_path`, `user_modified`), Glob (`filenames`, `num_files`, `truncated`)
  - **`caller_type: "direct"` on all tool entries**: consistent across `get_all_tools()` details and `get_tool_calls()` call entries

### Fixed
- **`reveal file.md --search "term"` crash** (`adapters/ast/analysis.py`): `analyze_file()` iterated over `structure.items()` without guarding against non-list values. Markdown's `get_structure()` returns metadata strings alongside the `headings` list — iterating over those strings yielded characters, causing `'str' object has no attribute 'get'`. Fix: skip non-list values and non-dict items. Markdown `--search` now correctly searches heading names.

### Docs
- `CLAUDE_ADAPTER_GUIDE.md`: documented `/agents` as element 11, added `?tokens` to Query Parameters, updated Key Capabilities

---

## [0.69.6] - 2026-03-31 (celestial-chimera-0331)

### Fixed
- **`reveal file.md --search "term"` crash** (`adapters/ast/analysis.py`): `analyze_file()` iterated over `structure.items()` without guarding against non-list values. Markdown's `get_structure()` returns metadata strings (`contract_version`, `type`, `source`, `source_type`) alongside the `headings` list — iterating over those strings yielded characters, causing `'str' object has no attribute 'get'` in `create_element_dict()`. Fix: skip non-list values and non-dict items in the iteration loop. Markdown headings (which carry `name` and `line`) now correctly participate in `--search` queries.

---

## [0.69.5] - 2026-03-31 (celestial-chimera-0331)

### Added
- **`caller_type: "direct"` on `?tools=ToolName` call entries** (`analysis/tools.py`): `get_tool_calls()` call entries now include `caller_type: "direct"`, consistent with `get_all_tools()` details. Completes Phase E.

---

## [0.69.4] - 2026-03-31 (quantum-knight-0331)

### Added
- **`claude://session/NAME/agents`** (`analysis/tools.py`, `adapter.py`): New `get_session_agents()` function and route. Returns `claude_agents` type — lists all `Agent` tool calls with per-agent telemetry: `agent_type`, `status`, `duration_ms`, `token_count`, `tool_count`, `usage` (input/output/cache tokens). Aggregates `total_agent_tokens` and `total_agent_duration_ms`. Prompt truncated to 200 chars. `agent_type` defaults to `"unknown"` when absent from TUR.
- **`caller_type` on tool details** (`analysis/tools.py`): `get_all_tools()` details entries now include `caller_type: "direct"` — all tool_use in a session file are from the main assistant thread.
- **`result` block on `?tools=ToolName` calls** (`analysis/tools.py`): `get_tool_calls()` now attaches a `result` field sourced from `toolUseResult` — Bash: `{stdout, stderr, interrupted, return_code_interpretation, backgrounded}`; Edit/Write: `{file_path, user_modified}`; Glob: `{filenames, num_files, truncated}`. Omitted when TUR absent or plain string.
- **Agent handling in `get_all_tools()`**: Agent tool calls were already included via the existing loop; no code change needed — confirmed by test.

### Changed
- **`get_workflow()` — Agent step shape** (`analysis/tools.py`): Agent steps gain `agent_type`, `duration_ms`, `token_count`, `tool_count` fields from TUR. Missing `agentType` emits `"unknown"`.
- **`get_workflow()` — precise `outcome` derivation**: Bash steps use `returnCodeInterpretation` first; Agent steps use `status == "completed"` → `"success"` / else → `"error"`. Falls back to `is_tool_error()` for all other tools.
- **`_extract_tool_detail()` — Agent support**: Returns `description` field (preferred) or first 200 chars of `prompt`. Previously returned `None` for Agent calls.

---


## [0.69.3] - 2026-03-31 (komile-0331)

### Changed
- **`/files` — `filePath` from `toolUseResult`** (`analysis/tools.py`): `_extract_file_operation()` now accepts an optional `tool_use_result` dict and uses `filePath` (Edit/Write) or `file.filePath` (Read) from the structured result when available, falling back to `input.file_path`.
- **`/files` — Glob/Grep matched files** (`analysis/tools.py`): `get_files_touched()` now also tracks files matched by Glob and Grep calls — each matched filename from `toolUseResult.filenames` is added as an operation with `operation: 'Glob'` or `'Grep'`. Renderer updated to display these sections.
- **`/files?patches=true`** (`analysis/tools.py`, `adapter.py`): New query param. When set, each operation entry gains a `patch` field — `structuredPatch` list (hunk objects) for Edit/Write, `null` for Read/Glob/Grep.

---

## [0.69.2] - 2026-03-31 (bayuzeso-0331)

### Added
- **`claude://` adapter — token visibility**: `get_overview()` now includes `token_summary` (input/output/cache tokens + hit rate) and `context` (cwd, git_branch, version) blocks. Overview renderer surfaces these as `Tokens:` and `Context:` lines.
- **`claude://session/NAME?tokens` route** (`analysis/overview.py`): New `get_token_breakdown()` function returns `claude_token_breakdown` — per-turn table of input/output/cache tokens with `cumulative_input` tracking context growth. Renderer formats as aligned table with totals.
- **`toolUseResult` integration** (`analysis/tools.py`): `_build_tool_use_result_map()` extracts the structured `toolUseResult` top-level field from user messages (paired 1:1 when a message has exactly one tool_result). `is_tool_error()` now accepts optional `tool_use_result` dict and checks `returnCodeInterpretation` first (`error`/`success`), falling back to `is_error` flag + regex. All callers (`extract_all_tool_results`, `_track_tool_results`, `calculate_tool_success_rate`) updated.
- **`outcome` and `backgrounded` on workflow steps** (`analysis/tools.py`): Each step in `get_workflow()` now has `outcome: 'success'|'error'` (from tool result lookup) and `backgrounded: True` when `backgroundTaskId` present. Workflow renderer shows `✗` suffix on errors and `[bg]` on backgrounded steps.

---

## [0.69.1] - 2026-03-31 (mighty-chimera-0330, emerald-crystal-0331)

### Fixed
- **`_dir_cache_key` stat mock bug** (`adapters/calls/index.py`): `Path.is_dir()` routes through the global `os.stat` singleton, so a test mock on `os.stat` captured every `is_dir()` check — including on `.py` files. Replaced `iterdir()+is_dir()` with `os.scandir()+entry.is_dir()`, which uses cached directory-entry type info and bypasses `os.stat`. Was failing on Linux and Windows.
- **`git://` pygit2 path separator on Windows** (`adapters/git/adapter.py:402`): `os.path.relpath()` returns backslashes on Windows; pygit2 tree and blame APIs require POSIX forward slashes. Fixed with `.replace(os.sep, '/')` — no-op on Linux/macOS, fixes `KeyError`/`ValueError` on Windows for `reveal git://./file.py?type=blame` from a subdirectory.
- **5 Windows path antipattern test fixes**: Hardcoded `/tmp/`, `/fake/` POSIX literals in assertions and `Path('/...')` mock attribute assignments replaced with platform-neutral equivalents. Covered: `test_display_outline`, `test_display_structure_coverage`, `test_git_adapter`, `test_imports`, `test_claude_adapter`.

### Added
- **`scripts/check_windows_compat.py`**: Grep-based antipattern checker that scans `tests/` for POSIX path literals in assertions and `Path('/...')` mock `.path` assignments. Wired into CI via `.github/workflows/test.yml` (`--warn` mode; flip flag to `--strict` to make violations blocking).

---

## [0.69.0] - 2026-03-30 (pearl-tone-0330, bright-nebula-0330, visible-cosmos-0330)

### Added
- **`REVEAL_CLAUDE_JSON` env var** (BACK-119): Explicit override for `~/.claude.json` path. When `REVEAL_CLAUDE_HOME` is set, `CLAUDE_JSON` now auto-derives from `CLAUDE_HOME.parent / '.claude.json'` — a single env var covers the whole user's Claude install (critical for SSH multi-user scenarios). `REVEAL_CLAUDE_JSON` provides an escape hatch for non-standard layouts. `claude://info` now reports `REVEAL_CLAUDE_JSON` in the environment override block.
- **`CONVERSATION_BASE` derives from `REVEAL_CLAUDE_HOME`** (BACK-121): When `REVEAL_CLAUDE_HOME` is set without `REVEAL_CLAUDE_DIR`, `CONVERSATION_BASE` now resolves to `CLAUDE_HOME / 'projects'` automatically. Previously it fell back to `_resolve_claude_projects_dir()` which ignored the override — in SSH scenarios, sessions were read from the wrong user's directory. `REVEAL_CLAUDE_DIR` still takes explicit precedence.
- **`--base-path` covers the full Claude install** (BACK-120): `reconfigure_base_path` now derives `CLAUDE_HOME`, `CLAUDE_JSON`, `PLANS_DIR`, `AGENTS_DIR`, and `HOOKS_DIR` from `path.parent` — a single `--base-path /path/to/.claude/projects` flag is sufficient to point all `claude://` resources at a different install. Previously only `CONVERSATION_BASE` was updated, leaving history, config, and plans reading from the local machine.

### Fixed
- **`calls://` hangs on projects with `.venv`** (visible-cosmos-0330): `collect_structures()` used `rglob('*')` with no directory exclusions, crawling `.venv/site-packages` and other non-project directories. For a project with a virtualenv this meant 11,500+ Python files analyzed instead of ~60, causing 90+ second hangs. Fixed by replacing `rglob` with `os.walk` that prunes `_SKIP_DIRS` (`.venv`, `venv`, `node_modules`, `site-packages`, `__pycache__`, etc.) at directory-entry time. Result: 0.8s vs 90s on the affected project.
- **`calls://` misses callers using `*foo(args)` starred-unpack syntax** (visible-cosmos-0330): tree-sitter Python parses `*foo(bar)` as `call(list_splat(*foo), bar)` — the list_splat node becomes the callee. `_get_callee_name` fell through to the text fallback and returned `'*foo'`, which never matched a lookup for `'foo'`. Fixed in `_get_callee_name` to unwrap `list_splat` and return the inner identifier. Also handles `*self.method(args)` where tree-sitter embeds `*` inside the attribute node text (fixed with `.lstrip('*')` on attribute callee text). Both cases now correctly tracked by the callers index.
- **`_dir_cache_key` only statted the root directory** (visible-cosmos-0330): On Linux, editing a file in a subdirectory only advances that subdirectory's mtime — not the root's — so the callers index cache served stale results after any nested file edit. Fixed to stat the root plus all immediate non-skipped subdirectories (O(subdirs), not O(files)).
- **`_extract_project_from_dir` hardcoded username**: a developer username was in the `_SKIP` set used to filter non-meaningful path components from encoded Claude project directory names. Removed — `_SKIP` now contains only generic path segment words (`home`, `src`, `projects`, `external`, `internal`, `git`).
- **TIA-specific boilerplate in session title extraction**: `'# TIA System Instructions'` removed from `_BOILERPLATE_PREFIXES` (both `adapter.py` and `analysis/overview.py`) — only the generic `'# Session Continuation Context'` prefix is now treated as auto-injected boilerplate.
- **`tia session badge` regex generalized**: `_extract_badge_from_messages` now matches `session badge "text"` (any CLI prefix), not just the `tia`-prefixed form.
- **`boot.` removed from session title skip list**: Only bare `boot` is skipped; `boot.` and other forms are returned as-is. `boot` skip applies in both `_extract_session_title` (overview.py) and `_parse_jsonl_line_for_title` (adapter.py).
- **TIA references cleaned from code/docs**: Removed `TIA-style` from `_find_conversation` docstring and `SESSIONS_DIR` class comment; removed `TIA session domain` from `get_help` `see_also`; updated `_extract_project_from_dir` docstring to use generic example paths.

---

## [0.68.0] - 2026-03-30 (pearlescent-paint-0328, icy-spear-0330, serene-storm-0330, expanding-planet-0330, pouring-snow-0330)

### Added
- **`claude://config`**: Reads `~/.claude.json` (per-install config). Shows project count, per-project MCP server names, and key feature flags (`autoUpdates`, `verbose`, etc.). `?key=<dotpath>` extracts a specific value. Secrets masked automatically. (`session: expanding-planet-0330`)
- **`claude://memory`**: Walks `~/.claude/projects/*/memory/` to list all memory files across projects. Shows type, description, and modified date (parsed from YAML frontmatter). `claude://memory/<project>` filters to one project. `?search=term` filters by content. (`session: expanding-planet-0330`)
- **`claude://agents`** / **`claude://agents/<name>`**: Lists or reads agent definitions from `~/.claude/agents/`. Parses frontmatter for name, description, tools, and model. (`session: expanding-planet-0330`)
- **`claude://hooks`** / **`claude://hooks/<event>`**: Lists hook event types from `~/.claude/hooks/`. Handles both file-style events (single script) and directory-style events (multiple scripts). Reads content of specific event scripts. (`session: expanding-planet-0330`)
- **`AGENTS_DIR` / `HOOKS_DIR` class attrs**: `ClaudeAdapter.AGENTS_DIR` = `CLAUDE_HOME / 'agents'`, `ClaudeAdapter.HOOKS_DIR` = `CLAUDE_HOME / 'hooks'`. (`session: expanding-planet-0330`)
- **`_parse_agent_frontmatter()` / `_mask_secrets()` helpers**: Shared by config, memory, and agents resources. (`session: expanding-planet-0330`)
- **21 new tests** across `TestClaudeConfig`, `TestClaudeMemory`, `TestClaudeAgents`, `TestClaudeHooks`. (`session: expanding-planet-0330`)
- **`claude://info`**: Diagnostic resource showing all resolved data paths (`~/.claude/`, projects, history, plans, settings, agents, hooks) plus active env var overrides. (`session: serene-storm-0330`)
- **`claude://settings`**: Reads `~/.claude/settings.json` with structured output. `?key=<dotpath>` extracts a nested value (e.g. `?key=permissions.additionalDirectories`, `?key=model`). (`session: serene-storm-0330`)
- **`claude://plans`** / **`claude://plans/<name>`**: List or read plans from `~/.claude/plans/`. Sorted by recency, shows title from first heading. `?search=term` filters by content. Individual plan reads return full markdown. (`session: serene-storm-0330`)
- **`PLANS_DIR` class attr**: `ClaudeAdapter.PLANS_DIR` = `CLAUDE_HOME / 'plans'`. (`session: serene-storm-0330`)
- **`claude://history`**: New resource exposing `~/.claude/history.jsonl` prompt history. Supports `?search=term`, `?project=path`, `?since=date` filters. Default shows 50 most recent prompts; `--all` for full scan. Output grouped by session for readability. (`session: icy-spear-0330`)
- **`CLAUDE_HOME` class attr**: `ClaudeAdapter.CLAUDE_HOME` resolves `~/.claude/` (with `%APPDATA%\Claude` Windows fallback). Override via `REVEAL_CLAUDE_HOME` env var. (`session: icy-spear-0330`)
- **`CLAUDE_JSON` class attr**: `ClaudeAdapter.CLAUDE_JSON` = `~/.claude.json` (per-install MCP config, separate from `CLAUDE_HOME`). (`session: icy-spear-0330`)
- **`_resolve_claude_home_dir()`**: New resolver function; `_resolve_claude_projects_dir()` now delegates to it for consistent Windows fallback logic. (`session: icy-spear-0330`)
- **`CLAUDE_ADAPTER_GUIDE.md` — Install Introspection section** (BACK-101): New "Install Introspection Resources" section documents all 8 non-session resources (`info`, `history`, `settings`, `plans`, `config`, `memory`, `agents`, `hooks`) with query parameter tables, sub-resource paths, and return value descriptions. Overview updated to introduce both resource families. Quick Start entries added. (`session: pouring-snow-0330`)

### Fixed
- **`CONVERSATION_BASE` env var pattern**: `Path(os.environ.get('REVEAL_CLAUDE_DIR', '')) or ...` was silently broken (`Path('')` is truthy as `PosixPath('.')`). Fixed to use the same conditional pattern as `CLAUDE_HOME`. (`session: serene-storm-0330`)
- **`release.sh --resume`: remote-tag-not-found is non-fatal** (`scripts/release.sh`): `git push --delete origin vX.Y.Z` now warns instead of erroring when the remote tag doesn't exist (common when tag was local-only due to a prior interrupted release). Also adds `--resume` and `--dry-run` flags, PyPI polling at the end, and improved error messages pointing to `--resume` on tag-exists failures.
- **`RELEASING.md`**: New troubleshooting section "Tag pushed, no GitHub release, new commits since"; stale `v0.18.0` example versions replaced with `vX.Y.Z`; `--resume` and `--dry-run` flags documented.
- **`UX_ISSUES.md`**: UX-12 marked resolved (was fixed in pearlescent-aurora-0328 via BACK-118 but status not updated).

---

## [0.67.0] - 2026-03-28 (sessions rose-beam-0327, shining-satellite-0327, pulsing-gravity-0327, hopofo-0328)

### Added
- **OR-alternation (`|`) in markdown section extraction** (`analyzers/markdown.py`): `reveal doc.md "Open Issues|Action Items"` extracts both sections in one call, concatenated in document order. Each `|`-separated term follows exact → substring priority. Backslash-escaped pipes (`\|`, grep-style) normalised automatically. Spaces around `|` trimmed. Deduplication when a section matches multiple terms. Returns `None` only when all terms fail. Extracted `_section_end` to a static method; added `_collect_section_spans` helper. 15 new tests in `TestMarkdownSectionOrPattern` (6,932 → 6,946 +14). (rose-beam-0327)
- **`--broken-only` flag for `reveal doc.md --links`** (`analyzers/markdown.py`, `cli/parser.py`): Filter link output to broken internal links only. `broken_only` param added to `_extract_links` and `_extract_links_regex`; wired through `StructureOptions` and `_add_markdown_link_kwargs`. Also implies `--links` when used alone. 5 new tests in `TestMarkdownLinkBrokenOnly`. (shining-satellite-0327)
- **`--lines` ghost flag targeted error** (`main.py`): `_check_ghost_flags()` intercepts `--lines N-M` before argparse and emits a helpful suggestion: `reveal file:N-M` (line range) or `reveal file --range N-M` (structure range). Exit 2, no usage dump. (shining-satellite-0327)

### Fixed
- **`markdown://` query string in error path** (`adapters/markdown/adapter.py`): `MarkdownQueryAdapter.__init__` now strips `?...` suffix from `clean_path` before `Path.resolve()`. Error from `reveal 'markdown://docs/?link-graph'` now reads `markdown:// directory 'docs' not found: /abs/path/docs` instead of `Directory not found: /abs/path/docs/?link-graph`. (shining-satellite-0327)

### Refactored
- **Nginx handlers relocated** (`adapters/nginx/handlers.py`): All 22 nginx CLI handler functions moved from `reveal/handlers_nginx.py` → `reveal/adapters/nginx/handlers.py`. `file_handler.py` updated to import from new location. `handlers_nginx.py` deleted. Tests unaffected (import via `reveal.file_handler` which still re-exports). (shining-satellite-0327)
- **Consolidate tree-sitter extension map** (`registry.py`, `main.py`): Promoted local `EXTENSION_MAP` dict inside `_guess_treesitter_language` to module-level `TREESITTER_EXTENSION_MAP` constant. `main.py._get_tree_sitter_fallbacks` now imports and derives `fallback_languages` from it (adding display names locally). Single source of truth for adding new tree-sitter language support. Also added 12 previously missing extensions to the probed set: `.hxx`, `.mli`, `.ocaml`, `.r`, `.zig`, `.v`, `.sv`, `.svh`, `.m`, `.mm`, `.erl`, `.hrl`, `.ex`, `.exs`. (pulsing-gravity-0327)
- **Intra-file call graph in JSON output** (`treesitter.py`, `display/structure.py`): `TreeSitterAnalyzer._extract_relationships()` now overrides the base class no-op — flattens per-function `calls` lists into a flat edge list `{'calls': [{'from', 'from_line', 'to'}]}`. Wired into `_render_json_output()`: `reveal file.py --format json` now includes a top-level `relationships` key when call data is present, absent otherwise. Covers `functions` and `methods` categories; attribute calls (`self.validate`, `json.dumps`) preserved as-is. 15 new tests. (pulsing-gravity-0327)

### Docs
- **`MARKDOWN_GUIDE.md`**: New "OR-Pattern Section Extraction" section with examples; rewrote "Section Name Matching" to accurately reflect case-insensitive + substring + OR behavior.
- **`AGENT_HELP.md`**: OR-pattern examples added to markdown task; matching rules + agent tips table; version bumped to 0.66.2 (was stale at 0.66.1).
- **`UX_ISSUES.md`**: UX-08 and UX-09 marked resolved (shining-satellite-0327).
- **`ARCHITECTURE.md`**: Constructor Conventions updated (5 strategies, not 4; two-ordering behavior; per-adapter strategy table); Budget Limits expanded with code example and adopter table; new "Known Design Decisions" section documenting `file_handler.py` re-exports, `_grep_extract()` no-op, `_extract_relationships()` reserved hook, and global parse cache. (pulsing-gravity-0327)
- **`CONTRIBUTING.md`**: URI adapter section rewritten with complete working example; Common Pitfalls expanded with bare-except, manual query parsing, and missing output contract pitfalls; Priority Areas updated to reflect current backlog. (pulsing-gravity-0327)
- **`internal-docs/BACKLOG.md`**: BACK-097, BACK-098, BACK-107, BACK-108, BACK-109 resolved; BACK-110 resolved; BACK-111 closed (not present); BACK-112 added. (pulsing-gravity-0327)

### Fixed (hopofo-0328)
- **BACK-113: False `--analyzer text` suggestion removed** (`errors.py`): `AnalyzerNotFoundError` no longer suggests `--analyzer text` (a flag that doesn't exist). Agents following the old hint got a second exit 2 with the full usage dump. Adjacent `--allow-fallback` hint corrected to "remove `--no-fallback`". Confirmed false in copper-beam-0328, amber-spark-0328.
- **BACK-114: `Element not found` now lists available names** (`display/element.py`): `_print_available_names()` added and called from `_handle_extraction_error()` on name-lookup failures. Prints `Available: foo, bar, baz (and N more)` to stderr (up to 10 names from functions/classes/methods). Structure already parsed — zero extra I/O. Eliminates the full-file roundtrip agents were forced into.
- **BACK-115: OR-pattern failure hints `--search`** (`display/element.py`): `_handle_extraction_error()` detects `|` in element name and emits: `Hint: '|' pattern matches headings only. For table or body content, use: reveal file --search 'term'`. Confirmed issue in shining-satellite-0327, pulsing-gravity-0327.
- **BACK-116: B005 skips `try/except ImportError` optional-dep imports** (`rules/bugs/B005.py`): `_find_optional_import_lines()` walks the AST and collects imports inside `try/except ImportError`, `try/except (ImportError, ModuleNotFoundError)`, and bare `except` blocks. These line numbers are excluded from B005 detection. Bare broken imports outside these guards still fire. Confirmed false positive in 2 user projects (pillow_heif in SMD, vtracer in Cutliner). 15 new tests; 6,967 total passing.

### Docs (hopofo-0328)
- **BACK-117: `AGENT_HELP.md` — "Suppressing false positives" section** (`reveal/docs/AGENT_HELP.md`): Added "Suppressing false positives with `.reveal.yaml`" block after "Review code quality" pipeline section. Includes `.reveal.yaml` override examples for workers/plugins/blueprints (M102), M102 heuristic detail (dynamic dispatch patterns), and a common false-positive rule table (M102, B005, I001). Updated v0.67.0 changelog line.
- **`UX_ISSUES.md`**: UX-10, UX-11, UX-13, FP-01, FP-02 marked resolved (hopofo-0328). Status updated to 1 open issue (UX-12).
- **`internal-docs/BACKLOG.md`**: BACK-113, BACK-114, BACK-115, BACK-116, BACK-117 moved to Resolved. All priority sections now empty. (hopofo-0328)

### Fixed (jiticolo-0328)
- **`help://` root leaked internal adapters** (`adapters/help.py`): `_list_adapters()` iterated all `_ADAPTER_REGISTRY` entries without filtering `_INTERNAL_ADAPTERS`, causing `demo://` to appear in the main index and the count to read "23 registered" instead of 22. Added `if scheme in self._INTERNAL_ADAPTERS: continue` guard.
- **`help://schemas` listing leaked internal adapters** (`adapters/help.py`): Same omission in the `schemas` route — `demo` and `test` appeared in the available adapter list. Applied same filter.
- **`help://quick` stale adapter count** (`adapters/help.py`): Hardcoded "20+" updated to "22".
- **`nginx`, `letsencrypt`, `calls` classified as Experimental** (`rendering/adapters/help.py`): All three were missing from `BETA_ADAPTERS` (added after the set was defined), causing 🔴 display in the index and detail headers. Added all three; `letsencrypt` also declares `'stability': 'beta'` in its own adapter.

### Docs (jiticolo-0328)
- **`HELP_SYSTEM_GUIDE.md`**: Version updated 0.30.0 → 0.67.0; file path references corrected (`reveal/` → `reveal/docs/`); `GUIDE_CATEGORIES` code example updated (was showing a local variable that no longer exists); last-updated date corrected.
- **`AGENT_HELP.md`**: Added `letsencrypt://` to schema discovery examples; added full task sections for `letsencrypt://` (cert inventory, orphan/duplicate detection) and `autossl://` (run log inspection, failure investigation workflow) — both adapters had no coverage in the agent guide.

### Fixed (pearlescent-aurora-0328)
- **BACK-118: Code element not-found hints at `--search`** (`display/element.py`): `_handle_extraction_error()` else branch now emits "Hint: Code extraction matches exact names. For content search, use: reveal {path} --search '{element}'" when the query has no `|`. Closes the exact-match/substring asymmetry gap documented in UX-12.
- **Dead code: `'release'` removed from help rendering** (`rendering/adapters/help.py`): `GUIDE_CATEGORIES['dev_guides']`, `TOKEN_ESTIMATES`, and `_get_guide_description()` all referenced a `'release'` topic that has no backing file and never resolves. Removed all three references.
- **`_get_production_adapters()` now excludes `demo`** (`tests/test_registry_integrity.py`): `demo` is in `_INTERNAL_ADAPTERS` and is not a production adapter; discarding only `test` caused the README count assertion to fail (23 vs 22). Added `adapters.discard('demo')`.

### Tests (pearlescent-aurora-0328)
- **`test_display_filtering.py`** (new, 38 tests): Full coverage for `display/filtering.py` — `GitignoreParser` (parse, match, negate, dir patterns, outside-dir path) and `PathFilter` (defaults, `include_defaults=False`, gitignore integration, custom exclude, no gitignore present) and `should_filter_path` convenience wrapper. Coverage: 18% → 98%.
- **`test_display_outline.py`** (new, 31 tests): Full coverage for `display/outline.py` — `build_hierarchy` (empty, flat, nested, sort, category injection, non-dict skip, immutability), `build_heading_hierarchy` (empty, h1/h2/h3 nesting, siblings, new-h1 reset, immutability), `_build_metrics_display`, `_build_item_display`, `_get_child_indent`, `render_outline` (capsys, tree chars). Coverage: 10% → 99%.
- **`test_display_metadata.py`** (new, 13 tests): Coverage for `display/metadata.py` — `_format_display_key` (count suffix, snake_case, title), `_print_file_header` (existing file, size tiers B/KB, fallback indicator, nonexistent file), `show_metadata` (JSON/human format, optional fields, int comma-formatting). Coverage: 16% → 89%.
- **`test_display_element.py`** (+13 tests): `TestHandleExtractionErrorHints` — UX-12 hint fires for simple names, pipe hint fires for `|` queries, hint uses full element name in `--search`; `TestPrintAvailableNames` — functions/classes listed, capped at 10 with "and N more", no output on empty structure, exception silently swallowed, non-dict items skipped. Coverage: 85% → 91%.

---

## [0.66.2] - 2026-03-22 (sessions sacred-shrine-0321, noble-earth-0322)

### Fixed
- **BUG-03: `CallsRenderer.render_element` removed** (`adapters/calls/adapter.py`): `render_element` was byte-for-byte identical to `render_structure` and caused the routing layer to treat `calls://` as element-capable. The routing layer calls `adapter.get_element()` when `render_element` exists — this returns `None` from the base class, producing a false "Element not found" error instead of the structure response. Removed `render_element`; `render_structure` is the only render path. (session sacred-shrine-0321)
- **BUG-04: `LetsEncryptAdapter.get_structure()` missing `source` / `source_type`** (`adapters/letsencrypt/adapter.py`): Both contract fields absent from result dict, breaking downstream consumers. Added `'source': self.live_dir` and `'source_type': 'letsencrypt_directory'`. (session sacred-shrine-0321)
- **CFG-01: `_ALLOWED_RULE_CONFIG_KEYS` too narrow** (`rules/__init__.py`): `max_length` (E501), `MAX_DEPTH` (C905), `MAX_ARGS` (R913) were not in the allowlist, causing hundreds of "Unknown rule config key … ignored" warnings on every `reveal check` run. Corrected allowlist to include the keys with correct case (`MAX_ARGS` not `max_args`). (session sacred-shrine-0321)
- **PERF-01: `_dir_cache_key` full rglob on every cache miss** (`adapters/calls/index.py`): Replaced O(n-files) rglob walk with a single `os.stat(directory).st_mtime_ns` call. Directory mtime advances on any direct child change — sufficient for cache invalidation. OSError fallback preserves original per-file fingerprint. (session sacred-shrine-0321)
- **MEM-08: `_collect_matching_files` builds full list before sort** (`tree_view.py`): Converted to a generator. `show_file_list` now uses `heapq.nlargest/nsmallest` for the default mtime sort, holding at most 500 tuples in memory regardless of directory size. Non-mtime sorts materialize and cap at 500. (session sacred-shrine-0321)
- **`.reveal.yaml` R913 config key wrong case** (`.reveal.yaml`): Config used `max_args: 5` (lowercase) but R913's class attribute is `MAX_ARGS` (uppercase). The allowlist correctly requires `MAX_ARGS`, so the project's own config was triggering the "Unknown rule config key" warning that CFG-01 was meant to stop. Corrected to `MAX_ARGS: 5`. (session noble-earth-0322)

### Tests
- **Test review pass**: replaced 3 tautological/redundant tests added for BUG-03/04/CFG-01. Discovered CFG-01 fix had wrong case (`max_args` vs `MAX_ARGS`); corrected. Tests now use real rule imports (C905, R913, E501) instead of stub mirrors of the implementation. (session sacred-shrine-0321)
- **30 new tests for `AstAdapter`** (`tests/adapters/test_ast_adapter.py`, TEST-01): `__init__` query parsing, show_mode/builtins extraction, result_control, output contract (source/source_type/contract_version/meta), filtering, sort/limit/offset, 200-entry auto-cap, builtin filtering, edge cases (binary file, empty dir, colon syntax error). (session sacred-shrine-0321)
- **33 new tests for `PythonAdapter`** (`tests/test_python_adapter_extended.py`, TEST-02): all 9 `get_element` routes, unknown element returns None, `_get_env`/`_get_venv` field contracts, packages/module sub-routes, `get_structure` contract, `get_available_elements` completeness, every listed element routes without returning None. (session sacred-shrine-0321)
- **4 tests for PERF-01** (`tests/adapters/test_calls_adapter.py`): fast path returns `('dir_mtime', int)`, same key on unchanged dir, hashable, exactly 1 `os.stat` call (not per-file). (session sacred-shrine-0321)
- **5 tests for MEM-08** (`tests/test_tree_view.py`): generator type, tuple shape, heap cap enforcement, ascending mtime sort, name sort fallback. (session sacred-shrine-0321)
- **Test count: 6,860 → 6,932** (+72). All items in UX_ISSUES.md now resolved.

---

## [0.66.1] - 2026-03-21 (session wicked-grid-0321)

### Fixed
- **False-positive circular deps from `from . import X` in packages** (`analyzers/imports/resolver.py`, `rules/imports/I002.py`): `_resolve_relative` incorrectly resolved `from . import refs` (empty `module_name`) to `__init__.py` instead of `refs.py`. This created spurious cycle edges `__init__.py → adapter.py → __init__.py` for any adapter using the standard `from . import submodule` pattern. Root cause: when `not parts`, the resolver fell through to `__init__.py` without checking whether the imported names were sibling modules. Fix: try each imported name as `name.py` / `name/__init__.py` first; fall back to `__init__.py` only when no sibling module matches. Also handles `from . import query as q` (tree-sitter yields `"query as q"` as the name; strip alias before resolving). `_resolve_graph_dependencies` updated to emit one edge per imported name for multi-name `from . import X, Y, Z` statements, restoring full submodule dependency tracking. Eliminated all 3 false-positive cycles in reveal's own adapter packages (git, markdown, reveal). (session wicked-grid-0321)
- **git adapter: semantic blame broken when CWD is nested inside repo root** (`adapters/git/adapter.py`): `get_structure` now normalises `git_subpath` to repo-root-relative before passing to `pygit2` blame/tree APIs. `_parse_resource_string` also handles `./path/file.py` URI form (strips leading `./`, routes to blame). (session digital-vault-0321)
- **git adapter: element blame percentage used total file lines as denominator** (`adapters/git/renderer.py`): `_render_file_blame_summary` now uses `element['line_end'] - element['line_start'] + 1` as denominator when rendering element-scoped blame, so a sole author of a 100-line function shows 100.0% instead of ~9.5%. (session digital-vault-0321)

### Tests
- **4 regression tests for git adapter bug fixes** (`tests/test_git_adapter.py`): `test_blame_cwd_nested_inside_repo` (CWD is a subdirectory of the repo root), `test_blame_element_percentage_uses_element_span` (element % denominator), `test_dotslash_uri_form_parses_to_subpath` (`./file.py` URI parses to `subpath`), `test_dotslash_root_still_means_repo_overview` (`.` and `./` still route to overview). (session wicked-grid-0321)
- **4 regression tests for import resolver fix** (`tests/test_imports.py`): `test_from_dot_import_resolves_to_submodule`, `test_from_dot_import_aliased_resolves_to_submodule`, `test_from_dot_import_class_falls_back_to_init`, `test_init_re_export_pattern_no_false_cycle`. Test count: 6,863 → 6,871. (session wicked-grid-0321)

## [0.66.0] - 2026-03-20 (sessions storm-eruption-0320, electric-ember-0320, oracular-anvil-0320)

### Refactored
- **BACK-098: Split `handlers.py` and `routing.py` into subpackages** (`reveal/cli/`): `handlers.py` (1,104 lines) split into `handlers/introspection.py` (informational flags), `handlers/batch.py` (stdin/batch processing), `handlers/decorators.py` (--decorator-stats). `routing.py` (744 lines) split into `routing/uri.py` (adapter dispatch pipeline) and `routing/file.py` (file/directory routing and guards). All public names re-exported from `__init__.py`; backward-compat aliases preserved. 12 test mock patch targets updated to correct submodule locations. (session electric-ember-0320)
- **`calls/index.py` complexity reduction** (`adapters/calls/index.py`): `find_uncalled` reduced from 126 → 84 lines (eliminating ❌ C902); `build_callers_index` and `find_callers` depth reduced from 5 → 3/2 (eliminating C905). Extracted 7 focused helpers: `_get_decorator_names`, `_is_method_elem`, `_is_implicit_element`, `_uncalled_entry_mtime`, `_index_callee`, `_bfs_level`, and module-level `_IMPLICIT_DECORATORS` constant. (session oracular-anvil-0320)

### Fixed
- **Markdown ambiguous heading match now concatenates** (`analyzers/markdown.py`): When a partial heading query matched multiple sections (e.g. `"BACK-09"` matching 4 entries), reveal crashed with `ValueError: Ambiguous heading match`. Now returns all matching sections concatenated. Test updated from asserting ValueError to asserting both headings appear in the combined source. (session oracular-anvil-0320)
- **Markdown section extraction substring match** (`analyzers/markdown.py`): Section extraction was exact-match only (case-insensitive). Agents passing partial heading text — especially emoji-prefixed headings like `🆕 Critical Status Corrections Since Last Doc` — received "Element not found" errors. Fix: exact match is tried first; if no exact match, falls back to substring match when exactly one heading contains the query; raises `ValueError` listing all candidates when multiple headings match. 4 new tests in `TestMarkdownSectionSubstringMatch`. (session storm-eruption-0320)

### Tests
- **Fixed tautology in `test_extract_element_at_line_no_match`** (`tests/test_display_element.py`): Assertion was `assert result is None or result is not None` (always passes). Fixed to `assert result is None`. Added `test_route_to_single_line_fallback_context_window` (verifies ±10 window fires for module-level lines) and strengthened `test_route_to_single_line_extraction` to assert function name and source content. (session oracular-anvil-0320)

### Docs
- **`:N` line-number extraction documented** (`cli/parser.py`, `docs/QUICK_START.md`, `docs/RECIPES.md`): The `element` argument help text now lists all syntaxes (`:N`, bare integer, `:N-M`, `@N`, `Class.method`). QUICK_START Example 3 adds line-number extraction examples. RECIPES "Find the code behind the error" now leads with `reveal file.py :166` workflow. (session oracular-anvil-0320)

## [0.65.1] - 2026-03-19 (session yapaxe-0319)

### Fixed
- **Windows `claude://` UUID truncation** (`adapters/claude/renderer.py`): Session listing truncated 36-char UUIDs to 34 chars (`name[-34:]` cut first 2 chars). Column width widened to 36; truncation changed to `name[:33] + '...'` for long display names. (session roaring-wind-0319)
- **Windows `claude://` suffix match** (`adapters/claude/adapter.py`): Added Strategy 3 suffix match in `_find_conversation` so truncated UUIDs from prior installs still resolve. (session roaring-wind-0319)
- **Windows `claude://` projects dir** (`adapters/claude/adapter.py`): `_resolve_claude_projects_dir()` now checks `~/.claude/projects` first (standard on all platforms including Windows), with `%APPDATA%\Claude\projects` as fallback for non-standard installs. (session roaring-wind-0319)
- **CI: `mcp` and `pygit2` missing from dev extras** (`pyproject.toml`): All 6 CI jobs (Linux/Mac/Windows × Python 3.10/3.12) failed because `mcp>=1.0.0` and `pygit2>=1.14.0` were not listed under `[project.optional-dependencies] dev`. (session roaring-wind-0319)
- **Windows letsencrypt path separator** (`adapters/letsencrypt/adapter.py`): `_find_orphans` used `str(Path(cert_path).parent)` which returned `\`-separated paths on Windows; changed to `cert_path.rsplit('/', 1)[0]` since server cert paths are always POSIX. (session roaring-wind-0319)

## [0.65.0] - 2026-03-19 (sessions strong-temple-0318, cooling-current-0318, pulsing-cluster-0318, violet-brush-0318, crystal-laser-0318, universal-journey-0319, xaxegotu-0319, fierce-pegasus-0319, bright-star-0319)

### Added
- **BACK-080: HTTP probe mode** (`adapters/ssl/probe.py`, `--probe-http`, `--probe`): Live HTTP→HTTPS redirect verification and security header check. `reveal ssl://domain --probe-http` follows the redirect chain from port 80, verifies the server redirects to HTTPS, and captures HSTS / X-Content-Type-Options / X-Frame-Options / CSP headers from the final HTTPS endpoint — no second request, headers come from the last redirect hop directly. `reveal nginx://domain --probe` appends the same probe to the normal vhost summary. New `probe.py` module is fully testable via injectable `_opener`. 20 new tests in `test_http_probe.py`. (session bright-star-0319)
- **`_extract_includes` inline include fix** (`adapters/nginx/adapter.py`): Removed `^` anchor from the `include` regex — includes appearing inline (e.g. `http { include *.conf; }`) were silently skipped during fleet audit snippet analysis. (session bright-star-0319)
- **`LETSENCRYPT_ADAPTER_GUIDE.md`** (`docs/`): Full guide for the `letsencrypt://` adapter — inventory, orphan/duplicate detection, JSON schema, three operator workflows, limitations, troubleshooting. INDEX.md referenced this file since xaxegotu-0319 but the file was never written. (session bright-star-0319)

### Fixed
- **Exit code logic corrected** (`handlers.py`): `_calculate_batch_exit_code` returned exit code 1 when both failures and warnings were present, and 2 for failures-only — severity backwards. Correct behavior: failures always → exit code 2; warnings alone → 0. Scripts checking `exit_code >= 2` for hard failure now work correctly. (session crystal-laser-0318)
- **Budget off-by-one** (`query.py`): `apply_budget_limits` returned an empty list when the first item exceeded `max_bytes`. Changed `truncated_at = i` to `truncated_at = max(i, 1)` to always return at least one item. (session crystal-laser-0318)
- **Port 0 treated as falsy** (`uri.py`): `build_connection_string` used `if port:` which skipped port 0 (valid OS-assigned port). Changed to `if port is not None:`. (session crystal-laser-0318)

### Refactored
- **`ImportsAdapter` now conforms to adapter contract** (`adapters/imports.py`): Previously `__init__()` took no arguments and `get_structure(uri)` parsed the URI — the only adapter with this pattern. Now `__init__(path, query)` parses on construction, matching all other adapters. The router no longer needs to reconstruct and re-pass the URI. (session crystal-laser-0318)
- **`RuleRegistry.discover()` is now lazy** (`rules/__init__.py`): Removed module-level `RuleRegistry.discover()` call that ran a filesystem scan on every `import reveal.rules`. All public entry points already had `if not cls._discovered: cls.discover()` guards. (session crystal-laser-0318)
- **`_apply_rule_config` now uses allowlist** (`rules/__init__.py`): Previously used unrestricted `setattr` guarded only by `hasattr`. Now validates keys against `_ALLOWED_RULE_CONFIG_KEYS = {enabled, severity, threshold, message, description}`. Unknown keys log a warning and are ignored. (session crystal-laser-0318)
- **Deleted orphaned `T = 'T'`** (`rules/base.py`): Leftover from a removed TypeVar import. (session crystal-laser-0318)

### Added
- **`reveal nginx:// --audit` fleet consistency matrix** (`adapters/nginx/`, BACK-090): Cross-site analysis of all enabled nginx vhosts. 7 checks per site: `server_tokens off`, `Strict-Transport-Security`, `X-Content-Type-Options`, `X-Frame-Options`, `http2` on 443 listener, `limit_req` applied, deprecated `X-XSS-Protection`. Global column reads nginx.conf http{} block via `NginxAnalyzer.audit_global_directives`. Consolidation hint: when ≥50% of sites have a directive but it's absent globally, marks it as "Move to nginx.conf http{}" with `↑` indicator. Snippet consistency: detects `include` patterns used by ≥25% of sites and surfaces outlier sites missing them. Supports `--only-failures` and `--format json`. Exits with code 2 on gaps. 43 new tests. (session fierce-pegasus-0319)
- **BACK-084: `_handle_validate_nginx_acme` refactored** (`file_handler.py`): Extracted `_render_acme_json` and `_render_acme_text` from the 77-line mixed-output function; main function is now ~20 lines of setup + dispatch. No behavior change. (session fierce-pegasus-0319)

### Added
- **nginx security rules N008–N012** (`rules/infrastructure/`): Five new nginx rules sourced from the tia-proxy fleet audit (45–46/46 sites affected each). N008 HIGH: HTTPS server missing `Strict-Transport-Security` (follows includes one level deep); N009 MEDIUM: `server_tokens` not disabled (nginx version exposed in headers); N010 LOW: deprecated `X-XSS-Protection` header (surfaces snippet file path when header comes from an include); N011 LOW: SSL listener missing `http2` (Certbot strips it on renewal); N012 LOW/MEDIUM: no rate limiting on server block (escalates to MEDIUM when no `limit_req_zone` defined at all). All support `# reveal:allow-*` suppression comments. 37 new tests. Rule count: 64 → 69. (session universal-journey-0319)
- **`ELEMENT_NAMESPACE_ADAPTER` class attribute** (`adapters/base.py`): Replaces hardcoded `ELEMENT_NAMESPACE_ADAPTERS = {'env', 'python', 'help'}` set in `routing.py`. New adapters where `scheme://RESOURCE` means "get element RESOURCE" (rather than "analyze path RESOURCE") now declare `ELEMENT_NAMESPACE_ADAPTER = True` on their class; routing reads the attribute directly. Attribute set on `EnvAdapter`, `HelpAdapter`, `PythonAdapter`. (session universal-journey-0319)
- **`--global-audit` flag for nginx.conf** (`analyzers/nginx.py`, `file_handler.py`, BACK-091): Audits the `http{}` block and main context of nginx.conf for missing security and operational directives. Checks: `server_tokens off` (MEDIUM), `Strict-Transport-Security` (HIGH), `X-Content-Type-Options` (MEDIUM), `X-Frame-Options` (MEDIUM), `ssl_protocols` (MEDIUM), `resolver` (LOW), `limit_req_zone` (LOW), `client_max_body_size` (LOW), `gzip on` (INFO), `worker_processes` (INFO). Supports `--only-failures` and `--format json`. Scope-isolated: directives in nested `server{}` blocks are not counted. Exits with code 2 when directives are missing. 42 new tests. (session xaxegotu-0319)
- **`letsencrypt://` adapter** (`adapters/letsencrypt/`, BACK-079): Let's Encrypt certificate inventory — walks `/etc/letsencrypt/live/*/cert.pem`, returns cert list with SANs, expiry, and common name. `--check-orphans` cross-references nginx ssl_certificate directives (scans `/etc/nginx/sites-enabled/` and `conf.d/`) to find unreferenced certs. `--check-duplicates` groups certs by identical SAN sets. Flags pass through `get_structure()` via `_build_adapter_kwargs`. Supports `--format json`. 33 new tests. README adapter count: 22 → 23. (session xaxegotu-0319)
- **Three code-review fixes** (sessions xaxegotu-0319, crystal-laser-0318 follow-up): (1) `_is_sensitive()` false positives (`env.py`) — `KEY` now requires `_` or string boundary, preventing matches on `MONKEY`/`DONKEY`/`BUCKET`; (2) ReDoS guard (`utils/query.py`) — user-supplied regex patterns longer than 200 chars are rejected before `re.compile()`; (3) MRO inspection hack removed (`cli/routing.py`, `adapters/base.py`) — `post_process()` no-op added to `ResourceAdapter` base, routing uses `getattr(type(adapter), ...)` which is safe against Mock auto-attrs and non-`ResourceAdapter` test adapters.

### Added
- **`reveal help://relationships` — adapter ecosystem map**: New help topic that renders the 22 adapters as 5 functional clusters (Code Analysis, Infrastructure, Data & Config, Sessions & Docs, Self-Describing) with pairwise relationships and 5 "power pairs" — adapters that are best used together. Available as text or `--format=json` for programmatic use. 8 new tests. (session violet-brush-0318)
- **Related-adapter breadcrumbs expanded to all 22 adapters**: The "Next Steps" section shown after any `reveal help://<adapter>` now points to semantically related adapters for all registered adapters. Previously only 6 adapters had related-adapter hints; now all 22 do — grouped by cluster (e.g. `ssl://` points to `domain://` and `nginx://`; `calls://` points to `ast://` and `diff://`). (session violet-brush-0318)

### Fixed
- **xlsx large sheet guard — silent zero rows/cols**: Individual worksheet XML parts > 50 MB are now detected before parsing and reported as `"too large to parse (N MB)"` in the workbook overview instead of silently showing `0 rows, 0 cols`. Other sheets in the same workbook parse normally. Affected real files: `FactInternetSales` (58.5 MB) in AdventureWorksDW, `Sales_data` (72.3 MB) in AdventureWorks Sales. (session cooling-current-0318)
- **xlsx column count from dimension ref**: Column count in workbook overview was derived from first-row cell count, which undercounts sparse sheets and dynamic array spill zones (e.g., a sheet with `A1:P11` dimension but only 7 header cells in row 1 showed `7 cols` instead of `16`). Now parsed from the `dimension ref` XML attribute; first-row count used only as fallback when no dimension tag is present. (session cooling-current-0318)

### Added
- **xlsx Power Query M extraction** (`?powerquery=`): Reveal now extracts Power Query M code embedded in `customXml/DataMashup` blobs. The DataMashup inner ZIP (a streaming ZIP with empty central directory) is parsed via local file header scanning — no external libraries needed. Supports UTF-8 and UTF-16 encoded DataMashup items. Three modes: `list` (query names + line counts), `show` (all M code), `<name>` (specific query). The workbook overview banner now shows "📦 Power Query detected" when present. 12 new tests. (session pulsing-cluster-0318)
- **xlsx named ranges** (`?names=list`): Extracts `<definedName>` elements from `xl/workbook.xml`. Shows name, scope (global or sheet:N), reference, and hidden flag. Zero new dependencies (stdlib XML parsing). 8 new tests. (session pulsing-cluster-0318)
- **xlsx external connections** (`?connections=list|show`): Extracts `<connection>` elements from `xl/connections.xml`. `list` mode shows name, type, source; `show` mode shows full connection strings, SQL commands, and refresh-on-load flag. Type labels: ODBC, OLE DB, Web, Text File, ADO, Power Query. The workbook overview banner now shows "🔗 N external connections" when present. 8 new tests. (session pulsing-cluster-0318)
- **xlsx Tier 2 Power Pivot via pbixray**: Modern Power BI export xlsx files (embedded VertiPaq model, no XMLA) now use `pbixray` (already installed) as Tier 2 before falling back to pivot cache (Tier 3). Tier 2 provides full columns, DAX measures, and relationships. Relationships normalised to the XMLA `from/to` structure for unified rendering. The "Schema limited" and "DAX not available" messages no longer appear when pbixray succeeds. 5 new tests against `Retail_Analysis.xlsx`. (session pulsing-cluster-0318)
- **xlsx real-world test fixtures**: `tests/fixtures/xlsx/` now has 4 general fixtures (AdventureWorks Sales 121K rows, AdventureWorksDW 6-sheet DW, Financial Sample, dynamic arrays) and `tests/fixtures/xlsx/powerpivot/` has 6 Power Pivot fixtures: Contoso PnL in both Excel 2010 (`xl/customData/`) and Excel 2013 (`xl/model/item.data`) formats (full XMLA: 4 tables, 81 DAX measures, 3 relationships), plus 4 modern Power BI service samples (no XMLA; tables + columns + relationships via pbixray). `download.sh` and `README.md` included. (session cooling-current-0318)
- **xlsx Power Pivot capability matrix documented**: `XLSX_ADAPTER_GUIDE.md` updated with three-tier extraction strategy (XMLA → pbixray → pivot cache), full capability table by format, `pbixray` optional-dependency guidance, `DataMashup`/Power Query non-support note. (session cooling-current-0318)

### Fixed
- **BACK-092: `reveal check` text output OOM on large directory trees** — `_check_files_text` now uses `_run_parallel_streaming` (ProcessPoolExecutor + `as_completed`) instead of `list(pool.map(...))`. Results are emitted as each future completes; at most `max_workers` (4) results are held in memory simultaneously. Prevents the scenario where `reveal check <large-dir>` buffered all worker results before printing any output.
- **BACK-093: `collect_files_to_check` expanded excluded dirs** — added `.pytest_cache`, `.tox`, `.eggs`, `env`, `.benchmarks`, `.deepeval`, `.mypy_cache`, `.ruff_cache`, `.cache`, `.hypothesis` to `excluded_dirs`; `*.egg-info` directories excluded via `endswith` check. Prevents walking virtualenv packages on projects with non-standard venv names.
- **BACK-094: `reveal health` file count guard + timeout** — `_check_code()` now counts supported files before spawning the `reveal check` subprocess. Returns exit 1 with an actionable message if count exceeds `_HEALTH_MAX_FILES` (5000). `timeout=120` added to `subprocess.run` to prevent indefinite hangs. Root cause of the original OOM: `health._check_code` used `capture_output=True` with no size guard, double-buffering all JSON output on large trees. 8 new tests.

---

## [0.64.0] - 2026-03-18 (sessions awakened-pegasus-0315, slate-spectrum-0315, lightning-shield-0315, emerald-shade-0315, wise-temple-0316, heating-blizzard-0316, ascending-journey-0316, spinning-observatory-0316, frost-matrix-0316, obsidian-prism-0316, warming-ice-0316, tempestuous-sunshine-0316, bojififo-0317, serene-mist-0317, galactic-quasar-0317, dowepeva-0317, timeless-launch-0317, zifaxo-0317, topaz-flash-0317, timeless-antimatter-0317, kuzujuwe-0317, rainbow-aurora-0317, copper-tint-0317, foggy-flood-0318)

### Added
- **BACK-083: `# noqa: uncalled` suppression + false-positive docs** — `find_uncalled` now honours `# noqa: uncalled` on a function's definition line (or its decorator line) to exclude known entry points from dead-code results. Checked via a line-window reader that handles decorator-first reporting. `CALLS_ADAPTER_GUIDE.md` gains a "Known False Positives" section documenting three patterns (framework `@tool` decorators, console script entry points, dispatch table functions) and a module-level call sites limitation. Stale FAQ entry about `?uncalled` corrected. 3 new tests. (session rainbow-aurora-0317)

### Fixed
- **`test_updates.py` test isolation** — `mcp_server.py` sets `REVEAL_NO_UPDATE_CHECK=1` at import time; when `test_mcp_server.py` runs first in the full suite it pollutes `os.environ` and causes 6 update tests to fail. Fix: `setup_method`/`teardown_method` in `TestCheckForUpdates` clear and restore the env var so each test runs in a clean state. (session rainbow-aurora-0317)

### Refactored
- **BACK-081/082: `_parse_xmla` (cx:64) and `_render_powerpivot` (cx:34) split** — `_parse_xmla` (111L) broken into `_xmla_decode_root`, `_parse_xmla_tables`, `_parse_xmla_measures`, `_parse_xmla_dim_id_map`, `_parse_xmla_end`, `_parse_xmla_relationships`; orchestrator is now ~15 lines. `_render_powerpivot` (106L) broken into `_render_powerpivot_{tables,schema,measures,dax,relationships}` with a dispatch dict; dispatcher is ~25 lines. No behavior change. Helpers are now directly callable for the planned `?powerpivot=check` mode. (session kuzujuwe-0317)

### Added
- **BACK-078: OCSP URL availability in `--advanced`** — `CertificateInfo` gains `ocsp_url: Optional[str]` extracted from the AIA extension via the `cryptography` library. `_check_ocsp_availability()` added to `_run_advanced_checks`; emits an `info`-level finding when the OCSP URL is present (not a failure). Let's Encrypt ECDSA certs get a specific note that OCSP stapling was removed in 2024 and the field may be absent. 4 new tests. (session topaz-flash-0317)

### Fixed
- **BACK-077: `--validate-nginx` KeyError crash** — `render_check()` had no routing branch for the `ssl_nginx_validation` result type, falling through to the single-host path that expected a `result['host']` key. Added the missing branch. Also removed a duplicate `@staticmethod` decorator. 3 new tests. (session topaz-flash-0317)
- **MCP: update-check stdout injection** — `check_for_updates()` prints to stdout; since `_capture()` redirects `sys.stdout` before invoking reveal functions, update notices were appearing at the top of every tool response. Fix: `os.environ.setdefault('REVEAL_NO_UPDATE_CHECK', '1')` at module import time. 2 new tests. (session topaz-flash-0317)
- **MCP: stderr swallowed on tool errors** — `_capture()` only redirected stdout. Errors written to stderr before `sys.exit(1)` were silently dropped; MCP clients received only `[reveal exited with code 1]` with no context. Now captures stderr and includes it in the response (appended to stdout, or as a `[stderr: …]` prefix when stdout is empty). 6 new tests. (session topaz-flash-0317)

### Added
- **`?powerpivot=relationships`** — new query mode extracts the full relationship graph from the SSAS ASSL model. Parses `Relationship` elements, resolves dimension GUIDs to table names, extracts join columns from `Attributes/Attribute/AttributeID`, shows cardinality (Many/One) per end. Output grouped by from-table. Gracefully reports "not available" when XMLA is absent (pivotCache fallback). 11 new unit tests + 3 integration tests (113 total). (session zifaxo-0317)

### Fixed
- **Power Pivot DAX regex handles tableless `CREATE MEASURE` format** — the original regex required `[Database].'Table'[Name]` syntax (Contoso tutorial era) but real-world files emit `'Table'[Name]` without the database prefix. Made `[Database].` optional with `(?:\[[^\]]+\]\.)?`. (session zifaxo-0317)
- **Power Pivot detection extended to external SSAS/OLAP workbooks** — files connected to an external SSAS cube have no embedded model path but do have `xl/pivotCache/` entries with `cacheHierarchies`. `_detect_powerpivot` now recognises these via a sentinel `'xl/pivotCache/'` return value so the banner and `?powerpivot=` modes fire correctly. (session zifaxo-0317)

### Added
- **Power Pivot model extraction for `xlsx://`** — `reveal xlsx:///file.xlsx` now detects Power Pivot workbooks and shows a banner listing table names. Four new query modes: `?powerpivot=tables` (table names + column counts), `?powerpivot=schema` (full table + column listing + measure names), `?powerpivot=measures` (measure names + owning table), `?powerpivot=dax` (measure names + full DAX expressions). Pure stdlib — no new dependencies. Handles Excel 2010 (`xl/customData/item1.data`), Excel 2013+ (`xl/model/item.data`), and modern Power BI exports (pivotCache fallback when XMLA absent). XMLA items are UTF-16 XML with a `<Gemini><CustomContent><![CDATA[...]]>` wrapper containing full SSAS ASSL — tables extracted from `Dimension`/`Attributes`, DAX from `MdxScript/Command/Text`. 44 new tests. Design doc: `internal-docs/planning/POWERPIVOT_SUPPORT.md`. (sessions diabolic-quake-0317 design, timeless-launch-0317 implementation)

### Added
- **`reveal deps` — dependency health dashboard** — new subcommand wraps `imports://` to surface dependency health in one pass: summary (file count, import count, third-party package count, stdlib package count), health line (✅ no circular deps / ❌ N circular dep(s) · ⚠️ N unused import(s)), top third-party packages by usage count, circular dependency cycles with relative paths and `→` chain notation, unused imports with file:line, top importers (files with most dependencies) with bar chart. Self-imports correctly classified as internal via `_local_package_names()` (scans own dir name + subdirs with `__init__.py`). Flags: `--no-unused`, `--no-circular`, `--top N`, `--format json`. Exits 1 on circular deps or unused imports (CI-friendly). 59 new tests. (session dowepeva-0317)
- **`reveal overview` — one-glance codebase dashboard** — new subcommand synthesises four sources into a single human-readable snapshot: codebase stats (files, lines, functions, classes from `stats://`), language breakdown (file count + % bar from extension analysis), quality pulse (avg score, hotspot count with ✅/⚠️/❌ icon), top quality hotspots with `→ reveal <file>` hints, top complex functions (`ast://` query) with relative paths, and recent git commits with age labels. `--no-git` skips the git section; `--top N` controls item count per section; `--format json` outputs machine-readable dict. 71 new tests. (session dowepeva-0317)

### Added
- **`reveal-mcp` — MCP server with 5 tools** — `reveal.mcp_server` exposes reveal's full capabilities via Model Context Protocol for Claude Code, Cursor, Windsurf, and any MCP-compatible agent. Tools: `reveal_structure` (dir tree or file outline), `reveal_element` (extract one function/class), `reveal_query` (full URI adapter access: ast://, calls://, ssl://, etc.), `reveal_pack` (token-budgeted PR context snapshot), `reveal_check` (quality check). Uses `FastMCP` with `@tool` decorators; routes through reveal's internal APIs (no subprocess). Thread-safe stdout capture with `threading.Lock()`. `reveal-mcp` console script in `pyproject.toml`; `mcp` optional dep in `[mcp]` extra. Claude Code config: `{"mcpServers": {"reveal": {"command": "reveal-mcp"}}}`. Setup guide: `reveal/docs/MCP_SETUP.md`. 27 new tests. (session galactic-quasar-0317)
- **`pack --content` tiered emission** — `--content` now applies three tiers based on file priority and change status: changed files → full raw file content (see exactly what changed); non-changed priority≥2.0 → reveal structure (function signatures, imports); non-changed priority<2.0 → name-only listing (preserves token budget). JSON mode: `content` field replaces `structure`; `content_type` field added (`'full'`/`'structure'`/`'name_only'`). New `_get_file_raw_content(file_path, max_lines=500)` helper with configurable truncation. 11 new tests. (session galactic-quasar-0317)
- **`CI_RECIPES.md`** — ready-to-paste GitHub Actions and GitLab CI YAML: PR quality gate (`reveal review`), complexity delta gate (fails on delta > 5), hotspot tracking, quality metrics artifact, dead code check, SSL certificate health check (weekly scheduled). Includes Makefile targets and exit code table. Linked from README and docs INDEX. (session galactic-quasar-0317)
- **`CLAUDE.md.template`** — drop-in CLAUDE.md addition for any project. Instructs Claude to use reveal instead of cat/grep, enforce progressive disclosure, and use `reveal pack` for PR context. (session galactic-quasar-0317)

### Added
- **`ARCHITECTURE.md`** — single end-to-end architecture document covering: system overview (file vs URI path), URI routing (detection, parsing, adapter registry), adapter lifecycle (constructor conventions, `get_structure`/`get_element`/`get_schema`), Output Contract v1.0/1.1, query parameter pipeline (`parse_query_params`, operators, budget limits), help system tiers (human, agent, schema discovery), subcommand orchestration model (check, review, health, pack, hotspots, dev), renderer layer (dispatch, format flags, field selection), and adapter checklist with quality tier targets. Linked from `docs/INDEX.md`. (session serene-mist-0317)
- **`help://quick` decision tree** — `reveal help://quick` now includes a "What do you want to do?" section with 10 task-oriented entries mapping user intent to the right adapter: code structure → `ast://`, callers/dead code → `calls://`, import health → `imports://`, file comparison → `diff://`, SSL → `ssl://`, full server audit → `cpanel://`, nginx → `nginx://`, DNS/email → `domain://`, database → `sqlite://`/`mysql://`, session history → `claude://`. Each entry includes a ready-to-run example command. `decision_tree` field added to `help_quick` output type; renderer updated to display it. (session serene-mist-0317)
- **`reveal --discover` — full adapter registry as JSON** — new flag dumps all 22 registered adapters in a single JSON document: `reveal_version`, `adapter_count`, and per-adapter `description`, `uri_syntax`, `output_types`, `query_params`, `cli_flags`, `supports_batch`, `supports_advanced`, `example_queries`, `notes`. Designed for programmatic discovery by agents, scripts, and future UIs — replaces per-adapter probing with a single cap-matrix query. Adapters without `get_schema()` emit safe defaults. 6 new tests. (session serene-mist-0317)

### Fixed
- **`sqlite://` error handling** — adapter had zero `try/except` blocks despite being a database adapter. `_get_connection()` now catches `sqlite3.DatabaseError` (corrupt/encrypted file) and `sqlite3.OperationalError` (locked, permissions) and raises descriptive `IOError`/`PermissionError`. Added explicit `os.access()` read check before attempting to open. `_execute_query()` wraps cursor execution with the same two exception classes. `_get_pragma_info()` replaces `assert` with `IOError` on null PRAGMA results. `get_structure()` replaces bare `assert` with explicit `ValueError`. `get_element()` adds missing output contract fields (`contract_version`, `source`, `source_type`) to return dict. 4 new error-handling tests added. (session serene-mist-0317)
- **`claude://` schema missing `claude_chain` output type** — `_SCHEMA_OUTPUT_TYPES` was missing the `claude_chain` type returned by `_get_chain()` (the `/chain` element). Added entry with `session`, `chain`, `chain_length`, and `sessions_dir` fields. (session serene-mist-0317)

### Added
- **Output contract conformance test suite** — `tests/test_output_contract_compliance.py`: 30 tests verifying all locally-testable adapters (14 of 22) satisfy Output Contract v1.0 required fields (`contract_version`, `type`, `source`, `source_type`) and that the output `type` appears in the adapter's declared schema `output_types`. 5 network adapters explicitly skipped with documented skip reason. Also fixed 4 schema/output mismatches found during the scan: `diff://` schema said `'diff'` but adapter returns `'diff_comparison'`; `imports://` schema missing default `'imports'` output type; `nginx://` overview missing contract fields; `claude://` schema missing `claude_session_list` and `claude_file_sessions` types. Total: 6,310 passing, 6 skipped. (session bojififo-0317)
- **`reveal pack --content` — agent-consumable structure output** — new flag emits reveal structure for each selected file after the manifest, replacing the file-list-only output with actual content. Uses reveal's own progressive-disclosure analysis (same as `reveal file.py`): imports, function signatures, class definitions. Changed files (via `--since`) are tagged with `◀ CHANGED`. Works with `--format json` too: adds a `content` list of `{file, changed, structure}` dicts. This closes the gap between "pack tells you which files matter" and "pack gives you the context you need". 14 new tests. (session tempestuous-sunshine-0316)
- **README agent-first rewrite** — tagline updated to "Reveal is how AI agents understand codebases without wasting tokens." Description updated with local-first positioning. `progressive disclosure` and `local-first` added as the first two bullets in What Makes It Different. Added scope table (Reveal does/doesn't). Adapter table: `ast://` updated to 190+ languages, `help://` added. (session tempestuous-sunshine-0316)
- **`BENCHMARKS.md` — measured token reduction evidence** — 5 real scenarios on reveal's own codebase with exact measurements: structure output reduces tokens 3.9–33x vs cat/grep/manual methods. File understanding: 5,883→1,499 tokens (3.9x). Module structure: 4,128→275 tokens (15x). Call graph query: 560→84 tokens (6.7x). Dead code detection: 7,196→220 tokens (33x). Includes reproduction commands. Linked from README and docs INDEX. (session tempestuous-sunshine-0316)
- **`reveal pack --since <ref>` — git-aware context snapshots** — new `--since REF` flag boosts git-changed files to priority tier 0 (score=20, above entry points at 10) in `reveal pack`. Uses `git diff --name-only <ref>...HEAD` (triple-dot = since branch point). Changed files rendered in a dedicated "── Changed files (since REF) ──" section. Renderer header shows changed file count. Graceful degradation on non-git dirs or bad refs (stderr warning, pack continues without boost). `format=json` includes `since`, `changed_files_count` in meta and `changed` flag per file. 20 new tests. (session frost-matrix-0316)
- **BACK-076: Import alias resolution in `build_callers_index`** — `?uncalled` no longer false-positives functions called via an import alias. New `build_alias_map(file_path)` in `call_graph.py` maps each aliased import to its canonical name (`from utils import helper as h` → `{'h': 'helper'}`). `build_callers_index` calls it per file and indexes both the alias (`h`) and the definition name (`helper`) for every aliased call. `find_callers('helper')` now finds callers that use the alias; `find_uncalled` no longer flags `helper` as dead code. Stale "Import aliases produce false positives" limitation in `CALLS_ADAPTER_GUIDE.md` removed. 10 new tests. (session warming-ice-0316)
- **BACK-074: `claude://sessions/?search=term` — cross-session content search** — the core feature (BACK-029's `grep_files` + `_search_sessions`) was already implemented but undocumented, unlimted, and not in the schema. This session closes the loop: (1) `post_process` now applies default 20-result limit to `claude_cross_session_search` results; `--all` skips limit, `--head N` overrides; (2) `claude_cross_session_search` output type added to schema with field docs; (3) cross-session search examples added to `_SCHEMA_EXAMPLE_QUERIES` and `_get_help_examples`; (4) `_SCHEMA_NOTES` gains cross-session note; (5) `CLAUDE_ADAPTER_GUIDE` stale "not implemented" limitation and error section replaced with working documentation and examples. 12 new tests. (session obsidian-prism-0316)
- **BACK-073: `diff://` per-function complexity delta** — every entry in `.diff.functions` now carries top-level `complexity_before`, `complexity_after`, and `complexity_delta` fields. Added functions: `complexity_before=null`, `complexity_delta=complexity_after`. Removed: `complexity_after=null`, `complexity_delta=-complexity_before` (or null if no complexity data). Modified: straight arithmetic delta. Enables `jq '.diff.functions[] | select(.complexity_delta > 5)'` CI gate pattern. `reveal review main..feature` surfaces complexity spikes (delta > 5) as a named section. 21 new tests. (session obsidian-prism-0316)
- **BACK-072: `reveal pack --since <ref>` — git-aware context snapshots** — new `--since REF` flag boosts git-changed files to priority tier 0 (score=20, above entry points at 10) in `reveal pack`. Uses `git diff --name-only <ref>...HEAD` (triple-dot = since branch point). Changed files rendered in a dedicated "── Changed files (since REF) ──" section. Renderer header shows changed file count. Graceful degradation on non-git dirs or bad refs (stderr warning, pack continues without boost). `format=json` includes `since`, `changed_files_count` in meta and `changed` flag per file. 20 new tests. (session frost-matrix-0316)
- **BACK-071: `calls://src/?uncalled` — dead code detection** — new query param surfaces all functions/methods defined but never called (in-degree = 0 in the callers index). Automatically excludes `__dunder__` methods and `@property/@classmethod/@staticmethod` decorated functions (called implicitly). Private functions (`_` prefix) included but flagged. `?type=function` skips class methods (detected via `(self`/`(cls` signature prefix); `?top=N` caps results sorted by file mtime descending. `format=json` works. Method detection normalises both explicit `category='methods'` and Python's common case where everything is `'functions'` but signature reveals class membership. 20 new tests. (session frost-matrix-0316)

### Fixed
- **BACK-070: `calls://path:element` colon shorthand not supported** — `calls://src/file.py:my_fn` was treated as a literal path (including `:my_fn`), target was empty, renderer showed `Callers of: ?` with no error. `CallsAdapter.__init__` now splits on the last `:` when the portion before it is an existing path and the portion after has no slashes; sets `target=` in query_params. Also fixed: when target is missing the renderer now emits the error message to stderr instead of printing `Callers of: ?`. 7 new tests. (session ascending-journey-0316)
- **BACK-069: `reveal check dir/ --severity` ignored filter in recursive mode** — `handle_recursive_check` extracted `select`/`ignore` from `args` but not `severity`. `_apply_severity_filter()` helper added (with `_SEVERITY_ORDER` constant); `_check_files_text` and `_check_files_json` each gain a `severity=None` parameter that gates detections post-collection. `handle_recursive_check` now reads `getattr(args, 'severity', None)` and passes it through. Case-insensitive comparison; unknown level passes all. 10 new tests. (session ascending-journey-0316)
- **BACK-051: `domain://` missing email DNS layer** — `check_mx_records()`, `check_spf_record()`, `check_dmarc_record()`, and `check_email_dns()` aggregator added to `dns.py`. New `/mail` element (`reveal domain://DOMAIN/mail`) shows MX/SPF/DMARC status with record details. `check()` now includes all three email checks. Renderer added. 17 new tests. (session emerald-shade-0315)
- **BACK-053: `domain://` no HTTP redirect chain inspection** — `_check_http_to_https_redirect()` added as a named `http_redirect` check in `check()` output. New `/http` element (`reveal domain://DOMAIN/http`) shows full redirect chains for HTTP and HTTPS with `redirects_to_https` flag. Renderer added. 8 new tests. (session emerald-shade-0315)
- **BACK-042: `reveal check` severity filtering** — `--severity LEVEL` flag added (low, medium, high, critical). Filters detections post-check to only show issues at or above the specified level. Case-insensitive; invalid value emits stderr warning and shows all. 9 new tests. (session emerald-shade-0315)
- **BACK-056: `cpanel://USER/ssl` no disk-vs-live cert cross-reference** — `--check-live` flag added. For each non-ok disk cert, fetches live cert via `check_ssl_health()` and merges `live_status/live_days_until_expiry/live_not_after` into the cert entry. Renderer shows `↳ live: Nd (date)` line below each non-ok row. Surfaces CDN/edge renewals where disk cert is stale. 11 new tests. (session emerald-shade-0315)
- **BACK-057: `autossl://error-codes` error code taxonomy** — `reveal autossl://error-codes` returns a reference for all known AutoSSL error codes. OpenSSL defect codes (DEPTH_ZERO_SELF_SIGNED_CERT, CERT_HAS_EXPIRED, etc.) and DCV impediment codes (TOTAL_DCV_FAILURE, etc.) — each with meaning, cause, and fix steps. `_get_error_code_taxonomy()` + `_render_error_codes()` renderer. 6 new tests. (session emerald-shade-0315)
- **BACK-043: `help://quick` short help entry** — `reveal help://quick` returns a top-10 command cheat-sheet (file analysis, ssl://, domain://, nginx://, cpanel://, batch pipeline). `_get_quick_help()` returns `help_quick` type; `_render_help_quick()` formats aligned command table with next-steps. 6 new tests. (session emerald-shade-0315)
- **BACK-055: `--validate-nginx-acme --verbose` shows matched config lines** — `_handle_validate_nginx_acme()` now respects `args.verbose`. When `--verbose` is set, prints the matched `location` block (the matched line + up to 3 following lines, with line numbers) below each result row. 3 new tests. (session emerald-shade-0315)
- **BACK-054: `nginx://` overview doesn't flag `.bak`/`.tmp` files** — `_find_artifact_files()` scans config dirs (top-level + one subdir level) for files matching backup/temp suffixes that nginx silently ignores. `_get_overview()` includes them as `artifact_files[]`; renderer prints a ⚠️  section; `next_steps` gains a housekeeping hint. 6 new tests. (session emerald-shade-0315)
- **BACK-049: `ssl://` `--advanced` shows "Signature algorithm: Unknown"** — `ssl.getpeercert()` dict never includes `signatureAlgorithm`. `_get_peer_cert()` now also fetches the binary form and extracts the hash algorithm via the `cryptography` library, merging it into the returned dict. `_parse_binary_cert()` also includes `signatureAlgorithm`. 3 new tests. (session emerald-shade-0315)
- **BACK-050: `--check` deprecation hint stdout pollution** — Already fixed pre-session. `routing.py:723` confirmed to write deprecation hint to `sys.stderr`. No code change required; confirmed resolved. (session emerald-shade-0315)

### Added
- **BACK-041: `claude://session/<id>/chain` — session continuation chain traversal** — Traverses the continuation chain by reading `continuing_from:` YAML frontmatter from session README files. Configure with `REVEAL_SESSIONS_DIR` env var pointing to the directory containing per-session subdirs (each with `README*.md`). Returns `chain[]` with session name, date, badge, tests start/end, and commits per step. Renderer displays aligned chain with `[HEAD]`/`[N]` labels, `↓ continues from` arrows, and a hint if `REVEAL_SESSIONS_DIR` is not set. Cycle-safe (50-session limit). 22 new tests. (session wise-temple-0316)
- **BACK-052: `domain://DOMAIN/ns-audit` — NS authority cross-check** — Queries each registered NS server directly for the domain's NS records and compares results. Detects orphaned NS entries (listed by registrar but not in any auth NS response), unreachable servers, and inconsistent cross-server NS sets. Real-world motivation: a production domain had `dns1.web-hosting.com` listed as NS but not authoritative — required 4 manual `dig @nameserver` calls to find. `check_ns_authority()` in `dns.py`; `_render_domain_ns_audit()` renderer with ✅/⚠️/❌ icons, per-server IP and NS-returned, orphaned section. 11 new tests. (session wise-temple-0316)

### Documentation
- **Doc audit (spinning-observatory-0316): 14 discrepancies found and fixed across 9 files** — Systematic audit of all docs vs code. Fixed: `calls://` help and schema missing `?rank=callers`, `?top=N`, and colon shorthand; `AGENT_HELP.md` stale v0.51.0 version and adapter count 21→22 (missing calls:// and xlsx://); `GIT_ADAPTER_GUIDE.md` + git schema missing `?ref=` query param; `AST_ADAPTER_GUIDE.md` stale version; `SUBCOMMANDS_GUIDE.md` wrong default budget (4000→2000), wrong priority algorithm, missing `reveal hotspots` section, missing `--select` for review/health; `RECIPES.md` missing colon shorthand and `?rank=callers` examples; `QUERY_PARAMETER_REFERENCE.md` missing calls:// section and severely incomplete ast:// section (1 of 10+ params); `SSL_ADAPTER_GUIDE.md` documenting non-existent `--warn-days/--critical-days` CLI flags; pack JSON field `.selected`→`.files`. All 6,184 tests pass. (session spinning-observatory-0316)
- **BACK-058: `--extract domains | --stdin --batch` pipeline undocumented** — Added "Extract-then-batch pipeline" recipe section to `RECIPES.md`. Added "Pattern 0: Extract-then-Batch Pipeline" to `AGENT_HELP.md`. Documents `--check-live`, `--only-failures`, `--canonical-only` flags with cPanel + nginx + batch-SSL workflow examples. (session emerald-shade-0315)
- **BACK-048: `autossl://latest` 78KB unfiltered output** — Three new filters: `--only-failures` removes ok domains and users with no failures; `--summary` strips per-user detail and returns run-level counts only; `--user=NAME` filters to a single user. `_apply_autossl_filters()` added; `_build_adapter_kwargs` now maps `summary` and `user` kwargs for adapters that support them. `--user` CLI flag added. 8 new tests. (session lightning-shield-0315)
- **BACK-060: `--stdin --batch --summary` emitted per-URI lines instead of summary only** — `--summary` was wired in the SSL-specific batch path (`_render_ssl_batch_results`) but silently ignored by the generic batch path (`_render_batch_results`). With 800+ URIs, the process emitted 800+ per-URI lines instead of the 6-line summary the user requested. `_render_batch_text_output` now accepts `summary_only=True`; JSON format also drops the `results[]` array to avoid 100MB+ serialization. 5 new tests. (session lightning-shield-0315)
- **BACK-045: `cpanel://` domain count inflated by filesystem artifacts** — `.cache`/`.yaml`/`.json`/`.lock`/`.tmp`/`.db`/`.bak`/`.log` files in `/var/cpanel/userdata/USER/` were counted as domains, inflating SSL "missing" counts 300–400×. `_list_user_domains()` now filters these extensions. 2 new tests. (session lightning-shield-0315)
- **BACK-046: `nginx://` missed `conf.d/users/` on cPanel/WHM servers** — `_iter_nginx_configs()` now recurses one level into subdirectories, finding `conf.d/users/*.conf` configs that cPanel writes there. Backup files in subdirs are also excluded. 3 new tests. (session lightning-shield-0315)
- **BACK-059: `--extract domains` 5× URI expansion** — `extract_ssl_domains()` returned all `server_name` aliases (www/mail/rfr.bz variants), producing ~807 URIs for ~163 real vhosts. New `--canonical-only` flag returns one URI per vhost (the first valid `server_name`). `extract_ssl_domains(canonical_only=True)` added to the analyzer; flag wired through CLI parser and `file_handler`. 5 new tests. (session lightning-shield-0315)
- **BACK-047: `domain://` false NS failures on subdomains** — `check_nameserver_response` and `check_dns_propagation` now return pass/skipped for domains with 3+ labels (e.g. `stg.rfr.bz`). Subdomains have no NS records of their own; querying NS for them produces spurious CRITICAL failures. `_is_subdomain()` helper added to `dns.py`. 10 new tests. (session slate-spectrum-0315)
- **BACK-061: `--expiring-within N` had no effect on exit code** — Flag was render-only; now routed to `warn_days` in `SSLAdapter.check()` via `_build_check_kwargs`. `--expiring-within=60` on a cert with 47d to expiry now correctly exits 1 (WARNING). Accepts `30` or `30d` formats. 4 new tests. (session slate-spectrum-0315)
- **BACK-062: `@file` not batch-equivalent to `--stdin --batch`** — `_handle_at_file` now routes through `handle_stdin_mode` (via `io.StringIO`) when `--batch` or `--check` is active, giving identical aggregation behavior. `@file --batch` now shows `BATCH CHECK RESULTS` header with Total URIs count. 3 new tests. (session slate-spectrum-0315)


- **BACK-068: `reveal check --severity` not recognized** — `--severity LEVEL` flag was added to the main parser (`reveal file.py --check --severity high`) in BACK-042 but never added to the `reveal check` subcommand parser in `commands/check.py`. `add_arguments()` now includes `--severity`. 3 new tests. (session heating-blizzard-0316)
- **BACK-066: `git://` empty history with no hint** — `_render_ref_structure` now shows `(no commits matched filter — use '~=' for substring match)` when history is empty and a filter was applied, or `(no commits)` when no filter was active. `filter_applied: bool(query_filters)` added to `get_ref_structure()` result dict. 4 new tests. (session heating-blizzard-0316)
- **BACK-067: `git://` `?ref=` query param treated as filter** — `?type=history&ref=v0.63.0` previously treated `ref` as a commit-dict filter field (which doesn't exist), producing empty history. `_separate_query_parameters()` now recognizes `ref` as an operational param and sets `self.ref` from it, identical to the `@ref` URI syntax. 2 new tests. (session heating-blizzard-0316)
- **BUG: `git://` `?type=blame&element=` crash** — lambda in `get_structure` passed 1 arg but `_apply_element_blame_filter` called it with 3. Fixed lambda arity; semantic blame now works correctly.
- **BUG: `ast://` multi-file colon syntax silently returns 0 results** — `ast://file1.py:file2.py` now raises a clear `ValueError` with the two separate commands to run. Detection by extension pattern, not just path existence.
- **`imports://` `?violations` misleading "0 violations"** — when `.reveal.yaml` config is missing, output now shows `Layer Violations: NOT CONFIGURED` with explanation instead of `Layer Violations: 0`.
- **`diff://` absolute path `::` separator** — `::` now accepted as explicit separator for absolute paths. Malformed right side emits actionable error with suggested fix.
- **`ast://` auto-cap rendered wrong counts** — renderer printed `total_results` (pre-cap) while iterating `results` (post-cap). Now shows `N of M — add filters or use ?limit=N` when auto-capped; cap warning wired into text renderer (was JSON-only).
- **`markdown://` type filter hint was invisible** — `hints[]` added to response but renderer never read it. Now printed after result list.
- **`markdown://` low match rate hint** — when match rate < 5%, prints front matter explanation.
- **File not found error missing cwd** — `_validate_path_exists` now prints `Running from <cwd>` and the resolved absolute path to try.

### Changed
- **`git://` help docs** — `~=` documented as substring regex with word-boundary tip. `?type=history` syntax noted as correct approach for file-scoped history.

---

## [0.63.0] - 2026-03-15 (sessions casuyi-0314, mint-stone-0315, viral-warmonger-0315, wonipuhi-0315, awakened-anvil-0315, kumewu-0315)

### Added
- **`calls://` `?rank=callers`** — coupling metrics via in-degree ranking. `calls://src/?rank=callers&top=10` ranks all callable symbols by how many unique callers reference them. Zero new infrastructure — uses the already-built callers index. `?top=N` controls result count (default 10, max 100). `?builtins=true` includes builtins in ranking. `rank_by_callers()` added to `calls/index.py`; `_render_ranking_text()` added to renderer; `### rank` section added to `CALLS_ADAPTER_GUIDE.md`. 13 new tests. (session casuyi-0314)
- **`ast://` `?builtins=true/false`** — builtin filtering for call graph output. `ast://?show=calls` and element-level `calls:` field now filter Python builtins by default (consistent with `calls://?callees=X` introduced in chosen-flame-0314). Routes through same `PYTHON_BUILTINS` frozenset and `.split('.')[-1]` pattern from `calls/index.py`. `extract_builtins_param()` in `ast/queries.py` mirrors `extract_show_param()`. `?builtins=true` restores raw output. 12 new tests. (session casuyi-0314)
- **`reveal hotspots <path>`** — new subcommand for file-level quality hotspots + high-complexity functions. `--top N`, `--min-complexity N`, `--functions-only`, `--files-only`, `--format json`. Exit 1 on critical findings (quality < 70 or complexity > 20) for CI use. (session viral-warmonger-0315)
- **I006 rule** — detects imports inside function/method bodies (Python-only). Uses function `line`/`line_end` ranges to classify inline imports. Exceptions: `__future__`, `TYPE_CHECKING` blocks, `# noqa: I006`, and functions with `lazy`/`import` in their name (intentional lazy-load pattern). (session viral-warmonger-0315)
- **`claude://` cross-session file tracking** (BACK-040) — track which files appeared in prior sessions; `?files` view. (session mint-stone-0315)
- **`claude://` cross-session content search** (BACK-029) — `grep_files` utility; search across session transcripts. (session mint-stone-0315)
- **`claude://` session recovery** (BACK-028) — `?tail=N`, `?last`, `message/-1` for fast session re-entry. (session mint-stone-0315)
- **`claude://` richer session overview + workflow run collapse** (BACK-031/032) — grouped session index, collapsed tool output in list view. (session mint-stone-0315)
- **`markdown://` cross-file link graph** (BACK-039) — tracks outbound links across a doc collection; `?links` view. (session mint-stone-0315)
- **`markdown://` `?aggregate=<field>`** (BACK-033) — frontmatter frequency table for any field (e.g. `?aggregate=type`). (session mint-stone-0315)

### Fixed
- **I005 silent bug** — `_normalize_import()` checked `statement`/`source` keys but Python structure dicts use `content`; rule returned zero detections for all Python files. Fixed priority to `content` → `statement` → `source`. (session viral-warmonger-0315)
- **I006 `# noqa` detection** — now reads raw source lines (analyzers strip trailing comments from their parsed `content` field), so `# noqa: I006` suppressions are correctly honoured. (session kumewu-0315)
- **`json://` `?flatten` type mismatch** (BACK-038) — fixed coercion error; added `?flatten&data-only` flag. (session mint-stone-0315)
- **`claude://` title extraction, analytics renderer, duration format** (BACK-027/030/034). (session mint-stone-0315)
- **`ast://` builtin filtering consistent with `calls://`** — `show=calls` and element-level `calls:` field now filter builtins by default, matching the `calls://?callees=X` behaviour introduced in v0.62.0. (session casuyi-0314)

### Refactored
- **Query parser unification** (BACK-024) — replaced 4 hand-rolled `split('&') + split('=', 1)` loops with `parse_query_params()` from `utils/query.py`: `calls/adapter.py`, `git/adapter.py` (2 locations), `imports.py`, `cpanel/adapter.py`. `calls` adapter now uses `coerce=True` so `depth` and `builtins` arrive as native `int`/`bool`. Net -45 lines. (session casuyi-0314)
- **`file_handler.py` import hygiene** — hoisted 5 inline imports to module top; circular-avoidance imports annotated with `# noqa: I006`. (session kumewu-0315)

### Documentation
- **Nginx guides merged** — `NGINX_ADAPTER_GUIDE.md` + `NGINX_ANALYZER_GUIDE.md` → `NGINX_GUIDE.md`. (session awakened-anvil-0315)
- **Subcommand stubs merged** — `DEV_GUIDE.md`, `REVIEW_GUIDE.md`, `PACK_GUIDE.md`, `HEALTH_GUIDE.md` → `SUBCOMMANDS_GUIDE.md`. `help://dev`, `//review`, `//health`, `//pack` all route to new file. (session awakened-anvil-0315)
- **`UNIFIED_OPERATOR_REFERENCE.md` retired** — 670-line dev log with broken `See Also` links; content fully covered by `QUERY_SYNTAX_GUIDE.md`. (session awakened-anvil-0315)
- **Hotspot command references updated** — 10× `reveal stats://./src --hotspots` → `reveal hotspots ./src` across `CODEBASE_REVIEW.md`, `STATS_ADAPTER_GUIDE.md`, `RECIPES.md`. (session awakened-anvil-0315)

### Stats
- 4,949 → 6,009 tests (+1,060); includes new `test_I005.py`, `test_I006.py`, `test_cli_hotspots.py`

---

## [0.62.0] - 2026-03-14 (sessions destined-altar-0313, risen-armor-0314, turbulent-frost-0314, chosen-flame-0314, nurosu-0314)

### Added (session chosen-flame-0314)
- **`calls://` `?callees=X` builtin filtering** — Python builtins (`len`, `str`, `sorted`, `ValueError`, etc.) are now hidden from callees output by default, leaving only project-defined and stdlib calls. Uses `PYTHON_BUILTINS` frozenset derived from `dir(builtins)` at import time (stays in sync across Python versions). `?builtins=true` restores the full raw list. Dotted stdlib calls like `os.path.join` are unaffected (bare name `join` is not a builtin). Footer in text output shows `(N builtin(s) hidden — use ?builtins=true to include)` when any are filtered. `_builtins_hidden` count added to result dict. (session chosen-flame-0314)

### Added (session turbulent-frost-0314)
- **`calls://` `?callees=X` forward lookup** — symmetric to the existing `?target=X` (reverse/callers). `calls://src/?callees=validate_item` scans all definitions of `validate_item` across the project and shows what it calls, with per-file breakdown for functions defined in multiple files. New `find_callees()` in `index.py`; new `_render_callees_text()` in renderer; `?callees=` also supports `?format=json`. If both `callees=` and `target=` are given, `callees=` takes precedence. (session turbulent-frost-0314)

### Fixed (session turbulent-frost-0314)
- **`calls://` text renderer showed basename only** — `_render_text` was using `Path(rec['file']).name` (basename), which is ambiguous when files with the same name exist in different directories. Now uses `rec['file']` directly, which is already project-relative. Regression test added. (session turbulent-frost-0314)
- **`calls` adapter missing from schema contract tests** — `calls` was never added to `expected_schemes` in `test_adapter_contracts.py` after Phase 3 shipped, so the schema contract was never enforced. Fixed: added `calls` to `expected_schemes` and imported `CallsAdapter` for registration. (session turbulent-frost-0314)
- **`calls` schema missing `output_types`, `example_queries`, `notes`** — the adapter contract requires all three. Added `calls_query` and `calls_callees` output types with full JSON schema + example, 5 `example_queries` with `output_type` references, and 5 notes. (session turbulent-frost-0314)

### Documentation (session turbulent-frost-0314)
- **`CALLS_ADAPTER_GUIDE.md`** — added `?callees=X` throughout: Quick Start, URI Syntax table, Query Parameters table + new `### callees` section, callees text output format example, Workflow 6 (forward lookup). Updated `ast://` vs `calls://` comparison table. Updated text output examples to show full relative paths (not basename). (session turbulent-frost-0314)
- **`AGENT_HELP.md`** — updated "Trace function call graph" task: added `?callees=` command + row in the scope comparison table. (session turbulent-frost-0314)
- **`ast/help.py`** — updated Trace Call Graph workflow to include `?callees=` step; updated notes to mention forward lookup. (session turbulent-frost-0314)

### Tests (session turbulent-frost-0314)
- **15 new tests** — `TestFindCallees` (5): callees found, total count, no match, multiple files same name, file+line in match. `TestCallsAdapterCallees` (5): type=calls_callees, matches content, callees takes precedence, missing-both-params error, json format stored. `TestCallsRendererCallees` (5): text shows target, no-match message, empty-calls message, json format, relative path in _render_text. Tests: 4,934 → 4,949. (session turbulent-frost-0314)

### Fixed (session risen-armor-0314)
- **`calls://` renderer crash on every query** — `CallsRenderer` used instance-method signature (`self, data, **kwargs`) but the routing layer calls renderers as class-level functions. This made every `calls://` query crash with `AttributeError: 'str' object has no attribute 'get'`. Converted to static-method pattern (no `self`), matching `ImportsRenderer` and all other adapters. 5 regression tests added. (session risen-armor-0314)
- **`calls://` `format=dot` in query string now works** — previously `?target=fn&format=dot` silently produced text output instead of Graphviz dot. `get_structure()` now stores `_query_format` in the result dict; the renderer applies it with precedence over the CLI `--format` flag. (session risen-armor-0314)
- **`show=calls` included imports in call graph output** — `_render_call_graph` now filters results to only `functions` and `methods` before rendering. Previously, import elements appeared with `(no calls or callers within this file)` which was noise. 5 renderer tests added. (session risen-armor-0314)

### Documentation (session risen-armor-0314)
- **`CALLS_ADAPTER_GUIDE.md`** — new full guide for `calls://` adapter: URI syntax, all 3 output formats (text, JSON, dot), 5 workflows (impact analysis, dead code, execution path tracing, architecture docs, refactoring verification), limitations, caching/performance, FAQ. (session risen-armor-0314)
- **`AST_ADAPTER_GUIDE.md`** — updated: fixed stale FAQ ("call graphs not supported" was wrong since Phase 1/2); added `calls`, `callee_of`, `show` to query params table; added full "Call Graph Analysis" section covering within-file queries, `show=calls` format, cross-file escalation, and JSON field docs; added Workflow 7 (Trace Function Call Graph). (session risen-armor-0314)
- **`AGENT_HELP.md`** — added "Task: Trace function call graph" section with both adapters, scope comparison table, JSON fields reference. (session risen-armor-0314)
- **`ast/help.py`** — added `calls`, `callee_of`, `show` to `_SCHEMA_QUERY_PARAMS`, filters, examples, workflows, notes, and see_also. `reveal help://ast` now surfaces all call graph capabilities. (session risen-armor-0314)

### Added (session destined-altar-0313)
- **Call graph Phase 3: cross-file resolution** — `resolve_callees()` in new `adapters/ast/call_graph.py` joins a function's `calls` list against the file's import symbol map, adding `resolved_file` + `resolved_name` to each entry that can be traced to a file on disk. The existing `calls: List[str]` field is unchanged (backward-compatible); resolved data appears in a new `resolved_calls` field in JSON output. Text renderer shows `db.insert (→ database.py::insert)` inline. (session destined-altar-0313)
- **`calls://` adapter** — new URI scheme for project-level cross-file callers queries. Builds a per-directory inverted callers index (callee → [(file, caller, line)]) cached by mtime fingerprint. Supports `?target=<name>` (direct callers), `?depth=N` (transitive BFS, capped at 5), `?format=dot` (Graphviz output). +25 tests. Tests: 4,899 → 4,924. (session destined-altar-0313)

---

## [0.61.0] - 2026-03-13 (sessions toxic-onslaught-0310, ethereal-leviathan-0310, psychic-frenzy-0310, mystical-sword-0311, kilonova-throne-0311, eternal-launch-0311, turbo-ultimatum-0311, pattering-wind-0311, fluorescent-dawn-0311, astral-observatory-0313, astral-comet-0313, platinum-gleam-0313, mountain-gale-0313, turbulent-hail-0313)

### Fixed (session turbulent-hail-0313)
- **`imports://` false positive: `__init__.py` re-exports flagged as unused** — `_should_skip_import` in `analyzers/imports/types.py` now skips all imports in `__init__.py` files unconditionally. These are re-export patterns (public API surface), never unused code. Regression test added. (session turbulent-hail-0313)
- **M102 false positive: dynamically-dispatched command modules flagged as orphaned** — `_extract_imports_regex` in `rules/maintainability/M102.py` now also scans for dotted string literals (`'pkg.sub.mod'` with 2+ dots) and adds them to the imports set. Catches `importlib.import_module()` calls and dispatch-table string entries. Also: rule plugin files named with the rule code convention (`[A-Z][0-9]+`, e.g. B001.py, E501.py) are now recognized as dynamic entry points and skipped. Regression test added. (session turbulent-hail-0313)
- **B006 false positive: try-then-try fallback pattern flagged as silent exception swallowing** — `_is_intentional_fallback` in `rules/bugs/B006.py` now recognizes when `except Exception: pass` is immediately followed by another `try` block — the multi-attempt fallback pattern. First try fails silently; second try is the alternative approach. Two regression tests added. (session turbulent-hail-0313)
- **B006 real issues fixed in 8 files** — Eliminated `except Exception: pass` + `return default` antipattern by moving the return into the except body (explicit intent): `cli/commands/review.py` (4 cases), `adapters/claude/adapter.py` (1). Used specific exception types where appropriate: `adapters/cpanel/adapter.py` (`OSError` for fcntl/socket), `rules/links/L001.py` (`OSError`), `rules/links/L003.py` (`OSError`). Added explanatory comments where broad catch is genuinely needed: `adapters/git/refs.py`, `adapters/ssl/adapter.py`, `cli/commands/health.py`, `rules/validation/V003.py`, `utils/updates.py`. B006 count: 16 → 0. (session turbulent-hail-0313)
- **`tree_view.py` unused `field` import** — `from dataclasses import dataclass, field` → `from dataclasses import dataclass` after `TreeViewOptions` refactor confirmed `field` was never used. (session turbulent-hail-0313)

### Changed (session turbulent-hail-0313)
- **`show_directory_tree` refactored from 11 params to `TreeViewOptions` dataclass** — `reveal/tree_view.py` now exposes `TreeViewOptions` dataclass collecting all 10 rendering options (depth, show_hidden, max_entries, fast, respect_gitignore, exclude_patterns, dir_limit, sort_by, sort_desc, include_extensions). `show_directory_tree` signature is now `(path, options=None, **kwargs)` — fully backwards-compatible via kwargs fallback. Internal `context` dict now pulls from `options`. (session turbulent-hail-0313)

### Tests (session turbulent-hail-0313)
- **4 new regression tests** — `test_init_py_imports_not_flagged_as_unused` (imports/types.py re-export skip); `test_dynamic_dispatch_string_not_flagged` (M102 string literal scanning); `test_try_then_try_fallback_not_flagged` (B006 multi-attempt pattern); `test_try_then_return_still_flagged` (B006 guard: single-try + return None is still a finding). Tests: 4,861 → 4,865. (session turbulent-hail-0313)

### Fixed (session mountain-gale-0313)
- **Bug: `full-audit` with `--dns-verified` could set `has_failures=True` for excluded domains** — `_get_full_audit_structure` computed `ssl_has_failures` from raw `certs[]`, which includes NXDOMAIN and elsewhere-pointing domains even when they're excluded from `summary`. With `--dns-verified`, a NXDOMAIN domain with an expired cert would trigger `has_failures=True` even though the summary showed no failures. Fix: use `ssl_data['summary']` to compute ssl failures, consistent with how the renderer already computed its icon. Exit code 2 and `.has_failures` in JSON now correctly reflect only domains that point here. (session mountain-gale-0313)

### Added (session mountain-gale-0313)
- **AGENT_HELP: `domain://` task section** — `domain://` (shipped v0.60.0) had no dedicated task entry. Added `Task: "Inspect domain health — DNS, registration, HTTP"` with all sub-views (`/dns`, `/ssl`, `/registrar`, `/whois`), `--check`, `--only-failures`, batch check pattern, and domain:// vs ssl:// decision table. (session mountain-gale-0313)

### Changed (session mountain-gale-0313)
- **`import struct/fcntl/array` moved to module top** in `cpanel/adapter.py` — were lazy-imported inside `_get_local_ips()` body; moved to module-level with other stdlib imports. No behavior change; stdlib modules have no import cost concern. (session mountain-gale-0313)
- **Module docstring updated** in `cpanel/adapter.py` — element list now includes `full-audit` (added platinum-gleam-0313 but not reflected in docstring). Also corrected `S2`/`N1` labels that were present as internal notes, not user-facing text. (session mountain-gale-0313)

### Tests (session mountain-gale-0313)
- **1 new regression test** — `test_full_audit_dns_verified_excluded_failures_do_not_set_has_failures`: two-domain setup (ok.com resolves here, gone.com NXDOMAIN + expired cert); asserts `has_failures=False` and `dns_excluded['expired']==1`. Regression guard for the `ssl_has_failures` bug. Tests: 4,860 → 4,861. (session mountain-gale-0313)

### Added (session platinum-gleam-0313)
- **`cpanel://user/full-audit` element** — composite audit composing ssl + acl-check + nginx ACME in one pass. `reveal cpanel://USERNAME/full-audit` calls `_get_ssl_structure`, `_get_acl_structure`, and (if `/etc/nginx/conf.d/users/USERNAME.conf` exists) the nginx analyzer's ACME chain check. Returns `type: 'cpanel_full_audit'` with `ssl`, `acl`, and `nginx` sub-results plus a top-level `has_failures` flag. Renderer shows per-section summaries and drills into failures; exits 2 on any failure in any component (JSON output also exits 2). Overview `next_steps` updated to surface `full-audit` first. (session platinum-gleam-0313)
- **`cpanel://user/ssl?domain_type=<type>` URI query filtering** — `_parse_connection_string` now handles `?key=value` query params on the element component. `?domain_type=main_domain|addon|subdomain|parked` filters the cert list before sorting/summary. `domain_type_filter` included in result dict. Composable with `--only-failures` and `--dns-verified`. (session platinum-gleam-0313)
- **`--only-failures` for `cpanel://user/acl-check`** — was wired for ssl and nginx, silently ignored for acl. Now flows: `get_structure(only_failures=)` → `_get_acl_structure(only_failures=)` → result dict → `_render_acl`. Renderer hides ok domains; prints `✅ No ACL failures found.` when all pass. `only_failures` stored in result dict for JSON consumers. (session platinum-gleam-0313)
- **U6 follow-on: IP-match verification for `--dns-verified`** — extends existing DNS-verified mode to also detect "resolves but to a different server." New helpers: `_dns_resolve_ips(domain)` (returns list of IPv4s; empty = NXDOMAIN) and `_get_local_ips()` (enumerates non-loopback IPs via `fcntl.ioctl(SIOCGIFCONF)` with hostname fallback; stdlib-only, no new dependency). Per-cert: `dns_points_here: bool|None` (false = resolves but IPs don't overlap local interfaces). Domains with `dns_points_here=False` go into `dns_elsewhere` bucket and are excluded from summary counts, same as NXDOMAIN. Renderer shows `[→ elsewhere]` tag in table and `(N elsewhere-excluded: ...)` in summary line. `dns_elsewhere` in result dict for `| jq '.certs[] | select(.dns_points_here == false)'`. (session platinum-gleam-0313)
- **AGENT_HELP + schema current** — cpanel section fully rewritten: `full-audit` as recommended start, `--only-failures` for acl-check, `?domain_type=` query param, `--dns-verified` with both nxdomain and elsewhere semantics, nginx ACME JSON output. Schema: `_SCHEMA_ELEMENTS`, `_SCHEMA_OUTPUT_TYPES` (new `cpanel_full_audit`, updated `cpanel_ssl`/`cpanel_acl` with all new fields), `_SCHEMA_EXAMPLE_QUERIES` (13 examples including jq patterns), `_SCHEMA_NOTES`. (session platinum-gleam-0313)

### Tests (session platinum-gleam-0313)
- **30 new tests** — `TestCpanelUriQueryParams` (7); `TestCpanelFullAudit` (12); `TestCpanelAclOnlyFailures` (5: flag stored, renderer filters, clean message, shows all without flag); `TestCpanelDnsIpMatch` (6: dns_points_here true/false, elsewhere excluded from summary, nxdomain+elsewhere combined, renderer tags). Tests: 4,830 → 4,860. (session platinum-gleam-0313)

### Added (session astral-comet-0313)
- **`--only-failures` support for `cpanel://user/ssl`** — previously wired only for nginx, never reached cpanel. `only_failures` now flows through `_build_adapter_kwargs` → `get_structure` → `_get_ssl_structure` → result dict → renderer. `_render_ssl` filters to non-ok certs; prints `✅ No failures found.` when all pass. Summary counts remain total (not filtered) so context is preserved. (session astral-comet-0313)
- **`--validate-nginx-acme --format=json`** — previously text-only. Now detects `args.format == 'json'` and outputs `{'type': 'nginx_acme_audit', 'has_failures': bool, 'only_failures': bool, 'domains': [...]}`. Works with `--only-failures`. Exit code 2 still fires on failures. Useful for agents that want to `| jq` or process results programmatically. (session astral-comet-0313)
- **`--no-fail` / `--exit-zero` added to Explicitly Not Planned** in ROADMAP.md with reasoning. `|| true` documented in AGENT_HELP under new "Exit code 2 breaking my pipeline" troubleshooting entry. (session astral-comet-0313)

### Fixed (session astral-comet-0313)
- **`cpanel://user/ssl` cert entries now include `domain_type`** — each cert entry now carries `'domain_type': d['type']` (values: `main_domain`, `addon`, `subdomain`, `parked`). The `_get_ssl_structure` method was discarding the `type` field from `_list_user_domains`. Renderer now shows subdomain/parked breakdown in the expired count: `"53 expired (47 subdomain/parked)"` instead of just `"53 expired"`, making it clear which expired certs are fallback subdomains vs customer-owned domains. (session astral-comet-0313)

### Tests (session astral-comet-0313)
- **11 new tests** — `test_ssl_cert_entries_include_domain_type`, `test_render_ssl_expired_subdomain_breakdown` (domain_type work); `TestCpanelSslOnlyFailures` (5 tests: adapter flag passthrough, renderer filtering, clean-message); `TestValidateNginxAcmeJsonOutput` (4 tests: valid JSON, domain rows, only-failures filter, has_failures false). Tests: 4,819 → 4,830. (session astral-comet-0313)

### Fixed (session astral-observatory-0313)
- **`--capabilities`, `--explain-file`, `--show-ast` crash with `TypeError` when no path given** — `reveal --capabilities` (without a file) raised `TypeError: expected str, bytes or os.PathLike object, not NoneType` deep in `Path()`. All three handlers now guard `if path is None` at entry and print `Usage: reveal <file> --flag` to stderr + exit 1. `--decorator-stats` was already safe (defaults to `.`). (session astral-observatory-0313)
- **9 unused imports removed** — `get_run_metadata` (autossl/adapter.py), `Optional` (autossl/parser.py, cli/commands/review.py), `List` (markdown/operations.py, analyzers/jsonl.py, analyzers/toml.py), `Tuple` (cli/commands/review.py), `Dict` (cli/routing.py), `cast` (treesitter.py). All verified genuinely unused via grep. (session astral-observatory-0313)

### Tests (session astral-observatory-0313)
- **3 new no-path regression tests** — `test_handle_capabilities_no_path`, `test_handle_explain_file_no_path`, `test_handle_show_ast_no_path` in `test_cli_handlers.py`. Each asserts exit 1 + "Usage:" in stderr. Tests: 4,816 → 4,819. (session astral-observatory-0313)

### Added
- **BACK-014: `nginx://` adapter `get_schema()` — completes 21/21 adapter schema coverage** — `reveal help://schemas/nginx` now works. Schema covers all 8 output types (`nginx_sites_overview`, `nginx_vhost_summary`, `nginx_vhost_not_found`, `nginx_vhost_ports`, `nginx_vhost_upstream`, `nginx_vhost_auth`, `nginx_vhost_locations`, `nginx_vhost_config`), 5 elements, 7 example queries. `AGENT_HELP.md` updated from "20 of 21" to "all 21 adapters"; nginx and cpanel added to schemas listing. (session kilonova-throne-0311)
- **BACK-015: Comprehensive `nginx://` URI adapter tests** — 56 new tests in `tests/adapters/test_nginx_uri_adapter.py` covering: init/URI parsing, `get_schema()` completeness, overview mode, vhost-not-found handling, full vhost summary, all 5 element endpoints (ports/upstream/auth/locations/config), `get_available_elements()`, and 7 helper unit test classes (`_extract_ports`, `_extract_upstreams_referenced`, `_find_upstream_definitions`, `_extract_auth_directives`, `_extract_location_blocks`, `_detect_warnings`, `_resolve_symlink_info`). Tests: 4,696 → 4,752. (session kilonova-throne-0311)
- **BACK-009: `markdown://` body text search via `?body-contains=`** — `reveal 'markdown://docs/?body-contains=nginx'` searches file body content (text after frontmatter) rather than frontmatter fields. Case-insensitive substring match. Multiple `body-contains=` params are AND'd (all terms must appear). Combines cleanly with frontmatter filters (`type=guide&body-contains=nginx`) and result control (`limit=`, `sort=`). Files without frontmatter are also matched. Implemented in `files.read_body_text()`, `filtering.matches_body_contains()`, extracted from query string before legacy/new filter parsing. 9 new tests.
- **BACK-007: Local SSL cert file validation from nginx config** — `reveal ssl://nginx:///path/to/config --check --local-certs` parses `ssl_certificate` directives from nginx config files and validates each referenced cert file directly on disk — no network connection required. Reports expiry status (pass/warning/failure) per cert file with domain names, CN, issuer, and days until expiry. Deduplicates by cert path (one report per unique file even across multiple server blocks). Complements the existing domain-check mode (`--check` without `--local-certs`, which connects to live servers). `NginxAnalyzer` now also exposes `extract_ssl_cert_paths()` and `_parse_server_block` now captures `cert_path`/`key_path` from `ssl_certificate`/`ssl_certificate_key` directives. 15 new tests.
- **BACK-003: XLSX cross-sheet search** — `reveal xlsx://file.xlsx?search=pattern` scans every sheet in the workbook and returns matching rows (case-insensitive) with sheet name, row number, and cell content grouped by sheet. `?search=X&limit=N` caps total results. Result type `xlsx_search`; JSON output supported. Also fixes a silent bug in `XlsxAnalyzer._get_cell_value`: inline-string cells (`t="inlineStr"`, used by openpyxl and similar) returned empty string — now resolved correctly. 18 new tests.
- **BACK-006: WHOIS integration for `domain://`** — `reveal domain://example.com/whois` now returns full WHOIS data (registrar, creation/expiry dates, nameservers, status, DNSSEC). Domain overview (`reveal domain://example.com`) now includes a Registration section showing registrar + dates. `/registrar` element also enriched with WHOIS fields. `python-whois` is an optional dep (`pip install reveal[whois]`); if absent, all three outputs degrade gracefully with an install hint. 11 new tests.

### Fixed
- **BACK-016: `json://` error message now shows plain path** — `reveal json:///path/to/file.py` previously showed `"JSON file not found: json:/path/to/file.py"` (with spurious `json:` scheme prefix). Root cause: `_try_full_uri_init` passes full URI `json:///path` to `JsonAdapter`, and `Path('json:///path')` normalizes to `PosixPath('json:/path')`. Fix: `parse_path()` now strips `json://` prefix when present. Error message is now `"Error: file.py is not valid JSON."` with a suggestion. 3 new regression tests. (session kilonova-throne-0311)
- **`stats://` path always showed `.`** — renderer used `result.get('path', '.')` but the Output Contract stores the path under `source`. `"Codebase Statistics: ."` now shows the actual directory. Regression test added.
- **`imports://` path always showed `.`** — `_render_import_summary` defaulted to `resource='.'`. Now reads `result.get('source', resource)` for display. Verified absolute and relative paths both show correctly.
- **BACK-001: bare integer / `:N` line nav now consistent** — `reveal file.py 73` and `reveal file.py :73` previously errored with "No element found" when the target line was outside any named element (imports, module-level code). Now falls back to a ±10-line context window so every line reference returns something useful. `_extract_line_range` also now clamps `end_line` to file length instead of failing.
- **BACK-005: `ast://` unknown filter key now hints** — `reveal 'ast://src/?badkey=foo'` previously returned silent 0 results. Now emits "not a recognized filter key — valid keys: complexity, decorator, lines, name, size, type". Known-shorthand hints (`?functions → ?type=function`) unchanged.
- **BACK-008: `git://dir/` error message** — terse error when a directory path is given now explains expected repo-root form with absolute path example.
- **BACK-012: L003 false positives on Django/Flask projects** — `_detect_framework()` now recognises Django (`manage.py` + django import) and Flask (`from flask import` / `Flask(__name__)`). Routes in those projects are dynamic and can't be validated against the filesystem; L003 now skips them entirely instead of flagging every route as broken. Default framework fallback changed from `'fasthtml'` to `'static'` (safer for projects with no detectable framework). 6 new tests.
- **BACK-010: explicit `level` field in `ImportStatement`** — relative import levels now tracked explicitly rather than inferred, improving code clarity in the resolver.
- **BACK-011: `analyzer` passed directly to `_handle_outline_mode`** — removed redundant re-resolution that previously used `None`.

### Added (session kilonova-throne-0311 continued)
- **`autossl://` and `cpanel://` schemas enriched with `example_queries` + `notes`** — both schemas were missing `example_queries` entirely, an AI-agent discoverability gap. autossl gets 4 examples + 5 notes; cpanel gets 6 examples + 4 notes. (session kilonova-throne-0311)
- **Adapter contract tests expanded from 14 → 20 adapters** — `tests/test_adapter_contracts.py` now tracks all non-demo adapters: autossl, cpanel, domain, nginx, ssl, xlsx added. New `test_all_adapters_have_get_schema` verifies that all 20 adapters return a valid schema dict with `adapter` and `output_types` keys. Tests: 4,755 → 4,756. (session kilonova-throne-0311)
- **Schema `example_queries` enrichment sweep** — all 19 adapters (excluding meta `help://`) now have complete example coverage: `domain://` added `/whois` + `/registrar` (was missing 2 of 4 elements); `python://` added `imports` + `debug/bytecode` (listed in elements but absent from examples); `env://` expanded from 3 → 5 (json format + jq pipeline); `xlsx://` added `?search=` cross-sheet examples (BACK-003 feature); `imports://` added single-file scan example. (session kilonova-throne-0311)

### Added (session kilonova-throne-0311, continued)
- **All 19 non-demo/help adapter schemas now have `notes` arrays** — 8 schemas were missing notes: ast, ssl, stats, json, markdown, xlsx, env, reveal. Notes surface adapter-specific behavior, gotchas, and usage patterns to AI agents consuming `help://schemas/<adapter>`. Each adapter now has 4–7 notes. (session kilonova-throne-0311)
- **Schema contract tests enforce `notes`, `example_queries`, and `uri` key** — `test_all_adapters_have_get_schema` now asserts: `notes` is a non-empty list; `example_queries` exists; each example uses `uri` key (not `query`). Prevents regressions on new adapters shipping with incomplete schemas. (session kilonova-throne-0311)
- **Element coverage audit: all static elements now have example queries** — ssl (/subject, /issuer, /dates, /full), mysql (/performance, /variables), claude (/timeline, /context), python (/env) were all listed in `elements{}` but absent from `example_queries`. Added 8 missing examples across 4 adapters. AI agents can now discover all element endpoints from the schema alone. (session kilonova-throne-0311)
- **AGENT_HELP.md schema example updated** — example schema in "Machine-Readable Schemas" section now shows the `notes` field and the "What you get" list explicitly includes notes as a discoverable field. (session kilonova-throne-0311)
- **`output_types` schema completeness audit — 19 missing types added** — 7 adapter schemas had example_queries referencing output types not listed in `output_types`. Fixed: ssl (+4: ssl_subject, ssl_issuer, ssl_dates, ssl_full), xlsx (+1: xlsx_search), mysql (+2: mysql_performance, mysql_variables), python (+1: python_bytecode), domain (+3: domain_whois, domain_registrar, domain_health), reveal (+1: code_element), claude (+7: claude_user_messages, claude_assistant_messages, claude_thinking, claude_message, claude_timeline, claude_context, claude_search_results). Total: 77 output types across 19 adapters. (session kilonova-throne-0311)
- **Contract tests enforce output_type reference consistency** — `test_all_adapters_have_get_schema` now verifies each `example_queries[n].output_type` resolves to a defined entry in `output_types`. Cross-adapter references (e.g., `domain/ssl` returning `ssl_certificate`) are explicitly whitelisted. (session kilonova-throne-0311)

### Fixed (session kilonova-throne-0311, continued)
- **6 invalid `ast://` filter params in `help://examples` recipes** — `kind=function` (not a real ast:// filter) replaced with `type=function` in 5 recipes. `visibility=public` recipe replaced with `type=class&sort=name`. `has_docstring=false` recipe replaced with `type=function&lines>50&sort=-lines`. (session kilonova-throne-0311)
- **Invalid `git://src?since=7days` in debugging recipe** — `since` is not a `git://` query param; replaced with `git://.?type=history`. (session kilonova-throne-0311)

### Fixed (session kilonova-throne-0311 continued)
- **3 unused imports removed via `imports://` self-scan** — `import sys` (dev.py), `import subprocess` (pack.py), `import socket` (N007.py) were genuinely unused. Discovered by running `reveal 'imports://reveal/?unused'` on the reveal codebase itself. (session kilonova-throne-0311)
- **`help://examples` (no slash) now shows task list** — previously "Element not found"; now "Specify a task. Available: ...". `help://examples/` improved from "Unknown task ''" to "Specify a task". (session kilonova-throne-0311)
- **`help://schemas/` now lists available adapters** — previously "No adapter named ''"; now "Specify an adapter. Available: ...". (session kilonova-throne-0311)
- **`help://schemas/help` now gives explicit error** — "HelpAdapter does not provide a machine-readable schema. This is expected for meta-adapters like help://". Previously returned None → "Element not found". (session kilonova-throne-0311)
- **`help://schemas/badname` error includes adapter list** — "No adapter named 'xlxs'. Available: ast, autossl, ..." with `available_adapters` array in JSON output. AI agents can now programmatically discover valid adapter names from any schema error. (session kilonova-throne-0311)

### Fixed (session eternal-launch-0311)
- **`help://examples/*` and `help://schemas/*` rendered as stubs** — `query_recipes` and `adapter_schema` result types were not registered in `render_help()`'s dispatch table, so both fell through to `_render_help_adapter_specific` which produced only a header stub (no content). Added `_render_query_recipes` (shows task + recipe list with goal/query/description/output_type) and `_render_adapter_schema` (shows uri_syntax, query_params, elements, output_types, example_queries, cli_flags, notes). Both registered. (session eternal-launch-0311)
- **`help://schemas` (no trailing slash) routed to wrong static guide** — bare `schemas` matched `SCHEMA_VALIDATION_HELP.md` before hitting the schemas listing route. Added `topic == 'schemas'` check alongside existing `topic == 'schemas/'`. (session eternal-launch-0311)
- **`help://schemas` bare and `help://examples` bare showed stderr errors, not listings** — both routes returned an error dict with `available_adapters`/`available_tasks`. Renderers now treat these as listing mode (no adapter/task name supplied); unknown adapter/task names still exit(1). (session eternal-launch-0311)
- **`help://schemas/unknown_adapter` showed listing, not error** — renderer's `if available_adapters:` check didn't distinguish "bare listing" from "unknown name listing". Fixed: only show listing when `adapter == ''`; unknown names show error + exit(1). (session eternal-launch-0311)
- **5 recipe output_type names didn't match schema definitions** — `ast_query_results` → `ast_query` (12 occurrences), `git_log` → `git_ref`, `stats_results` → `stats_summary`, `links` → `markdown_query`, `outline` → `markdown_query`. The contract test `test_recipe_output_types_resolve_to_schema_types` now enforces alignment. (session eternal-launch-0311)
- **`_render_adapter_schema` crashed on markdown/cpanel query_params** — those adapters use flat string values in `query_params` (e.g. `'body-contains=term': 'description...'`). Renderer now handles both dict and string param values. (session eternal-launch-0311)

### Fixed (session turbo-ultimatum-0311)
- **`stats://src --only-failures` in quality recipe was silently a no-op** — `--only-failures` is not implemented in the stats adapter (check/batch mode only); it was listed as a CLI flag and cited in schema notes without effect. Quality recipe replaced with `stats://src?hotspots=true` which actually shows files with issues. stats schema `--only-failures` flag removed; replaced with `--hotspots` and `--format=json` which work. (session turbo-ultimatum-0311)
- **ast schema claimed complexity "heuristic-based (line count proxy)"** — outdated since tree-sitter was added. Proper McCabe cyclomatic complexity is calculated for all 50+ tree-sitter languages; line-count heuristic is only the fallback for unsupported languages. Schema note updated to reflect reality. (session turbo-ultimatum-0311)
- **ast text output groups by file, making `sort=` invisible** — text renderer always groups results by filename (alphabetical). Sort IS applied to the underlying data (verifiable via `--format=json` or `--format=grep`). Added schema note: "text output groups results by file; use --format=json or --format=grep for globally sorted output". (session turbo-ultimatum-0311)
- **Cross-field OR syntax broken in RECIPES.md** — `reveal 'ast://./src?complexity>30|lines>150'` returns 0 results because `|` is for same-field OR only (e.g., `type=function|class`). "Find god functions" recipe fixed to use `&` (AND). (session turbo-ultimatum-0311)
- **AGENT_HELP.md jq pipeline used wrong field names** — `file_path` → `file`, `line_number` → `line`, `select(.depth > 10)` → `select(.complexity > 10)` (depth is nesting depth, not cyclomatic complexity). (session turbo-ultimatum-0311)
- **`imports://` schema missing false positive warning** — decorator-based registration imports (e.g., `from . import adapter` in `__init__.py`) are flagged as unused but are intentional side-effect imports. Added schema note. (session turbo-ultimatum-0311)
- **`reveal://rules` listed utility modules as rules** — `get_rules()` discovered all `.py` files in rule category directories, including `validation/utils.py` and `validation/adapter_utils.py`. Fix: skip files not starting with uppercase (rule codes are always uppercase-first: V001, B001, etc.). Validation category: 23 → 21 actual rules. (session turbo-ultimatum-0311)

### Tests (session turbo-ultimatum-0311)
- **`test_rules_exclude_utility_modules`** — asserts `utils` and `adapter_utils` not present in rules list; also asserts all rule codes start with uppercase. Prevents recurrence of the utility-as-rule bug. Tests: 4,770 → 4,771. (session turbo-ultimatum-0311)

### Tests (session eternal-launch-0311)
- **16 new `TestHelpAdapter` tests** — cover all new/fixed routes: `help://schemas` listing, `help://schemas/ast` data and rendering, `help://schemas/unknown_adapter` error + stderr, `help://examples` listing, `help://examples/quality` data and rendering, all 6 task categories validation. Tests: 4,768 → 4,770. (session eternal-launch-0311)
- **`TestHelpSystemContracts` — 3 new contract tests** — `test_recipe_output_types_resolve_to_schema_types` prevents recipe/schema drift; `test_all_example_tasks_have_recipes` guards empty categories; `test_all_adapter_schemas_render_without_error` catches renderer regressions across all adapters. (session eternal-launch-0311)

### Documentation
- **AGENT_HELP.md** — bare integer line nav (`reveal file.py 73`) added to line-number section and quick-reference table.
- **AGENT_HELP.md — 'Inspect nginx vhost configuration' task section (16th)** — Covers all 7 `nginx://` views, "when to use" table, and cross-adapter workflow (nginx + ssl, nginx + domain). (session kilonova-throne-0311)
- **`help://examples/` — `infrastructure` and `documentation` recipe categories** — `reveal help://examples/infrastructure` returns 6 recipes for nginx vhost inspection, nginx overview, upstream health, SSL cert check, nginx SSL from config path, and domain health. `reveal help://examples/documentation` returns 5 recipes for markdown body-contains search, frontmatter filter, body+sort combo, link validation, and outline view. Error listing for unknown tasks now includes all 6 categories. (session kilonova-throne-0311)

### Refactored (session fluorescent-dawn-0311)
- **Help file blobs decomposed; nginx parse functions extracted; renderer tests added** — Quality 97.4 → 97.7/100; tests 4771 → 4816. Three changes:
  - `adapters/reveal/help.py` and `adapters/markdown/help.py` (both 55/100): large data blobs extracted to module-level constants (`_SCHEMA_OUTPUT_TYPES`, `_SCHEMA_EXAMPLE_QUERIES`, `_HELP_EXAMPLES`, `_HELP_WORKFLOWS`, `_SCHEMA_QUERY_PARAMS`). Both files exit the 55/100 hotspot list.
  - `analyzers/nginx.py`: `_parse_server_block` (complexity 19) → `_apply_server_block_line` helper isolates per-line dispatch; `_parse_block_directives` (complexity 16) → `_accumulate_pending` + `_try_capture_direct_directive` helpers.
  - `adapters/nginx/renderer.py`: 45 new tests in `tests/adapters/test_nginx_renderer.py` via `capsys`, covering all 13 render methods (was 14.8% covered).

### Refactored (session fluorescent-dawn-0311, continued)
- **Nesting depth hotspots eliminated — quality 99.5 → 99.8/100** — 40+ depth>4 functions across the codebase reduced to depth≤4. All 4816 tests pass. Functions: 2431 → 2436 (helpers extracted). Key fixes by file:
  - `adapters/python/modules.py`: `_annotate_editable()` extracted (was inline try/with/if at depth 6 inside `get_pip_package_metadata`)
  - `adapters/json/introspection.py`: `_key_to_path()` extracted, eliminating if/else at depth 5 inside `_flatten_recursive`
  - `adapters/json/adapter.py`: `_parse_filters_safe()` extracted, collapsing try/if nesting in `__init__`
  - `adapters/stats/queries.py`: `_apply_yaml_config_file()` extracted, reducing `get_quality_config` from depth 6 → 4
  - `adapters/stats/analysis.py`: `_is_excluded_code_only()` extracted, collapsing triple-if code_only block in `find_analyzable_files`
  - `rendering/adapters/markdown_query.py`: `_print_frontmatter_item()` extracted from `_render_single_file` list-value loop
  - `display/filtering.py`: `GitignoreParser._parse()` refactored using `read_text()` + `splitlines()` (eliminates try/with/for nesting)
  - `display/metadata.py`: `_format_display_key()` extracted, replacing nested key-format if/else
  - `adapters/markdown/adapter.py`: `_extract_body_contains()` extracted from `__init__` body-contains loop

### Refactored (session pattering-wind-0311)
- **9 high-complexity functions decomposed across 8 files** — functions with complexity>15 dropped from 30 → 3. All 4771 tests pass. Quality: 97.3 → 97.4/100. Functions: 2280 → 2327.
  - `autossl/parser.py`: `parse_run` (complexity 49) → `_process_indent0/1/2/3`, `_parse_log_lines`, `_build_user_list`
  - `adapters/domain/adapter.py`: `_check_http_response` (40) → `_NoRedirect`, `_follow_redirect_chain`, `_classify_http_check`, `_aggregate_http_checks`
  - `rendering/adapters/help.py`: `_render_adapter_schema` (40) → 9 `_render_schema_*` section helpers
  - `cli/routing.py`: `_apply_claude_display_hints` (38) → `_apply_slice`, `_apply_workflow_filters`, `_apply_session_list_filters`, `_apply_messages_slice`; `handle_file_or_directory` (28) → 4 guard functions + 2 routing helpers; eliminates duplicate head/tail/range slice logic
  - `file_handler.py`: `_handle_cpanel_certs` (40) → `_load_disk_cert`, `_load_live_cert`, `_cert_match_label`, `_format_disk/live/match_col`; `_handle_validate_nginx_acme` (23) → `_format_acl_col`, `_format_acme_ssl_col`, `_fetch_acme_ssl_data`
  - `adapters/ssl/renderer.py`: `_render_ssl_cert_file_validation` (28) → `_render_cert_file_failures/warnings/passes` static methods
  - `cli/commands/review.py`: `_render_report` (26) → 5 section renderers
  - `tree_view.py`: `show_file_list` (27) → `_collect_matching_files`, `_sort_files`

---

## [0.60.0] - 2026-03-10

### Added (session earthly-phoenix-0310)
- **`nginx://` URI adapter** — domain-centric nginx vhost inspection (21st adapter). Closes the documented-but-unimplemented gap (Issue 3 in REVEAL_ISSUES_REPORT.md, v0.54.4). `reveal nginx://domain` finds the config file by `server_name`, parses it, and shows a structured summary: config file + symlink status, ports (80/443, SSL, redirect), upstream servers + TCP reachability, auth directives, location blocks with targets. Sub-paths: `/ports`, `/upstream`, `/auth`, `/locations`, `/config`. `reveal nginx://` lists all enabled sites. Searches `/etc/nginx/sites-enabled/` and `/etc/nginx/conf.d/` automatically. Zero extra dependencies.
- **`domain://` HTTP response check** — `--check` now makes actual HTTP/HTTPS requests and reports status codes + redirect chains, closing the gap where `--check` validated DNS and SSL cert but never hit the endpoint. Shows `HTTP (80): 301 → https://... (200)` style output. On failure or wrong-service redirect, suggests `reveal nginx://domain` as next step. Sourced from `docs/tools/reveal/REVEAL_NGINX_RUNTIME_FEEDBACK.md` (session zayiyu-0310).

### Fixed (session spinning-asteroid-0310)
- **`nginx://` glob pattern** — `_find_config_for_domain` and overview mode used `*.conf` glob, missing all extension-less files in `sites-enabled/` (42 of 44 vhosts on tia-proxy). Now uses `_iter_nginx_configs()` which mirrors nginx's own include logic: `sites-enabled/` takes all files; `conf.d/` takes `*.conf` only; backup/temp files (`.bak`, `.backup-*`, `.old`) are excluded everywhere. Found during tia-proxy validation.
- **`nginx://` nested location parsing** — `_parse_server_block_for_domain` regex handled only 1 level of brace nesting, causing the SSL server block to be missed when config used nested `location ~*` inside `location /`. Extended to 3 levels of nesting. Symptom: adapter reported "No HTTPS listener" for configs that had `listen 443 ssl`. Found during tia-proxy validation (frono.mytia.net).
- **`nginx://` stability promoted to Beta** — adapter validated against 44 real vhosts on tia-proxy; 0 errors, all domains resolved correctly. Stability updated from Experimental → Beta.

## [0.59.0] - 2026-03-03

### Added (sessions jeruya-0303, amethyst-prism-0303)
- **`CpanelAdapter.get_schema()`** — all 20 URI adapters now support `help://schemas/<adapter>`. Covers all 4 cpanel output types (`cpanel_user`, `cpanel_domains`, `cpanel_ssl`, `cpanel_acl`) with triggered_by, description, and full JSON Schema properties. `reveal help://schemas/cpanel --format=json` now works.
- **`--help` argument groups** — replaced the flat 70+ flag wall with 12 named sections surfacing the flag taxonomy documented in ADAPTER_CONSISTENCY.md: Output [global], Discovery, Navigation, Display, Type-aware output, Quality checks, Universal adapter options, Markdown, HTML, Schema validation, SSL adapter, Nginx/cPanel adapter. No behavior change; extracted `_add_global_options()` helper so subcommand parsers still inherit globals via `parents=`.

### Documentation (session jeruya-0303)
- **CLI flag taxonomy** — ADAPTER_CONSISTENCY.md updated with explicit three-tier breakdown: global / universal / adapter-specific flags, plus new "Adapter-Specific Flags vs Query Parameters" section with architectural principle, current-vs-target migration table, and guidance for adapter authors.
- **QUERY_PARAMETER_REFERENCE.md** — fixed stale "Adapters Without Query Parameters" section: split into adapters using element paths (correct) vs adapters with flags-as-workaround (migration candidates: cpanel://, ssl://, claude://). Named `ast://` as the reference implementation.
- **QUERY_SYNTAX_GUIDE.md** — added architectural note in "when to use flags" section cross-linking to ADAPTER_CONSISTENCY.md.

## [0.58.0] - 2026-03-03

### Added (session opal-tint-0303)
- **`autossl://` adapter** — inspect cPanel AutoSSL run logs at `/var/cpanel/logs/autossl/`. `reveal autossl://` lists available runs; `reveal autossl://latest` parses the most recent run, showing per-user/per-domain TLS outcomes (ok/incomplete/defective), defect codes (CERT_HAS_EXPIRED, DEPTH_ZERO_SELF_SIGNED_CERT), and DCV impediment codes (TOTAL_DCV_FAILURE, NO_UNSECURED_DOMAIN_PASSED_DCV). `reveal autossl://TIMESTAMP` parses a specific run. `--format=json` for scripting. 20th URI adapter.

## [0.57.0] - 2026-03-03

### Added (session zaheye-0303)
- **`reveal health --all`** — auto-detects health check targets from context: first checks `.reveal.yaml` `health.targets`, then falls back to common source dirs (`src/`, `lib/`, `app/`, or top-level Python package), then `.`. No more slow `reveal health .` on large repos.
- **`health.targets` config support** — `.reveal.yaml` can declare `health: targets: [src/, ssl://api.example.com]` for `--all` to use.
- **`claude:// --base-path DIR`** — override `CONVERSATION_BASE` at runtime: `reveal claude:// --base-path /mnt/wsl/.claude/projects`. Enables use with WSL, mounted volumes, Zack/Mark Windows machines, or any non-default Claude session directory. Works for session listing and individual session lookup.

### Fixed (session zaheye-0303)
- **`reveal pack` key-directory scoring** — `'main'` substring was falsely matching `maintainability`, causing all rules in that directory to score +2.0 as "key modules". Now uses whole-path-component matching (`Path.parts` set intersection), fixing `reveal/rules/maintainability/*.py` files from being over-scored.
- **Mypy cleanup — 121 → 0 errors**: Phase 1 (121→33): `get_structure` return type, treesitter class-level attrs, adapter signature fixes. Phase 2 (33→0): str()/cast() for no-any-return, typed variables for StructureOptions returns, `parse_host_port` return type fix, unused `type: ignore` removal across 19 files.

### Fixed (session prism-tone-0303)
- **`--sort modified` alias for `'mtime'`** — `reveal dir/ --files --sort modified` and `reveal dir/ --sort modified` were silently ignored because `'modified'` wasn't a recognized sort key in `tree_view.py`. Now accepted as an alias for `'mtime'` in both `show_file_list` and `_get_sorted_entries`.

### Added (session techno-thrasher-0303)
- **Parser inheritance consistency** — `review`, `health`, `pack` parsers now use `parents=[_build_global_options_parser()]`, matching `check`. All 4 subcommand parsers now inherit `--format`, `--copy`, `--verbose`, `--no-breadcrumbs` uniformly.
- **`--check` one-implementation rule** — routing.py `--check` path now calls `run_check(args)` from `commands/check.py` directly, eliminating dead code duplication. `handle_recursive_check` import removed.

### Added (session ultra-warmonger-0303)
- **`reveal dev` subcommand** — developer tooling: `reveal dev new-adapter`, `new-analyzer`, `new-rule` (wraps scaffold), `reveal dev inspect-config` (shows effective `.reveal.yaml`).
- **`reveal review` subcommand** — PR review workflow. Orchestrates diff + check + hotspots + complexity into a unified report. Supports git range syntax (`reveal review main..feature`) and path syntax (`reveal review ./src`). `--format json` for CI/CD gating.
- **`reveal health` subcommand** — unified health check across code, SSL, databases, DNS. Routes by target type. Exit codes: 0=pass, 1=warn, 2=fail. Composable: `reveal health ./src ssl://example.com`.
- **`reveal pack` subcommand** — token-budgeted context snapshot for LLM consumption. `--budget N` (tokens) or `--budget N-lines`. `--focus TOPIC` weights matching files. Prioritizes entry points → key modules → recency. `--verbose` shows per-file token/line counts.
- **`--sort -field` syntax** — `reveal 'markdown:///path/' --sort -modified` now works. argv preprocessing converts space-form to `=` form before argparse.
- **CLI flags sections in `help://` topics** — `help://ssl`, `help://nginx`, `help://markdown`, `help://html` each show a "CLI Flags" section listing adapter-specific flags with descriptions. `_render_help_cli_flags()` added to help renderer.

### Fixed
- **SSL batch flags error-with-hint** — `--expiring-within`, `--summary`, `--validate-nginx` now fail with a helpful error and `ssl://` URI hint when used on local paths.
- **Markdown `--related` error-with-hint** — `--related`, `--related-all` now fail with helpful error when used on non-markdown files.

## [0.56.0] - 2026-03-03

### Added (session celestial-mage-0303)
- **`reveal check` subcommand** — canonical entry point for quality checks. `reveal check ./src` replaces `reveal ./src --check`. Clean namespace, own `--help`, own `--rules`/`--explain`. 8 flags removed from global `--help` (`--check`, `--select`, `--ignore`, `--only-failures`, `--recursive`, `--config`, `--no-group`, `--advanced`).
- **`_build_global_options_parser()`** — shared parent parser. Subcommands inherit `--format`, `--copy`, `--verbose`, `--no-breadcrumbs`, `--disable-breadcrumbs` via `parents=` without re-declaration. Foundation for all future subcommands.
- **`reveal check --help`** — subcommand-specific help with examples and rule category reference.
- **`--check` deprecation hint** — `reveal ./src --check` still works, but prints `hint: --check is deprecated; use reveal check <path>` to stderr. Non-breaking transition.
- **Nginx/cPanel error-with-hint guards** — `--diagnose`, `--check-acl`, `--validate-nginx-acme`, `--check-conflicts`, `--cpanel-certs` now fail with a helpful error message when used on non-nginx files (e.g., `.py`, `.js`, `.md`). Follows the `--hotspots` pattern. Flags still work on `.conf` files.
- **Subcommands in `reveal --help`** — epilog now shows `reveal check <path>` as the modern form.

## [0.55.0] - 2026-03-03

### Added (sessions enigmatic-wave-0303, solar-observatory-0303)
- **`--files` — flat file listing replacing `find dir/ | sort -rn`** — shows all files sorted by mtime (newest first) with timestamps. Combines with `--ext`, `--sort`, `--asc`/`--desc`. Respects `.gitignore` and `--exclude` patterns. Replaces the most common shell one-liner in TIA workflow.
- **`--ext EXTS` — extension filter** — comma-separated extensions (e.g., `--ext md` or `--ext py,md`). Works on directory trees and `--stdin` pipelines. Case-insensitive, leading-dot-tolerant.
- **`--sort FIELD` extended** — now works with `--files` (sort by `mtime`, `size`, `name`) in addition to existing code element sorting. `--sort name --files` gives alphabetical listing.
- **`--desc` / `--asc` flags** — explicit sort direction. `--files` defaults newest-first; `--asc` reverses to oldest-first. `--sort modified --desc` in element views sorts descending.
- **`--sort` injects into URI query string** — `reveal stats://. --sort complexity --desc` now passes `sort=-complexity` to adapter automatically; no need to embed sort in the URI manually.
- **`--meta` on directories** — shows summary: file count, total size, modification range, breakdown by extension. Outputs JSON with `--format json`.

## [0.54.8] - 2026-03-02

### Fixed (session distant-voyage-0302)
- **B8 — `claude://tools` showed counts only, no commands** — `get_all_tools()` now captures `detail` via `_extract_tool_detail()` for every tool call (preferred: Claude's description; fallback: `command[:80]`). Renderer shows up to 8 details per tool with "...and N more" for longer lists. Previously "Bash: 58 calls" told you nothing; now you see the actual commands run.
- **Bash command truncation 60→80** — `_extract_tool_detail()` raw command fallback extended to 80 chars so full reveal URIs and common compound commands fit without mid-argument truncation.

## [0.54.7] - 2026-03-02

### Fixed (session obsidian-kaiju-0302)
- **Issue 3 — `claude://sessions` errored with "Conversation not found for session: sessions"** — `sessions` was parsed as a session name and fell through to `_load_messages()`. Added `sessions` and `sessions/` to the early-exit guards in `get_structure()`, routing to `_list_sessions()` (mirrors the existing `search` guard).
- **Issue 4 — Session overview showed raw UUID, no title** — `get_overview()` now derives a `title` from the first user message: first line, max 100 chars, handles both string content and list-of-items content. Renderer prints it below the session name. `None` when no user text is found (overview still works).
- **Issue 5 — `help://claude` try_now used `$(basename $PWD)` bash substitution** — replaced with static example session name (`infernal-earth-0118`) plus a `reveal claude://` listing entry. Added two notes explaining how to get the current session name on bash/zsh (`basename $PWD`) and PowerShell (`Split-Path -Leaf $PWD`).

## [0.54.6] - 2026-03-02

### Fixed (session jewaha-0302)
- **B6 — `claude://` listing inflated by subagent files** — `_list_sessions()` was including `agent-*.jsonl` subagent files as duplicate session entries (2841 phantom sessions on a typical TIA machine; 45 on Frono). Now skips any JSONL file whose stem starts with `agent-`.
- **B7 — `_find_conversation()` fragile agent-file ordering** — strategy 1 was relying on alphabetic ordering (`0` < `a`) to accidentally return the main JSONL over agent files. Now explicitly filters agent files from the candidate list before picking `[0]`.
- **B2 — `claude://search?query=` returned "session not found"** — `search` was parsed as a session name, causing a confusing error. Now caught before `_load_messages()` and returns a structured `claude_error` with a hint pointing to `tia search sessions "<term>"`.

## [0.54.5] - 2026-03-01

### Fixed (session charcoal-glow-0301)
- **N003 false positives — `include` snippets not resolved** — `_find_proxy_headers()` now follows `include` directives in proxy location blocks. Resolves paths relative to the config file's directory then the nginx root (e.g. `/etc/nginx/snippets/tia-proxy-headers.conf`). If the included file contains the required headers, N003 is suppressed. If the include exists but can't be read, N003 is also suppressed (can't verify → no false positive). Bare locations with no include and no headers still fire. Eliminated 17 false positives across 4 vhost configs on tia-proxy.
- **N001 false positives — no way to mark intentional shared backends** — Added `# reveal:allow-shared-backend` annotation. Any upstream block containing this comment is excluded from the duplicate-backend map entirely. N001's suggestion text now tells users about the annotation. Allows intentional aliasing (e.g. staging alias for a dev node) without noise.
- **`nginx://` URI scheme in `help://nginx` and `ssl.yaml`** — The scheme is not implemented; `reveal nginx://...` returns "Unsupported URI scheme". Removed unimplemented `nginx://` examples from `HelpAdapter` and one stray reference in `ssl.yaml`. Replaced with working file-path equivalents.

### Added (session charcoal-glow-0301)
- **N007: ssl_stapling without OCSP responder URL** (LOW) — Detects server blocks with `ssl_stapling on;` whose certificate has no Authority Information Access / OCSP extension. When present, nginx silently ignores stapling and logs a warning; TLS handshakes degrade because clients must fetch OCSP directly. Rule reads the `ssl_certificate` file and checks for an OCSP URL (via `cryptography` library if available, DER byte-scan fallback). Gracefully suppresses when the cert is unreadable (cert may live on a remote host). Fires with suggestion to remove `ssl_stapling` or replace the cert.

## [0.54.4] - 2026-02-27

### Fixed (session aqua-shade-0227)
- **V023 false positive — `ResultBuilder.create()` pattern** — V023 was flagging `get_structure()` in `ast/adapter.py` as non-compliant because it checks for `'contract_version':` dict literal syntax; `ResultBuilder.create(contract_version='1.1', ...)` uses kwargs. V023 now skips when `ResultBuilder.create(` appears in the method body.
- **V023 false positive — delegating adapters** — `git/adapter.py` `get_structure()` delegates all paths to module-level helpers (`return files.get_file_history(...)`, `return refs.get_ref_structure()`, etc.) with no direct dict return. V023 now skips when all returns are `module.func(...)` calls with no literal `return {`.
- **Broken anchor links in INDEX.md** — two stale `#adapter-guides-16-files` links (updated heading is now 18 files). Was causing `test_all_docs_have_valid_internal_links` to fail.

### Added (session aqua-shade-0227)
- **Batch checker warning on skipped files** — `file_checker.py` now logs `WARNING: check: skipped <path> — ExceptionType: message` when a file is skipped due to an analyzer exception during `--check` runs. Previously silent; analyzer crashes now surface for debugging.

### Changed (session aqua-shade-0227)
- **Type annotations** — added full type annotations to `xml_analyzer.py` (`_filter_xml_children`), `graphql.py` (7 tree-sitter helper methods), `hcl.py` (3 methods), `protobuf.py` (11 methods; `_get_rpc_types` and `_get_rpc_streaming` now have precise `Tuple` return types).
- **CSV sniffer logging** — `csv_analyzer.py` now logs at DEBUG level when `csv.Sniffer` fails and the extension-based fallback is used.

## [0.54.3] - 2026-02-27

### Fixed (sessions infernal-lightning-0227, ninja-force-0227)
- **B3 — N004 quoted ACME root paths** — `.strip('"\'')` applied to ACME root in N004 messages; cPanel nginx configs quote all `root` directives, causing `'"/home/..."'` double-wrapped display and false-positive path mismatches. Messages now show bare paths; quoted and unquoted forms treated as equal.
- **I001 false positive — `__init__.py` broad catches** — B006 rule incorrectly flagged `except Exception` in `__init__.py` registration functions. `__init__.py` imports are always public API; broad catches there are intentional. B006 now skips `__init__.py` files.
- **V023 false positive — dispatcher delegation** — V023 fired on `return self._delegate_method(...)` patterns where the method is a dispatcher, not a dead branch. V023 now skips `return self._` patterns (delegation by convention).

### Added (sessions infernal-lightning-0227, ninja-force-0227)
- **U6 — `cpanel://USERNAME/ssl --dns-verified`** — DNS-verified mode for cpanel ssl element: domains with no DNS record (NXDOMAIN) are shown with a `[nxdomain]` tag but excluded from critical/expiring summary counts. Eliminates false alarms from former-customer domains whose DNS has moved away. Detection uses `socket.getaddrinfo` (stdlib only, no subprocess).

### Documentation (session ninja-force-0227)
- **CPANEL_ADAPTER_GUIDE.md** — new comprehensive guide for the `cpanel://` adapter: all four elements, `--dns-verified` with annotated example output, JSON scripting patterns, 6-step SSL audit workflow, and filesystem paths reference.
- **NGINX_ANALYZER_GUIDE.md** — new comprehensive guide for nginx file analysis: all 6 rules (N001–N006) with real-world context, all operator flags, domain extraction pipeline, 7-step SSL failure diagnosis workflow.

## [0.54.2] - 2026-02-27

### Fixed (session peaceful-aurora-0227)
- **B1 — `--validate-nginx-acme` ACL always `not_found` on cPanel configs** — `_parse_location_root` and `_parse_server_root` returned `m.group(1)` raw; cPanel nginx configs quote all root directives (`root "/home/user/public_html";`), so `Path('"..."')` never existed → every domain reported `not_found`. Fixed with `.strip('"\'')` in both methods. Feature is now functional on production cPanel gateways.
- **U1 — `nginx:///` four-slash URIs in cpanel next_steps** — `cpanel://` overview and `get_help()` suggested `reveal nginx:///path` which fails in subprocesses (only works in shell where one slash is consumed). Replaced all instances with plain file paths (`reveal /path/to/nginx.conf`), consistent with `reveal help://nginx` guidance.

### Added (session peaceful-aurora-0227)
- **U3 — `--validate-nginx-acme --only-failures`** — `--only-failures` flag now respected by `--validate-nginx-acme`. On 500+ domain configs the full output is 89KB; filter suppresses passing rows and prints `✅ No failures found.` when everything passes.
- **U4 — doc note: cpanel ACL vs nginx ACME audit** — added note to `reveal help://cpanel`: "cpanel ACL check is filesystem-based (authoritative); nginx ACME audit also verifies config routing — use both". Clarifies which to trust and why results can differ.
- **U5 — cpanel graduated 🔴 Experimental → 🟡 Beta** — adapter produced accurate results in production (found 3 denied domains in 2s, correct next steps). B1 was in the nginx analyzer, not cpanel. Updated renderer and `get_help()` stability field.

## [0.54.1] - 2026-02-27

### Fixed (session serene-current-0227)
- **`reveal help://cpanel` — "Element not found"** — `CpanelAdapter` inherited `get_help()` from base (returns `None`); added full `get_help()` implementation with examples, elements, and operator workflow.
- **`reveal help://nginx` — "Element not found"** — nginx is a file-based analyzer (not a URI adapter); added `_get_file_analyzer_help()` to `HelpAdapter` returning focused usage help for known file analyzers.
- **V016 not firing via `reveal reveal:// --check`** — added `_check_reveal_adapters()` so V016 scans adapter files when called with `file_path.startswith('reveal://')`.

## [0.54.0] - 2026-02-27

### Added (session magnetic-regiment-0227)
- **nginx: S4 — `--cpanel-certs`** — `reveal nginx:///etc/nginx/conf.d/users/USERNAME.conf --cpanel-certs` compares cPanel on-disk certs (`/var/cpanel/ssl/apache_tls/DOMAIN/combined`) against live certs per SSL domain. Serial number comparison detects "AutoSSL renewed but nginx hasn't reloaded" (shows `⚠️ STALE (reload nginx)`). Table: domain | disk cert expiry | live cert expiry | match status. Exit 2 on stale or expired certs.
- **nginx: S3 — `--diagnose`** — `reveal nginx:///path/user.conf --diagnose` scans the nginx error log for ACME/SSL failure patterns (Permission Denied on `/.well-known/`, ENOENT, SSL cert load errors) grouped by SSL domain with count and last-seen timestamp. Auto-detects error_log path from config directive or cPanel defaults; `--log-path PATH` overrides. Exit 2 on permission_denied or ssl_error hits. Retroactively diagnoses incidents already in the log.
- **cpanel:// adapter** — First-class cPanel user environment adapter. `reveal cpanel://USERNAME` shows domain count and SSL summary. `reveal cpanel://USERNAME/domains` lists all addon/subdomain domains with docroots and type. `reveal cpanel://USERNAME/ssl` shows S2 disk cert health for every domain (`/var/cpanel/ssl/apache_tls/DOMAIN/combined`). `reveal cpanel://USERNAME/acl-check` runs N1 nobody ACL check on every domain docroot. All filesystem-based; no WHM API or credentials needed. Composes S2/S3/S4/N1 into a single `cpanel://` namespace for cPanel operator workflows.

### Added (session meteoric-armada-0227)
- **nginx: N3 — `--domain` filter** — `reveal nginx:///path/user.conf --domain DOMAIN` filters output to only the server block(s) matching DOMAIN, including all server_name aliases. Essential for navigating 1,500-line cPanel user configs with one block per domain. Passes as `get_structure(domain=...)` kwarg; no extra request.
- **nginx: N2 — `--check-conflicts`** — detects location block routing surprises: `prefix_overlap` (one non-regex location is a strict prefix of another) and `regex_shadows_prefix` (a regex location pattern can match a prefix location's path). Groups by server block, includes line numbers and human-readable explanations. Exit 2 on regex conflicts; info-only for prefix overlaps.
- **ssl: S2 — cert file inspection** — `reveal ssl://file:///var/cpanel/ssl/apache_tls/DOMAIN/combined` loads and inspects an on-disk PEM or DER certificate without a live connection. PEM combined files (leaf + chain) are split; chain count surfaced. Same health/expiry/SAN display as live cert. Next steps suggest `reveal ssl://DOMAIN --check` for disk-vs-live comparison.
- **nginx: `--validate-nginx-acme`** — composed audit command: per-domain table of ACME root path + nobody ACL status + live SSL certificate status in one invocation. Chains `extract_acme_roots()` (N4) with `check_ssl_health()` per domain. Exit 2 on any ACL failure or SSL expiry. One command that catches and explains this class of ACME renewal failure.

### Added (session tropical-sleet-0227)
- **ssl: S1 — batch failure detail** — `--batch --check` now shows failure reason inline: expired certs show `EXPIRED N days ago (Mon DD, YYYY)`, connection errors classified as `DNS FAILURE (NXDOMAIN)`, `CONNECTION REFUSED`, `TIMEOUT`, `NETWORK UNREACHABLE`, `CERT VERIFY FAILED`. All rows column-aligned to max hostname width. Eliminates follow-up loop per domain.
- **ssl: S5 — expiry dates in batch output** — warnings show `expires in N days  (Mon DD, YYYY)`, healthy domains show `N days  (Mon DD, YYYY)`. Date derived from `not_after` field, no extra request needed.
- **nginx: N1 — `--check-acl`** — checks that the `nobody` user has read+execute access to every `root` directive in the config. Checks standard Unix `other` permission bits on each path component; falls back to `getfacl` for ACL entries. Deduplicates paths; exits 2 on any failure.
- **nginx: N4 — `--extract acme-roots`** — finds `/.well-known/acme-challenge` location blocks, resolves the root path (location-level or server-level fallback), runs nobody ACL check on each. Outputs aligned table: `domain → acme root path → ACL status`. The "SSL audit for cPanel nginx" command — identifies this class of ACME renewal failure in one command.

### Fixed (session tropical-sleet-0227)
- **release script: CHANGELOG extractor** — awk range pattern had two bugs: unescaped dots in version number matched any character, causing the range end to collide with the start line (empty output). New approach: `found=1; next` skips header, prints body, exits on next `## [`.

## [0.53.0] - 2026-02-27

### Added (session revodoku-0227)
- **`--check` grouped output** — when a rule fires ≥ 10 times in a single file, results collapse to one summary line + "+N more occurrences hidden" note. Keeps 2,685 N003s from burying 6 actionable N004s in cPanel-managed configs. Applies to both single-file and recursive check.
- **`--no-group` flag** — disables result collapsing; expands every occurrence individually (for scripts that parse full output).
- **Auto-generated file skip** — files containing `# reveal: generated`, `# Generated by ...`, `# @generated`, or `# This file is automatically generated` in the first 15 lines are silently skipped in recursive `--check` sweeps. Single-file check still runs but prints a notice. Use `# reveal: generated` in cPanel-managed configs to remove them from directory-wide reports.
- **nginx: N006 rule** (HIGH severity) — flags dangerous `send_timeout`/`proxy_read_timeout`/`proxy_send_timeout` < 60s when `client_max_body_size` > 10m. This combination causes silent upload failures (for example a 30s timeout with a 200m body size). Includes estimated max transfer size at current timeout and minimum recommended value.

## [0.52.0] - 2026-02-27

### Added (session clever-zenith-0227)
- **nginx: main context directives** — `_parse_main_directives()` extracts depth-0 directives (`user`, `worker_processes`, `worker_rlimit_nofile`, `error_log`, `pid`, `include`) from `nginx.conf`, and `ssl_protocols`, `ssl_ciphers`, `client_max_body_size`, `server_names_hash_*` from vhost include files. Surfaced as `main_directives` key.
- **nginx: multi-line directive support** — `_parse_block_directives()` now accumulates continuation lines until the terminating `;`. Fixes `log_format` spanning 9 lines in prod — previously silently dropped.
- **nginx: upstream backend detail** — `_parse_upstream_servers()` reads each upstream block body, extracting `server` entries (address + params like `max_fails`, `fail_timeout`) and settings (`keepalive`, `keepalive_timeout`, `keepalive_requests`). Upstream items now carry a `signature` with backend hostname for display.
- **nginx: map{} block detection** — detects `map $src $target { }` blocks. Surfaced as `maps` list with `source_var`/`target_var`. Captures the 5 `$host`-routing maps in `ea-nginx.conf` (cPanel/WHM pattern).
- **display: Main directives label** — `_render_single_category()` extended to handle `main_directives` dict; long values (ssl_ciphers etc.) truncated at 80 chars for display.

### Added (session valley-flood-0227)
- **nginx: http{} and events{} directives** — `get_structure()` now surfaces all direct-child key-value directives from the `http {}` and `events {}` blocks as `directives` and `events_directives` dict keys. Previously, a main `nginx.conf` containing only global timeout/buffer/proxy settings (no `server {}` blocks) returned only a file header — all directives were invisible.
- **nginx: N005 rule** — new check flags timeout and buffer directives outside safe operational ranges (e.g. `send_timeout < 10s`, `proxy_read_timeout > 300s`, `client_body_buffer_size > 64m`). Covers: `send_timeout`, `proxy_read_timeout`, `proxy_send_timeout`, `proxy_connect_timeout`, `keepalive_timeout`, `client_body_timeout`, `client_header_timeout`, `client_body_buffer_size`, `proxy_buffer_size`, `client_max_body_size`.
- **display: dict-type category rendering** — `_render_single_category()` handles `directives` and `events_directives` as key-value tables rather than silently dropping them.

## [0.51.1] - 2026-02-20

### Fixed
- **Cross-platform CI** — all 6 matrix jobs (Python 3.10/3.12 × Ubuntu/macOS/Windows) now pass
- **Claude adapter conversation search** — split `_find_conversation` into two sequential passes so TIA-style directory names (Strategy 1) are always checked before UUID filename matches (Strategy 2), preventing filesystem-order-dependent failures
- **DNS adapter** — added missing `dnspython>=2.0.0` dev dependency; tests patched `HAS_DNSPYTHON=True` but the module was never imported
- **V009 symlink resolution** — replaced `Path.resolve()` (which follows symlinks, causing `/var` → `/private/var` on macOS) with `os.path.normpath()` plus an explicit null-byte guard
- **V003 / stats adapter** — used `.as_posix()` for relative paths to ensure forward-slash separators on Windows
- **Diff adapter** — parse Windows drive-letter paths (e.g. `C:\...`) via `parse_diff_uris()` wrapped in try/except instead of short-circuiting on the `:` character
- **Scaffold `rule.py`** — added `encoding='utf-8'` to all `write_text()` / `read_text()` calls to avoid `charmap` errors on Windows
- **V002/V007/V011/V015/validation chmod tests** — skipped on Windows (`pytest.mark.skipif`) since `chmod(0o000)` is a no-op on that platform

## [0.51.0] - 2026-02-20

### Performance
- **I002 shared graph across parallel workers** — `ProcessPoolExecutor` previously triggered up to 4 independent import-graph builds (one per worker). The main process now pre-builds the graph once, pickles it, and seeds each worker's `_graph_cache` via the pool `initializer`. Workers get a cache hit on the first file they check; CPU cost drops from 4× to 1× with no change in wall-clock time. Graceful degradation: if the pre-build fails, workers fall back to building their own graph as before.
- **I002 import-graph cache fix** — `_build_import_graph` was keyed on each file's parent directory, so a project with N subdirectories triggered N full tree-sitter scans instead of 1. Cache is now keyed on the project root (resolved via `.git` → `pyproject.toml` → `__init__.py` boundary). Serial I002 cost on a 73-subdir project: 13 min → 33s. Also fixes a correctness gap: the old per-subdir scan missed cycles that cross package boundaries.
- **`--check` parallelism** — `reveal --check dir/` now uses `ProcessPoolExecutor` (4 workers) to check files in parallel. Wall-clock time on a 3,500-file project: 48s → 21.5s (2.2×). Worker count capped at 4 after empirical benchmark sweep showed 74% of max speedup at 4 workers vs marginal gains beyond that (commits 1298515, 891f9bd)
- **O(n²) rule scan eliminated** — `RuleRegistry.check_file` was iterating all rules for every file even after an early-exit condition; fixed to short-circuit correctly. Large projects went from many minutes → ~30s before parallelism (commit faa09d4)
- **Per-file micro-optimizations** — 8 targeted fixes: cache `Path.resolve()`, pre-compile glob patterns once, reuse `RuleRegistry` instance across files, avoid re-parsing markdown for link rules. Net: 8.3s → ~5.6s user time on reveal's own codebase (commits 25c42f9, 5d52a0a)

### Security
- **Zip bomb protection** — `.docx`/`.xlsx`/`.pptx` files are now checked before extraction: decompressed size capped at 50 MB and compression ratio capped at 1000×. Crafted archives that would cause OOM are rejected with a clear error (commit 8569c47)
- **File size guard** — `_read_file()` now rejects files larger than 100 MB before reading, preventing OOM from `/dev/zero` or similar (commit 8569c47)
- **MySQL URL parsing** — replaced custom `@`-split parser with `urlparse`+`unquote`; passwords containing `@` or `:` were previously silently misparsed and caused connection failures (commit 8569c47)
- **Frontmatter eval hardening** — `safe_builtins` can no longer be shadowed by frontmatter field values (e.g., `len: evil`); expression length capped at 200 chars (commit 8569c47)
- **SSL timeout propagation** — user-configured timeout now threads through `_run_advanced_checks()` instead of being hardcoded to 10s (commit 8569c47)

### Added
- **claude:// content views** - `/user`, `/assistant`, `/thinking`, `/message/<n>` routes now render actual content instead of falling through to the fallback `[list with N items]` renderer (commit 78505b2)
  - `/user` — first message as full prompt text (1200 char limit), subsequent turns as `[N tool result(s)]`
  - `/assistant` — text blocks only with `[thinking]`/`[tools: Bash]` metadata per message; truncates at 600 chars with `/message/<n>` pointer
  - `/thinking` — all thinking blocks with content preview (800 chars), char count, token estimate
  - `/message/<n>` — single message by index, full text with block-level fallback for non-text content
- **claude:// ?search=** - `reveal "claude://session/name?search=term"` searches all content: text blocks, thinking blocks, tool inputs; returns matches with role/block_type/timestamp/excerpt context windows (commit 78505b2)
- **String content normalization** - fixed char-iteration bug where initial user prompt stored as bare `str` would produce one output block per character in `/user`, `/assistant`, and `?search=` routes; content is now normalized to `[{type:text, text:...}]` before iteration (commit 78505b2)
- **claude:// adapter guides** - Quick Start, Elements Reference, and Query Params sections updated in `CLAUDE_ADAPTER_GUIDE.md`; inline `_get_help_examples` and `_get_help_workflows` updated with new examples (commit f9ae167)

### Tests
- Added 3 regression tests for I002 cache-key fix: project-root resolution via `.git`, shared cache across sibling subdirectories, and no false-positive for unresolved cross-package imports (`TestI002ProjectRootCache` in `tests/test_rules.py`)
- Added 67 unit tests for `analysis/messages.py` covering `_extract_text`, `_content_to_blocks`, `_find_excerpt`, `search_messages`, `filter_by_role` str-content fix, `get_thinking_blocks`, `get_message` (new file: `tests/adapters/test_claude_analysis.py`)
- Added 27 renderer tests for 5 new renderers: `_render_claude_thinking`, `_render_claude_user_messages`, `_render_claude_assistant_messages`, `_render_claude_message`, `_render_claude_search_results`

### Fixed
- **ast:// OR logic** - `name=*run*|*process*` now returns the union of matches for all fields (was only `type=` field) (commit 0f861b2)
- **ast:// import noise** - `name=*X*` glob no longer returns import declarations; use explicit `type=import` to find imports (commit 0f861b2)
- **--check recursive** - `reveal dir/ --check` now runs recursively like ruff/mypy instead of exiting with an error (commit 0f861b2)
- **M102 false positive** - `_find_package_root` two-pass walk now climbs to `pyproject.toml` before falling back to `__init__.py` boundary, fixing wrong module name resolution in nested packages (commit 0f861b2)
- **I004 false positive** - Shadowing rule no longer fires for files nested ≥2 levels deep in subpackages (commit 0f861b2)
- **--check paths** - File paths in `--check` output are now relative to CWD, not to the scan target (commit 0f861b2)
- **claude:// UUID sessions** - Sessions with UUID IDs are now found via JSONL filename lookup, not just project dir name matching (commit 0f861b2)
- **claude:// session list** — `reveal claude://` now renders sessions as a table (id, date, title) instead of a collapsed dict (commit 77407b3)
- **--agent-help-full** — flag was broken after AGENT_HELP consolidation; restored correct file lookup (commit 1000fca)
- **D001 false positives** — duplicate function detection now scopes to the containing class; `setUp`/`tearDown` in different test classes no longer flagged as duplicates (commit 086d98b)
- **`--check` build artifact noise** — `build/` and `dist/` directories are now excluded from recursive checks alongside `.git`, `__pycache__`, `node_modules` (commit 086d98b)

### Changed
- **B003 threshold** - Raised from 8→15 lines; 8 was flagging legitimate computed properties in real-world code (commit 0f861b2)
- **T004 severity** - Downgraded HIGH→MEDIUM; missing `Optional[]` annotations are a style/compat issue, not a runtime bug (commit 0f861b2)

### Added
- **--explain thresholds** - `reveal --explain B003` now shows threshold values, `.reveal.yaml` config guidance, and a compliant code example (commit 0f861b2)
- **--select T category** - T (Types) rules now listed in applicable categories for Python files and in `--select` help text (commit 0f861b2)

- **Element extraction** - `[0.50.0]` and `v1.2.3` in element position no longer trigger confusing "Looking for '0]' within '[0.50'" hierarchical error. Regex now requires both sides of `.` to start with `[A-Za-z_]` (commit d3c2307)
- **diff:// errors** - Error messages now include expected format and examples when separator colon is missing (commit 2d9b7b8)
- **--stdin patch detection** - Piping `git diff` (not `--name-only`) to `reveal --stdin` now emits a single clear error with the correct command, instead of N "not found, skipping" warnings (commit 2d9b7b8)
- **markdown:// single-file** - Passing a file path to `markdown://` now shows a helpful error directing to `reveal <path>` instead of a garbled "Directory not found" message (commit 2d9b7b8)
- **Bare integer line reference** - `reveal file.py 200` now jumps to line 200, matching editor/grep convention; the `:` prefix is no longer required (commit 309ecab)
- **--check dir/ false negative** - `reveal --check dir/` previously exited 0 and showed the tree, masking a no-op. Now exits 1 with guidance to use `--recursive` or `find | --stdin --check` (commit 309ecab)
- **imports:// single-file cycles** - `imports://single-file.py` now shows "N/A (single-file scan)" for Cycles Found instead of a misleading "✅ No" (commit 309ecab)
- **ast:// unknown shorthand filter** - `?functions`, `?classes`, etc. now print a hint suggesting the correct syntax (`?type=function`) instead of silently returning 0 results (commit 309ecab)
- **git:// directory path** - `reveal git://dir/` now includes guidance ("For repo overview use: reveal git://") in the error message (commit 309ecab)

### Removed
- Deleted 6 stale `.old` adapter files (`ast.py.old`, `diff.py.old`, `json_adapter.py.old`, `markdown.py.old`, `reveal.py.old`, `stats.py.old`) — pre-refactor monoliths, ~5400 lines of dead weight (commit 309ecab)

### Tests
- Added 4 regression tests for element syntax parsing covering `[0.50.0]`, `v1.2.3`, `1.2.3.4` (not hierarchical) and `FileAnalyzer._read_file` (still hierarchical) (commit a72dc25)
- Added 3 regression tests for bare integer line reference parsing (`200`, `1`, `9999`) (commit 309ecab)

## [0.50.0] - 2026-02-16

### Added
- **MySQL Adapter** - Added `mysql:///tables` endpoint for table I/O statistics and hotspot detection
  - Reveals table-level read/write counts, timing, and read:write ratios
  - Automatic alerts: extreme_read_ratio (>10K:1), high_read_volume (>1B reads), long_running (>1 hour)
  - Progressive disclosure pattern: `/tables` overview → `/tables/{name}` detail (future)
  - Token-efficient (~300-500 tokens vs 2000+ for raw SQL)
  - Real production impact: Detected 28.5 hour table hotspot with 490K:1 read ratio
  - Follows existing patterns: snapshot context, performance_schema reset detection
  - Comprehensive test coverage: 5 new tests covering routing, alerts, and data processing

### Fixed
- **Windows CI** - Resolved 19 of 22 Windows test failures (86% success rate)
  - PermissionError (14 tests): Improved file cleanup with GC, retries, readonly handling
  - UnicodeDecodeError (4 tests): Added explicit UTF-8 encoding to all file operations
  - Platform-specific tests: Skip chmod tests on Windows where behavior differs
- **Encoding** - Added `encoding='utf-8'` to 10+ files across codebase for cross-platform compatibility

## [0.49.3] - 2026-02-15

### Added
- **Documentation** - Added 12 comprehensive adapter guides with real-world examples
  - `AST_ADAPTER_GUIDE.md` - Abstract Syntax Tree introspection and structure analysis
  - `CLAUDE_ADAPTER_GUIDE.md` - AI session analysis (messages, tools, workflows, files touched)
  - `DIFF_ADAPTER_GUIDE.md` - Git diff analysis and structural change comparison
  - `DOMAIN_ADAPTER_GUIDE.md` - Domain infrastructure validation (SSL, DNS, WHOIS)
  - `ENV_ADAPTER_GUIDE.md` - Environment variable analysis and tracking
  - `GIT_ADAPTER_GUIDE.md` - Git repository introspection and history analysis
  - `IMPORTS_ADAPTER_GUIDE.md` - Import dependency analysis and visualization
  - `JSON_ADAPTER_GUIDE.md` - JSON data structure exploration with querying
  - `MYSQL_ADAPTER_GUIDE.md` - MySQL schema and query analysis
  - `SQLITE_ADAPTER_GUIDE.md` - SQLite schema and data exploration
  - `SSL_ADAPTER_GUIDE.md` - SSL/TLS certificate validation and server configuration
  - `STATS_ADAPTER_GUIDE.md` - Codebase statistics and project metrics
- **Validation** - Added M105 rule for detecting orphaned CLI handlers (CLI_INTEGRATION_GUIDE.md)
- **Help System** - Implemented hybrid auto-discovery for guide files (improved help output)

### Fixed
- **Documentation Accuracy** - Fixed 33 broken internal links across adapter guides
  - Corrected markdown anchor formatting for GitHub compatibility
  - Replaced references to moved/reorganized files
  - Updated cross-references in ADAPTER_CONSISTENCY.md
- **Type Safety** - Fixed 15 mypy type errors (improved static analysis)
- **Test Suite** - Fixed failing documentation validation test (ADAPTER_CONSISTENCY.md links)

### Changed
- **Documentation Organization** - Improved structure and navigation
  - Moved internal-docs outside public git repo (cleaner separation)
  - Reorganized planning and design documents by function
  - Enhanced frontmatter documentation (clarified JSON format support)
- **Code Quality** - Internal improvements for maintainability
  - Reduced complexity in Claude adapter analysis tools
  - Converted wildcard imports to explicit imports
  - Documented production TODOs for tracking

### Internal
- **Test Coverage** - Continued expansion of test suite (Phase 10 completion)
  - `reveal/utils/query.py`: 77% → 95% (+37 tests) - Query parsing, filtering, budgets
  - `reveal/adapters/stats/adapter.py`: 95% → 100% (+3 tests) - Perfect coverage
  - `reveal/rules/validation/V002.py`: 80% → 100% (+10 tests) - Analyzer registration
  - Sessions: ascending-observatory-0215, expanding-station-0215, valley-whirlwind-0215, rofuvoke-0215, and 6 more (10 phases total)

## [0.49.2] - 2026-02-14

### Added
- **Test coverage** - Added comprehensive tests for utility modules (45% → 46%+ overall)
  - **Phase 1** (session yoxumema-0214):
    - `reveal/result.py`: 0% → 100% (51 tests, 67 lines) - Success/Failure monads, chaining, error handling
    - `reveal/utils/uri.py`: 0% → 97.7% (76 tests, 86 lines) - URI parsing (all schemes), auth, IPv4/IPv6
    - `reveal/utils/validation.py`: 28.2% → 100% (65 tests, 56 lines) - Path, type, range, port validators
    - `reveal/errors.py`: 55.6% → 100% (57 tests, 36 lines) - Custom exceptions, suggestions, context
    - Subtotal: 249 tests, 245 lines, 3440 tests passing (was 3191)

  - **Phase 2** (session viral-zenith-0214):
    - `reveal/utils/results.py`: 0% → 100% (41 tests, 59 lines) - Output Contract v1.x result builders
    - `reveal/utils/formatting.py`: 14% → 100% (10 tests, 7 lines) - Human-readable file sizes
    - `reveal/utils/clipboard.py`: 21% → 100% (13 tests, 14 lines) - Cross-platform clipboard (xclip/xsel/pbcopy/clip)
    - `reveal/utils/json_utils.py`: 45% → 100% (15 tests, 11 lines) - DateTime JSON serialization
    - `reveal/utils/path_utils.py`: 17% → 100% (32 tests, 36 lines) - Directory traversal, project root detection
    - `reveal/utils/safe_operations.py`: 25% → 100% (43 tests, 52 lines) - Graceful failure decorators/context managers
    - `reveal/utils/updates.py`: 9% → 100% (14 tests, 35 lines) - PyPI update checking with caching
    - Subtotal: 168 tests, 214 lines, 7 modules at 100%

  - **Phase 3** (session cunning-wizard-0214):
    - `reveal/cli/handlers.py`: 11% → 73% (20 tests, 254 lines) - CLI handlers for special modes
      - Simple handlers: list_supported, adapters, explain_file, capabilities, show_ast, language_info
      - Agent help: agent_help, agent_help_full (success and missing file cases)
      - Schema: handle_schema, _get_schema_v1 (default, explicit, unknown versions)
      - Batch helpers: aggregate_stats, group_by_scheme, filter_display, status_indicator, exit_code
      - Stdin processing: process_stdin_file (not found, directory, success)
    - `reveal/adapters/diff/renderer.py`: 67% → 100% (1 test, 7 lines) - Diff adapter error rendering
      - ValueError error handling with usage examples
    - Subtotal: 21 tests, 261 lines, 2 modules improved

  - **Phase 4** (session obsidian-jammer-0214):
    - `reveal/adapters/help_data/__init__.py`: 68% → 100% (8 tests, 12 lines) - Help data loader
      - Error paths: missing file, empty file, YAML parse errors, general exceptions
      - Cache functionality and clear_cache() method
      - Convenience function load_help_data()
    - `reveal/adapters/stats/analysis.py`: 67% → 98% (9 tests, 14 lines) - Stats analysis helpers
      - find_analyzable_files() with code_only filter (excludes data/config files, large JSON)
      - analyze_file() error handling (no analyzer, exceptions)
      - get_file_display_path() variants (single file, relative, absolute)
    - `reveal/structure_options.py`: 82% → 100% (10 tests, 7 lines) - StructureOptions dataclass
      - Initialization with defaults and custom values
      - from_kwargs() with known/unknown fields (extra dict)
      - to_dict() conversion, filtering, and roundtrip
    - Subtotal: 27 tests, 33 lines, 3 modules improved (2 to 100%, 1 to 98%)

  - **Phase 5** (session howling-ice-0214):
    - `reveal/rules/infrastructure/N004.py`: 88% → 100% (5 tests, 7 lines) - ACME path consistency
      - SSL server without ACME location tracking
      - _get_server_name edge cases (no directive, empty value)
      - _find_listen_line with/without listen directive
    - `reveal/rules/validation/V004.py`: 85% → 100% (5 tests, 6 lines) - Test coverage gaps
      - find_reveal_root returning None, non-dev checkout detection
      - Missing tests/ and analyzers/ directory handling
      - Analyzer without test file detection
    - `reveal/rules/links/L005.py`: 86% → 100% (3 tests, 9 lines) - Cross-reference density
      - Suggestions included when related docs exist
      - Current file excluded from suggestions, duplicate removal
    - `reveal/rules/validation/V001.py`: 88% → 100% (7 tests, 9 lines) - Help documentation completeness
      - find_reveal_root None, analyzer missing expected help
      - Referenced help file doesn't exist, no analyzers/help.py
      - STATIC_HELP dict not found, exception handling
    - `reveal/rules/validation/V008.py`: 89% → 100% (5 tests, 9 lines) - Analyzer signatures
      - find_reveal_root None, parse error handling
      - Missing **kwargs and base params detection
    - Subtotal: 25 tests, 40 lines, 5 modules at 100%

  - **Phase 6** (sessions defixo-0215, crackling-thunder-0215):
    - `reveal/display/element.py`: 48% → 100% (43 tests, 133 lines) - Element extraction display
      - Syntax parsing: ordinal (@N, type:N), line (:N, :N-M), hierarchical (Class.method)
      - Extraction routing: ordinal, line range, single line, hierarchical, name-based
      - Grep fallback when TreeSitter unavailable
      - Error handling: typed ordinal, line, hierarchical, name-based extraction failures
      - Hierarchical extraction: parent/child not found, multi-level rejection, successful extraction
      - Line-based extraction: non-TreeSitter analyzers, no match, invalid ranges, exception handling
      - Markdown section extraction: no headings, target before first heading, section middle, end calculation
      - Ordinal edge cases: structure exception, category no match, invalid items, non-TreeSitter source
      - Output formats: JSON, grep, human (with line numbers)
    - `reveal/display/formatting.py`: 35% → 71% (81 tests, 220 lines) - Formatting output & utilities
      - **Utility functions** (23 tests, 45 lines): set_nested, _find_list_field, _extract_nested_value, _filter_single_item_fields, _preserve_metadata, filter_fields
      - **Frontmatter formatting** (6 tests): None/empty, scalar/list/dict values display
      - **Link formatting** (5 tests): Normal/broken/domain links, grep format, grouping by type
      - **Code block formatting** (8 tests): Fenced blocks, inline code, grep format, grouping by language
      - **Related document formatting** (12 tests): Exists/error states, nested docs (recursive), stats counting, flat paths, various output modes
      - **CSV schema formatting** (3 tests): Basic info, sample values, truncation
      - **XML children formatting** (7 tests): Tags, attributes, text/children, nesting (recursive), truncation
      - **Kwargs builders** (17 tests): Navigation, markdown links/code, HTML extraction args
    - `reveal/cli/scaffold/adapter.py`: 14% → 100% (11 tests, 42 lines) - Adapter scaffolding commands
      - Basic scaffolding (adapter, test, doc files), name/class/scheme normalization
      - Existing files handling (error without force, overwrite with force)
      - Directory creation, reveal root finding (found/not found)
    - `reveal/cli/scaffold/analyzer.py`: 12% → 98% (11 tests, 48 lines) - Analyzer scaffolding commands
      - Basic scaffolding (analyzer, test, doc files), extension/name/class normalization
      - Helper functions (_to_class_name, _to_module_name)
      - Existing files handling, reveal root finding via __init__.py
    - `reveal/cli/scaffold/rule.py`: 9% → 98% (11 tests, 52 lines) - Rule scaffolding commands
      - Basic scaffolding (rule, test, doc files), code/category normalization
      - Prefix/severity mapping (B=HIGH, E=LOW, F/C/D/M/V=MEDIUM, S=HIGH, N=LOW, unknown=MEDIUM)
      - __init__.py creation/preservation, RulePrefix enum for known prefixes
    - `reveal/adapters/domain/dns.py`: 14% → 97% (22 tests, 74 lines) - DNS resolution and validation
      - get_dns_records (all record types: A, AAAA, MX, TXT, NS, CNAME, SOA), exception handling
      - get_dns_summary (nameservers, a_records, has_mx, error handling)
      - check_dns_resolution (IP resolution via socket, pass/failure status)
      - check_nameserver_response (authoritative NS queries, status/severity)
      - check_dns_propagation (consistency across NSs, partial/complete/failed)
      - Comprehensive mocking (dnspython, socket.getaddrinfo)
    - `reveal/adapters/claude/renderer.py`: 27% → 100% (33 tests, 222 lines) - Claude output rendering
      - Session overview (messages, tools, duration), tool calls (Bash, Read, Edit, Write, Grep, Glob, generic)
      - Tool summary (counts, success rates), errors (context, truncation, "N more")
      - Files touched (Read/Write/Edit operations, truncation), workflow (steps, detail)
      - Context changes (cwd, branch), filtered results (query, filters, error indicators)
      - Rendering dispatch (_render_text routes to _render_{type}), fallback (unknown types)
      - Element rendering (content field, key-value, JSON format), error rendering (stderr)
    - Subtotal: 212 tests, 795 lines, 7 modules improved (3 to 100%, 2 to 98%, 1 to 97%, 1 to 71%)

  - **Phase 6 Total**: 702 tests added, 1588 lines covered, 28 modules with major coverage improvements

  - **Phase 7** (session rofuvoke-0215):
    - `reveal/rules/validation/adapter_utils.py`: 38% → 100% (35 tests, 52 lines) - Adapter utility functions
      - find_adapter_file (4 patterns: scheme.py, scheme_adapter.py, scheme/adapter.py, scheme/__init__.py)
      - get_adapter_schemes, get_adapter_class, get_renderer_class, get_adapter_and_renderer
      - Line finding utilities: find_class_definition_line, find_method_definition_line, find_init_definition_line
      - Pattern precedence testing, exception handling, edge cases
    - `reveal/rules/validation/utils.py`: 57% → 100% (15 tests, 28 lines) - Reveal root finding utilities
      - find_reveal_root: REVEAL_DEV_ROOT env var, git checkout discovery, installed package fallback
      - dev_only flag behavior (excludes installed, allows dev checkout)
      - is_dev_checkout: pyproject.toml detection in parent directory
      - Search depth limit (10 levels), nested directory handling
    - `reveal/rules/validation/V009.py`: 65% → 99% (22 tests, 84 lines) - Documentation cross-reference validation
      - Link extraction (markdown, filters for external/anchor/mailto)
      - External link detection (http/https), anchor fragment removal
      - Link validation (broken/valid detection with line numbers)
      - URI to path conversion (reveal:// → file path, project root vs reveal root precedence)
      - Link resolution (absolute, relative, parent relative, outside project rejection)
      - Exception handling for invalid paths
    - `reveal/rules/validation/V020.py`: 65% → 96% (20 tests, 89 lines) - Adapter element/structure contract validation
      - Contract validation (missing get_element/get_structure detection)
      - Adapter instantiation testing (no args, TypeError handling)
      - get_element error handling (crashes vs returns None)
      - Helper methods: find_class_line, find_method_line, find_adapter_file
      - Edge cases: no reveal root, missing adapter/renderer class, missing adapter file
    - Subtotal: 92 tests, 253 lines, 4 modules improved (2 to 100%, 1 to 99%, 1 to 96%)

  - **Phase 8** (session valley-whirlwind-0215):
    - `reveal/rules/validation/V005.py`: 69% → 97% (18 tests, bug fix, 114 lines) - Static help file synchronization
      - No reveal root detection (returns empty)
      - STATIC_HELP parsing: detection when not parseable, help.py missing, pattern not found, exception handling
      - Missing help files: detection when referenced files don't exist, no detection when files exist
      - _find_line_in_static_help: help.py missing, topic found/not found, exception handling
      - Unregistered guides: docs_dir missing, unregistered guide detected, registered guide not detected, test files skipped
      - _find_reveal_root: find from rule location, alternative parent search, not found returns None
      - Bug fixed: Line 154 incomplete condition `or '/.':` → `or '/.' in relative_path:` (unregistered guide detection non-functional)
    - `reveal/rules/validation/V018.py`: 70% → 96% (13 tests, 86 lines) - Adapter renderer registration completeness
      - No reveal root detection (returns empty)
      - Import failure handling (exceptions during adapter/renderer imports)
      - Missing renderer: detects adapters without renderers, no crash when adapter file not found
      - Orphaned renderer: detects renderers without adapters (LOW severity)
      - _find_adapter_file: adapters_dir missing, 4 patterns (scheme.py, scheme_adapter.py, scheme/adapter.py, scheme/__init__.py), not found, pattern precedence
      - get_description: returns meaningful description
    - `reveal/rules/validation/V021.py`: 71% → 100% (15 tests, 112 lines) - Detect inappropriate regex when tree-sitter available
      - No reveal root detection (returns empty)
      - No analyzers directory (returns empty)
      - File reading error handling (exceptions during read)
      - _imports_re_module: detects `import re`, `from re import`, no import, syntax error fallback
      - _uses_treesitter_analyzer: detects TreeSitterAnalyzer usage vs non-usage
      - Regex detection: regex-based analyzer when tree-sitter available, ignores TreeSitterAnalyzer with supplemental regex, ignores languages without tree-sitter, ignores whitelisted files
      - _create_violation: effort estimation (small/medium/large based on regex count)
    - `reveal/rules/validation/V003.py`: 73% → 96% (22 tests, 106 lines) - Feature matrix coverage
      - AnalyzerContext.relative_path property calculation
      - No reveal root detection (returns empty)
      - No analyzers directory (returns empty dict)
      - Missing get_structure: detects analyzers without get_structure(), no detection when present
      - Missing outline: detects structured analyzers without outline, no detection when outline keywords present, non-structured not checked
      - _check_hierarchy_support: detects hierarchy/outline/tree/nested/parent/children keywords, false when no keywords
      - _find_class_line: finds class definition, returns 1 when not found
      - _find_reveal_root: find from location, alternative search, not found returns None
      - Detection creation: _create_missing_structure_detection, _create_missing_outline_detection
    - Subtotal: 68 tests, 418 lines, 4 modules improved (1 to 100%, 3 to 96-97%)

  - **Phase 9** (session expanding-station-0215):
    - `reveal/rules/validation/V006.py`: 74% → 98% (14 tests, 62 lines) - Output format support validation
      - No reveal root detection (returns empty)
      - No analyzers directory (returns empty)
      - Missing get_structure: detects analyzers with @register but no get_structure(), no detection when present/inherited
      - Missing return type hint: detects local get_structure without Dict return type, no detection with proper types
      - File handling: skips underscore files, skips base.py, handles read exceptions gracefully
      - _find_reveal_root: finds from rule location, returns None when not found
    - `reveal/rules/validation/V007.py`: 76% → 98% (21 tests, 103 lines) - Version consistency validation
      - No reveal root detection (returns empty)
      - Not dev checkout (returns empty for installed packages)
      - Pyproject handling: missing file creates detection, invalid version creates detection, exception handling
      - Changelog validation: missing file = no detection, missing dated entry creates detection, exception handling
      - README validation: missing file = no detection, version badge mismatch creates detection, PyPI badge extraction
      - Agent help validation: version mismatch creates detection, exception handling
      - Version extraction helpers: pyproject.toml (double/single quotes), changelog detection, markdown extraction, README badges
    - `reveal/rules/validation/V019.py`: 76% → 97% (18 tests, 71 lines) - Adapter initialization pattern compliance
      - No reveal root detection (returns empty)
      - Import exception handling (graceful failure)
      - Adapter not found: skips when adapter class None, skips when adapter file None
      - No-arg init violations: ValueError instead of TypeError creates detection, crashes create detection, TypeError = expected, success = no detection
      - Resource init violations: ImportError = no detection (optional deps), ValueError with format keywords = acceptable, unexpected ValueError creates MEDIUM severity detection, AttributeError creates detection
      - Initialization contract validation: ensures TypeError (not ValueError) for signature mismatches
    - `reveal/rules/validation/V011.py`: 78% → 99% (17 tests, 87 lines) - Release readiness validation
      - No reveal root detection (returns empty)
      - Not dev checkout (returns empty)
      - Pyproject handling: missing file = no detections, no version = no detections, exception handling
      - Changelog validation: missing file = no detection, missing dated entry creates detection, section without date = false, exception handling
      - Roadmap validation: missing file = no detection, missing shipped section creates detection, no "What We've Shipped" = false, exception handling
      - Version extraction helpers: pyproject.toml extraction, changelog dated entry detection, roadmap shipped section detection
    - `reveal/rules/validation/V015.py`: 79% → 99% (10 tests, 68 lines) - Rules count accuracy validation
      - No reveal root detection (returns empty)
      - Missing files: missing README = no detection, no rules directory = no detection
      - Count mismatches: minimum claim below actual creates detection, exact claim mismatch creates detection, minimum at actual = no detection
      - Counting logic: skips utils.py/__init__.py/_private.py/*_utils.py files, exception handling
      - README extraction: multiple claims (minimum "50+" and exact "50"), exception handling
    - `reveal/rules/validation/V002.py`: 80% → 100% (10 tests, 45 lines) - Analyzer registration validation [PERFECT 100%]
      - No reveal root detection (returns empty)
      - No analyzers directory (returns empty)
      - Analyzer registration: with @register = no detection, without @register creates detection, no classes = no detection, exception handling, skips underscore files
      - Has register decorator: detects @register decorator, detects register import, no register = false
    - Subtotal: 90 tests, 436 lines, 6 modules improved (1 to 100%, 2 to 99%, 3 to 97-98%)

  - **Phase 10** (session ascending-observatory-0215):
    - `reveal/utils/query.py`: 77% → 95% (37 tests, 63 lines) - Query parsing and filtering utilities
      - CoerceValueEdgeCases: non-string input handling (returns unchanged)
      - QueryFilterNormalization: operator normalization (== → =)
      - ParseQueryFiltersEdgeCases: empty part skipping in filter parsing
      - ComparisonExceptionHandling: range operator invalid format, wildcard operator edge cases, equality operator range special case, numeric operator string fallback, dispatch comparison default return
      - NoneComparison: None equals 'null' string (case insensitive)
      - ResultControlInvalidInput: empty parts skipped, invalid limit/offset values ignored
      - SortingMixedTypes: _safe_numeric with None/numbers/strings, mixed-type sorting, None value handling, TypeError fallback
      - BudgetLimits: max_items truncation, max_bytes truncation, truncate_strings, next_cursor metadata, within limits
      - StringTruncation: basic truncation, nested dicts, lists, list of dicts, recursive truncation (_truncate_dict_strings)
    - `reveal/adapters/stats/adapter.py`: 95% → 100% (3 tests, 4 lines) - Stats adapter [PERFECT 100%]
      - query_filter_parsing_exception_fallback: parse_query_filters exception handling (falls back to empty filters)
      - sorting_type_error_fallback: TypeError exception in sorting (returns unsorted list)
      - sorting_key_error_fallback: KeyError exception in sorting (returns unsorted list)
    - Subtotal: 40 tests, 67 lines, 2 modules improved (1 to 100%, 1 to 95%)

  - **Total**: 992 tests added, 2762 lines covered, 44 modules with major coverage improvements

### Fixed
- **Documentation link validation** - Fixed 33 broken internal links in adapter guides
  - Corrected double-dash anchor formatting (GitHub slug compatibility)
  - Replaced references to non-existent files with actual documentation
  - Updated AGENT_HELP.md anchor references
  - Result: All documentation validation tests passing
  - Session: boundless-cosmos-0214
- **Windows CI compatibility** - Fixed all remaining Windows test failures (100% pass rate)
  - Path separators: Use `.as_posix()` for MANIFEST.in paths (V022 rule)
  - Permission tests: Skip chmod-based tests on Windows (not supported)
  - Test directory detection: Use `Path.parts` for platform-independent path matching (I004 rule)
  - Error messages: Normalize diff adapter error messages for Windows drive letter handling
  - Result: 3177/3177 tests passing on Windows (previously 3170/3177)
  - Sessions: celestial-galaxy-0213 (48→7 failures), flooding-thunder-0213 (7→0 failures)

## [0.49.1] - 2026-02-13

### Fixed
- **Help system badges** - Mark xlsx, ssl, and domain adapters as 🟡 Beta instead of 🔴 Experimental
  - These adapters are production-ready with comprehensive tests
  - xlsx: 40 tests, complete CSV/JSON export
  - ssl: 52 tests, certificate inspection
  - domain: Full DNS/health status checks

## [0.49.0] - 2026-02-13

### Added
- **xlsx:// adapter** - Complete Excel spreadsheet inspection and data extraction
  - Workbook overview with sheet list and dimensions
  - Sheet extraction by name (case-insensitive) or 0-based index
  - Cell range extraction using A1 notation (A1:Z100, supports AA-ZZ columns)
  - Row limiting for large sheet preview (?limit=N)
  - CSV export via ?format=csv query parameter
  - JSON and text output formats
  - Performance validated up to 20K+ rows
  - 40 comprehensive tests (100% passing)
  - Complete help documentation and examples
  - Example: `reveal xlsx:///data/sales.xlsx?sheet=Q1&range=A1:D10&format=csv`
  - Session: distant-nebula-0213, timeless-energy-0213

### Fixed
- **xlsx adapter error messages** - Enhanced ValueError messages with examples
- **elixir analyzer** - Added return type hint to example override method

## [0.48.0] - 2026-02-08

### Added
- **Phase 1 & 2 UX Consistency verified complete** (v0.47.0)
  - **Phase 1: Format Consistency** - All 16 adapters support `--format json|text`
  - **Phase 2: Batch Processing** - Universal `--batch` flag works with all adapters
  - Batch mode supports mixed adapters, aggregated results, exit codes
  - Verified sessions: sapphire-spark-0207 (Phase 1), zibeta-0207 (Phase 2)
- **Phase 3: Query Operator Standardization** (v0.47.1) - COMPLETE ✅
  - **Universal query operators** across all 5 query-capable adapters (ast, json, markdown, stats, git)
  - **Comparison operators**: `=`, `!=`, `>`, `<`, `>=`, `<=`, `~=` (regex), `..` (range)
  - **Result control**: `sort=field`, `sort=-field`, `limit=N`, `offset=M` work consistently
  - **Query infrastructure**: Unified `compare_values()` and `parse_result_control()` utilities
  - Session: hosuki-0208 (3 hours, 85% efficiency through discovery)
- **Phase 4: Field Selection + Budget Constraints** (v0.47.2) - COMPLETE ✅
  - **Field selection**: `--fields=field1,field2` for dramatic token reduction (5-10x)
  - **Budget constraints**: `--max-items=N`, `--max-bytes=N`, `--max-depth=N`, `--max-snippet-chars=N`
  - **Truncation metadata**: Output includes `meta.truncated`, `meta.reason`, `meta.next_cursor`
  - **Nested field support**: Access nested fields with dot notation (`certificate.expiry`)
  - **Works with all adapters**: Universal routing layer integration
  - **Combines with Phase 3**: Query operators + field selection = powerful precision
  - Session: luminous-twilight-0208 (~4 hours, full implementation + testing + documentation)
- **Phase 5: Element Discovery** (v0.47.3) - COMPLETE ✅
  - **Auto-discovery**: Adapters show available elements in overview with descriptions
  - **Text hints**: "📍 Available elements" section shows element names, descriptions, example usage
  - **JSON output**: `available_elements` array enables programmatic element discovery
  - **4 adapters with fixed elements**: SSL (6), Domain (4), MySQL (11), Python (7)
  - **10 adapters with dynamic elements**: Git, JSON, Env, Stats, Markdown, SQLite, Help, Imports, Reveal, Diff
  - **Progressive disclosure**: Start with overview, drill down to specific elements
  - Session: scarlet-shade-0208 (~4 hours, implementation + testing + documentation)
- **Phase 8: Convenience Flags** (v0.47.3) - COMPLETE ✅
  - **Ergonomic within-file operations**: Simple flags for 80% of within-file queries
  - **Three convenience flags**: `--search PATTERN`, `--sort FIELD`, `--type TYPE`
  - **Grep replacement workflow**: `reveal file.py --search pattern` replaces `grep -n pattern file.py` with richer output
  - **Progressive escalation**: Start with simple flags, graduate to URI syntax for complex queries
  - **Auto-conversion**: Flags transparently convert to AST query URIs at routing layer
  - **Full compatibility**: Works with all existing flags (`--head`, `--format json`, etc.)
  - **Shell-safe sorting**: `--sort=-field` syntax avoids shell interpretation issues
  - **Comprehensive tests**: 12 new tests covering all flag combinations and edge cases
  - Session: ferocious-apocalypse-0208 (~4 hours, validation + implementation + documentation)
  - Commit: d9b873d
- **Phase 7: Output Contract v1.1** - Trust metadata for AI agents (v0.47.0)
  - Added optional `meta` field with parse_mode, confidence, warnings, errors
  - Enables AI agents to assess result trustworthiness
  - Implemented in AST adapter, available to all adapters via base class
- **Claude adapter session analysis elements**
  - `/workflow` - Chronological sequence of tool operations
  - `/files` - All files read, written, or edited during session
  - `/context` - Track directory and branch changes
  - Updated usage examples and help documentation

### Fixed
- **Markdown adapter routing bug** (Phase 3 completion)
  - Query parameters were completely ignored due to default parameter in `__init__`
  - Removed default parameter to fix routing layer's Try 1 initialization
  - Now correctly applies `sort`, `limit`, `offset`, and filter operators
  - Commit: a36d6b5 (Session: hosuki-0208)
- **Git adapter missing result control** (Phase 3 completion)
  - Added `sort`, `limit`, `offset` support across commit/file history queries
  - Applied in `_get_file_history`, `_get_recent_commits`, `_get_commit_history`
  - Keeps legacy limit parameter for backward compatibility
  - Commit: 3610488 (Session: hosuki-0208)
- **MySQL adapter bugs** (3 issues fixed)
  - `--check` no longer crashes with TypeError (only_failures kwarg)
  - Progressive disclosure now returns correct element (not overview)
  - Server display shows actual host/port when using ~/.my.cnf (was "None:None")
  - Lag display no longer appends "s" to "Unknown" values
- **I005 rule signature mismatch** (Phase 8 preparation)
  - Added missing `content` parameter to match BaseRule interface
  - Fixes TypeError when running `--check` on files with I005 rule enabled
  - Session: cakiyawu-0208

### Documentation
- **Phase 3 Documentation Complete** (2026-02-08)
  - Created `QUERY_SYNTAX_GUIDE.md` - Complete reference for unified query operators
  - Documents all 8 universal operators (`=`, `!=`, `>`, `<`, `>=`, `<=`, `~=`, `..`)
  - Result control reference (sort/limit/offset)
  - Adapter-by-adapter examples with common patterns
  - Progressive filtering, pagination, and top-N query patterns
  - Session: gentle-cyclone-0208
- **Phase 4 Documentation Complete** (2026-02-08)
  - Created `FIELD_SELECTION_GUIDE.md` - Comprehensive guide for token reduction (644 lines)
  - Field selection syntax and examples across all adapters
  - Budget constraint flags and truncation metadata reference
  - Token reduction metrics (5-40x depending on adapter)
  - Common patterns: AI agent loops, monitoring, pagination, progressive loading
  - Advanced patterns: Multi-source aggregation, budget-aware search, incremental fetching
  - Session: luminous-twilight-0208
- **Phase 5 Documentation Complete** (2026-02-08)
  - Created `ELEMENT_DISCOVERY_GUIDE.md` - Complete reference for element discovery (698 lines)
  - What elements are and why progressive disclosure matters
  - Element discovery in text and JSON output
  - Element access syntax and examples for all adapters
  - Common patterns: Progressive exploration, element loops, conditional access
  - Best practices: When to use elements vs query parameters
  - Adapter element reference table (fixed vs dynamic elements)
  - Session: scarlet-shade-0208
- **Phase 8 Documentation Complete** (2026-02-08)
  - Updated `AGENT_HELP.md` - New "Task: Search within a single file" section
  - Updated `QUERY_SYNTAX_GUIDE.md` - Added "Convenience Flags vs URI Syntax" comparison
  - Convenience flag examples with grep replacement workflows
  - Progressive escalation guidance (when to use flags vs URI syntax)
  - Real-world examples showing 80/20 split in action
  - Session: ferocious-apocalypse-0208
- **MySQL adapter production validation** - Updated help_data/mysql.yaml
  - Added `mysql://` example (simplest form using ~/.my.cnf)
  - Added "Production Database Monitoring" workflow
  - Noted production validation against 189GB Digital Ocean MySQL 8.0.35

## [0.47.0] - 2026-02-06

### Added
- **Phase 6 Complete: AI Agent Introspection - 100% Adapter Coverage**
  - All 15 adapters now have machine-readable `get_schema()` methods
  - Complete schema coverage enables AI agents to auto-discover capabilities
  - Added schemas to 12 remaining adapters:
    - **Simple adapters**: env, json, markdown, reveal
    - **Analysis adapters**: diff, imports
    - **Data adapters**: mysql, sqlite, python
    - **Complex adapters**: git, domain, claude
  - Each schema includes:
    - URI syntax patterns
    - Query parameters with types and operators
    - Available elements and CLI flags
    - Output types with JSON Schema definitions
    - Example queries with expected outputs
  - Updated AGENT_HELP.md with complete adapter list organized by category
  - Session: xtreme-shockwave-0206 (4 hours implementation)

### Changed
- **AGENT_HELP.md updated to v0.47.0**
  - Now lists all 15 adapters organized by category (File & Analysis, Environment & Data, Infrastructure, Meta)
  - Clear examples for each adapter schema query

### Documentation
- **Phase 6 marked as FULLY COMPLETE in planning documents**
  - Updated ADAPTER_UX_CONSISTENCY_2026-02-06.md with 100% coverage status
  - Added adapter coverage matrix showing all 15 adapters with schemas

## [0.44.2] - 2026-01-21

### Fixed
- **SSL certificate parsing for TLS 1.3 connections** - Certificates were falsely reported as expired
  - When Python's `getpeercert()` returns None (common with TLS 1.3 + CERT_NONE), the binary DER cert is now properly parsed using cryptography library
  - Previously, empty dates caused fallback to `datetime.now()`, making valid certs appear to expire "today"
  - Affects: batch SSL checks on servers with certain TLS configurations

### Added
- **cryptography** dependency for robust SSL certificate parsing

## [0.44.1] - 2026-01-21

### Fixed
- **Batch SSL filter flags with `--stdin --check`** (Issue #19)
  - `--summary`, `--only-failures`, `--expiring-within` now work with composable pipeline
  - `reveal nginx.conf --extract domains | reveal --stdin --check --summary` now aggregates results
  - Both `ssl://nginx:///` and composable `--stdin --check` pipeline support all batch flags

### Changed
- **Removed premature deprecation of `ssl://nginx:///` syntax**
  - Both approaches are now first-class citizens with different strengths
  - `ssl://nginx:///path --check --summary` - Best for simple batch audits
  - `--extract domains | --stdin --check` - Best when filtering between steps

### Documentation
- Updated ssl.yaml help with clear guidance on when to use each approach
- Added workflow examples for both simple and composable batch audits

## [0.44.0] - 2026-01-21

### Added
- **`--extract` flag for composable pipelines** - Extract structured data from files
  - `reveal nginx.conf --extract domains` - outputs SSL domains as `ssl://` URIs
  - Enables composable workflows: `reveal nginx.conf --extract domains | reveal --stdin --check`
  - More flexible than `ssl://nginx:///` - can filter, transform, or redirect between steps

### Deprecated (REVERTED in 0.44.1)
- ~~`ssl://nginx:///` syntax~~ - Deprecation removed; both syntaxes are now recommended for their specific use cases

### Documentation
- Updated AGENT_HELP.md, RECIPES.md, QUICK_START.md to use composable pipeline
- Clarified deprecation status in ssl.yaml help data

## [0.43.0] - 2026-01-21

### Added
- **`@file` syntax for batch URIs** - Read targets from a file
  - `reveal @domains.txt --check` reads URIs/paths from file
  - Supports comments (`#`) and blank lines
  - Works with any URI scheme: `ssl://`, `env://`, file paths
  - Example: `reveal @certs.txt --check --only-failures`

- **`ssl://nginx:///` integration** - Extract and check SSL domains from nginx config
  - `reveal ssl://nginx:///etc/nginx/conf.d/*.conf` - list SSL domains
  - `reveal ssl://nginx:///etc/nginx/*.conf --check` - check all certs
  - Automatically extracts domains from `server_name` in SSL-enabled blocks
  - Filters out localhost, wildcards, IPs, and non-FQDNs

- **Batch SSL filter flags** - Filter large certificate audits
  - `--only-failures` - Show only failed/warning checks (hide healthy)
  - `--summary` - Aggregated counts instead of full details
  - `--expiring-within N` - Show certs expiring within N days
  - Example: `reveal ssl://nginx:///etc/nginx/*.conf --check --only-failures --expiring-within=30`

### Performance
- **5x faster AST parsing** - Tree-sitter node queries now use single-pass caching
  - Full test suite: 123s → 88s (28% faster)
  - AST adapter: 4.1s → 0.76s on reveal codebase

### Fixed
- **Batch processing warnings** - `--stdin` and `@file` no longer print spurious "failed, skipping" warnings for successful operations
- **Validation rules for installed package** - V004/V007/V011 no longer report false positives when reveal is pip-installed (checks only run in dev checkout)

## [0.42.0] - 2026-01-20

### Added
- **Universal `--stdin` URI support** - Batch processing now works with any URI scheme
  - Process multiple SSL certs: `echo -e "ssl://a.com\nssl://b.com" | reveal --stdin`
  - Mix files and URIs: `echo -e "config.py\nssl://example.com\nenv://PATH" | reveal --stdin`
  - Graceful error handling: failed URIs warn and continue (match file behavior)

- **Query parsing utilities** - New `reveal/utils/query.py` for adapter authors
  - `parse_query_params(query)`: Simple key=value parsing
  - `parse_query_filters(query)`: Operator-aware filters (>, <, >=, <=, !, ?)
  - `QueryFilter` dataclass and `apply_filters()` for structured filtering
  - `coerce_value()`: Smart type coercion (bool/int/float/str)

### Changed
- **Claude adapter** - Migrated to centralized `parse_query_params()`
- **Stats adapter** - Migrated to centralized `parse_query_params(coerce=True)`
- Internal code deduplication: 4 separate `_parse_query` implementations → 2 categories

## [0.41.0] - 2026-01-20

### Added
- **`ssl://` adapter** - SSL/TLS certificate inspection (zero dependencies)
  - Certificate overview: `reveal ssl://example.com`
  - Non-standard ports: `reveal ssl://example.com:8443`
  - Subject Alternative Names: `reveal ssl://example.com/san`
  - Certificate chain: `reveal ssl://example.com/chain`
  - Health checks: `reveal ssl://example.com --check`
  - Checks: expiry (30/7 day thresholds), chain verification, hostname match
  - Batch mode: `batch_check_from_nginx()` for checking all SSL domains in nginx config

- **N004: ACME challenge path inconsistency** - Nginx quality rule
  - Detects when server blocks have different root paths for `/.well-known/acme-challenge/`
  - Identifies the pattern behind a 209-cert renewal outage
  - HIGH severity - path inconsistencies cause cert renewal failures
  - Example: `reveal /etc/nginx/nginx.conf --check --select N004`

- **Content-based nginx detection** - Improved `.conf` file handling
  - Files with nginx patterns (`server {`, `location /`, etc.) now use NginxAnalyzer
  - Works regardless of file path (not just `/etc/nginx/`)
  - Detects nginx content in first 4KB of file

- **Enhanced nginx display** - Better structure output
  - Server blocks show ports: `social.weffix.com [443 (SSL)]`
  - Location blocks show targets: `/.well-known/acme-challenge/ -> static: /path`

- **Path utilities** - New `reveal/utils/path_utils.py`
  - `find_file_in_parents()`: Search up directory tree for config files
  - `search_parents()`: Generic parent directory search with conditions
  - `find_project_root()`: Locate project root by common markers

- **Safe operation utilities** - New `reveal/utils/safe_operations.py`
  - `safe_operation()`: Decorator for graceful failure with fallbacks
  - `safe_read_file()`, `safe_json_loads()`, `safe_yaml_loads()`
  - `SafeContext`: Context manager for safe operations

### Changed
- **Rule infrastructure refactoring** - Technical debt reduction
  - New `ASTParsingMixin` for consistent AST parsing across rules
  - Extended `create_detection()` to support severity overrides
  - Updated B001, B005, B006, R913, M104 to use mixin

- **Renderer consolidation** - New `reveal/rendering/base.py`
  - `RendererMixin`: Shared utilities (JSON rendering, status output)
  - `TypeDispatchRenderer`: Auto-routes to `_render_{type}()` methods
  - SSLRenderer migrated to use new base classes

- **Centralized defaults** - New `reveal/defaults.py` consolidates threshold constants
  - `RuleDefaults`: Complexity, file quality, code smell thresholds
  - `AdapterDefaults`: SSL expiry thresholds, scan limits
  - `DisplayDefaults`: Tree view limits
  - Supports future environment variable overrides

- **Centralized patterns** - New `reveal/utils/patterns.py` consolidates regex patterns
  - Error detection patterns (was duplicated in claude adapter)
  - Nginx patterns (server blocks, SSL listen, ACME locations)
  - Code patterns (Python class/function, semver)
  - Includes `compile_pattern()` with LRU caching for dynamic patterns

### Fixed
- **SSLAdapter TypeError** - No-arg initialization now raises `TypeError` (was `ValueError`)
  - Consistent with git adapter behavior
  - Allows generic handler to try next initialization pattern

## [0.40.0] - 2026-01-20

### Added
- **`--dir-limit` flag** - Per-directory entry limit for tree view (default: 50)
  - Caps entries shown per directory, then shows `[snipped N more entries]`
  - Continues with sibling directories (unlike global `--max-entries` which stops)
  - Breadcrumb hint: `(--dir-limit 0 to show all)` when snipping
  - Example: `reveal myproject/ --dir-limit 10` - shows 10 entries per dir
  - Solves: `node_modules/` consuming entire entry budget, hiding other directories

- **`--adapters` flag** - List all available URI adapters with descriptions
  - Shows scheme, name, stability tier, and purpose for each adapter
  - Example: `reveal --adapters` lists all URI adapters
  - Complements `--languages` for file type analyzers

- **M104: Hardcoded list detection** - Quality rule for maintainability
  - Detects large lookup tables (dicts with 5+ list values)
  - Flags high-risk patterns (file extensions, node types) that may become stale
  - Example: `reveal src/ --check --select M104`

- **ROADMAP.md** - Public-facing roadmap for contributors
  - Shows shipped features, current focus, and post-v1.0 plans
  - Linked from CONTRIBUTING.md for discoverability

- **Breadcrumb improvements** - Expanded file type coverage
  - Added extraction hints for 25+ file types
  - Documents all extraction syntaxes (by name, ordinal, line, hierarchical)

### Changed
- **Tree-sitter constants consolidated** - Centralized node type definitions
  - `FUNCTION_NODE_TYPES`, `CLASS_NODE_TYPES`, `STRUCT_NODE_TYPES` in treesitter.py
  - Reduces duplication and staleness risk across codebase

- **Nginx rules use shared constant** - `NGINX_FILE_PATTERNS` extracted
  - N001, N002, N003 now share single source of truth

- **Documentation restructured** - Consolidated and reorganized
  - Clearer hierarchy between internal and public docs
  - Fixed stale "most wanted" list in CONTRIBUTING.md (all shipped!)

### Fixed
- **SQLite adapter** - Clean error message instead of traceback for missing database
  - Before: `FileNotFoundError: [Errno 2] No such file or directory`
  - After: `Error (sqlite://): Database file not found: /path/to/file.db`

- **MySQL adapter** - Clean connection error with hints
  - Before: Long pymysql traceback
  - After: `Error: Failed to connect to MySQL at localhost:3306` with config hints

- **Imports adapter query params** - `?circular`, `?unused`, `?violations` now work
  - Root cause: URI not passed to adapters that expected query params

- **Validation rule cleanup** - Removed dead code from validation rules
  - Removed V014 (checked for "**Current version:**" pattern no longer used)
  - Removed dead roadmap version checks from V007 and V011
  - Removed unused version_utils.py

- **Display fixes** - HTML metadata, CSV schema, XML children, PowerShell signatures

## [0.39.0] - 2026-01-19

### Added
- **Windows Batch analyzer** - Windows automation script analysis (.bat, .cmd)
  - Label extraction (subroutines/jump targets as functions)
  - Variable assignments (SET commands)
  - Internal calls (CALL :label) and external calls (CALL script.bat)
  - Script statistics (echo off, setlocal, code lines)
  - Element extraction by label name
  - Head/tail/range filtering
  - Examples:
    - `reveal build.bat` - Show script structure
    - `reveal deploy.cmd setup` - Extract :setup subroutine
    - `reveal script.bat --head 3` - First 3 labels
  - Tests: 14 tests, 95% coverage
  - Fills Windows platform gap (CI/CD, build automation, enterprise scripts)
  - Session: shimmering-spark-0119

- **QUICK_START.md** - New 5-minute quick start guide for new users
  - Progressive disclosure workflow examples (directory → file → element)
  - Real-world tasks: code review, onboarding, finding complexity
  - Token efficiency demonstrations (10-150x reduction)
  - Comparison with traditional tools (grep, find, cat)
  - Clear navigation to other documentation
  - Integrated into help system: `reveal help://quick-start`
  - Target: New users, onboarding
  - Session: blazing-hail-0119

- **CSV/TSV analyzer** - Tabular data file analysis
  - Schema inference (column types: integer, float, boolean, list, string)
  - Data quality metrics (missing values, unique counts, sample values)
  - Row filtering (head, tail, range)
  - Delimiter detection (comma/tab)
  - Examples:
    - `reveal data.csv` - Show schema and sample rows
    - `reveal data.csv --head 10` - First 10 rows
    - `reveal data.csv:42` - Get row 42
  - Tests: 16 tests, 92% coverage
  - Fills major gap: CSV is universal data format (data pipelines, ML, exports)
  - Session: aqua-sunset-0118

- **INI/Properties analyzer** - Configuration file analysis
  - Supports Windows INI, Java properties, Python configs
  - Section and key extraction
  - Type inference (integer, float, boolean, list, string)
  - Section filtering (head, tail, range)
  - Examples:
    - `reveal config.ini` - Show all sections and keys
    - `reveal app.properties` - Java properties (no sections)
    - `reveal config.ini:database` - Get database section
    - `reveal config.ini:database.host` - Get specific key
  - Tests: 18 tests, 94% coverage
  - Fills major gap: INI/Properties files common in Windows, Java, Python ecosystems
  - Session: aqua-sunset-0118

- **XML analyzer** - XML document analysis
  - Supports Maven pom.xml, Spring configs, Android manifests, SOAP APIs, SVG
  - Document statistics (element count, max depth, namespace detection)
  - Element tree structure with attributes and text content
  - Type inference for text content (integer, float, boolean, string)
  - Child element filtering (head, tail, range)
  - Element extraction by tag name (finds all matches with paths)
  - Examples:
    - `reveal pom.xml` - Show Maven project structure
    - `reveal config.xml --head 5` - First 5 child elements
    - `reveal manifest.xml:application` - Find all application elements
    - `reveal spring-config.xml:bean` - Find all bean definitions
  - Tests: 20 tests, 92% coverage
  - Fills major gap: XML is enterprise-standard (Maven, Gradle, Spring, Android)
  - Session: sapphire-rainbow-0119

- **PowerShell analyzer** - PowerShell script analysis (.ps1, .psm1, .psd1)
  - Function extraction (function, filter, workflow statements)
  - Parameter block detection (CmdletBinding, advanced functions)
  - Cross-platform PowerShell Core support
  - Head/tail/range filtering for large scripts
  - Examples:
    - `reveal deploy.ps1` - Show Azure deployment script structure
    - `reveal module.psm1` - Show PowerShell module functions
    - `reveal script.ps1 --head 5` - First 5 functions
  - Tests: 14 tests, 93% coverage
  - Fills major gap: Modern Windows automation (Azure DevOps, cloud infrastructure)
  - Session: sapphire-rainbow-0119

- **B006: Silent broad exception handler detector** - Detects `except Exception: pass` with no comment/logging
  - Catches broad exception handlers that silently swallow errors
  - Prevents bugs from being hidden (like the tree-sitter parsing failure in v0.38.0)
  - Allows intentional cases with explanatory comments
  - Medium severity (can hide serious bugs)
  - Examples:
    - `reveal src/ --check --select B006` - Find silent exception handlers
    - Suggests: use specific exceptions, add logging, add comments, or re-raise
  - Session: aqua-sunset-0118

- **`--section` flag for markdown** - Extract sections by heading name with explicit flag
  - Alternative to positional syntax: `reveal doc.md --section "Installation"` same as `reveal doc.md "Installation"`
  - Clearer for scripts and automation
  - Error message guides users when used on non-markdown files
  - Session: legendary-sea-0119

- **`meta.extractable` in JSON output** - Agent discoverability for element extraction
  - JSON output now includes `meta.extractable` with available element types and names
  - Enables agents to discover what can be extracted without trial-and-error
  - Fields: `types` (available element types), `elements` (names by type), `examples` (ready-to-use commands)
  - Maps structure categories to extraction types: functions→function, classes→class, headings→section, etc.
  - Example output:
    ```json
    "meta": {
      "extractable": {
        "types": ["function", "class"],
        "elements": {"function": ["foo", "bar"], "class": ["MyClass"]},
        "examples": ["reveal file.py foo"]
      }
    }
    ```
  - Design principle: Every JSON response should tell agents what they can do next
  - Session: heroic-giant-0119

- **`--capabilities` endpoint** - Pre-analysis introspection for agents
  - Shows what reveal CAN do with a file before analyzing it
  - Returns JSON with analyzer info, extractable types, quality rules, supported flags
  - Enables agents to plan their approach without trial-and-error
  - Example: `reveal --capabilities app.py`
    ```json
    {
      "analyzer": {"name": "Python", "type": "explicit"},
      "extractable": {"types": ["function", "class", "method"]},
      "quality": {"available": true, "rule_categories": ["B", "C", "I", "M", "R", "S"]},
      "flags": {"supported": ["--check", "--outline", "--head", "--tail"]}
    }
    ```
  - Complements `meta.extractable` (post-analysis): capabilities = before, meta = after
  - Session: eternal-god-0119

- **Hierarchical element extraction** - Extract methods within classes using `Class.method` syntax
  - New syntax: `reveal file.py MyClass.my_method` extracts method within class
  - Works for: Python classes, Rust impl blocks, Ruby modules, Go structs
  - Falls back gracefully if parent or child not found
  - Example: `reveal app.py DatabaseHandler.connect` extracts just the connect method
  - Session: eternal-god-0119

- **claude:// composite queries** - Filter tool results with multiple criteria
  - Syntax: `?tools=X&errors&contains=Y` combines filters
  - Examples:
    - `reveal claude://session/name?tools=Bash&errors` - Bash commands that failed
    - `reveal claude://session/name?tools=Read&contains=config` - Read calls with 'config'
    - `reveal claude://session/name?errors&contains=traceback` - Errors with tracebacks
  - Session: kabawose-0119

- **claude:// error context** - Show what led to each error
  - Each error now includes context: `tool_name`, `tool_input_preview`, `thinking_preview`
  - Helps debug why errors occurred without manual investigation
  - Example output: `context: {tool_name: 'Bash', tool_input_preview: 'cd /path && reveal ...'}`
  - Session: kabawose-0119

- **claude:// session listing** - Bare `reveal claude://` now lists sessions
  - Shows 20 most recent sessions with metadata (modified date, size)
  - Includes usage examples for all query types
  - 3600+ sessions indexed automatically
  - Session: kabawose-0119

- **`:LINE` extraction syntax** - Extract element at/containing line number
  - New syntax: `reveal file.py :73` extracts function/class containing line 73
  - Range syntax: `reveal file.py :73-91` extracts exact line range
  - Complements existing extraction methods (by name, hierarchical)
  - Matches output format where `:73` is shown as line prefix
  - Session: glowing-gleam-0119

- **`@N` ordinal extraction syntax** - Extract Nth element by position
  - New syntax: `reveal file.py @3` extracts 3rd function (dominant category)
  - Typed syntax: `reveal file.py function:2` extracts 2nd function explicitly
  - Typed syntax: `reveal file.py class:1` extracts 1st class
  - 1-indexed to match JSONL and markdown `--section` behavior
  - Dominant category auto-detection: functions for code, headings for markdown
  - Supports all element types: function, class, section, query, message, etc.
  - 20 new tests in `test_ordinal_extraction.py`
  - Session: yevaxi-0119

- **Expanded `meta.extractable` mappings** - 25+ new category mappings
  - GraphQL: queries, mutations, types, interfaces, enums
  - Protobuf/gRPC: messages, services, rpcs
  - Terraform/HCL: resources, variables, outputs, modules
  - Zig/Rust: tests, unions
  - Jupyter: cells
  - JSONL: records
  - Core: imports, tests
  - Session: glowing-gleam-0119

- **Configurable `stats://` quality thresholds** - Follow mysql adapter config pattern
  - Quality score thresholds now configurable via `.reveal/stats-quality.yaml`
  - Config search: project → user → defaults
  - Configurable: complexity_target, function_length_target, penalty multipliers
  - Allows per-project quality standards (enterprise vs startup codebases)
  - Session: glowing-gleam-0119

- **`imports://` adapter breadcrumbs** - Complete 100% breadcrumb coverage
  - Added `see_also` to imports.py adapter (was the only adapter missing it)
  - Links to: ast, stats, configuration, --check flag
  - Session: glowing-gleam-0119

- **`git://` adapter documentation** - Clarified limit behavior
  - Added notes: "Overview shows 10 most recent items per category"
  - Added notes: "Use ?limit=N on history/element queries for more results"
  - Session: glowing-gleam-0119

- **Integration tests for imports://, diff://, reveal:// adapters** - CLI integration test coverage
  - 8 new tests in `test_adapter_integration.py`
  - Covers: import graph analysis, semantic diff, self-inspection
  - Test count: 2525 → 2533 tests
  - Session: burning-trajectory-0119

- **AGENT_HELP.md adapter reference** - Complete adapter table for AI agents
  - Added table with all URI adapters (purpose + example)
  - Highlights most useful for agents: ast://, stats://, python://, imports://
  - Session: burning-trajectory-0119

- **Internal documentation structure** - Created `internal-docs/` organization
  - `internal-docs/README.md` - Document inventory and navigation
  - `internal-docs/research/DOGFOODING_REPORT_2026-01-19.md` - Adapter validation findings
  - Session: burning-trajectory-0119

### Changed
- **Claude adapter refactoring** - Reduced complexity of `_calculate_tool_success_rate`
  - Extracted 4 helper methods for single responsibility
  - Complexity: 37 → 1 (97% reduction)
  - Lines: 65 → 20 (69% reduction)
  - Improved readability and maintainability
  - All tests passing (50/50)
  - Session: blazing-hail-0119

- **Help system** - Added quick-start to help:// index
  - New "Getting Started" section (appears first in help listing)
  - Navigation tip: `reveal help://quick-start` for new users
  - Integrated with existing static guides system
  - Session: blazing-hail-0119

- **README accuracy** - Updated language and test counts
  - Language count: Corrected to 42 built-in analyzers (CSV, INI, XML, PowerShell, Batch added in v0.39.0)
  - Test count: 2,230+ → 2,475 tests (measured)
  - Coverage: 74% → 76% (measured)
  - All counts verifiable via `--list-supported` and test suite
  - Session: blazing-hail-0119, mumuxi-0119, shimmering-spark-0119

- **`--capabilities` accuracy** - Fixed claims to match actual extraction support
  - Removed `method` from extractable types (use `Class.method` hierarchical syntax instead)
  - Removed `heading` from markdown (redundant with `section`)
  - Removed `code_block` from markdown (requires `--code` flag)
  - Added missing types: Terraform, GraphQL, Protobuf, JSONL, Jupyter
  - Added examples for new types (resource, query, message, row, element, record)
  - Improved docstring explaining extraction methods: by name, by ordinal, hierarchical
  - Session: shimmering-spark-0119

- **Adapter categorization** - Reclassified `reveal://` and `claude://` as "Project Adapters"
  - New category: 🎓 Project Adapters (production-quality extensibility examples)
  - `reveal://` moved from 🟢 Stable to 🎓 Project Adapters
  - `claude://` moved from 🔴 Experimental to 🎓 Project Adapters
  - Rationale: Both are production-ready for their domains (reveal devs, Claude users) but exist primarily to demonstrate how to build project-specific adapters
  - Impact: Clarifies that reveal is an extensibility framework, not just a file analyzer
  - Updated: STABILITY.md, help system, README with categorized adapter listing
  - No functional changes - only improved messaging and positioning
  - Session: mumuxi-0119

- **Code quality cleanup** - Consolidated duplicate utilities
  - Created `reveal/utils/formatting.py` with shared `format_size()` function
  - Removed 3 duplicate implementations from `base.py`, `tree_view.py`, `analyzers/office/base.py`
  - Updated documentation version references (v0.37.0 → v0.39.0)
  - Fixed rule count in README (59 → 57 to match actual count)
  - Updated test count in STABILITY.md (2239 → 2456)
  - Session: garnet-fire-0119

### Fixed
- **Adapter routing** - Fixed "No renderer registered" error for claude://, git://, stats:// adapters
  - Root cause: `routing.py` had manual import list that fell out of sync with `adapters/__init__.py`
  - Fix: Simplified to single source of truth (`from .. import adapters`)
  - Added regression test `test_all_adapters_have_renderers` to prevent recurrence
  - Added input validation to claude adapter (raises `TypeError` for invalid input)
  - Session: psychic-shark-0119, burning-trajectory-0119

- **claude:// error detection** - Fixed broken `?errors` query that returned 0 errors
  - Root cause: `_get_errors()` checked `type == 'assistant'` but tool results are in `type == 'user'` messages
  - Also fixed `_track_tool_results()` and `_is_tool_error()` which had the same bug
  - Enhanced detection now uses: `is_error` flag, exit codes > 0, traceback/exception patterns
  - Previously: 0 errors detected. Now: proper error detection with categorization
  - Session: kabawose-0119

- **claude:// test fixtures** - Fixed incorrect message format in test data
  - Test fixtures had tool_results in `type: "assistant"` messages
  - Real Claude Code conversations have tool_results in `type: "user"` messages
  - Updated `_get_timeline()` to also extract tool_results from user messages
  - 50/50 tests now passing (was 45/50)
  - Session: glowing-gleam-0119

- **B006 comment detection** - Fixed false positives for comments between except and pass lines
  - Previously only checked except line and pass line for comments
  - Now checks all lines in exception handler body
  - Impact: Eliminated all 41 false positives in reveal codebase (100% were intentional patterns with comments)
  - Test added: `test_allow_exception_with_comment_between_except_and_pass`

### Removed
- **M104: Hardcoded configuration detection** - Removed due to high false positive rate
  - Rationale: Rule could not reliably distinguish between code structure (workflow definitions, output contracts, package metadata) and actual configuration
  - Impact: Eliminates 300+ false positives across typical Python codebases
  - Rule count: 58 → 57 (M104 removed, B006 added: net -1)
  - Dogfooding revealed that even with context awareness improvements, semantic analysis was insufficient
  - Conclusion: Better to have fewer, more accurate rules than noisy ones that obscure real issues

## [0.38.0] - 2026-01-18

### Added
- **claude:// adapter** - Claude Code conversation analysis (Tier 2 priority, Phase 1 + Phase 2)
  - Session overview: message counts, tool usage, duration (`reveal claude://session/name`)
  - Progressive disclosure: overview → analytics → filtered → specific messages
  - Tool usage analytics and filtering (`reveal claude://session/name/tools`, `reveal claude://session/name?tools=Bash`)
  - Tool success rate calculation: tracks success/failure per tool type (`reveal claude://session/name?summary`)
  - Timeline view: chronological event flow with 5 event types (user_message, assistant_message, tool_call, tool_result, thinking) (`reveal claude://session/name?timeline`)
  - Error detection with context (`reveal claude://session/name?errors`)
  - Thinking block extraction and token estimates (`reveal claude://session/name/thinking`)
  - File operation tracking (Read, Write, Edit operations)
  - Message filtering by role (`reveal claude://session/name/user`, `reveal claude://session/name/assistant`)
  - Output Contract v1.0 compliant (10 output types: added claude_analytics, claude_timeline)
  - 267 lines implementation (+67 from Phase 1), 795 lines tests (+345 from Phase 1), 50 tests passing (+17), 100% coverage
  - Session discovery from `~/.claude/projects/` directories
  - Help documentation with workflows and examples (`reveal help://claude`)
  - Sessions: infernal-earth-0118 (design), blazing-cyclone-0118 (integration), fluorescent-prism-0118 (doc updates), infernal-grove-0118 (Phase 1 implementation), drizzling-lightning-0118 (Phase 2 implementation)

- **git:// adapter** - Complete git repository inspection (Tier 1 priority)
  - Repository overview: branches, tags, recent commits (`reveal git://.`)
  - Ref exploration: commit history for branches/tags (`reveal git://.@main`)
  - Time-travel: file at any commit (`reveal git://file.py@HEAD~5`, `reveal git://file.py@v1.0.0`)
  - File history: commits that touched a file (`reveal git://file.py?type=history`)
  - File blame: progressive disclosure (summary/detailed/semantic) (`reveal git://file.py?type=blame`)
  - Output Contract v1.0 compliant (5 output types)
  - 904 lines implementation, 446 lines tests, 23 tests passing
  - Sessions: hyper-asteroid-0117 (Output Contract compliance)

- **Output Contract Specification v1.0** - Standardized adapter output schemas (Tier 1 priority)
  - New OUTPUT_CONTRACT.md document (523 lines, v1.0 specification)
  - All 13 adapters migrated to v1.0 contract (100% coverage)
  - Required fields: contract_version, type (snake_case), source, source_type
  - Enables predictable JSON parsing for AI agents and tool builders
  - Unblocks plugin ecosystem (contributors have clear contract)
  - Versioning strategy for backwards compatibility
  - Session: astral-pulsar-0117 (11 adapters), hyper-asteroid-0117 (git adapter)

### Changed
- **Language count standardization** - Corrected built-in language count
  - Updated documentation: 38 languages built-in (was incorrectly listed as "31 analyzers")
  - Accurate count includes Office formats (Excel, Word, PowerPoint, Calc, Writer, Impress)
  - Tree-sitter fallback: 165+ additional languages (structure-only extraction)
  - Impact: Clear, verifiable language support claims matching registry reality

## [0.37.0] - 2026-01-17

### Added
- **Stability Taxonomy** - Clear stability guarantees for adapters and features (Tier 1 priority)
  - New STABILITY.md document with comprehensive policy and v1.0 roadmap
  - Stability labels in README.md: 🟢 Stable, 🟡 Beta, 🔴 Experimental
  - Stability badges in `reveal help://` output (legend shows at adapter list)
  - Stability field in individual adapter help pages (`reveal help://<adapter>`)
  - Classification: 5 stable adapters (help, env, ast, python, reveal), 8 beta adapters (diff, imports, sqlite, mysql, stats, json, markdown, git)
  - Purpose: Users and AI agents know what's safe to depend on
  - Breaking change policy defined: stable features won't break in minor versions
  - Path to v1.0 documented: Q2 2026 after Output Contract Specification ships
  - Session: mysterious-rocket-0117

## [0.36.1] - 2026-01-16

### Fixed
- **CLI --agent-help flags** - Fixed file path lookup for agent help documentation
  - Issue: `reveal --agent-help` and `reveal --agent-help-full` failed with "file not found"
  - Root cause: CLI handlers looked for AGENT_HELP*.md in wrong directory (reveal/ instead of reveal/docs/)
  - Solution: Updated path construction to include docs/ subdirectory
  - Impact: Agent help flags now work correctly
  - Files: reveal/cli/handlers.py (lines 69, 82)
  - Session: wise-helm-0116

- **git:// adapter help documentation** - Removed unimplemented query parameters
  - Issue: Help text documented 3 parameters that don't exist in code (since, until, author)
  - Impact: Users would try features that don't work, breaking trust
  - Solution: Removed broken example and unimplemented parameters from help text
  - Documentation accuracy: 57% → 100%
  - Files: reveal/adapters/git/adapter.py
  - Session: obsidian-canvas-0116

- **Package manifest** - Updated MANIFEST.in for docs/ subdirectory
  - Issue: MANIFEST.in referenced old paths (reveal/AGENT_HELP*.md)
  - Impact: Built packages would exclude help docs, breaking --agent-help flags
  - Solution: Changed to recursive-include reveal/docs *.md
  - Verified: Built wheel includes all docs/ files correctly
  - Files: MANIFEST.in
  - Session: wise-helm-0116

## [0.36.0] - 2026-01-15

### Fixed
- **stats:// adapter routing** - Fixed "Element not found" error when using stats://
  - Issue: Routing logic treated resource path as element name for adapters with render_element
  - Root cause: Line 193 in routing.py used `(element or resource)` check, causing stats://reveal to look for element 'reveal' instead of analyzing reveal/ directory
  - Solution: Added ELEMENT_NAMESPACE_ADAPTERS whitelist (env, python, help) to distinguish adapters where resource IS the element name vs adapters where resource is the analysis target
  - Impact: stats:// now works correctly for all path patterns (stats://., stats://dir, stats://?hotspots=true)
  - Verified: env://, python://, help://, ast://, json://, stats:// all working correctly
  - Session: wild-drought-0115

- **git:// adapter help references** - Removed broken help:// links
  - Removed: `help://git-guide` reference (doesn't exist, was Phase 5 from prior session)
  - Removed: `diff://git:file@v1 vs git:file@v2` example (broken - diff uses different git format)
  - Added: Valid cross-references to help://diff, help://ast, help://stats
  - Impact: Users following git:// help won't hit dead ends
  - Session: wild-drought-0115

- **diff:// adapter documentation** - Clarified git URI format
  - Updated features: Changed "Works with ANY adapter" to "Works with file paths, directories, and some adapters"
  - Added note: "diff git:// format differs from git:// adapter (uses git CLI directly)"
  - Clarification: diff:// uses `git://REF/path` format (e.g., git://HEAD/file.py) vs git:// adapter uses `git://path@REF` format
  - Impact: Users understand diff's git support is separate from GitAdapter
  - Session: wild-drought-0115

- **markdown:// query parameters routing** - Fixed by stats:// routing fix
  - Issue: Query parameters like `markdown://path?field=value` treated entire string as element name
  - Root cause: Same routing bug as stats:// (ELEMENT_NAMESPACE_ADAPTERS whitelist)
  - Solution: markdown not in whitelist, so resource goes to get_structure() not get_element()
  - Impact: Query filtering now works (e.g., `markdown://.?status=completed`)
  - Session: wild-drought-0115

- **Semantic blame element-not-found feedback** - Added user-visible note
  - Issue: When element not found in semantic blame query, silently fell back to full file blame
  - Solution: Added stderr note: "Element 'X' not found in path, showing full file blame"
  - Impact: Users get explicit feedback when element lookup fails
  - Verified: Warning shows for nonexistent elements, doesn't show for valid elements
  - Session: wild-drought-0115

### Added
- **diff:// git:// adapter integration** - Full support for git:// adapter URIs
  - **NEW**: diff:// now supports git:// adapter format: `diff://git://file@REF:git://file@REF`
  - Uses GitAdapter (pygit2) for semantic diffs between git refs
  - Backwards compatible: Legacy format `git://REF/path` still works (uses git CLI)
  - Auto-detects format: `@` symbol → adapter format, `/` symbol → CLI format
  - Example: `reveal diff://git://main.py@HEAD~5:git://main.py@HEAD`
  - Impact: Unified git:// syntax across adapters, semantic diff between any git refs
  - Session: wild-drought-0115


- **Dogfooding report** - Comprehensive real-world usage testing (internal-docs/research/DOGFOODING_REPORT_2026-01-15.md)
  - Tested: git:// semantic blame, structure exploration, help://, stats://, diff://, ast://, multiple adapters
  - Found: 6 issues (2 high priority, 2 medium, 2 low) - all high priority issues fixed this session
  - Validated: Core features work excellently, token efficiency proven (17-25x reduction in practice)
  - Session: wild-drought-0115

- **git:// adapter polish** - Production-ready git repository inspection (Phase 1-3)
  - **Phase 1**: Fixed CLI routing for git:// URIs (was broken - treated queries as element names)
  - **Phase 2**: Progressive disclosure for blame (summary view by default, detail mode with `&detail=full`)
    - Summary shows contributors, key hunks (94% token reduction: 216 hunks → ~15 lines)
    - Detail mode shows line-by-line blame (original behavior)
  - **Phase 3**: Semantic blame queries (KILLER FEATURE - unique to reveal)
    - Query blame by function/class: `git://file.py?type=blame&element=main`
    - Example: "Who wrote function X?" → direct answer without line number math
    - Filters hunks to element's line range automatically
    - Works with any language reveal analyzes (Python, JS, Rust, Go, etc.)
  - Updated help://git with all new features and query parameters
  - Token efficiency: <500 tokens for any git:// query (was 4800+ for blame)
  - Session: spinning-wormhole-0115

### Changed
- **README.md reverted to utility-first messaging** - Removed marketing fluff
  - Old title (from kiyuda-0115): "Trust and Legibility for AI-Assisted Development"
  - New title: "Progressive Code Exploration"
  - New lead: "Structure before content. Understand code by navigating it, not reading it."
  - Removed "Why Reveal?" AI trust gap section (aspirational, not validated)
  - Removed "🛡️ AI Safety Net" branding (overselling)
  - Removed "When to Use Reveal" personas (unvalidated use cases)
  - Added simple "Common Workflows" section with real, tested examples
  - **Impact**: External docs now match actual usage patterns, not aspirational positioning
  - **Rationale**: kiyuda-0115 leaked internal planning language (POSITIONING_STRATEGY.md) into external docs as if it were proven reality
  - Session: pulsing-horizon-0115
- **pyproject.toml description updated** - Utility-first language
  - Old (from kiyuda-0115): "Trust and legibility for AI-assisted development - verify code changes structurally"
  - New: "Progressive code exploration with semantic queries and structural diffs - understand code by navigating structure, not reading text"
  - Keywords updated: Removed "verification", "trust", "ai-safety" → Added "code-exploration", "ast", "tree-sitter"
  - **Impact**: PyPI listing focuses on actual capabilities, not aspirational use cases
  - Session: pulsing-horizon-0115
- **POSITIONING_STRATEGY.md marked as internal only** - Prevent future leakage
  - Added warning header: "INTERNAL PLANNING DOCUMENT"
  - Documented why warning exists (kiyuda-0115 leakage into external docs)
  - Clear guidance: Use for strategic discussions, NOT for external documentation
  - Session: pulsing-horizon-0115

### Added
- **WORKFLOW_RECIPES.md** - Task-based practical documentation
  - 8 workflows: code review, onboarding, debugging, refactoring, documentation, AI agents, databases, pipelines
  - Consolidates proven patterns from COOL_TRICKS.md and AGENT_HELP.md
  - Organized by task (what you want to do), not by feature (what reveal has)
  - Real commands for real use cases
  - No aspirational fluff, only tested workflows
  - **Impact**: Contributors and users get practical, task-oriented guidance
  - Session: pulsing-horizon-0115
- **PRACTICAL_UTILITY_ANALYSIS.md** - Internal analysis document
  - Comprehensive analysis separating real utility from marketing fluff
  - Identified 9 production-grade features with evidence (tests, docs, real usage)
  - Documented critical gaps (output schema, stability taxonomy, workflow recipes)
  - 5-phase consolidation plan (Phase 1-2 completed in pulsing-horizon-0115)
  - Session: pulsing-horizon-0115
- **Multi-language circular dependency detection (I002)** - Extended to JavaScript, Rust
  - I002 now uses dynamic extractor selection instead of Python-specific functions
  - Automatically supports all languages with import resolution (Python, JS, Rust)
  - File patterns auto-populated from extractor registry
  - Language-agnostic import graph building across entire project
  - Version bump to 2.0.0 (breaking: multi-language support)
  - Examples:
    - `reveal app.js --check --select I002` - Detect JS circular imports
    - `reveal src/lib.rs --check --select I002` - Detect Rust circular imports
    - Works with Python (existing), JavaScript, and Rust projects
  - Phase 5.4 complete: Multi-language import analysis (I001 + I002) production-ready
  - Session: sleeping-earth-0115

### Changed
- **I002 rule architecture** - Language-agnostic circular dependency detection
  - Replaced `extract_python_imports()` with `extractor.extract_imports()`
  - Replaced `resolve_python_import()` with `extractor.resolve_import()`
  - Dynamic file discovery for all supported extensions (not just .py)
  - Graph building works across multiple languages in same project
- **FileAnalyzer is now an Abstract Base Class (ABC)** - Enforces implementation contract
  - Added ABC inheritance and @abstractmethod decorator to get_structure()
  - Provides type safety and catches missing implementations at import time
  - No code changes needed - all 33 existing analyzers already compliant
  - Improves consistency with adapter and rule architectures (which are also ABCs)
  - Architecture validated against SOLID principles (Grade: A-)
  - Session: desert-squall-0115 validation, cursed-wizard-0115 implementation

### Fixed
- **GitAdapter backward compatibility** - Accept both `resource=` and `path=` parameters
  - Fixes 22 failing git adapter tests (TypeError on path= usage)
  - Maintains full backward compatibility with both calling styles
  - Improves git adapter test coverage from 15% to 64% (+234 lines covered)
  - All 23 git adapter tests now passing
  - Root cause: GitAdapter expected resource= but tests used path=
  - Solution: Parameter aliasing with sensible precedence and defaults
  - Session: desert-squall-0115, committed by cursed-wizard-0115

## [0.36.0] - 2026-01-14

### Added
- **Git repository inspection adapter (git://)** - Progressive disclosure for Git history
  - Repository overview with branches, tags, and recent commits
  - Branch/commit/tag exploration with full history
  - File inspection at any ref (commit, branch, tag)
  - File history tracking (commits that modified a file)
  - File blame functionality (who/when/why for each line)
  - Query parameters: `type=history|blame`, `since`, `until`, `author`, `limit`
  - Optional dependency: `pip install reveal-cli[git]`
  - Uses pygit2 (libgit2 bindings) for high performance
  - Comprehensive help: `reveal help://git`
  - Examples:
    - `reveal git://.` - Repository overview
    - `reveal git://.@main` - Branch history
    - `reveal git://src/app.py@v1.0` - File at specific tag
    - `reveal git://README.md?type=history` - File commit history
    - `reveal git://src/app.py?type=blame` - File blame annotations
  - 23 comprehensive tests with 82% code coverage
  - Enables temporal code exploration and archaeology

- **Introspection commands** - New commands for understanding how reveal analyzes files
  - `--explain-file` - Shows which analyzer will be used for a file, whether it's a fallback, and capabilities
  - `--show-ast` - Displays tree-sitter AST for files (tree-sitter analyzers only)
  - `--language-info <lang>` - Shows detailed information about a language's capabilities
  - Examples:
    - `reveal app.py --explain-file` - See which analyzer handles Python files
    - `reveal code.swift --explain-file` - Check if Swift uses fallback mode
    - `reveal app.py --show-ast` - View the tree-sitter AST structure
    - `reveal --language-info python` - Get Python analyzer capabilities
    - `reveal --language-info .rs` - Look up by extension

- **Tree-sitter fallback transparency** - Better visibility into fallback analyzer usage
  - Logging when fallback analyzers are created (INFO level with `--verbose`)
  - Fallback quality metadata (`basic` - functions, classes, imports only)
  - Metadata accessible via introspection API
  - Clear distinction between explicit analyzers (full featured) and fallbacks (basic)

- **Smart directory filtering** - Cleaner directory trees by default
  - Automatic `.gitignore` pattern support (respects project conventions)
  - 50+ default noise patterns (build artifacts, caches, dependencies)
  - New flags: `--respect-gitignore` (default: on), `--no-gitignore`, `--exclude PATTERN`
  - ~20-50% fewer entries shown in typical projects
  - Examples:
    - `reveal src/` - Automatically filters __pycache__, node_modules, etc.
    - `reveal . --exclude "*.log"` - Custom exclusion patterns
    - `reveal . --no-gitignore` - Disable gitignore filtering

- **Code quality validation rules** - Two new rules to catch issues proactively
  - **V016: Adapter help completeness** - Ensures all adapters provide `get_help()` documentation
  - **V017: Tree-sitter node type coverage** - Verifies TreeSitterAnalyzer has node types for all languages
  - Examples:
    - `reveal reveal/adapters/ --check --select V016` - Check adapter documentation
    - `reveal reveal/treesitter.py --check --select V017` - Verify node type coverage

### Changed
- **Centralized tree-sitter warning suppression** - DRY improvement
  - Created `reveal/core/` package with `treesitter_compat.py` module
  - Eliminated duplication across 3 files (registry.py, treesitter.py, ast.py)
  - Single source of truth for tree-sitter compatibility handling
  - Clear documentation of rationale and future migration path

### Fixed
- **Tree-sitter parsing completely broken** - `warnings` module not imported in `treesitter.py`
  - Affected: All tree-sitter based analyzers (Python, JavaScript, Rust, etc.)
  - Symptom: `--show-ast` failed silently, tree attribute always None
  - Root cause: Phase 1 centralized warning suppression but left unused `warnings.catch_warnings()` context manager
  - Fix: Removed redundant context manager (warnings already suppressed at module level)
  - Impact: Restores AST parsing for 50+ tree-sitter analyzers
- **Test failures in test_tree_view.py** - Updated tests to use new PathFilter parameter
  - Affected: TestCountEntries test class (3 tests failing)
  - Root cause: `_count_entries()` signature changed to require PathFilter but tests not updated
  - Fix: Added PathFilter instantiation in all test methods
  - Impact: All tree view tests now passing
- **Documentation drift in README** - Rules count updated from 47 to 49
  - Detected by V015 self-validation rule (working as designed)
  - Added V016-V017 (validation) to documentation

### Technical Notes
- All changes maintain backward compatibility
- No breaking API changes
- Test suite passes: 2,118 passing tests, 75% coverage

## [0.35.0] - 2026-01-13

### Added
- **SQLite database adapter (sqlite://)** - Zero-dependency database exploration
  - Database overview with schema summary, statistics, and configuration
  - Table structure inspection with columns, indexes, and foreign keys
  - Progressive disclosure pattern (database → table → details)
  - Uses Python's built-in sqlite3 module (no external dependencies)
  - Human-readable CLI output with table/view icons and relationship display
  - Comprehensive help system: `reveal help://sqlite`
  - Examples:
    - `reveal sqlite:///path/to/app.db` - Database overview
    - `reveal sqlite:///path/to/app.db/users` - Table structure
    - `reveal sqlite://./relative.db` - Relative paths supported
    - `reveal sqlite:///data/prod.db --format=json` - JSON output
  - Perfect for mobile, embedded, and development databases
  - 22 comprehensive tests with 98% code coverage

## [0.34.0] - 2026-01-10

### Added
- **Infrastructure-as-Code and API language support** - Expands reveal to infrastructure and API definition ecosystems
  - **HCL/Terraform** (.tf, .tfvars, .hcl files) - Infrastructure-as-Code (95% of cloud infra uses Terraform)
  - **GraphQL** (.graphql, .gql files) - API schema and query language (90% of modern APIs)
  - **Protocol Buffers** (.proto files) - gRPC and cross-language serialization (Google/FAANG standard)
  - **Zig** (.zig files) - Modern systems programming language (Rust alternative)
  - Tree-sitter parsing support for all 4 languages
  - Brings total language support from 34 to 38 languages

### Technical Notes
- New languages use base TreeSitterAnalyzer functionality
- Custom extraction logic (resources, types, messages) can be added in future releases
- All 2008 tests pass (100% pass rate maintained)

## [0.33.0] - 2026-01-10

### Added
- **Mobile platform language support** - Full support for mobile development ecosystems
  - **Kotlin** (.kt, .kts files) - Android and JVM development (8M+ developers)
  - **Swift** (.swift files) - iOS, macOS, iPadOS native development (5M+ developers)
  - **Dart** (.dart files) - Flutter cross-platform development (2M+ developers)
  - Automatic extraction of classes, functions, imports via tree-sitter
  - Brings total language support from 31 to 34 languages

### Changed
- **BREAKING: Migrated to tree-sitter-language-pack** - Modern, actively maintained parser library
  - Previous `tree-sitter-languages` package is officially unmaintained (last update Feb 2024)
  - New package supports 165+ languages (vs 50), includes mobile platforms
  - Upgraded tree-sitter core from 0.21.3 to 0.25.2 (latest)
  - API-compatible drop-in replacement - no user-facing changes
  - Pre-built wheels for all platforms (no compilation required)
  - Enhanced security: signed attestations via Sigstore, permissive licenses only
- **C# language name updated** - Internal parser reference changed from `c_sharp` to `csharp`
  (tree-sitter grammar convention)

### Known Issues
- **Test suite: 48 markdown/link tests need updates** - New tree-sitter grammars have improved
  AST structures requiring test adjustments. Core functionality unaffected (1960/2008 tests pass).
  Will be addressed in v0.33.1.

### Migration Notes
For developers extending Reveal: if you use tree-sitter directly, update imports:
- `from tree_sitter_languages import get_parser` → `from tree_sitter_language_pack import get_parser`

## [0.32.2] - 2026-01-08

### Fixed
- **MySQL adapter `.my.cnf` support completely broken** - Adapter always set explicit `host` and
  `port` values, causing pymysql to ignore `read_default_file` parameter
  - `reveal mysql://` now properly reads credentials from `~/.my.cnf` (600 permissions)
  - Enables proper Unix-style credential management (no passwords in env vars or process lists)
  - Fixed credential resolution order: URI params → env vars → `~/.my.cnf` → pymysql defaults
  - Added `MYSQL_PORT` environment variable support (was missing)
  - Verified on production with 187GB managed MySQL database
- **Rule categorization bug in `--rules` output** - F, N, and V rules displayed under wrong categories
  - F001-F005 (frontmatter validation) now correctly show under "F Rules" (was "M Rules")
  - N001-N003 (nginx configuration) now correctly show under "N Rules" (was "I Rules")
  - V001-V011 (reveal self-validation) now correctly show under "V Rules" (was "M Rules")
  - Root cause: `RulePrefix` enum was missing F, N, V entries
  - Total: 42 enabled rules properly organized into 12 categories

### Changed
- **.gitignore** - Added `.coverage.*` pattern to exclude pytest-xdist parallel coverage artifacts

## [0.32.1] - 2026-01-07

### Added
- **I004: Standard library shadowing detection** - New rule detects when local Python files
  shadow stdlib modules (e.g., `logging.py`, `json.py`, `types.py`)
  - Warns about potential import confusion and subtle bugs
  - Allows test files (`test_*.py`, `*_test.py`) and files in `tests/` directories
  - Supports `# noqa: I004` to suppress warnings
  - Provides rename suggestions (e.g., "consider `utils_logging.py` or `logger.py`")

### Fixed
- **Circular import false positive** - Files that shadow stdlib modules (like `logging.py`
  importing stdlib `logging`) no longer create false `A → A` self-dependency cycles
  - Fixed in both `imports://` adapter and I002 rule

### Changed
- **STDLIB_MODULES refactored to shared location** - Moved from B005 class attribute to
  `reveal.rules.imports` module for reuse by I004 and future rules

## [0.32.0] - 2026-01-07

### Added
- **`--related` flag for knowledge graph navigation** - Show related documents from front matter
  - Extracts links from `related`, `related_docs`, `see_also`, and `references` fields
  - Shows headings from each related document for quick context
  - Detects missing files, skips URLs and non-markdown files
  - Cycle detection prevents infinite loops
  - JSON output includes full resolved paths for tooling integration
- **Deep knowledge graph traversal** - Extended `--related` with unlimited depth support
  - `--related-depth N` - Now supports any depth (was limited to 1-2)
  - `--related-depth 0` - Unlimited traversal until graph exhausted
  - `--related-all` - Shorthand for `--related --related-depth 0`
  - `--related-flat` - Output flat list of paths (grep-friendly, pipeable)
  - `--related-limit N` - Safeguard to stop at N files (default: 100)
  - Summary header shows "N docs across M levels" for multi-level traversals
- **`markdown://` URI adapter** - Query markdown files by front matter
  - `reveal markdown://docs/` - List all markdown files in directory
  - `reveal 'markdown://?topics=reveal'` - Filter by field value
  - `reveal 'markdown://?!status'` - Find files missing a field
  - `reveal 'markdown://?type=*guide*'` - Wildcard matching
  - Multiple filters with AND logic: `field1=val1&field2=val2`
  - Recursive directory traversal
  - JSON and grep output formats for tooling
- **C# language support** (.cs files) - classes, interfaces, methods via tree-sitter
- **Scala language support** (.scala files) - classes, objects, traits, functions via tree-sitter
- **SQL language support** (.sql files) - tables, views, functions/procedures via tree-sitter
- **Workflow-aware breadcrumbs** (Phase 3)
  - Pre-commit workflow: After directory checks, suggests fix → review → commit flow
  - Code review workflow: After git-based diffs, suggests stats → circular imports → quality check flow
  - Context-sensitive numbered steps for guided workflows

### Fixed
- **`--related` crashes on dict-format frontmatter entries** - Related fields with structured
  entries like `{uri: "doc://path", title: "Title"}` now correctly extract the path from
  `uri`, `path`, `href`, `url`, or `file` fields. Also strips `doc://` prefix automatically.
- **MySQL adapter ignores MYSQL_HOST env var** - `reveal mysql://` now correctly uses
  MYSQL_HOST, MYSQL_USER, MYSQL_PASSWORD, MYSQL_DATABASE environment variables when
  URI doesn't specify these values
- **Validation rules (V001, V005, V007)** - Fixed path detection after docs reorganization
  - Rules now correctly find help files in `reveal/docs/` subdirectory
  - V007 AGENT_HELP path detection updated for new structure
- **AGENT_HELP.md** claimed Swift support (not available in tree_sitter_languages)
- **I003 rule missing category** - rule now correctly shows under "I Rules" instead of "UNKNOWN Rules" in `--rules` output
- **AGENT_HELP.md File Type Support** - Added missing JSONL, HTML, and LibreOffice formats to match README
- **README rule count** - Architecture section now correctly states 41 quality rules (was 24)
- **GitHub Stars badge URL** - Now correctly points to Semantic-Infrastructure-Lab/reveal
- **Test suite consolidation** - Recovered 197 orphaned tests (1793 → 1990 tests, 77% coverage)

### Changed
- **Project structure reorganized** for Python packaging best practices
  - Documentation moved to `reveal/docs/` (now ships with pip package)
  - Three-tier docs: user guides (packaged), internal docs (dev only), archived (historical)
  - Tests consolidated under `tests/` directory
- **Schema renamed: `beth` → `session`** for generic open source use
  - `session.yaml` schema for workflow/session README validation
  - `topics` field replaces `beth_topics`
  - Backward compatible: `load_schema('beth')` still works via alias
  - Generic `session_id` pattern (was TIA-specific `word-word-MMDD`)
- **MySQL credential resolution simplified** - Removed TIA-specific integration,
  now uses standard 3-tier resolution: URI > environment variables > ~/.my.cnf
- **Documentation cleaned for open source** - Removed internal references,
  updated examples to use generic paths and field names

## [0.31.0] - 2026-01-05

### Fixed
- **I001 now detects partial unused imports** (aligned with Ruff F401)
  - Previously only flagged imports when ALL names were unused
  - Now correctly flags each unused name individually
  - Example: `from typing import Dict, List` with only `List` used now flags `Dict`
- **Breadcrumbs: Added HTML to element placeholder mapping**
  - HTML files now correctly show `<element>` placeholder in breadcrumb hints

### Added
- **Enhanced breadcrumb system Phase 2 additions**:
  - **Post-check quality guidance**: After `--check`, suggests viewing complex functions, stats analysis
    - Detects complexity issues (C901, C902) and suggests viewing the specific function
    - Links to `stats://` and `help://rules` for further analysis
  - **diff:// workflow hints**: After `reveal help://diff`, shows practical try-it-now examples
    - Added related adapters mapping (diff→stats, ast; stats→ast, diff; imports→ast, stats)
    - Breadcrumbs after diff output suggest element-specific diffs, stats, and quality checks
  - **`--quiet` / `-q` scripting mode**: Alias for `--no-breadcrumbs` for scripting pipelines
  - **Test coverage**: 68 → 74 breadcrumb tests (100% coverage on breadcrumbs.py)

## [0.30.0] - 2026-01-05

### Breaking Changes
- **Minimum Python version raised to 3.10** (was 3.8)
  - Python 3.8 reached EOL in October 2024
  - Python 3.9 reaches EOL in October 2025
  - Code uses walrus operators (`:=`) and modern type hints compatible with 3.10+
  - CI now tests Python 3.10 and 3.12 on Ubuntu only (simplified from 3.8/3.12 on 3 platforms)
  - Users on Python 3.8/3.9 should use reveal-cli <0.30.0

### Fixed
- **Cross-platform CI test failures** (40 unique test failures across Ubuntu/Windows/macOS)
  - Added `pymysql` to dev dependencies (was only in `[database]` extras, tests failed on all platforms)
  - Fixed macOS symlink path resolution (`/var` vs `/private/var` mismatch)
  - Fixed config override path matching on macOS (symlink-aware `relative_to()`)
  - Fixed ignore pattern path matching on macOS (symlink-aware `relative_to()`)
  - Fixed L001 case sensitivity detection on case-insensitive filesystems (macOS HFS+)
  - **Fixed Windows Unicode encoding errors in test subprocess calls** (20 test failures on Windows)
    - Added `encoding='utf-8'` to all `subprocess.run()` calls in test files
    - Prevents `UnicodeDecodeError` when Windows cp1252 codepage can't decode UTF-8 output
    - Ensures consistent UTF-8 handling across all platforms (Linux, macOS, Windows)
    - Fixed in: test_builtin_schemas.py, test_schema_validation_cli.py, test_main_cli.py, test_cli_flags_integration.py, test_decorator_features.py, test_clipboard.py
  - **Fixed Windows Unicode file writing errors in tests** (2 additional test failures)
    - Added `encoding='utf-8'` to all `tempfile.NamedTemporaryFile()` and `Path.write_text()` calls
    - Prevents `UnicodeEncodeError` when writing Unicode content (Chinese, Russian, Japanese, emoji) to test files
    - Fixed in: test_builtin_schemas.py (21 instances), test_schema_validation_cli.py (1 instance)
  - All 1,339 tests now pass on Linux and macOS; Windows CI expected to be fully green with encoding fixes

### Changed
- **lxml is now optional** (moved to `[html]` extras for HTML analyzer performance)
  - HTML analyzer uses stdlib `html.parser` by default (no C dependencies required)
  - Install `pip install reveal-cli[html]` for faster lxml-based parsing (requires system libs: libxml2-dev, libxslt1-dev)
  - Graceful fallback ensures HTML analysis works on all platforms without build tools
  - Fixes CI failures since v0.17.0 (Dec 2025) caused by lxml C extension build issues
- **Refactored 3 high-complexity hotspots** using Extract Method pattern
  - `analyzers/markdown.py`: Extracted `_extract_links` into 4 focused helpers (64→18 lines, quality 84.6→85.3/100)
  - `adapters/mysql/adapter.py`: Extracted `get_structure` into 4 subsystem builders (135→66 lines, removed from top 10 hotspots)
  - `adapters/python/help.py`: Extracted `get_help` into 2 data builders (152→94 lines, quality 55→passing, removed from top 10 hotspots)
  - Overall quality improved from 97.2/100 to 97.4/100
  - Established refactoring patterns: Nested Traversal→Extract Navigation, Monolithic Orchestration→Extract Builders

### Added
- **Ruby 💎 and Lua 🌙 language support** (3-line tree-sitter pattern)
  - Ruby: Extracts classes, methods, modules via tree-sitter
  - Lua: Extracts global and local functions (game development, embedded scripting)
  - Added node type support: `method` (Ruby), `function_definition_statement` and `local_function_definition_statement` (Lua)
  - Total built-in languages: 28 → 30
- **`diff://` Adapter - Semantic Structural Diff**
  - **Semantic comparison**: Compare functions, classes, and imports - not just text lines
  - **File diffing**: `diff://app.py:backup/app.py` shows structural changes (signature, complexity, line count)
  - **Directory diffing**: `diff://src/:backup/src/` aggregates changes across all analyzable files
  - **Git integration**: Compare commits, branches, and working tree
    - `diff://git://HEAD~1/file.py:git://HEAD/file.py` - Compare across commits
    - `diff://git://HEAD/src/:src/` - Pre-commit validation (uncommitted changes)
    - `diff://git://main/.:git://feature/.:` - Branch comparison (merge impact assessment)
  - **Element-specific diffs**: `diff://app.py:new.py/handle_request` compares specific function
  - **Cross-adapter composition**: Works with ANY adapter (env://, mysql://, etc.)
  - **Progressive disclosure**: Summary (counts) → Details (changes) → Context (file paths)
  - **Two-level output**: Aggregate summary + per-element details with old→new values
  - **Usage**: `reveal diff://app.py:backup.py`, `reveal diff://git://HEAD/src/:src/ --format=json`
  - **Test coverage**: 34 tests (100% pass rate), 77% coverage on diff.py
  - **Documentation**: README examples, enhanced help text (`reveal help://diff`), docs/DIFF_ADAPTER_GUIDE.md guide
  - **Git URI format**: `git://REF/path` (REF = HEAD, HEAD~1, main, branch-name, commit-sha)
  - **Directory handling**: Skips common ignore dirs (.git, node_modules, __pycache__, etc.)
  - **Composition pattern**: Delegates to existing adapters (file analyzers, env://, mysql://, etc.)
- **Smart breadcrumb system with contextual suggestions** (Phase 1)
  - **Configurable breadcrumbs**: Multi-layer config support (global, project, env vars)
  - **File-type specific suggestions**: Markdown (--links), HTML (--check, --links), YAML/JSON/TOML (--check), Dockerfile/Nginx (--check)
  - **Large file detection**: Files with >20 elements suggest AST queries (`ast://file.py?complexity>10`)
  - **Import analysis hints**: Files with >5 imports suggest `imports://file.py` for dependency analysis
  - **Supports**: Python, JavaScript, TypeScript, Rust, Go
  - **Test coverage**: 68 breadcrumb tests (100% coverage on breadcrumbs.py)
- **19 comprehensive integration tests** covering critical gaps
  - 10 URI query parameter tests for `stats://` adapter (validates `?hotspots=true&min_complexity=10` syntax)
  - 9 tests for refactored markdown.py link helpers (validates extraction, filtering, edge cases)
  - Test coverage improved from 75% to 77%
  - stats.py coverage improved from 84% to 92% (+8%)

### Removed
- **Kotlin language support** removed before release
  - Tree-sitter grammar had upstream limitations preventing reliable function extraction
  - Class extraction worked, but partial support deemed insufficient
  - Removed Kotlin analyzer, file extensions (.kt, .kts), and `object_declaration` node type
  - Focus on languages with reliable tree-sitter grammars (Ruby, Lua working well)
  - Can be re-added when upstream grammar improves

## [0.29.0] - 2026-01-03

### Added
- **Schema Validation for Markdown Front Matter (`--validate-schema`)**
  - **Built-in schemas**: beth (TIA sessions), hugo (static sites), jekyll (GitHub Pages), mkdocs (Python docs), obsidian (knowledge bases)
  - **F-series quality rules**: F001-F005 for front matter validation
    - F001: Detect missing front matter
    - F002: Detect empty front matter
    - F003: Check for required fields
    - F004: Validate field types (string, list, dict, integer, boolean, date)
    - F005: Run custom validation rules
  - **SchemaLoader**: Loads schemas by name or file path with caching
  - **Custom schema support**: Create project-specific validation with YAML schemas
  - **Multiple output formats**: text (human-readable), json (CI/CD), grep (pipeable)
  - **Exit codes**: 0 for pass, 1 for failure (CI/CD integration ready)
  - **CLI flag**: `--validate-schema <name-or-path>`
  - **Usage**: `reveal README.md --validate-schema session`
  - **Implementation**: 5 phases complete across 4 sessions (garnet-ember-0102, amber-rainbow-0102, dark-constellation-0102, pearl-spark-0102)
  - **Test coverage**: 103 comprehensive tests (27 loader + 44 rules + 33 CLI + 43 schemas), 100% passing, 75% coverage overall
  - **Documentation**: 800+ line [Schema Validation Guide](reveal/docs/guides/SCHEMA_VALIDATION_HELP.md)

- **Session Schema (`session.yaml`)** - Workflow/session README validation (renamed from `beth` in v0.32.0)
  - Required fields: `session_id`, `topics` (min 1 topic)
  - Optional fields: date, badge, type, project, files_modified, files_created, commits
  - Custom validation: session_id format checking, topic count validation
  - Backward compatible: `--validate-schema beth` still works via alias

- **Hugo Schema (`hugo.yaml`)** - Static site front matter validation
  - Required fields: `title` (non-empty)
  - Optional fields: date, draft, tags, categories, description, author, slug, weight, etc.
  - Custom validation: title length, date format checking
  - **Dogfooded:** Fixed on SIF website (date moved to optional after real-world validation)

- **Jekyll Schema (`jekyll.yaml`)** - GitHub Pages front matter validation
  - Required fields: `layout` (best practice enforcement)
  - Optional fields: title, date, categories, tags, author, permalink, excerpt, published, etc.
  - Custom validation: layout non-empty, permalink format, date validation, published boolean
  - **Community reach:** 1M+ GitHub Pages users

- **MkDocs Schema (`mkdocs.yaml`)** - Python documentation front matter validation
  - No required fields (all optional, following MkDocs philosophy)
  - Optional fields: title, description, template, icon, status, tags, hide, authors, date, etc.
  - Material theme support: hide (navigation/toc/footer), status (new/deprecated/beta/experimental)
  - Custom validation: hide options, status values, date format, tags minimum count
  - **Community reach:** Large Python ecosystem (FastAPI, NumPy, Pydantic patterns)
  - **Enhanced safe eval:** Added `all` and `any` builtins for list validation

- **Obsidian Schema (`obsidian.yaml`)** - Knowledge base note validation
  - No required fields (fully optional front matter)
  - Optional fields: tags, aliases, cssclass, publish, created, modified, rating, priority, etc.
  - Custom validation: tag count (if specified), rating range (1-5), priority range (1-5)

- **Validation Engine** - Schema-aware rule infrastructure
  - Safe Python expression evaluation for custom rules (restricted builtins)
  - Global schema context management (set/get/clear)
  - Type validation with YAML auto-parsing support (datetime.date objects)
  - Available functions: len(), re.match(), isinstance(), str(), int(), bool()
  - Security: No file I/O, no network, no command execution

- **`--list-schemas` Flag** - Discover available schemas
  - Lists all built-in schemas with descriptions and required fields
  - Professional formatted output for easy reference
  - Usage: `reveal --list-schemas`
  - Improves discoverability (previously had to trigger error to see schemas)

- **Comprehensive Duplicate Detection Guide** (DUPLICATE_DETECTION_GUIDE.md)
  - 488 lines covering D001 (exact duplicates) and D002 (similar code)
  - Clear status indicators: ✅ works, ⚠️ experimental, 🚧 planned
  - Documented D002 false positive rate (~90%) with examples
  - Practical workarounds for cross-file detection using `ast://` queries
  - Workflows, limitations, best practices, FAQ, roadmap
  - Integrated into help system: `reveal help://duplicates`

- **URI Parameter Support for stats://** - Query parameters as alternative to global flags
  - Three-tier parameter model: global flags → URI params → element paths
  - **Parameters**: `?hotspots=true`, `?min_lines=N`, `?min_complexity=N`
  - **Usage**: `reveal stats://reveal?hotspots=true&min_complexity=10`
  - **Migration hints**: Helpful error messages guide users from old flag syntax
  - **Implementation**: Query parameter parsing, validation, documentation
  - Files: stats.py (+56 lines), routing.py (+11 lines), scheme_handlers/stats.py (+20 lines)
  - Documentation: AGENT_HELP.md (+37 lines), AGENT_HELP_FULL.md (+29 lines)

### Changed
- **Date Type Handling**: Enhanced to support YAML auto-parsed dates
  - `validate_type()` now accepts both `datetime.date` objects AND strings for "date" type
  - Handles PyYAML's automatic date parsing (`2026-01-02` → `datetime.date` object)
  - Backward compatible with string dates
  - Added `isinstance` to safe eval builtins for custom validation rules

- **Schema Validation Exit Codes**: Proper CI/CD integration
  - Returns exit code 1 when validation detects issues
  - Returns exit code 0 when validation passes
  - Enables use in pre-commit hooks and GitHub Actions

- **F-Series Rule Defaults**: Focused validation output
  - `--validate-schema` defaults to F-series rules only (not all rules)
  - User can override with `--select` to include other rule categories
  - Cleaner, more focused output for schema validation

### Fixed
- **Schema Validation UX Improvements** (from dogfooding reveal on itself)
  - **Confusing error messages**: Changed validation exception logging from error to debug level
    - Previously: "object of type 'int' has no len()" confused users
    - Now: Clean type mismatch errors only (F004 reports the actual issue)
  - **Non-markdown file warning**: Added warning when validating non-.md files
    - Schema validation designed for markdown front matter
    - Non-breaking (continues with warning to stderr)
  - Impact: Better first-time user experience, clearer error messages

- **Misleading Duplicate Detection Documentation**
  - Removed cross-file detection examples from AGENT_HELP_FULL.md (feature not implemented)
  - Added explicit warning: "Cross-file duplicate detection is not yet implemented"
  - Updated examples to reflect actual single-file behavior
  - Enhanced AGENT_HELP.md with status indicators and workarounds

- **Test Suite Quality**: Fixed pre-existing test data issues
  - Corrected invalid session_id patterns in edge case tests
  - Updated test data to match Beth schema requirements
  - All 1,320 tests now passing (100%)

- **Version Metadata Consistency** (from comprehensive validation)
  - Updated version footers in AGENT_HELP.md (0.24.2 → 0.29.0)
  - Updated version footers in AGENT_HELP_FULL.md (0.26.0 → 0.29.0)
  - Updated version in HELP_SYSTEM_GUIDE.md (0.23.1 → 0.29.0, 2 occurrences)
  - Updated metadata version in adapters/imports.py (0.28.0 → 0.29.0)
  - Impact: Consistent version reporting across all documentation

- **Configuration Guide Documentation** (from validation testing)
  - Fixed override `files` pattern syntax (array → string, 7 occurrences)
  - **Before**: `files: ["tests/**/*.py"]` (caused validation errors)
  - **After**: `files: "tests/**/*.py"` (matches schema)
  - Impact: Users copying examples no longer get validation errors

### Dogfooding
- **Reveal on itself:** Comprehensive validation (25+ scenarios, v0.29.0 production readiness)
  - Tested: basic analysis, element extraction, quality checks, schema validation, custom schemas, all output formats, help system, URI adapters, URI parameters, edge cases
  - Code quality analysis: 191 files, 42,161 lines, 1,177 functions, 173 classes
  - Quality score: **97.2/100** (from `reveal stats://reveal?hotspots=true`)
  - Hotspots identified: 10 files with quality issues (config.py: 91.7/100, markdown.py: 84.6/100)
  - Most complex function: `analyzers/markdown.py:_extract_links` (complexity 38)
  - URI parameter validation: `reveal stats://reveal?hotspots=true&min_complexity=10` works perfectly
  - Issues found: 3 UX issues (confusing errors, missing --list-schemas, no non-markdown warning)
  - All issues fixed in this release
  - Result: v0.29.0 validated through real-world use

- **Hugo schema validation:** Tested on SIF website (5 pages)
  - Found issue: `date` field required but static pages don't need dates
  - Fixed: Moved `date` from required → optional
  - Result: All 5 SIF pages now validate correctly

- **Beth schema validation:** Tested on 24 TIA session READMEs
  - Pass rate: 66% (16/24)
  - Issues found: 6 missing front matter, 2 wrong field names
  - Proves schema validation catches real quality issues

- **Web research validation:** All schemas validated against official documentation
  - Hugo: https://gohugo.io/content-management/front-matter/
  - Jekyll: https://jekyllrb.com/docs/front-matter/
  - MkDocs: https://squidfunk.github.io/mkdocs-material/reference/

### Documentation
- **docs/SCHEMA_VALIDATION_GUIDE.md** (808 lines)
  - Complete reference for all five built-in schemas
  - Custom schema creation guide with examples
  - CI/CD integration examples (GitHub Actions, GitLab CI, pre-commit hooks)
  - Output format documentation (text, json, grep)
  - Troubleshooting guide and FAQ
  - Command-line reference
  - Common workflows and batch validation patterns

- **reveal/DUPLICATE_DETECTION_GUIDE.md** (488 lines)
  - Comprehensive guide for D001 (exact duplicates) and D002 (similar code)
  - Clear documentation of implemented vs planned features
  - Practical workarounds for cross-file detection using AST queries
  - Workflows, limitations, best practices, FAQ, roadmap
  - Accessible via `reveal help://duplicates`

- **reveal/AGENT_HELP.md**: Enhanced duplicate detection and schema validation
  - Expanded duplicate detection from 4 to 28 lines with status indicators
  - Added cross-file workaround patterns using `ast://` queries
  - Added schema validation section with practical examples
  - Built-in schemas reference, F-series rules overview, exit codes
  - Updated version to 0.29.0

- **reveal/AGENT_HELP_FULL.md**: Fixed misleading duplicate detection examples
  - Removed cross-file detection example (feature not implemented)
  - Added explicit warnings about limitations
  - Updated output examples to reflect actual single-file behavior
  - Added 3-step AST query workaround

- **README.md**: Added Schema Validation feature section
  - Quick start examples for all five built-in schemas
  - Custom schema usage
  - CI/CD integration example
  - Added F001-F005 to rule categories list
  - Link to comprehensive guide

- **reveal/CONFIGURATION_GUIDE.md**: Updated to v0.29.0

### Performance
- **Zero Performance Impact**: Schema validation only runs with `--validate-schema` flag
- **Instant Validation**: F001-F005 rules execute in milliseconds
- **Efficient Caching**: Schemas cached after first load

### Security
- **Safe Expression Evaluation**: Custom validation rules use restricted eval
  - Whitelisted functions only (len, re, isinstance, type conversions)
  - No `__builtins__`, `__import__`, exec, eval, compile
  - No file I/O or network operations
  - No system command execution

## [0.28.0] - 2026-01-02

### Added
- **`imports://` Adapter - Import Graph Analysis**
  - **Multi-language support**: Python, JavaScript, TypeScript, Go, Rust
  - **Unused import detection (I001)**: Find imports that are never used in code
  - **Circular dependency detection (I002)**: Identify import cycles via topological sort
  - **Layer violation detection (I003)**: Enforce architectural boundaries (requires `.reveal.yaml`)
  - **Plugin-based architecture**: Elegant ABC + registry pattern for language extractors
    - `@register_extractor` decorator for zero-touch language additions
    - Type-first dispatch (file extension → extractor)
    - Mirrors Reveal's adapter registry pattern exactly
  - **Query parameters**: `?unused`, `?circular`, `?violations` for focused analysis
  - **Element extraction**: Get specific file imports via `imports://path file.py`
  - **Usage**: `reveal imports://src`, `reveal 'imports://src?unused'`, `reveal imports://src --check`
  - **Implementation**: Phases 1-5 complete (foundation, unused detection, circular deps, layer violations, multi-language)
  - **Test coverage**: 94% on adapter, 63 dedicated tests, zero regressions
  - **Documentation**: `internal-docs/planning/IMPORTS_IMPLEMENTATION_PLAN.md` (1,134 lines)
- **V-series Validation Enhancements**: Improved release process automation
  - **V007 (extended)**: Now checks ROADMAP.md and README.md version consistency
  - **V009 (new)**: Documentation cross-reference validation - detects broken markdown links
  - **V011 (new)**: Release readiness checklist - validates CHANGELOG dates and ROADMAP completeness
  - Total validation rules: V001-V011 (10 rules for reveal's self-checks)
- **Architectural Diligence Documentation**: Comprehensive development standards
  - `internal-docs/ARCHITECTURAL_DILIGENCE.md` - 970+ line living document
  - Defines separation of concerns (public/self-validation/dev layers)
  - Documents quality standards by layer
  - Includes pre-release validation checklist
  - Provides decision trees for code placement
  - Establishes long-term architectural vision (3-year roadmap)
- **Strategic Documentation Review**: Complete documentation audit
  - `internal-docs/STRATEGIC_DOCUMENTATION_REVIEW.md` - 430+ lines
  - Validates coherence across all planning documents
  - Identifies scope overlaps and timeline conflicts
  - Provides practical 6-month roadmap with feasibility analysis
  - Recommends phased language rollout strategy (Python-first)
- **Intent Lenses Design**: Community-curated relevance system
  - `internal-docs/planning/INTENT_LENSES_DESIGN.md` - 577 lines
  - SIL-aligned approach to progressive disclosure
  - Typed metadata (not prose) for agent-friendly navigation
  - Deferred to v0.30.0+ for proper strategic sequencing
- **Pre-Release Validation Script**: Automated quality gate
  - `scripts/pre-release-check.sh` - Comprehensive 8-step validation
  - Blocks releases with quality issues (V-series, tests, coverage, docs)
  - Provides clear next-steps output when all checks pass
  - Integrates with existing release workflow
- **Shared Validation Utilities**: Eliminated code duplication
  - `reveal/rules/validation/utils.py` - Shared helper functions
  - `find_reveal_root()` extracted from V007, V009, V011
  - Reduces duplication, improves maintainability
- **`reveal://config` - Configuration Transparency**
  - **Self-inspection**: Show active configuration with full transparency
  - **Sources tracking**: Display environment variables, config files (project/user/system), and CLI overrides
  - **Precedence visualization**: Clear 7-level hierarchy from CLI flags to built-in defaults
  - **Metadata display**: Project root, working directory, file counts, no-config mode status
  - **Multiple formats**: Text output for humans, JSON for scripting (`--format json`)
  - **Debugging aid**: Troubleshoot configuration issues by seeing exactly what's loaded and from where
  - **Usage**: `reveal reveal://config` for text, `reveal reveal://config --format json` for scripting
  - **Documentation**: Integrated into `help://reveal` and `help://configuration`
  - **Test coverage**: 9 comprehensive tests, 100% pass rate, increases reveal.py coverage 45% → 82%

### Changed
- **V007 Code Quality**: Refactored for clarity and maintainability
  - Reduced check() method from 105 lines to 29 lines (73% reduction)
  - Extracted helper methods: `_get_canonical_version()`, `_check_project_files()`
  - Eliminated duplicate `_find_reveal_root()` code
  - Fixed blocking C902 error (function too long)
  - Improved from 10 quality issues down to 3
- **V009 Code Quality**: Refactored for zero complexity violations
  - Extracted helper methods: `_get_file_path_context()`, `_process_link()`, `_is_external_link()`
  - Reduced complexity: check() from 14 to <10, _extract_markdown_links() from 13 to <10
  - Improved from 2 issues to 0 issues (✅ completely clean)
  - Better separation of concerns: context setup, link extraction, link processing, validation
  - Uses `find_reveal_root()` from shared utils module
- **V011 Code Quality**: Refactored for clarity and maintainability
  - Extracted validation methods: `_validate_changelog()`, `_validate_roadmap_shipped()`, `_validate_roadmap_version()`
  - Added `_get_canonical_version()` helper method
  - Reduced complexity: check() from 27 to below threshold
  - Fixed all line length issues (E501)
  - Improved from 10 quality issues down to 0 (✅ completely clean)
  - Uses `find_reveal_root()` from shared utils module
- **V-Series Quality Summary**: 100% elimination of quality issues
  - Session 1 (magenta-paint-0101): V009 (5→2), V011 (10→0)
  - Session 2 (continuation): V009 (2→0) ✅
  - Final: V009 (0 issues), V011 (0 issues) = 0 total issues
  - All V-series rules now meet their own quality standards
  - All tests passing (1010/1010)
  - 74% code coverage maintained
- **ROADMAP.md**: Aligned with implementation reality
  - Moved `.reveal.yaml` config to v0.28.0 (where it's actually planned)
  - Clarified Python-first strategy with phased language rollout
  - Added v0.28.1-v0.28.5 incremental releases (one language each)
  - Documented architecture:// adapter for v0.29.0
  - Deferred Intent Lenses to v0.30.0 for strategic focus
- **Test Suite**: Updated for shared utilities
  - All validation tests now use `find_reveal_root()` from utils
  - New test: `test_find_reveal_root_utility()` validates shared function
  - Removed obsolete `test_all_rules_have_find_reveal_root()`
- **Planning Documentation**: Reorganized and indexed
  - Updated `internal-docs/planning/README.md` with Intent Lenses reference
  - Added "Future Ideas (Exploration)" section
  - Clear separation of active vs. reference documents
- **README**: Updated with imports:// adapter and examples
  - Added imports:// to URI adapters section with usage examples
  - Updated adapter count from 8 to 9 built-in adapters
  - Updated rule count from 31 to 33 rules (V009, V011 added)
- **Import Extractors - Tree-Sitter Architectural Refactor**: Achieved full consistency
  - **JavaScript/TypeScript extractor**: Replaced regex parsing with tree-sitter nodes (`import_statement`, `call_expression`)
    - Handles ES6 imports, CommonJS require(), dynamic import()
    - Coverage: 88%, all 11 tests passing
  - **Go extractor**: Replaced regex parsing with tree-sitter nodes (`import_spec`)
    - Unified handling for single/grouped/aliased/dot/blank imports
    - Coverage: 90%, all 7 tests passing
  - **Rust extractor**: Replaced regex parsing with tree-sitter nodes (`use_declaration`)
    - Cleaner handling of nested/glob/aliased use statements
    - Coverage: 91%, all 10 tests passing
  - **Python extractor**: Already using tree-sitter (completed in prior session)
    - Coverage: 76%, all 23 tests passing
  - **Architectural consistency achieved**: All import extractors now use TreeSitterAnalyzer
  - **Improved fault tolerance**: Tree-sitter creates partial trees for broken code (better than ast.parse())
  - **Documentation**: Added "Architectural Evolution" section to IMPORTS_IMPLEMENTATION_PLAN.md
  - **Total test coverage**: 51/51 import tests passing (100%), 1086/1086 overall tests passing

### Fixed
- **imports:// Relative Path Resolution**: Fixed URL parsing to support both relative and absolute paths
  - `imports://relative/path` now correctly interprets as relative path (not absolute `/relative/path`)
  - URL netloc component is now combined with path for proper resolution
  - Both `imports:///absolute/path` (triple slash) and `imports://relative/path` (double slash) work correctly
- **Test Expectations**: Updated test_syntax_error_handling for improved tree-sitter behavior
  - Old behavior (ast.parse): Crash on syntax errors, return 0 detections
  - New behavior (tree-sitter): Extract valid imports from broken code, return detections
  - Test now validates improved fault tolerance instead of crash-and-give-up behavior

### Documentation
- Established architectural boundaries and quality standards
- Defined diligent path for reveal development and maintenance
- Created comprehensive contributor guidelines
- Validated documentation coherence across all planning docs
- Reconciled roadmap with implementation plans
- Created 6-month practical strategy (v0.28-v0.30)

## [0.27.1] - 2025-12-31

### Changed
- **Code Quality Improvements**: Extensive refactoring for better maintainability
  - Broke down large functions (100-300 lines) into focused helpers (10-50 lines)
  - Improved Single Responsibility Principle adherence
  - Reduced cyclomatic complexity for better testability
  - Files refactored: help.py, parser.py, formatting.py, main.py, L003.py
  - 754 insertions, 366 deletions (function extraction, no logic changes)

### Technical
- 988/988 tests passing (100% pass rate maintained)
- 74% code coverage maintained
- Zero functional changes - pure internal improvements
- Session: ancient-satellite-1231

## [0.27.0] - 2025-12-31

### Added
- **reveal:// Element Extraction**: Extract specific code elements from reveal's own source
  - `reveal reveal://rules/links/L001.py _extract_anchors_from_markdown` extracts function
  - `reveal reveal://analyzers/markdown.py MarkdownAnalyzer` extracts class
  - Works with any file type in reveal's codebase (Python, Markdown, etc.)
  - Self-referential: Can extract reveal's own code using reveal
  - Added 8 new tests for element extraction and component filtering

### Documentation
- Updated `reveal help://reveal` with element extraction examples and workflow
- Added element extraction section to COOL_TRICKS.md
- Added README examples for reveal:// element extraction

### Technical
- 988/988 tests passing (up from 773 in v0.26.0)
- 74% code coverage (up from 67%)
- Sessions: wrathful-eclipse-1223, cloudy-flood-1231, ancient-satellite-1231

## [0.26.0] - 2025-12-23

### ✨ NEW: Link Validation Complete

**Anchor validation, improved root detection, and reveal:// enhancements!**

This release completes the link validation feature with anchor support, fixes dogfooding issues discovered while using reveal on itself, and improves development workflows.

### Added
- **L001 Anchor Validation**: Full support for heading anchor links in markdown
  - Extract headings from markdown files using GitHub Flavored Markdown slug algorithm
  - Validate anchor-only links (like `#heading` references)
  - Validate file+anchor links (like `file.md#heading` references)
  - Detects broken anchors and suggests valid alternatives
- **reveal:// Component Filtering**: Path-based filtering now works
  - `reveal reveal://analyzers` shows only analyzers (15 items)
  - `reveal reveal://adapters` shows only adapters (8 items)
  - `reveal reveal://rules` shows only rules (32 items)
- **Smart Root Detection**: Prefer git checkouts over installed packages
  - Search from CWD upward for reveal/ directory with pyproject.toml
  - Support `REVEAL_DEV_ROOT` environment variable for explicit override
  - Fixes confusing behavior where `reveal:// --check` found wrong root

### Fixed
- **Logging**: Added debug logging to 9 bare exception handlers (main.py, html.py, markdown.py, office/base.py)
- **MySQL Errors**: Improved pymysql missing dependency errors (fail-fast in `__init__`)
- **Version References**: Updated outdated v0.18.0 → v0.27 references in help text
- **reveal:// Rendering**: Renderer now handles partial structure dicts correctly

### Changed
- **Link Validation Tests**: Comprehensive test coverage for L001, L002, L003 rules (594 lines, 28 tests)
- **Documentation**: Updated README with link validation section and correct rule count (32 rules)
- **Roadmap**: Updated to reflect v0.25.0 shipped, v0.26 planning

### Technical
- 773/773 tests passing (100% pass rate)
- 67% code coverage maintained
- Zero regressions introduced
- Sessions: charcoal-dye-1223, garnet-dye-1223


---

## Links

- **GitHub**: https://github.com/Semantic-Infrastructure-Lab/reveal
- **PyPI**: https://pypi.org/project/reveal-cli/
- **Issues**: https://github.com/Semantic-Infrastructure-Lab/reveal/issues
