from __future__ import annotations

import asyncio
from urllib.parse import quote_plus

from bot.scraper.client import ScraperClient, normalize_url
from bot.scraper.parser import (
    CategoryPage,
    FinalLink,
    HomeData,
    MovieDetail,
    parse_category,
    parse_gdflix_links,
    parse_home,
    parse_link_page,
    parse_movie_detail,
)
from bot.utils.logger import get_logger

logger = get_logger(__name__)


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

    async def _scrape_gdflix(self, url: str) -> list[FinalLink]:
        try:
            html = await asyncio.wait_for(self.client.fetch_html(url), timeout=7.0)
            return parse_gdflix_links(html, url)
        except Exception as exc:
            logger.debug("Deep scrape skipped for %s: %s", url, exc)
            return []

    async def get_premium_final_links(self, link_page_url: str) -> list[FinalLink]:
        """Step 3 (Premium): Scrape mirrors and deep-extract Telegram/direct links first."""
        base_links = await self.get_final_links(link_page_url)
        gdflix_urls = [link.url for link in base_links if "gdflix" in link.url.lower()]

        deep_links: list[FinalLink] = []
        if gdflix_urls:
            results = await asyncio.gather(
                *(self._scrape_gdflix(u) for u in gdflix_urls[:3]),
                return_exceptions=True,
            )
            for res in results:
                if isinstance(res, list):
                    deep_links.extend(res)

        # Prioritize Telegram links, then other deep links, then fallback host links
        telegram_first = [l for l in deep_links if l.label.startswith("🤖")]
        other_deep = [l for l in deep_links if not l.label.startswith("🤖")]

        combined: list[FinalLink] = []
        seen_urls: set[str] = set()
        for item in telegram_first + other_deep + base_links:
            if item.url not in seen_urls:
                seen_urls.add(item.url)
                combined.append(item)
        return combined

    async def close(self) -> None:
        await self.client.close()
