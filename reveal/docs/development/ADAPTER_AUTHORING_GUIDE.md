---
title: Reveal Adapter Authoring Guide
category: guide
help_topic: adapter-authoring
help_description: Build your own adapters
help_category: dev_guides
---
# Reveal Adapter Authoring Guide

**For Extension/Plugin Authors**: How to create adapters with excellent help documentation

---

## Writing Adapters for External Projects

Domain-specific adapters (e.g., `trades://` for a trading system, `signals://` for signal configurations) often belong in *the project they serve*, not in reveal core. This section describes how that works and what's currently supported.

**Runnable example**: [`examples/plugin-adapters/tasks-adapter/`](../../../examples/plugin-adapters/tasks-adapter/README.md) is a complete, working `tasks://` plugin adapter (reads a plain markdown+YAML task file) laid out exactly as described below — a real package to read alongside this section rather than inferring the shape from prose alone.

### Plugin Discovery for Adapters (BACK-256 — shipped)

Reveal auto-discovers adapter packages from project-local and user-global directories. Domain-specific adapters can live in the project they serve rather than in reveal core.

Reveal auto-discovers adapter packages from:
- `<project>/.reveal/adapters/` — project-local (discovered when you `cd` into the project)
- `~/.reveal/adapters/` — user-global

> Project-local plugins run code from the repository, so they load only when you trust the project: set `REVEAL_TRUST_PROJECT_PLUGINS=/path/to/project` (several roots with `:`; `all` trusts every project) or list the root in `~/.config/reveal/trusted-projects`, one per line. An untrusted project's plugins are skipped with one `project_plugins_untrusted` warning naming this opt-in. User-global directories need no opt-in.

Each plugin is a **package directory** (not a single file), matching the structure of built-in adapters:

```
myproject/.reveal/adapters/
  myscheme/
    __init__.py      # from .adapter import MySchemeAdapter
    adapter.py       # @register_adapter('myscheme')
    renderer.py
  otherscheme/
    __init__.py
    adapter.py       # @register_adapter('otherscheme')
    renderer.py
```

**One import change required** when moving an adapter out of reveal core: replace relative imports with absolute:
```python
# Before (only works inside reveal core):
from ..base import ResourceAdapter, register_adapter, register_renderer
# After (works anywhere reveal is installed):
from reveal.adapters.base import ResourceAdapter, register_adapter, register_renderer
```

Internal package imports (`from .renderer import MyRenderer`) stay relative — those still work.

---

## Quick Start

### Minimal Adapter

