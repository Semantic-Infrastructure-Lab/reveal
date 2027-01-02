---
title: Git Adapter Guide (git://)
category: guide
---
# Git Adapter Guide (git://)

**Adapter**: `git://`
**Purpose**: Git repository inspection with history, blame, and file tracking
**Type**: Repository adapter
**Output Formats**: text, json

## Table of Contents

1. [Quick Start](#quick-start)
2. [URI Syntax](#uri-syntax)
3. [Progressive Disclosure](#progressive-disclosure)
4. [Repository Overview](#repository-overview)
5. [Branch & Tag History](#branch--tag-history)
6. [Commit Inspection](#commit-inspection)
7. [File Operations](#file-operations)
8. [File History](#file-history)
9. [Blame Analysis](#blame-analysis)
10. [Semantic Blame](#semantic-blame)
11. [File Diff](#file-diff)
12. [Ownership (Commit-Share)](#ownership-commit-share)
13. [Query Parameters](#query-parameters)
14. [Commit Filtering](#commit-filtering)
15. [Result Control](#result-control)
16. [Output Types](#output-types)
17. [Workflows](#workflows)
18. [Integration Examples](#integration-examples)
19. [Performance & Best Practices](#performance--best-practices)
20. [Troubleshooting](#troubleshooting)
21. [Limitations](#limitations)
22. [Tips & Best Practices](#tips--best-practices)
23. [Related Documentation](#related-documentation)
24. [FAQ](#faq)

---

## Quick Start

The command, the `git://` resource and the Python API answer the same way:

```bash
reveal git . --view history --where 'author~=Scott' --limit 5
reveal git src/app.py@HEAD~1 --detail raw
reveal git src/app.py@HEAD~1 --view blame --element load_config
reveal git . --view ownership --sort=-commits --limit 5
reveal git . --view history --bucket month --scan-limit 1000 --limit 6
```

Git resources belong to the repository namespace. A file deleted from the working
tree can still be read at an earlier ref. Named semantic blame resolves bounds
from that revision, and element-history parser loss is never treated as absence.
Paths are passed literally, punctuation included. Directory-walking flags (`--exclude`,
`--respect-gitignore`) do not apply.

An invalid request exits 2; a lost source or output exits 3. When part of the work fails (a
file that only parsed with recovery, an unreadable ref, a changed-content search that could
not read a commit), the answer keeps what was read and says it is incomplete. "No analyzer
for this language" is reported as such, never as an empty structure. Over MCP a partial
answer is returned with its warning and a fully failed one is an error.

From Python, pass the options as keywords:

```python
from reveal.api import query

history = query("git://.", view="history", where=["author~=Scott", "timestamp>1700000000"], limit=5)
everything = query("git://.", view="history", limit=0)  # limit=0 is no cap
raw_file = query("git://src/app.py@HEAD~1", detail="raw")
```

Repeated `--where` expressions are ANDed. Commit-metadata predicates (`author~=`,
`message~=`, `timestamp>`) are regular expressions or comparisons; `content~=TEXT` matches
TEXT literally in the changed lines, on history and the repository's recent commits only
(other views exit 2). `None` leaves an option at its default.

`--merges on|off` (Python `merges=True/False`) includes or excludes merge
commits. Omission preserves each view's default (ownership excludes merges, every other
commit list includes them). A numeric/string boolean (`merges=1`, `merges=0`) is the same
switch on every view.

For a file, a directory or an element, every view counts the commits `git log -- PATH`
lists: one that changed, added or deleted it, and a merge only when it differs from
every parent; `--merges on` counts what `git log --full-history -- PATH` lists, which adds
each merge that differs from any parent and the side-branch commits a merge dropped.
Renames are not followed: the old path ends, and the new one starts, at the rename.

Each control is read by the answers that use it, and a control on another answer exits 2
before the repository is read, naming where it is read and the controls the answer reads.
Commit lists (repository overview, a ref's history, a file or directory history, a timeline)
read `where`, `since`, `until`, `sort`, `limit`, `offset`, `merges` and `no_merges`; ownership
reads `sort`, `limit`, `offset`, `merges` and `scan-limit` (it aggregates unfiltered); a
timeline also reads `scan-limit`; blame reads `detail`, `ignore-commits` and `auto-ignore`, a diff `context`; `element`
narrows a file's history, blame, diff or timeline (a repository has none: exit 2); a file's
content reads `--detail raw`. So a row cap on a file's content, or a commit filter
on ownership, exits 2 rather than answering with a note.
On ownership and a timeline, `--limit` and `--offset` page the authors or time buckets after
counting, and the totals still count every commit read. `--scan-limit N` bounds how many
commits are read (timeline default 20,000; ownership reads all); when that cut leaves commits
unread the answer exits 3, while a page of the rows is still complete. Python spells it
`scan_limit` too.


```bash
# 1. Install dependency (if not already installed)
pip install "reveal-cli[git]"

# 2. Repository overview (branches, tags, recent commits)
reveal git://.

# 3. Branch history
reveal git://.@main
reveal git://.@develop

# 4. Tag history (any tag name after @)
reveal git://.@v1.0.0

# 5. Specific commit
reveal git://.@abc1234

# 6. File at specific ref
reveal git://README.md@main
reveal git://src/app.py@v1.0

# 7. File history (50 most recent commits)
reveal git src/app.py --view history

# 8. File blame (who wrote what)
reveal git src/app.py --view blame

# 9. Semantic blame (who wrote this function)
reveal git src/app.py --view blame --element load_config

# 10. Filter commits by author
reveal git://.@main --where author=John

# 11. Search commit messages (type=history lists only the matching commits)
reveal git . --view history --where 'message~=bug'
```

**Why use git://?**
- **Token efficient**: under ~1,000 tokens for a repository overview vs 10000+ for `git log` output
- **Progressive disclosure**: Repository → Branch → Commit → File → History/Blame
- **Semantic blame**: Answer "who wrote this function?" not just "who wrote line 42?"
- **Commit filtering**: Query by author, email, message, date range
- **Read-only**: Safe for CI/CD and production repositories

---

## URI Syntax

```
git://<path>[/<subpath>][@<ref>] [--view VIEW] [--where EXPR]...
```

### Components

| Component | Required | Default | Description |
|-----------|----------|---------|-------------|
| `path` | No | `.` (current directory) | Repository path |
| `subpath` | No | (none) | File or directory within repository |
| `ref` | No | `HEAD` | Git reference (commit, branch, tag, HEAD~N) |
| options | No | (none) | Flags after the resource (`--view history`, `--where author=John`) |

An absolute path is split at the work-tree root it lies in: `reveal git:///home/me/repo/src --view ownership`
answers for `src`, the same as `reveal git://src --view ownership` run inside `repo`. The absolute work-tree
root itself (or its `.git` directory) is the whole repository.
A relative path works the same way: `reveal git://repo --view history` from the repo's parent, `git://../other-repo`
and `git://./repo` are the whole repository, and `git://repo/src` is its `src` directory.

### Reference Syntax

Use `@<ref>` to specify Git references:

| Reference | Example | Description |
|-----------|---------|-------------|
| Branch | `@main`, `@develop` | Branch name |
| Tag | `@v1.0.0`, `@latest` | Tag name |
| Commit hash | `@abc1234`, `@abc1234567890abcd` | Full or short hash |
| Relative | `@HEAD~1`, `@HEAD~10` | Relative to HEAD |

### Query Syntax

Options are flags after the resource (a query string, `?key=value`, is the older spelling: it exits 2 naming these flags):

```bash
# One option
reveal git src/app.py --view history

# Several options
reveal git src/app.py --view blame --detail full

# Filter commits (see note below)
reveal git . --view history --where 'author~=John' --where 'message~=bug'

# Result control
reveal git://.@main --limit 100 --sort date
```

Message filters search the complete commit subject and body. Listed commits still show a subject preview of at most 100 characters; matching text may therefore be absent from that preview.

Each `--where` value is one filter, and its value is the text you typed: `--where 'message=a&b=c'` matches the message `a&b=c`, and `%20` is three characters, not a space. Quote the value for your shell.

Repeated filters on the same field also use AND: `--view history --where 'message~=feat' --where 'message~=fix'` selects messages matching both patterns.

**Important**: Commit filters (`author`, `email`, `message`, `hash`) filter a commit list. With `--view history` (`reveal git://. --view history --where 'message~=bug'`, `reveal git://src/auth --view history --where ...`) you get only the matching commits. On the repository overview (`reveal git://. --where ...` or `reveal git://.@main --where ...`) they filter the "Recent Commits" block, which is printed below the unfiltered branch and tag lists. On a single file, add `--view history`: without it the file's content at the ref is shown and the filter is not applied.

---

## Progressive Disclosure

The git:// adapter follows a progressive disclosure pattern:

```
Repository Overview
  ↓
Branch/Tag History
  ↓
Commit Details
  ↓
File Contents
  ↓
File History / Blame
```

**Pattern**: Start broad, drill into specifics

```bash
# 1. Start with repository overview
reveal git://.
# Shows: the newest 10 branches, tags and commits; --limit N (or --limit 0, every row) changes all three

# 2. Drill into specific branch
reveal git://.@main
# Shows: branch commit, history (20 commits)

# 3. Examine specific commit
reveal git://.@abc1234
# Shows: that commit's header (author, committer, date, message, parents) followed by the history starting at it

# 4. View file at that commit
reveal git://src/app.py@abc1234
# Shows: the file's structure at that point in time (add --detail raw for its contents)

# 5. Trace file history
reveal git src/app.py --view history
# Shows: 50 commits that touched this file

# 6. Attribution analysis
reveal git src/app.py --view blame
# Shows: who wrote what (contributors + key hunks)
```

---

## Repository Overview

```bash
reveal git://.
reveal git://path/to/repo
```

**Returns** (under ~1,000 tokens; the overview lists branches, tags and recent commits):

```
Repository: /home/user/projects/myproject/
HEAD: main @ abc1234
Branches: 24
  • main                 abc1234 2025-02-13 feat: Add new feature
  • develop              def5678 2025-02-11 fix: Bug fix
  • feature/login        ghi9012 2025-02-06 wip: Login implementation
Tags: 5
  • v1.2.0               mno7890 2025-01-13 Release v1.2.0
Recent Commits:
  abc1234 2025-02-13 15:42:30 -0800 John Doe
    feat: Add new feature
  def5678 2025-02-11 09:12:44 -0800 Jane Smith
    fix: Bug fix in auth
⚠ Truncated commits.recent: showing 10 of 11+ — raise --limit N or page with --offset N
⚠ Truncated branches.recent: showing 10 of 24 — raise --limit N, or --limit 0 for every row
```

**What you get**:
- **HEAD**: Current branch and short commit
- **Branches**: 10 most recent (with commit, date, message)
- **Tags**: 10 most recent (with commit, date, message)
- **Recent commits**: 10 most recent reachable from HEAD

**Use cases**:
- Quick repository orientation
- See active branches
- Find latest tags/releases
- Understand recent activity

---

## Branch & Tag History

### Branch History

```bash
reveal git://.@main
reveal git://.@develop
```

**Returns**:

```
Ref: main
Commit: abc1234567890abcdef1234567890abcdef12345
Author: John Doe <john@example.com>
Date: 2025-02-13 15:42:30 -0800
feat: Add new feature

History:
  abc1234 2025-02-13 15:42:30 -0800 John Doe
    feat: Add new feature
  def5678 2025-02-11 09:12:44 -0800 Jane Smith
    fix: Bug fix in auth module
⚠ Truncated history: showing 20 of 21+ — raise --limit N or page with --offset N
```

**Options**:
- `--limit N` - Show N commits (default: 20)
- `--where author=Name` - Filter by author name
- `--where 'message~=pattern'` - Filter by commit message

### Tag History

```bash
reveal git://.@v1.0.0    # any tag name
```

**Returns**: Same as branch history, but for commits reachable from tag.

---

## Commit Inspection

```bash
reveal git://.@abc1234
reveal git://.@HEAD~5
```

**Returns** (~400 tokens):

```
Commit: abc1234567890abcdef
Type: git_ref

Details:
  Author: John Doe <john@example.com>
  Date: Mon Feb 13 15:42:30 2025
  Message: feat: Add new feature

           Implemented authentication flow with JWT tokens.
           Added tests and documentation.

  Parents: def5678901234abcdef
  Tree: ghi9012345678abcdef

Changed Files (3):
  src/auth.py - modified (+45, -12)
  tests/test_auth.py - added (+78, -0)
  docs/auth.md - modified (+15, -3)

Stats:
  Total: 3 files changed
  Insertions: +138
  Deletions: -15

Next Steps:
  reveal git://src/auth.py@abc1234      # View file at this commit
  reveal git://src/auth.py --view history # File history
  reveal git://.@def5678                # Parent commit
```

**What you get**:
- Commit metadata (hash, author, committer, date, full message, parents)
- The history starting at that commit (same layout as a branch ref)
- No changed-files list or diff stats: use `reveal 'git://<path>@<hash>' --view diff` for what a commit changed to a file or directory, or `git show --stat <hash>`

---

## File Operations

### View File at Ref

```bash
reveal git://README.md@main
reveal git://src/app.py@v1.0.0
reveal git://config/settings.py@HEAD~5
```

**Returns** (~500-2000 tokens depending on file size):

```
File: src/app.py @ main
Commit: abc1234  2025-02-13 09:41:07 -0800  John Doe — "feat: Add new feature"
Size: 2,345 bytes, 89 lines

Use: reveal git://src/app.py@main --detail raw for full file contents
```

With `--detail raw` the result is a `git_file` with the file's `content`; without it, a `git_file_structure` (functions, classes or headings).

**Use cases**:
- View file at specific tag (e.g., production version)
- Compare file across commits
- Extract historical configuration
- Understand code at specific point in time

---

## File History

Works on a **file, a directory (subtree), or the whole repo** — the target
resolves to a tree/blob oid either way (directory scoping detailed below).

```bash
reveal git src/app.py --view history
reveal git README.md --view history --limit 100
reveal git src/auth --view history              # a directory — every commit touching src/auth/**
```

**Returns** (~800 tokens for 50 commits):

```
File History: src/app.py @ HEAD
Commits: 50

  abc1234 2026-10-26 12:54:13 -0700 John Doe
    feat: Add authentication
  def5678 2026-10-24 09:10:02 -0700 Jane Smith
    refactor: Extract config loading
  ...

⚠ Truncated commits: showing 50 of 51+ — raise --limit N or page with --offset N
```

A directory target prints `Directory History: <dir> @ HEAD`. Each commit carries hash,
author, email, date and message; there are no per-commit line counts or contributor
summary (the JSON has none either).

**Options**:
- `--limit N` - Show N commits (default: 50)
- `--where author=Name` - Filter by author
- `--where 'message~=pattern'` - Filter by message

**Use cases**:
- Understand file evolution
- Find when feature was added
- Identify main contributors
- Track changes over time

**Also works on directories and the whole repository** — not just single
files. A directory path resolves to a subtree oid (the same mechanism
`--view ownership` uses), so history aggregates every file beneath it:

```bash
reveal git src/auth --view history              # every commit touching src/auth/**
reveal git src/auth --view history --where 'message~=fix' # bugfix commits scoped to a subsystem
reveal git . --view history --where 'message~=fix'        # bugfix commits repo-wide
```

Combining `message~=` with a directory target is how to answer "what fixes
landed in this subsystem" without a dedicated query type — filters compose
with directory scoping the same way they do with file scoping.

### Timeline: Bucketed Commit/Author Counts

`--view history` returns a flat commit list. Add `--bucket week` or
`--bucket month` to get **aggregated period counts** instead — commit count
and distinct author count per period — for a file, directory, or the whole
repo. This is the primitive behind "is activity on this file/subsystem
trending up or down": rendering (bars, charts) is left to the consumer.

```bash
reveal git src/app.py --view history --bucket month     # monthly commit/author counts for a file
reveal git src/auth --view history --bucket week         # weekly counts for a directory
reveal git . --view history --bucket month               # monthly counts repo-wide
reveal git . --view history --where author=Alice --bucket month  # scoped to one author's activity
```

**Returns**:

```json
{
  "contract_version": "1.1",
  "type": "git_timeline",
  "source_type": "file",
  "path": "src/app.py",
  "ref": "HEAD",
  "bucket": "month",
  "buckets": [
    {"period": "2026-05", "commit_count": 4, "author_count": 2},
    {"period": "2026-06", "commit_count": 7, "author_count": 3}
  ],
  "commit_count": 11,
  "distinct_author_count": 3
}
```

Periods are `YYYY-MM` for `bucket=month` and ISO week `YYYY-Www` for
`bucket=week`, sorted chronologically ascending. `author_count` per bucket
counts distinct authors (by email, falling back to name) active in that
period — not the same as `distinct_author_count`, which is the total across
all buckets. `source_type` is `"file"` for a file, `"directory"` for a
directory (the same value the flat `--view history` list gives it) and
`"repository"` for `git://.`.

**Options**:
- `--bucket week|month` (required to activate timeline mode)
- `--scan-limit N` — commits scanned before bucketing (default: 20000, much higher
  than the flat-list default of 50, since a meaningful timeline needs the
  full matching range); `--limit N` caps the buckets returned
- All the usual commit filters (`author`, `email`, `message~=`, `since`,
  `until`, `no_merges`, etc.) compose with `bucket=` the same way they do
  with plain `type=history`

**Use cases**:
- "Is this file/subsystem's commit activity increasing or decreasing?"
- Contributor-count trend over time (growing/shrinking bus factor)
- Feeding a consumer-side chart without hand-rolling client-side bucketing

---

## Blame Analysis

### Summary Blame (Default)

```bash
reveal git src/app.py --view blame
```

**Returns** (~500 tokens):

```
File Blame Summary: src/app.py (89 lines, 12 hunks)

Contributors (by lines owned):
  John Doe                         45 lines (50.6%)  Last: 2026-10-26 12:54:13 -0700
  Jane Smith                       28 lines (31.5%)  Last: 2026-10-24 09:10:02 -0700

Key hunks (largest continuous blocks):
  Lines 18- 42 ( 25 lines)  def5678 2026-10-24 09:10:02 -0700 Jane Smith
    feat: Add authentication
  Lines  1- 15 ( 15 lines)  abc1234 2026-04-02 10:00:00 -0700 John Doe
    feat: Initial implementation
  ... and 10 more (--format json lists all)

Use: reveal git://src/app.py --view blame --detail full for line-by-line view
```

Contributors are ranked by surviving lines. The summary lists the five largest hunks.

### Detailed Blame (Line-by-Line)

```bash
reveal git src/app.py --view blame --detail full
```

**Returns** (~1500 tokens for 89-line file):

```
File Blame (Detailed): src/app.py @ HEAD
Lines: 89

Lines 1-4:
  abc1234 2026-04-02 10:00:00 -0700 John Doe
  feat: Initial implementation

Lines 5-5:
  def5678 2026-10-24 09:10:02 -0700 Jane Smith
  feat: Add authentication
...
```

`detail=full` lists every hunk with its commit, author, date and message. It does not
print the source lines; read the file for those.

**Use cases**:
- Find who wrote specific lines
- Understand code ownership
- Track when lines were added
- Attribution for documentation

---

## Semantic Blame

**Answer**: "Who wrote this function?" (not just "who wrote line 42?")

```bash
reveal git src/app.py --view blame --element create_app
reveal git src/auth.py --view blame --element AuthHandler
reveal git models.py --view blame --element save
```

**Returns** (~300 tokens):

```
Element Blame: src/app.py → create_app
Lines 5-9 (3 hunks)

Contributors (by lines owned):
  Jane Smith                        3 lines (60.0%)  Last: 2026-10-24 09:10:02 -0700
  John Doe                          2 lines (40.0%)  Last: 2026-04-02 10:00:00 -0700

Key hunks (largest continuous blocks):
  Lines 5-7 (3 lines)  def5678 2026-10-24 09:10:02 -0700 Jane Smith
    feat: Add authentication
  Lines 8-9 (2 lines)  abc1234 2026-04-02 10:00:00 -0700 John Doe
    feat: Initial implementation

Use: reveal git://src/app.py --view blame --detail full for line-by-line view
```

**How it works**:
- Finds the element's line range with reveal's outline for the file's language
- Attributes only the lines inside that range
- Prints the contributor totals and key hunks for that range

**Supported elements**:
- ✅ Any language reveal can outline (Python, JavaScript, ...): a function, class or method by its bare name, `element=get_structure`
- ❌ The dotted `Class.method` form is not resolved
- An element that is not found exits 2 naming it (`Element not found: <name> in <path>`); a line range (`--element L10-L20`) names the lines instead

**Use cases**:
- Code review: "Who owns this function?"
- Knowledge transfer: "Who should I ask about this?"
- Documentation: "Who wrote this API?"
- Refactoring: "Who understands this code best?"

---

## File Diff

`--view diff` shows what a specific commit changed in a file (or directory subtree), relative to its parent — narrower than the full commit diff in `git://.@<ref>`.

```bash
reveal git://src/app.py@abc1234 --view diff                        # full file diff for that commit
reveal git://src/app.py@abc1234 --view diff --element load_config    # diff scoped to a function's hunks
reveal git://src/app.py@abc1234 --view diff --context 10              # more context lines
reveal git://src/auth@abc1234 --view diff                          # a directory — what the commit changed beneath src/auth/
```

**Modifiers**: `element=<name>` scopes to hunks touching that function/class; `context=N` sets context lines around each hunk (default 3).

**Note**: `--view history --element <name>` similarly scopes file history to commits that touched a specific element.
Every answer to `--element NAME` (blame, history, a timeline, a diff) repeats the name as `element`; without the option the key is absent.

**Also works on directories**: `reveal git://src/auth@abc1234 --view diff` reports
whether that commit touched anything beneath `src/auth/` (and what), using
the same subtree-oid comparison as directory `history`/`ownership`.

**Not on a repository**: `reveal git . --view diff` (and `--view blame`) exits 2 and says what the view needs;
a repository has `--view history` and `--view ownership`.

---

## Ownership (Commit-Share)

`--view ownership` aggregates **git-log authorship** over a file, a directory, or
the whole repository — the input to a bus-factor / key-person read. Where blame
answers "who wrote these surviving *lines*," ownership answers "who has
*committed* most to this scope," and it works on directories where per-line
blame can't.

```bash
reveal git src/app.py --view ownership    # one file
reveal git src/ --view ownership          # directory aggregate
reveal git . --view ownership             # whole repository
```

**Output** (per target): primary author, per-author commit-share %, contributor
count, and last-touch date.

```
Ownership (File): src/app.py @ HEAD
Commits: 3  ·  Contributors: 2  ·  Last touch: 2026-06-18

Authors (by commit-share):
  Alice                          2 commits ( 66.7%)  Last: 2026-06-18
  Bob                            1 commits ( 33.3%)  Last: 2026-06-12

Rules: --format json (meta.known_limits)
```

**Modifiers**:
- `--merges on` — include merge commits (excluded by default; merges rarely represent authorship).
- `--scan-limit N` — cap the number of commits walked (a cut that loses history exits 3); `--limit N` caps the authors listed. Ownership uses full history by default; on very large repos cap the walk or scope to a subdirectory.

**How it works**: a directory path resolves to a *subtree oid*, so one
comparison of the commit's subtree against its parent's detects any change
beneath it — the same primitive serves files, directories, and the repo root.
Author identity is `name+email`; aliases or multiple emails count as distinct
contributors.

**Blame vs. ownership**:
| | `--view blame` | `--view ownership` |
|---|---|---|
| Granularity | per surviving line | per commit |
| Scope | single file | file / directory / repo |
| Answers | "who wrote this code?" | "who works here?" |

**Bus-factor recipe**: ownership surfaces the shares; the consumer ranks modules
by fan-in (`calls://` / `imports://`) and applies the key-person verdict. Reveal
does not compute the risk ranking — that judgment is the consumer's.

**Ownership-over-time recipe**: `--ref` scopes the ownership walk to history
as of any branch, tag, or commit — so a trend across releases is one call
per tag, diffed by the consumer, with no new primitive needed:

```bash
reveal git src/auth --view ownership --ref v1.0.0
reveal git src/auth --view ownership --ref v2.0.0
reveal git src/auth --view ownership              # current (HEAD)
```

Each call reports commit-share as of that point in history — compare the
outputs to see ownership shift (e.g. a single-author subsystem gaining
contributors release over release, or the reverse).

**Shallow clone warning**: on a `--depth 1` clone, ownership prints a warning
that shares are limited to the fetched history. Run `git fetch --unshallow` first.

---

## Query Parameters

### Operational Parameters

| Parameter | Type | Values | Description |
|-----------|------|--------|-------------|
| `view` | string | `history`, `blame`, `diff`, `ownership` | Which answer for a file, directory or repository (its `type` spelling was removed). `blame` needs a file and `diff` a file or directory: on a repository, or a repository at a ref, they exit 2 |
| `detail` | string | `normal`, `full`, `raw` | Blame detail level (default: normal; its `summary` spelling was removed), or `raw` for a historical file's text (its `raw=1` spelling was removed) |
| `element` | string | function/class name | Semantic blame target, or scope for `type=history`/`type=diff` |
| `context` | integer | lines | Context lines around each hunk for `type=diff` |
| `ref` | string | branch/tag/commit | Override the starting ref — the same as `@ref` in a `git://` URI (e.g., `--ref v0.63.0`) |
| `merges` | string | `on`, `off` | Include or exclude merge commits (ownership excludes them by default, commit lists include them; the `no_merges` spelling of `off` was removed) |
| `bucket` | string | `week`, `month` | Modifier on `type=history`: bucket commits into periods (commit_count + distinct author_count per period) instead of a flat list |
| `ignore-commits` | string | comma-separated hash prefixes; repeat to add more | For `view=blame`: suppress these commits (any prefix length, 4–7 chars typical); auto-ignore still applies (its `ignore` spelling was removed) |
| `auto-ignore` | string | `on`, `off` | For `view=blame`: suppress the commits in `.git-blame-ignore-revs` and those the noise heuristic finds (default `on`); `off` shows the raw blame (its `ignore=off` spelling was removed) |

### Filter Parameters

The fields a `where` expression (or a bare `FIELD OP VALUE` key) filters commits on; `since` and `until` are settings.

| Field | Type | Operators | Description |
|-----------|------|-----------|-------------|
| `author` | string | `=`, `~=` | Filter by author name (case-insensitive) |
| `email` | string | `=`, `~=` | Filter by author email |
| `message` | string | `=`, `~=` | Filter by commit message |
| `hash` | string | `=`, `!=`, `~=`, `!~` | Filter by commit id: `=` takes the full id or its first 4 or more characters (fewer exits 2); `~=` and `!~` search the full id, of which the answer shows the first 7 characters |
| `date` | ISO date | `=`, `!=`, `>`, `<`, `>=`, `<=`, `=a..b` | Filter by commit date, e.g. `date>=2026-01-01`. A year, month or day is the whole period: `date=2026-02-06` is any commit that day, `date>2026-01` excludes January, `date>=P`/`date<=P` include it. A timestamp may use a space or `T` (`2026-01-31T12:00:00`), and may end in a zone (`Z`, `+02:00`); any other value exits 2 |
| `timestamp` | integer | `=`, `!=`, `>`, `<`, `>=`, `<=` | Filter by commit time in epoch seconds, e.g. `timestamp>1767225600`; a value that is not a number exits 2 |
| `since` | date | `=` only | Ergonomic alias for `date>=` (`since=2026-01` includes January); `today`, a period or a time, anything else exits 2 |
| `until` | date | `=` only | Ergonomic alias for `date<=` (`until=2026-01` includes January); `today`, a period or a time, anything else exits 2 |

**Dates and zones.** A commit's `date` is its commit time written in the local time of the machine
running reveal, followed by that zone's UTC offset (`2026-10-27 15:46:04 -0700`). A bound
compares the clock part; a bound with no zone is read in that same local time. A bound with a zone is converted to local time first, so it names the same instant
on every machine: in Pacific daylight time `date>2026-10-27T22:00:00Z` and
`date>2026-10-27T15:00:00-07:00` both mean after 15:00 local. Write `+` as itself
(`+02:00`) or percent-encode it (`%2B02:00`); literal `+` is not decoded as a space. In the hour a daylight-saving change
repeats, two instants print the same local clock time (their offsets differ), and a bound, which
compares the clock part, cannot tell them apart. Zoned fractional seconds use microsecond precision on all supported Python
versions: short fractions are padded and digits beyond six are truncated.

**A filter field no commit has exits 2.** The fields of a commit are `hash`, `author`, `email`,
`date`, `timestamp`, `message` and `content`. A filter on any other field (`authr~=Scott`,
`?authr=Scott`, `where=authr~=Scott`) and any other unknown key are an invalid request: exit 2,
naming the supported controls and these fields. Earlier versions warned (`unknown_filter_field`,
or "Unknown query param" on stderr) and answered with exit 0.

### Result Control Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `limit` | integer | 20 (refs), 50 (history) | Maximum results |
| `offset` | integer | 0 | Skip N results |
| `sort` | string | `date` | Sort order (date, author, message) |

The retired `verbose` (and the global `--verbose`) is replaced by `detail=full`; the old spelling exits 2 naming it.

### Examples

```bash
# File history (default: 50 commits)
reveal git src/app.py --view history

# File history (last 100 commits)
reveal git src/app.py --view history --limit 100

# Blame summary (default)
reveal git src/app.py --view blame

# Blame detailed (line-by-line)
reveal git src/app.py --view blame --detail full

# Semantic blame (specific function)
reveal git src/app.py --view blame --element create_app

# Filter by author
reveal git://.@main --where author=John

# Filter by message (regex)
reveal git . --where 'message~=bug'

# Multiple filters (AND logic)
reveal git . --where author=John --where 'message~=fix'

# Pagination
reveal git://.@main --limit 50 --offset 100

# Timeline: monthly commit/author counts for a file
reveal git src/app.py --view history --bucket month
```

---

## Commit Filtering

Filter commits by author, email, message, or hash. **All examples below need an explicit `@ref`** (`.@main`, `.@HEAD`, etc.) — on a bare `git://.` the filters apply only to the overview's Recent Commits block (branches and tags stay unfiltered). Add `--view history` or an `@ref` for a plain filtered commit list.

### Author Filtering

```bash
# Exact match (case-insensitive)
reveal git . --where author=John

# Regex match (case-insensitive)
reveal git . --where 'author~=john'

# Multiple authors (OR logic with regex)
reveal git . --where 'author~=John|Jane'

# Branch + author filter
reveal git://.@main --where author=John
```

### Email Filtering

```bash
# Exact match
reveal git . --where email=john@example.com

# Domain match (regex)
reveal git . --where 'email~=@example.com'

# Multiple domains
reveal git . --where 'email~=@(example|test).com'
```

### Message Filtering

```bash
# Exact match (case-insensitive)
reveal git . --view history --where 'message=Initial commit'

# Contains (case-insensitive regex)
reveal git . --where 'message~=bug'

# Multiple keywords (OR logic)
reveal git . --where 'message~=bug|fix|patch'

# Complex pattern
reveal git . --where 'message~=feat.*auth'
```

### Hash Filtering

```bash
# The id as git prints it: any prefix of 4 characters or more, or all 40
reveal git . --view history --where hash=abc1234

# A regex searches the full id; ^ ties it to the start, which is the part the answer shows
reveal git . --view history --where 'hash~=^abc1[0-9]'
```

A commit in a list shows the first 7 characters of its id. A pattern without `^` can match any of the 40, so
`hash~=abc` also lists commits whose shown `hash` does not hold `abc`, and `hash!~abc` leaves them out. In JSON the full id
is `commit.full_hash`, in the answer for one commit (`reveal git://.@abc1234`).

`hash=` and `hash!=` take only what can be a commit id: 4 to 40 characters of 0-9 and a-f. Another value (`hash=HEAD`, a
typing error) exits 2. `hash~=`, `hash!~` and a wildcard take any text.

### Combining Filters

```bash
# Author AND message (AND logic)
reveal git . --where author=John --where 'message~=bug'

# Author AND email domain
reveal git . --where author=John --where 'email~=@example.com'

# Complex: author + message + branch
reveal git://.@main --where author=John --where 'message~=fix.*auth'
```

### Operators

| Operator | Meaning | Example |
|----------|---------|---------|
| `=` | Exact match (case-insensitive for author/email); a year, month or day date matches any time in it | `author=John`, `date=2026-02-06` |
| `~=` | Regex match (case-insensitive) | `message~=bug` |
| `!=` | Not equal; a year, month or day bound means outside that period | `author!=bot` |
| `>` | Greater than; a year, month or day bound means after the end of that period | `date>2025-01-01` |
| `<` | Less than; a year, month or day bound means before its start | `date<2025-02` |
| `>=`, `<=` | Greater/less or equal; a year, month or day bound includes all of it | `date>=2025` |
| (key alone) | The field is present and not empty; `!key` is missing or empty | `author` |

---

## Result Control

Control result pagination and sorting:

### Limit

```bash
# Default limits
reveal git://.               # 10 recent commits (--limit N), 10 branches, 10 tags
reveal git://.@main          # 20 commits
reveal git file --view history  # 50 commits

# Custom limits
reveal git://.@main --limit 100
reveal git file --view history --limit 200
reveal git file --view history --all   # every commit (the same as --limit 0)
```

A history cut by its limit says so, after the listing (text) or in `meta.warnings` (JSON):

```
⚠ Truncated commits: showing 50 of 51+ — raise --limit N or page with --offset N
```

`51+` means at least 51. History is walked newest first and the walk stops one commit past
the page, so it knows more exist but not how many. With `--sort` the count is exact (see
Sort). A timeline (`--bucket`) stopped by its scan-limit (default 20000) says the same, since its
counts then cover only the newest N commits.

### Offset (Pagination)

```bash
# Skip first 50 commits
reveal git://.@main --offset 50

# Page 2 (50 commits per page)
reveal git://.@main --limit 50 --offset 50

# Page 3
reveal git://.@main --limit 50 --offset 100
```

### Sort

History is newest first without `--sort`. A sort orders every matching commit, not just the
first page, so it reads all of history before it cuts to `--limit` (about 8 µs per commit, a
second or so per 100k commits). Leave it off when newest first is what you want.

```bash
# Oldest first
reveal git://.@main --sort date

# Newest first (the default order; no sort needed)
reveal git://.@main --sort=-date

# Sort by author
reveal git://.@main --sort author

# Sort by message
reveal git://.@main --sort message
```

### Combining Result Control

```bash
# Page 2 of John's commits, sorted by date
reveal git://.@main --where author=John --sort date --limit 50 --offset 50

# Last 100 bug fixes (newest first is the default order)
reveal git . --where 'message~=bug' --limit 100
```

---

## Output Types

### 1. git_repository

**Use case**: Repository overview

**Schema**:
```json
{
  "contract_version": "1.1",
  "type": "git_repository",
  "source": ".",
  "source_type": "directory",
  "path": "/home/user/projects/myproject/",
  "head": {"branch": "main", "commit": "abc1234", "detached": false},
  "branches": {
    "count": 189,
    "recent": [
      {"name": "main", "commit": "abc1234", "message": "feat: Add new feature", "author": "John Doe", "date": "2026-10-26 23:55:53 -0700", "timestamp": 1793084153}
    ]
  },
  "tags": {
    "count": 172,
    "recent": [
      {"name": "v1.2.0", "commit": "mno7890", "message": "Release v1.2.0", "date": "2026-10-07 19:59:57 -0700", "timestamp": 1791428397}
    ]
  },
  "commits": {
    "recent": [
      {"hash": "abc1234", "author": "John Doe", "email": "john@example.com", "date": "2026-10-26 23:55:53 -0700", "timestamp": 1793084153, "message": "feat: Add new feature"}
    ]
  },
  "stats": {"is_bare": false, "is_empty": false, "head_detached": false},
  "meta": {"warnings": [{"type": "truncated", "field": "branches.recent", "shown": 10, "total": 189, "exact": true, "cause": "limit", "message": "..."}]}
}
```

Only the newest 10 branches, tags and commits are listed (`--limit N`, or `--limit 0` for all); `count` is the full number of branches and tags.

### 2. git_ref

**Use case**: Branch/tag/commit header plus the history that starts at it

**Schema**:
```json
{
  "contract_version": "1.1",
  "type": "git_ref",
  "source": "/home/user/projects/myproject/@main",
  "source_type": "directory",
  "ref": "main",
  "commit_info": {
    "hash": "abc1234", "author": "John Doe", "email": "john@example.com",
    "date": "2026-10-26 23:55:53 -0700", "timestamp": 1793084153,
    "message": "feat: Add new feature", "full_hash": "abc1234567890abcdef...",
    "full_message": "feat: Add new feature\n\nBody...", "parents": ["def5678"],
    "committer": "John Doe", "committer_email": "john@example.com"
  },
  "commits": [
    {"hash": "abc1234", "author": "John Doe", "email": "john@example.com", "date": "2026-10-26 23:55:53 -0700", "timestamp": 1793084153, "message": "feat: Add new feature"}
  ],
  "filter_applied": false,
  "meta": {"warnings": []}
}
```

History items carry no per-commit file or line statistics.

### 3. git_file_structure

**Use case**: A file's structure at a ref (`git://src/app.py@v1.0`; no `--detail raw`)

**Schema**:
```json
{
  "contract_version": "1.1",
  "type": "git_file_structure",
  "source": "src/app.py@v1.0",
  "source_type": "file",
  "meta": {"blob_text": {"encoding": "utf-8", "decoding_loss": false}, "blob_analysis": {"available": true}, "warnings": [], "errors": []},
  "path": "src/app.py",
  "ref": "v1.0",
  "commit": "abc1234",
  "commit_info": {"hash": "abc1234", "author": "John Doe", "date": "2026-10-26 23:55:53 -0700", "message": "feat: Add new feature"},
  "size": 11315,
  "lines": 216,
  "analyzer": {"type": "explicit", "language": "python"},
  "structure": {"functions": [{"line": 12, "line_end": 20, "name": "main", "signature": "()", "line_count": 9}]}
}
```

`analyzer`, `structure` and what `meta` says of the reading are those of `reveal src/app.py --format json` (functions and classes
for code, headings for Markdown), except that a row has no `file` and `meta` no `extractable`. Two kinds of file differ from the
file view. One that reveal knows by its whole name (`Dockerfile`, `Rakefile`), or reads through a fallback language (`.hs`), has no
outline at a ref: `structure` is empty, `analyzer` is absent and `meta.warnings` says `not_applicable`, exit 0. An office file
(`.docx`, `.xlsx`) is not read at a ref even when it is whole: `Invalid ZIP archive`, exit 3.

A file that does not parse at the ref exits 3. Code and JSON are read around the fault: `meta.parse_recovered` is true,
`meta.warnings` says `analysis_incomplete`, `structure` has what was read, and `error` is there only when that is nothing. An XML
or `.csv` file that cannot be read has its parse error in `error`.

### 3b. git_file


**Use case**: File contents at ref

**Schema**:
```json
{
  "contract_version": "1.1",
  "type": "git_file",
  "source": "src/app.py@main",
  "source_type": "file",
  "path": "src/app.py",
  "ref": "main",
  "commit": "abc1234",
  "commit_info": {"hash": "abc1234", "author": "John Doe", "date": "2026-10-26 23:55:53 -0700", "message": "feat: Add new feature"},
  "size": 2345,
  "lines": 89,
  "content": "\"\"\"Application entry point.\"\"\"\nimport os\n..."
}
```

### 4. git_file_history

**Use case**: File, directory or repository commit history

**Schema**:
```json
{
  "contract_version": "1.1",
  "type": "git_file_history",
  "source": "src/app.py@HEAD",
  "source_type": "file",
  "path": "src/app.py",
  "ref": "HEAD",
  "commits": [
    {"hash": "abc1234", "author": "John Doe", "email": "john@example.com", "date": "2026-10-26 23:55:53 -0700", "timestamp": 1793084153, "message": "feat: Add authentication"}
  ],
  "count": 50,
  "total_matches": null,
  "meta": {"warnings": []}
}
```

### 5. git_file_blame

**Use case**: File attribution

**Schema**:
```json
{
  "contract_version": "1.1",
  "type": "git_file_blame",
  "source": "src/app.py@HEAD",
  "source_type": "file",
  "path": "src/app.py",
  "ref": "HEAD",
  "commit": "abc1234",
  "lines": 89,
  "hunks": [
    {
      "lines": {"start": 1, "count": 4},
      "commit_info": {"hash": "abc1234", "author": "John Doe", "email": "john@example.com", "date": "2026-10-26 23:55:53 -0700", "message": "feat: Initial implementation"}
    }
  ],
  "file_content": ["\"\"\"Application entry point.\"\"\"", "import os"],
  "detail": "normal"
}
```

With `--element NAME` the JSON also has `element`, the name as typed, and `element_range`, its lines (`{"line_start": 12, "line_end": 20}`). The JSON carries the hunks and the file's lines; per-author totals (the text view's "Contributors") are computed by the text renderer and are not in the JSON. `detail` is the option's word, `normal` or `full`.

### 6. git_ownership

**Use case**: Commit-share ownership for a file, directory, or whole repository

**Schema**:
```json
{
  "contract_version": "1.1",
  "type": "git_ownership",
  "source": "src/app.py@HEAD",
  "source_type": "file",
  "path": "src/app.py",
  "ref": "HEAD",
  "total_commits": 12,
  "contributor_count": 3,
  "primary_author": {
    "name": "Alice", "email": "alice@example.com",
    "commits": 8, "share": 0.6667, "last_touch": "2026-06-18"
  },
  "last_touch": "2026-06-18",
  "authors": [
    {"name": "Alice", "email": "alice@example.com", "commits": 8, "share": 0.6667, "last_touch": "2026-06-18"},
    {"name": "Bob",   "email": "bob@example.com",   "commits": 4, "share": 0.3333, "last_touch": "2026-06-12"}
  ],
  "meta": {
    "analysis_kind": "commit-ownership",
    "known_limits": [
      "commit-share, not line-ownership — use --view blame for surviving-line attribution",
      "merge commits excluded by default (--merges on includes them)",
      "author identity is name+email — aliases / multiple emails count as distinct contributors"
    ]
  }
}
```

`source_type` is `"file"`, `"directory"`, or `"repository"` depending on the path. The `shallow_clone: true` key is added when the repository is a shallow clone.

### 7. git_timeline

**Use case**: Bucketed commit/author counts over time for a file, directory, or repository (`--view history --bucket week|month`)

**Schema**:
```json
{
  "contract_version": "1.1",
  "type": "git_timeline",
  "source": "src/app.py@HEAD",
  "source_type": "file",
  "path": "src/app.py",
  "ref": "HEAD",
  "bucket": "month",
  "buckets": [
    {"period": "2026-05", "commit_count": 4, "author_count": 2},
    {"period": "2026-06", "commit_count": 7, "author_count": 3}
  ],
  "commit_count": 11,
  "distinct_author_count": 3
}
```

`source_type` is `"file"`, `"directory"`, or `"repository"` depending on the
path (a directory resolves via the same subtree-oid mechanism as `git_file_history`).
`path` is `null` for the whole-repo case. Periods are `YYYY-MM` (`bucket=month`)
or ISO week `YYYY-Www` (`bucket=week`), sorted chronologically ascending.
Rendering (bars, charts, trend lines) is left to the consumer — this output
type is aggregated data only.

---

## Workflows

### Workflow 1: Repository Exploration

**Scenario**: Orient yourself in an unfamiliar repository

```bash
# 1. Get repository overview
reveal git://.

# 2. Check main branch activity
reveal git://.@main

# 3. View recent release
reveal git://.@v1.0.0

# 4. Find configuration files
reveal git config --view history

# 5. Read main entry point
reveal git://src/main.py@main

# 6. Understand authentication module
reveal git src/auth.py --view history

# 7. Find who wrote auth logic
reveal git src/auth.py --view blame
```

**Output**: Complete understanding of repository structure, activity, and ownership

---

### Workflow 2: Code Review Preparation

**Scenario**: Review changes before merging feature branch

```bash
# 1. Compare feature branch to main
reveal git://.@feature/login --limit 50

# 2. Filter commits by feature author
reveal git://.@feature/login --where author=Jane

# 3. Review specific file changes
reveal git://src/auth.py@feature/login

# 4. Compare with main branch version
reveal git://src/auth.py@main

# 5. Check file history for context
reveal git src/auth.py --view history --limit 20

# 6. See who else worked on this file
reveal git src/auth.py --view blame
```

**Output**: Full context for code review with history and attribution

---

### Workflow 3: Bug Investigation

**Scenario**: Find when a bug was introduced

```bash
# 1. Search commits mentioning "bug" or "fix"
reveal git . --where 'message~=bug|fix' --limit 100

# 2. Filter by affected file
reveal git src/payment.py --view history

# 3. Find suspicious commit
reveal git://.@abc1234

# 4. View file before the change
reveal git://src/payment.py@abc1234~1

# 5. View file after the change
reveal git://src/payment.py@abc1234

# 6. Check who made the change
reveal git src/payment.py --view blame --element process_payment
```

**Output**: Identify bug introduction commit and responsible code

---

### Workflow 4: Knowledge Transfer

**Scenario**: New developer needs to understand codebase ownership

```bash
# 1. Get repository overview (active contributors)
reveal git://.

# 2. Find main contributors to core module
reveal git src/core/ --view ownership

# 3. Identify API expert (most commits in api/)
reveal git . --view history --where 'message~=api' --limit 100

# 4. Check database expert
reveal git db/migrations/ --view history

# 5. Create ownership map
reveal git src/auth.py --view blame  # Auth expert
reveal git src/api.py --view blame   # API expert
reveal git src/db.py --view blame    # DB expert
```

**Output**: Map of code ownership and expertise

---

### Workflow 5: Release Notes Generation

**Scenario**: Generate release notes from commits

```bash
# 1. Get all commits since last release
reveal git . --where 'message~=feat|fix|breaking' --limit 200

# 2. Group by type (features, fixes, breaking)
reveal git . --where 'message~=^feat' --limit 100 > features.txt
reveal git . --where 'message~=^fix' --limit 100 > fixes.txt
reveal git . --view history --where 'message~=^breaking' --limit 100 > breaking.txt

# 3. Get commit details
reveal git://.@abc1234

# 4. Extract the commit list
reveal git://.@main --limit 100 --format=json | \
  jq '.commits[] | {hash, message}'
```

**Output**: Structured data for release notes

---

### Workflow 6: Dependency Analysis

**Scenario**: Understand who maintains critical dependencies

```bash
# 1. Find all commits touching requirements.txt
reveal git requirements.txt --view history

# 2. Identify dependency updaters
reveal git requirements.txt --view blame

# 3. Check for security-related changes
reveal git requirements.txt --view history --format=json | \
  jq '.commits[] | select(.message | test("security|cve|vuln"; "i"))'

# 4. Find who last updated specific dependency
reveal git requirements.txt --view blame --detail full | grep "flask=="
```

**Output**: Dependency maintenance history and ownership

---

## Integration Examples

### Integration 1: Combine with jq

```bash
# Extract commit hashes
reveal git://.@main --format=json | \
  jq -r '.commits[].hash'

# Get contributor statistics
reveal git://.@main --limit 1000 --format=json | \
  jq '[.commits[] | .author] | group_by(.) | map({author: .[0], commits: length}) | sort_by(.commits) | reverse'

```

### Integration 2: Generate Contribution Report

```bash
#!/bin/bash
# contributor-report.sh - Generate contributor statistics

BRANCH=${1:-main}
LIMIT=${2:-1000}

echo "Analyzing $BRANCH (last $LIMIT commits)..."

# Get commit data
DATA=$(reveal "git://.@$BRANCH" --limit "$LIMIT" --format=json)

# Top contributors
echo "Top Contributors:"
echo "$DATA" | jq -r '
  [.commits[] | {author: .author, email: .email}] |
  group_by(.author) |
  map({author: .[0].author, email: .[0].email, commits: length}) |
  sort_by(.commits) | reverse |
  .[] |
  "  \(.commits) commits - \(.author) <\(.email)>"
'

# Commit types (feat, fix, docs, etc.)
echo -e "\nCommit Types:"
echo "$DATA" | jq -r '
  [.commits[] | .message | capture("^(?<type>\\w+):") | .type] |
  group_by(.) |
  map({type: .[0], count: length}) |
  sort_by(.count) | reverse |
  .[] |
  "  \(.count) \(.type)"
'

# Activity timeline
echo -e "\nActivity by Month:"
echo "$DATA" | jq -r '
  [.commits[] | .date[0:7]] |
  group_by(.) |
  map({month: .[0], commits: length}) |
  sort_by(.month) |
  .[] |
  "  \(.month): \(.commits) commits"
'
```

### Integration 3: Find Code Hotspots

```bash
#!/bin/bash
# code-hotspots.sh - Find most-changed files

BRANCH=${1:-main}
LIMIT=${2:-500}

echo "Finding code hotspots on $BRANCH..."

# History entries carry no per-file data, so count file touches with git itself
git log "$BRANCH" -n "$LIMIT" --name-only --pretty=format: | sed '/^$/d' | sort | uniq -c | sort -rn | head -20

echo -e "\nThese files change frequently - potential refactoring targets"
```

### Integration 4: Automated Release Notes

```bash
#!/bin/bash
# release-notes.sh - Generate release notes from commits

LAST_TAG=$(git describe --tags --abbrev=0)
echo "Generating release notes since $LAST_TAG..."

# Features
echo "## Features"
reveal git . --view history --where 'message~=^feat:' --limit 100 --format=json | \
  jq -r '.commits[] | "- \(.message | split("\n")[0] | sub("^feat: "; ""))"'

# Fixes
echo -e "\n## Bug Fixes"
reveal git . --view history --where 'message~=^fix:' --limit 100 --format=json | \
  jq -r '.commits[] | "- \(.message | split("\n")[0] | sub("^fix: "; ""))"'

# Breaking Changes
echo -e "\n## Breaking Changes"
reveal git . --view history --where 'message~=BREAKING' --limit 100 --format=json | \
  jq -r '.commits[] | "- \(.message | split("\n")[0])"'

# Contributors
echo -e "\n## Contributors"
reveal git . --view history --limit 100 --format=json | \
  jq -r '[.commits[] | .author] | unique | .[] | "- \(.)"'
```

### Integration 5: Python Integration

```python
#!/usr/bin/env python3
import subprocess
import json
from datetime import datetime
from collections import Counter

def get_git_data(ref='main', limit=1000):
    """Get git commit data using reveal."""
    result = subprocess.run(
        ['reveal', f'git://.@{ref}', '--limit', str(limit), '--format=json'],
        capture_output=True,
        text=True
    )
    return json.loads(result.stdout)

def analyze_commits(data):
    """Analyze commit patterns."""
    commits = data.get('commits', [])

    # Contributor stats
    authors = Counter(c['author'] for c in commits)

    # Commit type stats (from conventional commits)
    types = Counter()
    for commit in commits:
        msg = commit['message']
        if ':' in msg:
            commit_type = msg.split(':')[0].strip()
            types[commit_type] += 1

    # Activity by day of week
    days = Counter()
    for commit in commits:
        # Parse date and get day of week
        # Simplified - would need proper date parsing
        days['weekday'] += 1

    return {
        'total_commits': len(commits),
        'contributors': dict(authors.most_common(10)),
        'commit_types': dict(types.most_common()),
        'first_commit': commits[-1] if commits else None,
        'last_commit': commits[0] if commits else None
    }

if __name__ == '__main__':
    print("Analyzing repository...")
    data = get_git_data('main', limit=1000)
    stats = analyze_commits(data)

    print(f"\nTotal commits: {stats['total_commits']}")
    print("\nTop contributors:")
    for author, count in stats['contributors'].items():
        print(f"  {count:3d} commits - {author}")

    print("\nCommit types:")
    for ctype, count in stats['commit_types'].items():
        print(f"  {count:3d} {ctype}")
```

### Integration 6: CI/CD Integration

```bash
#!/bin/bash
# .github/workflows/commit-checks.sh
# Validate commit messages in CI/CD

set -e

echo "Checking commits since main..."

# Get commits in this PR/branch
COMMITS=$(reveal git://. --view history --limit 50 --format=json)

# Check for conventional commit format
INVALID=$(echo "$COMMITS" | jq -r '
  [.commits[] | select(.message | test("^(feat|fix|docs|style|refactor|test|chore):") | not)] |
  .[] |
  "\(.hash): \(.message | split("\n")[0])"
')

if [ -n "$INVALID" ]; then
  echo "❌ Invalid commit messages found:"
  echo "$INVALID"
  echo ""
  echo "Commits must follow Conventional Commits format:"
  echo "  feat: add new feature"
  echo "  fix: correct bug"
  echo "  docs: update documentation"
  exit 1
fi

echo "✅ All commit messages valid"
```

---

## Performance & Best Practices

### Token Efficiency

git:// is optimized for AI agent consumption:

Default output sizes, measured on a repository with 4,000+ commits (about 4 bytes per token):

| Operation | Default cut | Output size |
|-----------|-------------|-------------|
| Repository overview | 10 branches, tags, commits | ~1,100 tokens |
| Branch history (`@ref`) | 20 commits | ~950 tokens |
| File history (`--view history`) | 50 commits (16 in the sample) | ~500 tokens |
| Blame summary | 5 key hunks | ~300 tokens |
| Blame, `detail=full` (201-line file) | every hunk | ~2,400 tokens |

**Why?**
- ✅ Structured JSON (not unstructured text)
- ✅ Progressive disclosure (overview → details)
- ✅ Semantic summarization (key hunks, not all lines)
- ✅ Token limits built-in (10/20/50 defaults)

### Performance Tips

1. **Use default limits**
   - Repository overview: 10 items per category (adequate for orientation)
   - Branch history: 20 commits (covers ~1-2 weeks typically)
   - File history: 50 commits (covers major changes)

2. **Progressive disclosure**
   ```bash
   # Start broad
   reveal git://.

   # Then specific
   reveal git://.@main

   # Then detailed
   reveal git src/app.py --view history
   ```

3. **Use summary blame (default)**
   ```bash
   # Summary: ~500 tokens
   reveal git src/app.py --view blame

   # Full: ~1500 tokens (only when needed)
   reveal git src/app.py --view blame --detail full
   ```

4. **Filter early**
   ```bash
   # Without filter: 1000 commits scanned
   reveal git://.@main --limit 1000

   # With filter: Only matching commits scanned
   reveal git://.@main --where author=John --limit 100
   ```

5. **Cache repository overview**
   ```python
   # Cache for 5 minutes in monitoring scripts
   cache_key = f"git_overview_{repo_path}"
   if cache_key not in cache or cache_age > 300:
       cache[cache_key] = get_git_overview()
   ```

### Best Practices

1. **Read-only operations**
   - git:// adapter is read-only by design
   - Safe for CI/CD and production analysis
   - No risk of modifying repository

2. **Use semantic blame for functions**
   ```bash
   # Instead of grepping line numbers
   reveal git src/app.py --view blame --element create_app

   # Not: grep -n "def create_app" && reveal git://src/app.py --view blame --detail full
   ```

3. **Combine filters for precision**
   ```bash
   # Good: Specific query
   reveal git://.@main --where author=John --where 'message~=auth' --limit 50

   # Bad: Overly broad
   reveal git://.@main --limit 1000 | grep -i john | grep -i auth
   ```

4. **Use JSON output for parsing**
   ```bash
   # Parse structured data
   reveal git://.@main --format=json | jq '.commits[0].hash'

   # Not: parse text output
   reveal git://.@main | awk '/hash:/ {print $2}'
   ```

5. **Leverage progressive disclosure**
   ```bash
   # Don't: Read entire file history for quick check
   reveal git src/app.py --view history --limit 1000

   # Do: Start small, expand if needed
   reveal git src/app.py --view history  # Default 50
   ```

---

## Troubleshooting

### Error: "pygit2 module not found"

**Problem**: pygit2 dependency not installed

**Solution**:
```bash
# Install with git extras
pip install "reveal-cli[git]"

# Note: pygit2 has system dependencies (libgit2)
# On Ubuntu/Debian:
sudo apt-get install libgit2-dev

# On macOS:
brew install libgit2
```

### "(git://) not applicable: Not a git repository" (exit 0)

**Problem**: Path is not a Git repository

**Solution**:
```bash
# Check if current directory is a git repo
git status

# If not, initialize or clone
git init
# OR
git clone https://github.com/user/repo.git

# Specify correct path
reveal git://path/to/repo
```

### Error: "Failed to open repository"

**Problem**: Repository is corrupted or inaccessible. The error ends with libgit2's own reason.

**`... is not owned by current user`** (a repo bind-mounted into a container, or checked out by
another UID): libgit2 applies git's `safe.directory` check. The error names the fix; run it as the
user reveal runs as:
```bash
git config --global --add safe.directory /path/to/repo
```

**Solution** (corruption):
```bash
# Check repository integrity
git fsck

# Fix common issues
git gc

# If corrupted, re-clone
mv repo repo.bak
git clone <url> repo
```

### Error: "File not found at <ref>: <path>" (exit 2)

**Problem**: The file is not in the repository's tree at that ref: a typo, or a file deleted
before it. A named thing that is not there is an invalid request (exit 2), not a finding.

**Solution**:
```bash
# A deleted file still has its history
reveal git path/to/file.py --view history

# Read it at a ref where it existed
reveal git://path/to/file.py@HEAD~5
```

### Error: "Cannot resolve ref: <name>" (exit 2)

**Problem**: Branch/tag/commit doesn't exist

**Solution**:
```bash
# List available branches
reveal git://.

# Check branch name
git branch -a

# Use correct ref
reveal git://.@main  # Not master if renamed
```

### Issue: Blame shows wrong function

**Problem**: Semantic blame can't find element

**Solution**:
```bash
# Check function name exactly
grep "def function_name" src/app.py

# Use exact name (case-sensitive)
reveal git src/app.py --view blame --element function_name

# For classes, use ClassName not classname
reveal git src/models.py --view blame --element User

# For methods, use the bare method name (the dotted Class.method form is not resolved)
reveal git src/models.py --view blame --element save
```

---

## Limitations

1. **Requires pygit2**
   - Not included in base reveal install
   - Has system dependencies (libgit2)
   - Install: `pip install "reveal-cli[git]"`

2. **Read-only operations**
   - No write operations (by design, for safety)
   - Cannot commit, push, merge, etc.
   - Use git CLI for modifications

3. **Semantic blame takes a bare element name**
   - `element=` works for any language reveal can outline (Python, JavaScript, ...)
   - Use the function, class or method name alone; `Class.method` is not resolved
   - An unknown element exits 2 naming it; a line range (`--element L10-L20`) names lines instead

4. **Performance with large repositories**
   - Very large repos (100k+ commits) can be slow
   - Use filters to reduce scan scope
   - Consider shallow clones for analysis

5. **Binary files**
   - Binary files show metadata only (no content)
   - Use `git show` for binary inspection
   - History and blame work for binary files

6. **Merge commits**
   - Merge commits show multiple parents
   - Use `git show <hash>` for merge details

7. **Submodules**
   - Submodules are not recursively inspected
   - Shows submodule commit hash only
   - Inspect submodules separately

---

## Tips & Best Practices

### 1. Start with Overview

```bash
# Always orient yourself first
reveal git://.

# Then drill into specifics
reveal git://.@main
reveal git src/app.py --view history
```

### 2. Use Semantic Blame for Code Review

```bash
# Answer "who owns this function?"
reveal git src/api.py --view blame --element handle_request

# Not: "who wrote line 42?"
reveal git src/api.py --view blame --detail full | grep "42:"
```

### 3. Filter for Precision

```bash
# Good: Specific query
reveal git . --where author=John --where 'message~=auth'

# Bad: Scan everything, filter later
reveal git . --limit 10000 | grep john
```

### 4. Use JSON for Scripting

```bash
# Parse structured output
reveal git://.@main --format=json | \
  jq '.commits[] | select(.message | test("^feat"))'
```

### 5. Progressive Blame

```bash
# Start with summary
reveal git src/app.py --view blame

# Drill into specific function if needed
reveal git src/app.py --view blame --element create_app

# Full detail only when necessary
reveal git src/app.py --view blame --detail full
```

### 6. Combine with Other Adapters

```bash
# Find complex functions, then blame them
reveal ast src --where 'complexity>10' --format=json | \
  jq -r '.results[].file' | sort -u | while read file; do
    echo "=== $file ==="
    reveal git "$file" --view blame
  done
```

### 7. Cache for Monitoring

```python
# Cache git overview (changes infrequently)
@cache(ttl=300)  # 5 minutes
def get_repo_stats():
    return get_git_data('.')
```

### 8. Use Refs Liberally

```bash
# Compare production vs development
reveal git://config/prod.yaml@production
reveal git://config/prod.yaml@develop

# View code at last release
reveal git://src/app.py@v1.0.0
```

---

## Related Documentation

- **AST Adapter**: `AST_ADAPTER_GUIDE.md` - Code structure analysis (find complex functions)
- **Diff Adapter**: `DIFF_ADAPTER_GUIDE.md` - Compare files/directories across refs
- **Metrics Adapter**: `METRICS_ADAPTER_GUIDE.md` - Codebase metrics and hotspots
- **Reveal Overview**: `../README.md` - Full reveal documentation

---

## FAQ

### Q: What Git versions are supported?

**A**: All modern Git versions (2.0+). reveal uses pygit2/libgit2 which supports Git 2.0+ features. Tested with Git 2.30+.

### Q: Can I use this on GitHub/GitLab without cloning?

**A**: No. git:// requires local repository access. Clone first:

```bash
git clone https://github.com/user/repo.git
cd repo
reveal git://.
```

### Q: How do I find who introduced a bug?

**A**:

```bash
# 1. Find commits mentioning "bug" or "fix"
reveal git . --where 'message~=bug|fix' --limit 100

# 2. Check file history
reveal git src/buggy.py --view history

# 3. Blame specific function
reveal git src/buggy.py --view blame --element buggy_function

# 4. View commit that changed it
reveal git://.@suspicious_hash
```

### Q: Can I search across all branches?

**A**: No directly. git:// queries one ref at a time. To search all branches:

```bash
# Get branch list
reveal git . --format=json | jq -r '.branches.recent[].name' | \
  while read branch; do
    echo "=== $branch ==="
    reveal "git://.@$branch" --where 'message~=search_term'
  done
```

### Q: How does semantic blame work?

**A**: Uses AST (Abstract Syntax Tree) to find function/class boundaries in Python files:

1. Parses Python file to AST
2. Finds function/class definition
3. Gets line range for that element
4. Runs blame on just those lines
5. Summarizes attribution

**Supported**: Python functions, classes, methods
**Not supported**: Other languages (yet)

### Q: What if pygit2 installation fails?

**A**: pygit2 requires libgit2 system library:

```bash
# Ubuntu/Debian
sudo apt-get install libgit2-dev python3-dev
pip install "reveal-cli[git]"

# macOS
brew install libgit2
pip install "reveal-cli[git]"

# Verify installation
python -c "import pygit2; print(pygit2.__version__)"
```

### Q: Can I analyze private repositories?

**A**: Yes, if you have local access. reveal works with local clones:

```bash
# Clone private repo with credentials
git clone https://token@github.com/private/repo.git
cd repo
reveal git://.
```

### Q: How do I export data for analysis?

**A**: Use JSON output:

```bash
# Export commit data
reveal git://.@main --limit 1000 --format=json > commits.json

# Analyze with jq, Python, R, etc.
cat commits.json | jq '.commits[] | {date, author, message}'
```

### Q: What's the difference between git:// and git log?

**A**:
- **git log**: Unstructured text output, verbose, hard to parse
- **git://**: Structured JSON, token-efficient, designed for AI agents and scripts
- **git://**: Progressive disclosure (overview → details)
- **git://**: Semantic operations (blame function, not line)

### Q: Can I compare two refs?

**A**: Not directly. Use two queries + diff tool:

```bash
# View file at two refs
reveal git://config.yaml@main --detail raw > main.txt
reveal git://config.yaml@develop --detail raw > develop.txt
diff main.txt develop.txt

# Or use diff:// adapter
reveal diff://git://app.py@main:git://app.py@develop   # code files only (compares functions, classes, imports)
```

### Q: How accurate is the blame attribution?

**A**: Very accurate. reveal uses libgit2's blame engine (same as `git blame`). Semantic blame finds the actual function/class boundaries using AST analysis.

### Q: Can I get commit diffs?

**A**: `git://.@<hash>` shows commit metadata but not changed files or diff stats. For what a commit changed in a file or directory:

```bash
# Diff of one file or directory in that commit
reveal git://src/app.py@abc1234 --view diff

# Diff stats and the full patch: use git
git show --stat abc1234
```

### Q: What about merge commits?

**A**: Merge commits show:
- Multiple parents (`commit.parents`)
- The merge message

For detailed merge analysis, use `git show <merge_commit>`.

### Q: How do I find hotspots (frequently changed files)?

**A**:

```bash
# History entries carry no per-file data; use git, or `reveal metrics <dir> --view hotspots` for ranked files
git log main -n 1000 --name-only --pretty=format: | sed '/^$/d' | sort | uniq -c | sort -rn | head -20
```

---

## Version History

- **v0.101.0**: the ownership view (today `--view ownership`) — commit-share ownership for file / directory / whole repo (`git_ownership` output type). Merge commits on request (today `--merges on`); a cap on the history walk (today `--scan-limit N`). Shallow-clone warning carried from blame.
- **v1.0** (2025-02-14): Initial comprehensive guide
  - 5 output types documented (git_repository, git_ref, git_file, git_file_history, git_file_blame); the guide now covers all 8 (adds git_file_structure, git_ownership, git_timeline)
  - Progressive disclosure pattern
  - Semantic blame for Python (any outlinable language since)
  - Commit filtering with operators
  - 6 complete workflows
  - Integration examples (jq, Python, CI/CD)
  - Performance optimization tips
  - 107 references consolidated

## See Also

- [IMPORTS_ADAPTER_GUIDE.md](IMPORTS_ADAPTER_GUIDE.md) - Import analysis and dependency checking
- [QUICK_START.md](../QUICK_START.md) - General reveal usage reference
