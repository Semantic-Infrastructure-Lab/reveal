"""Tests for Ruby analyzer."""

import unittest
import tempfile
import os
import pytest

from reveal.analyzers.ruby import RubyAnalyzer

# BACK-1149: component-layer test -- single analyzer in isolation, no subprocess/CLI/MCP
pytestmark = pytest.mark.component


class TestRubyAnalyzer(unittest.TestCase):
    """Test suite for Ruby source file analysis."""

    def test_extract_methods(self):
        """Should extract method definitions."""
        code = '''# Ruby math utilities
def add(a, b)
  a + b
end

def multiply(x, y)
  x * y
end

def print_result(value)
  puts "Result: #{value}"
end

def main
  sum = add(5, 3)
  print_result(sum)
end
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.rb', delete=False, encoding='utf-8') as f:
            f.write(code)
            f.flush()
            temp_path = f.name

        try:
            analyzer = RubyAnalyzer(temp_path)
            structure = analyzer.get_structure()

            self.assertIn('functions', structure)
            functions = structure['functions']

            # Should extract all method definitions
            func_names = [f['name'] for f in functions]
            self.assertIn('add', func_names)
            self.assertIn('multiply', func_names)
            self.assertIn('print_result', func_names)
            self.assertIn('main', func_names)

            # Check method details
            add_func = next(f for f in functions if f['name'] == 'add')
            self.assertEqual(add_func['line'], 2)
            self.assertGreater(add_func['line_count'], 0)

        finally:
            os.unlink(temp_path)

    def test_extract_classes(self):
        """Should extract class definitions."""
        code = '''class Person
  attr_accessor :name, :age

  def initialize(name, age)
    @name = name
    @age = age
  end

  def greet
    "Hello, I'm #{@name}"
  end
end

class Student < Person
  attr_accessor :grade

  def initialize(name, age, grade)
    super(name, age)
    @grade = grade
  end

  def study
    puts "#{@name} is studying"
  end
end
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.rb', delete=False, encoding='utf-8') as f:
            f.write(code)
            f.flush()
            temp_path = f.name

        try:
            analyzer = RubyAnalyzer(temp_path)
            structure = analyzer.get_structure()

            self.assertIn('classes', structure)
            classes = structure['classes']

            # Should extract all class definitions
            class_names = [c['name'] for c in classes]
            self.assertIn('Person', class_names)
            self.assertIn('Student', class_names)

            # Check class details
            person_class = next(c for c in classes if c['name'] == 'Person')
            self.assertEqual(person_class['line'], 1)
            # Classes have line_end, not line_count
            self.assertGreater(person_class['line_end'], person_class['line'])

        finally:
            os.unlink(temp_path)

    def test_extract_modules(self):
        """Should extract module definitions."""
        code = '''module Math
  PI = 3.14159

  def self.circle_area(radius)
    PI * radius * radius
  end

  def self.square_area(side)
    side * side
  end
end

module Utils
  def self.log(message)
    puts "[LOG] #{message}"
  end
end
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.rb', delete=False, encoding='utf-8') as f:
            f.write(code)
            f.flush()
            temp_path = f.name

        try:
            analyzer = RubyAnalyzer(temp_path)
            structure = analyzer.get_structure()

            # BACK-1629: a module is listed with the classes, and owns its methods
            self.assertEqual([c['name'] for c in structure['classes']], ['Math', 'Utils'])

        finally:
            os.unlink(temp_path)

    def test_class_methods(self):
        """Should extract instance and class methods."""
        code = '''class Calculator
  def self.class_method
    "I'm a class method"
  end

  def instance_method
    "I'm an instance method"
  end

  def add(a, b)
    a + b
  end

  private

  def helper
    "private helper"
  end
