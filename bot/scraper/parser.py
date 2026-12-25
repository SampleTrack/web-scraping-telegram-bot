from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from bot.scraper.client import normalize_url


def _make_soup(html: str) -> BeautifulSoup:
    try:
        return BeautifulSoup(html, "lxml")
    except Exception:
        return BeautifulSoup(html, "html.parser")


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


@dataclass(frozen=True)
class MovieItem:
    title: str
    url: str
    thumbnail: str = ""


@dataclass(frozen=True)
class CategoryItem:
    name: str
    url: str


@dataclass
class HomeData:
    popular: list[MovieItem] = field(default_factory=list)
    latest: list[MovieItem] = field(default_factory=list)
    categories: list[CategoryItem] = field(default_factory=list)


@dataclass
class CategoryPage:
    title: str
    movies: list[MovieItem] = field(default_factory=list)
    page_info: str = ""
    prev_page_url: str | None = None
    next_page_url: str | None = None


@dataclass(frozen=True)
class ActionLink:
    label: str
    url: str
    is_direct_link: bool = False


@dataclass
class MovieDetail:
    title: str
    poster_url: str = ""
    info: dict[str, str] = field(default_factory=dict)
    actions: list[ActionLink] = field(default_factory=list)


@dataclass(frozen=True)
class FinalLink:
    label: str
    url: str


def parse_home(html: str, base_url: str) -> HomeData:
    """Parse homepage into Popular Movies, Latest Updated Movies, and Categories."""
    soup = _make_soup(html)
    data = HomeData()

    # 1. Most Popular Movies (<div class="Let">)
    for div in soup.select("div.Let"):
        a = div.find("a", href=True)
        if not a:
            continue
        title = _clean_text(a.get_text(" ", strip=True))
        href = normalize_url(a["href"], base_url)
        if not title or "/movie/" not in href:
            continue
        img = a.find("img", src=True)
        thumb = normalize_url(img["src"], base_url, rewrite_host=False) if img else ""
        data.popular.append(MovieItem(title=title, url=href, thumbnail=thumb))

    # 2. Latest Updated Movies (<div class="Fmvideo">)
    for div in soup.select("div.Fmvideo"):
        a = div.find("a", href=True)
        if not a:
            continue
        href_raw = a["href"].strip()
        if "movie/" not in href_raw:
            continue
        title = _clean_text(a.get_text(" ", strip=True))
        if not title:
            continue
        href = normalize_url(href_raw, base_url)
        data.latest.append(MovieItem(title=title, url=href))

    # 3. Categories (<div class="Bolly">)
    for div in soup.select("div.Bolly"):
        a = div.find("a", href=True)
        if not a:
            continue
        href_raw = a["href"].strip()
        if "category/" not in href_raw:
            continue
        name = _clean_text(a.get_text(" ", strip=True))
        if not name:
            continue
        href = normalize_url(href_raw, base_url)
        data.categories.append(CategoryItem(name=name, url=href))

    return data


def parse_category(html: str, base_url: str) -> CategoryPage:
    """Parse a category or search listing page into movies and pagination links."""
    soup = _make_soup(html)

    header = soup.select_one("div.Robiul, div.Text")
    title = _clean_text(header.get_text(" ", strip=True)) if header else "Category"

    movies: list[MovieItem] = []
    for div in soup.select("div.L, div.Fmvideo, div.Let"):
        a = div.find("a", href=True)
        if not a:
            continue
        href_raw = a["href"].strip()
        if "/movie/" not in href_raw and not href_raw.startswith("movie/"):
            continue
        movie_title = _clean_text(a.get_text(" ", strip=True))
        if not movie_title:
            continue
        movies.append(MovieItem(title=movie_title, url=normalize_url(href_raw, base_url)))

    prev_url: str | None = None
    next_url: str | None = None
    page_info = ""

    for a in soup.find_all("a", href=True):
        txt = _clean_text(a.get_text(" ", strip=True)).lower()
        href_raw = a["href"].strip()
        if not href_raw:
            continue
        if "next page" in txt or txt.startswith("next"):
            next_url = normalize_url(href_raw, base_url)
        elif "prev page" in txt or "previous" in txt or txt.startswith("prev"):
            prev_url = normalize_url(href_raw, base_url)

    for div in soup.find_all("div"):
        txt = _clean_text(div.get_text(" ", strip=True))
        match = re.search(r"Page\s+\d+\s+of\s+\d+", txt, re.IGNORECASE)
        if match:
            page_info = match.group(0)
            break

    return CategoryPage(
        title=title,
        movies=movies,
        page_info=page_info,
        prev_page_url=prev_url,
        next_page_url=next_url,
    )


