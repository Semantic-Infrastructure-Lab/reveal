"""The one list of words for the type of a value, and the word for a value a file holds as text."""

from typing import Any, Collection, List, Optional

# JSON Schema's own words: what reveal json and the outlines of .csv, .ini and .xml files call a value.
_TYPE_WORDS = {dict: 'object', list: 'array', str: 'string', int: 'integer', float: 'number', bool: 'boolean',
               type(None): 'null'}
TYPE_WORDS = tuple(_TYPE_WORDS.values())

_BOOLEAN_TEXTS = frozenset({'true', 'false', 'yes', 'no'})
_COLUMN_SAMPLE = 100


def type_word(value: Any) -> str:
    """The JSON Schema word for a value ``json.load`` gave. A number written with a fraction or an exponent (``1.0``,
    ``1e3``) is a ``number`` whatever its value, so the word follows the file."""
    return _TYPE_WORDS[type(value)]


def _number_word(texts: List[str]) -> Optional[str]:
    """The word of the first number type every text reads as, or None."""
    for read in (int, float):
        try:
            for text in texts:
                read(text)
        except ValueError:
            continue
        return _TYPE_WORDS[read]
    return None


def text_type_word(text: str, booleans: Collection[str] = (), lists: bool = False) -> str:
    """The word for one value written as *text*: *booleans* are the format's own spellings beside true and yes, and
    *lists* says that a comma separates items there. ``1`` is an ``integer``, as in JSON (BACK-3570)."""
    if not text:
        return 'empty'    # no JSON word says this
    if text.lower() in _BOOLEAN_TEXTS or text.lower() in booleans:
        return 'boolean'
    return _number_word([text]) or _TYPE_WORDS[list if lists and ',' in text else str]


def column_type_word(texts: List[str]) -> str:
    """The word for a column of non-blank *texts*, read from the first 100: 0 and 1 are ``integer``, and beside a ``no``
    they say true and false."""
    if not texts:
        return 'unknown'
    sample = texts[:_COLUMN_SAMPLE]
    number = _number_word(sample)
    if number:
        return number
    return 'boolean' if all(text.strip().lower() in _BOOLEAN_TEXTS | {'1', '0', 't', 'f', 'y', 'n'} for text in sample) else 'string'
