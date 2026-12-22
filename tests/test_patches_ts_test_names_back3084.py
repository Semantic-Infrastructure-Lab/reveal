"""BACK-3084: `patches` names the innermost TypeScript test whatever its modifier or quote."""
import pytest

from reveal.testability.patches import scan_patches

NAMES = {
    "it('plain'": 'plain', 'it("double"': 'double', 'it(`template`': 'template',
    'it(`has ${x} inside`': 'has ${x} inside', "it('it\\'s one'": "it\\'s one",
    "it.only('only'": 'only', "test.skip('skip'": 'skip', "it.concurrent.only('both'": 'both',
    "it.each([1])('each %s'": 'each %s', "it.each`a\n${1}`('table'": 'table',
}


@pytest.mark.parametrize('call', NAMES)
def test_the_innermost_test_is_named(call, tmp_path):
    (tmp_path / 'a.test.ts').write_text(
        "describe('outer', () => {\n  " + call + ", () => { vi.spyOn(a, 'b') })\n})\n", encoding='utf-8')
    assert [use.test_name for use in scan_patches([tmp_path])] == [NAMES[call]]


def test_a_step_or_hook_is_not_a_test(tmp_path):
    (tmp_path / 'a.test.ts').write_text(
        "describe('outer', () => {\n  test('t', () => { test.step('s', () => { vi.spyOn(a, 'b') }) })\n"
        "  beforeEach(() => { vi.spyOn(a, 'c') })\n})\n", encoding='utf-8')
    assert sorted(use.test_name for use in scan_patches([tmp_path])) == ["outer", "t"]
