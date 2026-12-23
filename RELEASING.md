---
title: Reveal Release Process
type: documentation
category: maintainer
date: 2026-03-28
---

# Reveal Release Process

**Automated release script that handles everything!**

---

## Quick Start

```bash
./scripts/release.sh X.Y.Z
./scripts/release.sh X.Y.ZrcN    # a pre-release; see "Pre-releases" below
```

The script handles:
- Pre-flight checks (clean repo, on master, etc.)
- GitHub Actions Tests status check for HEAD (BACK-578 — aborts if any completed run for HEAD failed, or none passed; every run on the sha counts, since the `ci/**` run and the master fast-forward's both test it, BACK-2683)
- Version bump in `pyproject.toml`
- CHANGELOG validation
- Reveal self-check (V007/V011/V012/V013)
- Test suite
- Git commit and tag
- Push to GitHub
- Create GitHub release
- Auto-publish to PyPI (via GitHub Actions + Trusted Publishing)
- Poll PyPI to confirm publish landed

**Flags:**
- `--resume` — tag exists but no GitHub release (interrupted release); moves tag to HEAD and creates the release
- `--dry-run` — validate everything (pre-flight, changelog, self-check, tests) without any git/push/release ops

---

## Prerequisites

### One-Time Setup

1. **GitHub CLI:**
   ```bash
   # macOS
   brew install gh

   # Linux: https://github.com/cli/cli/blob/trunk/docs/install_linux.md

   # Authenticate
   gh auth login
   ```

2. **PyPI Trusted Publishing (Already Configured):**

   Reveal uses PyPI Trusted Publishing - more secure than API tokens!

   - Configured at: https://pypi.org/manage/project/reveal-cli/settings/publishing/
   - Publisher: `scottsen/reveal` with workflow `publish-to-pypi.yml`
   - No tokens to manage or rotate

3. **Python Build Tools:**
   ```bash
   pip install --upgrade build twine
   ```

---

## Release Workflow

### Step 0: Pre-release Validation

Run reveal's self-check to catch documentation drift:

```bash
reveal reveal:// --check
```

This validates:
- **V007**: `AGENT_HELP.md` version matches `pyproject.toml`
- **V011**: `ROADMAP.md` mentions current version in "What We've Shipped"
- **V012**: Language count claims match registered analyzers
- **V013**: Adapter count claims match registered adapters

Fix any errors before proceeding.

Replay what the previous release taught (Linux; about 15 minutes):

```bash
python scripts/release_replay.py v<previous> HEAD --out ~/.cache/reveal-replay/<previous>-head
```

It runs every `reveal ...` line of the previous tag's shipped docs and help on that tag and on HEAD, in the
tag's own doc fixture, and exits 1 when a command that worked on the tag now fails, changes its 0/1 exit or
prints nothing (2 when its built-in control does not register). Every such row is a regression or an intended
change the CHANGELOG's Behavior changes section must name; read the `lost` output of the remaining rows the
same way (BACK-2856).

Then ask what no doc teaches (a few minutes):

```bash
python scripts/release_sweep.py HEAD
```

It installs HEAD in a throwaway venv and sends it hostile files of every type, bad values for every declared
option, and failing requests through MCP and the CLI. It exits 1 on a crash, a hang, unparseable JSON or an MCP
error that hides the CLI's reason, and 2 when its built-in control does not register. Read the `read` rows of its
report by hand: a bad value that was accepted is right for a free-text option and a silent drop for any other
(BACK-2934).

Then check that Claude Code and Codex still write the transcripts reveal reads (seconds; it needs a machine that uses them):

```bash
python scripts/check_agent_transcripts.py --newest 500
```

It exits 1 on a record type the adapters do not know. Also compare its rates (agents without an outcome, thinking
tokens not recorded) with the last run: a field that moved inside a known record shows only there (BACK-3120).

`./scripts/pre-release-check.sh` runs the full gate set (its last step, CI parity, runs
`scripts/ci-local.sh --matrix`: a CI-equivalent venv per Python 3.11/3.12/3.14, the 3.12 @ language-pack floor (`--lp 1.25.0`), plus the CI-only
steps -- see CONTRIBUTING.md "Testing". It skips that run when a GitHub Tests run is already
green for HEAD and none failed, which covers every `--matrix` leg plus macOS and Windows (BACK-1646);
`SKIP_CI_PARITY=1` skips it regardless), including two
regression-only ratchets that need the maintainer environment:
- **mypy** (`scripts/check_mypy_baseline.py`) fails if any (file, error-code) count rose
  vs `.github/mypy_baseline.json`; after fixing errors, run it with `--update` to lock
  the improvement in.
- **Corpus agreement** (`scripts/corpus_sweep.py agree --min-jaccard 0.98`) fails if the
  analyzer and `ast://` call-extraction paths drift apart on the real corpus (skips when
  `~/.cache/reveal-corpus` is absent). Use `corpus_sweep.py complexity --base-ref <last-tag>`
  to review complexity changes since the last release.

#### Dependency vulnerability audit

The weekly/manual `dependency-audit.yml` workflow audits the installed `[all]` dependency graph
on Linux with Python 3.11 and 3.14; it is not a push/PR gate or an all-platform safety claim.
Its artifacts retain resolved versions, interpreter/tooling identities, JSON findings and text
diagnostics, including incomplete setup or collection. Findings fail the job. Dependabot covers GitHub Actions only.
Keep the manual pre-release audit: install the selected checkout as a user would, with the auditor
in a separate throwaway environment so its dependencies cannot be attributed to Reveal:

```bash
python3 -m venv "$SCRATCH/audit-tools"
python3 -m venv --without-pip "$SCRATCH/audit-target"
"$SCRATCH/audit-tools/bin/python" -m pip install --upgrade pip 'pip-audit==2.10.1'
"$SCRATCH/audit-tools/bin/python" -m pip --python "$SCRATCH/audit-target/bin/python" install ".[all]"
SITE_PACKAGES=$("$SCRATCH/audit-target/bin/python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
"$SCRATCH/audit-tools/bin/python" -m pip_audit --path "$SITE_PACKAGES" --skip-editable --strict
"$SCRATCH/audit-tools/bin/python" -m pip --python "$SCRATCH/audit-target/bin/python" list --outdated
```

- Triage every target dependency, including transitives; none are excluded by package name.
  The target has no bootstrap pip/setuptools; build isolation keeps build tools outside it.
- For one of ours, raise the floor in `pyproject.toml` to the fixed version. If the fix needs a newer
  Python than `requires-python`, use an environment marker (e.g. `;python_version>='3.12'`) and note that older
  Pythons have no fixed release.
- Do not "update everything" from `--outdated`: `tree-sitter` and `tree-sitter-language-pack` are capped at the newest
  release reveal has been validated on
  (BACK-1161); lift a ceiling only for the reason written beside it.
- Run it once with `[all,powerpivot]` when `powerpivot` dependencies changed.

### Step 1: Update All 4 Required Files

Before running the release script, **4 files must be updated** — CI checks validate all of them and will fail if any are missed:

| File | What to update |
|------|---------------|
| `CHANGELOG.md` | Add `[X.Y.Z] - YYYY-MM-DD` section, written for users (see "Writing CHANGELOG entries") |
| `reveal/docs/AGENT_HELP.md` | Version line near the top → new version |
| `ROADMAP.md` | Add entry to "What We've Shipped" |
| `pyproject.toml` | **Pre-bump to new version** (same as AGENT_HELP) |

> **Why pre-bump `pyproject.toml`?** The release script runs `test_agent_help_is_current_version`
> which checks that `AGENT_HELP.md` matches `pyproject.toml`. The script bumps `pyproject.toml`
> *before* tests now (so both files agree), but pre-bumping is still the cleanest approach for
> a single prep commit. Commit all 4 files together:
> ```bash
> git add CHANGELOG.md reveal/docs/AGENT_HELP.md ROADMAP.md pyproject.toml
> git commit -m "chore: prep vX.Y.Z — CHANGELOG, version strings, ROADMAP shipped"
> ```
> Then run `./scripts/release.sh X.Y.Z` — it detects the pre-bump and skips the version commit.

#### Update CHANGELOG.md

Add a new version section directly under `## [Unreleased]`, moving the unreleased entries
beneath it:

```markdown
## [X.Y.Z] - YYYY-MM-DD

One short paragraph: how big the release is and what to read first.

### Behavior changes      <- only when a script could break; see below
### Added
### Changed
### Fixed
```

**Never rename the previous release's heading.** Three preps did that (0.94.0, 0.103.0,
0.124.0), and each time that release's entries silently became part of the next one.
`tests/test_changelog_release_headings.py` fails if a release tag has no heading. A session
list after the date is optional; `git log` has it.