end
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.rb', delete=False, encoding='utf-8') as f:
            f.write(code)
            f.flush()
            temp_path = f.name

        try:
            analyzer = RubyAnalyzer(temp_path)
            structure = analyzer.get_structure()

            self.assertIn('functions', structure)
            functions = structure['functions']

            # Should extract methods
            func_names = [f['name'] for f in functions]
            # Note: def self.class_method may not be extracted by tree-sitter
            # depending on Ruby grammar support for singleton methods
            self.assertIn('instance_method', func_names)
            self.assertIn('add', func_names)
            self.assertIn('helper', func_names)

        finally:
            os.unlink(temp_path)

    def test_blocks_and_procs(self):
        """Should handle blocks and procs."""
        code = '''def process_array(arr)
  arr.each do |item|
    puts item
  end
end

def map_values(arr)
  arr.map { |x| x * 2 }
end

my_proc = Proc.new { |x| x + 1 }
my_lambda = ->(x) { x * 2 }
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.rb', delete=False, encoding='utf-8') as f:
            f.write(code)
            f.flush()
            temp_path = f.name

        try:
            analyzer = RubyAnalyzer(temp_path)
            structure = analyzer.get_structure()

            self.assertIn('functions', structure)
            functions = structure['functions']

            # Should extract method definitions
            func_names = [f['name'] for f in functions]
            self.assertIn('process_array', func_names)
            self.assertIn('map_values', func_names)

        finally:
            os.unlink(temp_path)

    def test_symbols_and_strings(self):
        """Should handle symbols and string interpolation."""
        code = '''def use_symbols
  my_hash = {
    :name => "Alice",
    :age => 30,
    city: "NYC"
  }
  my_hash[:name]
end

def string_interpolation(name)
  "Hello, #{name}!"
end

def heredoc
  text = <<~HEREDOC
    This is a heredoc
    with multiple lines
  HEREDOC
  text
end
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.rb', delete=False, encoding='utf-8') as f:
            f.write(code)
            f.flush()
            temp_path = f.name

        try:
            analyzer = RubyAnalyzer(temp_path)
            structure = analyzer.get_structure()

            self.assertIn('functions', structure)
            functions = structure['functions']

            # Should extract all methods
            func_names = [f['name'] for f in functions]
            self.assertIn('use_symbols', func_names)
            self.assertIn('string_interpolation', func_names)
            self.assertIn('heredoc', func_names)

        finally:
            os.unlink(temp_path)

    def test_mixins(self):
        """Should handle include and extend."""
        code = '''module Greetable
  def greet
    "Hello!"
  end
end

module ClassMethods
  def class_greet
    "Hello from class!"
  end
end

class MyClass
  include Greetable
  extend ClassMethods

  def initialize
    @value = 42
  end
end
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.rb', delete=False, encoding='utf-8') as f:
            f.write(code)
            f.flush()
            temp_path = f.name

        try:
            analyzer = RubyAnalyzer(temp_path)
            structure = analyzer.get_structure()

            self.assertIn('classes', structure)
            classes = structure['classes']

            # Should extract class
            class_names = [c['name'] for c in classes]
            self.assertIn('MyClass', class_names)

        finally:
            os.unlink(temp_path)

    def test_attr_accessors(self):
        """Should handle attr_accessor, attr_reader, attr_writer."""
        code = '''class Person
  attr_accessor :name
  attr_reader :id
  attr_writer :password

  def initialize(name, id)
    @name = name
    @id = id
  end
end
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.rb', delete=False, encoding='utf-8') as f:
            f.write(code)
            f.flush()
            temp_path = f.name

        try:
            analyzer = RubyAnalyzer(temp_path)
            structure = analyzer.get_structure()

            self.assertIn('classes', structure)
            classes = structure['classes']

            # Should extract class
            class_names = [c['name'] for c in classes]
            self.assertIn('Person', class_names)

        finally:
            os.unlink(temp_path)

    def test_complexity_metrics(self):
        """Should calculate complexity metrics."""
        code = '''def complex_method(x, y, z)
  result = 0

  if x > 0
    result += x
  elsif x < 0
    result -= x
  else
    result = 1
  end

  for i in 0..y
    if i % 2 == 0
      result *= i
    else
      result += i
    end
  end

  case z
  when 1
    result += 10
  when 2
    result += 20
  when 3
    result += 30
  else
    result += 100
  end

  result
end
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.rb', delete=False, encoding='utf-8') as f:
            f.write(code)
            f.flush()
            temp_path = f.name

        try:
            analyzer = RubyAnalyzer(temp_path)
            structure = analyzer.get_structure()

            self.assertIn('functions', structure)
            functions = structure['functions']

            # Should extract method
            func_names = [f['name'] for f in functions]
            self.assertIn('complex_method', func_names)

            # Should have complexity metric
            complex_func = next(f for f in functions if f['name'] == 'complex_method')
            if 'complexity' in complex_func:
                self.assertGreater(complex_func['complexity'], 1)

        finally:
            os.unlink(temp_path)

    def test_singleton_methods(self):
        """Should handle singleton methods."""
        code = '''class MyClass
  def self.singleton_method
    "I'm a singleton"
  end

  class << self
    def another_singleton
      "Another singleton"
    end
  end
