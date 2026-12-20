"""A surface http route's `name` is its handler, in every language (BACK-3056, help://surface)."""
import json
import subprocess
import sys

import pytest

pytestmark = pytest.mark.cli


def _routes(tmp_path, filename, source):
    (tmp_path / filename).write_text(source, encoding='utf-8')
    out = subprocess.run([sys.executable, '-m', 'reveal', 'surface', filename, '--format', 'json'],
                         capture_output=True, text=True, encoding='utf-8', cwd=tmp_path, timeout=120)
    assert out.returncode in (0, 1), out.stderr
    doc = json.loads(out.stdout)
    rows = doc.get('http') or doc.get('surface', {}).get('http') or doc.get('data', {}).get('http')
    if rows is None:
        rows = [r for r in _walk(doc) if isinstance(r, dict) and r.get('type') == 'route']
    return {r['path']: r['name'] for r in rows}


def _walk(x):
    if isinstance(x, dict):
        yield x
        for v in x.values():
            yield from _walk(v)
    elif isinstance(x, list):
        for v in x:
            yield from _walk(v)


GO = '''package main

import "net/http"

func ping(w http.ResponseWriter, r *http.Request) {}

type H struct{}

func (h H) Pong(w http.ResponseWriter, r *http.Request) {}

func main() {
	http.HandleFunc("/ping", ping)
	r.GET("/named", ping)
	r.GET("/method", h.Pong)
	r.GET("/inline", func(w http.ResponseWriter, r *http.Request) {})
}
'''


def test_go_route_name_is_the_handler_not_the_router_variable(tmp_path):
    assert _routes(tmp_path, 'main.go', GO) == {
        '/ping': 'ping', '/named': 'ping', '/method': 'h.Pong', '/inline': '<anonymous>'}


def test_sinatra_block_route_has_a_stated_placeholder_not_the_verb(tmp_path):
    assert _routes(tmp_path, 'app.rb', "get '/hello' do\n  'hi'\nend\n") == {'/hello': '<anonymous>'}
