# Migrating to reveal 1.0

Every spelling below exits 2 at 1.0 and names its replacement, so a script that still uses one fails with the answer to this table in its error. The table is generated from the retirement table (`python scripts/retirement_table.py --format markdown`); `tests/test_migration_doc_back2718.py` keeps this file equal to it.

| Old spelling | Use instead | Stage |
|---|---|---|
| `--adapters` | `reveal help://adapters (per-adapter detail: reveal help://schemas/all)` | error |
| `--discover` | `reveal help://schemas/all` | error |
| `--languages` | `reveal help://languages` | error |
| `--list-supported` | `reveal help://languages` | error |
| `--language-info` | `reveal help://languages/LANG` | error |
| `--rules` | `reveal help://rules` | error |
| `--explain` | `reveal help://rules/CODE` | error |
| `--profiles` | `reveal help://profiles` | error |
| `--schema` | `reveal help://output` | error |
| `--list-schemas` | `reveal help://schema` | error |
| `--explain-file` | `reveal help://capabilities/PATH` | error |
| `--capabilities` | `reveal help://capabilities/PATH` | error |
| `--help-all` | `reveal help://flags` | error |
| `--rules --all` | `reveal help://rules --where internal=true (the internal rules --all added) and reveal help://rules` | error |
| `--adapters --all` | `reveal help://adapters --where internal=true (the internal adapter --all added) and reveal help://adapters` | error |
| `--discover --all` | `reveal help://schemas/reveal (the internal adapter --all added) and reveal help://schemas/all` | error |
| `--format typed` | `--typed --format json, the same answer` | error |
| `--output typed=PATH` | `--typed --format json > PATH, the same answer` | error |
| `ast --head` | `--limit N` | error |
| `ast --tail` | `a descending --sort with --limit N (the last N rows have no spelling of their own)` | error |
| `ast --range` | `--offset START-1 --limit END-START+1` | error |
| `markdown --head` | `--limit N` | error |
| `markdown --tail` | `a descending --sort with --limit N (the last N rows have no spelling of their own)` | error |
| `markdown --range` | `--offset START-1 --limit END-START+1` | error |
| `metrics --head` | `--limit N` | error |
| `metrics --tail` | `a descending --sort with --limit N (the last N rows have no spelling of their own)` | error |
| `metrics --range` | `--offset START-1 --limit END-START+1` | error |
| `json --head` | `--limit N` | error |
| `json --tail` | `a descending --sort with --limit N (the last N rows have no spelling of their own)` | error |
| `json --range` | `--offset START-1 --limit END-START+1` | error |
| `json --check` | `reveal check <path> to check files (the flag never changed a json:// answer)` | error |
| `json --lint` | `reveal check <path> to check files (the flag never changed a json:// answer)` | error |
| `git --head` | `--limit N (on a file at a ref, with --detail raw)` | error |
| `git --tail` | `a descending --sort with --limit N (the last N rows have no spelling of their own)` | error |
| `git --range` | `--offset START-1 --limit END-START+1 (on a file at a ref, with --detail raw)` | error |
| `git --check` | `reveal check <path> to check files (the flag never changed a git:// answer)` | error |
| `git --lint` | `reveal check <path> to check files (the flag never changed a git:// answer)` | error |
| `xlsx --check` | `reveal check <path> to check files (the flag never changed a xlsx:// answer)` | error |
| `xlsx --lint` | `reveal check <path> to check files (the flag never changed a xlsx:// answer)` | error |
| `env --check` | `reveal check <path> to check files (the flag never changed a env:// answer)` | error |
| `env --lint` | `reveal check <path> to check files (the flag never changed a env:// answer)` | error |
| `calls --head` | `--limit N on a ranking (--sort=-callers --limit N); --depth N on a callers or callees walk` | error |
| `calls --tail` | `a descending --sort with --limit N on a ranking (the last N rows have no spelling of their own)` | error |
| `calls --range` | `--limit N on a ranking (calls has no offset)` | error |
| `claude --head` | `--limit N` | error |
| `claude --tail` | `a descending --sort with --limit N (the last N rows have no spelling of their own)` | error |
| `claude --range` | `--offset START-1 --limit END-START+1` | error |
| `claude --type` | `--where tool==TYPE on the workflow view` | error |
| `claude --name` | `--match TEXT on the workflow view and history; --where session~=TEXT on the session list` | error |
| `claude --search` | `--match TEXT on the workflow view and history; --where session~=TEXT on the session list` | error |
| `claude --check` | `reveal check <path> to check files (the flag never changed a claude:// answer)` | error |
| `claude --lint` | `reveal check <path> to check files (the flag never changed a claude:// answer)` | error |
| `codex --head` | `--limit N` | error |
| `codex --range` | `--offset START-1 --limit END-START+1` | error |
| `codex --tail` | `--offset TOTAL-N --limit N (the last N rows have no spelling of their own)` | error |
| `codex --check` | `reveal check <path> to check files (the flag never changed a codex:// answer)` | error |
| `codex --lint` | `reveal check <path> to check files (the flag never changed a codex:// answer)` | error |
| `imports --head` | `--limit N on a ranking or the entrypoints` | error |
| `imports --tail` | `a descending --sort with --limit N (the last N rows have no spelling of their own)` | error |
| `imports --range` | `--limit N on a ranking (imports has no offset)` | error |
| `pack --head` | `--budget N, which sizes the pack (it has no row slice)` | error |
| `pack --tail` | `--budget N, which sizes the pack (it has no row slice)` | error |
| `pack --range` | `--budget N, which sizes the pack (it has no row slice)` | error |
| `patches --head` | `--limit N` | error |
| `patches --tail` | `--limit N, which keeps the first N groups (the groups are ranked)` | error |
| `patches --range` | `--limit N, which caps the groups (patches has no offset)` | error |
| `reveal_query` | `reveal_run([URI]), the same URI as its one word (reveal_run(['help://quick'])); provenance=True is '--format', 'json', '--provenance'` | error |
| `reveal_trace` | `reveal_run(['calls', PATH, '--callees', 'FUNC', '--depth', 'N', '--detail', 'full'])` | error |
| `reveal_review` | `reveal_run(['check', PATH, '--select', RULES]) for a path, reveal_run(['check', '--changed', RANGE]) for a git range, and reveal_run(['diff', 'git://A/.', 'git://B/.']) for the structural diff` | error |
| `check --rules` | `reveal help://rules` | error |
| `check --explain` | `reveal help://rules/CODE` | error |
| `check --config` | `REVEAL_CONFIG=FILE reveal check` | error |
| `reveal:// --head` | `--max-items N, which cuts each list` | error |
| `reveal:// --tail` | `--max-items N, which keeps the first N of each list (the last N rows have no spelling of their own)` | error |
| `reveal:// --range` | `--max-items N, which keeps the first N of each list (reveal:// has no offset)` | error |
| `reveal scaffold` | `reveal dev new-adapter NAME (or new-analyzer/new-rule)` | error |
| `reveal architecture` | `reveal overview <path> [--against REF]` | error |
| `architecture://` | `reveal overview <path> [--against REF]` | error |
| `--deps` | `--inputs` | error |
| `--mutations` | `--outputs` | error |
| `--writes` | `--outputs` | error |
| `--calls` | `--callsites` | error |
| `code-element --outline` | `--view flow (its --depth is --nesting-depth); file and Markdown outlines remain --outline` | error |
| `--ifmap` | `--view flow --kind if (its --depth is --nesting-depth)` | error |
| `--loopmap` | `--view flow --kind loop (its --depth is --nesting-depth)` | error |
| `--catchmap` | `--view flow --kind try (its --depth is --nesting-depth)` | error |
| `--returns` | `--view exits` | error |
| `--sideeffects` | `--view effects` | error |
| `--fanout` | `--view effects --in-loops (its --depth is --nesting-depth)` | error |
| `--statewrites` | `--view effects --state` | error |
| `--flowto` | `--view exits for static exit sites; the former reachability verdict is retired` | error |
| `--boundary` | `--view boundary` | error |
| `--effects` | `--view effects (with --in-loops its --depth is --nesting-depth)` | error |
| `--flow` | `--view flow; selectors are --kind if\|loop\|try, repeated to combine; its --depth is --nesting-depth` | error |
| `--exits` | `--view exits` | error |
| `--search` | `--name PATTERN (regex)` | error |
| `file --check/--lint` | `reveal check <path>` | error |
| `--stdin --batch` | `reveal --stdin --format json (one batch document for every line)` | error |
| `--also-json PATH` | `--output json=PATH` | error |
| `--verbose` | `--detail full` | error |
| `--no-breadcrumbs` | `--breadcrumbs off` | error |
| `--no-fallback` | `--fallback off` | error |
| `--no-group` | `--group off` | error |
| `--no-snippets` | `--snippets off` | error |
| `--no-gitignore` | `--respect-gitignore off` | error |
| `reveal review` | `reveal check --changed RANGE (rules) and reveal diff git://A/. git://B/. (structure); a directory: reveal check DIR` | error |
| `reveal health on a code path` | `reveal check <path>; health keeps ssl://, domain://, mysql://, sqlite:// and nginx .conf targets` | error |
| `help:// TOPIC` | `help://TOPIC` | error |
| `help ?search=TEXT (--search TEXT)` | `--match TEXT` | error |
| `help ?top=N (--top N)` | `--limit N; 0 is uncapped` | error |
| `help://search/TERM` | `reveal help://search --match TERM` | error |
| `reveal://FILE ELEMENT` | `reveal PATH ELEMENT on that source file (reveal reveal://FILE names its path)` | error |
| `diff://LEFT:RIGHT ELEMENT` | `diff://LEFT:RIGHT/ELEMENT` | error |
| `reveal trace` | `reveal calls <path> --callees FUNC --depth N --detail full (resolves across the project)` | error |
| `trace://` | `reveal calls <path> --callees FUNC --depth N --detail full (resolves across the project)` | error |
| `calls ?root= (--root)` | `--callees FUNC --depth N, the same walk` | error |
| `calls ?target= (--target)` | `--callers FUNC, the same answer` | error |
| `calls ?rank=callers (--rank callers)` | `--sort=-callers` | error |
| `calls ?top=N (--top N)` | `--limit N; 0 is uncapped` | error |
| `calls ?type=KIND (--type KIND)` | `--callers NAME for one function (uncalled was removed; D8)` | error |
| `calls valueless --detail (?detail, --detail true)` | `--detail full, the same answer` | error |
| `calls --detail false (?detail=false)` | `--detail normal, the same answer` | error |
| `imports ?rank=fan-in (--rank fan-in)` | `--sort=-fan-in` | error |
| `imports ?top=N (--top N)` | `--limit N; 0 is uncapped` | error |
| `imports ?verbose (--verbose)` | `--detail full; JSON keeps "verbose": true` | error |
| `imports ?max_files=N (--max-files N)` | `--scan-limit N, the same input budget` | error |
| `git ?verbose (--verbose)` | `--detail full` | error |
| `git ?type=VIEW` | `--view VIEW, the same answer` | error |
| `git ?no_merges (--no-merges)` | `--merges off` | error |
| `git ?raw=1` | `--detail raw, the historical file text` | error |
| `git ?ignore=SHAS\|off (--ignore)` | `--ignore-commits SHAS; ignore=off is --auto-ignore off, the same answer` | error |
| `git --view log (?type=log)` | `--view history, the same answer` | error |
| `git --detail summary` | `--detail normal, the same answer` | error |
| `git --detail true (detail=True)` | `--detail full, the same answer` | error |
| `git --detail false (detail=False)` | `--detail normal, the same answer` | error |
| `pack ?verbose (--verbose)` | `--detail full; JSON keeps "verbose": true` | error |
| `pack ?since=REF (--since REF)` | `--against REF` | error |
| `overview ?verbose (--verbose)` | `--all, the same uncapped map` | error |
| `overview ?top=N (--top N)` | `--limit N, which caps each map section; 0 is uncapped` | error |
| `overview ?no_imports (--no-imports)` | `--imports off` | error |
| `patches ?group=MODE (--group MODE)` | `--view MODE` | error |
| `the pressure report ?top=N (--top N)` | `--limit N; 0 is uncapped` | error |
| `the pressure report ?tests=PATHS (--tests PATHS)` | `--test-paths PATHS` | error |
| `patches --no-suppress` | `--suppress off` | error |
| `the pressure report ?min_patches=N (--min-patches N)` | `--where 'patches>=N'` | error |
| `the pressure report ?min_categories=N (--min-categories N)` | `--where 'categories>=N'` | error |
| `json ?schema (first bare selector)` | `--view schema` | error |
| `json ?flatten (first bare selector)` | `--view flatten` | error |
| `json ?gron (first bare selector)` | `--view flatten` | error |
| `json ?type (first bare selector)` | `--view type` | error |
| `json ?keys (first bare selector)` | `--view keys` | error |
| `json ?length (first bare selector)` | `--view length` | error |
| `json ?data-only (with ?gron or ?flatten)` | `--view flatten --detail raw, the same lines inside the JSON envelope` | error |
| `sqlite --check (?check)` | `--view health` | error |
| `xlsx ?range=RANGE` | `--cells RANGE` | error |
| `xlsx ?search=TEXT` | `--match TEXT` | error |
| `env:// show_secrets` | `reveal env NAME, which shows a sensitive value as *** (secret values are redacted on every output; no control discloses them)` | error |
| `contracts ?impls=N (--impls N)` | `--implementations-limit N` | error |
| `contracts --no-implementations` | `--implementations off` | error |
| `surface ?type=KIND (--type KIND)` | `--kind KIND` | error |
| `surface ?source_only (--source-only)` | `--tests exclude` | error |
| `surface ?by=dir (--by dir)` | `--view dir` | error |
| `surface ?depth=N (--depth N)` | `--dir-depth N` | error |
| `surface ?top=N (--top N)` | `--limit N, which caps each category in JSON and text; 0 is uncapped` | error |
| `metrics ?hotspots (--hotspots)` | `--view hotspots: the ranked files are the rows; hotspots false is the default, so omit it` | error |
| `metrics ?top=N (--top N)` | `--limit N in --view hotspots; 0 is uncapped` | error |
| `metrics ?min_lines=N (--min-lines N)` | `--where 'lines>=N'` | error |
| `metrics ?max_lines=N (--max-lines N)` | `--where 'lines<=N'` | error |
| `metrics ?min_functions=N (--min-functions N)` | `--where 'functions>=N'` | error |
| `metrics ?min_complexity=N (--min-complexity N)` | `--where 'avg_complexity>=N', the file average` | error |
| `metrics ?max_complexity=N (--max-complexity N)` | `--where 'avg_complexity<=N', the file average` | error |
| `metrics field quality.check_issues` | `--where 'quality.local_check_issues OP N', the same count` | error |
| `metrics field quality.long_functions` | `--where 'quality.long_functions_count OP N', the same count` | error |
| `metrics field quality.deep_nesting` | `--where 'quality.deep_nesting_count OP N', the same count` | error |
| `metrics --no-churn` | `--churn off` | error |
| `metrics ?no_merges (--no-merges)` | `--merges off` | error |
| `metrics ?summary_only (--summary-only)` | `--detail summary` | error |
| `calls ?modules (--modules)` | `reveal imports <path> --importers --scope path, the same import edges as each module's importers` | error |
| `calls ?external (--external)` | `reveal imports <path> --importers (--scope root, the default), importers from the whole project root` | error |
| `calls ?uncalled (--uncalled)` | `--callers NAME for one function, or the language's own dead-code tool (vulture, knip, staticcheck/deadcode, rustc dead_code, Roslyn IDE0051, Periphery, Psalm)` | error |
| `claude ?summary` | `claude://session/NAME --detail summary on the session overview; on a session sub-resource summary answered the overview analytics, and --detail summary there exits 2` | error |
| `claude ?search` | `claude://session/NAME --match TEXT on the session overview for the session-wide search, or --match TEXT on sessions, history and search; on a session sub-resource --match filters that view or exits 2` | error |
| `claude ?contains` | `--match TEXT on /messages for narrative text, or with --tools/--errors for tool-result text; where --match is unsupported the request exits 2` | error |
| `claude ?filter` | `sessions --where session~=TEXT, a case-insensitive session-name substring` | error |
| `claude ?tail` | `--view messages --sort=-message_index --limit N selects latest-first; the legacy slice stays chronological, zero is empty and negative counts retain all turns; canonical limit=0 is uncapped` | error |
| `claude ?last` | `--view messages --sort=-message_index --limit N selects latest-first; the legacy slice stays chronological, bare last or zero selects one; canonical limit=0 is uncapped` | error |
| `claude ?full` | `--detail full on a supported expanding view; unsupported views reject` | error |
| `claude ?raw` | `--view messages or --view prompts with --detail raw; canonical raw also expands the text display` | error |
| `claude ?tokens (--tokens)` | `--view tokens, the same answer` | error |
| `claude ?timeline (--timeline)` | `--view timeline, the same answer` | error |
| `claude ?digest (--digest)` | `--view digest, the same answer` | error |
| `codex ?filter=TEXT` | `--where 'session~=TEXT', the same title or first-message substring` | error |
| `codex ?search=TEXT` | `--match TEXT, the same content search, whose JSON query is a list of terms; repeated terms AND per session` | error |
| `codex ?full` | `--detail full` | error |
| `codex ?last` | `--view last` | error |
| `codex ?tokens` | `--view tokens` | error |
| `codex ?goal` | `--view goal` | error |
| `ast://?calls=` | `reveal calls <path> --callers NAME, or --grep 'PATTERN' for a pattern` | error |
| `ast ?type=KIND (--type KIND, or the where field type)` | `--kind KIND, or the where field kind (--where 'kind!=KIND'), the same element kind` | error |
| `ast ?show=VIEW (--show VIEW)` | `--view VIEW, the same answer (dict-heatmap or dict-schemas; the calls view retired to reveal calls)` | error |
| `ast ?depth OP N (bare, or the where field depth)` | `--where 'nesting_depth OP N', the same nesting-depth filter` | error |
| `markdown ?body-contains=TEXT (--body-contains TEXT)` | `--match TEXT, the same body match; repeats AND` | error |
| `markdown ?fields=A,B` | `--columns A,B, the same frontmatter columns` | error |
| `markdown ?link-graph (--link-graph)` | `--view links, the same link graph` | error |
| `markdown ?lint (--lint)` | `--view lint, the same front-matter queue` | error |
| `markdown ?aggregate=FIELD (--aggregate FIELD)` | `--view aggregate --field FIELD, the same frequency table` | error |
| `ast://?callee_of=` | `reveal calls <path> --callees NAME` | error |
| `ast ?show=calls (--show calls)` | `reveal calls <path> --callers NAME or --callees NAME, or --grep 'PATTERN'` | error |
| `ast ?view=calls (--view calls)` | `reveal calls <path> --callers NAME or --callees NAME, or --grep 'PATTERN'` | error |
| `stats://` | `reveal metrics <path> (the same figures; exits 3 on a partial scan)` | error |
| `reveal hotspots` | `reveal metrics <path> --view hotspots [--fail-on findings] (files) and reveal ast <path> --where 'complexity>=10' --sort=-complexity --limit 10 (functions); has_test_hint, an unmeasured test-name heuristic, has no replacement field (use a coverage tool)` | error |
| `hotspots://` | `reveal metrics <path> --view hotspots (files) and reveal ast <path> --where 'complexity>=10' --sort=-complexity --limit 10 (functions); has_test_hint, an unmeasured test-name heuristic, has no replacement field (use a coverage tool)` | error |
| `reveal testability` | `reveal patches <path> --view pressure (the same answer)` | error |
| `testability://` | `reveal patches <path> --view pressure (the same answer)` | error |
| `classify://` | `reveal metrics <path> --view provenance (the same figures; exits 3 on a partial scan)` | error |
| `depends://` | `reveal imports <path> --importers (one file: --importers FILE; exits 3 on a partial scan)` | error |
| `reveal deps` | `reveal imports <path> --external, --circular or --unused` | error |
| `deps://` | `reveal imports <path> --external, --circular or --unused` | error |
| `api.element(PATH, NAME, element_type=KIND)` | `api.element(PATH, NAME), which names the element as reveal PATH NAME does (Class.method for a method)` | error |
| `python://` | `python -m site (sys.path), python -m pip list or python -m pip show NAME (packages); no reveal scheme replaces it` | error |
| `ast bare ?match (a shared control name)` | `--where 'match OP VALUE', the same field filter` | error |
| `ast bare ?detail (a shared control name)` | `--where 'detail OP VALUE', the same field filter` | error |
| `ast bare ?tests (a shared control name)` | `--where 'tests OP VALUE', the same field filter` | error |
| `ast bare ?since (a shared control name)` | `--where 'since OP VALUE', the same field filter` | error |
| `ast bare ?until (a shared control name)` | `--where 'until OP VALUE', the same field filter` | error |
| `ast bare ?against (a shared control name)` | `--where 'against OP VALUE', the same field filter` | error |
| `ast bare ?exclude (a shared control name)` | `--where 'exclude OP VALUE', the same field filter` | error |
| `json bare ?match (a shared control name)` | `--where 'match OP VALUE', the same field filter` | error |
| `json bare ?kind (a shared control name)` | `--where 'kind OP VALUE', the same field filter` | error |
| `json bare ?depth (a shared control name)` | `--where 'depth OP VALUE', the same field filter` | error |
| `json bare ?tests (a shared control name)` | `--where 'tests OP VALUE', the same field filter` | error |
| `json bare ?since (a shared control name)` | `--where 'since OP VALUE', the same field filter` | error |
| `json bare ?until (a shared control name)` | `--where 'until OP VALUE', the same field filter` | error |
| `json bare ?against (a shared control name)` | `--where 'against OP VALUE', the same field filter` | error |
| `json bare ?exclude (a shared control name)` | `--where 'exclude OP VALUE', the same field filter` | error |
| `markdown bare ?detail (a shared control name)` | `--where 'detail OP VALUE', the same field filter` | error |
| `markdown bare ?kind (a shared control name)` | `--where 'kind OP VALUE', the same field filter` | error |
| `markdown bare ?depth (a shared control name)` | `--where 'depth OP VALUE', the same field filter` | error |
| `markdown bare ?tests (a shared control name)` | `--where 'tests OP VALUE', the same field filter` | error |
| `markdown bare ?since (a shared control name)` | `--where 'since OP VALUE', the same field filter` | error |
| `markdown bare ?until (a shared control name)` | `--where 'until OP VALUE', the same field filter` | error |
| `markdown bare ?against (a shared control name)` | `--where 'against OP VALUE', the same field filter` | error |
| `markdown bare ?exclude (a shared control name)` | `--where 'exclude OP VALUE', the same field filter` | error |
| `ast://PATH` | `reveal ast PATH` | error |
| `ast://PATH?where=V` | `reveal ast PATH --where V` | error |
| `ast://PATH?kind=V` | `reveal ast PATH --kind V` | error |
| `ast://PATH?view=V` | `reveal ast PATH --view V` | error |
| `ast://PATH?builtins=true` | `reveal ast PATH --builtins` | error |
| `ast://PATH?reveal-type=V` | `reveal ast PATH --reveal-type V` | error |
| `ast://PATH?sort=V` | `reveal ast PATH --sort V` | error |
| `ast://PATH?limit=V` | `reveal ast PATH --limit V` | error |
| `ast://PATH?offset=V` | `reveal ast PATH --offset V` | error |
| `calls://PATH` | `reveal calls PATH` | error |
| `calls://PATH?callers=V` | `reveal calls PATH --callers V` | error |
| `calls://PATH?callees=V` | `reveal calls PATH --callees V` | error |
| `calls://PATH?root=V` | `--callees FUNC --depth N, the same walk` | error |
| `calls://PATH?depth=V` | `reveal calls PATH --depth V` | error |
| `calls://PATH?detail=V` | `reveal calls PATH --detail V` | error |
| `calls://PATH?sort=V` | `reveal calls PATH --sort V` | error |
| `calls://PATH?limit=V` | `reveal calls PATH --limit V` | error |
| `calls://PATH?modules=true` | `reveal imports <path> --importers --scope path, the same import edges as each module's importers` | error |
| `calls://PATH?external=true` | `reveal imports <path> --importers (--scope root, the default), importers from the whole project root` | error |
| `calls://PATH?builtins=true` | `reveal calls PATH --builtins` | error |
| `calls://PATH?test-framework=true` | `reveal calls PATH --test-framework` | error |
| `calls://PATH?tests=V` | `reveal calls PATH --tests V` | error |
| `calls://PATH?format=V` | `reveal calls PATH --format V` | error |
| `calls://PATH?exclude=V` | `reveal calls PATH --exclude V` | error |
| `claude://RESOURCE?summary=V` | `claude://session/NAME --detail summary on the session overview; on a session sub-resource summary answered the overview analytics, and --detail summary there exits 2` | error |
| `claude://RESOURCE?errors=true` | `reveal claude://RESOURCE --errors` | error |
| `claude://RESOURCE?tools=V` | `reveal claude://RESOURCE --tools V` | error |
| `claude://RESOURCE?contains=V` | `--match TEXT on /messages for narrative text, or with --tools/--errors for tool-result text; where --match is unsupported the request exits 2` | error |
| `claude://RESOURCE?search=V` | `claude://session/NAME --match TEXT on the session overview for the session-wide search, or --match TEXT on sessions, history and search; on a session sub-resource --match filters that view or exits 2` | error |
| `claude://RESOURCE?since=V` | `reveal claude://RESOURCE --since V` | error |
| `claude://RESOURCE?until=V` | `reveal claude://RESOURCE --until V` | error |
| `claude://RESOURCE?word=true` | `reveal claude://RESOURCE --word` | error |
| `claude://RESOURCE?snippet=V` | `reveal claude://RESOURCE --snippet V` | error |
| `claude://RESOURCE?project=V` | `reveal claude://RESOURCE --project V` | error |
| `claude://RESOURCE?key=V` | `reveal claude://RESOURCE --key V` | error |
| `claude://RESOURCE?tail=V` | `--view messages --sort=-message_index --limit N selects latest-first; the legacy slice stays chronological, zero is empty and negative counts retain all turns; canonical limit=0 is uncapped` | error |
| `claude://RESOURCE?patches=V` | `reveal claude://RESOURCE --patches V` | error |
| `claude://RESOURCE?full=V` | `--detail full on a supported expanding view; unsupported views reject` | error |
| `claude://RESOURCE?raw=V` | `--view messages or --view prompts with --detail raw; canonical raw also expands the text display` | error |
| `claude://RESOURCE?limit=V` | `reveal claude://RESOURCE --limit V` | error |
| `claude://RESOURCE?offset=V` | `reveal claude://RESOURCE --offset V` | error |
| `claude://RESOURCE?sort=V` | `reveal claude://RESOURCE --sort V` | error |
| `claude://RESOURCE?where=V` | `reveal claude://RESOURCE --where V` | error |
| `claude://RESOURCE?detail=V` | `reveal claude://RESOURCE --detail V` | error |
| `claude://RESOURCE?view=V` | `reveal claude://RESOURCE --view V` | error |
| `claude://RESOURCE?match=V` | `reveal claude://RESOURCE --match V` | error |
| `codex://RESOURCE?where=V` | `reveal codex://RESOURCE --where V` | error |
| `codex://RESOURCE?search=V` | `--match TEXT, the same content search, whose JSON query is a list of terms; repeated terms AND per session` | error |
| `codex://RESOURCE?match=V` | `reveal codex://RESOURCE --match V` | error |
| `codex://RESOURCE?since=V` | `reveal codex://RESOURCE --since V` | error |
| `codex://RESOURCE?until=V` | `reveal codex://RESOURCE --until V` | error |
| `codex://RESOURCE?key=V` | `reveal codex://RESOURCE --key V` | error |
| `codex://RESOURCE?view=V` | `reveal codex://RESOURCE --view V` | error |
| `codex://RESOURCE?detail=V` | `reveal codex://RESOURCE --detail V` | error |
| `codex://RESOURCE?matches=V` | `reveal codex://RESOURCE --matches V` | error |
| `codex://RESOURCE?limit=V` | `reveal codex://RESOURCE --limit V` | error |
| `codex://RESOURCE?offset=V` | `reveal codex://RESOURCE --offset V` | error |
| `contracts://PATH` | `reveal contracts PATH` | error |
| `contracts://PATH?abstract_only=true` | `reveal contracts PATH --abstract-only` | error |
| `contracts://PATH?implementations=V` | `reveal contracts PATH --implementations V` | error |
| `contracts://PATH?implementations_limit=V` | `reveal contracts PATH --implementations-limit V` | error |
| `contracts://PATH?limit=V` | `reveal contracts PATH --limit V` | error |
| `contracts://PATH?exclude=V` | `reveal contracts PATH --exclude V` | error |
| `diff://RESOURCE?exclude=V` | `reveal diff://RESOURCE --exclude V` | error |
| `git://RESOURCE?view=V` | `reveal git://RESOURCE --view V` | error |
| `git://RESOURCE?where=V` | `reveal git://RESOURCE --where V` | error |
| `git://RESOURCE?detail=V` | `reveal git://RESOURCE --detail V` | error |
| `git://RESOURCE?merges=V` | `reveal git://RESOURCE --merges V` | error |
| `git://RESOURCE?sort=V` | `reveal git://RESOURCE --sort V` | error |
| `git://RESOURCE?limit=V` | `reveal git://RESOURCE --limit V` | error |
| `git://RESOURCE?scan-limit=V` | `reveal git://RESOURCE --scan-limit V` | error |
| `git://RESOURCE?offset=V` | `reveal git://RESOURCE --offset V` | error |
| `git://RESOURCE?context=V` | `reveal git://RESOURCE --context V` | error |
| `git://RESOURCE?ref=V` | `reveal git://RESOURCE --ref V` | error |
| `git://RESOURCE?element=V` | `reveal git://RESOURCE --element V` | error |
| `git://RESOURCE?bucket=V` | `reveal git://RESOURCE --bucket V` | error |
| `git://RESOURCE?ignore-commits=V` | `reveal git://RESOURCE --ignore-commits V` | error |
| `git://RESOURCE?auto-ignore=V` | `reveal git://RESOURCE --auto-ignore V` | error |
| `git://RESOURCE?since=V` | `reveal git://RESOURCE --since V` | error |
| `git://RESOURCE?until=V` | `reveal git://RESOURCE --until V` | error |
| `help://RESOURCE?match=V` | `reveal help://RESOURCE --match V` | error |
| `help://RESOURCE?limit=V` | `reveal help://RESOURCE --limit V` | error |
| `help://RESOURCE?where=V` | `reveal help://RESOURCE --where V` | error |
| `imports://PATH` | `reveal imports PATH` | error |
| `imports://PATH?unused=true` | `reveal imports PATH --unused` | error |
| `imports://PATH?circular=true` | `reveal imports PATH --circular` | error |
| `imports://PATH?violations=true` | `reveal imports PATH --violations` | error |
| `imports://PATH?sort=V` | `reveal imports PATH --sort V` | error |
| `imports://PATH?limit=V` | `reveal imports PATH --limit V` | error |
| `imports://PATH?entrypoints=true` | `reveal imports PATH --entrypoints` | error |
| `imports://PATH?components=true` | `reveal imports PATH --components` | error |
| `imports://PATH?external=true` | `reveal imports PATH --external` | error |
| `imports://PATH?detail=V` | `reveal imports PATH --detail V` | error |
| `imports://PATH?lazy=V` | `reveal imports PATH --lazy V` | error |
| `imports://PATH?scope=V` | `reveal imports PATH --scope V` | error |
| `imports://PATH?tests=V` | `reveal imports PATH --tests V` | error |
| `imports://PATH?root=V` | `reveal imports PATH --root V` | error |
| `imports://PATH?scan-limit=V` | `reveal imports PATH --scan-limit V` | error |
| `imports://PATH?importers=V` | `reveal imports PATH --importers V` | error |
| `imports://PATH?format=V` | `reveal imports PATH --format V` | error |
| `imports://PATH?exclude=V` | `reveal imports PATH --exclude V` | error |
| `json://RESOURCE?view=V` | `reveal json://RESOURCE --view V` | error |
| `json://RESOURCE?where=V` | `reveal json://RESOURCE --where V` | error |
| `json://RESOURCE?detail=V` | `reveal json://RESOURCE --detail V` | error |
| `json://RESOURCE?sort=V` | `reveal json://RESOURCE --sort V` | error |
| `json://RESOURCE?limit=V` | `reveal json://RESOURCE --limit V` | error |
| `json://RESOURCE?offset=V` | `reveal json://RESOURCE --offset V` | error |
| `json://RESOURCE?data-only=V` | `--view flatten --detail raw, the same lines inside the JSON envelope` | error |
| `markdown://PATH` | `reveal markdown PATH` | error |
| `markdown://PATH?where=V` | `reveal markdown PATH --where V` | error |
| `markdown://PATH?match=V` | `reveal markdown PATH --match V` | error |
| `markdown://PATH?view=V` | `reveal markdown PATH --view V` | error |
| `markdown://PATH?field=V` | `reveal markdown PATH --field V` | error |
| `markdown://PATH?backlinks=V` | `reveal markdown PATH --backlinks V` | error |
| `markdown://PATH?lint-fields=V` | `reveal markdown PATH --lint-fields V` | error |
| `markdown://PATH?columns=V` | `reveal markdown PATH --columns V` | error |
| `markdown://PATH?explain=true` | `reveal markdown PATH --explain` | error |
| `markdown://PATH?sort=V` | `reveal markdown PATH --sort V` | error |
| `markdown://PATH?limit=V` | `reveal markdown PATH --limit V` | error |
| `markdown://PATH?offset=V` | `reveal markdown PATH --offset V` | error |
| `metrics://PATH` | `reveal metrics PATH` | error |
| `metrics://PATH?view=V` | `reveal metrics PATH --view V` | error |
| `metrics://PATH?where=V` | `reveal metrics PATH --where V` | error |
| `metrics://PATH?hotspots=true` | `--view hotspots: the ranked files are the rows; hotspots false is the default, so omit it` | error |
| `metrics://PATH?top=V` | `--limit N in --view hotspots; 0 is uncapped` | error |
| `metrics://PATH?code-only=true` | `reveal metrics PATH --code-only` | error |
| `metrics://PATH?churn=V` | `reveal metrics PATH --churn V` | error |
| `metrics://PATH?since=V` | `reveal metrics PATH --since V` | error |
| `metrics://PATH?merges=V` | `reveal metrics PATH --merges V` | error |
| `metrics://PATH?tests=V` | `reveal metrics PATH --tests V` | error |
| `metrics://PATH?detail=V` | `reveal metrics PATH --detail V` | error |
| `metrics://PATH?sort=V` | `reveal metrics PATH --sort V` | error |
| `metrics://PATH?limit=V` | `reveal metrics PATH --limit V` | error |
| `metrics://PATH?offset=V` | `reveal metrics PATH --offset V` | error |
| `metrics://PATH?exclude=V` | `reveal metrics PATH --exclude V` | error |
| `metrics://PATH?respect_gitignore=V` | `reveal metrics PATH --respect-gitignore V` | error |
| `overview://PATH` | `reveal overview PATH` | error |
| `overview://PATH?limit=V` | `reveal overview PATH --limit V` | error |
| `overview://PATH?top=V` | `--limit N, which caps each map section; 0 is uncapped` | error |
| `overview://PATH?no_git=true` | `removed: use Git queries for history` | error |
| `overview://PATH?imports=V` | `reveal overview PATH --imports V` | error |
| `overview://PATH?tests=V` | `removed: use metrics or AST for test-filtered rankings` | error |
| `overview://PATH?all=true` | `reveal overview PATH --all` | error |
| `overview://PATH?against=V` | `reveal overview PATH --against V` | error |
| `overview://PATH?exclude=V` | `reveal overview PATH --exclude V` | error |
| `pack://PATH` | `reveal pack PATH` | error |
| `pack://PATH?budget=V` | `reveal pack PATH --budget V` | error |
| `pack://PATH?focus=V` | `reveal pack PATH --focus V` | error |
| `pack://PATH?against=V` | `reveal pack PATH --against V` | error |
| `pack://PATH?content=true` | `reveal pack PATH --content` | error |
| `pack://PATH?architecture=true` | `reveal pack PATH --architecture` | error |
| `pack://PATH?detail=V` | `reveal pack PATH --detail V` | error |
| `pack://PATH?exclude=V` | `reveal pack PATH --exclude V` | error |
| `patches://PATH` | `reveal patches PATH` | error |
| `patches://PATH?view=V` | `reveal patches PATH --view V` | error |
| `patches://PATH?limit=V` | `reveal patches PATH --limit V` | error |
| `patches://PATH?min=V` | `reveal patches PATH --min V` | error |
| `patches://PATH?target=V` | `reveal patches PATH --target V` | error |
| `patches://PATH?private=true` | `reveal patches PATH --private` | error |
| `patches://PATH?suppress=V` | `reveal patches PATH --suppress V` | error |
| `patches://PATH?where=V` | `reveal patches PATH --where V` | error |
| `patches://PATH?test-paths=V` | `reveal patches PATH --test-paths V` | error |
| `patches://PATH?include_unresolved=true` | `reveal patches PATH --include-unresolved` | error |
| `patches://PATH?exclude=V` | `reveal patches PATH --exclude V` | error |
| `sqlite://RESOURCE?view=V` | `reveal sqlite://RESOURCE --view V` | error |
| `surface://PATH` | `reveal surface PATH` | error |
| `surface://PATH?kind=V` | `reveal surface PATH --kind V` | error |
| `surface://PATH?tests=V` | `reveal surface PATH --tests V` | error |
| `surface://PATH?view=V` | `reveal surface PATH --view V` | error |
| `surface://PATH?dir-depth=V` | `reveal surface PATH --dir-depth V` | error |
| `surface://PATH?limit=V` | `reveal surface PATH --limit V` | error |
| `surface://PATH?top=V` | `--limit N, which caps each category in JSON and text; 0 is uncapped` | error |
| `surface://PATH?exclude=V` | `reveal surface PATH --exclude V` | error |
| `xlsx://RESOURCE?sheet=V` | `reveal xlsx://RESOURCE --sheet V` | error |
| `xlsx://RESOURCE?cells=V` | `reveal xlsx://RESOURCE --cells V` | error |
| `xlsx://RESOURCE?match=V` | `reveal xlsx://RESOURCE --match V` | error |
| `xlsx://RESOURCE?format=V` | `reveal xlsx://RESOURCE --format V` | error |
| `xlsx://RESOURCE?limit=V` | `reveal xlsx://RESOURCE --limit V` | error |
| `xlsx://RESOURCE?formulas=V` | `reveal xlsx://RESOURCE --formulas V` | error |
| `xlsx://RESOURCE?powerpivot=V` | `reveal xlsx://RESOURCE --powerpivot V` | error |
| `xlsx://RESOURCE?powerquery=V` | `reveal xlsx://RESOURCE --powerquery V` | error |
| `xlsx://RESOURCE?names=V` | `reveal xlsx://RESOURCE --names V` | error |
| `xlsx://RESOURCE?connections=V` | `reveal xlsx://RESOURCE --connections V` | error |