end

obj = Object.new
def obj.custom_method
  "Custom method"
end
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.rb', delete=False, encoding='utf-8') as f:
            f.write(code)
            f.flush()
            temp_path = f.name

        try:
            analyzer = RubyAnalyzer(temp_path)
            structure = analyzer.get_structure()

            self.assertIn('functions', structure)
            functions = structure['functions']

            # Should extract some singleton methods
            # Note: Not all singleton method syntaxes may be supported
            func_names = [f['name'] for f in functions]
            self.assertGreater(len(func_names), 0)

        finally:
            os.unlink(temp_path)

    def test_utf8_handling(self):
        """Should handle UTF-8 characters properly."""
        code = '''# -*- coding: utf-8 -*-

class 日本語
  def こんにちは
    "世界" + "🌍"
  end

  def español
    "Hola, ¿cómo estás?"
  end
end

def emoji_test
  "👍 Ruby is awesome! 🚀"
end
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.rb', delete=False, encoding='utf-8') as f:
            f.write(code)
            f.flush()
            temp_path = f.name

        try:
            analyzer = RubyAnalyzer(temp_path)
            structure = analyzer.get_structure()

            # Should not crash on UTF-8
            self.assertIsInstance(structure, dict)
            self.assertIn('functions', structure)

        finally:
            os.unlink(temp_path)

    def test_operators_and_special_methods(self):
        """Should handle operator overloading and special methods."""
        code = '''class Vector
  attr_reader :x, :y

  def initialize(x, y)
    @x = x
    @y = y
  end

  def +(other)
    Vector.new(@x + other.x, @y + other.y)
  end

  def -(other)
    Vector.new(@x - other.x, @y - other.y)
  end

  def ==(other)
    @x == other.x && @y == other.y
  end

  def to_s
    "(#{@x}, #{@y})"
  end
end
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.rb', delete=False, encoding='utf-8') as f:
            f.write(code)
            f.flush()
            temp_path = f.name

        try:
            analyzer = RubyAnalyzer(temp_path)
            structure = analyzer.get_structure()

            self.assertIn('functions', structure)
            functions = structure['functions']

            # Should extract methods including operators
            func_names = [f['name'] for f in functions]
            self.assertIn('initialize', func_names)
            self.assertIn('to_s', func_names)

        finally:
            os.unlink(temp_path)

    def test_begin_rescue_ensure(self):
        """Should handle exception handling."""
        code = '''def risky_operation
  begin
    result = 10 / 0
  rescue ZeroDivisionError => e
    puts "Error: #{e.message}"
    result = nil
  rescue StandardError => e
    puts "Other error: #{e.message}"
    result = -1
  else
    puts "Success"
  ensure
    puts "Cleanup"
  end
  result
end

def raise_error
  raise "Something went wrong"
end
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.rb', delete=False, encoding='utf-8') as f:
            f.write(code)
            f.flush()
            temp_path = f.name

        try:
            analyzer = RubyAnalyzer(temp_path)
            structure = analyzer.get_structure()

            self.assertIn('functions', structure)
            functions = structure['functions']

            # Should extract methods
            func_names = [f['name'] for f in functions]
            self.assertIn('risky_operation', func_names)
            self.assertIn('raise_error', func_names)

        finally:
            os.unlink(temp_path)

    def test_method_parameters(self):
        """Should handle various parameter types."""
        code = '''def required_params(a, b)
  a + b
end

def optional_params(a, b = 10)
  a + b
end

def keyword_args(name:, age:, city: "NYC")
  "#{name}, #{age}, #{city}"
end

def splat_args(*args)
  args.sum
end

def double_splat(**kwargs)
  kwargs.to_s
end

def all_params(a, b = 1, *args, x:, y: 2, **kwargs, &block)
  block.call if block
