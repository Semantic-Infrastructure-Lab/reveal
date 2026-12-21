"""TypeScript (.ts) and TypeScript React (.tsx) file analyzers."""

from typing import List
from ..reveal_types import StructureItem
from ..registry import register
from ..treesitter import TreeSitterAnalyzer
from ._js_class_bases import JSClassBasesMixin
from ._js_decorators import JSDecoratorMixin
from ._js_function_values import JSFunctionValueMixin
from ._js_test_callbacks import JSTestCallbackMixin


class _TypeScriptBase(
    JSDecoratorMixin, JSClassBasesMixin, JSFunctionValueMixin, JSTestCallbackMixin, TreeSitterAnalyzer
):
    """Shared extraction for TypeScript (.ts) and TypeScript React (.tsx)."""

    # ── Test callbacks ────────────────────────────────────────────────────
    # Arrow-function-as-const extraction (`const f = () => {}`) lives in the
    # JSFunctionValueMixin (_js_function_values.py) — it's a JS-family
    # grammar shape, not TypeScript-specific.
    # describe()/it() callback extraction (BACK-334/BACK-530) lives in
    # JSTestCallbackMixin (BACK-662: promoted out of this file so plain
    # JavaScript gets the same test-block support — see javascript.py).

    def _extract_functions(self) -> List[StructureItem]:
        funcs = super()._extract_functions()
        funcs.extend(self._extract_test_callbacks())
        return funcs

    # ── TypeScript type declarations ──────────────────────────────────────────
    # Built into the cached structure by the base (BACK-1409); this used to be
    # an uncached get_structure override doing the same walk.
    DECLARATION_CATEGORIES = {
        'interfaces': ('interface_declaration',),
        'types': ('type_alias_declaration',),
        'enums': ('enum_declaration',),
        'namespaces': ('internal_module',),  # `namespace NS {}` (BACK-1410)
    }


@register('.ts', name='TypeScript', icon='')
@register('.mts', name='TypeScript Module', icon='')
@register('.cts', name='TypeScript CommonJS', icon='')
class TypeScriptAnalyzer(_TypeScriptBase):
    """TypeScript (.ts) file analyzer."""
    language = 'typescript'


@register('.tsx', name='TypeScript React', icon='')
class TSXAnalyzer(_TypeScriptBase):
    """TypeScript React (.tsx) file analyzer — uses JSX-aware tree-sitter grammar."""
    language = 'tsx'
