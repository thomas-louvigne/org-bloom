"""Includes: `#+INCLUDE: "Page.org::*Headline"` and `![[Page#Headline]]`."""

from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from org_bloom.adapters.pandoc_converter import PandocConverter
from org_bloom.domain.page import Page
from org_bloom.services.link_resolver import LinkResolver

RECIPES = """#+TITLE: Recettes
#+FILETAGS: :cuisine:

Intro.
* Pâte brisée [1/2] :base:
:PROPERTIES:
:CUSTOM_ID: pate
:END:
Farine.
** TODO Repos
Une heure.
* Crème
Lait.
* Secret :noexport:
Rien.
"""


def page(name, content, fmt="org", folder="pages"):
    return Page(title=name, slug=name.lower(), raw_content=content, source_path=Path(f"/p/{folder}/{name}.{fmt}"), format=fmt, is_public=True)


def expand(content, *others, fmt="org"):
    source = page("Source", content, fmt)
    resolver = LinkResolver([source, *others], "index")
    return resolver.preprocess(content, fmt, "Source", source)[0], [t for _, t in resolver.broken_links]


ORG = page("Recettes", RECIPES)
MD = page("Notes", "---\ntitle: Notes\n---\nIntro.\n\n# Été ##\nChaud.\n## Mer\nBleue.\n```\n# code\n```\n# Hiver\nFroid.\n", "md")


@pytest.mark.parametrize("line", [
    '#+INCLUDE: "Recettes.org::*pate brisee"', '#+include: "./Recettes.org::#pate"', "![[Recettes#Pâte brisée]]",
    "![[Recettes::*Pâte brisée]]",
])
def test_a_section_goes_under_the_headline_it_is_in(line):
    out, broken = expand(f"* A\n** B\n{line}\nfin\n", ORG)
    assert "*** Pâte brisée [1/2] :base:\n" in out and "\n**** TODO Repos\nUne heure.\n" in out
    assert "Crème" not in out and "INCLUDE" not in out.upper() and out.endswith("fin\n") and not broken


def test_a_whole_page_without_its_keywords():
    out, _ = expand('#+INCLUDE: "Recettes.org"\n', ORG)
    assert out.startswith("\nIntro.\n* Pâte") and "#+TITLE" not in out and "* Crème\nLait." in out
    assert "* Crème\nLait." in expand("![[Recettes]]\n", ORG)[0]


def test_options():
    out, _ = expand('* A\n#+INCLUDE: "Recettes.org::*Pâte brisée" :only-contents t\n', ORG)
    assert "Pâte" not in out and "Farine.\n** TODO Repos" in out
    assert "\n* Crème" in expand('* A\n#+INCLUDE: "Recettes.org::*Crème" :minlevel 1\n', ORG)[0]
    # Not read: nothing rather than more than asked
    out, broken = expand('#+INCLUDE: "Recettes.org" :lines "1-2"\n', ORG)
    assert not out.strip() and broken == ["Recettes.org"]


def test_what_is_not_published_is_reported():
    out, broken = expand('#+INCLUDE: "Recettes.org::*Secret"\n#+INCLUDE: "Privée.org"\n![[Absente#X]]\n', ORG)
    assert not out.strip() and broken == ["Recettes.org::*Secret", "Privée.org", "Absente::*X"]


def test_markdown():
    out, broken = expand("# A\n![[Notes#ete]]\nfin\n", MD, fmt="md")
    assert "\n\n## Été ##\nChaud.\n### Mer\nBleue.\n```\n# code\n```\n\nfin" in out and "Froid" not in out and not broken
    out, _ = expand("![[Notes]]\n", MD, fmt="md")
    assert "title:" not in out and "# Hiver" in out


