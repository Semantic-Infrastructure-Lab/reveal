---
title: The Reveal Help System
category: guide
help_topic: help
help_description: How the help system works (meta!)
help_category: dev_guides
---
# The Reveal Help System

**Purpose:** Understand how reveal's help system works
**Audience:** Users and contributors

---

## Overview

Reveal has a **three-tier help system** designed for different users and use cases:

1. **`--help`** - Traditional CLI reference (for humans typing commands)
2. **`--agent-help`** - AI agent reference (llms.txt standard)
3. **`help://`** - Progressive discovery system (explorable documentation)

---

## 1. Traditional CLI Help (`--help`)

**Purpose:** Quick reference for command-line flags and options

**Usage:**
```bash
reveal --help          # global flags in full; specialized groups collapsed (~3,300 tokens)
reveal help://flags      # every flag, including file- and adapter-specific groups (~8,300 tokens)
```

**Audience:** Human users typing commands manually

**Content:** Argparse output, itself progressively disclosed:
- Positional arguments and the four global groups (Output, Discovery,
  Navigation, Display) in full
- Specialized groups (Code analysis, Quality checks, Markdown, HTML, SSL,
  Nginx/cPanel, …) collapsed to a title plus a one-line flag digest
- Core examples and the subcommand list

Collapsed flags still **parse** normally — they are hidden from the help text
and the usage block, not disabled. `reveal help://flags` renders everything.

**When to use:** Need to know what flags exist or basic command syntax

---

## 2. AI Agent Reference (`--agent-help`)

**Purpose:** Task-based patterns optimized for AI code assistants

**Usage:**
```bash
reveal --agent-help           # The first screen (~1,700 tokens); reveal help://agent/full for the complete guide (~49,000 tokens)
```

**Audience:** AI agents (Claude Code, Copilot, Cursor, etc.)

