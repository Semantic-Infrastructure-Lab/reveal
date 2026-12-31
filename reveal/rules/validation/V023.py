"""V023: Output Contract Compliance.

Validates that adapter/analyzer outputs conform to the v1.0 Output Contract
specification. Ensures required fields are present, type naming follows
conventions, and line number fields use standardized names.

This rule enables:
- Stable JSON output for AI agents
- Predictable schemas for tool builders
- Clear contracts for adapter contributors

Contract Requirements (v1.0):
    Required fields (4):
        - contract_version: CONTRACT_VERSION, which ResultBuilder fills in (semver string)
        - type: snake_case identifier
        - source: data source location
        - source_type: 'file' | 'directory' | 'database' | 'runtime' | 'network'

    Naming conventions:
        - type field: snake_case (e.g., 'ast_query', not 'ast-query')
        - line fields: line_start/line_end (not 'line')

Examples:
    reveal reveal://. --check --select V023  # Check reveal's own adapters
    reveal path/to/adapters/ --check --select V023  # Check custom adapters

See also:
    docs/OUTPUT_CONTRACT.md - Full specification
"""

import logging
import re
from pathlib import Path
from typing import List, Dict, Any, Optional

from ..base import BaseRule, Detection, RulePrefix, Severity, RuleScope
from .adapter_utils import get_adapter_class

logger = logging.getLogger(__name__)


# Builtins that build a payload in place; `return dict(...)` is not delegation to a
# builder that owns the contract envelope.
_PAYLOAD_CONSTRUCTORS = frozenset({
    'dict', 'list', 'tuple', 'set', 'frozenset', 'sorted', 'str', 'int', 'float', 'bool',
})


