"""Tests for BACK-2579: skip discovery on validated imports memo hits + lazy bound_view in find_callers."""
import os
from pathlib import Path

import pytest

from reveal.adapters.calls import index as calls_index
from reveal.analyzers.imports import build_cache, service
from reveal.utils import request_cache
from reveal.utils.gitignore import gitignore_scope


def _write(root: Path, files: dict) -> Path:
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
        # Backdate mtime so Windows' 15.6ms NTFS tick never lands >= host_request() started_ns.
        os.utime(path, (1_700_000_000, 1_700_000_000))
    return root


def test_warm_service_analyze_skips_discover_and_fingerprint(tmp_path, monkeypatch):
    """Inside host_request(), a repeated service.analyze() on an unchanged root skips discover()
    and _graph_cache_key() while returning the exact same ImportBuild."""
    _write(tmp_path, {
        'pyproject.toml': '[project]\nname = "demo"\n',
        'pkg/a.py': 'from pkg.b import helper\n',
        'pkg/b.py': 'def helper():\n    return 1\n',
    })
    scope = service.project_scope(tmp_path / 'pkg')
    discover_calls = 0
    key_calls = 0
    real_discover = service.discover
    real_key = build_cache._graph_cache_key

    def counting_discover(*args, **kwargs):
        nonlocal discover_calls
        discover_calls += 1
        return real_discover(*args, **kwargs)

    def counting_key(*args, **kwargs):
        nonlocal key_calls
        key_calls += 1
        return real_key(*args, **kwargs)

    monkeypatch.setattr(service, 'discover', counting_discover)
    monkeypatch.setattr(build_cache, '_graph_cache_key', counting_key)

    with request_cache.host_request():
        first = service.analyze(scope)
        assert discover_calls == 1
        assert key_calls == 1
        second = service.analyze(scope)
        assert discover_calls == 1
        assert key_calls == 1
        assert second.analysis is first.analysis
        assert second.files is first.files


def test_edit_inside_root_or_parent_manifest_invalidates_scope_memo(tmp_path, monkeypatch):
    """An edit inside the root (via validated tree stamp) or to a parent manifest above the root
    forces a fresh discovery and rebuild."""
    _write(tmp_path, {
        'Cargo.toml': '[workspace]\nmembers = ["sub"]\n',
        'sub/a.py': 'from sub.b import f\n',
        'sub/b.py': 'def f():\n    return 1\n',
    })
    sub = tmp_path / 'sub'
    scope = service.path_scope(sub.resolve())
    discover_calls = 0
    real_discover = service.discover

    def counting_discover(*args, **kwargs):
        nonlocal discover_calls
        discover_calls += 1
        return real_discover(*args, **kwargs)

    monkeypatch.setattr(service, 'discover', counting_discover)

    with request_cache.host_request():
        service.analyze(scope)
    assert discover_calls == 1

    # Unchanged second host request reuses validated memo without re-discovering.
    with request_cache.host_request():
        service.analyze(scope)
    assert discover_calls == 1

    # Edit a file inside sub: validated tree stamp evicts _GRAPH_MEMO.
    target = sub / 'b.py'
    target.write_text('def f():\n    return 2\n', encoding='utf-8')
    os.utime(target, ns=(1, 1))
    with request_cache.host_request():
        service.analyze(scope)
    assert discover_calls == 2

    # Edit parent Cargo.toml above sub: _context_manifest_stamp changes and misses memo.
    manifest = tmp_path / 'Cargo.toml'
    manifest.write_text('[workspace]\nmembers = ["sub", "other"]\n', encoding='utf-8')
    os.utime(manifest, ns=(2, 2))
    with request_cache.host_request():
        service.analyze(scope)
    assert discover_calls == 3


def test_scope_changes_do_not_collide_in_fast_memo(tmp_path, monkeypatch):
    """Changing cap, extensions, or gitignore_enabled misses the scope memo."""
    _write(tmp_path, {
        'a.py': 'import b\n',
        'b.py': 'x = 1\n',
    })
    root = tmp_path.resolve()
    discover_calls = 0
    real_discover = service.discover

    def counting_discover(*args, **kwargs):
        nonlocal discover_calls
        discover_calls += 1
        return real_discover(*args, **kwargs)

    monkeypatch.setattr(service, 'discover', counting_discover)

    with request_cache.host_request():
        service.analyze(service.path_scope(root, cap=100))
        assert discover_calls == 1
        # Different cap -> miss
        service.analyze(service.path_scope(root, cap=50))
        assert discover_calls == 2
        # Different gitignore_enabled -> miss
        with gitignore_scope(False):
            service.analyze(service.path_scope(root, cap=100))
            assert discover_calls == 3


def test_lazy_bound_view_matches_eager_and_avoids_unrelated_keys(tmp_path, monkeypatch):
    """_LazyBoundView matches bound_view on moved bare imports, aliases, and local calls,
    while only running _bound_key for the queried target instead of every key in the index."""
    _write(tmp_path, {
        'defs.py': (
            'def join():\n'
            '    return "local"\n\n'
            'def my_join():\n'
            '    return "local-alias"\n\n'
            'def unrelated_a():\n'
            '    return 1\n\n'
            'def unrelated_b():\n'
            '    return unrelated_a()\n'
        ),
        'use_stdlib.py': (
            'from os.path import join\n'
            'from os.path import join as my_join\n\n'
            'def caller_bare():\n'
            '    return join()\n\n'
            'def caller_alias():\n'
            '    return my_join()\n'
        ),
        'use_local.py': (
            'from defs import join\n\n'
            'def caller_local():\n'
            '    return join()\n'
        ),
    })

    with request_cache.host_request():
        idx = calls_index.build_callers_index(str(tmp_path))
        eager = calls_index.bound_view(idx, [], bindings=calls_index._query_bindings(idx))
        lazy = calls_index._LazyBoundView(idx, bindings=calls_index._query_bindings(idx))

        all_keys = set(eager.keys()) | set(idx.keys()) | {'os.path.join'}
        for key in all_keys:
            e_set = {(r['file'], r['caller'], r.get('call_expr')) for r in eager.get(key, [])}
            l_set = {(r['file'], r['caller'], r.get('call_expr')) for r in lazy.get(key, [])}
            assert l_set == e_set, f'mismatch on {key}: eager={e_set}, lazy={l_set}'

        # Confirm stdlib bare + aliased calls moved into 'os.path.join' and out of local 'join'
        os_callers = {r['caller'] for r in lazy.get('os.path.join', [])}
        assert {'caller_bare', 'caller_alias'} <= os_callers
        local_callers = {r['caller'] for r in lazy.get('join', [])}
        assert 'caller_local' in local_callers
        assert 'caller_bare' not in local_callers

        # Verify find_callers on 'unrelated_a' only inspects 'unrelated_a', not 'join'/'my_join'
        seen_keys = []
        real_bound_key = calls_index._bound_key

        def tracking_bound_key(key, *args, **kwargs):
            seen_keys.append(key)
            return real_bound_key(key, *args, **kwargs)

        monkeypatch.setattr(calls_index, '_bound_key', tracking_bound_key)
        res = calls_index.find_callers(str(tmp_path), 'unrelated_a')
        assert res['total_callers'] == 1
        assert set(seen_keys) == {'unrelated_a'}
