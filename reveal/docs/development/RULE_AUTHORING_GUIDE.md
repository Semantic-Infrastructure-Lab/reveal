---
title: Reveal Custom Rule Authoring Guide
category: guide
help_topic: rule-authoring
help_description: "Write your own quality rules — user-global and project-local, auto-discovered"
help_category: dev_guides
---
# Reveal Custom Rule Authoring Guide

**For anyone who wants a quality check reveal doesn't ship** — write a rule
once, outside the reveal package, and it's picked up by every `reveal check <path>`
without registering it anywhere.

This covers the two *external* discovery locations (user-global and
project-local). For rules meant to ship inside reveal itself, see
[SCAFFOLDING_GUIDE.md](SCAFFOLDING_GUIDE.md#reveal-dev-new-rule) — built-in
rules use the identical file layout and are discovered the same way.

## Where files go

| Scope | Location |
|---|---|
| Project-local | `<project root>/.reveal/rules/<category>/<CODE>.py` |
| User-global | `~/.local/share/reveal/rules/<category>/<CODE>.py` (XDG data dir) |
| User-global (legacy) | `~/.reveal/rules/<category>/<CODE>.py` — still discovered, but logs a one-time migration warning pointing at the XDG path |

> Project-local plugins run code from the repository, so they load only when you trust the project: set `REVEAL_TRUST_PROJECT_PLUGINS=/path/to/project` (several roots with `:`; `all` trusts every project) or list the root in `~/.config/reveal/trusted-projects`, one per line. An untrusted project's plugins are skipped with one `project_plugins_untrusted` warning naming this opt-in. User-global directories need no opt-in.

Project-local rules are anchored to the **project root**, not the current
working directory — they're found identically whether reveal runs from the
root or a subdirectory. The root is the folder that declares `root: true`, else the
git root; a project with neither has its rules found only when reveal runs in its folder. Both locations are scanned on every `reveal check <path>`
in addition to reveal's own built-in rules; there is no opt-in flag.

MCP checks and `reveal.api.check` pick up added, edited or deleted rule files on the
next request without restarting the host. Custom rule modules reload between
requests, recreating their module globals.

## The three requirements

Discovery (`RuleRegistry._discover_dir` in `reveal/rules/__init__.py`) is
strict about shape — get any of these wrong and the rule is silently skipped
(or, for a mismatched class name, logged at `WARNING`, invisible at default
verbosity):

1. **Category subdirectory is required.** Rule files must sit one level
   below the rules directory, inside a named subdirectory — `custom/X001.py`,
   not `X001.py` directly under `rules/`. The subdirectory name itself is
   free-form (it isn't matched against `RulePrefix`); `custom/` is the
   conventional choice for anything outside reveal's own categories.
2. **Filename must match `^[A-Z]+\d+$`** — a rule code like `X001` or
   `Q42`, nothing else. Files that don't match this pattern (`utils.py`,
   `helpers.py`, anything `_`-prefixed) are skipped without a warning, so
   shared helpers can live alongside rule files in the same category
   directory.
3. **Class name must equal the filename stem exactly.** `X001.py` must
   define `class X001(BaseRule)`. A file that matches the naming pattern but
   has no matching class logs `WARNING: File ... does not contain a valid
   rule class named X001` — check `reveal check <path> -v` if a rule you wrote
   doesn't show up in `reveal help://rules`.

## Minimal example

```python
# <project root>/.reveal/rules/custom/X999.py
from reveal.rules.base import BaseRule, Detection, RuleScope

class X999(BaseRule):
    """Flags any file containing a TODO marker."""

    code = "X999"
    scope = RuleScope.FILE   # answers from this file alone -- see `scope` below
    message = "todo-marker-found"
    category = "custom"      # plain string is fine — see typing below
    severity = "medium"      # plain string is fine — see typing below
    file_patterns = ['*']
    version = "1.0.0"

    def check(self, file_path, structure, content):
        detections = []
        if 'TODO' in content:
            detections.append(Detection(
                rule_code=self.code,
                message=f"{self.message}: found TODO marker",
                file_path=file_path,
                line=1,
                severity=self.severity,
            ))
        return detections
```

Works immediately, no registration step:

```bash
reveal check sample.py --select=X
# sample.py:1:1 ⚠️  X999 todo-marker-found: found TODO marker

reveal help://rules   # confirms X999 is discovered and lists its file-pattern coverage
```

## `severity` / `category` typing

Both fields accept either the real enum (`Severity.MEDIUM`,
`RulePrefix.S`) or a plain string — `RuleRegistry._normalize_rule_class`
coerces strings once, at registration time, so the ~10 call sites that read
`.severity.value` / `.category.value` don't each need to defend against a
loosely-typed rule:

- `severity = "high"` → coerced case-insensitively to `Severity.HIGH`.
  Valid values: `low`, `medium`, `high`, `critical`. An unrecognized string
  logs a warning and degrades to `Severity.MEDIUM` rather than crashing
  `reveal help://rules` for every other rule.
- `category = "custom"` → coerced case-insensitively to `RulePrefix` **only
  if it matches a known single-letter prefix** (`B`, `C`, `D`, `E`, `F`,
  `I`, `M`, `N`, `S`, `V`, …). A prefix outside that set — `"custom"`
  itself is a common example — is left as the plain string you wrote; every
  consumer tolerates a `str` category by design, this isn't an error state.

## `settings`: what a config may set

`rules.<CODE>` in a config file sets `enabled` and `severity` for every rule. Anything else a rule lets a project set, it
declares in `settings`, name to `RuleSetting`, and reads with `get_threshold`:

```python
# <project root>/.reveal/rules/custom/X998.py
from reveal.rules.base import BaseRule, RuleScope, RuleSetting

class X998(BaseRule):
    """Flags a file with more lines than a project allows."""

    code = "X998"
    scope = RuleScope.FILE
    message = "file-too-long"
    category = "custom"
    severity = "medium"
    file_patterns = ['.py']
    settings = {'max_lines': RuleSetting('integer', 200, minimum=1)}

    def check(self, file_path, structure, content):
        lines, limit = content.count('\n') + 1, self.get_threshold('max_lines')
        if lines <= limit:
            return []
        return [self.create_detection(file_path, 1, message=f"{lines} lines (at most {limit})")]
```

```yaml
# .reveal.yaml
rules:
  X998:
    max_lines: 80
```

`RuleSetting(kind, default, minimum=, words=)`: *kind* is `'integer'`, `'switch'` (true or false), `'word'` (one of *words*)
or `'list'` (texts; each one of *words* when given). `get_threshold` returns what the config sets, else the default. A value
the declaration does not allow exits 2 naming the file and key, before the rule sees it. A name the rule does not declare is
ignored with a warning, and `get_threshold` cannot read it. `reveal help://rules/X998` lists the settings with their
defaults.

## `scope`: what the rule reads

`scope` says what a rule reads to answer for one file, and it decides whether the rule is in
the issue count that `metrics://` and its `--view hotspots` view print (`local_check_issues`: file-local
rules only, so a file's count does not change with a scan cap, a sibling file or the project root).

| `scope` | The rule reads | In the issue count |
|---------|----------------|--------------------|
| `RuleScope.FILE` | the checked file's own content, plus configuration | yes |
| `RuleScope.PROJECT_INDEX` | a project-wide index built once and shared with pool workers (`rules/scan_caches.py`) | no |
| `RuleScope.CROSS_FILE` | other files, the project tree or the network, on each check | no |

Classify a rule by what it does when asked about a file path: a rule that also has a whole-tree
`reveal://` mode is `FILE` if its file mode reads only that file. Every built-in rule declares a
scope (`tests/test_rule_scope_back1884.py` fails on one that does not). A project or user rule that
declares none still runs under `reveal check`, but is not in the issue count, and the count's
`meta.issue_count.undeclared` lists it; add `scope = RuleScope.FILE` (or the string `"file"`) when
the rule reads only its file. `reveal check` is the place for cross-file rules' findings.

## Debugging a rule that isn't showing up

```bash
reveal help://rules                 # is it discovered at all?
reveal check -v <file>       # -v surfaces the WARNING/ERROR logged by discovery
```

Most common causes, in order: file not inside a category subdirectory, class
name doesn't match the filename stem, or a real exception during import
(syntax error, bad top-level import) — the last is logged at `ERROR` with a
full traceback via `logger.error(..., exc_info=True)`.

## See Also

- [SCAFFOLDING_GUIDE.md](SCAFFOLDING_GUIDE.md) — `reveal dev new-rule` generates this same file layout plus tests, for both built-in and external rules
- [ADAPTER_AUTHORING_GUIDE.md](ADAPTER_AUTHORING_GUIDE.md) — the equivalent guide for external adapters (`.reveal/adapters/`, `~/.reveal/adapters/`)
