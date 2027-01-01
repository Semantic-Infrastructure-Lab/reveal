---
title: Diff Adapter Guide (diff://)
category: guide
---
# Diff Adapter Guide (diff://)

---

## Table of Contents

1. [Overview](#overview)
2. [Quick Start](#quick-start)
3. [Core Features](#core-features)
4. [URI Syntax](#uri-syntax)
5. [Comparison Types](#comparison-types)
6. [Git Integration](#git-integration)
7. [Element-Specific Diffs](#element-specific-diffs)
8. [Directory Comparison](#directory-comparison)
9. [Output Format](#output-format)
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

The **diff://** adapter provides semantic structural comparison between two reveal-compatible resources. Unlike traditional line-level diff tools (like `diff` or `git diff`), it compares structure and semantics, making it ideal for understanding functional changes in code: which functions, classes, imports, interfaces, structs, enums and types were added, removed or modified. It compares code structure only; see [What diff:// does not compare](#what-diff-does-not-compare).

**Primary Use Cases**:
- Pre-commit validation (check uncommitted changes)
- Code review workflow (compare branches, commits)
- Refactoring validation (verify complexity improvements)
- Migration validation (ensure no functionality lost)
- Merge impact assessment (compare branches before merge)

**Key Capabilities**:
- Semantic diff (compares structure, not just text)
- File-to-file comparison
- Directory comparison (aggregates all files)
- Git integration (compare commits, branches, working tree)
- Element-specific diff (functions, classes, methods)
- Complexity delta tracking (detect complexity changes)
- Line count delta tracking

**Design Philosophy**:
- **Semantic over textual**: Understands code structure, not just text
- **Adapter-agnostic**: Works with any reveal-compatible resource
- **Progressive disclosure**: Summary first, then details
- **Two-level output**: Counts (summary) + changes (details)
- **Actionable insights**: Shows what changed functionally, not just textually

---

## Quick Start

### 1. Compare Two Files

```bash
reveal diff app.py backup/app.py
```

**Returns**: Structural differences (functions added/removed/modified, complexity changes)

### 2. Compare Current File to Git Version

```bash
reveal diff git://HEAD~1/app.py app.py
```

**Returns**: Changes since last commit (pre-commit validation)

### 3. Compare Two Git Branches

```bash
reveal diff git://main/app.py git://feature/app.py
```

**Returns**: Changes between branches (code review)

### 4. Compare Directories

```bash
reveal diff src/ backup/src/
```

**Returns**: Aggregated changes across all files in both directories

### 5. Compare Specific Function

```bash
reveal diff app.py old.py/handle_request
```

**Returns**: Changes to specific function across versions

### 6. Compare Git Branches (Full)

```bash
reveal diff git://main/. git://feature/.
```

**Returns**: All changes between branches (merge impact assessment)

---

## Core Features

### 1. Semantic Structural Diff

**Traditional diff** (line-level):
```diff
- def foo():
-   x = 1
-   y = 2
-   return x + y
+ def foo(): return 1 + 2
```

**Semantic diff** (structure-level):
```
🔧 Functions:

  ~ foo
      Complexity: 3 → 1 (-2)
      Lines: 4 → 1 (-3)
```

**Why semantic matters**:
- **Focus on functional changes**: What changed semantically, not just textually
- **Ignore formatting**: Refactoring doesn't show as large diff
- **Complexity tracking**: Detect if code got more/less complex
- **Structure awareness**: Understands functions, classes, modules

---

### 2. Adapter-Agnostic Comparison

Works with any resource whose structure has functions, classes or imports (see [What diff:// does not compare](#what-diff-does-not-compare)):

| Left Resource | Right Resource | Use Case |
|---------------|----------------|----------|
| `app.py` | `backup/app.py` | File comparison |
| `src/` | `backup/src/` | Directory comparison |
| `git://HEAD~1/app.py` | `app.py` | Pre-commit validation |
| `git://main/.` | `git://feature/.` | Branch comparison |

**Pattern**: `reveal diff LEFT RIGHT`, one word per side (the URI `diff://LEFT:RIGHT` names the same pair)

---

### 3. Git Integration

Compare across git commits, branches, working tree:

**Git URI format**: `git://<ref>/<path>`

**Examples**:
```bash
# Current file vs last commit
reveal diff git://HEAD~1/app.py app.py

# Current file vs HEAD (uncommitted changes)
reveal diff git://HEAD/app.py app.py

# Branch comparison
reveal diff git://main/app.py git://feature/app.py

# Full directory across branches
reveal diff git://main/. git://develop/.

# File 3 commits ago vs current
reveal diff git://HEAD~3/app.py app.py
```

**Note**: Git URIs use `path@ref` format internally but are written as `git://ref/path` in diff:// adapter

---

### 4. Two-Level Output

**Level 1: Summary** (counts per element kind, `+added -removed ~modified`), then
**Level 2: Details** (one entry per change), for example `reveal diff a.py b.py`:
```
======================================================================
Structure Diff: a.py → b.py
======================================================================

📊 Summary:

  Functions:  +1 -1 ~2
  Imports:  +1 -0

🔧 Functions:

  + newf
      Line 13
      (a, b)
      [NEW - 4 lines, complexity 3]

  - gone
      Line 14
      ()
      [REMOVED]

  ~ UserModel.save
      Complexity: 1 → 2 (+1)
      Lines: 2 → 4 (+2)
      Line: 4 → 5

  ~ handle_request
      Complexity: 3 → 1 (-2)
      Lines: 6 → 2 (-4)
      Line: 7 → 10

📥 Imports:

  + import sys
```

A method is named by its class (`UserModel.save`); in a directory diff each entry is followed
by its file, `+ newf  (sub/m.py)`.

**Symbols**:
- `+` = Added
- `-` = Removed
- `~` = Modified
- `(+N)` / `(-N)` after a change = the delta (negative complexity means simpler)

---

### 5. Element-Specific Diff

Compare individual functions, classes, or methods:

```bash
# Compare specific function
reveal diff app.py old.py/handle_request

# Compare specific class
reveal diff models.py backup/models.py/UserModel

# Compare method in class
reveal diff api.py old_api.py/APIHandler.process_request
```

**Use when**:
- Focus on specific functionality
- Ignore unrelated changes
- Verify refactoring didn't change behavior
- Compare specific implementation across versions

---

### 6. Complexity Delta Tracking

Every function entry in `.diff.functions` now carries top-level complexity fields:

| Field | Added | Removed | Modified |
|-------|-------|---------|----------|
| `complexity_before` | `null` | prior value | prior value |
| `complexity_after` | new value | `null` | new value |
| `complexity_delta` | new value | −prior value | after − before |

On an added function `complexity_delta` is its whole complexity, so a "complexity increase" filter
also fires on any new function above the threshold; add `.change == "modified"` to compare like with like.

A side whose function has no measure (one recovered from a parse error, a label of a batch file) is `null`, and so is
`complexity_delta`. In `jq` null is less than 0, so a filter for functions that got simpler is written
`(.complexity_delta // 0) < 0`.

**Filter by complexity spike in JSON output**:
```bash
# Functions that got >5 more complex (CI gate pattern)
reveal diff git://main/. git://HEAD/. --format json | \
  jq '.diff.functions[] | select(.complexity_delta > 5)'

# The rules on the same range's changed files
reveal check --changed main..feature
```

**Output** (text, for a modified function):
```
  ~ process_data
      Complexity: 12 → 6 (-6)
      Lines: 85 → 45 (-40)
```

**Interpretation**:
- **Complexity reduced**: Good (refactoring worked)
- **Complexity increased**: Review (might indicate added functionality or over-complication)
- **Lines reduced**: Often good (more concise)
- **Lines increased**: Neutral (might be documentation, error handling)

**Thresholds**:
- **Complexity >10**: High complexity, consider refactoring
- **Complexity reduced by >50%**: Significant improvement
- **Complexity increased by >50%**: Significant increase, review carefully

---

### 7. Directory Aggregation

Compare entire directories, aggregates all changes:

```bash
reveal diff src/ backup/src/
```

**How it works**:
1. Recursively finds all analyzable files in both directories
2. Matches elements by file (relative path) and name
3. Aggregates every file's changes into one summary and one list per element kind
4. Names each entry's file: after the name in text, `file` in JSON

**Skips**:
- Directories on reveal's skip list (`.git`, `node_modules`, `__pycache__`, ...) and anything `.gitignore` hides; other dot-directories are compared
- Binary and other non-analyzable files (images, videos, etc.)

**A file that could not be analyzed** (unreadable, or its analyzer failed, such as a notebook that is not valid
JSON) is named in an `analysis_failed` warning on its side. The other files are still compared, and the answer exits
3, as `ast` and `metrics` do on the same tree: the missing file's elements may show as added or removed.

**Example output** (the `a.py` → `b.py` change above, made in both `x.py` and `sub/m.py`):
```
📊 Summary:

  Functions:  +2 -2 ~4
  Imports:  +2 -0

🔧 Functions:

  + newf  (sub/m.py)
      Line 13
      (a, b)
      [NEW - 4 lines, complexity 3]

  + newf  (x.py)
      ...

  - gone  (sub/m.py)
      Line 14
      ()
      [REMOVED]
  ...
```

---

## URI Syntax

### Basic Syntax

```
reveal diff LEFT RIGHT[/ELEMENT]
```

The URI `diff://LEFT:RIGHT[/ELEMENT]` names the same pair as one resource, with the same answer and exit code.

**Components**:
- **LEFT**: First resource to compare (a path or a reveal URI)
- **RIGHT**: Second resource to compare
- **ELEMENT** (optional): Specific element to compare (function, class, method), after the right side

A side that does not exist exits 2, and so do a side that is a file `reveal FILE` refuses (a picture: `No analyzer found for
file: logo.png`) and an element neither side has (the answer lists the names both sides have). Both sides are judged, so it does
not matter which side that is or what the other one holds. Then a side that could not be read exits 3. A folder against a file
exits 2 and names both kinds: compare two files, or two folders (`reveal diff src/ app.py/NAME` still compares one element, which
is found by its name on each side). Only when both sides can
be read does one with no functions, classes or imports (JSON, Markdown, plain text such as a `README` or `Makefile`) decline the
pair, exit 0. diff takes one option, `--exclude PATTERN`, which prunes a directory pair's walk on both sides.

---

### URI Types

#### File Paths

```bash
# Relative paths
reveal diff app.py backup/app.py

# Absolute paths
reveal diff /home/user/app.py /home/user/backup/app.py

# Mixed paths
reveal diff ./src/main.py /opt/legacy/main.py
```

---

#### Directory Paths

```bash
# Relative directories
reveal diff src/ backup/src/

# Absolute directories
reveal diff /home/user/project/src/ /home/user/backup/src/

# Current directory
reveal diff ./ backup/.
```

**Note**: Trailing slashes optional but recommended for clarity

---

#### Git URIs

```bash
# Current file vs git ref
reveal diff git://HEAD~1/app.py app.py

# Two git refs
reveal diff git://main/app.py git://feature/app.py

# Full directory
reveal diff git://HEAD/. git://main/.

# Specific commit
reveal diff git://abc123/file.py file.py
```

**Git ref syntax**:
- `HEAD`: Current commit
- `HEAD~1`: 1 commit ago
- `HEAD~3`: 3 commits ago
- `main`: Branch name
- `abc123`: Commit SHA

---

#### Adapter URIs

`diff://` accepts any registered adapter URI on either side, but a side with no functions,
classes or imports (`env://`, `sqlite://`, `mysql://`, JSON/YAML/Markdown) is declined as not
applicable; see [What diff:// does not compare](#what-diff-does-not-compare).

---

### Element Paths

```bash
# Function in file
reveal diff app.py old.py/handle_request

# Class in file
reveal diff models.py backup/models.py/UserModel

# Method in class
reveal diff api.py old_api.py/APIHandler.process_request
```

**Element path syntax**: `<file-uri>/<element-path>`

**Element path components**:
- Function name: `function_name`
- Class name: `ClassName`
- Method: `ClassName.method_name`

---

## Comparison Types

### 1. File to File

**Syntax**:
```bash
reveal diff file1.py file2.py
```

**Use cases**:
- Compare working file to backup
- Compare current version to previous version
- Verify manual edits didn't break structure

**Example**:
```bash
echo 'def foo(): return 42' > v1.py
printf 'def foo(): return 42\ndef bar(): return 99\n' > v2.py
reveal diff v1.py v2.py
```

**Output**:
```
📊 Summary:

  Functions:  +1 -0

🔧 Functions:

  + bar
      Line 2
      ()
      [NEW - 1 line, complexity 1]
```

---

### 2. Directory to Directory

**Syntax**:
```bash
reveal diff dir1/ dir2/
```

**Use cases**:
- Compare project versions
- Verify migration completeness
- Compare production vs staging code

**Example**:
```bash
reveal diff src/ backup/src/
```

**Output**: Aggregated changes across all files

---

### 3. Git Commit Comparison

**Syntax**:
```bash
reveal diff git://ref1/path git://ref2/path
```

**Use cases**:
- Code review (compare feature branch to main)
- Release validation (compare releases)
- Regression check (compare versions)

**Example**:
```bash
# Compare file across commits
reveal diff git://HEAD~1/app.py git://HEAD/app.py

# Compare branches
reveal diff git://main/src/ git://feature/src/
```

---

### 4. Working Tree Validation

**Syntax**:
```bash
reveal diff git://HEAD/path path
```

**Use cases**:
- Pre-commit validation
- Check uncommitted changes
- Verify refactoring before commit

**Example**:
```bash
# Check uncommitted changes
reveal diff git://HEAD/app.py app.py

# Full project check
reveal diff git://HEAD/. ./
```

---

### What diff:// does not compare

`diff://` compares **code structure**: every element category an analyzer extracts. Functions,
classes and imports have their own comparison (signature, complexity, bases, methods); every other
category (Go and TypeScript interfaces, Rust structs, enums and traits, TypeScript type aliases, C#
properties, shell variables, ...) is compared by element name, and an element whose fields other
than its position changed is `modified`. JSON `summary` and `diff` carry one key per category either
side has.

It never reports a silent clean. When two files differ in nothing it compares, for
example a Python module-level constant (`X = 1` vs `X = 2`; Python's analyzer extracts no constants)
or a body edit below the function change thresholds, the text output still says "No structural
changes detected" and then warns that the files differ (`meta.warnings` entry of type
`not_compared` in JSON); compare the text to see the change. Beside other
changes, the same warning names the functions whose body edit is not listed and the files that also changed
outside every element. A category whose items carry no name
is listed as not compared when it differs. Directory diffs (plain or `git://REF/dir`) aggregate every category.

A resource whose structure has no functions, classes or imports is declined: diff:// answers "not applicable" (exit 0,
`applicable: false` in JSON, with the reason) instead of comparing, so it never reports a clean
result it did not compute. This covers:

| Resource | Checked | Result |
|----------|---------|--------|
| `sqlite://a.db` vs `sqlite://b.db` (different tables and columns) | run with two real databases | `not applicable: diff:// compares functions, classes and imports; ...` |
| `env://` vs `env://HOME` | run | `not applicable` |
| two JSON, YAML or Markdown files | run with `.json`, `.yaml` and `.md` pairs | `not applicable` |
| `mysql://host1/db` vs `mysql://host2/db` | URI parsing and the compare step only; running it requires a live MySQL connection | not run here. `mysql://` returns a server health overview (a path segment that is not a known element, such as a database name, falls back to that overview) or the data of a known element such as `/tables`; neither has functions, classes or imports, so no schema drift is reported |

To compare databases, environments or config files, diff each side's own output with the shell
instead, for example `diff <(reveal sqlite:///db1.db --format json) <(reveal sqlite:///db2.db --format json)`
(see `reveal help://sqlite`, "With diff (Schema Comparison)"). Expect path and size lines to differ too.

---

## Git Integration

### Git URI Format

**Format**: `git://<ref>/<path>`

**Components**:
- **ref**: Git reference (HEAD, branch name, commit SHA)
- **path**: Path to file/directory within git tree

**Examples**:
```bash
git://HEAD/app.py          # app.py at HEAD
git://HEAD~1/src/          # src/ directory 1 commit ago
git://main/README.md       # README.md on main branch
git://abc123/config.yaml   # config.yaml at commit abc123
git://feature/refactor/.   # All files on feature/refactor branch
```

---

### Git Reference Types

| Reference | Example | Description |
|-----------|---------|-------------|
| **HEAD** | `git://HEAD/file.py` | Current commit |
| **HEAD~N** | `git://HEAD~3/file.py` | N commits ago |
| **Branch** | `git://main/file.py` | Branch name |
| **Tag** | `git://v1.0.0/file.py` | Tag name |
| **Commit SHA** | `git://abc123/file.py` | Specific commit |

---

### Common Git Workflows

#### Pre-Commit Validation

Check what will be committed:

```bash
# Single file
reveal diff git://HEAD/app.py app.py

# Full project
reveal diff git://HEAD/. ./

# Specific directory
reveal diff git://HEAD/src/ src/
```

**Use in pre-commit hook**:
```bash
#!/bin/bash
# .git/hooks/pre-commit

reveal diff git://HEAD/. . --format json | \
  jq -e '.summary.functions.modified + .summary.classes.modified < 50' >/dev/null
if [ $? -ne 0 ]; then
  echo "Too many elements modified (>50), breaking into smaller commits"
  exit 1
fi
```

---

#### Code Review (Branch Comparison)

Compare feature branch to main:

```bash
# Full comparison
reveal diff git://main/. git://feature/.

# Specific file
reveal diff git://main/app.py git://feature/app.py

# Specific directory
reveal diff git://main/src/ git://feature/src/
```

---

#### Release Validation

Compare releases to verify changes:

```bash
# Compare release tags
reveal diff git://v1.0.0/. git://v1.1.0/.

# Compare release to main
reveal diff git://v1.0.0/src/ git://main/src/
```

---

#### Regression Check

Compare current version to older version:

```bash
# Compare to 10 commits ago
reveal diff git://HEAD~10/. ./

# Compare to specific old commit
reveal diff git://abc123/app.py app.py
```

---

### Git URI Best Practices

1. **Use relative paths when possible**:
   ```bash
   # ✅ Good
   reveal diff git://HEAD/app.py app.py

   # ❌ Verbose
   reveal diff git://HEAD/app.py ./app.py
   ```

2. **Compare same path across refs**:
   ```bash
   # ✅ Clear
   reveal diff git://main/app.py git://feature/app.py

   # ❌ Confusing (different files)
   reveal diff git://main/app.py git://feature/utils.py
   ```

3. **Use meaningful refs**:
   ```bash
   # ✅ Clear intent
   reveal diff git://main/. git://feature/.

   # ❌ Unclear
   reveal diff git://abc123/. git://def456/.
   ```

---

## Element-Specific Diffs

### What Are Elements?

**Elements**: Individual code units (functions, classes, methods)

**Why element-specific diffs**:
- Focus on specific functionality
- Ignore unrelated file changes
- Verify refactoring didn't change behavior
- Compare implementations across versions

---

### Element Types

| Element Type | Syntax | Example |
|--------------|--------|---------|
| **Function** | `file/function_name` | `app.py/handle_request` |
| **Class** | `file/ClassName` | `models.py/User` |
| **Method** | `file/Class.method` | `api.py/API.process` |

---

### Function Comparison

```bash
# Compare function across files
reveal diff app.py old.py/handle_request

# Compare function across git versions (the element follows a git:// right side too)
reveal diff git://main/app.py git://feature/app.py/handle_request

# Compare function in working tree vs HEAD
reveal diff git://HEAD/app.py app.py/process_data
```

**Example output** (`reveal diff old.py app.py/handle_request`):
```
~ Element 'handle_request' was MODIFIED

  depth:
    - 3
    + 2

  signature:
    - (request)
    + (request, options=None)

  line_count:
    - 5
    + 4

  body:
    --- old
    +++ new
    @@ -1,5 +1,4 @@
    -def handle_request(request):
    -    if request:
    -        if request.ok:
    -            return 1
    -    return 0
    +def handle_request(request, options=None):
    +    if not request or not request.ok:
    +        return 0
    +    return 1
```

The body is compared as source text. When a side has no readable source (a directory, another adapter),
an unchanged verdict says `body not compared` instead of claiming the elements are identical.

An element that only moved (an edit above it shifted its lines) is UNCHANGED, as in the structure
diff: the message names the move (`it moved from line 2 to line 5`) and JSON lists the old and new
positions under `moved`. A moved element that also changed is MODIFIED and lists `line`/`line_end`
with the other changes.

---

### Class Comparison

```bash
# Compare class across files
reveal diff models.py backup/models.py/UserModel

# Compare class across git versions
reveal diff git://HEAD~1/models.py models.py/UserModel
```

**Example output** (a class diff lists each changed field, then a unified diff of the class body):
```
~ Element 'UserModel' was MODIFIED

  line_end:
    - 5
    + 8

  line:
    - 3
    + 4

  body:
    --- old
    +++ new
    @@ -1,3 +1,5 @@
     class UserModel:
         def save(self):
    -        return 1
    +        if self:
    +            return 1
    +        return 2
```

---

### Method Comparison

```bash
# Compare method across files
reveal diff api.py old_api.py/APIHandler.process_request

# Compare method across branches
reveal diff git://main/api.py git://refactor/api.py/API.handle
```

**Example output** (`reveal diff a.py b.py/UserModel.save`, trimmed):
```
~ Element 'UserModel.save' was MODIFIED

  complexity:
    - 1
    + 2

  line_count:
    - 2
    + 4

  body:
    --- old
    +++ new
    @@ -1,2 +1,4 @@
         def save(self):
    -        return 1
    +        if self:
    +            return 1
    +        return 2
```

---

### Element Path Resolution

**How reveal finds elements**:
1. Parse file structure (functions, classes, methods)
2. Match element path to structure
3. Extract element from both resources
4. Compare structures

**Path matching**:
- Case-sensitive
- Exact match required
- Nested elements use dot notation (`Class.method`); a bare method name matches the first method of that name

---

## Directory Comparison

### How Directory Diffs Work

1. **File discovery**: Recursively find all analyzable files
2. **Pairing**: Match elements by file (relative path) and name
3. **Aggregation**: Combine all changes into one summary and one list per element kind
4. **Attribution**: Each entry names its file (after the name in text, `file` in JSON)

---

### What Gets Compared

**Included**:
- Python files (`.py`)
- JavaScript files (`.js`, `.jsx`, `.ts`, `.tsx`)
- Source files in supported languages
- Configuration files (when structured)

**Excluded**:
- Binary files (images, videos, executables)
- Directories on reveal's skip list (`.git`, `node_modules`, `__pycache__`, ...) and anything
  `.gitignore` hides. Other dot-directories (`.github`, a `.hid/`) are compared.

---

### Example Directory Diff

```bash
reveal diff src/ backup/src/
```

**Output**: the same layout as a file diff, one aggregated list per element kind, each
entry followed by its file (trimmed):
```
📊 Summary:

  Functions:  +2 -2 ~4
  Imports:  +2 -0

🔧 Functions:

  + newf  (sub/m.py)
      Line 13
      (a, b)
      [NEW - 4 lines, complexity 3]
  ...
  - gone  (x.py)
      Line 14
      ()
      [REMOVED]
  ...
  ~ handle_request  (x.py)
      Complexity: 3 → 1 (-2)
      Lines: 6 → 2 (-4)
      Line: 7 → 10

📥 Imports:

  + import sys  (sub/m.py)
  + import sys  (x.py)
```

Imports are matched by file and text, so the same import added in two files counts twice
and each entry names its file (`file` in JSON); an import moved from one file to another
is removed from the first and added to the second.

---

### Directory Diff Metrics

**Summary metrics** (per element kind: functions, classes, imports, and any other category):
- **+N**: N elements added across all files
- **-M**: M elements removed across all files
- **~K**: K elements modified across all files

There is no per-file count; group the JSON entries by `file` for one
(`jq '.diff.functions | group_by(.file) | map({file: .[0].file, changes: length})'`).

---

## Output Format

### Summary Format

**Counts**, one line per element kind with changes (unchanged elements are not counted; `~K` is printed only when something was modified):
```
📊 Summary:

  Functions:  +N -M ~K
  Classes:  +N -M ~K
  Imports:  +N -M
```

---

### Detail Format

**Added elements**:
```
  + newf
      Line 13
      (a, b)
      [NEW - 4 lines, complexity 3]
```

**Removed elements**:
```
  - gone
      Line 14
      ()
      [REMOVED]
```

**Modified elements**:
```
  ~ handle_request
      Signature:
        - (request)
        + (request, options)
      Complexity: 8 → 4 (-4)
      Lines: 45 → 32 (-13)
      Line: 7 → 10
```

---

### JSON Output Format

```bash
reveal diff app.py old.py --format json
```

**Actual structure** (`type` is `diff_comparison`; there is no unified top-level `changes` array — added/removed/modified entries are split into `diff.functions`, `diff.classes`, and `diff.imports`, and `summary` is nested per element kind rather than a flat `{added, removed, modified, unchanged}`):
```json
{
  "contract_version": "1.1",
  "type": "diff_comparison",
  "source": "app.py vs old.py",
  "source_type": "runtime",
  "left": {"uri": "app.py", "type": "unknown"},
  "right": {"uri": "old.py", "type": "unknown"},
  "summary": {
    "functions": {"added": 3, "removed": 1, "modified": 4},
    "classes": {"added": 0, "removed": 0, "modified": 0},
    "imports": {"added": 0, "removed": 0}
  },
  "diff": {
    "functions": [
      {
        "change": "added",
        "name": "new_feature",
        "line": 15,
        "signature": "()",
        "complexity": 3,
        "line_count": 15,
        "complexity_before": null,
        "complexity_after": 3,
        "complexity_delta": 3
      },
      {
        "change": "modified",
        "name": "process",
        "changes": {
          "complexity": {"old": 8, "new": 4, "delta": -4},
          "line_count": {"old": 45, "new": 32, "delta": -13}
        },
        "left": {"name": "process", "line": 10, "complexity": 8, "...": "..."},
        "right": {"name": "process", "line": 10, "complexity": 4, "...": "..."},
        "complexity_before": 8,
        "complexity_after": 4,
        "complexity_delta": -4
      }
    ],
    "classes": [],
    "imports": []
  }
}
```

An **element diff** (`reveal diff app.py old.py/process --format json`) has `type`
`diff_element`; the verdict is `change` (`added`, `removed`, `modified` or `unchanged`). An
element on neither side is a failed lookup: an `error` with `available_elements`, exit 2.
`modified` carries `changes` (`{field: {old, new}}`, including `body` when
only the source text differs) plus `left`/`right`; `added`/`removed` carry `element`:
```json
{
  "contract_version": "1.1",
  "type": "diff_element",
  "source": "diff://app.py:old.py/process",
  "source_type": "runtime",
  "meta": {"warnings": [], "errors": []},
  "change": "modified",
  "name": "process",
  "changes": {"complexity": {"old": 8, "new": 4}},
  "left": {"name": "process", "line": 10, "complexity": 8},
  "right": {"name": "process", "line": 10, "complexity": 4}
}
```

A method's `name` is qualified by its class (`UserModel.save`). In a directory diff every entry
also has `file`, its path relative to the compared directory.

Any other element category either side has (`interfaces`, `structs`, `enums`, `types`, ...) adds a
`summary` entry `{"added", "removed", "modified"}` and a `diff` list of `{"change", "name", "line"}`
entries, with `changes` (`{field: {old, new}}`) on a `modified` one. When the sides differ in
something no category covers, `meta.warnings` carries `{"type": "not_compared", "message": ...}`.

---

## Detailed Workflows

### Workflow 1: Pre-Commit Validation

**Scenario**: Check uncommitted changes before committing

**Steps**:

```bash
# Step 1: Check what changed
reveal diff git://HEAD/src/ src/

# Step 2: Review complexity changes
reveal diff git://HEAD/src/ src/ --format json | \
  jq '.diff.functions[] | select(.complexity_delta > 5)'

# Step 3: Verify specific files
reveal diff git://HEAD/app.py app.py

# Step 4: Commit if acceptable
git add .
git commit -m "Refactored app logic"
```

**Automation** (pre-commit hook):
```bash
#!/bin/bash
# .git/hooks/pre-commit

# Check if complexity increased significantly
RESULT=$(reveal diff git://HEAD/. . --format json)
COMPLEXITY_INCREASE=$(echo "$RESULT" | jq '[.diff.functions[] | select(.complexity_delta > 5)] | length')

if [ "$COMPLEXITY_INCREASE" -gt 0 ]; then
  echo "⚠️  Warning: $COMPLEXITY_INCREASE functions with significant complexity increase"
  echo "$RESULT" | jq -r '.diff.functions[] | select(.complexity_delta > 5) | "  - \(.name): complexity +\(.complexity_delta)"'

  read -p "Continue anyway? (y/n) " -n 1 -r
  echo
  if [[ ! $REPLY =~ ^[Yy]$ ]]; then
    exit 1
  fi
fi
```

---

### Workflow 2: Code Review (Branch Comparison)

**Scenario**: Review what changed in a feature branch before merging

**Steps**:

```bash
# Step 1: Full branch comparison
reveal diff git://main/. git://feature/.

# Step 2: Check specific critical files
reveal diff git://main/src/core/ git://feature/src/core/

# Step 3: Review specific function changes
reveal diff git://main/app.py git://feature/app.py/process_data

# Step 4: Verify complexity improvements
reveal diff git://main/. git://feature/. --format json | \
  jq '.diff.functions[] | select(.change == "modified" and (.complexity_delta // 0) < 0)'

# Step 5: Generate review report
{
  echo "# Code Review: feature → main"
  echo ""
  echo "## Summary"
  reveal diff git://main/. git://feature/.
  echo ""
  echo "## Complexity Improvements"
  reveal diff git://main/. git://feature/. --format json | \
    jq -r '.diff.functions[] | select(.change == "modified" and (.complexity_delta // 0) < 0) | "- \(.name): complexity \(.complexity_before) → \(.complexity_after)"'
} > review-report.md
```

---

### Workflow 3: Refactoring Validation

**Scenario**: Verify refactoring improved code without changing behavior

**Steps**:

```bash
# Step 1: Create backup before refactoring
cp -r src/ src.backup/

# Step 2: Perform refactoring
# ... make changes ...

# Step 3: Compare complexity
reveal diff src.backup/ src/ --format json | \
  jq '.diff.functions[] | {name, complexity_delta}'

# Step 4: Verify expected improvements
reveal diff src.backup/main.py src/main.py/complex_function

# Step 5: Validate specific functions unchanged semantically
reveal diff src.backup/api.py src/api.py/critical_handler
```

**Success criteria**:
- Complexity reduced (negative delta)
- Lines reduced (more concise)
- No new functions added (pure refactoring)
- Critical functions unchanged

---

### Workflow 4: Migration Validation

**Scenario**: Ensure no functionality lost during migration

**Steps**:

```bash
# Step 1: Compare directory structures
reveal diff legacy_system/ new_system/

# Step 2: Verify all functions migrated
reveal diff legacy_system/ new_system/ --format json | \
  jq '.diff.functions[] | select(.change == "removed")'

# Expected: Empty (no removed functions)

# Step 3: Compare specific modules
reveal diff legacy_system/auth.py new_system/auth.py

# Step 4: Verify critical functions
reveal diff legacy_system/core.py new_system/core.py/initialize

# Step 5: Generate migration report
{
  echo "# Migration Validation Report"
  echo ""
  echo "## Summary"
  reveal diff legacy_system/ new_system/
  echo ""
  echo "## Missing Functions (CRITICAL)"
  reveal diff legacy_system/ new_system/ --format json | \
    jq -r '.diff.functions[] | select(.change == "removed") | "⚠️  \(.name)"'
} > migration-report.md
```

---

### Workflow 5: Release Validation

**Scenario**: Verify changes between releases before deployment

**Steps**:

```bash
# Step 1: Compare release tags
reveal diff git://v1.0.0/. git://v1.1.0/.

# Step 2: Review breaking changes
reveal diff git://v1.0.0/src/api/ git://v1.1.0/src/api/

# Step 3: Check complexity trends
reveal diff git://v1.0.0/. git://v1.1.0/. --format json | \
  jq '.diff.functions[] | select(.complexity_delta > 0)'

# Step 4: Verify expected features added
reveal diff git://v1.0.0/. git://v1.1.0/. --format json | \
  jq '.diff.functions[] | select(.change == "added")'

# Step 5: Generate release notes
{
  echo "# Release Notes: v1.1.0"
  echo ""
  echo "## New Features"
  reveal diff git://v1.0.0/. git://v1.1.0/. --format json | \
    jq -r '.diff.functions[] | select(.change == "added") | "- \(.name)"'
  echo ""
  echo "## Improvements"
  reveal diff git://v1.0.0/. git://v1.1.0/. --format json | \
    jq -r '.diff.functions[] | select(.change == "modified" and (.complexity_delta // 0) < 0) | "- \(.name): complexity reduced by \(-1 * .complexity_delta)"'
} > RELEASE_NOTES.md
```

---

## Performance Considerations

### Operation Timing

| Operation | Typical Duration | Notes |
|-----------|-----------------|-------|
| File-to-file | 0.1-0.5s | Fast (single file parse) |
| Element-specific | 0.1-0.3s | Fast (element extraction) |
| Directory (small) | 0.5-2s | Moderate (10-20 files) |
| Directory (large) | 2-10s | Slower (50-100 files) |
| Git comparison | 0.5-3s | Moderate (reads git objects; nothing is checked out) |

---

### Optimization Strategies

#### 1. Use Element-Specific Diffs When Possible

```bash
# ❌ Expensive: Compare full files
reveal diff app.py old.py

# ✅ Fast: Compare specific function
reveal diff app.py old.py/handle_request
```

**Performance gain**: 3-5x faster

---

#### 2. Filter Files in Directory Comparisons

```bash
# ❌ Slow: Compare all files
reveal diff src/ backup/src/

# ✅ Faster: Compare specific subdirectory
reveal diff src/core/ backup/src/core/
```

**Performance gain**: Proportional to directory size reduction

---

#### 3. Use JSON Output for Programmatic Processing

```bash
# ✅ Efficient: JSON for automation
reveal diff app.py old.py --format json | jq '.summary'
```

**Benefit**: Client-side filtering, reduced output processing

---

#### 4. Cache Git Comparisons

```bash
#!/bin/bash
# Cache git diff results for dashboards

CACHE_FILE="/tmp/git-diff-cache.json"
CACHE_TTL=3600  # 1 hour

if [ ! -f "$CACHE_FILE" ] || [ $(($(date +%s) - $(stat -c %Y "$CACHE_FILE"))) -gt $CACHE_TTL ]; then
  reveal diff git://main/. git://develop/. --format json > "$CACHE_FILE"
fi

cat "$CACHE_FILE"
```

---

## Limitations

### Current Limitations

1. **Language support**
   - **Supported**: every language reveal has an analyzer for (`reveal help://languages`) is compared structurally
   - **Not applicable**: resources with no functions, classes or imports are declined (see below)

2. **Git integration dependency**
   - **Requirement**: the `pygit2` Python package (`pip install "reveal-cli[git]"`)
   - **Impact**: git objects are read directly, nothing is checked out; without pygit2 a `git://` side fails with `git:// support requires pygit2`

3. **Binary file comparison**
   - **Limitation**: Binary files are not compared: skipped in a directory, refused (exit 2) when named as a side
   - **Impact**: Can't detect changes in images, executables
   - **Workaround**: Use traditional diff tools for binary files

4. **Large file performance**
   - **Issue**: Files >10,000 lines may be slow to parse
   - **Impact**: Directory diffs with many large files can take >10s
   - **Workaround**: Use element-specific diffs or filter to smaller directories

5. **No inline diff visualization**
   - **Limitation**: Shows structural changes, not line-by-line diff
   - **Impact**: Can't see exact line changes
   - **Workaround**: Use `git diff` or `diff` for line-level diffs

6. **Only code structure is compared**
   - **Limitation**: resources without functions, classes or imports (`env://`, `sqlite://`,
     `mysql://`, JSON/YAML files) are declined as
     not applicable
   - **Impact**: the result is `applicable: false`, not a comparison; nothing was diffed
   - **Workaround**: diff each side's own output with the shell `diff`; see
     [What diff:// does not compare](#what-diff-does-not-compare)

---

### Design Limitations (Intentional)

1. **Semantic over textual**: Intentionally ignores formatting, comments
2. **Structure-focused**: Not a replacement for line-level diff tools
3. **No modification**: Read-only (doesn't apply changes)

---

## Error Messages

### Common Errors and Solutions

#### Error: "File not found: nope.py"

Printed as `Error (reveal diff): File not found: nope.py` (exit 2).

**Meaning**: One or both resources don't exist

**Solutions**:
```bash
# Verify file paths
ls -la app.py backup/app.py

# Check absolute paths
reveal diff /home/user/app.py /home/user/backup/app.py

# Verify git ref
git rev-parse HEAD~1
```

---

#### Error: "diff does not compare a folder against a file: src is a folder, app.py is a file"

Printed with exit 2.

**Meaning**: One side is a folder and the other one a file; their elements cannot be matched

**Solutions**:
```bash
# Name the file inside the folder
reveal diff src/app.py app.py
```

---

#### Error: "Not a git repository: app.py"

Printed as `Error (reveal diff): Not a git repository: <path>` (exit 2), for `git://app.py@HEAD` and `git://HEAD/app.py` alike.

**Meaning**: A git side was named in a folder that is in no git repository

---

#### Error: "Cannot resolve ref: nosuchref"

Printed as `Error (reveal diff): Cannot resolve ref: <ref>` (exit 2), as `reveal git FILE@REF` prints it.
A path that is not in the tree at that ref prints `Path not found in <ref>: <path>` (exit 2).

**Meaning**: Git reference doesn't exist (branch, commit, tag)

**Solutions**:
```bash
# List available branches
git branch -a

# List tags
git tag

# Verify commit exists
git log --oneline -10
```

---

#### Error: "Element 'X' not found"

Printed as `Error (reveal diff): Element 'X' not found` followed by
`Available elements: UserModel.save, handle_request, ...` (exit 2).

**Meaning**: The element exists on neither side (one side only is an added/removed verdict, not an error)

**Solutions**:
```bash
# List available elements
reveal app.py

# Check element name spelling
# (case-sensitive, exact match required; methods as Class.method)

# Verify element exists in both files
reveal app.py handle_request
reveal old.py handle_request
```

---

#### "(diff_comparison://) not applicable: diff:// compares functions, classes and imports; ..."

Not an error: exit 0, and JSON `{"type": "diff_comparison", "applicable": false, "reason": "..."}`.

**Meaning**: A side has no functions, classes or imports (JSON, YAML, Markdown, `env://`, `sqlite://`, ...)

**Solutions**:
- Diff each side's own output with the shell `diff`
- See [What diff:// does not compare](#what-diff-does-not-compare)

---

## Tips & Best Practices

### 1. Use Semantic Diff for Refactoring Validation

```bash
# ✅ Before committing refactored code
reveal diff git://HEAD/app.py app.py

# Verify complexity improved
reveal diff git://HEAD/app.py app.py --format json | \
  jq '.diff.functions[] | select(.change == "modified" and (.complexity_delta // 0) < 0)'
```

**Why**: Semantic diff shows if refactoring actually improved code

---

### 2. Compare Directories for Migration Validation

```bash
# ✅ Ensure all functions migrated
reveal diff old_system/ new_system/ --format json | \
  jq '.diff.functions[] | select(.change == "removed")'

# Expected: Empty (no removed functions)
```

**Why**: Aggregated view catches missing migrations

---

### 3. Use Element-Specific Diffs for Code Review

```bash
# ✅ Focus on specific function
reveal diff git://main/app.py git://feature/app.py/critical_handler

# Review only changed logic
```

**Why**: Filters out noise, focuses on relevant changes

---

### 4. Pre-Commit Hook for Complexity Checks

```bash
#!/bin/bash
# .git/hooks/pre-commit

# Alert if complexity increased significantly
reveal diff git://HEAD/. . --format json | \
  jq -e '[.diff.functions[] | select(.complexity_delta > 10)] | length > 0' > /dev/null

if [ $? -eq 0 ]; then
  echo "⚠️  Warning: Significant complexity increase detected"
  exit 1
fi
```

**Why**: Prevents accidental complexity increases

---

### 5. Use JSON Output for Automation

```bash
# ✅ Programmatic analysis
reveal diff app.py old.py --format json | \
  jq '.summary.functions'
```

**Why**: Easy parsing, integration with monitoring tools

---

### 6. Compare Branches Before Merging

```bash
# ✅ Pre-merge validation
reveal diff git://main/. git://feature/.

# Check impact scope
```

**Why**: Understand merge impact before committing

---

### 7. Do Not Use diff:// as a Drift Alarm for Databases or Environments

```bash
# ✅ Diff each side's own output (diff:// on the two databases answers "not applicable")
diff <(reveal sqlite:///a.db --format json) <(reveal sqlite:///b.db --format json)
```

**Why**: a monitor built on `diff://` for `sqlite://`, `mysql://` or `env://` never compares anything: it gets "not applicable" every run
(see [What diff:// does not compare](#what-diff-does-not-compare)).

---

### 8. Generate Release Notes from Diffs

```bash
# ✅ Automated release notes
reveal diff git://v1.0.0/. git://v1.1.0/. --format json | \
  jq -r '.diff.functions[] | select(.change == "added") | "- \(.name)"' > RELEASE_NOTES.md
```

**Why**: Accurate, automated documentation

---

### 9. Verify Refactoring Didn't Change Behavior

```bash
# ✅ Check specific critical functions unchanged
reveal diff before.py after.py/critical_function

# Should show: complexity reduced, but signature/behavior unchanged
```

**Why**: Ensure refactoring maintains functionality

---

### 10. Compare Environments Outside diff://

`env://` is declined as not applicable under `diff://`; export each environment's variables and use
the shell `diff` on the two listings.

**Why**: config mismatches between environments are a common deployment failure, and `diff://`
never compares them

---

## Integration Examples

### 1. jq Integration

**Extract added functions**:
```bash
reveal diff app.py old.py --format json | \
  jq '.diff.functions[] | select(.change == "added")'
```

**Count complexity improvements**:
```bash
reveal diff app.py old.py --format json | \
  jq '[.diff.functions[] | select(.change == "modified" and (.complexity_delta // 0) < 0)] | length'
```

**Find functions with high complexity increase**:
```bash
reveal diff app.py old.py --format json | \
  jq '.diff.functions[] | select(.complexity_delta > 5)'
```

---

### 2. Python Integration

```python
import subprocess
import json

def compare_files(left, right):
    """Compare two files and return structured diff."""
    result = subprocess.run(
        ['reveal', f'diff://{left}:{right}', '--format', 'json'],
        capture_output=True,
        text=True
    )

    data = json.loads(result.stdout)

    fns = data['diff']['functions']
    return {
        'summary': data['summary']['functions'],
        'added': [c for c in fns if c['change'] == 'added'],
        'removed': [c for c in fns if c['change'] == 'removed'],
        'modified': [c for c in fns if c['change'] == 'modified'],
        'improvements': [c for c in fns
                         if c['change'] == 'modified' and (c.get('complexity_delta') or 0) < 0]
    }

# Compare files
diff = compare_files('app.py', 'old.py')
print(f"Summary: +{diff['summary']['added']} -{diff['summary']['removed']} ~{diff['summary']['modified']}")
print(f"Improvements: {len(diff['improvements'])}")
```

---

### 3. Pre-Commit Hook

```bash
#!/bin/bash
# .git/hooks/pre-commit - Validate complexity before committing

echo "Checking code complexity..."

RESULT=$(reveal diff git://HEAD/. . --format json)
COMPLEXITY_INCREASE=$(echo "$RESULT" | jq '[.diff.functions[] | select(.complexity_delta > 10)] | length')

if [ "$COMPLEXITY_INCREASE" -gt 0 ]; then
  echo "⚠️  Error: $COMPLEXITY_INCREASE functions with significant complexity increase (>10)"
  echo "$RESULT" | jq -r '.diff.functions[] | select(.complexity_delta > 10) | "  ❌ \(.name): complexity +\(.complexity_delta)"'
  echo ""
  echo "Please refactor or justify complexity increase."
  exit 1
fi

echo "✅ Complexity check passed"
```

---

### 4. GitHub Actions Integration

```yaml
name: Code Quality Check

on:
  pull_request:
    branches: [ main ]

jobs:
  complexity-check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
        with:
          fetch-depth: 0

      - name: Install reveal
        run: pip install reveal-cli

      - name: Compare branches
        run: |
          reveal diff git://origin/main/. . --format json > diff-result.json

      - name: Check complexity increases
        run: |
          INCREASES=$(jq '[.diff.functions[] | select(.complexity_delta > 5)] | length' diff-result.json)
          if [ "$INCREASES" -gt 0 ]; then
            echo "⚠️ Warning: $INCREASES functions with significant complexity increase"
            jq -r '.diff.functions[] | select(.complexity_delta > 5) | "- \(.name): +\(.complexity_delta)"' diff-result.json
          fi

      - name: Generate summary
        run: |
          jq '.summary' diff-result.json > summary.json

      - name: Upload results
        uses: actions/upload-artifact@v3
        with:
          name: diff-analysis
          path: diff-result.json
```

---

### 5. Release Notes Generation

```bash
#!/bin/bash
# generate-release-notes.sh - Generate release notes from diff

FROM_TAG="$1"
TO_TAG="$2"

if [ -z "$FROM_TAG" ] || [ -z "$TO_TAG" ]; then
  echo "Usage: $0 <from-tag> <to-tag>"
  exit 1
fi

{
  echo "# Release Notes: $TO_TAG"
  echo ""
  echo "## Summary"
  reveal diff git://$FROM_TAG/. git://$TO_TAG/.
  echo ""
  echo "## New Features"
  reveal diff git://$FROM_TAG/. git://$TO_TAG/. --format json | \
    jq -r '.diff.functions[] | select(.change == "added") | "- **\(.name)**: \(.line_count) lines, complexity \(.complexity)"'
  echo ""
  echo "## Improvements"
  reveal diff git://$FROM_TAG/. git://$TO_TAG/. --format json | \
    jq -r '.diff.functions[] | select(.change == "modified" and (.complexity_delta // 0) < 0) | "- **\(.name)**: complexity reduced by \(-1 * .complexity_delta)"'
  echo ""
  echo "## Breaking Changes"
  reveal diff git://$FROM_TAG/. git://$TO_TAG/. --format json | \
    jq -r '.diff.functions[] | select(.change == "removed") | "- ⚠️ **\(.name)** removed"'
} > RELEASE_NOTES_$TO_TAG.md

echo "Release notes saved: RELEASE_NOTES_$TO_TAG.md"
```

---

## Related Documentation

### Reveal Adapter Guides
Related adapters are shown live via `reveal help://diff` (see its `## Next`
section) — sourced from reveal's adapter-relationship registry, so this
list can't go stale the way a hand-maintained one did.

### Reveal Core Documentation

- **[REVEAL_ADAPTER_GUIDE.md](REVEAL_ADAPTER_GUIDE.md)** - Reveal adapter reference
- **[ADAPTER_AUTHORING_GUIDE.md](../development/ADAPTER_AUTHORING_GUIDE.md)** - How to create adapters

---

## FAQ

### General Questions

**Q: What's the difference between diff:// and git diff?**

A: **diff://** provides semantic structural comparison (functions, classes, complexity). **git diff** provides line-level text comparison. Use diff:// for understanding functional changes, git diff for seeing exact line changes.

---

**Q: Can I compare binary files?**

A: No. diff:// only compares structured text files (code, config). Binary files are skipped. Use traditional tools like `cmp` or `diff` for binary comparison.

---

**Q: Does diff:// work with all programming languages?**

A: Every language reveal has an analyzer for (`reveal help://languages`) is compared structurally. A resource with no functions, classes or imports is declined as not applicable; there is no text-level fallback.

---

**Q: Can I compare more than 2 resources?**

A: No. diff:// compares exactly 2 resources. For multi-way comparison, use multiple diff commands.

---

### Git Integration Questions

**Q: What's the Git URI format?**

A: `git://<ref>/<path>` where `<ref>` is HEAD, branch name, tag, or commit SHA, and `<path>` is the file/directory path.

Example: `git://HEAD~1/app.py`, `git://main/src/`, `git://abc123/file.py`

---

**Q: How do I compare my working tree to HEAD?**

A: `reveal diff git://HEAD/file.py file.py`

This shows uncommitted changes (pre-commit validation).

---

**Q: Can I compare two different branches?**

A: Yes: `reveal diff git://main/. git://feature/.`

---

**Q: Why does Git comparison fail with "Cannot resolve ref: <ref>"?**

A: Git reference doesn't exist. Verify with `git branch -a` or `git tag`.

---

### Element-Specific Questions

**Q: How do I compare a specific function?**

A: `reveal diff app.py old.py/function_name`

Element path: `<file-uri>/<element-name>`

---

**Q: Can I compare a method inside a class?**

A: Yes: `reveal diff api.py old_api.py/ClassName.method_name`

Use dot notation for nested elements.

---

**Q: What if the element doesn't exist in one file?**

A: diff:// will show it as added (if only in right) or removed (if only in left).

---

### Directory Comparison Questions

**Q: How does directory comparison work?**

A: Recursively finds all analyzable files in both directories, compares each matching pair, aggregates results.

---

**Q: What files are excluded from directory diffs?**

A: Binary and non-analyzable files, directories on reveal's skip list (`.git`, `node_modules`, `__pycache__`, ...) and anything `.gitignore` hides. Other dot-directories are compared.

---

**Q: Can I compare specific subdirectories?**

A: Yes: `reveal diff src/core/ backup/src/core/`

Faster than full directory comparison.

---

### Output Format Questions

**Q: What does "Complexity: 8 → 4 (-4)" mean?**

A: Complexity went from 8 to 4; the delta in parentheses is negative, so the function got simpler.

Complexity measures cyclomatic complexity (branching, loops).

---

**Q: What do the symbols mean (+, -, ~)?**

A:
- `+` = Added
- `-` = Removed
- `~` = Modified

---

**Q: How do I get JSON output?**

A: `reveal diff app.py old.py --format json`

JSON is easier to parse programmatically.

---

### Performance Questions

**Q: Why is directory comparison slow?**

A: Must parse all files in both directories. Large codebases (>100 files) can take 5-10s.

Optimize by comparing specific subdirectories or using element-specific diffs.

---

**Q: Can I speed up git comparisons?**

A: Git comparisons read git objects through pygit2 (no checkout), so the cost is parsing; a whole large tree can take several seconds. Cache results if running repeatedly (dashboards, monitoring).

---

### Integration Questions

**Q: How do I use diff:// in pre-commit hooks?**

A: See [Pre-Commit Hook](#3-pre-commit-hook) example. Use `reveal diff git://HEAD/. ./` to check uncommitted changes.

---

**Q: Can I integrate with CI/CD?**

A: Yes. See [GitHub Actions Integration](#4-github-actions-integration). Use JSON output for programmatic analysis.

---

**Q: How do I generate release notes?**

A: See [Release Notes Generation](#5-release-notes-generation). Compare release tags and extract added/removed functions.

---

---
