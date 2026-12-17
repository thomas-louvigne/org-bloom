import json
import re
import shutil
import textwrap
from html import unescape
from pathlib import Path
from urllib.parse import quote, urlsplit

from jinja2 import Environment, FileSystemLoader, select_autoescape

from ..domain.dates import human_date
from ..domain.page import Page, SiteConfig, TagEntry
from ..domain.paths import slugify, tag_href
from ..ports.interfaces import SiteWriter
from .themes import DEFAULT_THEME_CSS

_TEMPLATES_DIR = Path(__file__).parent.parent / "templates"
_STATIC_DIR = Path(__file__).parent.parent / "static"
_IMG_SRC = re.compile(r'<img\b[^>]*?\bsrc="([^"]+)"', re.IGNORECASE)
# Content with no readable text, left out of the excerpt.
_NOT_TEXT = re.compile(r"<(script|style|svg|iframe|video|audio|table|pre)\b.*?</\1>", re.IGNORECASE | re.DOTALL)
_INLINE_TAG = re.compile(r"</?(?:a|abbr|b|code|del|em|i|mark|s|small|span|strong|sub|sup|u)\b[^>]*>", re.IGNORECASE)
_DESCRIPTION_LENGTH = 160
# Formats social networks render in link previews (no SVG).
_SHAREABLE_IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".webp"}


def og_image(html: str, config: SiteConfig) -> str:
    """Absolute URL of the image shown when a page is shared: its first
    PNG/JPEG/GIF/WebP image, else [site] og_image, else the logo. Empty
    without base_url, since social networks only follow absolute URLs."""
    page_images = (unescape(src) for src in _IMG_SRC.findall(html or ""))
    src = next(
        (s for s in page_images if Path(urlsplit(s).path).suffix.lower() in _SHAREABLE_IMAGES),
        config.og_image or config.logo,
    )
    if not src or src.startswith(("http://", "https://")):
        return src
    if not config.base_url:
        return ""
    return f"{config.base_url.rstrip('/')}/{quote(src.lstrip('/'))}"


def excerpt(html: str) -> str:
    """The first words of a page, as its description when it has no #+DESCRIPTION.
    Each block (heading, bullet, paragraph) ends like a sentence."""
    text = _INLINE_TAG.sub("", _NOT_TEXT.sub(" ", html or ""))
    blocks = (" ".join(unescape(block).split()) for block in re.split(r"<[^>]+>", text))
    sentences = (b if b[-1] in ".!?…:;," else f"{b}." for b in blocks if re.search(r"\w", b))
    return textwrap.shorten(" ".join(sentences), _DESCRIPTION_LENGTH, placeholder="…")


def public_path(filename: str, config: SiteConfig) -> str:
    """The path of a generated file as declared to search engines and readers."""
    if not config.clean_urls:
        return filename
    return "" if filename == "index.html" else filename.removesuffix(".html")


