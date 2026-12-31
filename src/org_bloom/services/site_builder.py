import dataclasses
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

from ..domain.page import Page, PageFormat, SiteConfig
from ..domain.paths import slugify, static_site_folders
from ..ports.interfaces import ContentConverter, PageRepository, SiteWriter
from .html_transforms import org_markup, postprocess
from .link_resolver import LinkResolver
from .site_index import SiteIndex
from .tag_index import collect_tags

ProgressCallback = Callable[[str], None]


class SiteBuilder:
    def __init__(
        self,
        reader: PageRepository,
        converter: ContentConverter,
        writer: SiteWriter,
    ) -> None:
        self._reader = reader
        self._converter = converter
        self._writer = writer
        self.broken_links: list[tuple[str, str]] = []
        self.used_assets: list[str] = []
        self.missing_files: list[tuple[str, str]] = []

    def build(
        self,
        config: SiteConfig,
        source_dir: Path,
        on_progress: ProgressCallback | None = None,
    ) -> None:
        pages = [p for p in self._reader.find_all() if p.is_public]
        if not pages:
            raise ValueError("No public pages found in the project directory.")
        journal_pages = list(self._reader.find_journals()) if config.enable_journals else []
        if config.landing_page:
            # The landing owns index.html: no note is the home, links to it get <slug>.html.
            config = dataclasses.replace(config, home_slug="")
        config = dataclasses.replace(config, tag_pages=_tag_pages(pages, journal_pages, config.home_slug))

        self.broken_links = []
        self.missing_files = []
        assets: list[str] = []
        self._convert_pages(pages, pages, config, source_dir, assets, on_progress)
        # Journals may link to regular pages, so they resolve against both sets.
        self._convert_pages(journal_pages, pages + journal_pages, config, source_dir, assets, on_progress)
        self.used_assets = list(dict.fromkeys(assets))

        self._write_site(pages, journal_pages, config, source_dir)

    def _convert_pages(
        self,
        pages: list[Page],
        link_targets: list[Page],
        config: SiteConfig,
        source_dir: Path,
        assets: list[str],
        on_progress: ProgressCallback | None,
    ) -> None:
        if not pages:
            return
        resolver = LinkResolver(
            link_targets,
            config.home_slug,
            root=source_dir,
            static_dirs=[
                folder
                for external_dir in config.external_static_dirs
                for folder in static_site_folders(source_dir / external_dir)
            ],
            html_links=config.external_deps,
            site_host=urlsplit(config.base_url).hostname or "",
        )
        # Each page's pandoc conversion is an independent subprocess call, so
        # threads give a near-linear speedup (the GIL is released while waiting
        # on the subprocess). Results are applied on the main thread, in
        # submission order, to keep on_progress and asset ordering deterministic.
        with ThreadPoolExecutor() as executor:
            futures = [executor.submit(self._convert_page, page, resolver, config) for page in pages]
            for page, future in zip(pages, futures):
                page.html_content = future.result()
                assets.extend(page.asset_filenames)
                if on_progress:
                    on_progress(page.title)
        self.broken_links.extend(resolver.broken_links)
        self.missing_files.extend(resolver.missing_files)

    def _convert_page(self, page: Page, resolver: LinkResolver, config: SiteConfig) -> str:
        def convert(content: str, fmt: PageFormat) -> str:
            html = self._converter.convert(content, fmt)
            # An Org text included in a Markdown page: postprocess() sees only the latter
            return org_markup(html, config) if fmt == "org" and page.format != "org" else html

        html, page.asset_filenames = resolver.to_html(page, convert)
        return postprocess(html, page.format, config)

    def _write_site(
        self,
        pages: list[Page],
        journal_pages: list[Page],
        config: SiteConfig,
        source_dir: Path,
    ) -> None:
        writer = self._writer
        writer.write_static_files()
        writer.write_404(config)

        home = None if config.landing_page else _find_home(pages, config.home_slug)
        for page in pages:
            writer.write_page(page, config, is_home=(page is home))

        if config.enable_journals:
            for page in journal_pages:
                writer.write_page(page, config)
            writer.write_blog_index(journal_pages, config)
            if config.rss and journal_pages:
                writer.write_rss(journal_pages, config)

        writer.write_tag_pages(collect_tags(pages + journal_pages), pages, config)

        writer.copy_assets(self.used_assets, source_dir)

        if config.external_deps:
            writer.copy_pages_subdirs(source_dir / config.pages_directory)
            for external_dir in config.external_static_dirs:
                writer.copy_static_folders(static_site_folders(source_dir / external_dir))

        writer.write_sitemap(pages, journal_pages, config)
        writer.write_robots(config)
        writer.write_search_index(pages, journal_pages, config)

        if config.landing_page:
            # Last, so a clash with any generated file is caught.
            writer.copy_landing(source_dir / config.landing_page)


def _tag_pages(pages: list[Page], journal_pages: list[Page], home_slug: str) -> dict[str, str]:
    """The tags named like a page (its title, file name or an alias), each
    with the URL of that page: a click on the tag opens it, as in Orgamnesia."""
    index = SiteIndex(pages, home_slug)
    found: dict[str, str] = {}
    for tag in collect_tags(pages + journal_pages):
        slug, exists = index.slug(tag.name)
        if exists:
            found[slugify(tag.name)] = index.href(slug)
    return found


def _find_home(pages: list[Page], home_slug: str) -> Page:
    for page in pages:
        if page.slug == home_slug:
            return page
    # Fallback: match against the source filename stem (user may specify the
    # filename slug when the page has a #+TITLE that generates a different slug)
    for page in pages:
        if slugify(page.source_path.stem) == home_slug:
            return page
    return pages[0]