```python
from reveal.adapters.base import ResourceAdapter, register_adapter

@register_adapter('myscheme')
class MyAdapter(ResourceAdapter):
    """Adapter for myscheme:// URIs.

    Examples:
        myscheme://resource        # Access a resource
        myscheme://resource/item   # Access specific item
    """

    # False = __init__ matches the canonical (resource, query) signature
    # below, so from_uri() constructs directly instead of guessing via a
    # try-chain. Default is True (legacy, deprecated) for backward compat
    # with adapters that predate this contract — always set False on new
    # adapters. See reveal/adapters/base.py's LEGACY_INIT docstring.
    LEGACY_INIT = False

    # Set True only if the resource (the part before '?') is a filesystem
    # path: the CLI then exits 1 with "Path not found" for a nonexistent one
    # instead of handing your adapter a typo to report as an empty result
    # (BACK-1321). Leave the default (False) for hosts, connection strings,
    # topics and other non-path resources.
    # RESOURCE_IS_PATH = True

    # Global CLI flags your adapter honors through a query param: {flag: fragment}.
    # The router appends the fragment when the flag is in effect (unless the URI
    # already sets that key), so `--all` and `?top=...` mean the same thing instead
    # of the flag being accepted and silently ignored (BACK-1229, BACK-1361, BACK-1379).
    # Flags that need a per-adapter declaration here: --all, --verbose, --since,
    # --until, --respect-gitignore off (spelled `respect_gitignore`); `{value}` in a fragment
    # is the flag's value. If your adapter walks a directory, filter the walk with
    # reveal.utils.gitignore.gitignore_filter(root) (git's own verdict; the router
    # applies --respect-gitignore off / ?respect_gitignore= to it for you) and declare
    # its entry here by spreading in reveal.utils.query_parser.respect_gitignore_flag(), the one
    # home of that fragment (never type it out). --sort/--limit are injected as
    # sort=/limit= with no declaration, but only take effect if your adapter applies them
    # (reveal/utils/query_control.py's ResultControl, as ast/stats/git do); otherwise list them
    # out of your schema so _warn_unknown_query_params reports them. If your resource cannot
    # carry a query key at all (it would swallow `?limit=2`), set
    # HONORS_RESULT_CONTROL = False on the adapter and the router strips them (BACK-1385).
    # An adapter with its own result cap declares 'limit': 'top={value}' and --limit becomes
    # that instead of limit= (--limit 0 is sent as top=1000000: your own top=0 may mean
    # "nothing"); declare it only if top= caps the default view, and warn in a mode that
    # ignores top= rather than dropping --limit in silence (BACK-1496). A noun with PARAM_SPECS
    # declares the answers that read each control instead, and the rest refuse it (BACK-2656).
    # --all sends the declared value, or 0 where the declared cap's zero means every row, the
    # value --limit 0 sends, so the two are one setting (BACK-2729).
    # CLI_QUERY_FLAGS = {'all': 'top=1000000', 'since': 'since={value}'}
    #
    # If your cap lives in the RENDERER (a `top:` kwarg on render_structure(), not a
    # query param get_structure() reads -- e.g. a per-section display limit), a query
    # fragment can't reach it. Set `ACCEPTS_TOP = True` on the renderer class instead;
    # cli/routing/uri.py's handle_uri forwards --all/--verbose there directly
    # (see reveal/adapters/overview.py's OverviewRenderer for the pattern, BACK-1226).
    # The same declaration makes the URI router reject a bad ?top= (negative, non-numeric,
    # fractional) with exit 2 before the adapter runs (BACK-1839); a subcommand's --top uses
    # argparse type=cli_display_limit from reveal/utils/query_parser.py.

    def __init__(self, resource: str = '', query: str = None, **kwargs):
        # super().__init__() sets self.resource/self.query/self.query_params
        # (empty dict) and the compose()/record_composed_error() accumulators
        # (BACK-1020) — call it first so int_param() and friends never hit an
        # AttributeError, then parse your own query params over the top:
        super().__init__(resource, query, **kwargs)
        if query:
            from reveal.utils.query_parser import parse_query_params
            # coerce=True is the convention every query-toolkit helper
            # (int_param(), boolean checks) assumes — skipping it means a
            # caller comparing `== 'true'` case-sensitively can silently
            # miss `?flag=True` (BACK-1018).
            self.query_params = parse_query_params(query, coerce=True)

    def get_structure(self, **kwargs):
        """Return structure of the resource."""
        return {
            'type': 'myscheme',
            'resource': self.resource,
            'items': ['item1', 'item2', 'item3']
        }

    def get_element(self, element_name: str, **kwargs):
        """Get specific element by name."""
        if element_name == 'item1':
            return {'name': 'item1', 'data': '...'}
        return None

    @staticmethod
    def get_schema():
        """Describe query params and output fields for introspection (reveal help://myscheme)."""
        return {
            'query_params': {
                'filter': {'type': 'string', 'description': 'Filter by name'}
            },
            'output_fields': {
                'type': {'type': 'string', 'description': 'Resource type'},
                'items': {'type': 'array', 'description': 'List of items'}
            }
        }

    @staticmethod
    def get_help():
        """Get help documentation for this adapter."""
        return {
            'name': 'myscheme',
            'description': 'Short one-line description of what this does',
            'syntax': 'myscheme://<resource>[/<item>]',
            'examples': [
                {
                    'uri': 'myscheme://config',
                    'description': 'Access configuration'
                }
            ]
        }
```