**Content:** one screen of at most 150 lines, generated at runtime from the command registry
(`reveal/cli/help_screen.py`): the command model, the path reads, one line per live
subcommand (its `COMMANDS` entry's `role`, `rung`, `starter` and summary, grouped by ladder rung and role),
"How options work" and the exit codes. A new subcommand reaches it by declaring those fields; the
starters run in the executable-docs fixture. `help://agent/full` is the hand-written reference
(`AGENT_HELP.md`): task patterns, adapter reference, troubleshooting.

**Philosophy:** "When you need to do X, use Y" (not "explore to discover")

**When to use:**
- AI agent needs to understand how to use reveal
- Want task-oriented examples
- Need patterns that actually work

**llms.txt Standard:** Follows the llms.txt convention for CLI tools (like /robots.txt for LLMs)

---

## 3. Progressive Discovery (`help://`)

**Purpose:** Explorable, runtime documentation system

**Usage:**
```bash
reveal help://                # List all topics
reveal help://ast             # Learn about ast:// adapter
reveal help://adapters        # Summary of all adapters
reveal help://agent           # Same as --agent-help (the generated first screen)
reveal help://schemas         # Machine-readable adapter schemas (AI agents)
reveal help://schemas/ast     # Schema for ast:// (query params, output types)
reveal help://schemas/ast/ast_query    # One output type's full JSON-Schema
reveal help://schemas/ast/full         # Unsummarized schema payload
reveal help://examples        # Canonical query recipes by task
reveal help://examples/quality  # Recipes for code quality analysis
reveal help://search --match <term>  # Full-text search across guides/adapters/examples (--limit N: more than 20 hits)
```

**Audience:** Humans exploring capabilities, developers

**Content:**
- **Dynamic:** URI adapter documentation (auto-discovered)
- **Static:** Markdown guides (bundled files)
- **Generated:** Summaries and indexes

**Architecture:**
- **Source attribution** - Shows where help comes from
- **Token costs** - Estimates for AI agents
- **Categorization** - Organized by type (adapters, guides, best practices)
- **Progressive** - Start broad, drill down as needed

**When to use:**
- Want to explore what's available
- Need deep dive on specific feature
- Looking for examples and workflows
- Discovering new adapters

---

## How They Work Together

### For Humans:
```bash
# Quick CLI reference
reveal --help                    # What flags exist?

# Explore capabilities
reveal help://                   # What can reveal do?
reveal help://ast                # How does ast:// work?

# Learn best practices
reveal help://tricks             # Power user workflows
reveal help://anti-patterns      # Common mistakes
```

### For AI Agents:
```bash
# Bootstrap understanding
reveal --agent-help              # Get agent orientation (~1,700 tokens; help://agent/full for the complete guide)

# Discover adapter capabilities programmatically
reveal help://schemas            # List all adapters with schemas
reveal help://schemas/ast        # Query parameters, output types, examples for ast://
reveal help://schemas/ast --format=json  # Machine-readable (preferred for agents)

# Get canonical task-oriented query recipes
reveal help://examples           # List all task categories
reveal help://examples/quality   # Recipes for code quality analysis
reveal help://examples/security  # Recipes for security analysis
```

---

## help:// System Architecture

### Directory Structure
```
reveal/docs/
├── AGENT_HELP.md                          # help://agent/full (complete reference; --agent-help is generated)
├── QUICK_START.md
├── WHY_REVEAL.md
├── INDEX.md
├── adapters/                              # Per-adapter guides (help://ast, help://markdown, …)
│   ├── AST_ADAPTER_GUIDE.md
│   ├── CALLS_ADAPTER_GUIDE.md
│   ├── DEPENDS_ADAPTER_GUIDE.md
│   ├── NGINX_GUIDE.md
│   └── ...  (27 adapter guides total)
├── guides/                                # Feature and workflow guides
│   ├── RECIPES.md                         # help://recipes
│   ├── CONFIGURATION_GUIDE.md
│   ├── MCP_SETUP.md
│   ├── QUERY_SYNTAX_GUIDE.md
│   └── ...  (15 guides total)
└── development/                           # Contributor/maintainer docs
    ├── ADAPTER_AUTHORING_GUIDE.md         # help://adapter-authoring
    ├── HELP_SYSTEM_GUIDE.md               # (this file)
    ├── OUTPUT_CONTRACT.md
    └── ...  (10 development docs total)
```

### Content Sources

**Dynamic Content** (Runtime Discovery):
- URI adapter documentation (`help://ast`, `help://env`, etc.)
- Generated from adapter `get_help()` methods
- Auto-updates when new adapters registered

**Static Content** (Markdown Files):
- AI agent guide (`help://agent/full`)
- Feature guides (`help://reveal-guide`, `help://markdown`)
- Best practices (`help://tricks`, `help://anti-patterns`)
- Development (`help://adapter-authoring`)

**Generated Content**:
- `--agent-help` / `help://agent` - The first screen, from the command registry
- `help://adapters` - Summary of all URI adapters
- `help://` - Main index with categorization

### Source Attribution

Help topics show where content comes from. The one exception is the generated first screen (bare `reveal`, `--agent-help`, `help://agent`), which has no source file to name.

**For static guides:**
```markdown
<!-- Source: guides/RECIPES.md | Type: Static Guide | Access: reveal help://tricks -->
```

**For adapters:**
```markdown
**Source:** ast.py adapter (dynamic)
**Type:** URI Adapter
**Access:** reveal help://ast
```

**For main index:**
```markdown
## 📦 DYNAMIC CONTENT (Runtime Discovery)
Source: Live adapter registry
Updates: Automatic when new adapters added

## 📄 STATIC GUIDES (Markdown Files)
Source: reveal/ and reveal/adapters/ directories
Location: Bundled with installation
```

---

## Adding New Help Content

### Adding a New URI Adapter

1. Create adapter with `get_help()` method:
```python
class MyAdapter(ResourceAdapter):
    @staticmethod
    def get_help() -> Dict[str, Any]:
        return {
            'name': 'my',
            'description': 'Does something cool',
            'syntax': 'my://<path>',
            'examples': [
                {'uri': 'my://example', 'description': 'Example usage'}
            ]
        }
```

2. Register adapter with the decorator:
```python
@register_adapter('my')
class MyAdapter(ResourceAdapter):
    ...
```

3. **That's it!** `help://my` now works automatically

### Adding a New Static Guide

1. Create a markdown file anywhere under `reveal/docs/`, with YAML frontmatter
   (all `help_*` fields are read from the file itself — never from a parallel
   Python dict):
```markdown
---
title: My Guide
help_topic: my-guide          # optional: canonical topic if the filename-derived one isn't right
help_description: One-line description shown in the help:// index
help_category: feature_guides # one of VALID_HELP_CATEGORIES (reveal/adapters/help.py); omit to keep it reachable but out of the index
---
```

   The index's token cost is measured from the file (`_guide_token_estimate`), not typed.

2. Name it `MY_FEATURE_GUIDE.md` (or `*GUIDE.md`) and it's **auto-discovered** —
   no code change needed. The topic name is derived from the filename
   (`MY_FEATURE_GUIDE.md` → `my-feature`).

3. Only add an entry to `HelpAdapter.STATIC_HELP` in `reveal/adapters/help.py`
   if you need a friendlier alias, or the file doesn't end in `GUIDE.md`
   (e.g. `QUICK_START.md`, `AGENT_HELP.md`):
```python
STATIC_HELP = {
    # ... existing entries ...
    'my-guide': 'MY_GUIDE.md'
}
```

   A subcommand's topic is not added here: when `help://<subcommand>` should open
   something other than the same-named adapter's guide, set `help_guide=` on its
   `COMMANDS` entry in `reveal/cli/invocation.py` (`HelpAdapter.static_help_map()`
   merges both). A shared guide such as `SUBCOMMANDS_GUIDE.md` opens on the
   `## reveal <name>` section.

4. **Done!** `help://my-guide` now works, and shows up in the `help://` index
   if `help_category` is set.

---

## Design Principles

### 1. Progressive Disclosure
Start broad, drill down as needed. Don't force users to load everything.

**Good:**
```bash
reveal help://examples/quality  # A task's recipes (~350 tokens)
reveal help://quick             # Intent router (~1,600 tokens) — cheapest orientation
reveal --agent-help             # Agent orientation (~1,700 tokens)
reveal help://schemas/ast       # One adapter's query syntax (~1,030 tokens)
```

**Bad:**
```bash
reveal help://agent/full    # Everything at once (~49,000 tokens)
```

Every expensive tier has a cheaper default with a drill-down beneath it:

| Broad | Drill-down |
|-------|-----------|
| `--help` (~3,300) | `help://flags` (~8,300) |
| `help://schemas/<adapter>` | `help://schemas/<adapter>/<output_type>`, `/full` |
| `--agent-help` (~1,700) | `help://agent/full` (~49,000) |
| `help://<guide>` | `help://<guide>/full`, `--section NAME` |

Costs above measured on v0.110.0. They drift as adapters and guides are added —
re-measure with `reveal <entry> | wc -c` (÷4 for tokens) rather than trusting
these numbers indefinitely.

### 2. Source Attribution
Always show where content comes from. No mystery meat.

### 3. Token Awareness
Show estimated token costs for AI agents. Help them make informed decisions.

### 4. Realistic Usage
**For AI agents:** Give patterns that work, not exploration hints
**For humans:** Make it explorable and discoverable

### 5. Self-Documenting
New adapters auto-appear in help://. No manual catalog updates needed.

### 6. Clear Separation
- **--help**: CLI flags (humans)
- **--agent-help**: Task patterns (AI agents)
- **help://**: Progressive discovery (both)

Each has a clear purpose. No overlap, no confusion.

---

## Examples of Good Help Design

### Example 1: ast:// Adapter Help

```python
@staticmethod
def get_help() -> Dict[str, Any]:
    return {
        'name': 'ast',
        'description': 'Query code as an AST database',
        'syntax': 'reveal ast <path> [--where EXPR]...',
        'filters': {
            'complexity>N': 'Find functions with complexity > N',
            'lines>N': 'Find functions with > N lines',
            'name=pattern': 'Wildcard name matching'
        },
        'examples': [
            {
                'uri': "reveal ast ./src --where 'complexity>10'",
                'description': 'Find complex functions'
            }
        ],
        'try_now': [
            "reveal ast . --where 'complexity>5'",
            "reveal ast src/ --where 'name=test_*'"
        ]
    }
```

**Why this is good:**
- Clear syntax documentation
- Filter reference table
- Working examples
- Try-now commands (copy-paste ready)

### Example 2: Agent Help Structure

```markdown
## Task: "Find where X is implemented"

**Pattern:**
```bash
# Find functions by name pattern
reveal ast ./src --where 'name=*authenticate*'
```

**Why this works:** AST queries don't require reading files.
```

**Why this is good:**
- Task-oriented (not feature-oriented)
- Concrete command
- Explanation of why it works

---

## Troubleshooting

**Q: My new adapter doesn't appear in `help://`**

A: Check:
1. Adapter decorated with `@register_adapter('scheme')`?
2. Adapter has `get_help()` static method?
3. `get_help()` returns dict with 'name' and 'description'?

**Q: Static guide not showing up**

A: Check:
1. File exists under `reveal/docs/`?
2. Filename ends in `GUIDE.md` (auto-discovered), or added to `HelpAdapter.STATIC_HELP`?
3. `help_category` set in the file's frontmatter to one of `VALID_HELP_CATEGORIES` (otherwise it's reachable by topic but hidden from the index)?

