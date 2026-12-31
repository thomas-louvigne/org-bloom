"""Includes: a line asking for the text of another page, or of a section of it,
written as org-mode does, `#+INCLUDE: "Page.org::*Headline"`, or as Obsidian
does, `![[Page#Headline]]` (in both formats). The text is written in place
before the links of the page are rewritten."""

import re
from collections.abc import Callable, Iterator
from pathlib import Path

from ..domain import front_matter
from ..domain.org_syntax import block_lines, headline_level, org_section, same_title
from ..domain.page import Page
from .page_syntax import MD_PROPERTIES_BLOCK, SYNTAXES, Syntax
from .site_index import SiteIndex

_ORG_INCLUDE = re.compile(r'^[ \t]*#\+INCLUDE:[ \t]*(?:"([^"]+)"|(\S+))(.*)$', re.IGNORECASE)
_WIKI_INCLUDE = re.compile(r"^[ \t]*!\[\[([^\]\[|]+)(?:\|[^\]\[]*)?\]\][ \t]*$")
# The same within a text: shown as a link, without its "!".
_WIKI_INLINE = re.compile(r"(?<![\w=~`])!(?=\[\[[^\]\[\n]+\]\])")
_ONLY_CONTENTS = re.compile(r":only-contents[ \t]+(?!nil\b)\S", re.IGNORECASE)
_MINLEVEL = re.compile(r":minlevel[ \t]+(\d+)", re.IGNORECASE)
_LINES = re.compile(r":lines\b", re.IGNORECASE)
# `#+INCLUDE: "Page.org" src org`: a block of code, not a part of the page.
_BLOCK_ARGUMENT = re.compile(r"^[ \t]+(?:src|example|export)\b", re.IGNORECASE)
# The keywords at the top of an included page are about that page.
_PAGE_KEYWORD = re.compile(r"^#\+(?!ATTR_|CAPTION|NAME|HEADER|RESULTS|INCLUDE|CALL|MACRO|BEGIN)\w+:", re.IGNORECASE)
_MD_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_MD_HEADING = re.compile(r"^(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
_FILE_SUFFIX = re.compile(r"\.[A-Za-z0-9]{1,8}$")
# Includes inside includes, at most this deep.
_MAX_DEPTH = 5

# The (slug, place) of the texts being included, to stop at a loop.
Seen = frozenset[tuple[str, str]]
# (page, its text to include, what is being included, the level it is under) → what
# stands for that text, in the format of the page including it.
OtherFormat = Callable[[Page, str, Seen, int], str]


def expand_includes(
    content: str, syntax: Syntax, index: SiteIndex, page: Page | None, broken: Callable[[str], None],
    other_format: OtherFormat, seen: Seen | None = None, level: int = 0,
) -> str:
    """Replace each include alone on its line with the text it asks for, its
    headlines moved under the one it is in (`level` when none is above).
    A text of the other format is given to `other_format`, which returns what stands
    for it. What is not found, or not published, is left out and given to `broken`;
    a page including itself becomes a link to it."""
    if seen is None:
        seen = frozenset({(page.slug, "")} if page else ())
    out = []
    for line, code in _lines(content, syntax):
        bare = line.rstrip("\n")
        if code:
            out.append(line)
            continue
        level = _level(bare, syntax) or level
        if (asked := _asked(bare, syntax)) is None:
            out.append(_WIKI_INLINE.sub("", line))
            continue
        name, place, args, by_path = asked
        found = _page(name, by_path, index, page)
        written = f"{name}::{place}" if place else name
        if found is None and not by_path and _FILE_SUFFIX.search(name):
            out.append(line.replace("![[", "[[", 1))  # ![[photo.png]]: an image
            continue
        if found is None or _LINES.search(args):
            broken(written)
            continue
        key = (found.slug, place.lower())
        if key in seen or len(seen) > _MAX_DEPTH:
            out.append(f"[[{found.title}]]\n")
            continue
        text = _part(found, place, bool(_ONLY_CONTENTS.search(args)))
        if text is None:
            broken(written)
            continue
        minlevel = _MINLEVEL.search(args)
        to_level = max(1, int(minlevel.group(1))) if minlevel else level + 1
        own = SYNTAXES[found.format]
        text = _moved(own.clean_embedded(text), to_level, own)
        # Then its own includes, their paths starting from its folder
        if own is syntax:
            text = expand_includes(text, syntax, index, found, broken, other_format, seen | {key}, to_level - 1)
        else:
            text = other_format(found, text, seen | {key}, to_level - 1)
        # Blank lines around: a Markdown heading or a paragraph starts there
        out.append(f"\n{text.strip(chr(10))}\n\n")
    return "".join(out)


def _asked(line: str, syntax: Syntax) -> tuple[str, str, str, bool] | None:
    """What the line includes: the page, the place in it (`*Headline`), the
    options, and whether the page is given by its path. None for another line."""
    if m := _WIKI_INCLUDE.match(line):
        name, sep, place = m.group(1).partition("::")
        if not sep:
            name, sharp, title = name.partition("#")
            place = f"*{title.strip()}" if sharp and title.strip() else ""
        return (name.strip(), place.strip(), "", False) if name.strip() else None
    if syntax.format == "org" and (m := _ORG_INCLUDE.match(line)):
        path, _, place = (m.group(1) or m.group(2)).removeprefix("file:").partition("::")
        # Code, or a file that is no page: left to Pandoc
        if Path(path).suffix.lower() in (".org", ".md") and not _BLOCK_ARGUMENT.match(m.group(3)):
            return path.strip(), place.strip(), m.group(3), True
    return None


def _page(name: str, by_path: bool, index: SiteIndex, page: Page | None) -> Page | None:
    if not by_path:
        return index.page_named(name)
    # By its path, else by its name, as the [[file:…]] links
    return (index.page_at(page.source_path.parent / name) if page else None) or index.page_named(Path(name).stem)


def _part(page: Page, place: str, only_contents: bool) -> str | None:
    """The text of the page, or of its section `place`; None when it isn't there."""
    if page.format == "org":
        if place:
            text = org_section(page.raw_content, place)
        else:
            text = _without_page_keywords(page.raw_content)
    else:
        body = MD_PROPERTIES_BLOCK.sub("", front_matter.split(page.raw_content)[1])
        text = _md_section(body, place.lstrip("*")) if place else body
    if text is not None and place and only_contents:
        text = text.partition("\n")[2]
    return text


def _without_page_keywords(content: str) -> str:
    """The Org page without the keywords (`#+TITLE:`, `#+FILETAGS:`…) above its text."""
    lines = content.splitlines(keepends=True)
    top = next((i for i, line in enumerate(lines) if line.strip() and not _PAGE_KEYWORD.match(line)
                and not re.match(r"[ \t]*:[\w-]+:", line)), len(lines))
    return "".join(line for line in lines[:top] if not _PAGE_KEYWORD.match(line)) + "".join(lines[top:])


def _lines(content: str, syntax: Syntax) -> Iterator[tuple[str, bool]]:
    """Each line, and whether it is in a block of code."""
    if syntax.format == "org":
        yield from block_lines(content)
        return
    fence = ""
    for line in content.splitlines(keepends=True):
        m = _MD_FENCE.match(line)
        yield line, bool(fence or m)
        if m and not fence:
            fence = m.group(1)
        elif m and m.group(1).startswith(fence) and not line.strip().strip(fence[0]):
            fence = ""


def _level(line: str, syntax: Syntax) -> int:
    if syntax.format == "org":
        return headline_level(line)
    m = _MD_HEADING.match(line)
    return len(m.group(1)) if m else 0


def _md_section(content: str, title: str) -> str | None:
    """The heading `title` of a Markdown page and all that is under it."""
    out: list[str] = []
    level = 0
    for line, code in _lines(content, SYNTAXES["md"]):
        m = None if code else _MD_HEADING.match(line.rstrip("\n"))
        if level and m and len(m.group(1)) <= level:
            break
        if not level and m and same_title(m.group(2) or "", title):
            level = len(m.group(1))
        if level:
            out.append(line)
    return "".join(out) if level else None


def _moved(text: str, to_level: int, syntax: Syntax) -> str:
    """The text with its highest headlines at `to_level`, the others following."""
    lines = [(line, 0 if code else _level(line.rstrip("\n"), syntax)) for line, code in _lines(text, syntax)]
    top = min((level for _, level in lines if level), default=0)
    mark, deepest = ("*", 99) if syntax.format == "org" else ("#", 6)
    return "".join(mark * min(deepest, level + to_level - top) + line[level:] if level else line for line, level in lines)