---

## Composing child analyses

A composite adapter delimits each public analysis entry point with
`with self.composition_run():`. This scope owns the warnings, errors and confidence
recorded by `compose()`, `compose_answer()`, `fold_meta()` and
`record_composed_error()`. Consume `composed_meta()` once when constructing the
final answer. The scope clears unconsumed diagnostics if construction raises and
restores the enclosing diagnostic scope after a nested run on the same instance.
It does not isolate other mutable adapter state or serialize concurrent calls.

`compose_answer()` returns a separate envelope when the child returns a dictionary.
Source spelling, truncation labels and warning filtering apply to this composed
view. The child's original answer stays unchanged. Large analysis payloads remain
shared; composition copies the envelope and diagnostic entry dictionaries it owns,
not arbitrary nested data. Treat nested diagnostic values as read-only.

## Help Documentation Schema

### Required Fields

```python
{
    'name': str,           # Adapter scheme name (e.g., 'env', 'ast')
    'description': str,    # One-line summary (< 80 chars)
}
```

### Recommended Fields

```python
{
    'syntax': str,                    # Usage pattern: 'scheme://<pattern>'
    'examples': List[Dict],           # Example URIs with descriptions
    'notes': List[str],               # Important notes, gotchas, limitations
    'see_also': List[str],            # Related adapters, tools, documentation
}
```

### Optional Fields (for advanced adapters)

```python
{
    'operators': Dict[str, str],      # Query operators (ast:// adapter)
    'filters': Dict[str, str],        # Available filters (ast:// adapter)
    'elements': Dict[str, str],       # Available elements (ssl:// adapter)
    'features': List[str],            # Feature list
    'use_cases': List[str],           # Common use cases
    'coming_soon': List[str],         # Planned features
    'output_formats': List[str],      # Supported output formats
}
```

---

## Best Practices

### 1. Multi-Shot Examples (CRITICAL for LLMs)

❌ **Bad: Just show commands**
```python
'examples': [
    {'uri': 'myscheme://resource', 'description': 'Get resource'}
]
```

✅ **Good: Show input AND expected output**
```python
'examples': [
    {
        'uri': 'myscheme://resource',
        'description': 'Get resource metadata',
        'example_input': 'myscheme://database',
        'example_output': {
            'name': 'database',
            'tables': 10,
            'size': '1.2GB'
        }
    }
]
```

💡 **Best: Create a comprehensive guide (see MARKDOWN_GUIDE.md)**

Include:
- Problem statement
- Command
- Full output example
- Interpretation
- Next steps

### 2. Progressive Disclosure

Structure help from simple to complex:

```python
'examples': [
    # Basic usage
    {'uri': 'reveal mynoun PATH', 'description': 'Basic usage'},

    # With options (declared flags: options are flags, a URI only names a resource)
    {'uri': 'reveal mynoun PATH --view summary', 'description': 'With an option'},

    # Advanced filtering
    {'uri': "reveal mynoun PATH --where 'name=X' --where 'size>50'", 'description': 'Complex filtering'},

    # Output formats
    {'uri': 'reveal mynoun PATH --format=json', 'description': 'JSON output for scripting'}
]
```

### 3. Clear Breadcrumbs

Use `see_also` to guide users:

```python
'see_also': [
    'reveal help://myscheme-guide - Comprehensive guide with examples',
    'reveal help://related - Related adapter',
    'reveal --agent-help - General agent patterns'
]
```

### 4. Document Gotchas

```python
'notes': [
    'This adapter requires X to be installed',
    "Quote --where expressions with > or < operators: --where 'val>50'",
    'Scans recursively by default - use --depth to limit',
    'Use --format=json for programmatic filtering'
]
```

---

## Complete Example: ast:// Adapter