#### Writing CHANGELOG entries

The version's section is the GitHub release notes and the first thing an upgrader reads. It
is for people who run reveal, not for the people who built it. The 0.132.0 draft had 201
entries and 76 KB, 42 of 107 fixes in internal vocabulary; it was rewritten to 19 KB before release.

- **Say what changed for the user, in command terms:** the command, flag or URI, what it did
  before, what it does now. "Pack retains candidate stat failures before the carrier cut" says
  nothing a user can act on; "`pack` reports files it could not stat" does.
- **One or two sentences per entry**, at most 700 characters. A figure belongs only when it
  changes a decision (`registry.py` 69 to 86 importers; a warm query 7.5 s to 2.1 s).
- **Group a series into one entry.** Forty commits that each made one command disclose lost
  directories are one bullet: "Commands that scan a directory now report one they could not
  read." Cite two or three task ids there.
- **List every id the check wants, without an entry each.** Task ids covered by a grouped entry,
  and internal work (CI, ratchets, test harnesses, maintainer scripts), go in
  `scripts/changelog_coverage_skip.txt` with a one-line reason.
- **Put anything that can break a script under `### Behavior changes`, at the top:** exit
  codes, counting rules, retired spellings, Python import paths. Give the old value and the
  migration ("`reveal review RANGE` becomes `reveal check --changed RANGE`").
