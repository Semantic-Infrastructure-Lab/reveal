"""Declared AST controls; expressions continue through the existing AST filter parser."""

from dataclasses import replace
from typing import Tuple

from ...errors import RequestValidationError
from ...utils.query_binding import boolean_value, string_value
from ...utils.query_control import current_sort_field
from ...utils.query_parser import (CliBinding, LegacySpelling, ParamSpec, ParamValueError, QueryParams, legacy_slices, where_param,
                                   whole_number, required_value)
from .filtering import KNOWN_FIELDS
from .queries import ALL_OP, echoed_query, field_condition, format_query, parse_query, validate_filter_values

# The element listing (the default answer, and the retired calls view of it): the answer the row controls read. The
# Python-evidence answers (dict-heatmap, dict-schemas, reveal-type) read none of them (COMMAND_MODEL "Applicability").
_LISTING = ('ast_query',)
VIEWS = ('dict-heatmap', 'dict-schemas')


def _legacy_depth(value: object) -> str:
    """Bare ``depth=N`` is the where term on the element's nesting depth (``?depth>4`` folds unchanged and its field word
    depth is noted and spelled nesting_depth)."""
    return 'nesting_depth' if value is True else f'nesting_depth={value}'


# depth is a shared control name (graph hops): bare, it is never a field (rule 8); AST's legacy meaning, the nesting
# depth filter, is a legacy word of where with the same term, identical by construction (rule 16, BACK-2654).
# Retired fields note their row (Q2): calls/callee_of retired to the calls noun (BACK-2066); type is kind and depth is
# nesting_depth, the same filter (Q5, Q10) and the element's JSON key (BACK-3498).
_FIELD_WORDS = (('type', 'kind'), ('depth', 'nesting_depth'))
_RETIRED_FIELDS = ('calls', 'callee_of', 'type', 'depth')
# The fields --where and --sort take, as every hint and message lists them.
WHERE_FIELDS = tuple(sorted(KNOWN_FIELDS - set(_RETIRED_FIELDS)))
WHERE = replace(where_param('Filter expressions, ANDed; repeat --where for multiple bounds',
                            ("--where 'lines>10'", "--where 'complexity>=5'"),
                            legacy=(LegacySpelling('depth', codec=_legacy_depth),),
                            open_fields='any element key the analyzer emits (name, complexity, line_count, ...), plus '
                                        'kind, lines, nesting_depth, decorator, param_type, return_type, has_annotations, '
                                        'callers',
                            retired_fields=_RETIRED_FIELDS,
                            field_words=_FIELD_WORDS),
                answers=_LISTING)
KIND = ParamSpec('kind', 'string', 'Element kind (function, method, class, struct, import, interface, ...)',
                 None, required_value('kind', '--kind KIND', string_value), ('--kind function',), legacy=(LegacySpelling('type', flag='--type'),),
                 cli=CliBinding(('--kind',)), answers=_LISTING)


def _sort_field(value: object) -> str:
    """``--sort``'s field, in the words ``--where`` takes: ``depth``, ``type`` and ``callee_of`` are refused in both.
    ``calls`` is retired as a filter alone: the rows hold that list, and sort by it."""
    field = current_sort_field(string_value(value), WHERE)
    if field.removeprefix('-') == 'callee_of':
        raise ParamValueError("sort field 'callee_of' was removed; use reveal calls <path> --callees NAME")
    return field


# calls is a retired value (the within-file call graph retired to the calls noun), declared by its value-keyed entry:
# either spelling is refused by its value row (value:ast.show=calls, value:ast.view=calls), and it has no
# canonical form.
VIEW = ParamSpec('view', 'string', 'Answer view: dict-heatmap or dict-schemas (Python evidence)',
                 None, string_value, choices=VIEWS,
                 legacy=(LegacySpelling('show', flag='--show'), LegacySpelling('show', value='calls')), role='operation',
                 cli=CliBinding(('--view',)))