def test_links_instead():
    # Within a text, code left alone
    assert expand("Voir ![[Recettes]].\n", ORG)[0] == "Voir [[file:recettes.html][Recettes]].\n"
    assert expand("Voir ![[Notes]].\n", MD, fmt="md")[0] == "Voir [Notes](notes.html).\n"
    code = '#+BEGIN_SRC org\n#+INCLUDE: "Recettes.org"\n#+END_SRC\n'
    assert expand(code, ORG)[0] == code
    other = '#+INCLUDE: "a.py" src python\n#+INCLUDE: "Recettes.org" src org\n'
    assert expand(other, ORG)[0] == other
    assert expand("![[photo.png]]\n")[0] == "[[file:assets/photo.png]]\n"


def test_loops_stop_and_paths_start_from_the_included_page():
    a = page("A", '#+INCLUDE: "../Source.org"\n#+INCLUDE: "B.org"\n', folder="pages/sub")
    b = page("B", "Texte B.\n", folder="pages/sub")
    out, broken = expand('Début.\n#+INCLUDE: "sub/A.org"\n', a, b)
    assert out.count("Début.") == 1 and "[[file:source.html][Source]]" in out and "Texte B." in out and not broken


def test_an_include_in_an_included_section_goes_under_it():
    a = page("A", "* Un\n** Deux\n![[Recettes#Crème]]\n")
    assert "\n** Un\n*** Deux\n" in (out := expand("* T\n![[A]]\n", a, ORG)[0]) and "\n**** Crème\n" in out


def html_of(source, *others):
    """The page as a site has it, with the real Pandoc."""
    resolver = LinkResolver([source, *others], "index")
    html, assets = resolver.to_html(source, PandocConverter().convert)
    assert "OrgBloomInclude" not in html
    soup = BeautifulSoup(html, "html.parser")
    ids = [t["id"] for t in soup.select("[id]")]
    assert len(ids) == len(set(ids))
    return soup, assets, [t for _, t in resolver.broken_links]


def test_markdown_in_an_org_page():
    md = page("Notes", "# Été\n**Chaud**[^1] [[Autre]] ![x](photo.png)\n\n| a |\n|---|\n| b |\n\n## Mer\nBleue.\n\n[^1]: Note md\n", "md", "pages/sub")
    source = page("Source", '* A\nun[fn:1]\n#+INCLUDE: "sub/Notes.md::*Été"\nfin\n* Été\n[fn:1] Note org\n')
    soup, assets, broken = html_of(source, md, page("Autre", "x"))
    assert [(h.name, h.text) for h in soup.select("h1,h2,h3")] == [("h1", "A"), ("h2", "Été"), ("h3", "Mer"), ("h1", "Été")]
    assert soup.strong.text == "Chaud" and soup.td.text == "b" and soup.select('a[href="autre.html"]') and assets and not broken
    # Each footnote call leads to its own note
    notes = [soup.find(id=a["href"][1:]).text for a in soup.select("a.footnote-ref")]
    assert "Note org" in notes[0] and "Note md" in notes[1]


def test_org_in_a_markdown_page():
    soup, _, broken = html_of(page("Source", "# A\n\ntexte\n![[Recettes#Pâte brisée]]\nfin\n", "md"), ORG)
    assert [h.name for h in soup.select("h1,h2,h3")] == ["h1", "h2", "h3"] and "Farine." in soup.text and "fin" in soup.text
    assert not broken and "Crème" not in soup.text
    _, _, broken = html_of(page("Source", "![[Recettes#Secret]]\n", "md"), ORG)
    assert broken == ["Recettes::*Secret"]


def test_formats_within_formats():
    md = page("Notes", "# N\n![[Fin]]\n![[Source]]\n", "md")
    soup, _, broken = html_of(page("Source", "* A\n![[Notes]]\n"), md, page("Fin", "* F\n/ici/\n"))
    assert [(h.name, h.text) for h in soup.select("h1,h2,h3")] == [("h1", "A"), ("h2", "N"), ("h3", "F")]
    assert soup.em.text == "ici" and soup.select('a[href="source.html"]') and not broken
