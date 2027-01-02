"""A one-word import reaches an in-tree file only where the language would load that file (BACK-3196).

`require "cjson"` in Kong is the lua-cjson C module, yet `kong/tools/cjson.lua` (loaded as `kong.tools.cjson`) showed
217 importers where 3 files require it: any lone file of the name took the edge. Expected targets below are each
language's rule: Ruby and Lua search a load path, a Swift `import` names a module, a PHP `use` and a C# `using` name
something a file declares.
"""
import json

import pytest

from conftest import _run_reveal_direct

GEMSPEC = 'Gem::Specification.new { |s| s.name = "mygem" }\n'
PACKAGE = 'let package = Package(name: "P", targets: [.target(name: "Core"), .target(name: "App")])\n'

# name: (files, importer, statement, the file the language loads or None)
NOT_THIS_FILE = {
    'ruby stdlib beside a gem file': (
        {'mygem.gemspec': GEMSPEC, 'lib/mygem/logger.rb': 'x = 1\n'}, 'lib/mygem.rb', "require 'logger'"),
    'ruby stdlib from the same folder': (
        {'mygem.gemspec': GEMSPEC, 'lib/mygem/json.rb': 'x = 1\n'}, 'lib/mygem/api.rb', "require 'json'"),
    'lua C module': (
        {'kong/tools/cjson.lua': 'return {}\n'}, 'kong/init.lua', 'local c = require "cjson"'),
    'lua C module, folder form': (
        {'kong/vendor/socket/init.lua': 'return {}\n'}, 'kong/init.lua', 'local s = require("socket")'),
    'lua from the same folder': (
        {'kong/tools/cjson.lua': 'return {}\n'}, 'kong/tools/http.lua', 'local c = require "cjson"'),
    'swift system framework': (
        {'Package.swift': PACKAGE, 'Sources/Core/SwiftUI.swift': 'struct X {}\n'}, 'Sources/App/A.swift', 'import SwiftUI'),
    'php global class': (
        {'src/Exception.php': '<?php\nnamespace Acme;\nclass Exception {}\n'}, 'src/A.php',
        '<?php\nnamespace Acme\\Sub;\nuse Exception;'),
    'csharp namespace': (
        {'Core/System.cs': 'namespace Acme.Core { public class System {} }\n'}, 'App/P.cs', 'using System;'),
}
THIS_FILE = {
    'ruby lib': ({'lib/email.rb': 'x = 1\n'}, 'app/models/post.rb', 'require "email"', 'lib/email.rb'),
    'ruby gem lib': (
        {'gems/g/g.gemspec': GEMSPEC, 'gems/g/lib/holidays.rb': 'x = 1\n'}, 'app/a.rb', "require 'holidays'",
        'gems/g/lib/holidays.rb'),
    'ruby spec helper': ({'spec/rails_helper.rb': 'x = 1\n'}, 'spec/models/a_spec.rb', 'require "rails_helper"',
                         'spec/rails_helper.rb'),
    'ruby app folder': ({'app/services/mailer.rb': 'x = 1\n'}, 'lib/a.rb', 'require "mailer"', 'app/services/mailer.rb'),
    'ruby load path file beside a namesake': (
        {'lib/logger.rb': 'x = 1\n', 'lib/mygem/logger.rb': 'x = 1\n'}, 'bin/a.rb', "require 'logger'", 'lib/logger.rb'),
    'ruby require_relative': (
        {'script/a/helper.rb': 'x = 1\n', 'lib/helper.rb': 'x = 1\n'}, 'script/a/run.rb', "require_relative 'helper'",
        'script/a/helper.rb'),
    'lua project root': ({'util.lua': 'return {}\n'}, 'main.lua', 'local u = require("util")', 'util.lua'),
    'lua lib folder module': ({'lib/wibox/init.lua': 'return {}\n'}, 'themes/a.lua', 'local w = require("wibox")',
                              'lib/wibox/init.lua'),
    'lua qualified': ({'kong/tools/cjson.lua': 'return {}\n'}, 'kong/init.lua', 'local c = require "kong.tools.cjson"',
                      'kong/tools/cjson.lua'),
    'swift module': ({'Package.swift': PACKAGE, 'Sources/Core/Two.swift': 'struct X {}\n'}, 'Sources/App/A.swift',
                     'import Core', 'Sources/Core/Two.swift'),
    'swift Xcode folder': ({'Charts/Charts.swift': 'struct X {}\n'}, 'App/A.swift', 'import Charts', 'Charts/Charts.swift'),
    'php global class of the project': (
        {'src/Registry.php': '<?php\nclass Registry {}\n'}, 'src/A.php', '<?php\nnamespace Acme;\nuse Registry;',
        'src/Registry.php'),
    'php include': ({'src/x.php': '<?php\nnamespace Acme;\n'}, 'src/A.php', "<?php\nrequire 'x.php';", 'src/x.php'),
    'csharp namespace of the project': (
        {'Core/E.cs': 'namespace Events { public class E {} }\n'}, 'App/P.cs', 'using Events;', 'Core/E.cs'),
}


