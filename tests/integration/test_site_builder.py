from pathlib import Path
import pytest

from org_bloom.adapters.logseq_reader import LogseqReader
from org_bloom.adapters.pandoc_converter import PandocConverter
from org_bloom.adapters.static_writer import StaticWriter
from org_bloom.domain.page import SHARE_BUTTONS, SiteConfig
from org_bloom.services.site_builder import SiteBuilder


@pytest.fixture
def source_dir(tmp_path):
    pages = tmp_path / "pages"
    pages.mkdir()
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "hero.png").write_bytes(b"\x89PNG\r\n")

    (pages / "Accueil.org").write_text(
        "#+PUBLIC: true\n* Bienvenue\nCeci est la page d'accueil.\n"
        "Voir [[Dragons]] pour plus.\n[[../assets/hero.png]]",
        encoding="utf-8",
    )
    (pages / "Dragons.org").write_text(
        "#+PUBLIC: true\n* Les Dragons\nDescription des dragons.\n",
        encoding="utf-8",
    )
    (pages / "Secret.org").write_text("* Top secret", encoding="utf-8")
    return tmp_path


@pytest.fixture
def output_dir(tmp_path):
    out = tmp_path / "output"
    out.mkdir()
    return out


@pytest.fixture
def config():
    return SiteConfig(
        title="Mon Site",
        social_links={"Twitter": "https://twitter.com/test"},
        home_slug="accueil",
    )


def build(source_dir, output_dir, config):
    builder = SiteBuilder(
        reader=LogseqReader(source_dir),
        converter=PandocConverter(),
        writer=StaticWriter(output_dir),
    )
    builder.build(config, source_dir)
    return output_dir


