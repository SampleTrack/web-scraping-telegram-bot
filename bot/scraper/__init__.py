"""Async web scraping engine using httpx and BeautifulSoup."""

from bot.scraper.client import ScraperClient, normalize_url
from bot.scraper.flow import ScraperFlow
from bot.scraper.parser import (
    ActionLink,
    CategoryItem,
    CategoryPage,
    FinalLink,
    HomeData,
    MovieDetail,
    MovieItem,
)

__all__ = [
    "ActionLink",
    "CategoryItem",
    "CategoryPage",
    "FinalLink",
    "HomeData",
    "MovieDetail",
    "MovieItem",
    "ScraperClient",
    "ScraperFlow",
    "normalize_url",
]
