"""BACK-3108, medium and low rules: what each flagged wrongly on real repositories, and what it must keep."""
import pytest

from test_check_false_positives_high import _hits

from reveal.rules.bugs.B006 import B006
from reveal.rules.imports.I001 import I001
from reveal.rules.imports.I005 import I005
from reveal.rules.imports.I007 import I007
from reveal.rules.imports.I008 import I008
from reveal.rules.links.L001 import L001
from reveal.rules.links.L003 import L003
from reveal.rules.maintainability.M102 import M102
from reveal.rules.types.T004 import T004
from reveal.rules.urls.U502 import U502

CARGO = '[package]\nname = "app"\nversion = "0.1.0"\n[dependencies]\nlog = "1"\nserde-json = "1"\nunused-one = "1"\n' \
        "[target.'cfg(windows)'.dependencies.winapi-util]\nversion = \"0.1\"\n"


def test_b006_a_shown_or_logged_failure_is_visible(tmp_path):
    js = 'function f() {{ try {{ g(); }} catch {{ {} }} }}\n'
    for call in ('toast({ title: "x" });', 'setError("x");', 'showErrorMessage("x");'):
        assert _hits(B006, tmp_path / 'a.ts', js.format(call)) == [], call
    assert len(_hits(B006, tmp_path / 'b.ts', js.format('setOpen(false);'))) == 1
    java = 'class A {{ void f() {{ try {{ g(); }} catch (Exception e) {{ logger.log(Level.{}, "x"); }} }} }}\n'
    assert _hits(B006, tmp_path / 'A.java', java.format('WARNING')) == []
    assert len(_hits(B006, tmp_path / 'B.java', java.format('FINE'))) == 1


def test_i001_a_rust_name_that_may_be_a_trait_is_not_judged(tmp_path):
    source = 'use bstr::ByteSlice;\nuse std::io::IsTerminal;\nuse std::collections::HashMap;\nuse std::{fs, env};\nfn f() { env::x(); }\n'
    assert sorted(d.message.split(': ')[1] for d in _hits(I001, tmp_path / 'a.rs', source)) == ['HashMap', 'fs']


def test_i001_a_cast_names_its_type(tmp_path):
    source = 'from typing import cast\nfrom m import A, B, C\n\nx = cast("A", y)\nz = print("B")\nw = f("C", cast)\n'
    assert sorted(d.message.split(': ')[1] for d in _hits(I001, tmp_path / 'a.py', source)) == ['m.B', 'm.C']


def test_i005_a_bundles_modules_each_require_their_own(tmp_path):
    bundle = 'define("a", [], function(require) { var o = require("../oop"); });\ndefine("b", [], function(require) {\n  var o = require("../oop");\n});\n'
    assert _hits(I005, tmp_path / 'a.js', bundle) == []
    assert len(_hits(I005, tmp_path / 'b.js', 'var a = require("x");\nvar a = require("x");\n')) == 1
    lua = 'local a = require("m").{}\nlocal b = require("m").{}\n'
    assert _hits(I005, tmp_path / 'a.lua', lua.format('a', 'b')) == []
    assert len(_hits(I005, tmp_path / 'b.lua', lua.format('a', 'a'))) == 1
    zig = 'const A = @import("m.zig").{};\nconst B = @import("m.zig").{};\n'
    assert _hits(I005, tmp_path / 'a.zig', zig.format('A', 'B')) == []


def test_i007_a_rust_crate_used_by_path_is_used(tmp_path):
    (tmp_path / 'src').mkdir()
    (tmp_path / 'src' / 'lib.rs').write_text('use { serde_json::Value };\nfn f() { log::debug!("x"); winapi_util::f(); }\n', encoding='utf-8')
    found = _hits(I007, tmp_path / 'Cargo.toml', CARGO)
    assert [d.context.split(': ')[1] for d in found] == ['unused-one']


def test_i008_local_items_and_platform_dependencies_are_declared(tmp_path):
    (tmp_path / 'Cargo.toml').write_text(CARGO, encoding='utf-8')
    source = 'mod index;\npub use index::Index;\nuse Kind::*;\nuse winapi_util::file;\nuse missing::X;\n'
    assert [d.line for d in _hits(I008, tmp_path / 'src' / 'lib.rs', source)] == [5]


def test_l001_a_named_heading_is_an_anchor(tmp_path):
    source = '<h3 name="license">\nLicense?\n</h3>\n\n[a](#license) [b](#gone)\n'
    assert [d.message for d in _hits(L001, tmp_path / 'a.md', source)] == ['Broken internal link: #gone']


def test_l003_a_file_at_the_repository_root(tmp_path):
    (tmp_path / 'pyproject.toml').write_text('', encoding='utf-8')
    (tmp_path / 'UPGRADE.md').write_text('# U\n', encoding='utf-8')
    found = _hits(L003, tmp_path / 'docs' / 'a.md', '[a](/UPGRADE.md#x) [b](/GONE.md)\n')
    assert len(found) == 1 and 'GONE' in found[0].message


def test_m102_a_migration_is_loaded_by_path(tmp_path):
    for name in ('pyproject.toml', 'pkg/__init__.py', 'pkg/db/__init__.py', 'pkg/db/env.py', 'pkg/db/versions/__init__.py'):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text('', encoding='utf-8')
    body = 'def upgrade():\n    return 1\n\n\ndef downgrade():\n    return 2\n'
    assert _hits(M102, tmp_path / 'pkg/db/versions/001_first.py', body) == []
    assert _hits(M102, tmp_path / 'pkg/db/versions/f495c27d.py', body) == []
    assert len(_hits(M102, tmp_path / 'pkg/db/orphan.py', body)) == 1


@pytest.mark.parametrize('hint, count', [('Any', 0), ('typing.Any', 0), ('object', 0), ('str', 1)])
def test_t004_none_is_an_any(tmp_path, hint, count):
    assert len(_hits(T004, tmp_path / 'a.py', f'def f(x: {hint} = None): ...\n')) == count


def test_u502_another_project_is_not_a_misspelling_of_this_one(tmp_path):
    (tmp_path / 'pyproject.toml').write_text('[project.urls]\nHome = "https://github.com/org/app"\n', encoding='utf-8')
    assert _hits(U502, tmp_path / 'a.py', '# https://github.com/encode/uvicorn\n') == []
    assert len(_hits(U502, tmp_path / 'b.py', '# https://github.com/me/app\n')) == 1
