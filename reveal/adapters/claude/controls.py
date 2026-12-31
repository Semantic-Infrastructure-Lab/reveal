"""Canonical controls translate to the existing, resource-specific readers."""
from typing import Any, Dict
from ...errors import RequestValidationError
from ...utils.match_terms import empty_term_error
from ...utils.query_binding import PathSelection, reject_selection_conflict
from ...utils.query_parser import ParamSpec
from .resources import _parse_session_identifier, operation_type, NON_SESSION_NAMESPACES

_VIEW_SPEC = ParamSpec('view', 'string', '', None, str, role='operation')


def path_selection(resource: str) -> PathSelection:
    """What a Claude resource path selects on its own, for the shared applicability seam (BACK-2740)."""
    noun = resource.partition('/')[0]
    if resource.rstrip('/') in ('', '.') or noun in NON_SESSION_NAMESPACES:
        # Catalog/history/plans/agents/memory/search allow ?search; view/summary/tail require a session resource.
        return PathSelection(allowed_operations=('search',), label=f'claude://{resource}')
    name, previous = _parse_session_identifier(resource)
    if not name or '/' in name:
        return PathSelection(allowed_operations=('search',), label=f'claude://{resource}')
    return PathSelection(view=previous or None, allowed_operations=('view', 'summary', 'tail', 'search'),
                         label=f'claude://{resource}')


def apply_view(params, resource):
    view = params.pop('view', None)
    if view is None:
        return resource
    reject_selection_conflict((_VIEW_SPEC,), {'view': view}, path_selection(resource))
    name, _ = _parse_session_identifier(resource)
    target = '' if view in ('overview', 'search') else view
    _validate_view_selectors(params, view)
    if view == 'search' and 'match' not in params and 'search' not in params:  # a search with no term (BACK-2736)
        raise empty_term_error('view=search', '--match TEXT')
    # Prefixed whatever the address was: a bare name of no recognized shape followed by a view is no session address.
    return f'session/{name}/{target}' if target else 'session/' + name


def _validate_view_selectors(params, view):
    compatible = {'summary': ('overview',), 'digest': ('digest',), 'timeline': ('timeline',),
                  'errors': ('errors',), 'tokens': ('tokens',), 'tools': ('tools',),
                  'search': ('search',), 'tail': ('messages',)}
    for selector, views in compatible.items():
        if selector in params and view not in views:
            raise RequestValidationError(f'view={view} conflicts with {selector}')


_FULL_TYPES = frozenset(('claude_messages', 'claude_message', 'claude_message_range',
                         'claude_exchanges', 'claude_workflow', 'claude_tool_calls',
                         'claude_assistant_messages',
                         # full lists every session's read receipt, not only the degraded ones (BACK-2927)
                         'claude_cross_session_search', 'claude_file_sessions'))
_RAW_TYPES = frozenset(('claude_messages', 'claude_user_prompts', 'claude_user_messages',
                        'claude_assistant_messages'))
_SUMMARY_TYPES = frozenset(('claude_session_overview', 'claude_analytics'))
LEVELLED_TYPES = _SUMMARY_TYPES | _FULL_TYPES | _RAW_TYPES  # a level the view lacks is the Detail rule's refusal


def apply_detail(params, resource):
    level = params.get('detail')
    if level is None:
        return
    if level == 'normal':
        if any(key in params for key in ('summary', 'full', 'raw')):
            raise RequestValidationError('detail=normal conflicts with a legacy detail control')
        return
    kind = operation_type(resource, params)
    if kind not in LEVELLED_TYPES:
        return  # an answer without detail levels does not read detail: its declared answers refuse it
    if level == 'summary' and kind in _SUMMARY_TYPES:
        if 'raw' in params or 'full' in params:
            raise RequestValidationError('detail=summary conflicts with raw/full')
        params['summary'] = True
    elif level == 'full' and kind in _FULL_TYPES:
        params['full'] = True
    elif level == 'raw' and kind in _RAW_TYPES:
        params.update(raw=True, full=True)
    else:
        raise RequestValidationError(f'detail={level} is not supported by this session view')


def detail_requirement_error(adapter, result):
    if adapter.query_params.get('detail') in ('full', 'raw') and result.get('full') is not True:
        return 'Claude answer missing requested full/raw detail intent'
    return None


def validate_where_scope(params, resource):
    """Each answer that reads where filters its own field: the workflow tool==NAME, the session list session~=TEXT.
    Which answers read where at all is its declaration's (the shared applicability check)."""
    terms = params.get('where')
    if terms is None or operation_type(resource, params) not in ('claude_session_list', 'claude_workflow'):
        return
    field, operator = ('tool', '==') if resource.endswith('/workflow') else ('session', '~=')
    if not all(term.partition(operator)[0].strip() == field and operator in term for term in terms):
        raise RequestValidationError('where supports session~=TEXT on catalog listings or tool==NAME on workflows')


WORKFLOW_WHERE_RULE = 'AND of case-insensitive exact tool-name equalities in existing collapsed workflow rows'
SESSION_WHERE_RULE = 'AND of case-insensitive literal substrings of the session name; not README titles or message content'