def parse_movie_detail(html: str, base_url: str) -> MovieDetail:
    """Parse a movie detail page: title, poster, info metadata, and download/watch actions."""
    soup = _make_soup(html)

    robiul_divs = soup.select("div.Robiul")
    title = _clean_text(robiul_divs[0].get_text(" ", strip=True)) if robiul_divs else "Movie"

    poster_img = soup.select_one("div.movielist img[src]")
    poster_url = (
        normalize_url(poster_img["src"], base_url, rewrite_host=False)
        if poster_img
        else ""
    )

    info: dict[str, str] = {}

    # Genre is inside <div class="L"><b>Genre :</b> ...</div>
    for div in soup.select("div.L"):
        bold = div.find("b")
        if bold and "genre" in bold.get_text(strip=True).lower():
            genres = [
                _clean_text(a.get_text(" ", strip=True))
                for a in div.find_all("a")
                if _clean_text(a.get_text(" ", strip=True))
            ]
            if genres:
                info["Genre"] = ", ".join(genres)
            break

    # Size, Language, Quality, Format, Release Date, Stars, Story are in <div class="Let">
    for div in soup.select("div.Let"):
        bold = div.find("b")
        if not bold:
            continue
        raw_key = _clean_text(bold.get_text(" ", strip=True)).rstrip(":").strip()
        if not raw_key:
            continue
        full_text = _clean_text(div.get_text(" ", strip=True))
        # Strip the leading "Key :" prefix
        value = re.sub(rf"^{re.escape(raw_key)}\s*:\s*", "", full_text, flags=re.IGNORECASE).strip()
        if value:
            info[raw_key] = value

    # Action buttons (<div class="Bolly"> after Download header)
    actions: list[ActionLink] = []
    bolly = soup.select_one("div.Bolly")
    if bolly:
        for a in bolly.find_all("a", href=True):
            href = a["href"].strip().replace("\r", "").replace("\n", "")
            label = _clean_text(a.get_text(" ", strip=True))
            if not href or not label:
                continue
            is_direct = "watch online" in label.lower() or "howblogs" not in href.lower()
            actions.append(ActionLink(label=label, url=href, is_direct_link=is_direct))

    return MovieDetail(
        title=title,
        poster_url=poster_url,
        info=info,
        actions=actions,
    )


JUNK_HOSTS = (
    "twitter.com",
    "x.com",
    "whatsapp.com",
    "wa.me",
    "facebook.com",
    "fb.com",
    "instagram.com",
    "pinterest.com",
    "reddit.com",
    "linkedin.com",
    "youtube.com",
    "youtu.be",
    "a-ads.com",
    "winexch.com",
    "one.one.one.one",
    "tinyurl.com",
    "skybap.site",
    "howblogs.xyz",
)

JUNK_LABEL_WORDS = (
    "login",
    "logout",
    "register",
    "create an account",
    "join telegram",
    "telegram group",
    "how to download",
    "watch tutorial",
    "privacy",
    "terms",
    "copyright",
    "dmca",
    "contact",
    "policy",
    "home",
    "copy link",
    "share on",
    "whatsapp",
    "twitter",
    "facebook",
)

MIRROR_PRIORITY = (
    "gdflix",
    "drivenext",
    "hubcloud",
    "hubdrive",
    "gofile",
    "pixeldrain",
    "buzzheavier",
    "vikingfile",
    "send.now",
    "streamtape",
)


def _is_junk_link(url: str, label: str = "") -> bool:
    lower_url = url.lower()
    lower_label = label.lower()
    if not lower_url.startswith(("http://", "https://")):
        return True
    if "t.me/share" in lower_url or "intent/tweet" in lower_url:
        return True
    host = urlparse(lower_url).netloc
    if any(bad in host for bad in JUNK_HOSTS):
        return True
    if lower_label and any(word in lower_label for word in JUNK_LABEL_WORDS):
        return True
    return False


def _mirror_sort_key(link: FinalLink) -> tuple[int, str]:
    lower_url = link.url.lower()
    for idx, key in enumerate(MIRROR_PRIORITY):
        if key in lower_url:
            return (idx, link.label.lower())
    return (len(MIRROR_PRIORITY), link.label.lower())


def parse_link_page(html: str) -> list[FinalLink]:
    """Parse an intermediate link-protector page (e.g. howblogs.xyz) into Tier 1 & 2 mirror URLs."""
    soup = _make_soup(html)
    links: list[FinalLink] = []
    seen: set[str] = set()

    for a in soup.find_all("a", href=True):
        href = a["href"].strip().replace("\r", "").replace("\n", "")
        label_text = _clean_text(a.get_text(" ", strip=True))
        if _is_junk_link(href, label_text):
            continue

        if href in seen:
            continue
        seen.add(href)

        clean_host = urlparse(href).netloc.lower().removeprefix("www.")
        links.append(FinalLink(label=clean_host or "Download Link", url=href))

    # Keep only Tier 1 & Tier 2 mirrors for all Free and Premium users
    tier_1_2_links = [
        link for link in links if any(host in link.url.lower() for host in MIRROR_PRIORITY)
    ]
    result = tier_1_2_links if tier_1_2_links else links
    result.sort(key=_mirror_sort_key)
    return result


SCRAPABLE_MIRROR_HOSTS = (
    "gdflix",
    "hubdrive",
    "hubcloud",
    "drivenext",
    "gamerxyt",
)


def is_scrapable_mirror(url: str) -> bool:
    """Return True if the mirror URL is an intermediate page with final download buttons."""
    host = urlparse(url).netloc.lower()
    return any(key in host for key in SCRAPABLE_MIRROR_HOSTS)


