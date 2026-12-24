from __future__ import annotations

from urllib.parse import quote_plus

from bot.scraper.client import ScraperClient, normalize_url
from bot.scraper.parser import (
    CategoryPage,
    FinalLink,
    HomeData,
    MovieDetail,
    parse_category,
    parse_home,
    parse_link_page,
    parse_movie_detail,
)


class ScraperFlow:
    """High-level multi-step scraping orchestrator."""

    def __init__(self, client: ScraperClient | None = None) -> None:
        self.client = client or ScraperClient()

    async def get_home_data(self, base_url: str) -> HomeData:
        """Step 1: Fetch and parse homepage (Popular, Latest, Categories)."""
        url = base_url.strip().rstrip("/") + "/"
        html = await self.client.fetch_html(url)
        return parse_home(html, base_url)

    async def get_category_page(self, category_url: str, base_url: str) -> CategoryPage:
        """Step 1b: Fetch and parse a category listing page."""
        url = normalize_url(category_url, base_url)
        html = await self.client.fetch_html(url)
        return parse_category(html, base_url)

    async def search_movies(self, query: str, base_url: str) -> CategoryPage:
        """Search movies by keyword on the target website."""
        base = base_url.strip().rstrip("/")
        url = f"{base}/search.php?search={quote_plus(query.strip())}&cat=All"
        html = await self.client.fetch_html(url)
        return parse_category(html, base_url)

    async def get_movie_detail(self, movie_url: str, base_url: str) -> MovieDetail:
        """Step 2: Fetch and parse a movie's poster, metadata, and download/watch actions."""
        url = normalize_url(movie_url, base_url)
        html = await self.client.fetch_html(url)
        return parse_movie_detail(html, base_url)

    async def get_final_links(self, link_page_url: str) -> list[FinalLink]:
        """Step 3: Fetch and parse final mirror links from an intermediate link page."""
        html = await self.client.fetch_html(link_page_url)
        return parse_link_page(html)

    async def close(self) -> None:
        await self.client.close()
