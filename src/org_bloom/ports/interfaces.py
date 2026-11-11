from abc import ABC, abstractmethod
from pathlib import Path
from typing import Iterator

from ..domain.page import Page, SiteConfig, TagEntry


class PageRepository(ABC):
    @abstractmethod
    def find_all(self) -> Iterator[Page]:
        ...

    def find_journals(self) -> Iterator[Page]:
        return iter([])


class ContentConverter(ABC):
    @abstractmethod
    def convert(self, content: str, fmt: str) -> str:
        ...


class SiteWriter(ABC):
    @abstractmethod
    def write_page(self, page: Page, config: SiteConfig, is_home: bool = False) -> None:
        ...

    @abstractmethod
    def copy_assets(self, asset_paths: list[str], source_dir: Path) -> None:
        ...

    @abstractmethod
    def write_static_files(self) -> None:
        ...

    @abstractmethod
    def write_tag_pages(self, tags: list[TagEntry], pages: list[Page], config: SiteConfig) -> None:
        ...

    @abstractmethod
    def write_blog_index(self, journal_pages: list[Page], config: SiteConfig) -> None:
        ...

    def write_404(self, config: SiteConfig) -> None:
        ...

    def copy_pages_subdirs(self, pages_dir: Path) -> None:
        ...

    def copy_static_folders(self, folders: list[Path]) -> None:
        ...

    def copy_landing(self, folder: Path) -> None:
        ...

    @abstractmethod
    def write_rss(self, journal_pages: list[Page], config: SiteConfig) -> None:
        ...

    def write_sitemap(self, pages: list[Page], journal_pages: list[Page], config: SiteConfig) -> None:
        ...

    def write_robots(self, config: SiteConfig) -> None:
        ...

    def write_search_index(self, pages: list[Page], journal_pages: list[Page], config: SiteConfig) -> None:
        ...