**Q: Help rendering looks wrong**

A: Check `reveal/rendering/adapters/help.py` - may need to update `_render_help_list_mode()` categorization

**Q: Token costs seem off**

A: A guide's cost in the help:// index is measured from the file (`_guide_token_estimate()` in `reveal/adapters/help.py`). A size typed in prose next to a `help://` or `--agent-help` reference is checked by `tests/test_help_token_claims_back1610.py`; re-measure it with `reveal <ref> | wc -c` (chars / 4).

---

## Future Enhancements

**Possible improvements:**
- ~~Search within help~~ — shipped (BACK-1023): `reveal help://search --match <term>`, see §3 above.
- Version-specific help (`help://ast@v0.20`)
- Language-specific examples (`help://ast?lang=python`)
- Interactive examples (`help://ast --try`)
- Help diffing (`help://diff?from=v0.20&to=v0.23`)

**If you're implementing one of these:**
1. Update this guide
2. Add to CHANGELOG.md
3. Update ROADMAP.md if major feature

---

## Related Documentation

- **Implementation:** `reveal/adapters/help.py` (adapter logic)
- **Rendering:** `reveal/rendering/adapters/help.py` (display logic)
- **Content Files:** `reveal/docs/*.md` (static guides)
- **Agent Guide:** `reveal/docs/AGENT_HELP.md` (AI agent reference)

## See Also

- [ADAPTER_AUTHORING_GUIDE.md](ADAPTER_AUTHORING_GUIDE.md) - Create help-enabled adapters
- [AGENT_HELP.md](../AGENT_HELP.md) - AI agent reference guide
- [RECIPES.md](../guides/RECIPES.md) - Task-based workflows
- [README.md](../README.md) - Documentation hub
