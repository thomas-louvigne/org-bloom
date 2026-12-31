"""Post-processing applied to Pandoc's HTML output, page by page."""

import itertools
import re
from collections.abc import Callable

from bs4 import BeautifulSoup, NavigableString, Tag

from ..domain.dates import human_date, parse_date
from ..domain.page import PageFormat, SiteConfig
from ..domain.paths import is_image, tag_href

_SECTION_LEVEL_RE = re.compile(r"^level(\d+)$")
_ID = re.compile(r'\bid="([^"]+)"')
_HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}


def postprocess(html: str, fmt: PageFormat, config: SiteConfig) -> str:
    """Run every configured transform on one page's converted HTML."""
    if fmt == "org" and config.org_listify_headings_from is not None:
        if config.org_listify_headings_from == "auto":
            html = auto_listify(html)
        else:
            html = sections_to_lists(html, config.org_listify_headings_from)
    if config.tree_view:
        html = add_collapsible_tree(html)
    if fmt == "org":
        html = org_markup(html, config)
    html = format_timestamps(html, config.lang)
    return add_download_to_asset_links(html)


def org_markup(html: str, config: SiteConfig) -> str:
    """What Pandoc's HTML of an Org text needs, wherever it is shown."""
    return figure_attrs_to_img(link_headline_tags(html, config.tag_pages))


def insert_fragment(html: str, marker: str, fragment: str) -> str:
    """Put `fragment`, converted apart, in place of the paragraph `marker`. Its ids
    already in the page (a headline of the same name, footnotes) are changed."""
    taken = set(_ID.findall(html))
    if clashes := taken.intersection(_ID.findall(fragment)):
        soup = BeautifulSoup(fragment, "html.parser")
        used = taken | {t["id"] for t in soup.select("[id]")}
        for old in clashes:
            new = next(f"{old}-{n}" for n in itertools.count(1) if f"{old}-{n}" not in used)
            used.add(new)
            for tag in soup.find_all(id=old):
                tag["id"] = new
            for link in soup.find_all("a", href=f"#{old}"):
                link["href"] = f"#{new}"
        fragment = str(soup)
    return html.replace(f"<p>{marker}</p>", fragment.strip())


# ── Org-mode tags and timestamps ─────────────────────────────────────────────

# <2026-10-12 Mon>, [2026-10-11 Sun 10:00], <2026-10-12 Mon 10:00-11:30 +1w>…
# Pandoc may wrap the line inside one, hence \s+ between the parts.
_TIMESTAMP = re.compile(
    r"([<\[])(\d{4}-\d{2}-\d{2})"
    r"(?:\s+[^\s\d<>\[\]]+)?"
    r"(?:\s+(\d{1,2}:\d{2})(?:-(\d{1,2}:\d{2}))?)?"
    r"(?:\s+[.+]?\+\d+[hdwmy](?:/\d+[hdwmy])?)?"
    r"(?:\s+--?\d+[hdwmy])?"
    r"([>\]])"
)
_CLOSING = {"<": ">", "[": "]"}


def link_headline_tags(html: str, namesakes: dict[str, str] | None = None) -> str:
    """Turn Pandoc's headline tags (`* Title :a:b:`) into links to the page of
    the same name in `namesakes`, else to their tag page."""
    if 'class="tag"' not in html:
        return html
    soup = BeautifulSoup(html, "html.parser")
    for span in soup.select("span.tag[data-tag-name]"):
        name = span["data-tag-name"]
        link = soup.new_tag("a", attrs={"class": "tag", "href": tag_href(name, namesakes)})
        link.string = name
        span.replace_with(link)
    return str(soup)


def format_timestamps(html: str, lang: str) -> str:
    """Show org timestamps as dates (`<time>`), outside code and preformatted text."""
    if not _TIMESTAMP.search(html.replace("&lt;", "<").replace("&gt;", ">")):
        return html
    soup = BeautifulSoup(html, "html.parser")
    for text in list(soup.find_all(string=_TIMESTAMP)):
        if not isinstance(text, NavigableString) or text.find_parent(["code", "pre", "script", "style"]):
            continue
        parts: list = []
        last = 0
        for m in _TIMESTAMP.finditer(text):
            if _CLOSING[m.group(1)] != m.group(5):
                continue
            date = parse_date(m.group(2))
            if date is None:
                continue
            parts.append(text[last:m.start()])
            parts.append(_time_tag(soup, m, date, lang))
            last = m.end()
        if not parts:
            continue
        parts.append(text[last:])
        for part in parts:
            text.insert_before(part)
        text.extract()
    return str(soup)


def _time_tag(soup: BeautifulSoup, m: re.Match, date, lang: str) -> Tag:
    start, end = m.group(3), m.group(4)
    shown = f"{start}–{end}" if start and end else (start or "")
    css = "timestamp" if m.group(1) == "<" else "timestamp timestamp--inactive"
    attrs = {"class": css, "datetime": f"{date.isoformat()}T{start.zfill(5)}" if start else date.isoformat()}
    tag = soup.new_tag("time", attrs=attrs)
    tag.string = human_date(date, lang, shown)
    return tag


