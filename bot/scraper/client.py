from __future__ import annotations

from urllib.parse import urljoin, urlparse, urlunparse

import httpx

from bot.utils.logger import get_logger

logger = get_logger(__name__)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def normalize_url(href: str, base_url: str, *, rewrite_host: bool = True) -> str:
    """Resolve relative URLs against base_url and optionally rewrite matching site paths."""
    cleaned = href.strip().replace("\r", "").replace("\n", "")
    if not cleaned:
        return ""

    base = base_url.strip().rstrip("/") + "/"
    joined = urljoin(base, cleaned)

    if rewrite_host:
        parsed_base = urlparse(base)
        parsed_target = urlparse(joined)
        # If the link points to an old mirror domain with /movie/ or /category/,
        # rewrite scheme + netloc to the active admin-configured base_url.
        if parsed_target.path.startswith(("/movie/", "/category/", "/index.php", "/search.php")):
            joined = urlunparse(
                (
                    parsed_base.scheme,
                    parsed_base.netloc,
                    parsed_target.path,
                    parsed_target.params,
                    parsed_target.query,
                    parsed_target.fragment,
                )
            )
    return joined


class ScraperClient:
    """Shared async HTTP client with browser headers, redirects, and timeouts."""

    def __init__(self, timeout: float = 20.0) -> None:
        self._timeout = timeout
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                headers=DEFAULT_HEADERS,
                timeout=httpx.Timeout(self._timeout),
                follow_redirects=True,
                http2=False,
            )
        return self._client

    async def fetch_html_with_url(self, url: str) -> tuple[str, str]:
        """Fetch raw HTML and final redirected URL, falling back to curl_cffi on Cloudflare/403."""
        client = await self._get_client()
        logger.debug("Fetching URL: %s", url)
        try:
            response = await client.get(url)
            if response.status_code in (403, 429, 503):
                raise httpx.HTTPStatusError(
                    f"HTTP {response.status_code}",
                    request=response.request,
                    response=response,
                )
            response.raise_for_status()
            text = response.text
            lower_text = text[:4000].lower()
            if (
                "just a moment..." in lower_text
                or "cf-browser-verification" in lower_text
                or "enable javascript and cookies" in lower_text
            ):
                raise RuntimeError("Cloudflare JS challenge detected")
            return text, str(response.url)
        except Exception as httpx_exc:
            try:
                from curl_cffi.requests import AsyncSession
            except ImportError:
                raise httpx_exc

            logger.info("Retrying %s with curl_cffi Chrome impersonation (%s)", url, httpx_exc)
            async with AsyncSession(impersonate="chrome", timeout=self._timeout) as session:
                cf_resp = await session.get(url, allow_redirects=True)
                cf_resp.raise_for_status()
                return cf_resp.text, str(cf_resp.url)

    async def fetch_html(self, url: str) -> str:
        """Fetch raw HTML from a URL, raising on failure."""
        html, _ = await self.fetch_html_with_url(url)
        return html

    async def post_json(self, url: str, *, referer: str | None = None) -> dict:
        """Send a POST request and return parsed JSON, falling back to curl_cffi on 403/503."""
        client = await self._get_client()
        headers: dict[str, str] = {}
        if referer:
            parsed = urlparse(referer)
            headers["Referer"] = referer
            headers["Origin"] = f"{parsed.scheme}://{parsed.netloc}"

        try:
            response = await client.post(url, headers=headers)
            if response.status_code in (403, 429, 503):
                raise httpx.HTTPStatusError(
                    f"HTTP {response.status_code}",
                    request=response.request,
                    response=response,
                )
            response.raise_for_status()
            return response.json()
        except Exception as httpx_exc:
            try:
                from curl_cffi.requests import AsyncSession
            except ImportError:
                raise httpx_exc

            logger.info("Retrying POST %s with curl_cffi (%s)", url, httpx_exc)
            async with AsyncSession(impersonate="chrome", timeout=self._timeout) as session:
                cf_resp = await session.post(url, headers=headers, allow_redirects=True)
                cf_resp.raise_for_status()
                return cf_resp.json()

    async def close(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
            self._client = None