class StaticWriter(SiteWriter):
    def __init__(self, output_dir: Path, theme_css: Path | None = None) -> None:
        self._output_dir = output_dir
        if output_dir.exists():
            shutil.rmtree(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        self._theme_css = theme_css
        self._env = Environment(
            loader=FileSystemLoader(str(_TEMPLATES_DIR)),
            # Autoescape HTML only; RSS/XML templates handle escaping themselves
            autoescape=select_autoescape(["html", "htm"]),
        )
        self._env.filters["human_date"] = human_date
        self._env.filters["tag_href"] = tag_href
        self._env.filters["public_path"] = public_path
        self._env.globals["og_image"] = og_image
        self._env.globals["excerpt"] = excerpt

    def _page_url(self, page: Page, config: SiteConfig) -> str:
        return "index.html" if page.slug == config.home_slug else page.output_filename

    def _write(self, filename: str, text: str) -> None:
        (self._output_dir / filename).write_text(text, encoding="utf-8")

    def _render(self, template_name: str, filename: str, **context: object) -> None:
        self._write(filename, self._env.get_template(template_name).render(**context))

    def write_page(self, page: Page, config: SiteConfig, is_home: bool = False) -> None:
        filename = "index.html" if is_home else page.output_filename
        self._render("page.html", filename, page=page, config=config, is_home=is_home, canonical_path=filename)

    def write_tag_pages(self, tags: list[TagEntry], pages: list[Page], config: SiteConfig) -> None:
        """One page per tag, listing the pages and headlines that carry it, with
        a link to the page of the same name when there is one."""
        by_name = {slugify(page.title): page for page in pages}
        for tag in tags:
            filename = tag_href(tag.name)
            namesake = by_name.get(slugify(tag.name))
            self._render(
                "tag.html", filename, tag=tag, config=config, canonical_path=filename,
                namesake_url=self._page_url(namesake, config) if namesake else None,
                page_url=lambda page: self._page_url(page, config),
            )

    def write_blog_index(self, journal_pages: list[Page], config: SiteConfig) -> None:
        filename = f"{config.blog_slug}.html"
        self._render("blog.html", filename, journal_pages=journal_pages, config=config, canonical_path=filename)

    def write_rss(self, journal_pages: list[Page], config: SiteConfig) -> None:
        self._render("rss.xml", "feed.xml", journal_pages=journal_pages, config=config)

    def copy_assets(self, asset_paths: list[str], source_dir: Path) -> None:
        """Copy each linked file (path relative to the project) to the same path
        in the site. Paths leading outside the project, note sources (.org, .md)
        and paths that would overwrite a generated file are skipped."""
        root = source_dir.resolve()
        for rel in asset_paths:
            src = (source_dir / rel).resolve()
            if not src.is_file() or not src.is_relative_to(root) or src.suffix in {".org", ".md"}:
                continue
            dest = self._output_dir / src.relative_to(root)
            if dest.exists():
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)

    def write_404(self, config: SiteConfig) -> None:
        self._render("404.html", "404.html", config=config)

    def copy_pages_subdirs(self, pages_dir: Path) -> None:
        if not pages_dir.is_dir():
            return
        for subdir in pages_dir.iterdir():
            if not subdir.is_dir():
                continue
            if subdir.name.startswith(".") or subdir.resolve() == self._output_dir.resolve():
                continue
            suffixes = {f.suffix for f in subdir.rglob("*") if f.is_file()}
            # A folder of notes is never copied as is: its sources would go public.
            if not suffixes & {".html", ".css"} or suffixes & {".org", ".md"}:
                continue
            self._copy_folder(subdir)

    def copy_static_folders(self, folders: list[Path]) -> None:
        for folder in folders:
            if folder.resolve() != self._output_dir.resolve():
                self._copy_folder(folder)

    def copy_landing(self, folder: Path) -> None:
        """Merge `folder` into the site root (its index.html becomes the home
        page), without hidden files. Refuses to overwrite a generated file."""
        if not (folder / "index.html").is_file():
            raise ValueError(f"landing_page has no index.html: {folder}")
        files = [
            f.relative_to(folder) for f in folder.rglob("*")
            if f.is_file() and not any(part.startswith(".") for part in f.relative_to(folder).parts)
        ]
        clashes = sorted(str(rel) for rel in files if (self._output_dir / rel).exists())
        if clashes:
            raise ValueError(f"landing_page files clash with generated site files: {', '.join(clashes)}")
        shutil.copytree(folder, self._output_dir, ignore=shutil.ignore_patterns(".*"), dirs_exist_ok=True)

    def _copy_folder(self, folder: Path) -> None:
        """Copy `folder` as /<its name>/, without hidden files (.git, .DS_Store…)."""
        dest = self._output_dir / folder.name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(folder, dest, ignore=shutil.ignore_patterns(".*"))

    def write_sitemap(self, pages: list[Page], journal_pages: list[Page], config: SiteConfig) -> None:
        if not config.base_url:
            return
        entries = []
        if config.landing_page:
            entries.append({"filename": "index.html", "date": None, "changefreq": "weekly", "priority": "1.0"})
        for page in pages:
            is_home = page.slug == config.home_slug
            entries.append({
                "filename": self._page_url(page, config),
                "date": page.date.isoformat() if page.date else None,
                "changefreq": "weekly",
                "priority": "1.0" if is_home else "0.8",
            })
        for page in journal_pages:
            entries.append({
                "filename": page.output_filename,
                "date": page.date.isoformat() if page.date else None,
                "changefreq": "never",
                "priority": "0.6",
            })

        self._render("sitemap.xml", "sitemap.xml", pages=entries, config=config)

    def write_robots(self, config: SiteConfig) -> None:
        lines = ["User-agent: *", "Allow: /"]
        if config.base_url:
            lines.append(f"Sitemap: {config.base_url}/sitemap.xml")
        self._write("robots.txt", "\n".join(lines) + "\n")

    def write_search_index(self, pages: list[Page], journal_pages: list[Page], config: SiteConfig) -> None:
        entries = [
            {"title": page.title, "url": self._page_url(page, config), "content": _strip_html(page.html_content)}
            for page in [*pages, *journal_pages]
        ]
        self._write("js/search.js", "window.__SEARCH_DATA__ = " + json.dumps(entries, ensure_ascii=False) + ";")

    def write_static_files(self) -> None:
        js_out = self._output_dir / "js"
        js_out.mkdir(parents=True, exist_ok=True)

        css_src = self._theme_css if self._theme_css is not None else DEFAULT_THEME_CSS
        if css_src.exists():
            shutil.copy2(css_src, self._output_dir / "style.css")
        # Theme-independent, so printing gets the same menu-free layout
        # whatever theme (built-in or custom) the site uses.
        shutil.copy2(_STATIC_DIR / "print.css", self._output_dir / "print.css")
        shutil.copy2(_STATIC_DIR / "a11y.css", self._output_dir / "a11y.css")
        shutil.copytree(_STATIC_DIR / "fonts", self._output_dir / "fonts", dirs_exist_ok=True)

        for js_name in ("main.js", "fuse.min.js"):
            js_src = _STATIC_DIR / "js" / js_name
            if js_src.exists():
                shutil.copy2(js_src, js_out / js_name)


def _strip_html(html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", text).strip()
