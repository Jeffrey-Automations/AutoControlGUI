"""How the home page and the command palette decide what a search means. No Qt."""
from typing import Iterable, Optional

#: Ranks returned by :func:`match_rank`, best first.
STARTS, IN_TITLE, WORDS_IN_TITLE, ELSEWHERE = range(4)


def match_rank(query: str, title: str, more: Iterable[str] = ()) -> Optional[int]:
    """How well ``query`` fits a feature: lower is better, ``None`` is no match.

    Every word of the query has to occur somewhere, in the title or in
    ``more`` (its description, key, category). A hit in the title outranks one
    in the description, so typing a name leads to the feature of that name.
    """
    wanted, name = query.casefold().strip(), title.casefold()
    words = wanted.split()
    if name.startswith(wanted):
        return STARTS
    if wanted in name:
        return IN_TITLE
    if all(word in name for word in words):
        return WORDS_IN_TITLE
    rest = " ".join([name, *(text.casefold() for text in more)])
    return ELSEWHERE if all(word in rest for word in words) else None


__all__ = ["ELSEWHERE", "IN_TITLE", "STARTS", "WORDS_IN_TITLE", "match_rank"]