```python
@staticmethod
def get_help() -> Dict[str, Any]:
    """Get help documentation for ast:// adapter."""
    return {
        # Required
        'name': 'ast',
        'description': 'Query code as an AST database - find functions by complexity, size, type',

        # Syntax
        'syntax': 'reveal ast <path> [--where EXPR]... [--kind KIND] [--sort [-]FIELD] [--limit N]',

        # Operators (for query-based adapters)
        'operators': {
            '>': 'Greater than',
            '<': 'Less than',
            '>=': 'Greater than or equal',
            '<=': 'Less than or equal',
            '==': 'Equal to'
        },

        # Filters (what can be queried)
        'filters': {
            'lines': 'Number of lines in function/class (e.g., lines>50)',
            'complexity': 'Cyclomatic complexity score 1-10 (e.g., complexity>5)',
            'type': 'Element type: function, class, method (e.g., type=function)',
            'name': 'Element name pattern with wildcards (e.g., name=test_*, name=*helper*)'
        },

        # Examples (progressive: simple → complex)
        'examples': [
            {'uri': 'reveal ast ./src', 'description': 'All code structure in src directory'},
            {'uri': "reveal ast app.py --where 'lines>50'", 'description': 'Functions with more than 50 lines'},
            {'uri': "reveal ast ./src --where 'complexity>10'", 'description': 'Complex functions'},
            {'uri': "reveal ast . --where 'name=test_*'", 'description': 'All test functions'},
            {'uri': "reveal ast src/ --where 'name=*helper*'", 'description': 'Functions containing "helper"'},
            {'uri': "reveal ast . --where 'lines>30' --where 'complexity<5'", 'description': 'Long but simple functions'},
            {'uri': "reveal ast ./src --where 'complexity>5' --format=json", 'description': 'JSON output'}
        ],

        # Important notes
        'notes': [
            "Quote --where expressions with > or < operators: --where 'lines>50'",
            'Scans all code files in directory recursively',
            'Supports Python, JS, TS, Rust, Go and more -- see reveal help://languages',
            'Use --format=json for programmatic filtering with jq'
        ],

        # Supported output formats
        'output_formats': ['text', 'json', 'grep'],

        # Related resources
        'see_also': [
            'reveal help://env - Environment variable adapter',
            'reveal --agent-help - Agent usage patterns',
            'reveal check file.py - Code quality checks'
        ]
    }
```

---

## Creating Comprehensive Guides

For complex adapters, create a separate markdown guide (like `MARKDOWN_GUIDE.md`):

### Guide Template Structure

```markdown
# Adapter Name - Complete Guide

## Overview
[What this adapter does, why it exists]

## Quick Start
[Copy-paste examples]

## Features at a Glance
[Table of features]

## Problem This Solves
[Real-world scenario]

## Detailed Feature Documentation

### Feature 1: Name
**Problem Solved**: [What problem]

#### Examples

**Example 1: Scenario Name**
\`\`\`bash
$ command here
{
  "output": "here"
}
\`\`\`

**Interpretation**: [What this means]
**Next Steps**: [What to do with this information]

## Real-World Workflows

### Workflow 1: Name
\`\`\`bash
# Step 1
reveal adapter://step1

# Step 2 (if X found)
reveal adapter://step2

# Step 3
reveal adapter://step3
\`\`\`

## Integration Patterns

### With CI/CD
[Example integration]

### With LLM Agents
[Example agent prompts]

## Multi-Shot Prompting Examples (for LLMs)
[Show the pattern: Problem → Command → Output → Interpretation → Action]

## Troubleshooting

| Symptom | Diagnosis | Fix |
|---------|-----------|-----|
| ... | ... | ... |

## Future Enhancements
[Planned features]
```

Then link it in the help system:

```python
# In help.py STATIC_HELP dict
'myscheme-guide': 'adapters/MYSCHEME_GUIDE.md'
```

And reference it in your adapter's get_help():

```python
'see_also': [
    'reveal help://myscheme-guide - Comprehensive guide with multi-shot examples',
    ...
]
```

---

## Testing Your Help

### 1. Check help appears in listing
```bash
reveal help://
# Should show your adapter
```

### 2. Check inline help
```bash
reveal help://myscheme
# Should show your get_help() content
```