def filter_session_names(result: Dict[str, Any], params) -> Dict[str, Any]:
    terms = params.get('where')
    if terms is None:
        return result
    needles = [term.partition('~=')[2].lower() for term in terms]
    rows = [row for row in result['recent_sessions']
            if all(needle in str(row['session']).lower() for needle in needles)]
    result.update(recent_sessions=rows, session_count=len(rows))
    result.setdefault('scope', {}).update(
        where=list(terms), where_rule=SESSION_WHERE_RULE)
    return result


def where_requirement_error(adapter, result):
    terms = adapter.query_params.get('where')
    scope = result.get('scope', {})
    rule = WORKFLOW_WHERE_RULE if adapter.resource.endswith('/workflow') else SESSION_WHERE_RULE
    if terms is not None and (scope.get('where') != terms or scope.get('where_rule') != rule):
        return 'Claude presentation cannot change requested predicate scope'
    return None


def control_requirement_error(adapter, result):
    return (detail_requirement_error(adapter, result) or where_requirement_error(adapter, result)
            or composite_requirement_error(adapter, result) or date_requirement_error(adapter, result))


COMPOSITE_QUERY_RULE = 'Canonical JSON receipt of applied bound filters; independent of transport syntax'


def composite_query_receipt(params):
    """Describe the filters actually applied, including literal API overlays."""
    from ...utils.match_terms import match_terms, term_echo
    values = {name: params[name] for name in ('tools', 'errors', 'contains') if name in params}
    if 'contains' in values:  # the terms as every claude echo shows them (rule 19), under the word --match spells
        values['match'] = term_echo(match_terms(values.pop('contains')))
    return values


def composite_requirement_error(adapter, result):
    if result.get('type') != 'claude_filtered_results':
        return None
    expected = composite_query_receipt(adapter.query_params)
    if result.get('query') != expected or result.get('meta', {}).get('query_rule') != COMPOSITE_QUERY_RULE:
        return 'Claude answer missing the applied composite-filter receipt'
    return None


def validate_display_scope(args, kind):
    if getattr(args, 'with_stats', False) and kind != 'claude_session_list':
        raise RequestValidationError('--with-stats requires a session listing')


def date_requirement_error(adapter, result):
    if result.get('type') != 'claude_session_list':
        return None
    if not (adapter.query_params.get('since') or adapter.query_params.get('until')):
        return None
    observed = getattr(adapter, '_catalog_date_scope', None)
    if not isinstance(observed, dict) or result.get('scope', {}).get('date_window') != observed:
        return 'Claude presentation cannot change the measured catalog date window'
    return None


def apply_match(params, resource):
    from ...utils.match_terms import match_terms
    value = params.get('match')
    params.pop('match', None)
    if value is None:
        return
    terms = match_terms(value)
    target = _match_target(params, resource)
    if target is None:
        return  # no reader on this answer: match's declared answers refuse it before analysis
    for name in ('search', 'contains'):
        if name in params and (name != target or match_terms(params[name]) != terms):
            raise RequestValidationError(f'match conflicts with {name} on this resource')
    # One term reaches its reader as the string it always was; several AND per row of the answer (rule 19).
    params[target] = terms[0] if len(terms) == 1 else terms


def _match_target(params, resource):
    noun, _, suffix = resource.partition('/')
    if noun in ('history', 'memory', 'search', 'sessions') or resource in ('', '.'):
        return 'search'
    if noun in ('plans', 'agents') and not suffix:
        return 'search'
    return _session_match_target(params, resource, noun, suffix)


def _session_match_target(params, resource, noun, suffix):
    """The control match reaches on a session resource, or None where no reader takes it (a view selector, raw role
    records, a sub-view without text rows)."""
    selectors = ('summary', 'digest', 'timeline', 'tokens', 'tail')
    if any(params.get(key) is not None for key in selectors) or 'raw' in params:
        return None
    if 'tools' in params or 'errors' in params:
        return 'contains'
    if resource.endswith('/workflow'):
        return 'match'
    if resource.endswith('/messages'):
        return 'contains'
    if resource.endswith('/errors'):
        params['errors'] = True
        return 'contains'
    if (noun == 'session' and suffix and '/' not in suffix) or '/' not in resource:
        if noun not in ('info', 'settings', 'config', 'hooks', 'plans', 'agents'):
            return 'search'
    return None


# The legacy operations that select a session's answer (role='operation'): rule 17 judges two of them, and a selector
# beside one is a control that operation's answer does not read (its declaration). What stays here is an operation
# on a resource whose path already selects another kind of answer.
SESSION_OPERATIONS = frozenset(('summary', 'tail'))
SEARCH_POPULATIONS = frozenset(('claude_cross_session_search', 'claude_search_results', 'claude_history',
                                'claude_plans', 'claude_agents', 'claude_memory'))


def validate_selectors(params, resource):
    namespace = resource.partition('/')[0]
    if resource.rstrip('/') in ('', '.') or namespace in NON_SESSION_NAMESPACES:
        misplaced = SESSION_OPERATIONS.intersection(params)
        if misplaced:
            raise RequestValidationError('Session selectors require a session resource: ' + ', '.join(sorted(misplaced)))
    if namespace == 'search' and not resource.partition('/')[2].strip() and not params.get('search'):
        raise empty_term_error('search', '--match TEXT')  # the address of a search with no term (BACK-2736)
    if 'search' in params and operation_type(resource, params) not in SEARCH_POPULATIONS:
        raise RequestValidationError('search selector is unsupported on this resource')