## Configuration files

- `rules.select` and `rules.disable`, there, in an override, in a profile or in `REVEAL_RULES_SELECT` and
  `REVEAL_RULES_DISABLE`, take any prefix `--select` takes (`B00`). A code no rule has (`b001`, a typo) was ignored in
  silence, exit 0; `reveal check` and `reveal metrics` exit 2 naming the file or variable.
- A profile's prefix no longer turns on `D002` or `L002`, which are off by default: name the full code, or set
  the rule's own `enabled: true`.
- A profile name that YAML does not read as text (`2024:`, `yes:`) makes any `check --profile` exit 2, a profile beside it
  included: quote it (`"2024":`).
- `reveal check --profile NAME` no longer runs a rule the config turns off (`rules.disable`, `rules.enabled: false`, or
  the rule's own `enabled: false`), so it can exit 0 where it exited 1; `--select CODE` still runs it. A code no rule
  has in `rules.disable` exits 2 there too.
- `rules.C905.MAX_DEPTH` is `max_depth` and `rules.R913.MAX_ARGS` is `max_args`; the old names exit 2 with the new one.
- `rules.CODE.severity` and `rules.CODE.enabled` work for every rule (`severity` stopped the check, `enabled` did
  nothing): a config that holds them now changes findings and the exit code.
- A rule setting of the wrong type, a negative number, or `CODE: false` exits 2 naming the file and key; it crashed the
  rule or the check, or was ignored. `CODE: false` does so whatever runs, the others when the rule runs. Use `rules.disable` to turn a rule off. `message` and `description` are ignored.
- A rule of your own must declare the settings a config may set: `settings = {'threshold': RuleSetting('integer', 10)}`
  (from `reveal.rules.base`). `get_threshold('threshold', 10)` alone no longer reads the config; the config's key gives
  a warning.
- `root` set to anything but `true` or `false` gave a warning; it exits 2. A project's `root: true` no longer counts
  when `REVEAL_CONFIG` or `REVEAL_NO_CONFIG` keeps that file from being read.
- `root = true` in `pyproject.toml` (`[tool.reveal]`) or in the `REVEAL_CONFIG` file sets the project root, as in
  `.reveal.yaml`; it did not. In a repository whose `sub/pyproject.toml` has it, `sub` is now the root of every command there:
  what `overrides` match from, and where `imports` and the cross-file rules resolve.
- In a project with neither `root: true` nor git, `overrides` and `ignore` patterns match from the folder of the topmost
  config file read, or without one in the tree (a user config, a `REVEAL_CONFIG` file kept elsewhere) from the directory
  named; they matched from each checked file's own folder, so `src/tests/**` matched nothing.
- `reveal check` (I003) enforces `architecture.layers` from `pyproject.toml`, the user config and the `REVEAL_CONFIG`
  file; it read `.reveal.yaml` only, so a check that exited 0 can report violations and exit 1.
- A layer's `paths`, `allow_imports` and `deny_imports` are path prefixes: `db`, `./db` and `db/**` are one folder, a module is
  named without its suffix (`store` for `store.py`), and a prefix ends at a folder (`api` is not `apiary/`). Any other glob
  (`db/*`), an absolute path or an empty string exits 2; before, it matched nothing and the check passed.
- `metrics --format json`: `meta.issue_count.rules`, `rule_count` and `rule_set_id` follow the config, so a project that
  disables, selects or turns on a file-local rule gets another `rule_set_id`; without such a setting it is unchanged.
- `imports --format json`: `edge_rule.root_source` is `declared`, not `reveal_yaml`, for a root a config file declares.
- `extends`, `include`, `imports`, `output`, `cache`, `adapters` and `plugins` never did anything; they and any
  misspelled key now give a warning.
- `help://rules/CODE --format json`: `rule.thresholds` is `rule.settings`, every setting of the rule with its default.
- `reveal://config --format json`: `active_config.adapters` is gone, since `adapters` is no setting. A set `REVEAL_FORMAT`
  is under `sources.other_env_vars`, not `sources.env_vars`. A config that does not load is listed, exit 0; the view exited 3.
- `reveal --disable-breadcrumbs` exits 3 on a user config it cannot parse, which it overwrote, or cannot write, where it said
  so and exited 0; so does `reveal offline --disable-update-check` when it cannot write. MCP's `reveal_run` refuses
  `--disable-breadcrumbs`.

## Options that did nothing

`reveal check` and `reveal health` took options that some of their answers never read; they printed "has no effect", or
nothing, and exited 0. Each now exits 2 naming what reads it.

- `check FILE` and `check --stdin` do not take `--exclude`, `-r` or `--respect-gitignore`: a hook that runs
  `reveal check -r "$FILE"` or `reveal check "$FILE" --exclude PATTERN` drops them. `check FILE` does not take `--limit`.
- `check --only-failures` and `check --advanced` were hidden and did nothing: drop them.
- `check --stdin` reads `--profile`, `--limit` and `--max-items`, which it ignored; a line that is a command exits 2.
  A line that is a command or a URI exits 2 under `--exit-zero` too, which made it 0. With `--format json` each refused line
  is an entry of `meta.errors`, and a list of only such lines prints a document; it printed nothing.
- `check --limit N` caps the files of `--format json`, `grep` and file sinks too. Without it they still hold every file.
- `check --profile-rules` prints text, for a directory: `--format json`, `--fail-on`, `--severity`, `--limit` and the
  other options of the report exit 2 beside it.
- `health` has no `--select` and no `--respect-gitignore`: `reveal check PATH --select RULES`.
- `health` JSON rows have no `scan_budget` (it was always null), and MCP `reveal_health` has no `select`.
- An empty `--ignore` exits 2, as an empty `--select` does: leave the option out.
- A blank value exits 2 on every command: `check . --changed "$RANGE"` with RANGE unset checked the whole tree, and
  `reveal a.py --grep "$TERM"` printed the outline. So does `--sort="-$FIELD"` with FIELD unset, which sorted nothing.
- A blank target exits 2 too: `reveal imports "$DIR"` with DIR unset read the current folder, and `reveal env "$NAME"` listed
  every variable. Leave the target out for the default. `reveal FILE "$NAME"` with NAME unset printed the outline. So does a blank `xlsx --powerquery`, `--powerpivot`, `--names` or
  `--connections`, which read as the bare option. In Python, `query("imports", "")` and `analyze("")` raise
  `RequestValidationError`; `""` was the current folder. So does `check("")`, which raised an `IsADirectoryError`.
- One setting given two values exits 2 naming both: `check --profile security --profile maintenance` kept the last.
  A repeated `--select` or `--ignore` adds up; the last one won.
- `reveal PATH` and `reveal://` refuse what they do not read too: `reveal a.py --select B001` printed the outline; it is
  `reveal check a.py --select B001`. In a list (`reveal --stdin`, `reveal @FILE`) each path is refused or answered as it is alone.
- `reveal --stdin --validate-schema NAME` reads `--select`, `--ignore`, `--ext` and `--format`; another option of the report
  (`--links`, `--limit 5`) was ignored and exits 2.
- `--show-ast`, `--decorator-stats`, `--agent-help` and the nginx reports `--extract`, `--check-conflicts`, `--check-acl`,
  `--diagnose` and `--cpanel-certs` print text only: `--format json` exits 2; they printed text. A `REVEAL_FORMAT=json` is
  noted, not refused.
- `reveal FILE --format grep`, in every view, prints one `path:line:text` row to a line of stdout and nothing else. The headings of
  `--links` (`  External (1):`) and `--code`, the `PATH:1-9 | NAME` header of an element read and the blank lines are gone; notices
  (a parse that recovered, a partial outline, an empty file) are on stderr; and a row that ran over several lines, such as a wrapped
  import, is one line. The rows that were there keep their order.
- New rows under `--format grep`: `--outline` and `--typed` printed the text tree and print the elements; `--scripts`, `--styles` and
  `--semantic` print `path:line:[external] a.js`; a `.csv` its columns and sample rows, an `.xml` its elements, and a short text
  file, or one of code with no definition in it, its lines. A file whose outline lists nothing prints no row: a Markdown file with no
  heading, a `.tfvars` or other HCL file with no block. A `.jsonl` prints its records, without the count of them.
  `--code --inline` prints every snippet, not ten. `--related` prints `a.md:4:b.md:EXISTS`, the line where the
  name stands (0: no line names it), where it printed `a.md:related:b.md:EXISTS`, with the documents that `--related-depth` reaches;
  `--related-flat` adds nothing to it. The overview of an `.html` page and its `--metadata` are at no line: they print no row, and a note on stderr.
- `--meta` prints text or JSON: `--format grep` exits 2, and so does `reveal DIR --meta --output json=PATH`, which wrote no file.
- `reveal DIR --type LANGUAGE --ext E` exits 2: give one of them. `--type typescript` lists `.mts` and `.cts` too, and every
  language reveal reads has a name (`--type cpp`). An element kind wins over an extension of the same name: `--type service`
  lists a .proto's services, and `--ext service` the files.
- `reveal FILE :0` and `:5-0` exit 2, with a view such as `--scope` too: lines are numbered from 1. The first printed the start of the
  file and the second the element at line 5. A bare `0` is a name.
- The MCP tools refuse an argument they do not read: `reveal_structure(FILE, ext=...)`, or one a tool does not declare.

## Filters (`--where`)

An operator means the same on `ast`, `git`, `json`, `markdown` and `metrics`. `reveal help://query` has the rules.

- `!=` and `!~` list every row that `=` and `~=` leave out, so also a row without the field: add `--kind function` to
  `ast --where 'complexity!=1'`. On a list field they leave out a row when any item matches.
- `*` is the one wildcard and covers the whole value: `name=an*` found Hanna on every noun but `ast`; write `name=*an*`. On
  `ast`, `?` and `[...]` are ordinary characters: use `~=` with a regular expression.
- Text is compared as text: `zip=123` does not find `"00123"`, and `answer=yes` finds the text `yes`.
- `>`, `<`, `>=` and `<=` take a number or a date; another bound (`name>m`, `complexity>nan`) exits 2. Dates compare by period:
  `created>2026-02` starts in March.
- A range between two numbers lists no text that is no number: `json --where v=1.0..2.0` listed the text `1.10.2`.
- git `date` and `timestamp` refuse a value of another kind under `=` and `!=` too: `date=abc`, `date!=abc`, `timestamp=abc` and
  `date=2026-02-31` answered, exit 0; they exit 2.
- `json --where FIELD` alone lists the rows that have the field, as on the other nouns; it exited 2.
- `markdown --format json` repeats a value as you typed it: `filters[].value` and `query.FIELD.value` are `"yes"` and `"5"`, not
  `true` and `5`.
- `ast --where 'return_type=str | None'` is that one type; `str|None`, without spaces, is two alternatives. A true/false field
  (`has_annotations`) takes `true`, `yes`, `1`, `false`, `no`, `0` and `null`; another value exits 2.
- `git --where hash=ID` takes 4 to 40 hexadecimal characters; another value (`hash=abc`, `hash=HEAD`) exits 2.
  `hash~=` searches all 40 characters of the id, not the 7 the list shows: tie a pattern to the start with `^`.
- `ast --kind trait` lists PHP's traits, and an interface only in Rust and Scala, which call it a trait; it listed every
  language's interfaces. Use `--kind interface` for those.
- `--sort` on a field that holds numbers and text warns `sort_mixed`, not `sort_failed`: the rows are sorted.

## JSON answers

- `reveal metrics DIR --view provenance --format json` and an element diff (`reveal diff a.py b.py/NAME --format json`)
  carry `meta` with a `warnings` and an `errors` list, as the other nouns' answers do; they had none when nothing was lost. The
  provenance view's `contract_version` is `1.1`, not `1.0`.
- So do the last answers that lacked it: `reveal --stdin --validate-schema NAME`, a `--validate-schema` naming no known
  schema, and the failed answers of `reveal xlsx FILE` (its views included) and `reveal metrics FILE`. Each said `1.0`.
  `.meta.warnings[]` runs on every answer but `reveal reveal:// --check`, reveal's check of itself. An adapter plugin that names no contract version gets the same.
- `NaN` and `Infinity` are `null`: `reveal json FILE --format json` printed the bare words for a `.json` file that holds them, and
  so did front matter with `.nan` or `.inf`, which a strict JSON parser refuses. Front matter with a date as a key,
  `!!binary` or `!!set` exited 3 with nothing printed; the date is ISO text, the binary its base64 text, the set a sorted list.
- A file outline (`reveal FILE --format json`, a `--stdin` list, `reveal.analyze`) has `type` `file_structure` for every file; it was
  the parser's name (`python`, `terraform`, `dynamichaskell`). Read `analyzer.language`, which was null for most files: `python`,
  `hcl`, `haskell`. With `--typed` the `type` is `typed_structure` for Python too. `analyzer.name` and `analyzer.explicit` are gone;
  `analyzer.type` says `explicit` or `fallback`.
- An outline's `structure` no longer repeats `contract_version`, `type`, `source`, `source_type`, `meta` and `error`. Read
  `meta.warnings`, `meta.confidence` and `meta.parse_mode`, not `structure.meta`, and `error`, not `structure.error`.
- A sheet of an `.xlsx` or `.ods` outline has its own name in `structure.sheets[].name`, and its size in `rows`, `cols` and, for
  `.xlsx`, `dimension` and `formulas` (`error` for a sheet that could not be read), the keys `reveal xlsx FILE` uses. The name was a
  sentence: `Data (A1:B2) - 2 rows, 2 cols`. Text is unchanged. `reveal ast FILE.xlsx` names its rows so too, in text as well.
- The other rows of an office outline (`.docx`, `.odt`, `.pptx`, `.odp`) had sentences for names too. Each has its plain `name`, and
  beside it `paragraphs` and `words` (`structure.overview[]`), `rows` and `cols` (`tables[]`), `format` and `size` in bytes
  (`media[]`: it was `a.png (PNG, 1.0 KB)`), or `number` and `shapes` (`slides[]`: it was `[1] Title, 3 shapes`). The rows of a
  `.docx`, `.xlsx` or `.pptx` say `line`, as the OpenDocument ones do; it was `line_start`.
- A `.pptx` slide's `number`, its `line` and its place in `structure.slides[]` are its place in the deck, and a slide the deck does not
  show is not listed. They followed the names of the file's parts, which a moved slide keeps.
- `reveal FILE NAME` for an office document's table, picture or `overview` row, and `reveal FILE @N` for any of its rows, exit 2: they
  have no lines of text. They answered a blank body with exit 0. `meta.extractable` lists a document's headings, not its tables.
- `reveal git FILE@REF --format json` follows both changes: `analyzer.language` is new, and `structure` had the same second envelope, with
  a temp file as its `source`. `structure._has_errors` is `meta.parse_recovered`: code or JSON that does not parse at the ref exits 3
  with that and an `analysis_incomplete` warning. An XML, `.csv` or office file that cannot be read exits 3 with the reason in
  `error`; a broken `.docx` or `.csv` exited 0 with it only in `structure.error`.
- The outline rows of a Dockerfile and of a `.json`, `.jsonl`, `.yaml`, `.toml`, `.ini` or `.proto` file say `line`, as every other
  outline's do; it was `line_start`, so `.structure.keys[].line_start` is now null without an error. An element read
  (`reveal FILE NAME --format json`) keeps `line_start`.
- An `.xml` outline's rows (`structure.children[]` and their `children`) have `name`, the tag, `line` and `line_end`. They had `tag` alone,
  so `--grep` named no element for a hit in an `.xml` file, `reveal FILE.xml @2` read line 1, and `--outline` printed `? (a.xml:?)`.
- `reveal FILE.xml --typed` and `reveal ast FILE.xml` give each element its tag as `name` and its own lines; `name` was empty and
  `line` 0. Elements at every depth are listed (in the `children` of a `--typed` node), so `stats.total` and `total_results` are
  higher: only the root's children were. The namespaces of an `.xml` file and the sample rows of a `.csv` or `.tsv` are no rows there:
  they had an empty `name` and `line` 0. The outline (`reveal FILE`) has them as before.
  A column of a `.csv` or `.tsv` is at the header's line there, `line` 1; it was 0.
- How deep a function's code nests is `nesting_depth` in every JSON answer: the `functions` rows of a file outline
  (`reveal FILE --format json`), the rows of `reveal ast`, `issues.deep_nesting` of `reveal metrics` and the two sides of a
  changed function in `reveal diff` (`diff.functions[].left` and `.right`). It was `depth`, and
  `jq 'select(.depth > 3)'` now selects nothing without an error: use `.nesting_depth`. `reveal ast --sort=-depth` exits 2 and
  names the new word, as `--where 'depth>3'` does; so does `--sort=type`, which is `kind`. The `depth` of a `--typed` node (its
  place in the tree) and of a `calls` walk keep their name.
  A function of Elixir, Haskell, SQL or Zig has no `nesting_depth`: it is not measured there, and its `depth` was 0 (Zig's outline had
  none) however deep the code nests. Nor has a Kotlin function recovered from a parse error (`recovered_from_error`), whose outline row
  has no `complexity` either; both were 0. `reveal check` C901 judges that function by the estimate `reveal ast` gives as its
  `complexity`, so it can report it; at 0 it never did. `reveal metrics` leaves it out of a file's `complexity`, as before.
- In `reveal diff A B --format json` a changed function's `complexity_before` or `complexity_after` is null when that side has no
  measure (such a Kotlin function, a label of a batch file), and `complexity_delta` is then null; they were 0 and the other side's
  number. So are `old`, `new` and `delta` in `changes.complexity`. In `jq` null is less than 0: write `(.complexity_delta // 0) < 0`.
- In `reveal metrics --format json`, the numbers `quality.long_functions` and `quality.deep_nesting` are
  `quality.long_functions_count` and `quality.deep_nesting_count` (`jq` reads null under the old names; `--where` and `--sort`
  exit 2 and name the new one, for `quality.check_issues` too, now `quality.local_check_issues`), and a row of `issues.long_functions` or `issues.deep_nesting` starts at `line_start`,
  which was `start_line`.
- `reveal metrics --view hotspots --format json` has no `hotspots[].issues`, a list of sentences: read `long_functions_count`,
  `deep_nesting_count`, `quality_score` and `details` (`complexity`, `commit_count`) of the same row.
- `reveal ast --format json` has no `show_mode`; it was always null.
- `reveal check --format json` has one shape for a file, a directory and a list on stdin: read `.files[].detections` and
  `.files[].total`. These old names now give null without an error:
  - for one file, the copy at the top: `.detections`, `.total`, `.file`, `.severity_counts`, `.low_count`, `.warning`, `.errors`. Read
    `.files[0]`; the loss of a file is `.status` with `.detail` or `.rule_errors`. `.scan_disclosures` is `.summary.scan_disclosures`.
  - for one file and for a list, `.files[].warning` and `.files[].errors`, which are `.files[].detail` and `.files[].rule_errors`.
  - for a directory, `.files[].issues`, which is `.files[].total`.
  - for a list, what each entry repeated of the run: `.files[].coverage`, `.scan_disclosures`, `.summary`, `.low_count` and `.meta`. Read
    the document's own `coverage`, `summary` and `meta`.
  - in a finding, `file_path` (the entry's `file`) and `category` (the letter of `rule_code`).
  - `meta.truncated`, `meta.total_available` and `meta.returned` of one file: read the `truncated` entry of `meta.warnings`. `total` counts
    every finding under `--max-items` too; for a file and a list it counted those shown.
- `summary.files_degraded` of one file that did not parse cleanly and had a rule crash is 0, not 1; `files_errored` counts it, as for a directory.
- `reveal check DIR` lists a file whose only trouble is a crashed rule, and `check --stdin` lists a file it could not read.
- `reveal FILE.md --validate-schema NAME --format json` follows that shape, and so does each of `.results[]` with `--stdin`: `source` is
  `file`; `status` is there only when the file was not validated in full (`error` with `detail`, where the reason was in `error`; `warning`
  with `rule_errors` for a crashed rule, which was `error`), so an invalid file is `select(.total > 0)`, not `select(.status == "invalid")`.
  The `--stdin` document's `source_type` is `stdin`; it was `runtime`. A schema that cannot run is an `invalid_request` in `meta.errors`,
  which was empty.
  `.results[].errors` of that document is `.results[].rule_errors`.
- A front matter validation exits as `reveal check` does: 3 when a rule crashed, a rule module did not load or a file
  could not be read, and 2 when the `--stdin` list names no file or a line of it is a URI or a command line. Each exited 1 (an invalid
  file still does), but a rule module that did not load exited 0.
- A line of `reveal --stdin --validate-schema NAME` that is missing, a directory or not Markdown is passed over with an `input_skipped`
  warning, as in `reveal check --stdin`: it was an `error` row that failed the run. The document's `summary` has `exit_code`,
  `total_issues` and `severity_counts` too.
- A `--stdin` list (`reveal --stdin`, `reveal check --stdin`, `--stdin --validate-schema NAME`) that names paths and reads none of them
  exits 2, with a top-level `error` in JSON: it exited 0, so a gate over a renamed file passed. One readable path decides the exit as
  before, and an empty list still exits 0 (2 with `--validate-schema`). In CI, `git diff --name-only --diff-filter=d` leaves deleted files out.
- `--grep PATTERN --format json` has one group per definition: hits in `A.run` and in `B.run`, or under two `### Fixed` headings,
  were one group, so `groups` is longer and `elements_matched` counts more. A hit in a struct, an interface, an enum or any other
  definition the outline lists has that `name` and `kind`, and one in no definition has null for both; it was given the function above it.
  A group's `line` is the line its definition starts on, null for the hits in none: two groups of one `name` differ in it.
  `--grep PATTERN --format grep` prints a file's hits in line order; they came group by group.
- An nginx server's `structure.servers[].port` is a number, `443`, or null; it was text, `"443 (SSL)"`, and the last `listen`'s when
  there were two. It is the first `listen`'s, and `ports` lists the number of each. `is_ssl` is true when a `listen` has the `ssl`
  option or is on port 443; it was also true for `listen 4430`, for a socket with `ssl` in its path and for a server that only names
  an `ssl_certificate`, and `--extract domains` listed those servers.
  The label in text and `--format grep` (`name [8081]`) is the first `listen` too; it said `[80]` for any port that starts with 80.
  A `servers`, `locations`, `upstreams` or `maps` row has `line_end`, the line of its `}`; a `maps` row's first line is `line`, as in
  the others, where it was `line_start`. A server's `name` and `domains` are its own block's; one on a single line was given
  the next server's. `reveal nginx.conf NAME` reads the server whose first `server_name` is NAME, whole; the start of a name
  matched too, and a server a few lines above the right one could be printed for it.
- The outline of an nginx config has a row for each `server`, `location`, `upstream` and `map` block, wherever its `{` stands: a block
  with its `{` on the next line, or inside another on one line, had none, and its locations had the `server` above. A location's
  `target` is its own, not a nested location's. `structure.main_directives`, `directives` and `events_directives` hold each directive
  up to its `;`: `events { worker_connections 1024; }` on one line gave the `http` block's directives as the events', and
  `server_tokens off; gzip on;` was one value. A template's `{{ name }}`, `{% if x %}` and `[% IF x %]` open no block.
  `--extract domains` prints host names alone: `"a.example"` without its quotes, `.a.example` as `a.example`, and no regular
  expression, `www.a.*` or placeholder (`${DOMAIN}.test`), which were printed as `ssl://` targets.
- A `.conf` file is read as nginx's for its blocks and directives, or for a folder named `nginx` on its path. One that holds only `http`,
  `events`, `stream` or `map` blocks was read as INI, so its outline was empty and `--global-audit` refused it; one of another kind that
  holds the words `listen ` or `upstream ` anywhere (redis, postgresql, php-fpm) was read as nginx's and now has an INI outline
  (`analyzer.language` is `ini`).
- `reveal nginx.conf --global-audit` exits 1 when a directive is missing (it exited 2, which means an invalid request), and 3 when the
  braces do not balance, for what is in which block is then a guess. A directive counts wherever nginx reads it: after
  another on its line, or with its value or the `{` of `http` on the next, it was called missing. A `.conf` file
  that is not an nginx config exits 2; it exited 1. Its JSON has `contract_version`, `source`, `source_type` and `meta`, as every
  answer has, and `findings[].severity` is `high`, `medium`, `low` or `info`; it was in capitals, so `.severity == "HIGH"` is now
  false without an error. `--validate-nginx-acme --format json` has the four envelope fields too; its exit codes did not move.
- `reveal FILE.md --links --format json`: a `tel:`, `ftp:`, `javascript:` or other scheme's link has `type` `other`, no `broken` and no `target`; it
  was `internal` and broken. `//host/path` is `external`, in HTML too, where it was `internal`. An HTML `mailto:` link's `type` is `email`,
  as in Markdown; it was `mailto`. Its `ftp:`, `javascript:` or other scheme's link is `other`, where it was `relative`; `tel:` stays
  `tel`. With `--broken-only`, a page's link to a missing file is `broken` also when the name begins with `http` or holds a colon.
- In `reveal json FILE --format json`, `value_type` is one JSON Schema word: `object`, `array`, `string`, `integer`, `number`,
  `boolean` or `null` (`1.0` is `number`). It was a sentence or a Python name (`Object[2 keys]`, `str`), so `.value_type == "str"` is now false
  without an error. The sentence is `value_summary`, its item types in the new words (`Array[string]`). `--view schema`
  writes the same words, in text too: `"string"`, not `"str"`. There an array of objects, or of items that differ, is a list
  with its first item's schema: `"users": [{"id": "integer"}]`, which was `"users": {"Array": {"id": "int"}}`, so
  `.schema.users.Array` is now an error: use `.schema.users[0]`. An array of one plain type is `"array[integer]"` (was `"Array[int]"`).
- The outline of a `.csv`, `.ini` or `.xml` file names a value's type with those words too: `number` where it said `float`, and `array`
  where an `.ini` said `list` (`structure.schema[].type`, `structure.sections[].keys[].type`, `text_type`; the text of a `.csv` as well).
  The values `1` and `0` are `integer` in an `.ini` or `.xml` too; they were `boolean` there. `true`, `yes` and an `.ini`'s `on` stay `boolean`.
  Two words are not JSON Schema's: `unknown` is a `.csv` column with no values, and `empty` an `.ini` key with no value.
- `reveal FILE.ini SECTION.KEY --format json` has the `type` `code_element`, as every element read has, and the type of the value in
  `value_type`; it was in `type`.
- `reveal sqlite DB --format json` gives `size` and `configuration.page_size` as numbers of bytes; they were text (`"8.00 KB"`,
  `"4096 bytes"`). `configuration.total_pages`, a sentence, is gone: the number of pages is `configuration.page_count`.
- `reveal git REPO --view history --format json` (and `git REPO@REF`, the history from a branch, tag or commit; `git REPO@HEAD` is the
  repository's answer, as `git REPO`, whose `commits` is an object) lists its rows under `commits`, as a file's history does; it was
  `history`. `jq '.history[]'` now fails, and `.history` is null: use `.commits[]`.
- `reveal git REPO --view diff` and `--view blame` exit 2: name a file (`reveal git PATH/FILE --view blame`), or for `diff` a
  directory. They answered with the repository's history.
- `reveal sqlite DB/TABLE --view health` exits 2 when there is no such table; it checked the database and passed.
- A finding of `reveal sqlite DB --view health --format json` names its rule in `.detections[].rule_code`, as one of `reveal check` does; it
  was `rule`.
- `reveal git REPO --format json`: `branches.recent[].date` and `tags.recent[].date` are the full time, `"2026-01-03 04:00:00 -0800"`, as
  `commits.recent[].date` is; they were the day, which is `.date[:10]`.
- `reveal git REPO --view history --format json` (and `git REPO@REF`, not `@HEAD`) has the commit it starts at under `commit_info`; it was
  `commit`, so `.commit.full_hash` is now null without an error. The same holds for each hunk of `reveal git FILE --view blame`
  (`.hunks[].commit_info.author`). `commit` is a short id wherever an answer has it. For a file at a ref (`reveal git FILE@REF`)
  `commit_info.date` is the time with its offset, `2026-01-03 04:00:00 -0800`, as everywhere else; it was the day.
- `reveal git PATH --view history`, its `--bucket` timeline and `--view ownership` count the commits `git log -- PATH` lists: the one
  that deleted the path (or the element), renamed it away or changed only its mode is now there, and a merge is there only when it
  differs from every parent. `--merges on` lists what `git log --full-history -- PATH` lists; on a path's history it was the same as
  leaving the option out. `commit_count` in `reveal metrics DIR --view hotspots` is the `--merges on` count (with
  `--merges off`, `git log --no-merges -- FILE`'s); a merge counted only when it differed from its first parent.
- `reveal git FILE --element NAME --format json` repeats the name as `element` on every view. In a blame that was an object: its
  lines are `element_range.line_start` and `element_range.line_end`. In a diff the key was `element_filter`, null without the
  option; `element` is absent then. A blame's `detail` is `"normal"` or `"full"`, the option's word; it was `false` or `true`, and
  both words are true in a test like `if .detail`.
- `reveal env NAME --format json` has no `raw_value`; it was always null.
- `reveal contracts --format json` lists `abstract_classes`, `interfaces`, `typed_dicts`, `dataclasses`, `implementers`, `models` and
  `path_heuristic` at the top level for any folder. With a second language in it they moved under `by_language.LANGUAGE`, so
  `.by_language` is now null: use `.interfaces[] | select(.language == "go")`. Each row names its `language`; the top-level `language`
  is `languages`, a list. `--limit N` keeps N of each kind over all languages, not N in each.
- `reveal contracts --format json` lists TypeScript, Kotlin and Swift type aliases under `type_aliases`. They were in `typed_dicts`, which
  now holds Python TypedDicts alone, so `.typed_dicts[]` leaves them out without an error.
- The cap `contracts` prints beside them is `implementations_limit`, the option's name; it was `impls_cap`.
- `reveal markdown DIR --view lint` says `empty_frontmatter` for a front matter block with no fields, in JSON, text and
  `--format grep`. It said `malformed_yaml`, and for `{}` nothing (`missing_fields` with `--lint-fields`).
- `reveal markdown DIR` (a listing, `--where`, `--columns` or `--view aggregate`) exits 3 when the front matter of a document in it does not
  parse, and names the document in an `analysis_failed` warning: its fields read as absent, so `--where '!type'` listed it and
  `--where type=guide` missed it, exit 0. `--view lint` lists the same documents, exit 0. A document that starts with a longer line of
  dashes has no front matter: lint said `malformed_yaml`, and says `no_frontmatter`.
- An analysis that failed has the `meta.errors[].code` `analysis` on every noun: `reveal pack DIR --against REF` when git cannot list
  the changed files, `reveal json FILE` on a file that does not parse or is nested more than 900 deep, an unreadable file, a config file that
  does not load. Those said `adapter_error`, which is left for an exception reveal did not expect. `contracts`, `surface`, `overview`
  and the nouns built from others said `E_CONTRACTS_ANALYSIS`, `E_CONTRACTS_DISCOVERY`, `E_CONTRACTS_COVERAGE`,
  `E_SURFACE_DISCOVERY`, `E_OVERVIEW_ANALYSIS`, `E_ARCHITECTURE_ANALYSIS` or `E_COMPOSE`: those words are gone. Exit codes are
  unchanged; an entry with a `file` is about that file, and a top-level `error` says nothing could be analyzed.
- `reveal overview DIR --against REF` exits 2 (`invalid_request`) when REF has no such folder, as when there is no such REF; it exited 3.
- Every JSON answer with an `error` has an entry in `meta.errors`, and so has an incomplete one (exit 3) that could not read a file or
  a folder. The list was empty for `ast`, `imports`, `metrics`, `surface`, `overview`, `pack`, `calls`, `check DIR` and others on an
  unreadable file, for `reveal codex` with no database (`invalid_request`), and for a `help://` page that does not exist
  (`element_not_found`). `reveal health` has one for each target it could not check. A script that reads `meta.errors == []` as "nothing was lost" now sees the loss.
- `reveal pack --format json` names a file in `files[].file`, as in `content[].file`; it was `files[].relative`. For `reveal pack FILE`
  it is the file's name, which was `.`, and `lines` counts a last line that has no newline.
- `reveal diff A B` where a side is a file `reveal FILE` refuses (a picture) exits 2 with the `meta.errors[].code` `invalid_request`,
  as `reveal FILE` does; it exited 3 with `adapter_error`, or 0 as not applicable where the side was `git://FILE@REF`. A plain text
  file (`README`, `Makefile`), which `reveal FILE` reads, has nothing to compare and is declined as JSON is: exit 0 with
  `applicable: false`; it exited 3 too, except as `git://FILE@REF`.
- Both sides of `reveal diff A B` are judged before the pair is declined: a side that does not exist, or that `reveal FILE` refuses,
  exits 2 whichever side it is, and one that could not be read exits 3. `reveal diff data.json nosuch` was declined, exit 0.
- `reveal diff FOLDER FILE` exits 2 and names both kinds: it reported one function as added and removed, exit 0. Compare two files,
  or two folders. A `git://` side outside every repository exits 2 in both spellings, `Not a git repository: app.py`;
  `git://app.py@HEAD` exited 3.
- A row of `reveal diff A B --format json` (`diff.functions[]`, `classes`, `imports` and the others) says what happened in `change`
  (`added`, `removed`, `modified`), as the diff of one element does; it was `type`. `jq 'select(.type == "added")'` now selects
  nothing without an error.
- An element view's JSON (`reveal FILE NAME --view exits --format json`, `--inputs`, `--varflow VAR`) names its view in `meta.view`,
  which was `meta.flag`; `--varflow VAR --cross-calls` is `varflow` with `meta.mode` `cross_calls`, not `cross_varflow`. The lines
  it covers are `meta.line_start` and `meta.line_end` (also in a `--cross-calls` frame), which were `from_line` and `to_line`.
  Every `kind` is lower case: `return`, `raise`, `write`, `read/cond` where it said `RETURN`, `RAISE`, `WRITE`, `READ/COND`; an
  `--inputs` row is `input` (was `dep`) and an `--outputs` row `output` (was `mutation`). The top-level `warnings` list is gone: read
  `.meta.warnings[].message`, the same sentences. A filter on an old word selects nothing without an error. Text is unchanged.
- The `keyword` of a row of `--view flow`, `--view effects --in-loops` or `--scope` is lower case too: `if`, `except`, `return`, `def`
  (`h2` for a Markdown heading) where it said `IF`, `EXCEPT`, `RETURN`, `DEF`, `H2`. `label` is unchanged.
- `reveal FILE --typed --format json` lists each cut (`--head`, `--tail`, `--range`, `--max-items`, or the 10 children shown of an XML
  root) in `meta.warnings` as `truncated`, as the plain outline does. The list was empty for a cut answer.
  A file its own parser refuses (exit 3) has the reason in `meta.errors`, which was empty too.
  `meta` and `error` are those of `reveal FILE --format json`: `meta.parse_recovered` for a file with a syntax error, `meta.coverage`,
  `parse_mode`, `confidence`, `known_limits` and `extractable`, and `error` for a file that could not be read. None was there, so
  such a file read as a clean one.
- In text and `--format grep`, and in messages on stderr, a file's name that holds a control character (U+0080 to U+009F too), a
  text-direction character or a byte that is not UTF-8, or that begins with `"`, is printed as git prints it: `"a\nb.py":3:text`.
  It was printed raw, so a newline split the row. JSON is unchanged; other names too.
- The answer of `reveal calls PATH --callers NAME --format json` has `type` `calls_callers`, as the callees answer has `calls_callees`.
  It was `calls_query`. Its keys are the same.
- `reveal xlsx FILE --sheet NAME --format json` counts in `row_count` and `column_count` (they were `rows_count` and `cols_count`), and a
  match of `reveal xlsx FILE --match TEXT` has its Excel row number in `row` (it was `row_num`).
- `reveal overview DIR --format json` spells entrypoints one way, as `map.entrypoints` does: `map.entrypoint_filter` (it was
  `entry_point_filter`), `map.rules.edge_rule_sections.entrypoints` (it was `entry_points`), and with `--against REF`
  `deltas.entrypoints` and `edge_rule_sections.entrypoints` (they were `entry_points`).
- `reveal help://rules --format json` lists its next commands in `next_steps`; it was `next`.

## Python API

- `reveal.query` takes its noun or URI and its target by position: `query("ast", "src")`, not
  `query(uri="ast", element_name="src")`, which raises a `TypeError`.
- `reveal.check(FILE)` returned `[]` for a file that does not parse, for a rule that crashed and for a rule code reveal
  does not have. It raises `AnalysisFailedError` (its `result` holds the CLI's JSON document, findings included) where
  `reveal check FILE` exits 3, and `RequestValidationError` (a `ValueError`) where it exits 2. `select=[]` ran every
  rule; it is the second. An empty list now means checked and clean.
- `reveal.check(FILE)` runs I002, which reads the whole project, only when `select` names it, as `reveal check FILE` does.

## Environment variables

These keep their names; some values mean something else at 1.0. `reveal help://configuration`, "On/Off Variables",
has the full list.

- `REVEAL_NO_CONFIG=true` (or `yes`, `on`) was ignored; it skips the config files, as `1` does.
- `REVEAL_NO_CONFIG=1` also dropped the other `REVEAL_*` settings; it keeps them. A `REVEAL_C901_THRESHOLD` that is no
  number, or is negative, exits 2 beside it, as it does without it.
- `REVEAL_BREADCRUMBS=off` turned the hints on; it turns them off. A typed `--breadcrumbs` wins, and the variable is then
  not read. `reveal check DIR` reads that flag too; it said that the flag has no effect.
- `REVEAL_NO_UPDATE_CHECK=0` (or `false`, `no`, `off`) stopped the update check; the check runs. Use `1` to stop it.
- `REVEAL_PERF_LOG` and `REVEAL_MCP_ACCESS_LOG` took only `1`; they take `true`, `yes` and `on` too.
- Any other word in `REVEAL_NO_CONFIG` or `REVEAL_BREADCRUMBS` was taken for one of the two states; it exits 2 naming
  the variable. In the other on/off variables it gives a warning and the default.
- `REVEAL_FORMAT` set to a word that is no format (`typed` included) printed a note and answered in text, exit 0; it
  exits 2. A typed `--format` wins, and the variable is then not read.
- `--format json`: a `REVEAL_*` limit that is no number (`REVEAL_I002_MAX_FILES=abc`) is a `meta.warnings` entry of `type`
  `config_warning` with the variable in `path`; the type was `config_env_invalid` and the variable in `source`. `code` stays
  `config_env_invalid`.
