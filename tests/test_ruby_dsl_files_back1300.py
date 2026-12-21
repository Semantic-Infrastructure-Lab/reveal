"""BACK-1300: a Rakefile, a .rake task file and a Gemfile are Ruby to every command that asks what is code.

``reveal calls . --callers helper`` skipped the caller in ``Rakefile`` and in ``lib/tasks/db.rake``: a file was
code by its suffix alone, and only ``.rb`` was registered.
"""

import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct
from reveal.registry import file_extension, get_analyzer
from reveal.utils.path_utils import census_for_path

pytestmark = pytest.mark.component

FILES = {
    'lib/helper.rb': 'def helper\nend\n',
    'Rakefile': "require_relative 'lib/helper'\ntask :build do\n  helper()\nend\n",
    'lib/tasks/db.rake': "namespace :db do\n  task :migrate do\n    helper()\n  end\nend\n",
    'Gemfile': "source 'https://rubygems.org'\ngem 'rake'\n",
    'thing.gemspec': 'Gem::Specification.new { |s| s.name = "thing" }\n',
    'NOTES': 'helper()\n',
}


@pytest.fixture
def project(tmp_path):
    for rel, text in FILES.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    return tmp_path


def _json(*args):
    out = _run_reveal_direct(*args, '--format', 'json')
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_callers_in_dsl_files_are_found(project):
    rows = _json('calls', str(project), '--callers', 'helper')['levels'][0]['callers']
    assert sorted((Path(r['file']).name, r['call_lines']) for r in rows) == [('Rakefile', [3]), ('db.rake', [3])]


def test_a_rakefile_imports_what_it_requires(project):
    result = _json('imports', str(project / 'lib/helper.rb'), '--importers', '--root', str(project))
    assert [Path(r['file']).name for r in result['importers']] == ['Rakefile']


def test_the_census_counts_them_as_ruby_and_nothing_else(project):
    assert dict(census_for_path(project).per_language) == {'ruby': 5}


@pytest.mark.parametrize('name, ruby', [
    ('Rakefile', True), ('rakefile', True), ('Gemfile', True), ('a.rake', True), ('Gemfile.lock', False),
    ('NOTES', False), ('Rakefile.md', False), ('Dockerfile', False),
])
def test_the_name_decides(tmp_path, name, ruby):
    path = tmp_path / name
    path.write_text('x\n', encoding='utf-8')
    analyzer = get_analyzer(str(path), allow_fallback=False)
    assert (getattr(analyzer, 'language', None) == 'ruby') is ruby
    assert (file_extension(path) in ('.rb', '.rake')) is ruby
