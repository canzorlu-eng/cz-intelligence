"""Social Searcher syntax: "exact phrase", -exclude, OR."""
import re
from dataclasses import dataclass, replace
from itertools import islice, product

from ..i18n import tr

_TOKEN = re.compile(r'(-?)(?:"([^"]+)"|(\S+))')
_PARENS = str.maketrans("()", "  ")


def fold(text: str) -> str:
    """Ignores case and the Turkish i/ı difference. casefold alone does not match 'İ' with 'i'."""
    return text.replace("İ", "i").replace("ı", "i").casefold()


@dataclass(frozen=True)
class Query:
    raw: str
    groups: tuple[tuple[str, ...], ...]  # OR groups joined by AND
    exclude: tuple[str, ...]

    def matches(self, text: str) -> bool:
        low = fold(text)
        return all(any(fold(t) in low for t in g) for g in self.groups) and not self.excluded(text)

    def excluded(self, text: str) -> bool:
        low = fold(text)
        return any(fold(t) in low for t in self.exclude)

    @property
    def first_term(self) -> str:
        return self.groups[0][0]

    @property
    def plain(self) -> str:
        """Plain text for sources without search syntax."""
        return " ".join(g[0] for g in self.groups)

    def variants(self) -> list["Query"]:
        """Splits each alternative into its own query for sources that do not know OR. shortcut: 4 queries at most, raise it if longer OR lists are needed."""
        return [replace(self, groups=tuple((t,) for t in combo)) for combo in islice(product(*self.groups), 4)]


def parse(raw: str) -> Query:
    groups: list[tuple[str, ...]] = []
    exclude: list[str] = []
    join = False
    for minus, phrase, word in _TOKEN.findall(raw.translate(_PARENS)):
        term = phrase or word
        if word == "AND":  # already the default
            continue
        if word == "OR":
            join = bool(groups)
        elif minus:
            exclude.append(term)
            join = False
        elif join:
            groups[-1] = (*groups[-1], term)
            join = False
        else:
            groups.append((term,))
    if not groups:
        raise ValueError(tr("Enter at least one word to search for"))
    return Query(raw.strip(), tuple(groups), tuple(exclude))