end
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.rb', delete=False, encoding='utf-8') as f:
            f.write(code)
            f.flush()
            temp_path = f.name

        try:
            analyzer = RubyAnalyzer(temp_path)
            structure = analyzer.get_structure()

            self.assertIn('functions', structure)
            functions = structure['functions']

            # Should extract all methods
            func_names = [f['name'] for f in functions]
            self.assertIn('required_params', func_names)
            self.assertIn('optional_params', func_names)
            self.assertIn('keyword_args', func_names)
            self.assertIn('splat_args', func_names)
            self.assertIn('double_splat', func_names)
            self.assertIn('all_params', func_names)

        finally:
            os.unlink(temp_path)

    def test_paren_less_method_signature_is_empty_not_duplicated_name(self):
        """Ruby methods defined without parens (`def human?` ... `end`) have
        no parameter_list node at all — TreeSitterAnalyzer._get_signature's
        generic fallback used to return the bare first-line text in that
        case, which for a paren-less method is just the name again. Callers
        that concatenate name+signature (display/outline.py's
        _build_item_display) rendered it as a duplicated name like
        `human?human?`. Found via real Discourse source (app/models/user.rb)
        during the BACK-431 tier A real-corpus dogfood audit."""
        code = '''def human?
  true
end

def with_args(a, b)
  a + b
end
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.rb', delete=False, encoding='utf-8') as f:
            f.write(code)
            f.flush()
            temp_path = f.name

        try:
            analyzer = RubyAnalyzer(temp_path)
            structure = analyzer.get_structure()
            functions = {f['name']: f for f in structure['functions']}

            self.assertEqual(functions['human?'].get('signature', ''), '')
            self.assertIn('(a, b)', functions['with_args'].get('signature', ''))
        finally:
            os.unlink(temp_path)

    def test_class_bases_populated(self):
        """BACK-645: `class Dog < Animal` and a scoped superclass must
        populate bases — previously always returned [] for every Ruby class."""
        code = '''class Animal
end

class Dog < Animal
end

class Formatter < ActiveSupport::Logger::SimpleFormatter
end

