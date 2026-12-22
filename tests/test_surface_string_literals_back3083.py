"""BACK-3083, BACK-3085: a string literal in a surface scan is its whole source text, in every language.

A grammar splits a literal at each escape, so the first content child alone cut a route at its first backslash."""
import pytest

from reveal.adapters.surface import SurfaceAdapter

SPRING = 'import org.springframework.web.bind.annotation.*;\n@RestController\nclass C {{\n  @GetMapping({}) {}\n}}\n'
ASP = 'using Microsoft.AspNetCore.Mvc;\n[ApiController]\npublic class C : ControllerBase {{\n' \
      '  [HttpGet({})] public string A() => "";\n}}\n'
GO = 'package main\nimport "net/http"\nfunc main() {{ http.HandleFunc({}, nil) }}\n'
EXPRESS = "import express from 'express';\nconst app = express();\napp.get({}, h);\n"
RUST = 'fn main() {{ let app = Router::new().route({}, get(h)); }}\n'

# (file, program, literal, expected path)
ROUTES = {
    'typescript escape': ('a.ts', EXPRESS, r"'/u/:id(\\d+)/p'", r'/u/:id(\\d+)/p'),
    'javascript escape': ('a.js', EXPRESS, r'"/u/\u0041/p"', r'/u/\u0041/p'),
    'java escape': ('C.java', SPRING.format('{}', 'String a() {{ return ""; }}'), r'"/u/{id:\\d+}/p"', r'/u/{id:\\d+}/p'),
    'kotlin escape': ('C.kt', SPRING.format('{}', 'fun a() = ""'), r'"/u/{id:\\d+}/p"', r'/u/{id:\\d+}/p'),
    'csharp escape': ('C.cs', ASP, r'"/u/{id:regex(^\\d+$)}/p"', r'/u/{id:regex(^\\d+$)}/p'),
    'csharp verbatim': ('C.cs', ASP, r'@"/u/{id:regex(^\d+$)}/p"', r'/u/{id:regex(^\d+$)}/p'),
    'csharp raw': ('C.cs', ASP, r'"""/u/{id:regex(^\d+$)}/p"""', r'/u/{id:regex(^\d+$)}/p'),
    'go escape': ('m.go', GO, r'"/u/\u0041/p"', r'/u/\u0041/p'),
    'go raw': ('m.go', GO, '`/u/{id}/p`', '/u/{id}/p'),
    'rust escape': ('m.rs', RUST, r'"/u/\u{41}/p"', r'/u/\u{41}/p'),
    'rust raw': ('m.rs', RUST, 'r#"/u/{id}/p"#', '/u/{id}/p'),
    'php escape': ('a.php', "<?php\nRoute::get({}, 'X@y');\n", r"'/u/\d/p'", r'/u/\d/p'),
    'ruby escape': ('a.rb', "require 'sinatra'\nget {} do\nend\n", r'"/u/\u0041/p"', r'/u/\u0041/p'),
    'swift escape': ('a.swift', 'import Vapor\nfunc routes(_ app: Application) {{ app.get({}) {{ r in "" }} }}\n',
                     r'"u\u{41}p"', r'u\u{41}p'),
    'cpp escape': ('a.cpp', 'void f() {{ svr.Get({}, h); }}\n', r'"/u/(\\d+)/p"', r'/u/(\\d+)/p'),
}


@pytest.mark.parametrize('case', ROUTES)
def test_a_route_literal_is_reported_whole(case, tmp_path):
    name, program, literal, expected = ROUTES[case]
    text = program.replace('{{', '\x01').replace('}}', '\x02').replace('{}', literal).replace('\x01', '{').replace('\x02', '}')
    (tmp_path / name).write_text(text, encoding='utf-8')
    routes = SurfaceAdapter(str(tmp_path / name)).get_structure()['surfaces']['http']
    assert [r['path'].lstrip('/') for r in routes] == [expected.lstrip('/')]


# Scanner module -> the ROUTES or env rows above that read through it.
SCANNERS_WITH_ROUTE_CASES = {'cpp', 'csharp', 'go', 'java', 'kotlin', 'php', 'ruby', 'rust', 'swift', 'ts'}
# ``rails`` reads Ruby's literals through the Ruby scanner's own helpers; ``common`` is the shared reader.
NOT_A_LANGUAGE_SCANNER = {'common', 'rails'}


def test_every_surface_scanner_has_a_literal_case():
    """BACK-3085: a new scanner cannot be added without saying how it reads a literal."""
    from pathlib import Path
    import reveal.adapters.ast as scanners
    found = {path.stem.removeprefix('nav_surface_') for path in Path(scanners.__file__).parent.glob('nav_surface_*.py')}
    assert found - NOT_A_LANGUAGE_SCANNER == SCANNERS_WITH_ROUTE_CASES


def test_a_typescript_env_name_is_read_whole(tmp_path):
    (tmp_path / 'a.ts').write_text("const k = process.env['A\\u0042C'];\n", encoding='utf-8')
    (found,) = SurfaceAdapter(str(tmp_path / 'a.ts')).get_structure()['surfaces']['env']
    assert found['name'] == 'A\\u0042C'
