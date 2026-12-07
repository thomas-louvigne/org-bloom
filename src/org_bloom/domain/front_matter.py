"""The front matter of a Markdown page (YAML between two `---` lines at its
top), read the way Orgamnesia reads it: only `title:`, `tags:` and `aliases:`,
written `[a, b]`, `a, b` or as a `- a` list under the key."""

import re

_FRONT_MATTER = re.compile(r"\A---[ \t]*\n(.*?)^(?:---|\.\.\.)[ \t]*(?:\n|\Z)", re.DOTALL | re.MULTILINE)


def split(content: str) -> tuple[list[str], str]:
    """The lines of the front matter (none when the page has none), and the rest of the page."""
    m = _FRONT_MATTER.match(content)
    return (m.group(1).splitlines(), content[m.end():]) if m else ([], content)


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _value(fields: list[str], key: str) -> tuple[int, str] | None:
    """The line number and value of the top-level `key:`."""
    for n, line in enumerate(fields):
        k, sep, v = line.partition(":")
        if sep and not line.startswith((" ", "\t")) and k.strip().lower() == key:
            return n, v
    return None


def title(content: str) -> str:
    fields, _ = split(content)
    hit = _value(fields, "title")
    return _unquote(hit[1]) if hit else ""


def _list(content: str, keys: tuple[str, ...], spaces: bool) -> list[str]:
    fields, _ = split(content)
    hit = next((h for k in keys if (h := _value(fields, k))), None)
    if hit is None:
        return []
    n, value = hit[0], hit[1].strip()
    if value:
        value = value.removeprefix("[").removesuffix("]")
        words = re.split(r"[,\s]" if spaces else ",", value)
    else:
        words = []
        for line in fields[n + 1:]:
            if line.lstrip().startswith("- "):
                words.append(line.lstrip()[2:])
            elif line.strip():
                break
    return list(dict.fromkeys(w for w in (_unquote(w).strip() for w in words) if w))


def tags(content: str) -> list[str]:
    """`tags:` (or `tag:`), without a leading #."""
    found = (t.removeprefix("#").strip() for t in _list(content, ("tags", "tag"), spaces=True))
    return list(dict.fromkeys(t for t in found if t))


def aliases(content: str) -> list[str]:
    """`aliases:` (or `alias:`); only commas part them, an alias may hold spaces."""
    return _list(content, ("aliases", "alias"), spaces=False)
