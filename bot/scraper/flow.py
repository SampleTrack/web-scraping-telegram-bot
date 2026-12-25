from __future__ import annotations

import asyncio
import re
from urllib.parse import quote_plus, urlparse, urlunparse

from bot.scraper.client import ScraperClient, normalize_url
from bot.scraper.parser import (
    CategoryPage,
    FinalLink,
    HomeData,
    MovieDetail,
    extract_drivenext_generate_url,
    extract_meta_or_js_redirect,
    parse_category,
    parse_drivenext_links,
    parse_home,
    parse_link_page,
    parse_mirror_page,
    parse_movie_detail,
)
from bot.utils.logger import get_logger

logger = get_logger(__name__)


_SEARCH_NOISE_RE = re.compile(
    r"\b("
    r"send|me|find|search|give|get|show|please|pls|plz|"
    r"movie|movies|film|films|full|download|watch|online|link|links|"
    r"hd|hdrip|web-dl|webdl|hdtc|bluray|480p|720p|1080p|4k|hevc|x264|x265|dual|audio|"
    r"hindi|dubbed|english|urdu|bengali|tamil|telugu|punjabi|marathi|gujarati"
    r")\b",
    re.IGNORECASE,
)


def clean_search_query(raw: str) -> str:
    """Strip conversational filler and quality/format noise so search matches movie titles."""
    cleaned = _SEARCH_NOISE_RE.sub(" ", raw or "")
    cleaned = re.sub(r"[^\w\s\-:]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or (raw or "").strip()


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

    async def search_movies_smart(self, raw_query: str, base_url: str) -> tuple[CategoryPage, str]:
        """Smart search: cleans conversational/quality noise and falls back to broader keywords."""
        cleaned = clean_search_query(raw_query)
        candidates: list[str] = []
        if cleaned:
            candidates.append(cleaned)

        no_year = re.sub(r"\b(19|20)\d{2}\b", " ", cleaned).strip()
        no_year = re.sub(r"\s+", " ", no_year)
        if no_year and no_year not in candidates and len(no_year) >= 2:
            candidates.append(no_year)

        words = [w for w in no_year.split() if len(w) >= 3]
        if len(words) > 1:
            longest = max(words, key=len)
            if longest not in candidates:
                candidates.append(longest)

        last_page = CategoryPage(title=f"Search: {cleaned}")
        for cand in candidates:
            page = await self.search_movies(cand, base_url)
            if page.movies:
                return page, cand
            last_page = page
        return last_page, cleaned

    async def get_movie_detail(self, movie_url: str, base_url: str) -> MovieDetail:
        """Step 2: Fetch and parse a movie's poster, metadata, and download/watch actions."""
        url = normalize_url(movie_url, base_url)
        html = await self.client.fetch_html(url)
        return parse_movie_detail(html, base_url)

    async def get_final_links(self, link_page_url: str) -> list[FinalLink]:
        """Step 3: Fetch and parse mirror links from an intermediate link page."""
        html = await self.client.fetch_html(link_page_url)
        return parse_link_page(html)

    async def get_mirror_page_links(self, mirror_url: str, max_hops: int = 4) -> list[FinalLink]:
        """Step 4 (Premium): Universal multi-hop auto-resolver for mirror pages."""
        current_url = mirror_url
        visited: set[str] = set()

        for _ in range(max_hops):
            if current_url in visited:
                break
            visited.add(current_url)

            try:
                html, final_url = await self.client.fetch_html_with_url(current_url)
            except Exception as first_exc:
                parsed = urlparse(current_url)
                if "gdflix" in parsed.netloc.lower() and parsed.netloc.lower() != "new12.gdflix.io":
                    alt_url = urlunparse(
                        ("https", "new12.gdflix.io", parsed.path, parsed.params, parsed.query, "")
                    )
                    logger.info("Retrying gdflix via %s (%s)", alt_url, first_exc)
                    html, final_url = await self.client.fetch_html_with_url(alt_url)
                else:
                    raise

            # 1. DriveNext: POST /dl/generate_link.php?token=... then scrape generated page
            gen_endpoint = extract_drivenext_generate_url(html, final_url)
            if gen_endpoint:
                data = await self.client.post_json(gen_endpoint, referer=final_url)
                if data.get("success") and data.get("url"):
                    gen_html, gen_final_url = await self.client.fetch_html_with_url(data["url"])
                    drivenext_links = parse_drivenext_links(gen_html, gen_final_url)
                    if drivenext_links:
                        return drivenext_links

            # 2. Extract download buttons from current page
            links = parse_mirror_page(html, final_url)

            # 3. If single intermediate "Generate / Continue / gamerxyt" button, follow it automatically
            if len(links) == 1 and any(
                k in links[0].label.lower() or k in links[0].url.lower()
                for k in ("generate", "continue", "get link", "gamerxyt")
            ):
                current_url = links[0].url
                continue

            if links:
                return links

            # 4. If no buttons found yet, follow <meta refresh> or simple JS redirect
            redirect_url = extract_meta_or_js_redirect(html, final_url)
            if redirect_url and redirect_url not in visited:
                current_url = redirect_url
                continue

            return []

        return []

    resolve_mirror_auto = get_mirror_page_links

    async def close(self) -> None:
        await self.client.close()
