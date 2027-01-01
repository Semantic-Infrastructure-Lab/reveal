---
title: Reveal Stability Policy
type: documentation
category: policy
date: 2026-12-22
---

# Stability Policy

What you can build on from 1.0, what may still change, and how a change is announced.

1.0 freezes the **interface**: names, exit codes and JSON keys. It does not freeze **accuracy**: reveal keeps getting
better at reading code, so the findings, counts and edges in an answer can change in a minor release.

---

## Frozen from 1.0

Removing or renaming any of these, or changing the type or meaning of one, waits for 2.0. A minor release may add to
them. [Outside the freeze](#outside-the-freeze) lists the exceptions.

- **Commands:** every command `reveal --help` lists (`overview`, `check`, `calls`, `imports`, `ast`, ...), `reveal PATH`
  and `reveal PATH ELEMENT`, their documented options, and the element views (`--view boundary|effects|flow|exits`).
- **Resource URIs:** `git://`, `json://`, `sqlite://`, `xlsx://`, `env://`, `diff://`, `claude://`, `codex://` and
  `help://`, with the same options as their commands.
- **Exit codes:** 0 completed, 1 completed with findings when a findings gate is on, 2 invalid request, 3 analysis or
  output failed or was incomplete. `reveal check` gates on high severity unless `--fail-on` says otherwise.
- **JSON:** the envelope (`contract_version`, `type`, `source`, `source_type`, `meta`), each answer's `type`, and its
  payload keys. New keys and new `source_type` values can appear, so ignore the ones you do not know. In `meta`,
  `warnings` and `errors` (on every answer), `known_limits`, `parse_mode`, `confidence`, `capability_tier`,
  `parse_recovered` (a file read through syntax errors) and `budget` (what `--max-items` cut), and in an element view
  `view`, `mode`, `line_start` and `line_end` (each where it applies) keep their names and meaning. See
  [OUTPUT_CONTRACT.md](reveal/docs/development/OUTPUT_CONTRACT.md) (`reveal help://output`).
- **Python API:** `analyze`, `element`, `query` and `check` from `reveal`, and their documented keywords.
- **MCP:** the tool names and their parameters.
- **Rule codes:** a code keeps its meaning and is not reused for another rule.
- **Configuration:** documented `.reveal.yaml` keys and `REVEAL_*` environment variables.

## Free to change in a minor release

- **What an analysis finds.** Better extraction moves counts, edges, complexity scores, findings and rankings. A new
  rule can be on by default, and a rule can stop flagging a false positive. The CHANGELOG's "Behavior changes" names
  the ones that move results noticeably.
- **A rule's severity.** `reveal check` exits 1 on high findings, so a rule raised to high can fail a build that passed.
  The CHANGELOG's "Behavior changes" lists every severity change.
- **Text output.** It is for reading: wording, layout and default row caps can improve. Parse `--format json`, or
  `--format grep` where a command offers it, instead.
- **Speed, caching and the cache's files on disk.**
- **Supported versions of dependencies and Python.** A release that drops one says so.

How far to trust an analysis is a separate question from whether its name is stable. `reveal help://languages/LANG`
reports the tested tier of a language, the badge in `reveal help://` the maturity of an adapter, and
[VALIDATION.md](VALIDATION.md) the measured recall and precision.

## Outside the freeze

- **Hosting-operations schemes:** `ssl://`, `domain://`, `mysql://`, `cpanel://`, `autossl://`, `letsencrypt://` and the
  live `nginx://` probes. They ship in 1.0 and move to a separate `reveal-ops` package in a later minor release, which
  is published first; an old scheme then exits 2 and says how to install it. Reading nginx config files, and the N
  rules, stay in core and are frozen like the rest.
- **The hosting side of `reveal health`, and options only those schemes read:** its `ssl://`, `domain://` and `mysql://`
  targets, and options such as `--expiring-within`, `--dns-verified` and `--check-orphans`, move with the schemes.
  `reveal health` on a SQLite database or an nginx config file stays, frozen like the rest.
- **What `claude://` and `codex://` read out of a transcript:** Claude Code and Codex own those files and change their
  format without notice. The commands, their options and views, the exit codes, the JSON envelope and each answer's
  `type` are frozen; a payload key that mirrors the transcript can change in a minor release when the client's format
  does, and the CHANGELOG says so.
- **Internal checks:** the V rules and `reveal://`, which inspect reveal's own source
  (`reveal help://rules --where internal=true` lists the rules).
- **Help internals and engine descriptions:** in `help://` answers, how an option is wired (`dest`, `nargs`,
  `uri_codec`), Python class names (`class`), ticket ids (`fixed_tickets`, `open_tickets`) and size estimates
  (`token_estimate`); in any answer, what an engine says of its own method (`edge_rule`, `walk_rule`, `test_scope`) and
  the `meta` keys the JSON promise above does not name.
- **Python internals:** everything not named above, including the base classes an adapter, analyzer or rule plugin
  extends and their hooks (`ResourceAdapter.text_layout`, `FileAnalyzer.located_structure` and
  `FileAnalyzer.typed_structure` are three), and modules such as `reveal.cli.retirements`. Pin a minor version if you ship
  a plugin.
- **Anything the help or a guide calls experimental.**

---

## How something is retired after 1.0

1. The old spelling keeps working, prints one note naming its replacement, and the CHANGELOG lists it.
2. It is removed in 2.0, where it exits 2 and still names the replacement.

A security fix can shorten this. It says so in the CHANGELOG.

Spellings retired before 1.0 already exit 2; [MIGRATING_TO_1.0.md](MIGRATING_TO_1.0.md) lists every one with its
replacement.

## Version numbers

- **Patch** (1.0.0 → 1.0.1): fixes only.
- **Minor** (1.0 → 1.1): additions, better analysis, and retirement notes.
- **Major** (1.x → 2.0): removals and renames of frozen names.
- **Release candidates** (`1.0.0rc1`): what the final release will freeze, published for trial. Something found wrong in
  a candidate can still change before the final version. `pip install reveal-cli` skips candidates.

## Using reveal in CI

Pin a version (`reveal-cli==X.Y.Z`) if a new finding, or a rule raised to high, must not fail your build, and upgrade on
purpose. What each exit code means, `--select` codes and JSON keys will not move under you inside a major version; the
findings and their severity can.

## Questions

[CONTRIBUTING.md](CONTRIBUTING.md) · [Issues](https://github.com/Semantic-Infrastructure-Lab/reveal/issues) (label a
broken promise `breaking-change`)
