"""Scrape the previous day's news stories from Anime News Network.

The homepage groups stories into one section per day (div.mainfeed-day),
newest first. The job runs in the morning, so the first section is today
and the second is yesterday. ANN posts its first stories of the day between
about 1 and 5 AM Toronto time, so by 7 AM today's section already exists.
"""

import logging
import re
import time
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.animenewsnetwork.com"
USER_AGENT = "mayqueen-nyan-nyan/1.0 (+https://github.com/iqs8/mayqueen-nyan-nyan)"
TIMEOUT_SECONDS = 20
MAX_ARTICLE_CHARS = 6000  # keeps a very long article from inflating the prompt

# Only stories tagged "News". Interest stories, reviews and the
# "Watch & Rate Today's Episodes" boxes are left out on purpose.
STORY_LINK_SELECTOR = ".herald-boxes .t-news .wrap div h3 a"

log = logging.getLogger(__name__)


class ScrapeError(Exception):
    pass


@dataclass
class Story:
    title: str
    url: str
    image_url: str  # empty if the article page had no cover image
    text: str


@dataclass
class Feed:
    day: date  # the date ANN gave the section that was scraped
    stories: list[Story] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _get(session: requests.Session, url: str) -> str:
    """Fetch a page, retrying once on a network error or 5xx."""
    last_error = None
    for attempt in (1, 2):
        try:
            resp = session.get(url, timeout=TIMEOUT_SECONDS)
            if resp.status_code >= 500:
                raise requests.HTTPError(f"{resp.status_code} from {url}")
            resp.raise_for_status()
            return resp.text
        except requests.RequestException as e:
            last_error = e
            if attempt == 1:
                log.warning("Fetch failed, retrying in 5s: %s", e)
                time.sleep(5)
    raise ScrapeError(f"Could not fetch {url}: {last_error}")


def _clean(text: str) -> str:
    text = re.sub(r"\n\s*\n+", "\n", text)
    return "\n".join(line.strip() for line in text.splitlines()).strip()


def _article(session: requests.Session, url: str) -> tuple[str, str]:
    """Return (body text, cover image URL) for one article page."""
    soup = BeautifulSoup(_get(session, url), "html.parser")

    body = soup.find("div", class_="meat")
    text = _clean("\n".join(body.stripped_strings)) if body else ""

    og = soup.find("meta", attrs={"property": "og:image"})
    image = urljoin(BASE_URL, og["content"]) if og and og.get("content") else ""

    return text[:MAX_ARTICLE_CHARS], image


def scrape() -> Feed:
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT

    soup = BeautifulSoup(_get(session, BASE_URL + "/"), "html.parser")
    days = soup.find_all("div", class_="mainfeed-day")
    if len(days) < 2:
        raise ScrapeError(
            f"Expected at least 2 day sections (div.mainfeed-day) on the homepage, "
            f"found {len(days)}. ANN may have changed its layout."
        )

    section = days[1]
    day_str = section.get("data-day", "")
    try:
        day = date.fromisoformat(day_str)
    except ValueError:
        raise ScrapeError(f"Day section has no usable date (data-day={day_str!r}).")

    feed = Feed(day=day)
    links = section.select(STORY_LINK_SELECTOR)
    log.info("Found %d news stories for %s", len(links), day)

    for a in links:
        # Titles wrap show names in <cite>; joining the pieces keeps the spaces between them.
        title = " ".join(a.get_text().split())
        url = urljoin(BASE_URL, a.get("href", ""))
        try:
            text, image = _article(session, url)
        except ScrapeError as e:
            # One broken article shouldn't sink the whole run.
            log.warning("Skipping %s: %s", url, e)
            feed.warnings.append(f"Skipped \"{title}\": couldn't load the article.")
            continue
        if not text:
            feed.warnings.append(f"\"{title}\": article text not found, summary may be thin.")
        feed.stories.append(Story(title=title, url=url, image_url=image, text=text))

    with_image = sum(1 for s in feed.stories if s.image_url)
    log.info("Loaded %d articles, %d with a cover image", len(feed.stories), with_image)
    if feed.stories:
        log.info("First cover image: %s", feed.stories[0].image_url or "(none)")

    if links and not feed.stories:
        raise ScrapeError(f"Found {len(links)} stories but every article failed to load.")

    return feed