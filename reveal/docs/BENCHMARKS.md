---
title: "Right-Sized Context"
type: reference
help_topic: benchmarks
help_description: "How reveal right-sizes what an agent reads, and how to measure it on your own code"
help_category: getting_started
beth_topics:
  - reveal
  - benchmarks
  - right-sized-context
  - progressive-disclosure
---

# Right-Sized Context

Reveal tries to give an agent the right amount of context for the question: the shape of
a directory or file first, then exactly the unit the question needs, whole. It does not
promise a fixed saving, and these docs quote no token ratio.

## What right-sized means

| Question | Too little | Too much | Right-sized |
|----------|-----------|----------|-------------|
| What is in this directory? | a bare file list | every file's contents | `reveal src/`: the tree, with sizes |
| What does this file do? | the first screen | `cat` of every line | `reveal src/app.py`: functions, classes and imports with line ranges |
| How does this function work? | its signature | the whole file | `reveal src/app.py load_config`: the whole function, with its doc comment |
| What does this doc section say? | its heading | the whole document | `reveal guide.md "Install"`: the whole section, with its heading path |
| Who calls this? | a grep hit list with comments and imports | reading each file | `reveal calls src/ --callers load_config`: callers only, each with file and line |

Two rules keep the answer whole:
- **Raw code comes back only for an element or a line range you name.** A directory or
  file answers with its tree or outline.
- **An element read returns the whole unit**: the full function or section, never a cut
  at a line count.

## Why no ratio is quoted

The saving depends on the code and the question: how large the file is relative to the
part you need, and whether the question has a direct structural answer (callers) or
needs reading and synthesis. One file can show a large ratio and the next a small one,
so a single headline number misleads. Earlier versions of these docs quoted ranges
measured on one old build of reveal's own code; they have been withdrawn.

## Measure it on your own code

Tokens are roughly bytes ÷ 4 (actual tokenization varies by model).

```bash
# A file: whole read vs structure, then the one function you need
wc -c src/app.py
reveal src/app.py | wc -c
reveal src/app.py load_config | wc -c

# Callers: text search vs the call graph
grep -rn 'load_config' src/ | wc -c
reveal calls src/ --callers load_config | wc -c
```

Compare like with like: the same question answered both ways. A directory listing
against `cat` of a whole file measures two different questions, not a saving on one.

## See Also

- [QUICK_START.md](QUICK_START.md): the progressive-disclosure model in five minutes.
- [WHY_REVEAL.md](WHY_REVEAL.md): why structure comes before content.
- [guides/RECIPES.md](guides/RECIPES.md): task-driven examples of the pattern.