BUILTINS = ParamSpec('builtins', 'boolean', 'Include builtin calls in each element\'s calls list', False,
                     boolean_value, ('--builtins',), cli=CliBinding(('--builtins',), action='store_true'),
                     answers=_LISTING)
# Names a variable: one with no occurrence in the analyzed Python files is a target that matches nothing (plan rule 9).
REVEAL_TYPE = ParamSpec('reveal-type', 'string', 'Type evidence for a variable (Python only)',
                        None, required_value('reveal-type', '--reveal-type NAME', string_value), aliases=('reveal_type',), uri_codec='raw', role='operation', names='symbol',
                        cli=CliBinding(('--reveal-type',), dest='reveal_type'))
SORT = ParamSpec('sort', 'string', 'Sort field, any that --where takes; prefix - for descending', None,
                 required_value('sort', '--sort FIELD', _sort_field),
                 ('--sort=-lines',), cli=CliBinding(('--sort',)), answers=_LISTING)
LIMIT = ParamSpec('limit', 'integer', 'Answer rows; 0 = no cap (every row, past the 200-result default)', None,
                  whole_number, ('--limit 1',), minimum=0, zero_policy='no cap', cli_flags=(('all', '1000000'),),
                  cli=CliBinding(('--limit',)), answers=_LISTING)
OFFSET = ParamSpec('offset', 'integer', 'Answer rows skipped after sorting', 0, whole_number,
                   ('--offset 1',), minimum=0, cli=CliBinding(('--offset',)), answers=_LISTING)
PARAM_SPECS: Tuple[ParamSpec, ...] = (WHERE, KIND, VIEW, BUILTINS, REVEAL_TYPE, SORT, LIMIT, OFFSET)
# --head/--tail/--range sliced this noun's rows: flag-only legacy modifiers, now refused (exit 2) by their
# flag:<noun>.<flag> RETIREMENTS rows; each spec lists the answers it applied to (BACK-2673).
PARAM_SPECS = (*PARAM_SPECS, *legacy_slices(head=_LISTING, tail=_LISTING, range=_LISTING))


def _and_field(query: dict, field: str, condition: dict) -> None:
    """AND *condition* onto *field*'s conditions in the parsed filter."""
    prior = query.get(field)
    conditions = [] if prior is None else (prior['value'] if prior['op'] == ALL_OP else [prior])
    added = condition['value'] if condition['op'] == ALL_OP else [condition]
    combined = conditions + added
    query[field] = combined[0] if len(combined) == 1 else {'op': ALL_OP, 'value': combined}


def ast_query(params: QueryParams):
    """The filter the analysis evaluates, keyed by the engine's fields: ``kind``, which the engine calls ``type``, and
    ``depth``, the retired word of ``nesting_depth``, join the conditions of the word it reads. A filter that can never
    match is an invalid request."""
    try:
        query = parse_query(WHERE.read(params))
        for word, engine_key in (('kind', 'type'), ('depth', 'nesting_depth')):
            if word in query:
                _and_field(query, engine_key, query.pop(word))
        kind = KIND.read(params)
        if kind is not None:
            _and_field(query, 'type', field_condition('type', '=', kind))
        validate_filter_values(query)
    except RequestValidationError:
        raise
    except ValueError as exc:  # the same invalid request on every transport, the Python URI path included (B8)
        raise RequestValidationError(str(exc)) from exc
    return query


def echo_query(query: dict) -> str:
    """The filter as the answer echoes it, on canonical fields (``kind==function``, ``nesting_depth>4``)."""
    return format_query(query, names=dict(WHERE.field_words))


def canonical_query_dict(query: dict) -> dict:
    """The applied filter dict keyed by canonical field names (OUTPUT_CONTRACT reserves ``query`` as a dict)."""
    names = dict(WHERE.field_words)
    return {names.get(key, key): value for key, value in echoed_query(query).items()}