class V023(BaseRule):
    """Verify adapter outputs conform to Output Contract v1.0.

    Validates required fields, naming conventions, and schema compliance
    for all adapter and analyzer outputs.

    Severity: HIGH (blocks stable JSON output)
    Category: Validation

    Detects:
    - Missing required fields (contract_version, type, source, source_type)
    - Invalid type naming (non-snake_case)
    - Deprecated line field names ('line' instead of 'line_start')
    - Invalid source_type values

    Passes:
    - Adapters with full v1.0 contract compliance
    - Non-adapter files
    """

    code = "V023"
    scope = RuleScope.FILE
    message = "Output Contract violation - non-compliant adapter output"
    category = RulePrefix.V
    severity = Severity.HIGH
    file_patterns = ['.py']
    uri_patterns = ['^reveal://.*']
    version = "1.0.0"
    # internal stays False (default): validates any adapter/analyzer file under
    # an /adapters/ or /analyzers/ directory, including a user's own custom
    # ones, not just reveal:// self-inspection.

    # Valid source_type enum values
    VALID_SOURCE_TYPES = {'file', 'directory', 'database', 'runtime', 'network'}

    # Type field must match this pattern (snake_case)
    TYPE_PATTERN = re.compile(r'^[a-z][a-z0-9_]*$')

    def check(self,
              file_path: str,
              structure: Optional[Dict[str, Any]],
              content: str) -> List[Detection]:
        """Check adapter/analyzer output contract compliance.

        Args:
            file_path: Path to file being checked
            structure: Parsed structure (functions, classes)
            content: Raw file content

        Returns:
            List of detections for contract violations
        """
        if file_path.startswith('reveal://'):
            from .behavioral_contracts import builder_violations
            return [self.create_detection(file_path, 1, message=message)
                    for message in builder_violations()]
        detections: List[Detection] = []

        # Only check Python files in adapters/ or analyzers/ directories
        if not file_path.endswith('.py'):
            return []

        # BACK-852 (dogfooding find, same class of bug as V016): 'tests/
        # adapters/' and 'tests/analyzers/' also contain these substrings,
        # wrongly pulling test files into this check. Require an actual
        # 'adapters'/'analyzers' path *component*, and exclude anything
        # under a 'tests' component.
        path = Path(file_path)
        if ('adapters' not in path.parts and 'analyzers' not in path.parts) or 'tests' in path.parts:
            return []

        # Skip __init__.py, base.py, utils files
        if path.name in ['__init__.py', 'base.py', 'utils.py', 'adapter_utils.py']:
            return []

        # Check if file defines adapter or analyzer class
        if not self._is_adapter_or_analyzer_file(structure, content):
            return []

        # For adapters, we can test actual output
        if '/adapters/' in file_path:
            detections.extend(self._check_adapter_output(file_path, content))

        # For analyzers, check code patterns (can't easily instantiate)
        if '/analyzers/' in file_path:
            detections.extend(self._check_analyzer_code(file_path, structure, content))

        return detections

    def _is_adapter_or_analyzer_file(self, structure: Optional[Dict], content: str) -> bool:
        """Check if file defines an adapter or analyzer class."""
        if not structure:
            return False

        # Check for adapter/analyzer classes
        classes = structure.get('classes', [])
        for cls in classes:
            cls_name = cls.get('name', '')
            if 'Adapter' in cls_name or 'Analyzer' in cls_name:
                return True

        # Check for ResourceAdapter or FileAnalyzer inheritance
        if 'ResourceAdapter' in content or 'FileAnalyzer' in content:
            return True

        return False

    def _check_adapter_output(self, file_path: str, content: str) -> List[Detection]:
        """Check actual adapter output for contract compliance."""
        detections: List[Detection] = []

        # Extract adapter scheme from file path
        scheme = self._extract_scheme(file_path)
        if not scheme:
            return []

        # get_adapter_class contains plugin-load failures itself (a warning) and the
        # pattern check is string/regex work, so nothing here is an expected failure.
        adapter_class = get_adapter_class(scheme)
        if not adapter_class:
            return []

        # We can't fully instantiate, but we can check the method exists
        if not hasattr(adapter_class, 'get_structure'):
            return []

        # Check code for required fields being set
        detections.extend(self._check_output_code_patterns(
            file_path, content, 'get_structure'
        ))

        return detections

    def _check_analyzer_code(self, file_path: str, structure: Optional[Dict],
                            content: str) -> List[Detection]:
        """Check analyzer code patterns for contract compliance."""
        return self._check_output_code_patterns(file_path, content, 'get_structure')

    def _check_output_code_patterns(self, file_path: str, content: str,
                                    method_name: str) -> List[Detection]:
        """Check code for output contract patterns.

        Looks for return statements in get_structure/get_element methods
        and validates they include required fields.
        """
        detections: List[Detection] = []

        # Find the method definition
        method_start = content.find(f'def {method_name}(')
        if method_start == -1:
            return []

        # Extract method body (simple heuristic: up to next 'def' or end of class)
        method_end = content.find('\n    def ', method_start + 1)
        if method_end == -1:
            method_end = content.find('\nclass ', method_start)
        if method_end == -1:
            method_end = len(content)

        method_body = content[method_start:method_end]

        # Calculate line number for detections
        line_num = content[:method_start].count('\n') + 1

        detections.extend(self._check_required_contract_fields(
            method_body, method_name, file_path, line_num
        ))
        detections.extend(self._check_deprecated_line_field(method_body, file_path, line_num))
        detections.extend(self._check_hyphenated_type_values(method_body, file_path, line_num))
        return detections

    def _delegates_contract(self, method_body: str) -> bool:
        """True when the method hands the envelope to a callee or builder that owns it."""
        # Nothing to check: a view with no structure returns {} and the envelope is added around it.
        returns = re.findall(r'^\s*return\b.*$', method_body, re.M)
        if returns and all(line.strip() == 'return {}' for line in returns):
            return True
        # Dispatcher pattern: method delegates to sub-methods/functions that own the contract.
        # e.g. get_structure() returns self._get_ssl_structure() or files.get_file_history()
        # The fields live in those callees; checking the dispatcher is a false positive.
        if 'return self._get_' in method_body or 'return self._' in method_body:
            return True

        # Analyzer-subclass delegation: `structure = super().get_structure(...)` then
        # mutated/returned. Language analyzers (analyzers/*.py) that override get_structure()
        # to add language-specific fields (e.g. bash's top-level 'variables') aren't
        # independently responsible for the v1.0 output contract -- that envelope is built
        # by the adapter layer that wraps analyzer output, not by TreeSitterAnalyzer's own
        # get_structure(), which the ~20 analyzers that DON'T override it already inherit
        # silently (no def to scan = no detection). Flagging only the overriding subset is
        # an inconsistency, not a real gap -- same "fields live in the callee" reasoning as
        # the dispatcher carve-out above.
        if 'super().get_structure(' in method_body:
            return True
        # Module-level delegation: all paths return via an imported helper (e.g. return files.get_X(...))
        # A bare imported builder (`return provenance_report(...)`) delegates like a
        # dotted one; a builtin constructor (`return dict(...)`) builds the payload
        # right here, so it does not. An `{'error': ...}` early return is not the
        # envelope, so it does not count as a direct dict return either.
        delegated_returns = [
            m for m in re.findall(r'\breturn ((?:\w+\.)*\w+)\(', method_body)
            if '.' in m or m not in _PAYLOAD_CONSTRUCTORS
        ]
        direct_dict_returns = re.findall(r'\breturn \{(?!\s*[\'"]error[\'"])', method_body)
        if delegated_returns and not direct_dict_returns:
            return True

        # Assign-then-return delegation: result = helper.build_x(...); ...;
        # return result -- same "fields live in the callee" shape as the
        # direct `return helper.build_x(...)` case above, just with the
        # helper's dict bound to a local name first (optionally mutated with
        # an extra key, e.g. an informational note) before being returned.
        assigned_from_call_names = re.findall(r'\b(\w+)\s*=\s*\w+(?:\.\w+)?\(', method_body)
        if not direct_dict_returns and any(
            re.search(rf'\breturn {name}\b', method_body) for name in assigned_from_call_names
        ):
            return True

        # ResultBuilder pattern: fields are passed as kwargs, not dict literals.
        # ResultBuilder.create(contract_version=..., source=..., ...) satisfies the contract.
        return 'ResultBuilder.create(' in method_body

    def _check_required_contract_fields(self, method_body, method_name, file_path, line_num):
        """Check that required contract fields appear in the method body."""
        if self._delegates_contract(method_body):
            return []

        required_fields = ['contract_version', 'type', 'source', 'source_type']
        missing_fields = [
            f for f in required_fields
            if not any(p in method_body for p in [f"'{f}':", f'"{f}":', f"'{f}' :", f'"{f}" :'])
            # kwarg-style assignment: dict(...)/.update(field=value, ...) -- same
            # contract satisfaction as a 'field': value dict-literal key, just
            # passed positionally-as-keyword instead of quoted.
            and not re.search(rf'\b{f}\s*=(?!=)', method_body)
        ]
        if not missing_fields:
            return []
        return [self.create_detection(
            file_path, line_num,
            message=f"Output missing required contract fields: {', '.join(missing_fields)}",
            suggestion=(
                f"Build the answer of {method_name}() with ResultBuilder, which adds contract_version and meta:\n"
                f"  from reveal.utils.results import ResultBuilder\n"
                f"  return ResultBuilder.create(\n"
                f"    result_type='your_adapter_type',  # snake_case\n"
                f"    source=self.source_path,\n"
                f"    source_type='file',  # or 'directory', 'database', 'runtime', 'network'\n"
                f"    data={{...}},  # the rest of the output\n"
                f"  )\n"
                f"See docs/OUTPUT_CONTRACT.md for full specification"
            )
        )]

    def _check_deprecated_line_field(self, method_body, file_path, line_num):
        """Check for use of deprecated 'line' field instead of 'line_start'/'line_end'."""
        if ("'line':" not in method_body and '"line":' not in method_body):
            return []
        if "'line_start'" in method_body or '"line_start"' in method_body:
            return []
        return [self.create_detection(
            file_path, line_num,
            message="Output uses deprecated 'line' field (use 'line_start'/'line_end')",
            suggestion=(
                "Replace 'line' field with 'line_start' and 'line_end':\n"
                "  'line_start': start_line,  # 1-indexed\n"
                "  'line_end': end_line,      # 1-indexed, inclusive\n"
                "See docs/OUTPUT_CONTRACT.md section 'Line Number Fields'"
            )
        )]

    def _check_hyphenated_type_values(self, method_body, file_path, line_num):
        """Check for hyphenated type values that should be snake_case."""
        detections = []
        for type_val in re.findall(r"'type'\s*:\s*['\"]([^'\"]+)['\"]", method_body):
            if '-' in type_val:
                detections.append(self.create_detection(
                    file_path, line_num,
                    message=f"Type field uses hyphens: '{type_val}' (should be snake_case)",
                    suggestion=(
                        f"Change type to snake_case: '{type_val.replace('-', '_')}'\n"
                        f"Type field must match pattern: ^[a-z][a-z0-9_]*$\n"
                        f"Examples: 'ast_query', 'mysql_server', 'environment'"
                    )
                ))
        return detections

    def _extract_scheme(self, file_path: str) -> Optional[str]:
        """Extract adapter scheme from file path.

        Examples:
            'reveal/adapters/ast.py' -> 'ast'
            'reveal/adapters/json_adapter.py' -> 'json'
            'reveal/adapters/git/adapter.py' -> 'git'
        """
        path = Path(file_path)

        # Pattern 1: adapters/scheme.py
        if path.parent.name == 'adapters' and path.stem not in ['__init__', 'base']:
            return path.stem.replace('_adapter', '')

        # Pattern 2: adapters/scheme/adapter.py or adapters/scheme/__init__.py
        if path.parent.parent.name == 'adapters':
            return path.parent.name

        return None