def _project(root, files, importer, statement):
    (root / '.git').mkdir()
    for name, text in {**files, importer: statement + '\n'}.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding='utf-8')


def _edges(root, importer):
    result = _run_reveal_direct('imports', str(root), '--format', 'json')
    assert result.returncode == 0, result.stderr
    return [(row['module'], row['resolved'], row['classification'])
            for name, rows in json.loads(result.stdout)['files'].items() if name.endswith(importer) for row in rows]


@pytest.mark.parametrize('case', NOT_THIS_FILE)
def test_a_lone_file_of_the_name_is_not_what_is_loaded(tmp_path, case):
    files, importer, statement = NOT_THIS_FILE[case]
    _project(tmp_path, files, importer, statement)
    [(_module, resolved, classification)] = _edges(tmp_path, importer)
    assert resolved is None
    # Lua may search the importer's folder, so that one is called unresolved in-tree (see the last test).
    assert (classification == 'intra_project') is (case == 'lua from the same folder')
    target = next(name for name in files if not name.endswith(('.gemspec', 'Package.swift')))
    importers = _run_reveal_direct('imports', str(tmp_path / target), '--importers', '--format', 'json')
    assert json.loads(importers.stdout)['count'] == 0


@pytest.mark.parametrize('case', THIS_FILE)
def test_the_file_the_language_loads_keeps_its_importer(tmp_path, case):
    files, importer, statement, target = THIS_FILE[case]
    _project(tmp_path, files, importer, statement)
    [(_module, resolved, _classification)] = _edges(tmp_path, importer)
    assert resolved is not None and resolved.replace('\\', '/').endswith(target)
    importers = _run_reveal_direct('imports', str(tmp_path / target), '--importers', '--format', 'json')
    assert [row['file'].replace('\\', '/').rsplit('/', 1)[-1] for row in json.loads(importers.stdout)['importers']] == [
        importer.rsplit('/', 1)[-1]]


def test_php_names_the_namespace_a_file_declares(tmp_path):
    """`use Vendor\\Models\\User;` is not `Acme\\Models\\User`, although both paths end in Models/User.php."""
    _project(tmp_path, {'src/Models/User.php': '<?php\nnamespace Acme\\Models;\nclass User {}\n'}, 'src/A.php',
             '<?php\nnamespace Acme;\nuse Vendor\\Models\\User;\nuse Acme\\Models\\User as U;')
    assert [(module, resolved is not None) for module, resolved, _ in _edges(tmp_path, 'A.php')] == [
        ('Vendor\\Models\\User', False), ('Acme\\Models\\User', True)]


def test_a_lua_file_beside_the_importer_is_disclosed(tmp_path):
    """Lua searches the working directory, which may be this folder: no edge, and the empty answer says so."""
    _project(tmp_path, {'tools/util.lua': 'return {}\n'}, 'tools/run.lua', 'local u = require("util")')
    answer = json.loads(_run_reveal_direct('imports', str(tmp_path / 'tools/util.lua'), '--importers',
                                           '--format', 'json').stdout)
    assert answer['count'] == 0
    assert 'unresolved_imports' in {warning['type'] for warning in answer['meta']['warnings']}
