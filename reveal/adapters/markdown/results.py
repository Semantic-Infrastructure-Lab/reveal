"""Result building and processing for markdown adapter."""

import datetime
from pathlib import Path
from typing import Dict, Any, Optional, List, TypedDict
from reveal.reveal_types import CONTRACT_VERSION

from ...utils.query_control import sort_nulls_last
from ...utils.results import ResultBuilder, note_truncation
from ...utils.path_utils import to_posix


class BodySearchAnalysis(TypedDict):
    """Required source decisions, before frontmatter/body selection or paging."""

    candidate_files: int
    analyzed_files: int
    failed_files: int
    discovery_failures: int


def source_analysis(candidate_files: int, failed_files: int, discovery_failures: int) -> BodySearchAnalysis:
    """One source decision per candidate, before filtering or presentation."""
    return {'candidate_files': candidate_files, 'analyzed_files': candidate_files - failed_files,
            'failed_files': failed_files, 'discovery_failures': discovery_failures}


def valid_source_analysis(proof: Any) -> bool:
    keys = ('candidate_files', 'analyzed_files', 'failed_files', 'discovery_failures')
    return (isinstance(proof, dict)
            and all(type(proof.get(key)) is int and proof[key] >= 0 for key in keys)
            and proof['candidate_files'] == proof['analyzed_files'] + proof['failed_files'])


# The counting rules a text answer points to with one "Rules:" line (BACK-2599); the JSON carries them in
# _meta.known_limits, so the text prints one number per word and no inline definitions.
LINK_GRAPH_RULES = (
    'orphans: documents no other document in the tree links to (isolated ones included)',
    'isolated: documents with no links in or out',
    'edges: links to documents in the tree; external URLs, anchors and missing targets are not edges',
)
RANKING_RULES = (
    'ranked best-first by relevance_score: occurrences of the match terms in the body plus 3x those on heading lines; '
    '--sort FIELD orders by a field instead',
)


