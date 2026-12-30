"""Markdown controls bind directly; existing operations keep selection and source ownership."""
import shlex
from typing import Any, Tuple

from ...utils.query_parser import (CliBinding, LegacySpelling, ParamSpec, ParamValueError, QueryParams, peek_query_items,
                                   legacy_slices, required_value)
from ...utils.query_binding import boolean_value
from ...utils.filter_values import ANY, check_filters
from ...utils.query_parser import parse_where_filters


def strings(value: Any) -> list[str]:
    values = [value] if isinstance(value, str) else value
    if not isinstance(values, (list, tuple)) or any(not isinstance(item, str) for item in values):
        raise ValueError('expected strings')
    return [item for item in values if item]


def fields(value: Any) -> list[str]:
    if isinstance(value, str):
        return [item.strip() for item in value.split(',') if item.strip()]
    return strings(value)


def _selector(name: str, view: str):
    """A legacy selector switch (``?link-graph``, ``--lint``) as the view it stands for: true is that view, false is not
    given (the default listing)."""
    def codec(value: Any) -> Any:
        try:
            return view if boolean_value(value) else None
        except ValueError:
            raise ParamValueError(f'{name} must be a valid boolean, got {value!r}: use --view {view}') from None
    return codec


# The answers each control is read by (COMMAND_MODEL "Applicability", BACK-2656): the listing, the aggregate and lint read
# their own controls; every answer reads limit (BACK-2947, BACK-2988).
_LIST, _AGGREGATE, _LINT = 'markdown_query', 'markdown_aggregate', 'markdown_frontmatter_lint'
_BACKLINKS, _LINKS = 'markdown_backlinks', 'markdown_link_graph'
_FILTERED = (_LIST, _AGGREGATE)
WHERE = ParamSpec('where', 'array', 'Frontmatter expressions, ANDed; repeat for multiple constraints',
                  [], strings, ("--where 'status=active'",), role='filter-expression', repeatable=True,
                  cli=CliBinding(('--where',)), open_fields='any front matter key', answers=_FILTERED)
MATCH = ParamSpec('match', 'array', 'Body terms, ANDed; repeat to require multiple terms',
                  [], strings, ('--match guide',), legacy=(LegacySpelling('body-contains', flag='--body-contains'),),
                  uri_codec='percent', repeatable=True, cli=CliBinding(('--match',)), answers=_FILTERED)
VIEW = ParamSpec('view', 'string', 'Answer view: list, links, aggregate or lint', None, str,
                 choices=('list', 'links', 'aggregate', 'lint'), role='operation', cli=CliBinding(('--view',)),
                 legacy=(LegacySpelling('link-graph', codec=_selector('link-graph', 'links'), flag='--link-graph',
                                        flag_value=True),
                         LegacySpelling('lint', codec=_selector('lint', 'lint'), flag='--lint', flag_value=True)))
# aggregate=F is --view aggregate --field F: a legacy word of field that sets the view (ruling Q2-A).
FIELD = ParamSpec('field', 'string', 'Frontmatter field counted by the aggregate view', None,
                  required_value('field', '--field FIELD', str),
                  ('--view aggregate --field status',),
                  legacy=(LegacySpelling('aggregate', codec=lambda raw: raw or None, flag='--aggregate',
                                         sets=(('view', 'aggregate'),)),),  # an empty value states nothing
                  cli=CliBinding(('--field',)), answers=(_AGGREGATE,))
# A backlinks target selects its own answer (COMMAND_MODEL "One answer per request"): beside a view it is two answers.
BACKLINKS = ParamSpec('backlinks', 'string', 'Reverse link target, relative to the scanned directory',
                      None, required_value('backlinks', '--backlinks guide.md'), role='operation', cli=CliBinding(('--backlinks',)), uri_codec='percent')
LINT_FIELDS = ParamSpec('lint-fields', 'array', 'Required frontmatter fields for the lint view', None,
                        required_value('lint-fields', '--lint-fields FIELD[,FIELD]', fields),
                        ('--view lint --lint-fields title,status',), aliases=('lint_fields',),
                        cli=CliBinding(('--lint-fields',)), answers=(_LINT,))
FIELDS = ParamSpec('columns', 'array', 'Additional frontmatter fields displayed as listing columns', None,
                   required_value('columns', '--columns FIELD[,FIELD]', fields),
                   ('--columns status,tags',), legacy=(LegacySpelling('fields'),),
                   cli=CliBinding(('--columns',)), answers=(_LIST,))