def extract_meta_or_js_redirect(html: str, page_url: str) -> str | None:
    """Detect simple <meta http-equiv='refresh'> or window.location redirects."""
    meta_match = re.search(
        r'<meta[^>]+http-equiv=["\']?refresh["\']?[^>]+content=["\'][^"\']*url=([^"\'>\s]+)',
        html,
        re.IGNORECASE,
    )
    if meta_match:
        return urljoin(page_url, meta_match.group(1).strip())

    js_match = re.search(
        r'window\.location(?:\.href)?\s*=\s*["\'](https?://[^"\']+|/[^"\']+)["\']',
        html,
        re.IGNORECASE,
    )
    if js_match:
        target = urljoin(page_url, js_match.group(1).strip())
        if not _is_junk_link(target):
            return target
    return None


def parse_mirror_page(html: str, page_url: str) -> list[FinalLink]:
    """Extract final download & Telegram File links from mirror pages (gdflix, hubdrive, hubcloud, etc.)."""
    soup = _make_soup(html)
    telegram_links: list[FinalLink] = []
    direct_links: list[FinalLink] = []
    other_links: list[FinalLink] = []
    seen: set[str] = set()

    skip_words = (
        "login",
        "logout",
        "register",
        "create an account",
        "join telegram",
        "telegram group",
        "how to download",
        "watch tutorial",
        "privacy",
        "terms",
        "copyright",
        "home",
        "copy link",
    )

    for a in soup.find_all("a", href=True):
        href_raw = a["href"].strip().replace("\r", "").replace("\n", "")
        if not href_raw or href_raw.startswith("#"):
            continue

        label = _clean_text(a.get_text(" ", strip=True))
        lower_label = label.lower()
        if not label:
            continue

        full_url = urljoin(page_url, href_raw)
        if _is_junk_link(full_url, label) or full_url in seen:
            continue

        classes = " ".join(a.get("class") or [])
        is_btn = "btn" in classes
        is_known = any(
            k in lower_label
            for k in (
                "telegram",
                "direct server",
                "direct download",
                "fast cloud",
                "terabox",
                "gofile",
                "drivebot",
                "hubcloud",
                "pixeldrain",
                "instant",
            )
        )
        if not (is_btn or is_known):
            continue

        seen.add(full_url)

        if (
            "telegram" in lower_label
            or "filesgram" in full_url.lower()
            or "/tg/" in full_url.lower()
            or "t.me/" in full_url.lower()
        ):
            telegram_links.append(FinalLink(label=f"🤖 {label}", url=full_url))
        elif (
            "direct" in lower_label
            or "instant" in lower_label
            or "drivebot" in lower_label
            or "hubcloud" in lower_label
            or "fsl" in lower_label
            or "r2.dev" in full_url.lower()
            or "r2.cloudflarestorage" in full_url.lower()
            or "workers.dev" in full_url.lower()
            or full_url.lower().endswith((".mkv", ".mp4", ".avi", ".zip"))
        ):
            direct_links.append(FinalLink(label=f"⚡ {label}", url=full_url))
        else:
            other_links.append(FinalLink(label=f"☁️ {label}", url=full_url))

    return telegram_links + direct_links + other_links


parse_gdflix_links = parse_mirror_page


def extract_drivenext_generate_url(html: str, page_url: str) -> str | None:
    """Find DriveNext's POST /dl/generate_link.php?token=... endpoint in page HTML."""
    match = re.search(r"(/dl/generate_link\.php\?token=[^'\"\s]+)", html)
    if not match:
        return None
    return urljoin(page_url, match.group(1))


def parse_drivenext_links(html: str, page_url: str) -> list[FinalLink]:
    """Parse DriveNext generated download buttons (Photo 5)."""
    soup = _make_soup(html)
    telegram_links: list[FinalLink] = []
    direct_links: list[FinalLink] = []
    other_links: list[FinalLink] = []
    seen: set[str] = set()

    for a in soup.select("a.dl-provider-btn[href]"):
        href_raw = a["href"].strip().replace("\r", "").replace("\n", "")
        if not href_raw or href_raw.startswith("#"):
            continue

        name_el = a.select_one(".dl-provider-name")
        label = _clean_text(name_el.get_text(" ", strip=True) if name_el else a.get_text(" ", strip=True))
        if not label:
            continue

        full_url = urljoin(page_url, href_raw)
        if not full_url.startswith(("http://", "https://")) or full_url in seen:
            continue
        seen.add(full_url)

        lower_label = label.lower()
        if "tgdl" in lower_label or "telegram" in lower_label:
            telegram_links.append(FinalLink(label=f"🤖 {label}", url=full_url))
        elif "fast dl" in lower_label or "instant" in lower_label or "zipdisk" in lower_label or "tr server" in lower_label:
            direct_links.append(FinalLink(label=f"⚡ {label}", url=full_url))
        else:
            other_links.append(FinalLink(label=f"☁️ {label}", url=full_url))

    return telegram_links + direct_links + other_links