- **Leave out** module and function names (unless the Python API changed), cache and seam
  vocabulary, and how the work was split into tasks or sessions.

`scripts/check_changelog_coverage.py` (run by `pre-release-check.sh`, and as a warning by
`ci-local.sh`) checks both halves. It fails if a `feat`/`fix`/`perf` commit since the last tag
names a BACK id that the section and the skip file do not mention. It also fails on an entry
over 700 characters or a section over 40 KB, and warns on internal vocabulary. Clear the skip
file in the first commit after the release: it names work since the last tag, and the check
still needs it until the new tag exists.

### Step 2: Run Release Script

```bash
./scripts/release.sh X.Y.Z
```

The script will:
1. Verify you're on `master` branch
2. Check for uncommitted changes
3. Verify version tag doesn't already exist
4. Pull latest from origin
5. Check CHANGELOG has entry for new version
6. Update version in `pyproject.toml` (or skip if pre-bumped)
7. Run reveal self-check
8. Run full test suite -- only when the script bumped the version itself; a pre-bumped HEAD is
   the commit GitHub's green Tests run (required before step 1) already tested on every leg
9. Build and verify package
10. Create git commit and tag
11. Push to GitHub
12. Create GitHub release (triggers PyPI Actions workflow)
13. Poll PyPI until publish confirmed (~1-2 min)

### Step 3: Verify

The script polls PyPI automatically. If it times out, check manually:

```bash
# Watch GitHub Actions
gh run list --limit 5

# Check PyPI
pip index versions --pre reveal-cli

# Test installation
pip install --upgrade reveal-cli
reveal --version
```

---

## Troubleshooting

### Script Fails Before Push

**Solution:** Fix the issue, run the script again. Nothing was pushed yet.

### Tag pushed, no GitHub release, new commits since

The most common interrupted-release scenario: the release script tagged and pushed, but
`gh release create` failed (or the script was killed). You then continued working and
added more commits.

**Use `--resume`:**
```bash
./scripts/release.sh X.Y.Z --resume
```

`--resume` will:
1. Detect the existing tag and missing GitHub release
2. Run the full test suite (covers the new commits)
3. Delete the old tag (local + remote) and retag at HEAD
4. Create the GitHub release → triggers PyPI publish

