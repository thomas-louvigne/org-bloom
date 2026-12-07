"""What Orgamnesia writes in a project: Markdown pages with a front matter,
aliases, folders of pages, [[Page|text]] / [[Page#Headline]] / [text](Page.md)
links, .ogv videos, tags named like a page."""

from pathlib import Path

from org_bloom.adapters.logseq_reader import LogseqReader
from org_bloom.domain import front_matter
from org_bloom.domain.page import Page
from org_bloom.domain.paths import tag_href
from org_bloom.domain.video import is_video_file
from org_bloom.services.html_transforms import link_headline_tags
from org_bloom.services.link_resolver import LinkResolver
from org_bloom.services.site_index import SiteIndex


def _page(title, path="/p/pages/x.org", raw="", aliases=(), fmt="org"):
    from org_bloom.domain.paths import slugify
    return Page(title=title, slug=slugify(title), raw_content=raw, source_path=Path(path),
                format=fmt, is_public=True, aliases=list(aliases))


class TestFrontMatter:
    def test_title_tags_aliases(self):
        text = "---\ntitle: 'Ma page'\ntags: [projet, #idée]\naliases:\n  - Le dragon\n  - Drake\n---\n# Corps\n"
        assert front_matter.title(text) == "Ma page"
        assert front_matter.tags(text) == ["projet", "idée"]
        assert front_matter.aliases(text) == ["Le dragon", "Drake"]
        assert front_matter.split(text)[1] == "# Corps\n"

    def test_comma_forms(self):
        text = "---\ntags: a b, c\naliases: Le dragon, Drake\n---\n"
        assert front_matter.tags(text) == ["a", "b", "c"]
        assert front_matter.aliases(text) == ["Le dragon", "Drake"]

    def test_none(self):
        assert front_matter.split("# Titre\n---\n") == ([], "# Titre\n---\n")
        assert front_matter.title("pas de front matter") == ""


class TestReader:
    def test_markdown_pages_and_aliases(self, tmp_path):
        (tmp_path / "pages" / "Jeux").mkdir(parents=True)
        (tmp_path / "pages" / "Dragon.org").write_text(
            "#+TITLE: Dragon\n#+ALIAS: Le dragon, Drake\n#+alias: Wyrm\n* Texte\n", encoding="utf-8")
        (tmp_path / "pages" / "Jeux" / "Note.md").write_text(
            "---\ntitle: Carnet\ntags: [jeux]\naliases: [Cahier]\n---\nalias:: [[Bloc]]\n# Corps\n", encoding="utf-8")
        pages = {p.title: p for p in LogseqReader(tmp_path, all_public=True, logseq=False).find_all()}
        assert pages["Dragon"].aliases == ["Le dragon", "Drake", "Wyrm"]
        assert pages["Carnet"].format == "md"
        assert pages["Carnet"].tags == ["jeux"]
        assert pages["Carnet"].aliases == ["Cahier", "Bloc"]


class TestIndex:
    def test_alias_and_folder_path(self):
        dragon = _page("Dragon", "/p/pages/Jeux/Quêtes/Dragon.org", aliases=["Drake", "Ver"])
        ver = _page("Ver", "/p/pages/Ver.org")
        index = SiteIndex([dragon, ver], home_slug="")
        assert index.slug("drake") == ("dragon", True)
        assert index.slug("Ver") == ("ver", True)  # its own name wins over an alias
        assert index.slug("Jeux/Quetes/Dragon") == ("dragon", True)
        assert index.slug("Quêtes/Dragon") == ("dragon", True)
        assert index.slug("Autre/Dragon")[1] is False


class TestLinks:
    def _resolver(self, *pages):
        return LinkResolver(list(pages), home_slug="")

    def test_pipe_and_sharp_links(self):
        dragon = _page("Dragon", raw="* Feed it\n")
        out, _ = self._resolver(dragon).preprocess_org("[[Dragon|le dragon]] [[Dragon#Feed it]] [[Dragon#Feed it|nourrir]]")
        assert out == ("[[file:dragon.html][le dragon]] [[file:dragon.html#feed-it][Dragon › Feed it]] "
                       "[[file:dragon.html#feed-it][nourrir]]")

    def test_a_page_named_with_a_sharp_stays_whole(self):
        resolver = self._resolver(_page("Issue #12"))
        out, _ = resolver.preprocess_org("[[Issue #12]]")
        assert out == "[[file:issue-12.html][Issue #12]]"
        assert resolver.broken_links == []

    def test_markdown_page_links_and_images(self, tmp_path):
        (tmp_path / "pages").mkdir()
        (tmp_path / "assets").mkdir()
        (tmp_path / "assets" / "photo.png").write_bytes(b"")
        note = _page("Mon carnet", str(tmp_path / "pages" / "Mon carnet.md"), fmt="md")
        dragon = _page("Dragon", str(tmp_path / "pages" / "Dragon.org"), raw="* Feed it\n")
        resolver = LinkResolver([note, dragon], home_slug="", root=tmp_path)
        out, assets = resolver.preprocess(
            "[a](Mon%20carnet.md) [b](Dragon.org#Feed%20it) [c](https://x.org/a.md) ![p](../assets/photo.png)",
            "md", "Mon carnet", note,
        )
        assert out == "[a](mon-carnet.html) [b](dragon.html#feed-it) [c](https://x.org/a.md) ![p](assets/photo.png)"
        assert assets == ["assets/photo.png"]


def test_ogv_is_a_video():
    assert is_video_file("assets/clip.ogv")


def test_tag_named_like_a_page_leads_to_it():
    assert tag_href("Jeux", {"jeux": "jeux.html"}) == "jeux.html"
    assert tag_href("Autre", {"jeux": "jeux.html"}) == "tag-autre.html"
    html = '<h2>Truc <span class="tag" data-tag-name="Jeux"><span>Jeux</span></span></h2>'
    assert link_headline_tags(html, {"jeux": "jeux.html"}) == '<h2>Truc <a class="tag" href="jeux.html">Jeux</a></h2>'