class TestSiteBuilder:
    def test_creates_index_html(self, source_dir, output_dir, config):
        build(source_dir, output_dir, config)
        assert (output_dir / "index.html").exists()

    def test_creates_page_html(self, source_dir, output_dir, config):
        build(source_dir, output_dir, config)
        assert (output_dir / "dragons.html").exists()

    def test_private_page_excluded(self, source_dir, output_dir, config):
        build(source_dir, output_dir, config)
        assert not (output_dir / "secret.html").exists()

    def test_creates_style_css(self, source_dir, output_dir, config):
        build(source_dir, output_dir, config)
        assert (output_dir / "style.css").exists()

    def test_creates_js_main(self, source_dir, output_dir, config):
        build(source_dir, output_dir, config)
        assert (output_dir / "js" / "main.js").exists()

    def test_creates_print_css_linked_for_print_only(self, source_dir, output_dir, config):
        build(source_dir, output_dir, config)
        assert (output_dir / "print.css").exists()
        html = (output_dir / "dragons.html").read_text(encoding="utf-8")
        assert '<link rel="stylesheet" href="print.css" media="print">' in html

    def test_accessibility_helpers_and_dyslexia_font(self, source_dir, output_dir, config):
        build(source_dir, output_dir, config)
        assert (output_dir / "a11y.css").exists()
        assert (output_dir / "fonts" / "OpenDyslexic-Regular.woff2").exists()
        html = (output_dir / "dragons.html").read_text(encoding="utf-8")
        assert '<link rel="stylesheet" href="a11y.css">' in html
        assert '<a class="skip-link" href="#contenu">' in html
        assert 'id="contenu"' in html
        assert "data-font-toggle" in html

    def test_print_footer_has_site_title_and_address(self, source_dir, output_dir):
        config = SiteConfig(title="Mon Site", home_slug="accueil", base_url="https://exemple.fr")
        build(source_dir, output_dir, config)
        html = (output_dir / "dragons.html").read_text(encoding="utf-8")
        assert '<footer class="print-footer" hidden>' in html
        assert "Mon Site — exemple.fr" in html

    def test_page_has_share_bar_with_print_button(self, source_dir, output_dir, config):
        build(source_dir, output_dir, config)
        html = (output_dir / "dragons.html").read_text(encoding="utf-8")
        assert 'class="share-bar"' in html
        assert "data-share-print" in html
        assert 'data-share-pattern="https://wa.me/?text={text}%20{url}"' in html

    def test_share_links_use_canonical_url_when_base_url_set(self, source_dir, output_dir):
        config = SiteConfig(title="Mon Site", home_slug="accueil", base_url="https://exemple.fr")
        build(source_dir, output_dir, config)
        html = (output_dir / "dragons.html").read_text(encoding="utf-8")
        assert "https://www.facebook.com/sharer/sharer.php?u=https%3A//exemple.fr/dragons.html" in html

    def test_clean_urls_leave_out_html_in_declared_addresses(self, source_dir, output_dir):
        config = SiteConfig(title="Mon Site", home_slug="accueil", base_url="https://exemple.fr", clean_urls=True)
        build(source_dir, output_dir, config)
        html = (output_dir / "dragons.html").read_text(encoding="utf-8")
        assert '<link rel="canonical" href="https://exemple.fr/dragons">' in html
        assert "sharer.php?u=https%3A//exemple.fr/dragons\"" in html
        assert '<link rel="canonical" href="https://exemple.fr/">' in (output_dir / "index.html").read_text(encoding="utf-8")
        sitemap = (output_dir / "sitemap.xml").read_text(encoding="utf-8")
        assert "<loc>https://exemple.fr/</loc>" in sitemap
        assert "<loc>https://exemple.fr/dragons</loc>" in sitemap

    def test_description_is_the_directive_else_the_first_words(self, source_dir, output_dir):
        (source_dir / "pages" / "Ville.org").write_text(
            "#+PUBLIC: true\n#+DESCRIPTION: Écrite à la main\n* Ville\nTexte.\n", encoding="utf-8"
        )
        (source_dir / "pages" / "Vide.org").write_text("#+PUBLIC: true\n", encoding="utf-8")
        build(source_dir, output_dir, SiteConfig(title="Mon Site", home_slug="accueil", description="Le site"))

        def description(name):
            html = (output_dir / name).read_text(encoding="utf-8")
            return html.split('<meta name="description" content="')[1].split('">')[0]

        assert description("dragons.html") == "Les Dragons. Description des dragons."
        assert description("ville.html") == "Écrite à la main"
        assert description("vide.html") == "Le site"

    def test_disabled_share_buttons_are_not_rendered(self, source_dir, output_dir):
        share = dict.fromkeys(SHARE_BUTTONS, True) | {"facebook": False, "print": False}
        config = SiteConfig(title="Mon Site", home_slug="accueil", share=share)
        build(source_dir, output_dir, config)
        html = (output_dir / "dragons.html").read_text(encoding="utf-8")
        assert "facebook.com/sharer" not in html
        assert "data-share-print" not in html
        assert "share-bar__separator" not in html
        assert "wa.me" in html

    def test_random_menu_entry_renders_labelled_random_link(self, source_dir, output_dir):
        menu = [{"label": "Accueil", "slug": "accueil"}, {"label": "Au pif", "random": True}]
        config = SiteConfig(title="Mon Site", home_slug="accueil", menu=menu)
        build(source_dir, output_dir, config)
        html = (output_dir / "dragons.html").read_text(encoding="utf-8")
        assert "data-random-page" in html
        assert "Au pif" in html

    def test_no_random_link_without_random_menu_entry(self, source_dir, output_dir, config):
        build(source_dir, output_dir, config)
        html = (output_dir / "dragons.html").read_text(encoding="utf-8")
        assert "data-random-page" not in html

    def test_tree_view_sets_body_class(self, source_dir, output_dir, config):
        build(source_dir, output_dir, config)
        html = (output_dir / "dragons.html").read_text(encoding="utf-8")
        assert '<body class="tree-view">' in html

    def test_vertical_share_layout_adds_modifier_class(self, source_dir, output_dir):
        config = SiteConfig(title="Mon Site", home_slug="accueil", share_layout="vertical")
        build(source_dir, output_dir, config)
        html = (output_dir / "dragons.html").read_text(encoding="utf-8")
        assert 'class="share-bar share-bar--vertical"' in html

    def test_share_bar_hidden_when_every_button_is_off(self, source_dir, output_dir):
        config = SiteConfig(title="Mon Site", home_slug="accueil", share=dict.fromkeys(SHARE_BUTTONS, False))
        build(source_dir, output_dir, config)
        html = (output_dir / "dragons.html").read_text(encoding="utf-8")
        assert 'class="share-bar"' not in html

    def test_print_only_bar_has_no_share_label(self, source_dir, output_dir):
        share = dict.fromkeys(SHARE_BUTTONS, False) | {"print": True}
        config = SiteConfig(title="Mon Site", home_slug="accueil", share=share)
        build(source_dir, output_dir, config)
        html = (output_dir / "dragons.html").read_text(encoding="utf-8")
        assert "data-share-print" in html
        assert "share-bar__label" not in html

    def test_copies_referenced_asset(self, source_dir, output_dir, config):
        build(source_dir, output_dir, config)
        assert (output_dir / "assets" / "hero.png").exists()

    def test_index_contains_site_title(self, source_dir, output_dir, config):
        build(source_dir, output_dir, config)
        html = (output_dir / "index.html").read_text(encoding="utf-8")
        assert "Mon Site" in html

    def test_index_contains_social_link(self, source_dir, output_dir, config):
        build(source_dir, output_dir, config)
        html = (output_dir / "index.html").read_text(encoding="utf-8")
        assert "https://twitter.com/test" in html

    def test_wiki_link_resolved_in_html(self, source_dir, output_dir, config):
        build(source_dir, output_dir, config)
        html = (output_dir / "index.html").read_text(encoding="utf-8")
        assert "dragons.html" in html

    def test_home_link_in_nav(self, source_dir, output_dir, config):
        build(source_dir, output_dir, config)
        html = (output_dir / "dragons.html").read_text(encoding="utf-8")
        assert 'href="index.html"' in html

    def test_broken_links_empty_when_all_links_resolve(self, source_dir, output_dir, config):
        builder = SiteBuilder(
            reader=LogseqReader(source_dir),
            converter=PandocConverter(),
            writer=StaticWriter(output_dir),
        )
        builder.build(config, source_dir)
        assert builder.broken_links == []

    def test_broken_links_reports_unresolved_page(self, tmp_path):
        pages = tmp_path / "pages"
        pages.mkdir()
        (pages / "Accueil.org").write_text(
            "#+PUBLIC: true\n* Bienvenue\nVoir [[Page Fantome]] pour plus.\n",
            encoding="utf-8",
        )
        out = tmp_path / "out"
        builder = SiteBuilder(
            reader=LogseqReader(tmp_path),
            converter=PandocConverter(),
            writer=StaticWriter(out),
        )
        builder.build(SiteConfig(title="T", home_slug="accueil"), tmp_path / "assets")
        assert builder.broken_links == [("Accueil", "Page Fantome")]

    def test_copies_external_static_dir(self, source_dir, output_dir, tmp_path):
        external = tmp_path / "external"
        (external / "carte").mkdir(parents=True)
        (external / "carte" / "map.svg").write_text("<svg></svg>", encoding="utf-8")

        config = SiteConfig(title="Mon Site", home_slug="accueil", external_static_dirs=[str(external)])
        build(source_dir, output_dir, config)

        assert (output_dir / "carte" / "map.svg").exists()

    def test_copies_an_external_mini_site_as_its_own_folder(self, source_dir, output_dir, tmp_path):
        plan = tmp_path / "repo" / "city-map"
        (plan / "src").mkdir(parents=True)
        (plan / "index.html").write_text("<p>plan</p>", encoding="utf-8")
        (plan / "src" / "scene.js").write_text("", encoding="utf-8")
        (plan / ".git").mkdir()
        (plan / ".git" / "HEAD").write_text("ref", encoding="utf-8")

        config = SiteConfig(title="Mon Site", home_slug="accueil", external_static_dirs=[str(plan)])
        build(source_dir, output_dir, config)

        assert (output_dir / "city-map" / "index.html").exists()
        assert (output_dir / "city-map" / "src" / "scene.js").exists()
        assert not (output_dir / "city-map" / ".git").exists()
        assert not (output_dir / "src").exists()

    def test_landing_page_replaces_the_home_page(self, source_dir, output_dir, tmp_path):
        landing = tmp_path / "landing"
        (landing / "css").mkdir(parents=True)
        (landing / "index.html").write_text("<p>landing</p>", encoding="utf-8")
        (landing / "css" / "style.css").write_text("", encoding="utf-8")
        (landing / ".git").mkdir()

        config = SiteConfig(title="Mon Site", home_slug="accueil", landing_page=str(landing))
        build(source_dir, output_dir, config)

        assert (output_dir / "index.html").read_text(encoding="utf-8") == "<p>landing</p>"
        assert (output_dir / "css" / "style.css").exists()
        assert not (output_dir / ".git").exists()
        assert "Bienvenue" in (output_dir / "accueil.html").read_text(encoding="utf-8")

    def test_logo_in_header_and_as_favicon(self, source_dir, output_dir):
        build(source_dir, output_dir, SiteConfig(title="Mon Site", home_slug="accueil", logo="assets/logo.svg"))

        html = (output_dir / "dragons.html").read_text(encoding="utf-8")
        assert '<img class="site-header__logo" src="assets/logo.svg" alt="">' in html
        assert '<link rel="icon" href="assets/logo.svg">' in html
        assert "fonts.googleapis.com" not in html

    def test_og_image_is_the_page_image_else_the_site_image(self, source_dir, output_dir):
        config = SiteConfig(title="Mon Site", home_slug="accueil", base_url="https://ex.fr", og_image="share.png")
        build(source_dir, output_dir, config)

        accueil = (output_dir / "index.html").read_text(encoding="utf-8")
        dragons = (output_dir / "dragons.html").read_text(encoding="utf-8")
        assert '<meta property="og:image" content="https://ex.fr/assets/hero.png">' in accueil
        assert '<meta property="og:image" content="https://ex.fr/share.png">' in dragons
        assert 'content="summary_large_image"' in dragons

    def test_landing_page_refuses_to_overwrite_site_files(self, source_dir, output_dir, tmp_path):
        landing = tmp_path / "landing"
        landing.mkdir()
        (landing / "index.html").write_text("<p>landing</p>", encoding="utf-8")
        (landing / "404.html").write_text("", encoding="utf-8")

        config = SiteConfig(title="Mon Site", home_slug="accueil", landing_page=str(landing))
        with pytest.raises(ValueError, match="404.html"):
            build(source_dir, output_dir, config)

    def test_external_static_dir_skips_hidden_folders(self, source_dir, output_dir, tmp_path):
        external = tmp_path / "external"
        (external / "carte" / ".git").mkdir(parents=True)
        (external / "carte" / "map.svg").write_text("<svg></svg>", encoding="utf-8")
        (external / ".cache").mkdir()

        config = SiteConfig(title="Mon Site", home_slug="accueil", external_static_dirs=[str(external)])
        build(source_dir, output_dir, config)

        assert (output_dir / "carte" / "map.svg").exists()
        assert not (output_dir / "carte" / ".git").exists()
        assert not (output_dir / ".cache").exists()

    def test_raises_on_no_public_pages(self, tmp_path):
        pages = tmp_path / "pages"
        pages.mkdir()
        (pages / "Secret.org").write_text("* Private", encoding="utf-8")
        out = tmp_path / "out"
        builder = SiteBuilder(
            reader=LogseqReader(tmp_path),
            converter=PandocConverter(),
            writer=StaticWriter(out),
        )
        with pytest.raises(ValueError, match="No public pages"):
            builder.build(SiteConfig(title="T"), tmp_path / "assets")


class TestYouTubeVideos:
    def test_videos_are_embedded(self, source_dir, output_dir, config):
        (source_dir / "pages" / "Videos.org").write_text(
            "#+PUBLIC: true\n* Vidéos\n"
            "- {{video https://www.youtube.com/watch?v=dQw4w9WgXcQ}}\n"
            "- [[https://youtu.be/dQw4w9WgXcQ?t=90]]\n"
            "- [[https://youtu.be/dQw4w9WgXcQ][en lien]]\n",
            encoding="utf-8",
        )
        (source_dir / "pages" / "Logseq.md").write_text(
            "public:: true\n\n- {{video https://youtu.be/dQw4w9WgXcQ}}\n",
            encoding="utf-8",
        )
        build(source_dir, output_dir, config)
        org = (output_dir / "videos.html").read_text(encoding="utf-8")
        assert org.count('<iframe ') == 2
        assert 'class="video-embed"' in org
        assert 'src="https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?start=90"' in org
        assert '<a href="https://youtu.be/dQw4w9WgXcQ">en lien</a>' in org
        md = (output_dir / "logseq.html").read_text(encoding="utf-8")
        assert md.count('<iframe ') == 1
