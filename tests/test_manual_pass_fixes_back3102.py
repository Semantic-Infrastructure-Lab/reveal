"""BACK-3102, BACK-3103, BACK-3107: three confident answers that were wrong."""
import pytest

from conftest import _run_reveal_direct
from reveal import api


def _write(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')


def _fan_in(root):
    return {row['file']: row['fan_in'] for row in api.query('imports', str(root), sort='-fan-in')['entries']}


# --- BACK-3102: Ruby's naming convention names a file that defines the constant

def test_a_file_that_only_uses_a_constant_is_not_its_home(tmp_path):
    _write(tmp_path, {
        'Gemfile': '',
        'plugins/chat/app/routes/discourse.rb': 'Discourse::Application.routes.append do\n  mount X\nend\n',
        'app/models/topic.rb': 'class Topic\n  def url = Discourse.base_url\nend\n',
        'app/jobs/clean.rb': 'class Clean\n  def run = Discourse.base_url\nend\n',
    })
    assert _fan_in(tmp_path)['plugins/chat/app/routes/discourse.rb'] == 0


@pytest.mark.parametrize('body', [
    'class Topic\nend\n', 'module Topic\nend\n', 'Topic = Struct.new(:id)\n',
    'class ::Topic < Base\nend\n', 'class Topic::Part\nend\nTopic = Class.new\n',
])
def test_a_file_that_defines_it_still_is(tmp_path, body):
    _write(tmp_path, {'Gemfile': '', 'app/models/topic.rb': body, 'app/jobs/a.rb': 'class A\n  X = Topic.new\nend\n'})
    assert _fan_in(tmp_path)['app/models/topic.rb'] == 1


def test_a_namespaced_file_is_found_however_it_opens_its_namespace(tmp_path):
    _write(tmp_path, {
        'Gemfile': '',
        'app/models/user/one.rb': 'class User::One\nend\n',
        'app/models/user/two.rb': 'class User\n  class Two\n  end\nend\n',
        'app/jobs/a.rb': 'class A\n  X = [User::One, User::Two]\nend\n',
    })
    counts = _fan_in(tmp_path)
    assert (counts['app/models/user/one.rb'], counts['app/models/user/two.rb']) == (1, 1)


# --- BACK-3103: `.option()` and `.command()` are a CLI only where a CLI library is used

def _cli(root):
    return api.query('surface', str(root), kind='cli')['surfaces'].get('cli', [])


@pytest.mark.parametrize('source', [
    'this.option("disabled", true);\n',
    '$("#x").sortable("option", "axis"); widget.option("axis", "y");\n',
    'import $ from "jquery";\n$("#d").dialog().option("title", "Hi");\n',
])
def test_a_widget_option_is_not_a_cli_argument(tmp_path, source):
    _write(tmp_path, {'a.js': source})
    assert _cli(tmp_path) == []


@pytest.mark.parametrize('source, count', [
    ('import { Command } from "commander";\nconst p = new Command();\np.command("run").option("-v, --verbose");\n', 2),
    ('const { program } = require("commander");\nprogram.option("-d");\n', 1),
    ('import yargs from "yargs";\nyargs(process.argv).option("port", {}).command("serve", "x");\n', 2),
    ('import { program } from "@commander-js/extra-typings";\nprogram.option("-d");\n', 1),
    ('import cac from "cac";\nconst cli = cac();\ncli.command("build").option("--x");\n', 2),
    ('import { program } from "./program";\nprogram.option("-d");\n', 1),
])
def test_a_cli_library_still_is(tmp_path, source, count):
    _write(tmp_path, {'a.js': source})
    assert len(_cli(tmp_path)) == count


# --- BACK-3107: an empty callers answer names the code that is not indexed

def test_no_callers_in_scala_says_class_bodies_are_not_read(tmp_path):
    _write(tmp_path, {'A.scala': 'object H { def field(x: Int): Int = x }\nclass R {\n  val y = H.field(1)\n}\n'})
    out = _run_reveal_direct('calls', str(tmp_path), '--callers', 'field').stdout
    assert 'No callers found' in out and 'outside named functions' in out


def test_no_callers_in_python_says_nothing_more(tmp_path):
    _write(tmp_path, {'a.py': 'def field(x):\n    return x\n'})
    out = _run_reveal_direct('calls', str(tmp_path), '--callers', 'field').stdout
    assert 'No callers found' in out and 'outside named functions' not in out