### GitHub Release Failed After Push (no new commits)

If no new commits landed since the tag, just create the release manually:
```bash
gh release create vX.Y.Z --title "vX.Y.Z" --notes "See CHANGELOG.md"
```

### GitHub Actions Workflow Failed

```bash
# View logs
gh run list --limit 5
gh run view <run-id> --log-failed
```

**Common issues:**
- Trusted publishing not configured
- Workflow permission issues (`id-token: write`)
- Network issues (re-run via GitHub UI)

### Workflow File Issues (Tag Points to Wrong Commit)

GitHub Actions runs from the **TAGGED commit**, not from HEAD! If the tag points to a
commit before the workflow file was fixed, the old broken workflow runs.

```bash
# Diagnose: check which workflow file the tag sees
git show vX.Y.Z:.github/workflows/publish-to-pypi.yml | head -20

# Fix: use --resume to move the tag to HEAD
./scripts/release.sh X.Y.Z --resume
```

### "File Already Exists" Error

Version already on PyPI. Bump version and release again:
```bash
./scripts/release.sh X.Y.(Z+1)
```

### Need to Undo a Release

```bash
# Delete GitHub release
gh release delete vX.Y.Z

# Delete tag (local + remote)
git tag -d vX.Y.Z
git push origin :refs/tags/vX.Y.Z

# Revert commit
git revert HEAD
git push origin master
```

**Note:** PyPI releases can't be deleted, only "yanked" (hidden from pip install):
```bash
# Yank from PyPI (marks as broken, pip won't install unless pinned)
# Do this via https://pypi.org/manage/project/reveal-cli/releases/
```

---

## Manual Release

If you prefer manual control:

```bash
# 1. Update version
vim pyproject.toml CHANGELOG.md

# 2. Commit
git add pyproject.toml CHANGELOG.md
git commit -m "chore: Bump version to X.Y.Z"

# 3. Tag and push
git tag vX.Y.Z
git push origin master
git push origin vX.Y.Z

# 4. Create release (triggers PyPI publish)
gh release create vX.Y.Z --title "vX.Y.Z" --notes "See CHANGELOG.md"
```

---

## Testing on TestPyPI

Before releasing to production:

```bash
# Build
python -m build

# Upload to TestPyPI (need token from https://test.pypi.org/manage/account/token/)
twine upload --repository testpypi dist/*

# Test installation
pip install --index-url https://test.pypi.org/simple/ reveal-cli
reveal --version
```

---

## Version Numbering