# explain is evidence of the body match's ranking: without a match there is nothing to explain (COMMAND_MODEL "Applicability").
EXPLAIN = ParamSpec('explain', 'boolean', 'Include per-term body relevance evidence', False, boolean_value,
                    ('--match guide --explain',), cli=CliBinding(('--explain',), action='store_true'),
                    answers=(_LIST,), requires=('match',))
SORT = ParamSpec('sort', 'string', 'Frontmatter field; prefix - for descending', None, required_value('sort', '--sort FIELD', str),
                 ('--sort=-title',), cli=CliBinding(('--sort',)), answers=(_LIST,))
LIMIT = ParamSpec('limit', 'integer', 'Answer rows: documents, backlinks each way, link-graph nodes, lint issues or aggregated values; 0 = no cap', None, int, ('--limit 1',), minimum=0,
                  zero_policy='no cap', cli=CliBinding(('--limit',)), answers=(_LIST, _BACKLINKS, _LINKS, _LINT, _AGGREGATE))
OFFSET = ParamSpec('offset', 'integer', 'Answer rows skipped after sorting', 0, int, ('--offset 1',), minimum=0,
                   cli=CliBinding(('--offset',)), answers=(_LIST,))
PARAM_SPECS: Tuple[ParamSpec, ...] = (WHERE, MATCH, VIEW, FIELD, BACKLINKS, LINT_FIELDS, FIELDS, EXPLAIN, SORT, LIMIT,
                                      OFFSET)
# --head/--tail/--range sliced this noun's rows: flag-only legacy modifiers, now refused (exit 2) by their
# flag:<noun>.<flag> RETIREMENTS rows; each spec lists the answers it applied to (BACK-2673).
_SLICED = ('markdown_query',)  # the list view; links, lint and aggregate have no rows to slice
PARAM_SPECS = (*PARAM_SPECS, *legacy_slices(head=_SLICED, tail=_SLICED, range=_SLICED))


def selected_view(params: Any, *, apply: bool = False) -> str:
    """The answer a bound request selects: its view (the legacy selectors are its spellings), else a backlinks target,
    else the listing."""
    values = params if apply else dict(peek_query_items(params))
    if values.get('view'):
        return str(values['view'])
    return 'backlinks' if values.get('backlinks') else 'list'


def result_type(params: Any) -> str:
    return {'links': 'markdown_link_graph', 'lint': 'markdown_frontmatter_lint',
            'backlinks': 'markdown_backlinks', 'aggregate': 'markdown_aggregate'}.get(selected_view(params), 'markdown_query')


def filter_state(params: QueryParams) -> list:
    """The where terms as the shared filter parser reads them, one parser for every term (ruling Q6): ``F=V``
    case-insensitive, ``F=*V*`` a glob, a bare ``F`` exists, ``!F`` missing, and the comparison operators."""
    filters = parse_where_filters(WHERE.read(params))
    check_filters(filters, kind_of=lambda field: ANY, help_topic='markdown')
    return filters


def describe_request(params: QueryParams) -> str:
    """Stable request description across transports; never used as an invocation."""
    values = dict(peek_query_items(params))
    parts: list[str] = []
    for spec in PARAM_SPECS:
        if spec.name not in values:
            continue
        value = values[spec.name]
        sequence = value if isinstance(value, list) else [value]
        parts.extend(f'{spec.name}={item}' for item in sequence)
    return '&'.join(parts)


def request_flags(params: Any) -> str:
    """The request as the subcommand's flags, for the text listing's header (COMMAND_MODEL "One spelling": the query
    string is the retired form): each control the request gave, in declaration order, as its first flag; a switch
    bare, a repeatable control once per term, a list control's items joined by commas."""
    values = dict(peek_query_items(params))
    words: list[str] = []
    for spec in PARAM_SPECS:
        value = values.get(spec.name)
        if value is None or spec.cli is None or value is False:
            continue
        flag = spec.cli.flags[0]
        if value is True:
            words.append(flag)
            continue
        items = value if isinstance(value, list) else [value]
        if isinstance(value, list) and not spec.repeatable:
            items = [','.join(str(item) for item in value)] if value else []
        words += [word for item in items for word in (flag, str(item))]
    return shlex.join(words)


def validate_request(params: QueryParams, args=None) -> None:
    values = dict(peek_query_items(params))
    # Which answers read where, match, field and the rest is their declaration's (BACK-2656).
    if selected_view(params) == 'aggregate' and not values.get('field'):
        raise ValueError('--view aggregate requires --field FIELD, the front-matter field to count')
    filter_state(params)
