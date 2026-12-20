"""BACK-3060: a hint the code prints is a teaching surface; the retired-names ratchet reads module literals too."""
from scripts.check_retired_names import _health_names_a_code_path, code_literals, doc_counts, shipped_code

MODULE = '''"""Docstring: --explain-file is history here."""
FLAG = '--explain-file'


def hint():
    """Prints --language-info in a docstring, which is not a hint."""
    return "Run reveal file.py --explain-file to see how it is analyzed"
'''


def test_a_printed_hint_is_read_and_a_docstring_or_bare_flag_is_not(tmp_path, monkeypatch):
    import scripts.check_retired_names as ratchet
    (tmp_path / 'm.py').write_text(MODULE, encoding='utf-8')
    monkeypatch.setattr(ratchet, 'ROOT', tmp_path)
    text = code_literals('m.py')
    assert text == 'Run reveal file.py --explain-file to see how it is analyzed'
    assert [key for _, key, _ in ratchet.scan(text)] == ['flag:--explain-file']


def test_the_modules_that_define_retired_spellings_are_exempt():
    code = set(shipped_code())
    assert 'reveal/cli/invocation.py' not in code and 'reveal/main.py' not in code
    assert not any(name.startswith('reveal/cli/routing/') for name in code)
    assert 'reveal/introspection.py' in code


def test_no_module_teaches_a_retired_spelling_in_a_hint():
    assert not {name: n for name, n in doc_counts().items() if name.endswith('.py')}


def test_a_health_usage_line_ends_at_its_clause():
    assert not _health_names_a_code_path('Check targets piped on stdin (cat hosts.txt | reveal health --stdin): one report')
    assert not _health_names_a_code_path('name a target: reveal health ssl://example.com, mysql://host or an nginx file')
    assert _health_names_a_code_path('run reveal health src/, then fix it')


def test_the_conformance_caveat_names_the_live_language_page():
    from reveal.capabilities import get_capability
    from reveal.introspection import _conformance_caveat
    from reveal.registry import get_analyzer
    analyzer = get_analyzer('m.ex')
    caveat = _conformance_caveat(analyzer)
    assert get_capability(analyzer) is not None and caveat
    assert 'help://languages/elixir' in caveat and '--language-info' not in caveat