Follow [Semantic Versioning](https://semver.org/):

- **MAJOR.MINOR.PATCH** (e.g., `0.18.0`)
- **MAJOR** - Breaking changes
- **MINOR** - New features
- **PATCH** - Bug fixes

What each number promises from 1.0 on is [STABILITY.md](STABILITY.md).

### Pre-releases

A release candidate uses the PEP 440 spelling `X.Y.ZrcN` (`1.0.0rc1`; `aN` and `bN` work the
same way), never `X.Y.Z-rc1`. `release.sh`, V007, V011 and `check_changelog_coverage.py` all
read the one grammar, `RELEASE_VERSION` in `reveal/rules/validation/utils.py` (BACK-3012).
What differs from a final release:

- The prep commit is the same four files with `1.0.0rc1` in each: a `## [1.0.0rc1] - YYYY-MM-DD`
  CHANGELOG heading, `**Version:** 1.0.0rc1` in AGENT_HELP.md, `### v1.0.0rc1` under ROADMAP's
  "What We've Shipped", and pyproject.toml.
- `release.sh` creates a GitHub *pre-release* (`gh release create --prerelease`), so GitHub does not
  mark it Latest. The publish and Windows-binary workflows still run (they trigger on `published`).
- PyPI holds it, but `pip install reveal-cli` and `--upgrade` skip it; the release notes and the
  script print `pip install reveal-cli==1.0.0rc1`. Polls and checks use `pip index versions --pre`.
- The final `1.0.0` gets its own `## [1.0.0]` heading above `## [1.0.0rc1]` (every tag needs a
  heading, `tests/test_changelog_release_headings.py`): the rc tag counts as the last release, so
  the coverage check asks only for what changed after it. Open `[1.0.0]` with a line pointing at
  `[1.0.0rc1]`, since an upgrader from 0.x needs both sections.

### When to Bump the Version

> ⚠️ **Only bump the version as part of a PyPI release.** Never bump it mid-session as part of bug fixes or feature work.

The version in `pyproject.toml` represents the **published PyPI version**, not the dev-branch state. The right model:

- **During development:** Keep `pyproject.toml` at the current published version. Ship as many commits as needed without changing the version number.
- **At release time:** Do the 4-file prep commit (CHANGELOG + AGENT_HELP + ROADMAP + pyproject.toml), then run `./scripts/release.sh X.Y.Z`.

Bumping mid-session causes the doc validation test (`test_agent_help_is_current_version`) to enforce a version that hasn't shipped yet, and makes it ambiguous whether a given commit is "released" or not.

---

## Release Checklist

**Before release — 4-file prep commit:**
- [ ] `CHANGELOG.md` — `[X.Y.Z] - YYYY-MM-DD` section, user-facing, `check_changelog_coverage.py` clean
- [ ] `reveal/docs/AGENT_HELP.md` — version line bumped to new version
- [ ] `ROADMAP.md` — new version added to "What We've Shipped" section
- [ ] `pyproject.toml` — **pre-bumped to new version** (all 4 committed together)

**Pre-flight:**
- [ ] **Self-check passes**: `reveal reveal:// --check` (no errors)
- [ ] **Dependency audit run**: `pip-audit` on `.[all]` in a throwaway venv; no unaddressed finding in a package reveal declares (see "Dependency vulnerability audit")
- [ ] **I002 budget holds**: `REVEAL_I002_CYCLE_LIMIT=0 reveal check reveal/ --select I002 --format json` → `summary.total_issues` ≤ 23 (ceiling; raise deliberately if needed) with `summary.scan_budgets[0].skipped` false. Without the variable the scan (over 2,000 files) skips cycle detection and answers 0 with `analyzed_files: 0` and exit 3, which is no measurement
- [ ] **Version check**: `git tag | grep vX.Y.Z` returns nothing (or use `--resume` if it exists)
- [ ] All features merged to master
- [ ] Tests passing: `pytest`
- [ ] **GitHub Actions Tests workflow is green for HEAD** (BACK-578 — script checks this automatically via `gh run list` and aborts if any run for HEAD failed or none passed; a red CI run must not ship)
- [ ] Clean git status
- [ ] On master branch, pulled latest

**After creating tag (before release):**
- [ ] Verify tag points to correct commit: `git show vX.Y.Z:.github/workflows/publish-to-pypi.yml | head -5`

**After release:**
- [ ] Script confirms PyPI publish (or check manually with `pip index versions --pre reveal-cli`)
- [ ] `pip install --upgrade reveal-cli` works
- [ ] `reveal --version` shows correct version

**Windows signed binary** (see maintainers' internal Windows trust playbook, not published in this repo):
- [ ] `windows-binary.yml` ran on release publish — `reveal-vX.Y.Z-windows-x64.zip` attached to GitHub Release (automatic once enrolled in Azure Artifact Signing)
- [ ] Download the zip, run `reveal.exe --version`, confirm it launches without SmartScreen warning

---

## Quick Reference

```bash
# Standard release
./scripts/release.sh X.Y.Z

# Resume interrupted release (tag exists, no GitHub release)
./scripts/release.sh X.Y.Z --resume

# Validate without releasing
./scripts/release.sh X.Y.Z --dry-run

# Check versions on PyPI
pip index versions --pre reveal-cli

# View releases
gh release list

# Monitor Actions
gh run list --limit 5
```

---

## Resources

- **PyPI:** https://pypi.org/project/reveal-cli/
- **GitHub Actions:** https://github.com/Semantic-Infrastructure-Lab/reveal/actions
- **Script:** `scripts/release.sh`

---

**Last updated:** 2026-04-26
