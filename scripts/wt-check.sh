#!/usr/bin/env bash
# Worktree-safe stand-in for scripts/ci-local.sh (which reinstalls the SHARED
# ~/.cache/reveal-ci venv editable from cwd -- never run it from a worktree).
# Same env hygiene as ci-local.sh; the worktree is put first on PYTHONPATH so
# its reveal/ shadows the editable install (verified, including subprocesses).
#
#   wt-check.sh tests/test_x.py tests/test_y.py   # targeted pytest
#   wt-check.sh --ratchets                        # boundaries, complexity, mypy, encoding, accessors
#   wt-check.sh --recall-gate [gate args]         # scripts/recall_gate.py incl. the TS/JS populations (BACK-2152)
set -uo pipefail
WT="$(git rev-parse --show-toplevel)" || exit 2
case "$WT" in "$HOME"/.cache/reveal-wt/*) ;; *) echo "wt-check.sh: run from inside a ~/.cache/reveal-wt worktree (got $WT)" >&2; exit 2 ;; esac
cd "$WT"
PY="$HOME/.cache/reveal-ci/py3.12/bin/python"
export REVEAL_DISK_CACHE=0 PYTHONIOENCODING=utf-8 PYTHONWARNDEFAULTENCODING=1
unset PYTHONPYCACHEPREFIX
export PYTHONPATH="$WT"
export XDG_CONFIG_HOME="$HOME/.cache/reveal-wt/empty-xdg-config-$(basename "$WT")"
rm -rf "$XDG_CONFIG_HOME" && mkdir -p "$XDG_CONFIG_HOME"
"$PY" -c 'import reveal,os,sys; p=os.path.dirname(os.path.dirname(reveal.__file__)); sys.exit(0 if p==os.environ["PYTHONPATH"] else "reveal imported from "+p)' || exit 2

if [[ "${1:-}" == "--ratchets" ]]; then
    rc=0
    for s in check_boundaries.py check_complexity.py check_file_size.py check_text_encoding.py check_retired_names.py; do
        echo "== $s"; "$PY" "scripts/$s" || rc=1
    done
    echo "== check_mypy_baseline.py (system python3)"; python3 scripts/check_mypy_baseline.py || rc=1
    exit $rc
fi
if [[ "${1:-}" == "--recall-gate" ]]; then
    # BACK-2152: the TS/JS recall oracle's node_modules (typescript) is gitignored and exists only in the
    # manager checkout, so a worktree finds no compiler; point the oracle at that copy. Go needs its PATH.
    shift
    export REVEAL_TS_ORACLE_MODULE="${REVEAL_TS_ORACLE_MODULE:-$HOME/src/projects/reveal/external-git/scripts/oracles/node_modules/typescript}"
    [[ -d "$REVEAL_TS_ORACLE_MODULE" ]] || { echo "wt-check.sh: no TypeScript oracle module at $REVEAL_TS_ORACLE_MODULE" >&2; exit 2; }
    # The Go oracle runs exactly the toolchain recall.yml installs (go1.27.3 since BACK-2557), kept in ~/sdk/goX.Y.Z;
    # a worktree from before that pin still finds go1.21.5 at /usr/local/go.
    go_pin="$(sed -n "s/.*go-version: *'\([0-9.]*\)'.*/\1/p" .github/workflows/recall.yml | head -1)"
    if [[ -n "$go_pin" && -x "$HOME/sdk/go$go_pin/bin/go" ]]; then
        export PATH="$HOME/sdk/go$go_pin/bin:$PATH"
    else
        export PATH="$PATH:/usr/local/go/bin"
    fi
    # BACK-2503: CI's recall.yml pins tree-sitter-language-pack; a different local pack can change partial_files
    # and edges (the 1.21.0 Kotlin grammar lost 2 tivi edges 1.23.1 keeps) and reads as a regression. Rows that
    # differ on BOTH packs are a counting change in reveal (BACK-2497 moved C/TS partial_files): bisect, don't blame the pack.
    pin="$(sed -n "s/.*tree-sitter-language-pack==\([0-9.]*\).*/\1/p" .github/workflows/recall.yml | head -1)"
    have="$("$PY" -c 'import importlib.metadata as m; print(m.version("tree-sitter-language-pack"))' 2>/dev/null)"
    if [[ -n "$pin" && "$pin" != "$have" ]]; then
        echo "wt-check.sh: WARNING language pack $have here, recall.yml pins $pin: partial_files rows may differ from CI (BACK-2503); compare against a base-commit run before calling a gate failure a regression" >&2
    fi
    out_args=()
    case " $* " in *" --output "*) ;; *) out_args=(--output "$(mktemp -d "${TMPDIR:-/tmp}/wt-recall-gate.XXXXXX")/gate.json") ;; esac
    exec "$PY" scripts/recall_gate.py --corpus-root "$HOME/.cache/reveal-corpus" "${out_args[@]}" "$@"
fi
exec "$PY" -m pytest -q -p no:cacheprovider -n auto "$@"