class Plain
end
'''
        with tempfile.NamedTemporaryFile(mode='w', suffix='.rb', delete=False, encoding='utf-8') as f:
            f.write(code)
            f.flush()
            temp_path = f.name

        try:
            analyzer = RubyAnalyzer(temp_path)
            structure = analyzer.get_structure()
            classes = {c['name']: c for c in structure['classes']}

            self.assertEqual(classes['Animal']['bases'], [])
            self.assertEqual(classes['Dog']['bases'], ['Animal'])
            self.assertEqual(classes['Formatter']['bases'], ['ActiveSupport::Logger::SimpleFormatter'])
            self.assertEqual(classes['Plain']['bases'], [])
        finally:
            os.unlink(temp_path)


# BACK-1284: tree-sitter-ruby names a statement node and its keyword token
# identically ('while' > 'while'), which double-counted every decision point.
_RUBY_COMPLEXITY_CASES = {
    'if': ("def f(x)\n  if x\n    1\n  end\nend\n", 2),
    'while': ("def f(x)\n  while x\n    x -= 1\n  end\nend\n", 2),
    'until': ("def f(x)\n  until x\n    x = 1\n  end\nend\n", 2),
    'for': ("def f(xs)\n  for i in xs\n    i\n  end\nend\n", 2),
    'rescue': ("def f(x)\n  begin\n    x\n  rescue => e\n    e\n  end\nend\n", 2),
    'if_elsif': ("def f(x)\n  if x\n    1\n  elsif x > 2\n    2\n  end\nend\n", 3),
    'if_and_while': ("def f(x)\n  if x\n    1\n  end\n  while x\n    x -= 1\n  end\nend\n", 3),
}

# The same single-decision function in other languages scores 2 (if_and_while: 3).
_PARITY_SNIPPETS = {
    '.py': "def f(x):\n    if x:\n        pass\n    while x:\n        x -= 1\n",
    '.js': "function f(x) {\n  if (x) { x = 1; }\n  while (x) { x -= 1; }\n}\n",
    '.go': "package p\nfunc f(x int) {\n\tif x > 0 {\n\t\tx = 1\n\t}\n\tfor x > 0 {\n\t\tx--\n\t}\n}\n",
}


def _complexity_of_f(tmp_path, suffix, code):
    from reveal.registry import get_analyzer
    path = tmp_path / f"case{suffix}"
    path.write_text(code, encoding='utf-8')
    structure = get_analyzer(str(path))(str(path)).get_structure()
    return next(f for f in structure['functions'] if f['name'] == 'f')['complexity']


@pytest.mark.parametrize('name', sorted(_RUBY_COMPLEXITY_CASES))
def test_ruby_decision_point_counted_once(tmp_path, monkeypatch, name):
    monkeypatch.setenv('REVEAL_DISK_CACHE', '0')
    code, expected = _RUBY_COMPLEXITY_CASES[name]
    assert _complexity_of_f(tmp_path, '.rb', code) == expected


@pytest.mark.parametrize('suffix', sorted(_PARITY_SNIPPETS))
def test_if_and_while_complexity_matches_ruby(tmp_path, monkeypatch, suffix):
    monkeypatch.setenv('REVEAL_DISK_CACHE', '0')
    ruby = _complexity_of_f(tmp_path, '.rb', _RUBY_COMPLEXITY_CASES['if_and_while'][0])
    assert _complexity_of_f(tmp_path, suffix, _PARITY_SNIPPETS[suffix]) == ruby == 3


if __name__ == '__main__':
    unittest.main()


# BACK-1297: paren-less, receiver-less calls parse as bare identifiers.
def _ruby_calls(tmp_path, source, fn):
    f = tmp_path / "t.rb"
    f.write_text(source)
    structure = RubyAnalyzer(str(f)).get_structure()
    return next(m['calls'] for m in structure['functions'] if m['name'] == fn)


def test_ruby_bare_identifier_is_a_call(tmp_path):
    src = "def helper; 1; end\ndef caller_fn\n  helper\nend\n"
    assert _ruby_calls(tmp_path, src, 'caller_fn') == ['helper']


def test_ruby_locals_params_and_method_names_are_not_calls(tmp_path):
    src = (
        "def f(a, b = 1, *rest, k: 2)\n"
        "  x = a\n  x += b\n  y, z = rest\n"
        "  [1].each { |i| i }\n  x + y + z + k\nend\n"
    )
    assert _ruby_calls(tmp_path, src, 'f') == ['[1].each']


def test_ruby_nested_def_bare_calls_stay_in_own_scope(tmp_path):
    src = "def outer\n  def inner\n    only_inner\n  end\nend\n"
    assert _ruby_calls(tmp_path, src, 'outer') == []


# BACK-1289: switch/case arms counted once, not once for the arm and again for its `case` keyword.
@pytest.mark.parametrize("suffix,src,expected", [
    ('.js', "function f(x){ switch(x){ case 1: a(); break; case 2: b(); break; } }", 3),
    ('.rb', "def f(x)\n  case x\n  when 1 then 1\n  when 2 then 2\n  end\nend\n", 3),
    ('.py', "def f(x):\n  match x:\n    case 1: pass\n    case 2: pass\n", 3),  # arms count, the match container does not
    # Java/C#/Dart arms exist only as a bare `case` token under a switch_label /
    # switch_section / case_builtin parent; removing bare `case` (BACK-1289)
    # scored a 2-case switch 1 until _CASE_TOKEN_PARENTS restored them.
    ('.java', "class A { int f(int x){ switch(x){ case 1: return 1; case 2: return 2; default: return 0; } } }", 3),
    ('.cs', "class A { int F(int x){ switch(x){ case 1: return 1; case 2: return 2; default: return 0; } } }", 3),
    ('.dart', "int f(int x){ switch(x){ case 1: return 1; case 2: return 2; default: return 0; } }", 3),
    # BACK-1298: Go expression/type/select arms count; `default` does not.
    ('.go', "package p\nfunc f(x int) int {\n\tswitch x {\n\tcase 1:\n\t\treturn 1\n\tcase 2:\n\t\treturn 2\n\tdefault:\n\t\treturn 0\n\t}\n}\n", 3),
    ('.go', "package p\nfunc f(v interface{}) int {\n\tswitch v.(type) {\n\tcase int:\n\t\treturn 1\n\tcase string:\n\t\treturn 2\n\t}\n\treturn 0\n}\n", 3),
    ('.go', "package p\nfunc f(c chan int) int {\n\tselect {\n\tcase <-c:\n\t\treturn 1\n\tcase c <- 1:\n\t\treturn 2\n\t}\n\treturn 0\n}\n", 3),
    # BACK-1301: Kotlin `when` / Swift `switch` default arm and the C#/Dart/Java
    # switch-EXPRESSION forms agree with the statement forms (2 arms + default = 3).
    ('.kt', "fun f(x: Int): Int {\n  return when (x) {\n    1 -> 1\n    2 -> 2\n    else -> 0\n  }\n}\n", 3),
    ('.swift', "func f(_ x: Int) -> Int {\n  switch x {\n  case 1: return 1\n  case 2: return 2\n  default: return 0\n  }\n}\n", 3),
    ('.cs', "class A { int F(int x) { return x switch { 1 => 1, 2 => 2, _ => 0 }; } }", 3),
    ('.java', "class A { int f(int x) { return switch (x) { case 1 -> 1; case 2 -> 2; default -> 0; }; } }", 3),
    ('.dart', "int f(int x) { return switch (x) { 1 => 1, 2 => 2, _ => 0 }; }", 3),
])
def test_switch_arms_not_double_counted(tmp_path, suffix, src, expected):
    from reveal.registry import get_analyzer
    f = tmp_path / f"f{suffix}"
    f.write_text(src)
    funcs = get_analyzer(str(f))(str(f)).get_structure()['functions']
    assert funcs[0]['complexity'] == expected


# BACK-1303: the standalone walker (check/review) and the analyzer's merged walk
# share complexity.is_decision; they must never disagree on a function.
@pytest.mark.parametrize("suffix,src", [
    ('.py', "def f(x):\n  if x and x > 1:\n    for i in x:\n      pass\n  return 1 if x else 2\n"),
    ('.rb', "def f(x)\n  case x\n  when 1 then 1\n  when 2 then 2\n  end\n  puts 1 if x\nend\n"),
    ('.js', "function f(x){ switch(x){ case 1: a(); break; case 2: b(); break; } while(x){ x--; } }"),
    ('.java', "class A { int f(int x){ switch(x){ case 1: return 1; case 2: return 2; default: return 0; } } }"),
    ('.kt', "fun f(x: Int): Int {\n  return when (x) {\n    1 -> 1\n    else -> 0\n  }\n}\n"),
    ('.cs', "class A { int F(int x) { return x switch { 1 => 1, _ => 0 }; } }"),
    ('.go', "package p\nfunc f(x int) int {\n\tswitch x {\n\tcase 1:\n\t\treturn 1\n\tdefault:\n\t\treturn 0\n\t}\n}\n"),
])
def test_standalone_and_merged_walkers_agree(tmp_path, suffix, src):
    from reveal.complexity import calculate_complexity_and_depth
    from reveal.core import tree_root
    from reveal.registry import get_analyzer
    f = tmp_path / f"f{suffix}"
    f.write_text(src)
    an = get_analyzer(str(f))(str(f))
    fn = an.get_structure()['functions'][0]
    root = tree_root(an.tree)
    # standalone walker over the whole file == merged walk over the single function
    complexity, depth = calculate_complexity_and_depth(root)
    assert (complexity, depth) == (fn['complexity'], fn['nesting_depth'])


def test_ruby_module_is_outlined_and_extractable_by_name(tmp_path):
    """BACK-1629: `module` was in no class table -- invisible to the outline and to
    `reveal f.rb Outer`, its methods listed as top-level functions."""
    f = tmp_path / 'mod.rb'
    f.write_text('module Outer\n  class Inner\n    def run\n      2\n    end\n  end\n\n'
                 '  def shared\n    3\n  end\nend\n', encoding='utf-8')
    analyzer = RubyAnalyzer(str(f))
    assert [c['name'] for c in analyzer.get_structure()['classes']] == ['Outer', 'Inner']
    import subprocess
    import sys
    for target, first in (('Outer', 'module Outer'), ('Outer.shared', 'def shared')):
        run = subprocess.run([sys.executable, '-m', 'reveal', str(f), target],
                             capture_output=True, text=True, encoding='utf-8', timeout=60)
        assert run.returncode == 0 and first in run.stdout, run.stderr