def build_result_item(
    path: Path,
    frontmatter: Optional[Dict[str, Any]],
    extra_fields: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Build result item dict with path and frontmatter fields.

    Args:
        path: Path to markdown file
        frontmatter: Parsed frontmatter dict (or None)
        extra_fields: Additional frontmatter field names to include in result

    Returns:
        Result item dict
    """
    stat = path.stat()
    result = {
        'path': to_posix(path),
        'relative_path': to_posix(path.relative_to(Path.cwd())
                                 if path.is_relative_to(Path.cwd())
                                 else path),
        'has_frontmatter': frontmatter is not None,
        'mtime': stat.st_mtime,
        'modified': datetime.datetime.fromtimestamp(stat.st_mtime).isoformat(timespec='seconds'),
    }

    # Include key frontmatter fields
    if frontmatter:
        for key in ['title', 'type', 'status', 'tags', 'topics']:
            if key in frontmatter:
                result[key] = frontmatter[key]

        # Include any caller-requested extra fields
        if extra_fields:
            for key in extra_fields:
                if key in frontmatter and key not in result:
                    result[key] = frontmatter[key]
            result['_extra_fields'] = extra_fields

    return result


def sort_value(item: Dict[str, Any], sort_field: str, frontmatter: Optional[Dict[str, Any]] = None) -> Any:
    """The value an item sorts by: the row's field (path, modified, relevance_score, a shown front-matter key), else the
    document's front-matter field; a list by its first element, None when null or missing.

    Args:
        item: Result item dict
        sort_field: Field name to sort by
        frontmatter: The document's front matter (the row shows only some of its keys)

    Returns:
        The sort value, or None (sorts last)
    """
    value = item[sort_field] if sort_field in item else (frontmatter or {}).get(sort_field)
    if isinstance(value, list):
        return str(value[0]) if value else ''
    return value


def unknown_column_warning(columns: Optional[List[str]], items: List[Dict[str, Any]],
                           front_matter_keys: set) -> Optional[Dict[str, Any]]:
    """The warning for ``--columns`` names that neither a row nor any scanned front matter has, or None."""
    if not columns or not items:
        return None
    unknown = [name for name in columns
               if name not in front_matter_keys and not any(name in item for item in items)]
    if not unknown:
        return None
    named = ', '.join(f"'{name}'" for name in unknown)
    return {
        'type': 'unknown_column',
        'fields': unknown,
        'message': (f"column {named} is in no file's front matter, so no row shows it. "
                    f"Available: {', '.join(sorted(sortable_fields(items, front_matter_keys)))}"),
    }


def sortable_fields(items: List[Dict[str, Any]], front_matter_keys: set) -> set:
    """The fields an unknown ``--sort`` suggests: the rows' scalar fields and every front-matter key scanned."""
    return {key for item in items[:200] for key, value in item.items()
            if isinstance(value, (int, float, str)) and not key.startswith('_')} | set(front_matter_keys)


def apply_sorting(results: List[Dict[str, Any]], sort_field: str, sort_descending: bool,
                  front_matter: Optional[Dict[int, Optional[Dict[str, Any]]]] = None) -> List[Dict[str, Any]]:
    """Apply sorting to results. Null and missing values go last in either direction, in
    their source order, as on json:// and ast:// (BACK-2298).

    Args:
        results: List of result items
        sort_field: Field name to sort by (or None)
        sort_descending: Whether to sort descending
        front_matter: Each row's document front matter by ``id(row)``, for a field the row does not show

    Returns:
        Sorted list of results
    """
    if not sort_field:
        return results

    def value(item: Dict[str, Any]) -> Any:
        return sort_value(item, sort_field, (front_matter or {}).get(id(item)))

    try:
        return sort_nulls_last(results, value, sort_descending)
    except TypeError:
        # Values of different types (a YAML number next to a string, a date next to text)
        # cannot be compared. Order them as text, as utils/query_control._apply_sorting does;
        # returning the input order would read as sorted (BACK-1059).
        def text(item: Dict[str, Any]) -> Optional[str]:
            found = value(item)
            return None if found is None else str(found)

        return sort_nulls_last(results, text, sort_descending)


def apply_pagination(results: List[Dict[str, Any]], offset: int, limit: Optional[int]) -> List[Dict[str, Any]]:
    """Apply offset and limit to results.

    Args:
        results: List of result items
        offset: Number of results to skip
        limit: Maximum number of results to return (or None)

    Returns:
        Paginated list of results
    """
    if offset:
        results = results[offset:]
    if limit is not None:
        results = results[:limit]
    return results


def build_response_dict(
    base_path: Path,
    query: str,
    filters: List[Any],
    files: List[Path],
    total_matches: int,
    controlled_results: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """Build response dict with metadata.

    Args:
        base_path: Base path for the query
        query: Query string
        filters: The where terms (QueryFilter objects)
        files: All markdown files found
        total_matches: Total number of matching files
        controlled_results: Filtered, sorted, and paginated results

    Returns:
        Complete response dict
    """
    query_dict: Dict[str, Any] = {}
    for term in filters:
        entry = {'op': term.op, 'value': term.value}
        if term.field in query_dict:
            prev = query_dict[term.field]
            query_dict[term.field] = [*prev, entry] if isinstance(prev, list) else [prev, entry]
        else:
            query_dict[term.field] = entry
    return ResultBuilder.create(
        result_type='markdown_query',
        source=base_path,
        contract_version=CONTRACT_VERSION,
        data={
            'base_path': str(base_path),
            'query': query_dict,
            'filters': [
                {'field': term.field, 'operator': term.op, 'value': term.value}
                for term in filters
            ],
            'total_files': len(files),
            'matched_files': total_matches,
            'results': controlled_results,
        }
    )


def add_truncation_warning(
    response: Dict[str, Any],
    displayed: int,
    total_matches: int
) -> None:
    """Add truncation warning to response if results were limited.

    Args:
        response: Response dict to modify
        displayed: Number of results being displayed
        total_matches: Total number of matching results

    Modifies response in place.
    """
    if displayed < total_matches:
        note_truncation(response, 'results', displayed, total_matches, 'limit')
        response['displayed_results'] = displayed
        response['total_matches'] = total_matches


def add_low_match_rate_hint(
    response: Dict[str, Any],
    total_files: int,
    total_matches: int,
    filters: List[Any]
) -> None:
    """Add a hint when the match rate is very low, suggesting the filter requires front matter.

    Args:
        response: Response dict to modify
        total_files: Total number of files scanned
        total_matches: Number of files that matched
        filters: The where terms (QueryFilter objects)

    Modifies response in place.
    """
    if total_files < 5 or total_matches == 0 or not filters:
        return
    match_rate = total_matches / total_files
    if match_rate < 0.05:
        # Find type= filter if present
        type_filters = [term.value for term in filters if term.field == 'type']
        if type_filters:
            hint = (
                f"Only {total_matches} of {total_files} files matched. "
                f"The 'type' filter matches only files with 'type: {type_filters[0]}' in YAML front matter. "
                f"Files without front matter are excluded. "
                f"See: reveal help://markdown"
            )
        else:
            hint = (
                f"Only {total_matches} of {total_files} files matched. "
                f"Filters apply to YAML front matter fields — files without front matter are excluded. "
                f"See: reveal help://markdown"
            )
        if 'hints' not in response:
            response['hints'] = []
        response['hints'].append({'type': 'low_match_rate', 'message': hint})


def unknown_filter_fields(
    total_matches: int,
    seen_fields: set,
    filters: List[Any],
) -> List[str]:
    """The filter fields of a zero-match result that no scanned file's front matter has: a typo'd field name, not
    a genuine "0 of N files have this value" answer (BACK-1111). The '!' (missing-field) operator is excluded: for
    it, zero matches means the field WAS present everywhere.

    Args:
        total_matches: Number of files that matched
        seen_fields: Union of frontmatter keys observed across scanned files
        filters: The where terms (QueryFilter objects: field/op/value)
    """
    if total_matches != 0:
        return []
    return sorted({term.field for term in filters if term.op != '!' and term.field not in seen_fields})