# ── Asset links ──────────────────────────────────────────────────────────────


def add_download_to_asset_links(html: str) -> str:
    """Add download attribute to non-image asset links."""
    def add_download(m: re.Match) -> str:
        tag = m.group(0)
        href_match = re.search(r'href="([^"]*)"', tag)
        if not href_match:
            return tag
        href = href_match.group(1)
        if not href.startswith("assets/") or is_image(href) or "download" in tag:
            return tag
        return tag[:-1] + " download>"

    return re.sub(r"<a\b[^>]*>", add_download, html)


# ── Images ───────────────────────────────────────────────────────────────────


def figure_attrs_to_img(html: str) -> str:
    """Pandoc puts the #+ATTR_HTML of a captioned org image (:width, :alt…) on
    the <figure> instead of its <img>, where a width does nothing. Move them
    onto the image; id and class stay on the figure."""
    if "<figure " not in html:
        return html
    soup = BeautifulSoup(html, "html.parser")
    for figure in soup.find_all("figure"):
        img = figure.find("img")
        if img is None:
            continue
        for name in [n for n in figure.attrs if n not in ("id", "class")]:
            img.attrs.setdefault(name, figure[name])
            del figure[name]
    return str(soup)


# ── Section helpers ──────────────────────────────────────────────────────────


def _section_level(node: object) -> int | None:
    """Return N for a <section class="levelN">, else None."""
    if not isinstance(node, Tag) or node.name != "section":
        return None
    for css_class in node.get("class", []):
        match = _SECTION_LEVEL_RE.match(css_class)
        if match:
            return int(match.group(1))
    return None


def _find_heading(section: Tag) -> Tag | None:
    return section.find(lambda t: isinstance(t, Tag) and t.name in _HEADING_TAGS, recursive=False)


def _heading_as_paragraph(soup: BeautifulSoup, heading: Tag) -> Tag:
    """Move a heading's contents into a fresh <p> (the heading is left empty)."""
    p = soup.new_tag("p")
    for child in list(heading.contents):
        p.append(child.extract())
    return p


# ── Org headings → bullet lists ──────────────────────────────────────────────


def _section_to_li(soup: BeautifulSoup, section: Tag, qualifies: Callable[[object], bool]) -> Tag:
    """Unwrap a heading section into a <li>, recursing into deeper sections first
    so they become nested <ul>s instead of losing their own threading."""
    _sections_to_lists_in(soup, section, qualifies)

    li = soup.new_tag("li")
    if section_id := section.get("id"):
        li["id"] = section_id

    heading = _find_heading(section)
    if heading is not None:
        li.append(_heading_as_paragraph(soup, heading))
        heading.decompose()

    for child in list(section.contents):
        li.append(child.extract())
    return li


def _sections_to_lists_in(soup: BeautifulSoup, container: Tag, qualifies: Callable[[object], bool]) -> None:
    """Replace runs of consecutive heading sections matching `qualifies` among
    `container`'s direct children with a <ul> of <li> items, preserving any
    other content in place."""
    children = list(container.contents)
    i = 0
    while i < len(children):
        if not qualifies(children[i]):
            # Not a qualifying section itself, but one could be nested inside
            # (e.g. a <div> wrapper, or a heading section left as-is).
            if isinstance(children[i], Tag):
                _sections_to_lists_in(soup, children[i], qualifies)
            i += 1
            continue
        # Collect a run of consecutive qualifying sections, tolerating the
        # whitespace-only text nodes Pandoc leaves between sibling tags.
        run = []
        whitespace = []
        j = i
        while j < len(children):
            node = children[j]
            if qualifies(node):
                run.append(node)
                j += 1
            elif isinstance(node, str) and not node.strip():
                whitespace.append(node)
                j += 1
            else:
                break
        ul = soup.new_tag("ul")
        for section in run:
            ul.append(_section_to_li(soup, section, qualifies))
        run[0].insert_before(ul)
        for section in run:
            section.extract()
        for node in whitespace:
            node.extract()
        i = j


def _at_least_level(from_level: int) -> Callable[[object], bool]:
    def qualifies(node: object) -> bool:
        level = _section_level(node)
        return level is not None and level >= from_level

    return qualifies


def sections_to_lists(html: str, from_level: int) -> str:
    """Render org headings (`*` level >= from_level) as plain nested bullet
    lists instead of Pandoc's <section class="levelN"> heading structure, so
    they get the normal tree-view lines like any other nested block rather than
    the separate heading-section tree rules. Driven by the
    `org_listify_headings_from` config, which only applies to org pages."""
    soup = BeautifulSoup(html, "html.parser")
    _sections_to_lists_in(soup, soup, _at_least_level(from_level))
    return str(soup)


def _sections_to_normal_in(soup: BeautifulSoup, container: Tag, level: int) -> None:
    """Unwrap every `level`-heading section under `container` into plain
    <p> text, dropping the heading markup entirely (used when a page has
    only one heading level and there's nothing above it to nest bullets
    under)."""
    for child in list(container.contents):
        if _section_level(child) == level:
            heading = _find_heading(child)
            if heading is not None:
                heading.replace_with(_heading_as_paragraph(soup, heading))
            child.unwrap()
        elif isinstance(child, Tag):
            _sections_to_normal_in(soup, child, level)


