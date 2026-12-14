---
title: Claude Adapter Guide (claude://)
category: guide
---
# Claude Adapter Guide (claude://)

**Last Updated**: 2026-11-12
**Version**: 1.1
**Adapter Version**: reveal 0.68.0+

---

Legacy query names `summary`, `search`, `contains`, `filter`, `tail`, `last`,
`full` and `raw` are deprecated compatibility spellings. They still use their
original readers and codecs and emit one retirement notice. Prefer `detail`,
`match`, reader-specific `where`, and explicit message `view`/`sort`/`limit`.
Canonical `match` and `where` URI values percent-decode once; API values remain
literal. Latest-turn examples below use `sort=-message_index`, so they display
latest-first. Legacy `tail`/`last` preserve chronological order: `tail=0` is empty,
while bare `last` or `last=0` selects one. Canonical `limit=0` is uncapped.
Canonical raw detail also expands text display. Select one session view per
request: competing selectors reject instead of selecting by branch order. The
existing `tools` + `errors` composite remains supported (with optional `match`),
and legacy `tail`/`last` coalesce only when their resolved counts agree. Session
selectors reject on catalog and installation resources; text search rejects on
resources without a text-search reader. The schema publishes `selector_rules`. Legacy names in compatibility
headings describe the retained behavior, not additional recommended controls.

## Table of Contents

1. [Overview](#overview)
2. [Quick Start](#quick-start)
3. [Core Features](#core-features)
4. [Elements Reference](#elements-reference)
5. [Query Parameters](#query-parameters)
6. [Progressive Disclosure Pattern](#progressive-disclosure-pattern)
7. [Tool Usage Analytics](#tool-usage-analytics)
8. [File Operation Tracking](#file-operation-tracking)
9. [Workflow Visualization](#workflow-visualization)
10. [Error Detection](#error-detection)
11. [Token Analysis](#token-analysis)
12. [Detailed Workflows](#detailed-workflows)
13. [Performance Considerations](#performance-considerations)
14. [Limitations](#limitations)
15. [Error Messages](#error-messages)
16. [Tips & Best Practices](#tips--best-practices)
17. [Integration Examples](#integration-examples)
18. [Install Introspection Resources](#install-introspection-resources)
19. [Related Documentation](#related-documentation)
20. [FAQ](#faq)

---

Each control declares the answers that read it (`help://schemas/claude`,
`query_params.<name>.answers`); on any other answer it exits 2 before analysis,
naming the answers that read it and the controls this answer reads,
rather than answering unchanged: `key` belongs to settings/config, `project`
to history, `patches` to the session files view, and `word`/`snippet` to
cross-session content search. `filter` is catalog-name filtering only. `since`
applies to catalog listing/search, file tracking and history; `until` applies
to catalog listing/search. `contains` reads `/messages` (not the `tail` slice)
and the filtered tool results; `full` the exchanges, the turn range and raw
assistant records; `raw` the `/prompts` and `/messages` role records; `detail`
the answers that have levels. A selector (`errors`, `tools`, `tokens`, `digest`,
`timeline`) reads the answer it selects, so beside another selector or an
operation (`summary`, `search`, `tail`) that picks another answer it exits 2;
only `tools` and `errors` combine.
`None` API overrides omit a control; invalid original URI scope still rejects
before an override can hide it.

## Overview

The **claude://** adapter provides two families of resources: **session analysis** for inspecting individual Claude Code conversations, and **install introspection** for exploring your Claude Code installation (history, settings, plans, config, memory, agents, hooks).

Use the named command for interactive work:

```bash
reveal claude sessions --where 'session~=refactor' --limit 10
reveal claude session/NAME --view messages --sort=-message_index --limit 3
reveal claude session/NAME --view errors --match failed
reveal claude history --match auth --limit 10
reveal claude sessions --with-stats --limit 5
reveal claude info --base-path /path/to/.claude/projects
```

The resource form, such as
`claude://session/NAME --view messages --sort=-message_index --limit 3`, uses the same
bound controls, readers, JSON and exit policy for composition and MCP. The native
API accepts literal keyword values: `query('claude://session/NAME', view='messages',
match='Fixed', limit=1)`. `--base-path` and the optional displayed-row
`--with-stats` annotation remain shared CLI presentation/configuration controls,
not API query parameters. `--with-stats` applies only to session listings.
The composite result's `query` string is a canonical JSON receipt of applied
bound filters, including API overlays; it is not an executable URI.
Existing `/digest` and `/exchanges` paths remain available as `--view digest`
and `--view exchanges`.

**Session Analysis** (`claude://<session-name>[/element] [flags]`):
- Post-session review and analysis
- Debugging failed or problematic sessions
- Understanding tool usage patterns and success rates
- Tracking file operations (Read/Write/Edit)
- Identifying errors with full context
- Optimizing token usage
- Analyzing agent workflows
- Extracting thinking blocks for analysis

**Install Introspection** (`claude://<resource>`):
- `claude://info` — diagnostic map of all Claude Code data locations
- `claude://history` — searchable prompt history across all sessions
- `claude://settings` — current user settings (`~/.claude/settings.json`)
- `claude://plans` — list and read saved plans
- `claude://config` — per-install config flags and MCP server registrations
- `claude://memory` — memory files across all projects
- `claude://agents` — registered agent definitions
- `claude://hooks` — hook scripts by event type

**Key Capabilities**:
- Session overview with message counts, tool usage, duration
- Tool usage analytics with success rates (including Agent tool telemetry)
- File operation tracking (Read/Write/Edit/Glob/Grep operations)
- Chronological workflow visualization
- Error detection with full context
- Thinking block extraction and token estimates
- Token breakdown by turn (`--tokens`)
- Agent tool call tracking (`/agents` sub-route)
- Context change tracking (directory, branch changes)
- Composite query support (filter by tool, errors, and tool-result text)

**Design Philosophy**:
- **Progressive disclosure**: Start with overview, drill down as needed
- **Token-efficient**: Avoid loading full conversations unless necessary
- **Composable queries**: Combine filters for precise analysis
- **Actionable facts**: Tool success rates, error context (the failing call's input and the thinking before it), message and token counts

---

## Quick Start

Python callers can bind the existing query controls without constructing a URI query:

```python
from reveal.api import query
calls = query("claude://session/my-session", tools="Bash")
```

Typed overrides apply after the original controls validate. Strings stay literal;
`None` restores omission, and typed `False` disables a presence flag. Legacy URI
flags retain presence semantics (`?summary=false` still selects the summary).
Legacy `tail=0` selects no turns. `--snippet` takes a whole number from 60 to 500
(default 120); anything else exits 2 naming the range. The named command and URI share one declared owner; the qualified execution-policy scope is described
under [Malformed transcript lines](#malformed-transcript-lines).


### 1. Session Overview

Get high-level session summary (messages, tools, duration):

```bash
reveal claude://session/infernal-earth-0118
```

> `infernal-earth-0118` is a placeholder session name. Your actual session directories are most likely UUIDs (e.g. `reveal claude://session/2627362f-6f72-45e1-b7bb-d5a61519a388`, or the 8-character short form `reveal claude://session/2627362f`) unless you use a friendly-naming layer. See [Error: "Conversation not found"](#error-conversation-not-found-for-session) for the accepted formats.

**Returns**: Session title, message counts, duration, files touched, tool counts, token totals and cache-hit rate, cwd/branch, last assistant snippet, conversation file path

`message_count` is the number of JSONL records (it includes tool results and metadata records). The role counts are messages: `user_messages` is the typed prompts, `tool_result_messages` the tool-result turns (also role `user` in the file), and `assistant_messages` the API messages (the records of one reply share a `message.id` and count once). `readme_present` appears (as `true`) only when a `README*.md` sits beside the transcript, a layout a stock `~/.claude/projects` install does not have; without one the field is omitted, not reported as absent. The session list and cross-session search follow the same rule.

### 2. Session Summary

Get the overview plus per-tool success rates and message sizes:

```bash
reveal claude://session/infernal-earth-0118 --detail summary
```

**Returns**: Overview plus per-tool success rates, average/max message size and thinking-block count

### 3. Tool Usage Analysis

Get all tool usage with success rates:

```bash
reveal claude://session/infernal-earth-0118/tools
```

**Returns**: Tool usage counts, success rates, common operations

### 4. File Operations

Track all files read, written, or edited:

```bash
reveal claude://session/infernal-earth-0118/files
```

**Returns**: File paths, operation types (Read/Write/Edit), access counts

### 5. Workflow Visualization

See chronological sequence of tool operations:

```bash
reveal claude://session/infernal-earth-0118/workflow
```

**Returns**: Time-ordered tool calls with parameters and results

### 6. Error Detection

Find all errors with context:

```bash
reveal claude://session/infernal-earth-0118 --errors
```

**Returns**: Error messages, message IDs, surrounding context

### 7. Thinking Block Analysis

Extract all thinking blocks:

```bash
reveal claude://session/infernal-earth-0118/thinking
```

**Returns**: All thinking blocks with token estimates and analysis

### 8. Filter by Tool

Show only specific tool usage:

```bash
reveal claude://session/infernal-earth-0118 --tools Bash
reveal claude://session/infernal-earth-0118 --tools Read
```

**Returns**: Filtered messages/operations for specified tool

### 9. Read User Prompts (what the human asked)

See only the prompts the human typed — tool-result turns excluded:

```bash
reveal claude://session/infernal-earth-0118/prompts
```

**Returns**: Each human prompt in full, no tool-result noise. (Add `?raw` instead if you need to see tool-result turn boundaries too.)

### 10. Read Assistant Responses (the Findings)

See what the assistant said — narrative text turns only, tool-call-only turns skipped:

```bash
reveal claude://session/infernal-earth-0118/messages
```

**Returns**: Assistant narrative text per turn (add `?raw` for every raw record unfiltered — text, thinking, tool_use, tool_result all included)

To read the two together, one turn at a time, use the prompt/answer pairing or the composed digest:

```bash
reveal claude://session/infernal-earth-0118/exchanges   # each prompt next to the final text answer it got
reveal claude://session/infernal-earth-0118/digest      # overview + prompts + narrative in one call
```

**Returns**: `/exchanges` pairs each human prompt with the assistant's last text answer before the next prompt (thinking-only and tool-only turns skipped; add `?full` to lift the 600-character cut). `/digest` composes whole-session sections instead of joining prompt to answer.

### 11. Search Session Content

Find a term across all text, thinking blocks, tool inputs and tool results:

```bash
reveal claude://session/infernal-earth-0118 --match verify
reveal claude://session/infernal-earth-0118 --match 'path traversal'
```

**Returns**: Matches with message index, role, block type, and excerpt

### 12. Prompt History

Browse recent prompts across all sessions:

```bash
reveal claude://history
reveal claude://history --since 2026-03-01 --match deploy
```

**Returns**: Prompts newest-first (50 by default); consecutive entries are grouped under their project path

### 13. Saved Plans

List or read saved plans from `~/.claude/plans/`:

```bash
reveal claude://plans
reveal claude://plans/my-plan-name
```

**Returns**: Plan list with title/modified/size, or full plan content

### 14. Install Diagnostics

Check all Claude Code data locations in one shot:

```bash
reveal claude://info
```

**Returns**: Paths, item counts, and active environment overrides

---

## Core Features

### 1. Progressive Disclosure

Start with overview, drill down as needed:

```bash
# Level 1: Overview (token-efficient)
reveal claude://session/my-session

# Level 2: Specific analysis
reveal claude://session/my-session/tools      # Tool usage
reveal claude://session/my-session/files      # File operations
reveal claude://session/my-session/workflow   # Chronological flow

# Level 3: Deep analysis
reveal claude://session/my-session --errors     # Debug a session's errors
reveal claude://session/my-session/thinking   # Token analysis
reveal claude://session/my-session --tools Bash # Tool-specific
```

**Why**: Prevents loading full conversations unnecessarily, saves tokens

---

### 2. Tool Usage Analytics

Track and analyze tool usage patterns:

**Metrics provided**:
- **Tool counts**: How many times each tool was called
- **Success rates**: Percentage of successful tool calls
- **Common operations**: Most frequent operations per tool
- **Tool pairs**: Which tools are commonly used together

**Example output** (actual field names — `tools` is an object keyed by tool name, not an array, and there is no top-level `overall_success_rate`):
```json
{
  "type": "claude_tool_summary",
  "session": "infernal-earth-0118",
  "total_calls": 23,
  "tools": {
    "Read": {
      "count": 15,
      "success_rate": "93.3%",
      "success": 14,
      "failure": 1
    },
    "Bash": {
      "count": 8,
      "success_rate": "87.5%",
      "success": 7,
      "failure": 1
    }
  }
}
```
To get a per-tool success rate below a threshold: `jq '.tools | to_entries[] | select(.value.success_rate | rtrimstr("%") | tonumber < 80)'`.

**Use cases**:
- Identify unreliable tools (low success rates)
- Find frequently used operations (optimization targets)
- Understand agent behavior patterns
- Debug tool failures

---

### 3. File Operation Tracking

Track all file access patterns:

**Operations tracked**:
- **Read**: Files inspected during session
- **Write**: Files created from scratch
- **Edit**: Files modified (existing content changed)

**Metrics provided**:
- File paths and operation types
- Access frequency (how many times each file was touched)
- Operation distribution (Read vs Write vs Edit)

**Example output** (actual shape — `operations` is a flat list of events with `file_path`, and per-file counts live under `by_operation`, not a `files`/`summary` array):
```json
{
  "type": "claude_files",
  "session": "infernal-earth-0118",
  "total_operations": 4,
  "unique_files": 2,
  "by_operation": {
    "Read": {"/home/user/project/src/main.py": 2},
    "Write": {"/home/user/project/tests/test_main.py": 1},
    "Edit": {"/home/user/project/src/main.py": 1},
    "Glob": {},
    "Grep": {}
  },
  "operations": [
    {"message_index": 47, "operation": "Read", "file_path": "/home/user/project/src/main.py", "timestamp": "2026-02-12T11:21:27Z"}
  ]
}
```

**Use cases**:
- Track what files were touched during debugging
- Identify hotspots (frequently modified files)
- Verify expected file operations occurred
- Document changes for review

---

### 4. Workflow Visualization

Chronological sequence of tool operations:

**What it shows**:
- Time-ordered tool calls (first to last)
- Tool names and parameters
- Results (success/failure)
- Execution flow patterns

**Example output**:
```json
{
  "type": "claude_workflow",
  "session": "infernal-earth-0118",
  "total_steps": 40,
  "collapsed_steps": 36,
  "displayed_steps": 36,
  "workflow": [
    {"step": 1, "message_index": 7, "tool": "Bash", "detail": "Run test suite",
     "timestamp": "2026-01-18T10:15:23", "outcome": "success"},
    {"step": 2, "message_index": 9, "tool": "Edit", "detail": "/path/to/file.py",
     "timestamp": "2026-01-18T10:16:45", "outcome": "success"}
  ]
}
```

`detail` is the Bash description or the file path, not the full tool parameters. Consecutive identical steps are collapsed (text output shows `(×2)`).

**Use cases**:
- Understand sequence of operations
- Identify where session went wrong
- Analyze problem-solving patterns
- Document agent workflow for optimization

---

### 5. Error Detection

Find errors with full context:

**How a tool result is classified** (`error_type`, in priority order — the same rules give `/tools` its success rates):
- `return_code`: the client's `returnCodeInterpretation` is `error` (Bash). When it says `success`, the result is not an error.
- `is_error_flag`: the `tool_result` carries `is_error: true`.
- `exit_code`: "exit code N" (N > 0) in the output.
- `pattern_match`: a line starting with `Traceback`, `Error:`, `fatal:`, `panic:` or `exception` — a command that exited 0 but printed an error.

The last two read command output only. They are not applied to tools whose result is file, web or agent text (`Read`, `Edit`, `Write`, `Grep`, `Glob`, `WebFetch`, `WebSearch`, `Agent`/`Task`, ...), where they matched the contents of a file instead.

**Example output**:
```json
{
  "type": "claude_errors",
  "session": "infernal-earth-0118",
  "error_count": 1,
  "errors": [
    {
      "message_index": 67,
      "tool_use_id": "toolu_01...",
      "error_type": "is_error_flag",
      "content_preview": "Exit code 1\nFAILED tests/test_auth.py::test_login",
      "timestamp": "2026-01-18T10:22:31.000Z",
      "context": {"...": "the tool call and surrounding messages"}
    }
  ]
}
```

**Use cases**:
- Debug failed sessions
- Identify recurring errors
- Find root causes of failures
- Optimize error handling patterns

---

### 6. Thinking Block Extraction

Extract and analyze all thinking blocks:

**What it provides**:
- All thinking blocks from session
- Token estimates (chars / 4)
- Counts of blocks and of blocks whose text was not stored

**Example output**:
```json
{
  "type": "claude_thinking",
  "session": "infernal-earth-0118",
  "thinking_block_count": 25,
  "blocks_without_text": 24,
  "total_chars": 187,
  "total_tokens_estimate": 46,
  "blocks": [
    {"message_index": 12, "content": "Let me analyze this error...", "char_count": 624,
     "token_estimate": 156, "timestamp": "2026-01-18T10:15:40"}
  ]
}
```

**Use cases**:
- Understand agent reasoning process
- Spot long thinking blocks by size
- Debug reasoning failures

---

### 7. Context Change Tracking

Track directory and branch changes during session:

**What it tracks**: the `cwd` and `gitBranch` fields Claude Code writes on each record. An entry is emitted whenever either value differs from the previous record (the first record always counts). It does not parse `cd` or `git checkout` commands.

**Example output**:
```json
{
  "type": "claude_context",
  "session": "infernal-earth-0118",
  "total_changes": 2,
  "final_cwd": "/home/user/project/tests",
  "final_branch": "feature/new-api",
  "changes": [
    {"message_index": 5, "type": "cwd", "value": "/home/user/project", "timestamp": "2026-01-18T10:00:01"},
    {"message_index": 45, "type": "branch", "value": "feature/new-api", "timestamp": "2026-01-18T10:30:12"}
  ]
}
```

**Use cases**:
- Track context switches during debugging
- Understand agent navigation patterns
- Identify context confusion issues

---

### 8. Composite Queries

Combine filters for precise analysis:

```bash
# Bash tool usage + errors only
reveal claude://session/my-session --errors --tools Bash

# Assistant narrative turns containing specific text
reveal claude://session/my-session/messages --match reveal

# List the errors (the summary already carries per-tool failure counts)
reveal claude://session/my-session --errors
```

**Supported combinations**:
- `?tools=<tool>&errors` - Specific tool failures
- `/messages?contains=<text>` - Narrative-turn text search (see `?search=<term>` below for a whole-session, all-roles equivalent)
- `?tools=<tool>&contains=<text>` - Results of that tool whose output contains the text (tool inputs are not searched; use `?search=` for those)

`?summary&errors` is not a combination: `summary` selects the overview analytics, which do not read `errors`, so the request exits 2.

---

## Elements Reference

The claude:// adapter supports fifteen elements for progressive disclosure:

### 1. workflow

**Description**: Chronological sequence of tool operations

**Syntax**:
```bash
reveal 'claude://session/<session-name>/workflow'
```

**Example**:
```bash
reveal claude://session/infernal-earth-0118/workflow
```

**Output**: Time-ordered tool calls with parameters, results, and execution flow. Each step's `outcome` is `success`, `error`, or `pending` — `pending` marks a background launch (e.g. an async `Agent` call, `toolUseResult.status: 'async_launched'`) that hasn't reported back yet; its `backgrounded` flag is also set. Renders as `⏳` (pending) or `✗` (error) in text output, `[bg]` appended when backgrounded. Before this was fixed, every successfully-launched background agent showed a permanent `✗` — the completion arrives later as a separate message, never as a re-derivation of this step.

**Use when**: Need to understand sequence of operations, debug workflow issues, check on in-flight background agents

---

### 2. files

**Description**: All files read, written, or edited during session

**Syntax**:
```bash
reveal 'claude://session/<session-name>/files'
```

**Example**:
```bash
reveal claude://session/infernal-earth-0118/files
```

**Output**: File paths, operation types (Read/Write/Edit), access counts, summary metrics

**Use when**: Track file modifications, identify hotspots, verify expected operations

---

### 3. tools

**Description**: Tool usage analytics with success rates

**Syntax**:
```bash
reveal 'claude://session/<session-name>/tools'
```

**Example**:
```bash
reveal claude://session/infernal-earth-0118/tools
```

**Output**: Tool counts, success rates, common operations, overall success rate

**Use when**: Analyze tool usage patterns, identify unreliable tools, optimize operations

---

### 4. thinking

**Description**: All thinking blocks with token estimates

**Syntax**:
```bash
reveal 'claude://session/<session-name>/thinking'
```

**Example**:
```bash
reveal claude://session/infernal-earth-0118/thinking
```

**Output**: Thinking block content and token estimates (chars / 4). Recent models store most thinking blocks with a signature but no text; `blocks_without_text` counts them and the header says how many were not shown.

**Use when**: Understand agent reasoning, identify token waste, optimize thinking patterns

---

### 5. errors

**Description**: All errors and exceptions with full context

**Syntax**:
```bash
reveal 'claude://session/<session-name>/errors'
```

**Example**:
```bash
reveal claude://session/infernal-earth-0118/errors
```

**Output**: Error messages, message IDs, tool names, surrounding context

**Use when**: Debug session failures, identify recurring errors, find root causes

---

### 6. timeline

**Description**: Chronological message timeline

**Syntax**:
```bash
reveal 'claude://session/<session-name>/timeline'
```

**Example**:
```bash
reveal claude://session/infernal-earth-0118/timeline
```

**Output**: Events in order, each with an index and timestamp: `user_message` (typed prompts, as the `/prompts` view defines them, whether stored as a plain string or a block list), `assistant_message`, `thinking`, `tool_call` and `tool_result`, each with a short content preview

**Use when**: Understand conversation flow, identify timing patterns

---

### 7. context

**Description**: Working-directory and git-branch changes over the session (read from the `cwd` and `gitBranch` fields Claude Code writes on each record)

**Syntax**:
```bash
reveal 'claude://session/<session-name>/context'
```

**Example**:
```bash
reveal claude://session/infernal-earth-0118/context
```

**Output**: Each point where the working directory or the git branch differs from the previous record (the first record always counts), with `message_index`, `type` (`cwd` or `branch`), `value` and `timestamp`, plus `final_cwd` and `final_branch`

**Use when**: Track context switches, debug navigation issues, understand agent context management

---

### 8. prompts

**Description**: Human-typed prompts only — messages that contain at least one `text` block. Pure tool-result wrapper messages are excluded.

**Syntax**:
```bash
reveal 'claude://session/<session-name>/prompts'
```

**Example**:
```bash
reveal claude://session/infernal-earth-0118/prompts
```

**Output**: Each human prompt with timestamp and full text (first prompt up to 1200 chars, rest up to 300). No `[N tool result(s)]` noise, and no harness-injected text — synthetic system content (async Agent-tool `<task-notification>` completions, bash-mode `!command` wrappers like `<local-command-caveat>`/`<command-name>`/`<local-command-stdout>`) is excluded, not just tool-result turns.

**Use when**: You want to read *what the human asked* without wading through tool-result turns or harness noise. This is the resource to reach for when reviewing intent. The Claude API encodes tool-result turns as `role: user`, so a naive raw dump mixes them in with real prompts — a session with ~15 prompts can show ~170 raw "user" records. `/prompts` filters those out (see `?raw` below if you need the raw dump anyway).

**`?raw`**: add `?raw` to get every raw role=user record unfiltered instead — prompts, tool-result turns, and harness-injected text all included, normalized to a block list. This is a bulk forensic scan (e.g. skimming every tool-result payload in a session at once), not narrative reading; prefer plain `/prompts` unless you specifically need that. Response includes a `hint` field when tool-result-only turns are present, pointing back at plain `/prompts`.

```bash
reveal 'claude://session/<session-name>/prompts' --detail raw
```

---

### 9. messages

**Description**: Assistant narrative text turns only — what the assistant *said* (explanations, summaries, decisions), not tool-call records. Skips turns that produced only `tool_use`/`tool_result`/`thinking` blocks with no text.

**Syntax**:
```bash
reveal 'claude://session/<session-name>/messages'
reveal 'claude://session/<session-name>/messages' --detail raw     # raw, unfiltered role=assistant dump
reveal 'claude://session/<session-name>/messages' --detail raw   # + disable 600-char truncation
```

**Example**:
```bash
reveal claude://session/infernal-earth-0118/messages
```

**Output**: Each narrative turn's text, with `turn`/`message_index`/`timestamp`/`char_count`. Text output cuts each turn at 600 characters (`?detail=full`, `--max-snippet-chars N` or, on the subcommand, `--detail full` lifts it; the legacy `--verbose` answers as `--detail full` with a note, and the legacy `?full` does not lift the text on plain `/messages`); JSON always carries the full text. This is the best resource for reading what the assistant concluded — lighter and cleaner than a raw dump because tool-call-only turns are skipped entirely rather than shown as one-line summaries.

**`?raw`**: add `?raw` to get every raw role=assistant record unfiltered instead — text, thinking, tool_use, and tool_result blocks all present for every turn, none skipped. This is a bulk forensic scan (e.g. reading every tool_use's exact arguments across a session at once, or every tool_result's exact output), not narrative reading; prefer plain `/messages` unless you specifically need that. Add `&full` to also disable the 600-char per-message truncation.

**Use when**: Read the actual findings or report, compare outputs between sessions, understand what the agent concluded (plain); inspect exact tool call arguments or tool output in bulk (`?raw`).

---

### 10. message/\<n\>

**Description**: Read a single message by index: text in full, tool_use name and key params (a Write's `content` is shown as a size only), tool_result first 500 chars (`?detail=full` for all; the legacy `--verbose` is the same, with a note). Use `--format json` to see exactly what a Write or Edit sent

**Syntax**:
```bash
reveal 'claude://session/<session-name>/message/<index>'
reveal 'claude://session/<session-name>/message/-1'      # last raw record (may be a metadata record; use ?last for the last assistant turn)
```

**Example**:
```bash
reveal claude://session/infernal-earth-0118/message/334
reveal claude://session/infernal-earth-0118/message/-1
```

**Output**: Full message content. For `tool_use` blocks: shows name + key params (`file_path`, `command`, `content` size). For `tool_result` blocks: shows content preview (first 500 chars).

**Notes**:
- Index is 0-indexed over decoded JSONL object records, including metadata; blank, malformed and non-object lines are excluded (see [`/message` (range)](#11-message-range) for conversation-turn indexing).
- For `user`/`assistant` messages, the response includes a `turn` field — the 1-indexed conversation-turn number that `/message` pages by (turn N is `--offset N-1`), so you can go from a raw index straight to the turn without a second call

**Use when**: Read a long assistant response in full, inspect what a Write/Edit tool call actually wrote, read agent tool_result output, or find the `turn` number to jump into `/message --offset`

---

### 11. message (range)

**Description**: Read a range of messages (both user and assistant, interleaved) with `--offset` and `--limit` (the legacy `--range START-END` still works, with a note naming them)

**Syntax**:
```bash
reveal 'claude://session/<session-name>/message' --offset 9 --limit 11                  # turns 10-20
reveal 'claude://session/<session-name>/message' --offset 9 --limit 11 --detail full    # untruncated
reveal 'claude://session/<session-name>/message' --offset 299                           # turn 300 to the end
```

**Example**:
```bash
reveal 'claude://session/infernal-earth-0118/message' --offset 4 --limit 11   # turns 5-15 (was: --range 5-15)
```

**Output**: Interleaved user + assistant turns with role, timestamp, and content. Default truncation at 600 chars; add `?detail=full` to disable (the legacy `?full` and `--verbose` still do, with a note naming `detail=full`). Each turn shows its raw `message_index` so you can drill in with `/message/N`. Tool-only assistant turns show one-line summaries (`Read → file.py`, `Bash → git status`).

**Notes**:
- Turns are 1-indexed over conversation messages (user + assistant only; metadata records excluded); `--offset` skips that many turns
- Raw `message_index` shown per turn for cross-reference with `/message/N` (0-indexed over decoded object records, including metadata).
- With no `--limit` every remaining turn is returned: `--offset 299` reads from turn 300 to the end
- `?detail=full` disables the 600-char truncation; the legacy `?full` and `--verbose` are the same, with a note

**Use when**: Navigate a specific region of a long conversation, review a troubleshooting exchange, inspect what happened between two known points

---

### 12. agents

**Description**: Agent tool calls made during the session with per-agent telemetry

**Syntax**:
```bash
reveal 'claude://session/<session-name>/agents'
```

**Example**:
```bash
reveal claude://session/infernal-earth-0118/agents
```

**Output**: Per-agent `agent_id`, `agent_type`, `status`, `prompt` (first 200 chars) and `timestamp`. `agent_type` is the result's `agentType`, else the `subagent_type` the call asked for (`unknown` when neither is recorded). Foreground (completed) agents add `duration_ms`, `token_count`, `tool_count` and `usage` (`input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_created_tokens`); background launches (`status: async_launched`) have none of these and do not count toward the session-level totals `total_agent_tokens` and `total_agent_duration_ms`.

**Use when**: Understand subagent cost, identify slow or expensive agent invocations, audit agent behavior within a session

---

### 13. chain

**Description**: Session continuation chain traversal — follows `continuing_from:` links in README frontmatter back through the session history

**Syntax**:
```bash
reveal 'claude://session/<session-name>/chain'
```

**Example**:
```bash
REVEAL_SESSIONS_DIR=~/projects/my-sessions reveal claude://session/revealed-sphinx-0407/chain
```

**Output**: Ordered list of sessions from HEAD toward the root, each showing `session`, `date`, `badge`, `continuing_from`, `tests_start`, `tests_end`, and `commits`. Traversal stops at 50 unique sessions or an observed cycle.

**Notes**:
- Follows `continuing_from:` frontmatter in `README*.md` files (most recent README wins if multiple exist)
- Cycle detection prevents infinite loops
- Missing README → entry still included with `null` fields; `readme: null` shown in output
- Set `REVEAL_SESSIONS_DIR` so the adapter can locate sibling sessions (`--base-path` locates the transcript but does not feed the chain walk)
- `meta.chain_analysis` records visited sessions, selected/parsed READMEs, source failures and the termination reason. Missing READMEs and an unconfigured optional source retain the null terminal entry and exit 0; cycles are measured results. Failed discovery, read/decode or frontmatter/link parsing and the 50-session source cap give exit 3, retaining known entries. An unreadable newest README does not fall back to an older one.
- Chains read README metadata independently of transcript discovery. The envelope identifies the configured sessions directory, or the runtime chain resource when no directory is configured. MCP retains usable partial metadata, rejects fully failed reads and re-reads on follow-up requests.

**Use when**: Understand a session's development lineage, audit what changed across a multi-session feature, verify test count progression over time

---

### 14. digest

**Description**: Composed readable view — session overview + human prompts + assistant narrative in one call. Exists so getting a clean picture of what happened doesn't take 3 separate calls (`?summary`, `/prompts`, `/messages`).

**Syntax**:
```bash
reveal 'claude://session/<session-name>/digest'
```

**Example**:
```bash
reveal claude://session/infernal-earth-0118/digest
```

**Output**: Title, duration, message/file counts, then every human prompt, then every assistant narrative turn — each with its `message_index` so you can drill in with `/message/N`.

**Use when**: This is the resource to reach for first when picking up a session cold — "what was asked, what happened, what did it find" in one shot. Drill into `/workflow`, `/tools`, `/thinking`, etc. only once the digest points at something specific.

---

### 15. exchanges

**Description**: Each real human prompt paired with the assistant's final text answer to it — skips `thinking`-only and tool-only turns in between, returning the last text block found before the next prompt. Distinct from `/digest`: `/digest` composes whole-session sections; `/exchanges` joins a specific prompt to its specific answer.

**Syntax**:
```bash
reveal 'claude://session/<session-name>/exchanges'
reveal 'claude://session/<session-name>/exchanges' --detail full   # disable 600-char truncation on answers
```

**Example**:
```bash
reveal claude://session/infernal-earth-0118/exchanges
```

**Output**: One entry per real prompt: `message_index`, `timestamp`, `prompt`, `answer_message_index`, `answer_timestamp`, `answer` (`null` if no assistant text was found before the next prompt or end of session — e.g. a purely tool-driven exchange).

**Notes**:
- Walks the JSONL `parentUuid` chain *backward* from the record the next prompt hangs off (or the session's last record). Every record has exactly one parent, so this follows the branch the conversation actually took; walking forward is ambiguous, since parallel tool calls give each `tool_use` record its own `tool_result` child and `type: progress` records fork side-chains off the same parent.
- A compaction boundary mid-turn re-roots the chain; the answer is then the last text found on the way back to the boundary. Only when that finds nothing does the walk fall back to following first (non-`progress`) children forward.
- A prompt is "real" if it has typed text (bare string, or a text block — e.g. a pasted screenshot with a caption) and is not a synthetic text block riding on a `tool_result` turn, a harness-injected wrapper (`<task-notification>`, `<command-name>`, `<bash-input>`/`<bash-stdout>`, local-command caveats), or a record the harness marks `isMeta` or `isCompactSummary` (matches `/prompts`' definition exactly).

**Use when**: You need "what did I ask, what did it finally say" for a specific turn or set of turns, without eyeballing timestamps between `/prompts` and `/messages` or binary-searching `/message/<n>` by hand.

---

## Query Parameters

### Legacy ?summary (deprecated)

**Description**: Overview plus per-tool success rates, message sizes and thinking-block count

**Syntax**:
```bash
reveal 'claude://session/<session-name>' --detail summary
```

**Example**:
```bash
reveal claude://session/infernal-earth-0118 --detail summary
```

**Output**: The overview fields plus `tool_success_rate` (per tool: success, failure, total, success_rate), `avg_message_size`, `max_message_size` and `thinking_blocks`. There is no timeline, event list or recommendation

**Use when**: Quick session understanding, post-session review

---

### ?timeline

The existing query selector returns the chronological message timeline, like
`/timeline`: `reveal claude://session/my-session --timeline`.

### ?digest

**Description**: Query-param alias for [`/digest`](#14-digest) — composed overview + prompts + assistant narrative in one call

**Syntax**:
```bash
reveal 'claude://session/<session-name>' --digest
```

**Example**:
```bash
reveal claude://session/infernal-earth-0118 --digest
```

**Output**: Same as `/digest` — see that section for full output shape.

**Use when**: Same as `/digest`; use whichever form (path or query param) fits your URI more naturally.

---

### ?tokens

**Description**: Token usage breakdown by turn — input, output, cache read/write tokens per assistant message

**Syntax**:
```bash
reveal 'claude://session/<session-name>' --tokens
```

**Example**:
```bash
reveal claude://session/infernal-earth-0118 --tokens
```

**Output**: One row per API message: `message_index`, `timestamp`, `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_created_tokens`, `cumulative_input`; `totals` adds `cache_hit_rate`

**Use when**: Audit token cost, identify expensive turns, compare sessions by cost

---

### ?patches

**Description**: JSON only: add each Edit's patch to the files-touched view

**Syntax**:
```bash
reveal 'claude://session/<session-name>/files' --patches true
```

**Example**:
```bash
reveal claude://session/infernal-earth-0118/files --patches true
```

**Output**: Each `operations[]` entry gains `patch`, the Edit's structured hunks (`oldStart`, `oldLines`, `newStart`, `newLines`, `lines`); it is `null` for Read, Write and failed edits. The text view is unchanged

**Use when**: Review exactly what changed in a session's edits, not just which files

---

### ?errors

**Description**: Filter for messages containing errors

**Syntax**:
```bash
reveal 'claude://session/<session-name>' --errors
```

**Example**:
```bash
reveal claude://session/infernal-earth-0118 --errors
```

**Output**: Only messages with errors, error context, error summary

**Use when**: Debug failed sessions, focus on problems

---

### ?tools=<tool>

**Description**: Filter for specific tool usage

**Syntax**:
```bash
reveal 'claude://session/<session-name>' --tools '<ToolName>'
```

**Examples**:
```bash
reveal claude://session/infernal-earth-0118 --tools Bash
reveal claude://session/infernal-earth-0118 --tools Read
reveal claude://session/infernal-earth-0118 --tools Edit
```

**Output**: Only messages/operations involving specified tool

**Use when**: Analyze specific tool behavior, debug tool-specific issues

---

### ?search=\<term\>

**Description**: Case-insensitive search across all session content — text blocks, thinking blocks, tool inputs/descriptions and tool-result output

**Syntax**:
```bash
reveal 'claude://session/<session-name>' --match '<term>'
```

**Examples**:
```bash
reveal claude://session/infernal-earth-0118 --match verify=False
reveal claude://session/infernal-earth-0118 --match 'path traversal'
reveal claude://session/infernal-earth-0118 --match credential
```

**Output**: Matching messages with role, block type (`text`, `thinking`, `tool_use:Bash`, `tool_result`), timestamp, and a 120-char excerpt centered on the match

**Use when**: Find where a specific topic was discussed, compare findings across sessions, locate the message containing a key conclusion

---

### Legacy ?contains=<text> (deprecated)

**Description**: A modifier, not a stand-alone filter. On `/messages` it filters narrative turns; combined with `tools=` or `errors` it filters tool-result content. Anywhere else (the session root, the `tail` slice, `/errors`) it exits 2 (use `?search=<term>` for a whole-session search)

**Syntax**:
```bash
reveal 'claude://session/<session-name>/messages' --match '<text>'
```

**Examples**:
```bash
reveal claude://session/infernal-earth-0118/messages --match reveal
reveal claude://session/infernal-earth-0118 --tools Bash --match error
reveal claude://session/infernal-earth-0118/messages --match 'import pandas'
```

**Output**: Case-insensitive match. On `/messages`, the narrative turns that contain the text; with `tools=`, the results of that tool whose output contains it (tool inputs are not searched)

**Use when**: Find specific topics, track keyword usage, search conversations

---

### Legacy ?raw (deprecated)

**Description**: On `/prompts` or `/messages`, return every raw role record unfiltered (text, thinking, tool_use, tool_result blocks all included) instead of the narrative-only extract. Replaces the old standalone `/user` and `/assistant` elements and the `?role=user|assistant` query param (both removed; a request for `/user`, `/assistant` or any other unknown element falls back to the session overview with rc 0 and no warning, and `?role=` is ignored with a warning) — `/prompts?raw` reaches full parity with `/user`'s old scope (every role=user record, tool-result wrapper turns included, not narrowed to real prompts); `/messages?raw` reaches parity with `/assistant`'s old scope.

**Syntax**:
```bash
reveal 'claude://session/<session-name>/prompts' --detail raw
reveal 'claude://session/<session-name>/messages' --detail raw
reveal 'claude://session/<session-name>/messages' --detail raw   # + disable 600-char truncation
```

**Examples**:
```bash
reveal claude://session/infernal-earth-0118/prompts --detail raw
reveal claude://session/infernal-earth-0118/messages --detail raw
```

**Output**: Every raw record for that role, normalized to a block list — nothing skipped, nothing filtered.

**Use when**: Bulk forensic scanning — e.g. skimming every tool-result payload or every tool_use's exact arguments across a whole session at once. For reading intent or findings, prefer plain `/prompts` and `/messages` — they're lighter and skip harness/tool noise.

---

### Latest assistant turns (legacy ?tail=N is deprecated)

**Description**: Show the last N assistant turns — fast session recovery ("where did it stop?")

**Syntax**:
```bash
reveal 'claude://session/<session-name>/messages' --limit N --sort=-message_index
```

**Examples**:
```bash
reveal claude://session/infernal-earth-0118/messages --limit 3 --sort=-message_index
reveal claude://session/infernal-earth-0118/messages --limit 1 --sort=-message_index
```

**Use when**: Resuming a session and only need the most recent turns, not the full history

---

### Latest assistant turn (legacy ?last is deprecated)

**Description**: Show the last assistant turn only — shorthand for `?tail=1`

**Syntax**:
```bash
reveal 'claude://session/<session-name>/messages' --limit 1 --sort=-message_index
```

**Use when**: The fastest way to check "what did the assistant just say/do" — cheaper than a full session read

---

### Composite Queries

Combine multiple query parameters:

```bash
# Bash errors
reveal claude://session/my-session --errors --tools Bash

# Assistant narrative turns about reveal
reveal claude://session/my-session/messages --match reveal

# Read operations with errors
reveal claude://session/my-session --errors --tools Read
```

---

## Progressive Disclosure Pattern

The claude:// adapter uses **progressive disclosure** to provide exactly the level of detail needed:

### Level 1: Overview (Token-Efficient)

**Command**:
```bash
reveal claude://session/my-session
```

**Token cost**: ~300-500 tokens

**Returns**:
- Session name
- Message count
- Tool call count
- Duration
- Tool summary (top tools with counts)

**Use when**: Initial session assessment, quick status check

---

### Level 2: Specific Analysis (Moderate Detail)

**Commands**:
```bash
reveal claude://session/my-session/tools      # Tool analytics
reveal claude://session/my-session/files      # File operations
reveal claude://session/my-session/workflow   # Operation sequence
```

**Token cost**: ~500-1000 tokens per element

**Returns**: Complete data for requested analysis type

**Use when**: Need specific aspect understanding

---

### Level 3: Filtered Analysis (Targeted Detail)

**Commands**:
```bash
reveal claude://session/my-session --errors           # Only errors
reveal claude://session/my-session --tools Bash       # Only Bash usage
reveal claude://session/my-session --match reveal    # Text search (whole session)
```

**Token cost**: ~400-800 tokens (depends on filter match count)

**Returns**: Filtered messages/operations matching criteria

**Use when**: Debugging specific issues, targeted analysis

---

### Level 4: Deep Analysis (Comprehensive)

**Commands**:
```bash
reveal claude://session/my-session --detail summary          # Full summary
reveal claude://session/my-session/thinking         # All thinking blocks
reveal claude://session/my-session --errors --tools Bash # Composite filter
```

**Token cost**: ~1000-2000 tokens

**Returns**: The facts each command prints (success rates, thinking blocks, Bash calls and errors); none of them adds insights or recommendations

**Use when**: Deep understanding needed, optimization analysis, comprehensive review

---

### Pattern Summary

```
Overview (300 tokens)
   ↓
Specific analysis (500 tokens)
   ↓
Filtered analysis (600 tokens)
   ↓
Deep analysis (1500 tokens)
```

**Rule**: Start shallow, drill down only when needed

---

## Tool Usage Analytics

### Success Rate Calculation

**Formula**:
```
Success Rate = (Successful Calls / Total Calls) × 100
```

**Determination**:
- **Success**: Tool result returned without error
- **Failure**: Tool result contains error or exception

**Example** (`/tools` JSON, one entry per tool under `tools`):
```json
{
  "Bash": {"count": 10, "success_rate": "80.0%", "success": 8, "failure": 2}
}
```

`success_rate` is a string with a `%` sign here; `?summary` reports `tool_success_rate.<Tool>` with `success`, `failure`, `total` and a numeric `success_rate`.

---

### Common Tool Patterns

reveal does not count repeated operations or pair tools. `/tools` lists each call in order, and its JSON `details.<Tool>[]` entries carry `message_index`, `tool_use_id`, `timestamp`, `detail` (the Bash description or the file path) and `caller_type`. Frequencies and patterns are for the reader or a script to derive from those lists, for example:

```bash
reveal claude://session/my-session/tools --format json | jq -r '.details.Bash[].detail' | sort | uniq -c | sort -rn
```

---

### Tool Success Rate Thresholds

| Success Rate | Status | Action |
|--------------|--------|--------|
| **90-100%** | Excellent | No action needed |
| **75-89%** | Good | Monitor for patterns |
| **50-74%** | Fair | Investigate failures |
| **< 50%** | Poor | Review usage patterns, consider alternatives |

---

### Tool Usage Insights

**High Read tool usage**: Might indicate:
- Heavy file inspection (normal for debugging)
- Repeated file reads (optimization opportunity)
- Missing context (agent re-reading same files)

**High Bash tool failures**: Might indicate:
- Command syntax issues
- Environment problems
- Permission issues

**High Edit tool failures**: Might indicate:
- Pattern matching issues (old_string not found)
- File conflicts (file changed between read and edit)
- Incorrect file paths

---

## File Operation Tracking

### Operation Types

**Read operations**:
- **Purpose**: Inspect file contents
- **Typical count**: High (5-20 reads per session)
- **Pattern**: Often repeated for same files

**Write operations**:
- **Purpose**: Create new files
- **Typical count**: Low (0-3 writes per session)
- **Pattern**: Concentrated during implementation

**Edit operations**:
- **Purpose**: Modify existing files
- **Typical count**: Moderate (2-8 edits per session)
- **Pattern**: Iterative refinement

---

### File Access Patterns

**Hotspot detection**:

`/files` JSON has `total_operations`, `unique_files`, `by_operation` (each operation, including empty `Glob` and `Grep`, mapped to the files it touched and how many times) and `operations[]` (`message_index`, `operation`, `file_path`, `timestamp`). reveal does not rank or flag files; count repeats from `operations[]`:

```bash
reveal claude://session/my-session/files --format json | jq -r '.operations[].file_path' | sort | uniq -c | sort -rn | head
```

**Interpreting repeats** (your judgement, not a reveal field):
- **Many accesses to one file**: Potential hotspot, consider why the file needs repeated access
- **Multiple edits**: Iterative refinement (normal) or indecision (review needed)
- **Read-only with a high count**: Reference file or missing information

---

### File Coverage Analysis

**Metrics**:
```json
{
  "summary": {
    "total_files": 15,
```json
{
  "total_operations": 31,
  "unique_files": 15,
  "by_operation": {"Read": {"a.py": 2, "b.py": 1}, "Edit": {"a.py": 1}, "Write": {"c.py": 1}, "Glob": {}, "Grep": {}}
}
```

There is no `summary` object; derive read-only, modified and created sets from `by_operation`.

**Interpretation**:
- **High read-only count**: Exploratory session, debugging, learning
- **High modified count**: Implementation session, bug fixing
- **High created count**: Feature development, scaffolding

---

## Workflow Visualization

### Operation Sequence Analysis

**Linear workflow** (typical):
```
Read → Edit → Bash (test) → Read (verify) → Edit (fix) → Bash (test) ✓
```

**Iterative workflow** (debugging):
```
Read → Bash (test) ✗ → Read → Edit → Bash (test) ✗ → Read → Edit → Bash (test) ✓
```

**Exploratory workflow** (investigation):
```
Read → Read → Read → Bash (check) → Read → Read → Bash (analyze)
```

---

### Workflow Patterns

**Pattern 1: Test-Driven Development**
```
Write (test) → Write (impl) → Bash (pytest) → Edit (fix) → Bash (pytest) ✓
```

**Pattern 2: Iterative Refinement**
```
Read → Edit → Bash (check) → Edit → Bash (check) → Edit → Bash (check) ✓
```

**Pattern 3: Debugging**
```
Bash (reproduce) → Read (investigate) → Edit (fix) → Bash (verify) ✓
```

**Pattern 4: Exploration**
```
Read → Read → Read → Bash (analyze) → Read → Write (summary)
```

---

### Workflow Insights

**Fast convergence** (3-5 steps):
- Clear understanding of problem
- Effective tool selection
- Minimal trial-and-error

**Slow convergence** (10+ steps):
- Unclear problem definition
- Repeated operations (optimization opportunity)
- Trial-and-error approach (consider planning first)

---

## Error Detection

### Error Types

**Tool call errors**:
- Bash command failures (exit code != 0)
- Edit pattern not found
- Read file not found
- Permission denied

**System errors**:
- Timeout
- Network errors
- Resource exhaustion

**Logic errors**:
- Test failures
- Assertion errors
- Validation failures

---

### Error Context

Each error includes:
- **`message_index`** and **`tool_use_id`**: Where the error occurred
- **`error_type`**: How it was classified (for example `is_error_flag`, `pattern_match`)
- **`content_preview`**: The first 300 characters of the error text
- **`timestamp`**
- **`context`**: The failing call, not surrounding messages: `tool_name`, `tool_input_preview`, `thinking_preview` (the thinking just before it) and `prior_action`

**Example**:
```json
{
  "message_index": 67,
  "tool_use_id": "toolu_01...",
  "error_type": "is_error_flag",
  "content_preview": "Exit code 1 ...",
  "timestamp": "2026-10-27T06:17:26.977Z",
  "context": {
    "tool_name": "Bash",
    "tool_input_preview": "pytest tests/test_main.py",
    "thinking_preview": "Running tests to verify fix...",
    "prior_action": "Edit"
  }
}
```

---

### Error Analysis

**Recurring errors**: Same error multiple times
- **Indicates**: Misunderstanding, environment issue, incorrect approach
- **Action**: Review error pattern, check environment, consider alternative approach

**Cascading errors**: One error triggers others
- **Indicates**: Root cause issue
- **Action**: Focus on first error in sequence

**Isolated errors**: Single error, then recovery
- **Indicates**: Normal trial-and-error, environment glitch
- **Action**: Usually no concern unless recurring

---

## Token Analysis

### API Token Usage

The overview's `token_summary` and the `?tokens` view report the API's own usage figures, not estimates. Claude Code writes one JSONL record per content block of a reply and every record repeats that reply's usage (input and cache figures stay the same, output grows while it streams), so records are grouped by `message.id` and counted once, at their largest value. `?tokens` has one entry per API message.

### Token Estimation

**Formula**: `tokens ≈ characters / 4`

**Accuracy**: ±10% (approximation, actual tokenization varies)

---

### Thinking Block Analysis

`/thinking` JSON reports `thinking_block_count`, `blocks_without_text` (blocks whose text the transcript did not store, common with current models), `total_chars`, `total_tokens_estimate` and `blocks[]` (`message_index`, `content`, `char_count`, `token_estimate`, `timestamp`). It has no averages, largest block or frequency rating.

---

### Token Optimization Insights (reader's guide, not reveal output)

**High thinking token usage** (>30% of session):
- **Potential issue**: Over-analysis, repetitive thinking
- **Action**: Consider more direct approaches, reduce unnecessary reasoning

**Large thinking blocks** (>500 tokens):
- **Potential issue**: Complex reasoning chains
- **Action**: Review if complexity is justified, consider breaking down problem

**Frequent thinking blocks** (>20 blocks):
- **Potential issue**: Excessive internal deliberation
- **Action**: Improve prompt clarity, provide more context upfront

---

## Detailed Workflows

### Workflow 1: Post-Session Review

**Scenario**: Understand what happened in a completed session

**Steps**:

```bash
# Step 1: Quick overview
reveal claude://session/my-session
# Returns: Message count, tool usage, duration, summary

# Step 2: Check for errors
reveal claude://session/my-session --errors
# Returns: Any errors that occurred

# Step 3: Analyze tool usage
reveal claude://session/my-session/tools
# Returns: Tool counts, success rates

# Step 4: Review file operations
reveal claude://session/my-session/files
# Returns: Files modified, created, read

# Step 5: Comprehensive summary
reveal claude://session/my-session --detail summary
# Returns: Overview plus per-tool success rates and message sizes
```

**Automation**:
```bash
#!/bin/bash
SESSION="$1"
echo "=== Session Overview ==="
reveal claude://session/$SESSION

echo -e "\n=== Errors ==="
reveal "claude://session/$SESSION" --errors

echo -e "\n=== Tool Usage ==="
reveal claude://session/$SESSION/tools

echo -e "\n=== Files Modified ==="
reveal claude://session/$SESSION/files
```

---

### Workflow 2: Debug Failed Session

**Scenario**: Find why a session failed and what went wrong

**Steps**:

```bash
# Step 1: Check for errors
reveal claude://session/failed-build --errors
# Returns: All errors with context

# Step 2: View workflow to find failure point
reveal claude://session/failed-build/workflow
# Returns: Chronological operations, identifies where failure occurred

# Step 3: Check specific tool failures
reveal claude://session/failed-build --errors --tools Bash
# Returns: Bash command failures specifically

# Step 4: Review error context
reveal claude://session/failed-build/errors
# Returns: Detailed error information with surrounding messages

# Step 5: Analyze tool success rates
reveal claude://session/failed-build/tools
# Returns: Which tools had issues
```

---

### Workflow 3: Token Optimization

**Scenario**: Identify token waste and optimize session efficiency

**Steps**:

```bash
# Step 1: Get summary with token estimates
reveal claude://session/my-session --detail summary
# Returns: Overview with token usage patterns

# Step 2: Analyze thinking blocks
reveal claude://session/my-session/thinking
# Returns: All thinking blocks with token estimates

# Step 3: Check for repeated Read operations
reveal claude://session/my-session --tools Read
# Returns: All Read operations (look for duplicates)

# Step 4: Identify file hotspots
reveal claude://session/my-session/files
# Returns: Files touched by operation (count repeats yourself, see File Access Patterns)
```

**Optimization ideas** (the reader's judgement, not reveal output):
- **Repeated reads of same file**: Use context management, pass context explicitly
- **Large thinking blocks**: Simplify prompts, provide clearer direction
- **High file access count**: Consider summarizing or caching file content

---

### Workflow 4: Agent Behavior Analysis

**Scenario**: Understand how agent approached a problem

**Steps**:

```bash
# Step 1: View workflow sequence
reveal claude://session/my-session/workflow
# Returns: Chronological tool operations

# Step 2: Analyze tool selection
reveal claude://session/my-session/tools
# Returns: Which tools were chosen and how often

# Step 3: Track context changes
reveal claude://session/my-session/context
# Returns: Directory and branch changes

# Step 4: Review thinking process
reveal claude://session/my-session/thinking
# Returns: Agent reasoning and decision-making
```

---

### Workflow 5: Session Comparison

**Scenario**: Compare two sessions (e.g., successful vs failed)

**Steps**:

```bash
# Session 1 analysis
reveal claude://session/successful-session/tools > session1-tools.json
reveal claude://session/successful-session/workflow > session1-workflow.json

# Session 2 analysis
reveal claude://session/failed-session/tools > session2-tools.json
reveal claude://session/failed-session/workflow > session2-workflow.json

# Compare with diff
diff -u session1-tools.json session2-tools.json
diff -u session1-workflow.json session2-workflow.json
```

**Analysis**:
- Tool usage differences
- Workflow pattern differences
- Success rate differences

---

### Workflow 6: Continuous Monitoring

**Scenario**: Track session quality over time

**Setup monitoring script**:

```bash
#!/bin/bash
# monitor-sessions.sh

SESSION_DIR="$HOME/.claude/projects/my-project"

for session in $(ls -1t $SESSION_DIR | head -10); do
  echo "=== $session ==="

  # Get success rate
  SUCCESS_RATE=$(reveal claude://session/$session/tools --format json | \
    jq -r '([.tools[] | .success] | add) / ([.tools[] | .count] | add) * 100')

  # Get error count
  ERROR_COUNT=$(reveal "claude://session/$session" --errors --format json | \
    jq -r '.error_count // 0')

  echo "Success Rate: $SUCCESS_RATE%"
  echo "Errors: $ERROR_COUNT"

  # Alert if issues
  if (( $(echo "$SUCCESS_RATE < 80" | bc -l) )) || [ "$ERROR_COUNT" -gt 5 ]; then
    echo "⚠️  Session quality issues detected"
  fi

  echo ""
done
```

---

## Performance Considerations

### Operation Timing

Measured on a 1.6 MB and a 5.5 MB transcript: the overview, `?summary`, `/workflow` and `/tools` each took 0.28-0.32 s. The time is dominated by interpreter start-up and loading the JSONL file, which every view pays, so no view is meaningfully faster than another. Choose a view by the size of its output, not by speed.

---

### Optimization Strategies

#### 1. Progressive Disclosure

Start with overview, drill down only when needed:

```bash
# ❌ Expensive: Jump to comprehensive analysis
reveal claude://session/my-session --detail summary

# ✅ Efficient: Start with overview
reveal claude://session/my-session
# If issues detected:
reveal claude://session/my-session --errors
# If deeper analysis needed:
reveal claude://session/my-session --detail summary
```

**Token savings**: 60-70%

---

#### 2. Targeted Filtering

Use filters to reduce output:

```bash
# ❌ Large output: All messages
reveal claude://session/my-session

# ✅ Focused: Only Bash usage
reveal claude://session/my-session --tools Bash

# ✅ Even more focused: Bash errors only
reveal claude://session/my-session --errors --tools Bash
```

**Output reduction**: 80-90%

---

#### 3. Element Selection

Choose specific elements instead of full summary:

```bash
# ❌ Heavy: Full summary
reveal claude://session/my-session --detail summary

# ✅ Light: Just what you need
reveal claude://session/my-session/tools  # Only tool analytics
reveal claude://session/my-session/files  # Only file operations
```

**Note**: Each view takes about the same time (around 0.3 s on a few-MB transcript, dominated by start-up and loading the file); choose by output size, not speed.

---

#### 4. JSON Output for Automation

Use JSON format for programmatic analysis:

```bash
# Parse with jq for efficient filtering
reveal claude://session/my-session/tools --format json | jq '.tools | to_entries[] | select((.value.success_rate | rtrimstr("%") | tonumber) < 80)'
```

**Benefit**: Client-side filtering, reduced output, easier parsing

---

## Limitations

### Current Limitations

1. **Conversation file dependency**
   - **Requirement**: Conversation JSONL file must exist in `~/.claude/projects/`
   - **Impact**: Can't analyze sessions without saved conversations
   - **Workaround**: Ensure conversations are saved

2. **Session name matching**
   - **Limitation**: Session name must match directory name pattern
   - **Impact**: Non-standard session names may not be found
   - **Workaround**: Use exact session name from directory listing
   - **Several transcripts under one name**: a session directory can hold more than one transcript (the session was re-entered). `claude://session/<name>` orders candidates by their first recorded timestamp string, then filename, and names the others in a warning; open one of them with `claude://session/<uuid>`.

3. **Token estimation accuracy**
   - **Limitation**: Approximation (chars / 4), not exact tokenization
   - **Accuracy**: ±10%
   - **Impact**: Token counts are estimates, not precise
   - **Workaround**: Use for relative comparison, not absolute values

4. **Live sessions are read as written**
   - Results reflect the transcript up to the last record written, so a running session can be analyzed

5. **No session modification**
   - **Limitation**: Read-only analysis (can't edit conversations)
   - **Design**: Intentional (inspection tool, not editor)

6. **Cross-session search available via `reveal claude://sessions/ --match term`**
   - **Status**: Implemented — byte-scans every session JSONL file in parallel, decodes the sessions that scan cannot rule out, returns one snippet per match
   - **Default**: 20 results; use `--all` for full scan; `?since=DATE` narrows corpus
   - **Examples**: `reveal claude://sessions/ --match validate_token`, `reveal claude://sessions/ --since 2026-03-01 --match auth`

---

### Design Limitations (Intentional)

1. **No conversation editing**: Read-only (by design)
2. **Cross-session search available** via `reveal claude://sessions/ --match term`; full multi-session analysis not supported (by design)
3. **No real-time monitoring**: File-based analysis only (by design)

---

## Error Messages

### Common Errors and Solutions

#### Error: "Conversation not found for session"

**Meaning** (exit 2 for direct transcript views): no transcript matched the name by directory name, full UUID, first 8 hex characters, or any trailing part of the UUID. Invalid names and empty session directories give the same message.

**Solutions**:
```bash
# List available sessions
reveal claude://

# Check the base path
reveal 'claude://session/<name>' --base-path ~/my-sessions
```

A stock Claude Code install stores transcripts at `~/.claude/projects/<project-dir>/<uuid>.jsonl`.

---

#### Cross-session search

Cross-session content search is fully implemented via `reveal claude://sessions/ --match term`:

Search matches decoded message blocks and `toolUseResult` sidecars, so JSON
escaping does not change whether text matches. File tracking likewise matches
decoded paths, including Unicode and Windows backslashes. Record field names
alone are not content hits. Excerpts use original text positions even when
lowercasing expands a character.

Ordinary substring search uses Unicode lowercase matching; `?word` retains
Unicode regex word-boundary matching. Neither adds accent normalization or full
case folding. Session content searches match decoded records. A parallel byte
scan first skips the sessions whose bytes cannot hold a term: it tests only the
words JSON cannot spell another way (not quotes, backslashes or number text),
and decodes any file with an escape it cannot see through. Skipped sessions
are `source-absent` in `meta.session_content`; `?since` and `?until` still
narrow large stores.

```bash
# Find sessions mentioning a term (20 most recent matches by default)
reveal claude://sessions/ --match validate_token

# Scope to recent sessions (much faster on large stores)
reveal claude://sessions/ --since 2026-03-01 --match auth

# Path-based alias
reveal 'claude://search/validate_token'

# Show all matches (no 20-result limit)
reveal claude://sessions/ --match auth --all

# Widen the context snippet around each match (default 120, range 60–500)
reveal claude://sessions/ --snippet 300 --match validate_token

# Whole-word match (no substring hits: "auth" won't match "authenticate")
reveal claude://sessions/ --word --match auth
```

**Query parameters:**

| Param | Effect |
|-------|--------|
| `?search=TERM` | Term to find (case-insensitive substring by default) |
| `?since=DATE` | `today`, a period (`YYYY`, `YYYY-MM`, `YYYY-MM-DD`) or a time — narrows the corpus before scanning (faster); any other value exits 2 |
| `?until=DATE` | Upper bound in the same forms, the whole day included — pairs with `?since=` for a date range (`?since=2026-06-10&until=2026-06-12`) |
| `?word` | Whole-word match — prevents substring hits |
| `?snippet=N` | Characters of context around each match. Default `120`, clamped to `60–500`. Use a larger value when the 120-char default doesn't show enough to understand why the term matched. |
| `?filter=SUBSTRING` | Filter the session *list* (not content search) by name substring — alias of `?search=` for list-filtering mode (`?filter=auth-refactor`) |

---

#### Short session IDs

Use the full UUID, its first 8 hex characters (`2627362f`), or any trailing part of it. Shorter prefixes such as 7 characters do not resolve. A friendly name (`infernal-earth-0118`) works where a session-naming layer provides one.

---

#### Malformed transcript lines

Ordinary session views skip malformed JSON and non-object records while retaining
usable decoded object records. `meta.transcript_analysis` reports candidate,
analyzed and failed record counts plus the first failed line; a source-loss
warning distinguishes failed input from a genuinely empty transcript. Blank
lines are not records. These are JSON decoding/object counts, not a guarantee
that every record payload satisfies every view's semantic requirements.

Direct transcript views use these source decisions for execution outcomes: complete
answers, genuine empty sources and declared display cuts exit 0; a missing requested
transcript or a rejected control exits 2; required read/decode, lookup/selection or
record loss and failed requested output exit 3. Usable partial answers survive with
`analysis_incomplete`; fully failed source becomes a registered MCP tool error.
The Python API retains returned partial data and its source proof, while native
read/decode exceptions still raise.

This scope covers overview/summary, messages/prompts (including raw), thinking,
tools, files, workflow, session agents, context, timeline, errors, tokens, digest,
exchanges, session search/composite filters, indexed `/message/N` and `/message`
ranges. Invalid or out-of-range indices after a healthy read give exit 2; lost
records cannot prove an index absent and retain exit 3. Negative indices count
backward from the decoded object records. Ranges remain 1-indexed over user and
assistant turns and preserve their raw record indices through display cuts.
Continuation chains qualify their optional README source separately, as described
under [chain](#13-chain). Prompt history also qualifies its consumed records and
payloads, as described under [Prompt History](#claudehistory--prompt-history).
Settings/config JSON also qualify acquisition and preserve scalar values; see
[User Settings](#claudesettings--user-settings) and
[Install Config](#claudeconfig--install-config).
[Path Diagnostics](#claudeinfo--path-diagnostics) qualifies path inventory.
Ordinary workspace catalogs also qualify named-entry acquisition, as described
below. Reserved namespace paths, including names beginning with `chain`, reach
their own readers before session-chain selection. Plan/agent lookups and hook
event details qualify their own acquisition, as described below. Stdin and mixed batches retain legacy completeness behavior; a warning
there is not yet guaranteed to change the exit code.

Unsupported session subpaths and suffixes on root-only `info`, `history`,
`settings`, `config` and `sessions` resources give exit 2, before reading the
requested answer source. A trailing slash remains a root spelling. Use
`settings?key=...`/`config?key=...` for key lookup and `session/NAME` for a session.
The removed `/user` and `/assistant` suffixes retain their legacy overview
fallback; they do not restore role filtering. Empty `session/` remains a missing
session request. Element and batch transports keep their existing routing policy.

The canonical `match` query/API control uses each resource's existing text
population. At a session root it searches message content; on `/messages` it
filters narrative turns; with `tools`/`errors` or on `/errors` it filters tool
results through the existing composite reader. On `/workflow`, it matches literal
substrings of tool name or operation detail, using the existing CLI selection
helper rather than tool-result text. On session catalogs it searches
cross-session content; plan/agent/memory listings and history match their own
text. For example, `reveal claude://session/my-session/messages --match Fixed` is a
narrative filter, while `reveal claude://session/my-session --match Fixed` searches all
message content. A repeated `match` ANDs its terms per row of the answer (per
message in a session search, per session across sessions, per turn, tool
result, history entry, plan, agent, memory or workflow row):
`reveal claude://history --match fix --match auth` keeps the entries holding both. JSON
echoes the terms as a list, one term included (`term`, `search`, the composite
`query` receipt's `contains`, `meta.workflow_selection.match`); text prints one
term as itself and several joined by `AND`. Raw records and views without an
existing text matcher reject `match` with exit 2. Conflicting legacy `search`/`contains` controls also reject;
equal controls for the same population coalesce. URI `match` values percent-decode
once, preserving literal plus signs; API values remain literal,
and original URI conflicts validate before API overrides. Legacy names retain
their existing populations. Legacy parameter retirements are recorded separately.

The canonical session `view` control selects an existing reader without adding
another analysis path: `reveal claude://session/my-session --view messages` is the same
reader as `/messages`. Supported names are `overview`, `messages`, `prompts`,
`thinking`, `tools`, `files`, `workflow`, `agents`, `context`, `timeline`, `errors`,
`tokens`, `digest`, `exchanges`, `message`, `search` and `chain`. `view=search`
uses content search, with `match` supplying the text (without one it exits 2); `view=chain` reads the
optional continuation metadata independently of transcripts. Equal path/view
selectors coalesce; conflicting path or legacy query selectors reject with 2.
Non-session namespaces reject `view`. API `view=None` clears a valid URI view,
and invalid original views cannot be hidden by API overrides. Existing path
spellings retain their readers, scopes and source receipts.

Canonical `detail` uses `summary`, `normal`, `full` or `raw`. `normal` preserves
the selected reader's default. `summary` selects existing overview analytics;
`raw` on messages/prompts selects the existing role-record population. `full`
expands existing message/range/exchange/workflow/tool-call text displays, with
`full: true` retained in JSON (also present for raw detail). Other readers or
unsupported levels reject with exit 2. Conflicting legacy detail flags reject;
original URI level/scope errors validate before API overrides. The requested
full/raw marker cannot be removed by presentation. Raw prompt detail also prints
the selected raw tool-result bodies instead of only the legacy compact counts.
Legacy flags retain their
readers; display controls are not reported as source filters.

Canonical `where` scopes session catalog listings with repeatable
`session~=TEXT` expressions, ANDed with each other and any legacy `filter`.
Matching is a case-insensitive literal substring of the catalog's session label
(derived from its project/session directory or UUID filename), not a README
title, arbitrary transcript filename or message-content search. For example,
`reveal claude://sessions --where 'session~=refactor' --where 'session~=auth'` requires both
substrings. The selected expressions and their rule remain in `scope.where`
and `scope.where_rule`. On `/workflow`, repeated `tool==NAME` expressions AND
case-insensitive exact tool-name equality, reusing the legacy workflow type
filter. They combine with workflow `match` before sorting and pagination. For
example, `reveal claude session/NAME --view workflow --where 'tool==Bash'
--match pytest --limit 1` filters the existing collapsed operation rows first.
`meta.workflow_selection` records requested predicates/text and measured
before/selected counts; full `total_steps` and `collapsed_steps` remain source
population counts. Presentation cannot erase or alter this receipt. Empty
predicate lists apply no constraints. Other fields/operators or misplaced
expressions reject with exit 2; catalog predicates cannot combine with
cross-session content-search mode. URI expression
values percent-decode once; typed API values stay literal. Acquisition loss
remains exit 3 even when predicates hide every acquired row; MCP retains source
proof and reads follow-up source state afresh.

Canonical `sort`, `offset` and `limit` control supported list-shaped answers.
Rows are sorted first (use `-FIELD` for descending), then skipped, then capped;
`limit=0` is uncapped. Omitting sort keeps the existing source order. Recognized
sort fields are declared per answer type in `help://schemas/claude`; nulls sort
last in either direction using the shared result-control comparator. Aggregate
or singular answers without a list reject these controls with exit 2.

`meta.pagination` records the selected field, original row population, page size
and request. Its counts describe the pagination stage before further output
budgets; source counts and receipts stay intact. Explicit canonical page controls
bypass the legacy catalog/search/history display caps. They cannot combine with
legacy slicing/filter flags or query `tail`/`last`; equal `--all`/uncapped requests
coalesce. Legacy `tail` ordering and zero behavior remain unchanged. Display cuts,
including empty pages past the end, give exit 0 after complete analysis; source
loss remains exit 3 even if the page is empty. `limit=0` does not lift source caps
such as chain traversal's 50-session ceiling. Known chain/README acquisition
counts remain full traversal counts when only part of the chain is displayed.
MCP keeps usable partial pages, rejects failed acquisition and reads follow-up
source state afresh.

Catalog `since`/`until` bounds apply in the native reader before canonical
predicates and pages. `scope.date_window` records the normalized window, original
request and stage counts; `today` is resolved once for that selection. Existing
lexical ISO-string bounds and inclusive end-of-day behavior remain. Presentation
cannot remove or rewrite the measured window, and original metadata acquisition
receipts still cover entries before date filtering.

Store listings (`claude://` and `claude://sessions`) also qualify their required
directory and metadata acquisition. `meta.session_catalog` counts non-agent
JSONL-named candidates, acquired entries and failed metadata operations before
name/date filters, plus directory discovery failures. A JSONL-named symlink
whose target is missing (a session directory's `conversation.jsonl` link,
before or after its transcript) holds no transcript: it is counted in `dangling_links`,
not as a candidate, and changes no exit. Known entries survive
partial acquisition; filtering all of them away still exits 3 when acquisition
was incomplete. A genuinely empty catalog and disclosed display cuts exit 0.
Cross-session content search (including `search/TERM`) and file tracking
(`files/PATH`) also qualify their required reads. `meta.session_content` counts
sessions after date scoping and records consumed for each decision. Search stops
at its first content match; its receipt says `matched-prefix`, without claiming
to have checked later records. File tracking consumes the full source. A session
whose bytes the parallel byte scan proved to lack a required term is not read:
its receipt says `source-absent` with no records, so damage in it changes no exit. The answer
counts every session's receipt by decision (`decisions`) and lists only the degraded ones in `sources`
(`sources_listed: degraded`); `--detail full` lists every receipt (`sources_listed: all`). Malformed
or non-object records, repaired decoding and required read/analysis failures
give exit 3, retaining usable results from other sessions. Missing file-tracking
paths give exit 2. An empty search term (`claude://search` or `--view search` with no
term, `?search=`, `--match ''`) exits 2 before any content read. `sessions_scanned` retains its legacy candidate-count meaning;
the receipt supplies measured scan counts. Display cuts retain match counts and
source receipts. MCP keeps usable partial answers, rejects fully failed scans,
and re-reads source decisions on follow-up requests.

Single plan and agent lookups also qualify acquisition. Exact filenames take
precedence over prefix matching; nested paths and glob prefixes retain their
existing matching behavior. An ambiguous prefix remains a successful plural
`claude_plans`/`claude_agents` answer with `ambiguous`, `matches` and `query`.
`meta.workspace_analysis.lookup` records the resolution and selected source.
A confirmed missing request exits 2; selection/discovery/read/metadata loss and
replacement decoding exit 3. Known bodies survive later metadata failure, and
partial discovery retains its known matches without claiming completeness.
Successful empty bodies exit 0. The envelope identifies a selected file as a
file. MCP retains usable partial bodies or candidate names, rejects failed
acquisition and reads source state again on follow-up requests.

Hook-event detail also qualifies the selected script file or event directory.
Its envelope names that file/directory; `meta.workspace_analysis.hook_event`
records the selected kind and source. Confirmed missing events or roots exit 2.
Failed selection, enumeration, script metadata, body reads or replacement
decoding exit 3; known scripts and bodies remain available. Empty event
directories exit 0. Directory entries are inspected for metadata without
reading script bodies. MCP preserves usable partial results, rejects fully
failed acquisition and re-reads event sources on follow-up requests.

`meta.transcript_selection` records lookup and first-timestamp selection decisions.
Unknown timestamps sort last. A recovered decode in an unselected candidate does
not make the answer incomplete when the required timestamp field is unchanged;
it is disclosed as `source_recovered`. Damage to that field, a failed prefix parse
or directory lookup loss remains required loss. Switching the store with
`--base-path` replaces cached records and source proof together.

---

## Tips & Best Practices

### 1. Start with Overview, Then Drill Down

```bash
# ❌ Wasteful: Jump to deep analysis
reveal claude://session/my-session --detail summary

# ✅ Efficient: Progressive disclosure
reveal claude://session/my-session              # Overview
# If issues detected:
reveal claude://session/my-session --errors       # Focus on problems
# If deeper understanding needed:
reveal claude://session/my-session/workflow     # Full sequence
```

**Token savings**: 60-70%

---

### 2. Use Filters for Targeted Analysis

```bash
# ✅ Focus on specific tool
reveal claude://session/my-session --tools Bash

# ✅ Find errors only
reveal claude://session/my-session --errors

# ✅ Combine filters
reveal claude://session/my-session --errors --tools Bash
```

**Benefit**: Reduced noise, faster analysis

---

### 3. Analyze Tool Success Rates

```bash
# Check overall tool health
reveal claude://session/my-session/tools

# Tools with <80% success rate need investigation
```

**Action items**:
- <50% success rate: Review usage patterns, consider alternatives
- 50-80%: Investigate common failures
- >80%: Acceptable, monitor for trends

---

### 4. Track File Hotspots

```bash
# Identify frequently accessed files
reveal claude://session/my-session/files
```

**High access count (>5)**:
- **Why**: Complex file, unclear structure, repeated exploration
- **Action**: Consider summarizing, improving documentation, caching content

---

### 5. Review Workflow for Patterns

```bash
# Understand operation sequence
reveal claude://session/my-session/workflow
```

**Look for**:
- Repeated operations (optimization opportunity)
- Failed operation sequences (debugging patterns)
- Inefficient patterns (Read → Edit → Read → Edit instead of Read → Edit)

---

### 6. Use JSON Output for Automation

```bash
# Extract success rates
reveal claude://session/my-session/tools --format json | \
  jq '.tools | to_entries[] | select((.value.success_rate | rtrimstr("%") | tonumber) < 80)'

# Extract error messages
reveal claude://session/my-session --errors --format json | \
  jq '.errors[].content_preview'

# Count specific tool usage
reveal claude://session/my-session/tools --format json | \
  jq '.tools.Bash.count'
```

---

### 7. Compare Sessions for Quality Trends

```bash
#!/bin/bash
# Compare success rates across recent sessions

for session in $(ls -1t ~/.claude/projects/my-project | head -5); do
  RATE=$(reveal claude://session/$session/tools --format json | jq -r '([.tools[] | .success] | add) / ([.tools[] | .count] | add) * 100')
  echo "$session: $RATE%"
done
```

---

### 8. Analyze Thinking Blocks for Token Optimization

```bash
# Find excessive thinking
reveal claude://session/my-session/thinking --format json | \
  jq '.blocks[] | select(.token_estimate > 500)'
```

**If thinking tokens >30% of session**: Consider clearer prompts, more context upfront

---

### 9. Document Session Patterns

```bash
# Generate session report
{
  echo "# Session: my-session"
  echo ""
  echo "## Overview"
  reveal claude://session/my-session
  echo ""
  echo "## Tool Usage"
  reveal claude://session/my-session/tools
  echo ""
  echo "## Files Modified"
  reveal claude://session/my-session/files
} > session-report.md
```

---

### 10. Monitor Error Patterns Over Time

```bash
#!/bin/bash
# Track error trends

ERROR_LOG="error-trends.csv"
echo "Date,Session,Error Count,Success Rate" > $ERROR_LOG

for session in $(ls -1t ~/.claude/projects/my-project | head -20); do
  ERRORS=$(reveal "claude://session/$session" --errors --format json | jq -r '.error_count // 0')
  SUCCESS=$(reveal claude://session/$session/tools --format json | jq -r '(([.tools[] | .success] | add) / ([.tools[] | .count] | add) * 100) // 0')
  DATE=$(stat -c %y ~/.claude/projects/my-project/$session | cut -d' ' -f1)

  echo "$DATE,$session,$ERRORS,$SUCCESS" >> $ERROR_LOG
done

echo "Error trends logged to $ERROR_LOG"
```

---

## Integration Examples

### 1. jq Integration

**Extract tool success rates** (`tools` is an object keyed by tool name, not an array):
```bash
reveal claude://session/my-session/tools --format json | \
  jq '.tools | to_entries[] | {name: .key, success_rate: .value.success_rate}'
```

**Find low-success tools**:
```bash
reveal claude://session/my-session/tools --format json | \
  jq '.tools | to_entries[] | select(.value.success_rate | rtrimstr("%") | tonumber < 80)'
```

**Count errors** (field is `error_count`, not `count`):
```bash
reveal claude://session/my-session --errors --format json | jq '.error_count'
```

**Extract file paths** (field is `operations[].file_path`, not `files[].path`):
```bash
reveal claude://session/my-session/files --format json | jq -r '.operations[].file_path' | sort -u
```

---

### 2. Python Integration

```python
import subprocess
import json

def analyze_session(session_name):
    """Analyze session and return metrics."""
    result = subprocess.run(
        ['reveal', f'claude://session/{session_name}/tools', '--format', 'json'],
        capture_output=True,
        text=True
    )

    data = json.loads(result.stdout)
    tools = data['tools']  # an object keyed by tool name; success_rate is a string like "85.7%"

    return {
        'session': session_name,
        'overall_success_rate': round(100 * sum(v['success'] for v in tools.values())
                                      / max(1, sum(v['count'] for v in tools.values())), 1),
        'tool_count': len(tools),
        'low_success_tools': [
            name for name, v in tools.items()
            if float(v['success_rate'].rstrip('%')) < 80
        ]
    }

# Analyze session
metrics = analyze_session('infernal-earth-0118')
print(f"Session: {metrics['session']}")
print(f"Success Rate: {metrics['overall_success_rate']}%")
if metrics['low_success_tools']:
    print(f"⚠️  Low-success tools: {', '.join(metrics['low_success_tools'])}")
```

---

### 3. Shell Script Integration

**Session quality report**:

```bash
#!/bin/bash
# session-report.sh - Generate session quality report

SESSION="$1"

if [ -z "$SESSION" ]; then
  echo "Usage: $0 <session-name>"
  exit 1
fi

echo "=== Session Quality Report: $SESSION ==="
echo ""

# Overview
echo "## Overview"
reveal claude://session/$SESSION

# Tool success rates
echo -e "\n## Tool Success Rates"
reveal claude://session/$SESSION/tools --format json | \
  jq -r '.tools | to_entries[] | "\(.key): \(.value.success_rate)"'

# Error count
echo -e "\n## Errors"
ERROR_COUNT=$(reveal "claude://session/$SESSION" --errors --format json | jq -r '.error_count // 0')
echo "Total errors: $ERROR_COUNT"

if [ "$ERROR_COUNT" -gt 0 ]; then
  echo "Error details:"
  reveal "claude://session/$SESSION" --errors --format json | \
    jq -r '.errors[] | "  - [\(.context.tool_name)] \(.content_preview)"'
fi

# File operations
echo -e "\n## File Operations"
reveal claude://session/$SESSION/files --format json | \
  jq -r '"Files: \(.unique_files), operations: \(.total_operations), edited: \(.by_operation.Edit | length), written: \(.by_operation.Write | length)"'

echo ""
echo "Report complete."
```

---

### 4. Monitoring Dashboard

**Track session health**:

```bash
#!/bin/bash
# dashboard.sh - Live session quality dashboard

PROJECT="my-project"
SESSION_DIR="$HOME/.claude/projects/$PROJECT"

while true; do
  clear
  echo "=== Session Quality Dashboard ==="
  echo "Project: $PROJECT"
  echo "Last updated: $(date)"
  echo ""

  echo "Recent Sessions:"
  echo "--------------------------------"

  for session in $(ls -1t $SESSION_DIR | head -5); do
    SUCCESS=$(reveal claude://session/$session/tools --format json 2>/dev/null | \
      jq -r '(([.tools[] | .success] | add) / ([.tools[] | .count] | add) * 100) // "N/A"')
    ERRORS=$(reveal "claude://session/$session" --errors --format json 2>/dev/null | \
      jq -r '.error_count // 0')

    printf "%-30s | Success: %5s%% | Errors: %2s\n" "$session" "$SUCCESS" "$ERRORS"
  done

  sleep 60
done
```

---

### 5. GitHub Actions Integration

```yaml
name: Session Quality Check

on:
  workflow_dispatch:
    inputs:
      session_name:
        description: 'Session name to analyze'
        required: true

jobs:
  analyze:
    runs-on: ubuntu-latest
    steps:
      - name: Install reveal
        run: pip install reveal-cli

      - name: Analyze session
        id: analyze
        run: |
          SUCCESS_RATE=$(reveal claude://session/${{ inputs.session_name }}/tools --format json | \
            jq -r '([.tools[] | .success] | add) / ([.tools[] | .count] | add) * 100')
          ERROR_COUNT=$(reveal claude://session/${{ inputs.session_name }}?errors --format json | \
            jq -r '.error_count // 0')

          echo "success_rate=$SUCCESS_RATE" >> $GITHUB_OUTPUT
          echo "error_count=$ERROR_COUNT" >> $GITHUB_OUTPUT

      - name: Check quality thresholds
        run: |
          if (( $(echo "${{ steps.analyze.outputs.success_rate }} < 80" | bc -l) )); then
            echo "::warning::Session success rate below 80%"
          fi

          if [ "${{ steps.analyze.outputs.error_count }}" -gt 5 ]; then
            echo "::error::Session has more than 5 errors"
            exit 1
          fi

      - name: Generate report
        run: |
          reveal claude://session/${{ inputs.session_name }}?summary > session-report.txt

      - name: Upload report
        uses: actions/upload-artifact@v3
        with:
          name: session-report
          path: session-report.txt
```

---

### 6. Slack Alerting

```bash
#!/bin/bash
# slack-alert.sh - Alert on low session quality

SESSION="$1"
WEBHOOK_URL="https://hooks.slack.com/services/YOUR/WEBHOOK/URL"

SUCCESS_RATE=$(reveal claude://session/$SESSION/tools --format json | jq -r '([.tools[] | .success] | add) / ([.tools[] | .count] | add) * 100')
ERROR_COUNT=$(reveal "claude://session/$SESSION" --errors --format json | jq -r '.error_count // 0')

if (( $(echo "$SUCCESS_RATE < 70" | bc -l) )) || [ "$ERROR_COUNT" -gt 10 ]; then
  MESSAGE="{
    \"text\": \"⚠️ Session Quality Alert: $SESSION\",
    \"attachments\": [{
      \"color\": \"warning\",
      \"fields\": [
        {\"title\": \"Success Rate\", \"value\": \"$SUCCESS_RATE%\", \"short\": true},
        {\"title\": \"Error Count\", \"value\": \"$ERROR_COUNT\", \"short\": true}
      ]
    }]
  }"

  curl -X POST -H 'Content-type: application/json' --data "$MESSAGE" $WEBHOOK_URL
fi
```

---

## Install Introspection Resources

These resources inspect your **Claude Code installation** — they are independent of any session. Each maps to a data directory or file under `~/.claude/`.

| Resource | What It Shows | File / Dir |
|----------|--------------|------------|
| `claude://info` | All data locations + env overrides | `~/.claude/` |
| `claude://history` | Prompt history (all sessions) | `~/.claude/history.jsonl` |
| `claude://settings` | User preferences | `~/.claude/settings.json` |
| `claude://plans` | Saved Claude Code plans | `~/.claude/plans/` |
| `claude://config` | Per-install flags + MCP registrations | `~/.claude.json` |
| `claude://memory` | Memory files across all projects | `~/.claude/projects/*/memory/` |
| `claude://agents` | Custom agent definitions | `~/.claude/agents/` |
| `claude://hooks` | Hook scripts by event type | `~/.claude/hooks/` |

> **Pointing at a different install** (SSH, WSL, multi-user): Use `REVEAL_CLAUDE_HOME=/path/to/.claude` — all paths (history, config, plans, hooks, sessions) derive from it automatically. You can also pass `--base-path /path/to/.claude` (the home dir) or `--base-path /path/to/.claude/projects` (the projects subdir) — both forms are accepted. For non-standard `.claude.json` locations, set `REVEAL_CLAUDE_JSON`. Check resolved paths with `claude://info`.

---

### `claude://info` — Path Diagnostics

Diagnostic dump of all resolved Claude Code data paths and active environment overrides. Use this first when troubleshooting missing history, wrong sessions dir, or MCP issues.

```bash
reveal claude://info
```

**Output**:
```
Claude Code data locations:

  home                       /home/user/.claude  [32 items]
  projects (sessions)        /home/user/.claude/projects  [3366 items]
  history                    /home/user/.claude/history.jsonl  [51MB]
  plans                      /home/user/.claude/plans  [39 items]
  settings                   /home/user/.claude/settings.json  [1KB]
  config (~/.claude.json)    /home/user/.claude.json  [41KB]
  agents                     /home/user/.claude/agents  [1 items]
  hooks                      /home/user/.claude/hooks  [1 items]

Environment overrides:
  REVEAL_CLAUDE_HOME         (not set)
  REVEAL_CLAUDE_JSON         (not set)
  REVEAL_CLAUDE_DIR          (not set)
  REVEAL_SESSIONS_DIR        (not set)
```

**Returns**: Paths with existence, kind (`file`/`dir`), size/count. No query parameters.

`meta.info_analysis` measures the eight named path slots, counting aliases
independently. Confirmed absence (including a nondirectory parent) is successful
inventory data. Failed metadata inspection uses `exists: null` and an error,
preserving the other paths; failed directory counting retains known existence,
`count: null` and `entries_seen`. Required inspection loss gives exit 3; a complete
inventory gives 0. Receipts and measured path/environment observations survive
presentation. MCP retains usable partial inventory, rejects fully failed path
measurement and re-inspects on follow-up requests. Legacy metadata-error markers
remain while qualified partial text still displays known inventory. Requested
MCP JSON omits the duplicate stderr error announcement.

---

### `claude://history` — Prompt History

Browse your full prompt history from `~/.claude/history.jsonl`. Streams line-by-line — safe for large files (50MB+). Consecutive entries are grouped under their project path, newest first.

```bash
# Recent 50 prompts (default)
reveal claude://history

# Show all matching entries
reveal claude://history --all

# Show N most recent
reveal claude://history --limit 20   # was: --head 20

# Filter by prompt content
reveal claude://history --match deploy

# Filter by project path
reveal claude://history --project my-webapp

# Filter by date
reveal claude://history --since 2026-03-01
reveal claude://history --since today

# Combine filters
reveal claude://history --since 2026-02-01 --project sdms --match migration
```

**Query Parameters**:

| Parameter | Description |
|-----------|-------------|
| `?search=term` | Case-insensitive substring match on prompt text |
| `?project=path` | Case-insensitive substring match on project path |
| `?since=DATE` | A date (`2026-03-01`, a period or a time) or `today`; excludes older entries; any other value exits 2 |

**CLI Flags**:

| Flag | Description |
|------|-------------|
| `--all` | Show all matching entries (default: 50) |
| `--limit N` | Show N most recent matching entries (`--head N` is its noted legacy spelling) |

**Returns**: Entries with `prompt`, `project`, `timestamp`, `session_id`. Header shows total entry count and match count.

Returned history answers carry `meta.history_analysis`: consumed nonblank JSONL
records, decoded objects, failed records, repaired decoding, interpreted/failed
payloads and read/analysis failures. These decisions precede date, project, text
and display filters. The existing `total_entries` counts decoded objects consumed,
including an object whose timestamp fails; the receipt distinguishes that from
successfully interpreted entries. A required operation failure stops the scan
and retains preceding entries instead of claiming the remaining file was checked.
Its error marker remains for legacy transports; qualified outcomes use the source
receipt to retain usable partial entries, including in text output.
Malformed/non-object records, decoding repair and required read/payload loss give
exit 3, even when filters leave no rows. A genuinely empty file and disclosed
display cuts give 0. A missing requested history file gives 2; Python raises it as
`RequestValidationError` with the CLI's message, whose JSON keeps the source receipt.
Failure after opening remains analysis loss. MCP
retains usable partial entries, rejects fully failed source and returns a public
missing-file diagnostic; follow-up requests re-read source decisions.

---

### `claude://settings` — User Settings

Read `~/.claude/settings.json` — the user preferences file edited via Claude Code settings UI or directly.

```bash
# Full settings
reveal claude://settings

# Extract a specific key (dot-path)
reveal claude://settings --key permissions.additionalDirectories
reveal claude://settings --key cleanupPeriodDays
```

**Query Parameters**:

| Parameter | Description |
|-----------|-------------|
| `?key=dotpath` | Extract a nested value using dot notation (e.g. `permissions.additionalDirectories`) |

**Returns**: Full settings JSON, or a single extracted value when `?key=` is used.

`meta.installation_analysis` records source selection, parsing, usable input and
acquisition/validation stages. A missing file or missing settings key gives exit
2 with a public diagnostic; unreadable/malformed input and loss after a successful
selection give 3. Valid empty documents and present `null`, `false` or zero values
give 0. Python raises those failures as the CLI exits. Receipts and observations
survive presentation, including the difference between `false` and zero. Settings
retain strict UTF-8 decoding; stage receipts do not promise universal payload
validation beyond the existing reader.

**Common keys**: `cleanupPeriodDays`, `includeCoAuthoredBy`, `permissions.additionalDirectories`, `statusLine`, `alwaysThinkingEnabled`, `autoCompactEnabled`.

---

### `claude://plans` — Saved Plans

List or read saved plans from `~/.claude/plans/`. Plans are Markdown files created by Claude Code's built-in plan mode, with random slug names (for example `goofy-churning-island`).

```bash
# List all plans (sorted by most recent)
reveal claude://plans

# Read a specific plan (exact or prefix match)
reveal claude://plans/my-session-name

# Search plan content
reveal claude://plans --match deployment
```

**Query Parameters**:

| Parameter | Description |
|-----------|-------------|
| `?search=term` | Case-insensitive content filter — only plans containing `term` are listed |

**Sub-resource**:

```bash
reveal 'claude://plans/<name>'      # Exact name or unambiguous prefix
```

Name matching: `.md` extension is optional. If the name is a unique prefix, it resolves automatically. If ambiguous, returns a list of matches.

**Returns (list)**: Name, modified timestamp, size, first-line title — sorted by most recent.

The ordinary plan, agent and hook catalogs and memory listings carry
`meta.workspace_analysis`. Named entries are counted before content/display
filters, with analyzed/failed entries, discovery loss, required ordering failures
and replacement-decoded entries distinguished. Missing required roots give exit
2; valid empty catalogs give 0; required input loss gives 3 while retaining known
entries. Memory project-name scope precedes file acquisition. Ordering failures
for entries proven outside the content filter are advisory. Existing list fields
and replacement values are preserved. MCP retains usable partial catalogs,
rejects fully failed input and re-reads on follow-up requests. Source proof and
entry observations survive presentation. This adoption covers catalog views;
singular plan/agent lookup and hook-event detail remain separate.

**Returns (single plan)**: Full Markdown content with name and modified timestamp.

---

### `claude://config` — Install Config

Read `~/.claude.json` — the per-install config file storing feature flags, project registrations, and MCP server assignments. Secrets are masked automatically.

```bash
# Summary view (flags + project count)
reveal claude://config

# Extract a specific value (dot-path)
reveal claude://config --key numStartups
reveal claude://config --key autoUpdates
```

**Query Parameters**:

| Parameter | Description |
|-----------|-------------|
| `?key=dotpath` | Extract a nested value using dot notation |

**Returns (summary)**:
- **Flags**: `autoUpdates`, `autoCompactEnabled`, `verbose`, `installMethod`, `numStartups`, `autoConnectIde`, `showSpinnerTree`
- **Projects**: Count + per-project MCP server names and allowed tools
- Secrets (API keys, tokens) are masked

**Returns (`?key=`)**: Scalar or object at the specified path.

Config uses the same `meta.installation_analysis` acquisition receipt as settings.
It retains its existing replacement decoding: repaired UTF-8 values survive, but
their source loss gives exit 3 and a usable partial MCP answer. Fully failed reads
or invalid JSON/root shape fail the tool. A missing file gives 2; a missing config
key retains the existing successful `value: null` behavior. Ordinary `null`,
`false` and zero values remain present observations. Follow-up requests re-read
source decisions. MCP rejects corrupted presentation.

**Common keys**: `numStartups`, `autoUpdates`, `verbose`, `installMethod`, `autoCompactEnabled`.

---

### `claude://memory` — Memory Files

Walk `~/.claude/projects/*/memory/` and list all memory files across projects. Memory files use YAML frontmatter (`type`, `description`, `name`) parsed and surfaced in the listing.

```bash
# All memory files across all projects
reveal claude://memory

# Filter to one project (substring match on project dir name)
reveal claude://memory/-home-user-src-myproject

# Search memory file content
reveal claude://memory --match deployment

# Combine: filter project + search content
reveal claude://memory/-home-user-src-myproject --match feedback
```

**Sub-resource**:

```bash
reveal 'claude://memory/<project-fragment>'    # Substring match on project directory name
```

**Query Parameters**:

| Parameter | Description |
|-----------|-------------|
| `?search=term` | Case-insensitive content filter across all memory files |

**Returns**: Files grouped by project, sorted by most recently modified. Each entry shows: `name`, `type` (from frontmatter), `description` (from frontmatter), `modified`, `size_bytes`, `path`.

**Memory types**: `user`, `feedback`, `project`, `reference` — shown in brackets in the listing.

---

### `claude://agents` — Agent Definitions

List or read custom agent definitions from `~/.claude/agents/`. Agents are Markdown files with YAML frontmatter declaring `description`, `tools`, and `model`.

```bash
# List all agents
reveal claude://agents

# Read a specific agent
reveal claude://agents/my-agent-name

# Search agent content
reveal claude://agents --match codereview
```

**Query Parameters**:

| Parameter | Description |
|-----------|-------------|
| `?search=term` | Case-insensitive content filter — only agents containing `term` are listed |

**Sub-resource**:

```bash
reveal 'claude://agents/<name>'    # Exact name or unambiguous prefix; .md extension optional
```

**Returns (list)**: Name, modified, size, model, description — sorted by most recently modified.

**Returns (single agent)**: Full Markdown content + parsed frontmatter (`description`, `tools`, `model`).

**Agent frontmatter**:
```yaml
---
description: "What this agent does"
model: sonnet
tools:
  - Bash
  - Read
  - Grep
---
```

---

### `claude://hooks` — Hook Scripts

List or read the files and directories under `~/.claude/hooks/`. Each entry's name is shown in the EVENT column even when it is not an event name (a README or a helper script is listed the same way). Which hooks Claude Code actually runs is set by the `hooks` block in `settings.json`: see `reveal claude://settings --key hooks`. Executability is shown for each entry.

```bash
# List all hook events
reveal claude://hooks

# Read or list scripts for a specific event
reveal claude://hooks/PostToolUse
reveal claude://hooks/PreToolUse
```

**Sub-resource**:

```bash
reveal 'claude://hooks/<EventName>'
```

Hook storage can be either:
- **File-style**: A single script directly at `~/.claude/hooks/<EventName>` (e.g. `PostToolUse`)
- **Directory-style**: A directory at `~/.claude/hooks/<EventName>/` containing multiple scripts

**Returns (list)**: Event name, kind (`file` or `directory`), modified, size/script count, executability.

**Returns (file event)**: Full script content, path, size, executable flag, modified timestamp.

**Returns (directory event)**: List of scripts within the event directory, each with path, size, executable flag, modified.

**Common event names** (when a file or directory is named after one): `PreToolUse`, `PostToolUse`, `Stop`, `SubagentStop`, `Notification`.

---

## Related Documentation

### Reveal Adapter Guides
Related adapters are shown live via `reveal help://claude` (see its `## Next`
section) — sourced from reveal's adapter-relationship registry, so this
list can't go stale the way a hand-maintained one did.

### Reveal Core Documentation

- **[REVEAL_ADAPTER_GUIDE.md](REVEAL_ADAPTER_GUIDE.md)** - Reveal adapter reference
- **[ADAPTER_AUTHORING_GUIDE.md](../development/ADAPTER_AUTHORING_GUIDE.md)** - How to create adapters
- **[ADAPTER_CONSISTENCY.md](../development/ADAPTER_CONSISTENCY.md)** - Adapter patterns and consistency

---

## FAQ

### General Questions

**Q: What's the difference between claude:// and json://?**

A: **claude://** provides high-level conversation analysis (tool usage, errors, workflow). A session transcript is JSON Lines (one record per line), which `json://` rejects (`conversation.jsonl is a JSON Lines file ... Use 'reveal <path>.jsonl'`). For the raw records use `reveal <file>.jsonl` (for example with `--head N`).

---

**Q: Can I analyze a currently running session?**

A: Yes. claude:// reads whatever has been appended to the transcript so far, so the results reflect the session up to the last record written.

---

**Q: Where are conversation files stored?**

A: `~/.claude/projects/<project-dir>/<uuid>.jsonl` on a stock Claude Code install (with a same-named directory holding `tool-results/`). A `conversation.jsonl` exists only in TIA-style session directories, where it is a link to that file.

---

**Q: How accurate are token estimates?**

A: Approximate (±10%). Formula: `tokens ≈ characters / 4`. Use for relative comparison, not absolute values.

---

**Q: Can I analyze multiple sessions at once?**

A: Some views span sessions: `claude://` (the session list), `reveal claude://sessions/ --match '<term>'` (cross-session search) and `claude://history`. For per-session analysis across many sessions use shell loops. See [Integration Examples](#integration-examples).

---

### Tool Usage Questions

**Q: What does "success rate" mean?**

A: Percentage of tool calls that returned results without errors. Formula: `(Successful Calls / Total Calls) × 100`

---

**Q: What's a good tool success rate?**

A:
- **90-100%**: Excellent
- **75-89%**: Good
- **50-74%**: Fair (investigate patterns)
- **<50%**: Poor (review usage)

---

**Q: Why is my Bash success rate low?**

A: Common causes:
- Command syntax errors
- Environment issues (missing tools)
- Permission problems
- Incorrect paths

Review: `reveal claude://session/my-session --errors --tools Bash`

---

**Q: Can I see specific tool parameters?**

A: `/workflow` shows only a `detail` per step (the Bash description or the file path). The parameters are in `?tools=<Name>` (each `calls[].input`, for example `command` and `description`) or in `/message/<n>`.

---

### File Operation Questions

**Q: What's a "hotspot" file?**

A: A file the session touched many times. reveal does not flag hotspots; count repeats in `/files` JSON (`operations[].file_path`). Many repeats can indicate:
- Complex file structure
- Repeated exploration
- Missing information

**Action**: Consider summarizing or improving documentation.

---

**Q: How do I find files that were edited?**

A: `reveal claude://session/my-session/files --format json | jq '.files[] | select(.operations | contains(["Edit"]))'`

---

**Q: Can I see file diffs?**

A: Partly. `reveal claude://session/my-session/files --patches true --format json` returns each Edit's hunks in `operations[].patch`. For the resulting diff of a file, use git.

---

### Error Analysis Questions

**Q: How do I find why a session failed?**

A:
```bash
# Step 1: Check errors
reveal claude://session/failed-session --errors

# Step 2: View workflow to find failure point
reveal claude://session/failed-session/workflow

# Step 3: Review error context (the failing call's input and the thinking before it)
reveal claude://session/failed-session/errors
```

---

**Q: What's "error context"?**

A: Surrounding messages before/after error (helps understand what led to error).

---

**Q: Can I filter errors by tool?**

A: Yes: `reveal claude://session/my-session --errors --tools Bash`

---

### Token Optimization Questions

**Q: How do I reduce token usage?**

A: Analyze thinking blocks and file access:
```bash
reveal claude://session/my-session/thinking
reveal claude://session/my-session/files
```

Look for:
- Large thinking blocks (>500 tokens)
- Repeated file reads (same file multiple times)
- Many accesses to the same file (count them from `/files` JSON)

---

**Q: What's excessive thinking token usage?**

A: >30% of total session tokens. Indicates over-analysis or unclear prompts.

---

**Q: How do I find repeated file reads?**

A: `reveal claude://session/my-session/files` - Look for `access_count > 3`

---

### Query Parameter Questions

**Q: Can I combine query parameters?**

A: Yes:
```bash
reveal claude://session/my-session --errors --tools Bash
reveal claude://session/my-session/messages --match reveal
```

---

**Q: What's the difference between ?summary and /workflow?**

A:
- **?summary**: The overview plus per-tool success rates, message sizes and thinking-block count
- **/workflow**: Chronological tool operation sequence only

---

**Q: Can I search across all sessions?**

A: Yes — use `reveal claude://sessions/ --match term`:
```bash
reveal claude://sessions/ --match error
reveal claude://sessions/ --since 2026-03-01 --match auth
reveal claude://sessions/ --match validate_token --all
```
See the [Cross-session search](#cross-session-search) section for full syntax and filters.

---

### Integration Questions

**Q: How do I integrate with monitoring tools?**

A: Use JSON output and parse with jq. See [Monitoring Dashboard](#4-monitoring-dashboard) example.

---

**Q: Can I export metrics to Prometheus?**

A: Yes, parse JSON output:
```bash
reveal claude://session/my-session/tools --format json | \
  jq -r '.tools | to_entries[] | "session_tool_success_rate{session=\"my-session\",tool=\"\(.key)\"} \(.value.success_rate | rtrimstr("%"))"'
```

---

**Q: How do I automate session analysis in CI/CD?**

A: See [GitHub Actions Integration](#5-github-actions-integration) example.

---