### 3. Check guide (if created)
```bash
reveal help://myscheme-guide
# Should show your comprehensive guide
```

### 4. Verify examples work
```bash
# Run each example from your help documentation
# Verify output matches what you described
```

---

## Common Mistakes

### Mistake 1: No examples
```python
❌ 'examples': []
✅ 'examples': [{'uri': '...', 'description': '...'}]
```

### Mistake 2: Vague descriptions
```python
❌ 'description': 'Does stuff with things'
✅ 'description': 'Query code as AST database - find functions by complexity'
```

### Mistake 3: No breadcrumbs
```python
❌ No 'see_also' field
✅ 'see_also': ['reveal help://guide', 'reveal help://related']
```

### Mistake 4: Complex-first examples
```python
❌ Start with: "reveal ast . --where 'name=*foo*' --where 'complexity>8' --where 'lines<50'"
✅ Start with: 'reveal ast file.py'
```

### Mistake 5: No comprehensive guide for complex adapters
```python
❌ Only inline help for 20+ features
✅ Create ADAPTER_GUIDE.md with multi-shot examples
```

---

## Checklist for Good Help

- [ ] Implemented `get_help()` staticmethod
- [ ] Implemented `get_schema()` staticmethod (query params + output fields)
- [ ] Included name and description (required)
- [ ] Added syntax string showing URI pattern
- [ ] Provided 3-7 examples (simple → complex)
- [ ] Added notes for gotchas/limitations
- [ ] Included see_also breadcrumbs
- [ ] If custom text rendering needed: `@register_renderer()` decorator on a renderer class
- [ ] If complex: Created comprehensive guide
- [ ] If has guide: Linked in help.py STATIC_HELP
- [ ] If has guide: Referenced in get_help() see_also
- [ ] Tested all examples work as documented
- [ ] Included multi-shot examples (input + output) for LLMs
- [ ] If domain-specific (only useful for one project): placed in `<project>/.reveal/adapters/<name>/` or `~/.reveal/adapters/<name>/` with absolute imports from `reveal.adapters.base`

---

## Resources

### Reference Implementation (Start Here!)

- **🆕 reveal:// adapter**: `reveal/adapters/reveal/adapter.py` - Complete working example showing:
  - How to create non-file adapters
  - How to write validation rules
  - How to integrate with --check flag
  - **Guide**: `reveal/docs/adapters/REVEAL_ADAPTER_GUIDE.md` or `reveal help://reveal`

### Other Examples

- **🆕 ssl:// adapter**: `reveal/adapters/ssl/` - Network-based adapter showing:
  - How to fetch external data (SSL certificates)
  - How to implement health checks (--check)
  - Clean separation: `certificate.py` (fetching), `adapter.py` (API), `renderer.py` (display)
  - YAML-based help: `reveal/adapters/help_data/ssl.yaml`
- **Example adapters**: `reveal/adapters/env.py`, `ast/adapter.py`
- **Comprehensive guide example**: `reveal/docs/adapters/MARKDOWN_GUIDE.md`
- **Help system**: `reveal/adapters/help.py`
- **Base adapter**: `reveal/adapters/base.py`
- **Anti-patterns guide**: `reveal/docs/AGENT_HELP.md`

---

## Questions?

- Check existing adapters for patterns
- Read MARKDOWN_GUIDE.md ("Multi-Shot Examples for LLM Context") for the multi-shot example format
- Test with `reveal help://your-adapter`
- Dogfood your own adapter before releasing!

## See Also

- [MARKDOWN_GUIDE.md](../adapters/MARKDOWN_GUIDE.md) - Comprehensive guide with multi-shot examples
- [ANALYZER_PATTERNS.md](ANALYZER_PATTERNS.md) - Analysis patterns
- [AGENT_HELP.md](../AGENT_HELP.md) - Mistakes to avoid
- [HELP_SYSTEM_GUIDE.md](HELP_SYSTEM_GUIDE.md) - Help system integration
- [README.md](../README.md) - Documentation hub
