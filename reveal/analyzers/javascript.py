"""JavaScript file analyzer - tree-sitter based."""

from typing import List
from ..reveal_types import StructureItem
from ..registry import register
from ..treesitter import TreeSitterAnalyzer
from ._js_class_bases import JSClassBasesMixin
from ._js_decorators import JSDecoratorMixin
from ._js_function_values import JSFunctionValueMixin
from ._js_test_callbacks import JSTestCallbackMixin


@register('.js', name='JavaScript', icon='')
@register('.jsx', name='JavaScript React', icon='')
@register('.mjs', name='JavaScript Module', icon='')
@register('.cjs', name='JavaScript CommonJS', icon='')
class JavaScriptAnalyzer(
    JSDecoratorMixin, JSClassBasesMixin, JSFunctionValueMixin, JSTestCallbackMixin, TreeSitterAnalyzer
):
    """JavaScript file analyzer.

    Full JavaScript support via tree-sitter!
    Extracts:
    - Import/export statements
    - Function declarations
    - Class definitions
    - Arrow functions
    - Object methods
    - Jest/Vitest/Jasmine describe()/it()/test() blocks (BACK-662) — see
      JSTestCallbackMixin.

    Works on all platforms (Windows, Linux, macOS).
    """
    language = 'javascript'
    IMPORTS_VIA_EXTRACTOR = True  # BACK-1089

    def _extract_functions(self) -> List[StructureItem]:
        funcs = super()._extract_functions()
        funcs.extend(self._extract_test_callbacks())
        return funcs
