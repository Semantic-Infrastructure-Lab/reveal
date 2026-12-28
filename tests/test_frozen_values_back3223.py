"""Values, keys and exit codes that freeze at 1.0 say what they name (BACK-3192, 3213, 3223, 3245, 3295, 3299, 3304, 3356)."""
import io
import json
import subprocess
import sys

import pytest

from reveal.main import main

pytestmark = pytest.mark.expects_refusal


@pytest.fixture
def run(capsys, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    def answer(*words, stdin=''):
        monkeypatch.setattr(sys, 'stdin', io.StringIO(stdin))
        code = 0
        try:
            main(['reveal', *map(str, words)])
        except SystemExit as done:
            code = done.code or 0
        captured = capsys.readouterr()
        return code, captured.out, captured.err
    return answer


def document(answer):
    return json.loads(answer[1])


# --- surface: one spelling of a route's methods (BACK-3223)

def routes(run, name, text):
    from pathlib import Path
    Path(name).write_text(text, encoding='utf-8')
    rows = document(run('surface', '.', '--format', 'json'))['surfaces']['http']
    return {row['path']: row['methods'] for row in rows if row['type'] == 'route'}


def test_python_methods_are_spelled_as_every_scanner_spells_them(run):
    assert routes(run, 'app.py', '''
from flask import Flask
app = Flask(__name__)
VERBS = ["GET"]
@app.route("/list", methods=["GET", "post"])
def a(): pass
@app.route("/tuple", methods=("POST",))
def b(): pass
@app.route("/text", methods="PUT")
def c(): pass
@app.route("/named", methods=VERBS)
def d(): pass
@app.get("/verb")
def e(): pass
''') == {'/list': 'GET|POST', '/tuple': 'POST', '/text': 'PUT', '/named': 'ANY', '/verb': 'GET'}


def test_express_methods_are_verbs(run):
    assert routes(run, 'app.js', '''
const express = require('express');
const app = express();
app.route('/chain').get(h).post(h);
app.route('/bare');
app.route('/every').get(h).all(h);
app.all('/all', h);
app.get('/get', h);
''') == {'/chain': 'GET|POST', '/bare': 'ANY', '/every': 'ANY', '/all': 'ANY', '/get': 'GET'}


def test_go_methods_are_the_verbs_chained_to_the_route(run):
    assert routes(run, 'm.go', '''package main
func main() {
	r.HandleFunc("/two", h).Methods("GET", "post")
	r.Handle("/constant", h).Name("x").Methods(http.MethodPut)
	r.HandleFunc("/raw", h).Methods(`PATCH`).Schemes("https")
	r.HandleFunc("/variable", h).Methods(verbs...)
	r.HandleFunc("/some", h).Methods("GET", other)
	r.HandleFunc("/bare", h)
	r.HandleFunc("/host", h).Host("GET")
	r.GET("/gin", h)
}
''') == {'/two': 'GET|POST', '/constant': 'PUT', '/raw': 'PATCH', '/variable': 'ANY', '/some': 'ANY', '/bare': 'ANY', '/host': 'ANY',
          '/gin': 'GET'}


def test_crow_methods_are_the_verbs_chained_to_the_route(run):
    assert routes(run, 'c.cpp', '''int main() {
  CROW_ROUTE(app, "/two").methods("GET"_method, crow::HTTPMethod::Post)([](){ return ""; });
  CROW_ROUTE(app, "/upper").methods(crow::HTTPMethod::PUT)([](){ return ""; });
  CROW_ROUTE(app, "/variable").methods(verb)([](){ return ""; });
  CROW_ROUTE(app, "/bare")([](){ return ""; });
}
''') == {'/two': 'GET|POST', '/upper': 'PUT', '/variable': 'ANY', '/bare': 'ANY'}


def test_axum_methods_are_the_verbs_of_the_method_router(run):
    assert routes(run, 'm.rs', '''fn main() {
    let app = Router::new()
        .route("/two", get(list).post(create))
        .route("/three", get(a).put(b).layer(auth()).delete(c))
        .route("/one", post(create))
        .route("/every", any(h))
        .route("/variable", handlers);
}
''') == {'/two': 'GET|POST', '/three': 'GET|PUT|DELETE', '/one': 'POST', '/every': 'ANY', '/variable': 'ANY'}


@pytest.mark.parametrize('made', [
    "const app = require('express')();", "const app = require('express').Router();",
    "const express = require('express'); let app; app = express();"])
def test_an_express_app_is_known_however_it_is_made(run, made):
    assert routes(run, 'b.js', f"{made}\napp.get('/x', h);\n") == {'/x': 'GET'}


def test_an_express_app_kept_on_this_is_known(run):
    text = "import express from 'express';\nclass S { constructor() { this.app = express(); this.app.get('/x', h); this.db.get('/no'); } }\n"
    assert routes(run, 's.js', text) == {'/x': 'GET'}


# --- contracts: the language of the files (BACK-3304)

JAVA, KOTLIN = 'interface I { void f(); }\n', 'class K : I { override fun f() {} }\ninterface J\n'


@pytest.mark.parametrize('name, text, language', [
    ('I.java', JAVA, 'java'), ('J.kt', 'interface J\n', 'kotlin'), ('I.cs', 'interface I { void F(); }\n', 'csharp'),
    ('i.php', '<?php\ninterface I { function f(); }\n', 'php'), ('i.swift', 'protocol I { func f() }\n', 'swift'),
    ('i.ts', 'interface I { f(): void }\n', 'typescript'), ('i.js', 'class A extends B {}\n', 'javascript'),
])
def test_contracts_names_the_language_of_the_files(run, tmp_path, name, text, language):
    (tmp_path / name).write_text(text, encoding='utf-8')
    report = document(run('contracts', '.', '--format', 'json'))
    assert report['language'] == language and 'by_language' not in report
    assert run('contracts', '.')[0] == 0


def test_contracts_of_two_family_languages_are_apart_and_still_linked(run, tmp_path):
    (tmp_path / 'I.java').write_text(JAVA, encoding='utf-8')
    (tmp_path / 'K.kt').write_text(KOTLIN, encoding='utf-8')
    (tmp_path / 'a.py').write_text('from abc import ABC\nclass A(ABC): pass\n', encoding='utf-8')
    report = document(run('contracts', '.', '--format', 'json'))
    groups = report['by_language']
    assert set(groups) == {'java', 'kotlin', 'python'}
    assert [row['name'] for row in groups['java']['interfaces']] == ['I']
    assert [row['name'] for row in groups['java']['interfaces'][0]['implementations']] == ['K']
    assert [row['name'] for row in groups['kotlin']['interfaces']] == ['J']
    assert report['total_contracts'] == sum(group['total_contracts'] for group in groups.values()) == 3
    text = run('contracts', '.')[1]
    assert '── Java ──' in text and '── Kotlin ──' in text


def test_a_javascript_file_beside_typescript_is_not_a_second_language(run, tmp_path):
    (tmp_path / 'i.ts').write_text('interface I { f(): void }\n', encoding='utf-8')
    (tmp_path / 'jest.config.js').write_text('class A {}\nmodule.exports = {};\n', encoding='utf-8')
    (tmp_path / 'v.tsx').write_text('export class V extends B {}\n', encoding='utf-8')
    assert document(run('contracts', '.', '--format', 'json'))['language'] == 'typescript'


# --- no private keys, and nothing that is not an element (BACK-3213, BACK-3295)

def private_keys(value, path=''):
    if isinstance(value, dict):
        return [f'{path}.{key}' for key in value if str(key).startswith('_')] + [
            found for key, item in value.items() for found in private_keys(item, f'{path}.{key}')]
    return [found for item in value for found in private_keys(item, path + '[]')] if isinstance(value, list) else []


def test_a_value_that_is_no_function_is_no_element(run, tmp_path):
    (tmp_path / 'd.js').write_text('const later = debounce(() => save(), 10);\nfunction real() {}\n', encoding='utf-8')
    assert '_dropped' not in run('d.js')[1]
    assert private_keys(document(run('d.js', '--format', 'json'))) == []
    assert [row['name'] for row in document(run('ast', 'd.js', '--format', 'json'))['results']] == ['real']
    assert document(run('ast', 'd.js', '--where', 'name=later', '--format', 'json'))['results'] == []


def test_markdown_columns_add_a_field_and_no_private_key(run, tmp_path):
    (tmp_path / 'one.md').write_text('---\ntags: [red, blue]\nowner: kim\nstatus: x\n---\n# 1\n', encoding='utf-8')
    words = ['markdown', '.', '--where', 'status=x', '--columns', 'tags,owner']
    assert 'one.md (x) tags=red,blue owner=kim' in run(*words)[1]
    assert 'tags: red, blue' in run('markdown', '.', '--where', 'status=x', '--columns', 'owner')[1]
    answer = document(run(*words, '--format', 'json'))
    assert private_keys(answer) == [] and answer['columns'] == ['tags', 'owner'] and answer['results'][0]['owner'] == 'kim'


# --- xlsx sheets (BACK-3299)

def test_a_sheet_name_with_brackets_keeps_its_size(run, tmp_path):
    openpyxl = pytest.importorskip('openpyxl')
    book = openpyxl.Workbook()
    book.active.title = 'Sheet1 (2)'
    book.active.append(('x', 'y'))
    book.active.append((1, '=A1'))
    book.create_sheet('Q1 (EU) - 5 rows, 2 cols').append((1,))
    book.save(tmp_path / 'b.xlsx')
    assert document(run('xlsx', 'b.xlsx', '--format', 'json'))['sheets'] == [
        {'name': 'Sheet1 (2)', 'line': 1, 'dimension': 'A1:B2', 'rows': 2, 'cols': 2, 'formulas': 1},
        {'name': 'Q1 (EU) - 5 rows, 2 cols', 'line': 2, 'dimension': 'A1:A1', 'rows': 1, 'cols': 1, 'formulas': 0}]


# --- a scheme is the same in upper case (BACK-3192)

def test_an_upper_case_scheme_is_the_same_request(run, tmp_path):
    (tmp_path / 'd.json').write_text('{"users": 1, "k": 2}', encoding='utf-8')
    for words in (['json://d.json', '--view', 'keys'], ['json://d.json', '--where', 'zz=1'], ['ast://d.json'], ['help://quick']):
        upper = [words[0].replace(words[0].split(':')[0], words[0].split(':')[0].upper(), 1), *words[1:]]
        assert run(*upper) == run(*words), words
        assert run('--stdin', stdin=upper[0] + '\n')[:2] == run('--stdin', stdin=words[0] + '\n')[:2]


# --- 1 means findings; a request that cannot be answered is 2 (BACK-3245, BACK-3356)

@pytest.mark.parametrize('words, stdin', [
    (['check', '--stdin'], 'diff --git a/x b/x\n'), (['--stdin'], '--- a/x\n'), (['nofile', '--decorator-stats'], ''),
    (['--show-ast'], ''), (['offline', '--languages', ','], ''), (['@nofile'], ''), (['@empty'], ''), (['--format', 'json'], ''),
    (['dev', 'new-rule', 'X1', 'y'], ''), (['diff', 'foo://x', 'a.py'], ''), (['diff', 'git://HEAD', '.'], ''),
    (['diff', 'git://HEAD:a.py', 'a.py'], ''), (['diff', 'git://a/HEAD:a.py', 'a.py'], ''), (['diff', 'a.py', 'nope.py'], ''),
], ids=lambda value: ' '.join(value) if isinstance(value, list) else '')
def test_an_invalid_request_exits_2(run, tmp_path, words, stdin):
    subprocess.run(['git', 'init', '-q'], cwd=tmp_path, check=True)
    (tmp_path / 'empty').write_text('', encoding='utf-8')
    (tmp_path / 'a.py').write_text('def a(): pass\n', encoding='utf-8')
    code, _, err = run(*words, stdin=stdin)
    assert code == 2 and err.strip()