def _is_leaf_heading(node: object) -> bool:
    """A heading section is `*`'s "last level" for its own branch when it has
    no nested heading sections of its own — regardless of what depth other
    branches on the page reach. Level 1 never qualifies: it's the page's
    outline root and always stays a real heading (see `auto_listify`)."""
    level = _section_level(node)
    if level is None or level <= 1:
        return False
    return not any(_section_level(child) is not None for child in node.contents)


def auto_listify(html: str) -> str:
    """The `org_listify_headings_from = "auto"` mode: per org page, flatten
    every heading section that has no sub-headings of its own (the deepest
    `*` level reached by that particular branch) into a bullet list, while
    branches with sub-headings keep their own heading real. If the whole
    page only uses one heading level (no nesting anywhere), there's nothing
    for it to nest under, so it's rendered as plain text instead."""
    soup = BeautifulSoup(html, "html.parser")
    levels = {lvl for lvl in (_section_level(t) for t in soup.find_all(True)) if lvl is not None}
    if not levels:
        return html
    if len(levels) == 1:
        _sections_to_normal_in(soup, soup, next(iter(levels)))
    else:
        _sections_to_lists_in(soup, soup, _is_leaf_heading)
    return str(soup)


# ── Collapsible tree view ────────────────────────────────────────────────────


def _wrap_as_details(soup: BeautifulSoup, summary_nodes: list, rest_nodes: list) -> Tag:
    details = soup.new_tag("details")
    details["open"] = ""
    summary = soup.new_tag("summary")
    for node in summary_nodes:
        summary.append(node)
    details.append(summary)
    for node in _group_tree_content(soup, rest_nodes):
        details.append(node)
    return details


def _is_tree_node(node: object) -> bool:
    return isinstance(node, Tag) and (node.name in ("ul", "ol") or _section_level(node) is not None)


def _group_tree_content(soup: BeautifulSoup, nodes: list) -> list:
    """Wrap each run of plain blocks (paragraph, image, code…) that sits
    before a nested list or section in a <div class="tree-content">, so the
    tree view can draw the trunk along it: without a box of its own, the line
    from the parent's marker would stop at the heading and only resume at the
    first child. Blocks after the last child need no trunk and stay as is."""
    grouped, run = [], []
    for node in nodes:
        if not _is_tree_node(node):
            run.append(node)
            continue
        if any(isinstance(n, Tag) or str(n).strip() for n in run):
            wrapper = soup.new_tag("div", attrs={"class": "tree-content"})
            for block in run:
                wrapper.append(block)
            grouped.append(wrapper)
        else:
            grouped.extend(run)
        grouped.append(node)
        run = []
    return grouped + run


def _make_collapsible(soup: BeautifulSoup, node: object) -> None:
    """Wrap any <li> or heading <section> that has nested content into a
    <details><summary> so the tree view can fold/unfold that branch. Leaves
    (no nested content) are left untouched — nothing to collapse."""
    if not isinstance(node, Tag):
        return
    if node.name == "li":
        _make_collapsible_li(soup, node)
    elif _section_level(node) is not None:
        _make_collapsible_section(soup, node)
    else:
        for child in list(node.contents):
            _make_collapsible(soup, child)


def _make_collapsible_li(soup: BeautifulSoup, li: Tag) -> None:
    children = list(li.contents)
    split = next(
        (i for i, c in enumerate(children) if isinstance(c, Tag) and c.name in ("ul", "ol")),
        None,
    )
    if split is None:
        for child in children:
            _make_collapsible(soup, child)
        return
    summary_nodes = [c.extract() for c in children[:split]]
    rest_nodes = [c.extract() for c in children[split:]]
    for node in rest_nodes:
        _make_collapsible(soup, node)
    li.append(_wrap_as_details(soup, summary_nodes, rest_nodes))


def _make_collapsible_section(soup: BeautifulSoup, section: Tag) -> None:
    children = list(section.contents)
    heading_idx = next(
        (i for i, c in enumerate(children) if isinstance(c, Tag) and c.name in _HEADING_TAGS),
        None,
    )
    if heading_idx is None:
        for child in children:
            _make_collapsible(soup, child)
        return
    rest = children[heading_idx + 1 :]
    has_content = any(isinstance(c, Tag) or (isinstance(c, str) and c.strip()) for c in rest)
    if not has_content:
        return
    heading = children[heading_idx].extract()
    rest_nodes = [c.extract() for c in rest]
    for node in rest_nodes:
        _make_collapsible(soup, node)
    section.append(_wrap_as_details(soup, [heading], rest_nodes))


def add_collapsible_tree(html: str) -> str:
    """Wrap every branch of the outline (list items and heading sections that
    have nested content) in a native <details>/<summary>, giving the tree view
    a click-to-collapse button on top of its guide lines."""
    soup = BeautifulSoup(html, "html.parser")
    _make_collapsible(soup, soup)
    return str(soup)
