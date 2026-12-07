"""Post messages to a Discord channel through a webhook.

Limits that matter here (from Discord's API):
- message text: 2,000 characters
- embed title: 256, embed description: 4,096
- webhooks are rate limited; on a 429 Discord says how long to wait.
"""

import json
import logging
import time

import requests

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 15
PAUSE_BETWEEN_POSTS = 1.0  # seconds; keeps a 20-story day well under the limit

CATEGORY_STYLE = {
    "anime": ("Anime & Live-Action", 0xE754A3),
    "manga": ("Manga & Publishing", 0x854EDB),
    "games": ("Games", 0x3BA4E8),
    "industry": ("Industry & Extras", 0xF0A030),
}
ERROR_COLOR = 0xD83C3E
WARNING_COLOR = 0xF0B232

MAX_IMAGE_BYTES = 8 * 1024 * 1024  # stay well under Discord's upload limit
IMAGE_EXTENSIONS = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif"}
USER_AGENT = "mayqueen-nyan-nyan/1.0 (+https://github.com/iqs8/mayqueen-nyan-nyan)"


def _download_image(url: str) -> tuple | None:
    """Fetch a cover image to upload. Returns (filename, bytes, content type), or None.

    A missing image shouldn't stop the story from posting, so any problem
    here just means the story goes out without a picture.
    """
    try:
        resp = requests.get(url, timeout=TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT})
        resp.raise_for_status()
        ctype = resp.headers.get("Content-Type", "").split(";")[0].strip().lower()
        ext = IMAGE_EXTENSIONS.get(ctype)
        if not ext:
            log.warning("Cover image %s is %r, not a supported image; skipping", url, ctype)
            return None
        if len(resp.content) > MAX_IMAGE_BYTES:
            log.warning("Cover image %s is too large (%d bytes); skipping", url, len(resp.content))
            return None
        return (f"cover.{ext}", resp.content, ctype)
    except requests.RequestException as e:
        log.warning("Couldn't download cover image %s: %s", url, e)
        return None


class Webhook:
    def __init__(self, url: str, dry_run: bool = False):
        self.url = url
        self.dry_run = dry_run

    def _post(self, payload: dict, file: tuple | None = None) -> None:
        """Send one message. `file` is (filename, bytes, content type) to upload with it."""
        # Never let text from a story or the model ping @everyone or a role.
        payload["allowed_mentions"] = {"parse": []}

        if self.dry_run:
            print(json.dumps(payload, ensure_ascii=False, indent=2), flush=True)
            if file:
                print(f"(with uploaded file {file[0]}, {len(file[1])} bytes)", flush=True)
            return

        for attempt in range(1, 4):
            if file:
                # Multipart upload: the message JSON plus the image file.
                resp = requests.post(
                    self.url,
                    data={"payload_json": json.dumps(payload)},
                    files={"files[0]": file},
                    timeout=TIMEOUT_SECONDS * 2,
                )
            else:
                resp = requests.post(self.url, json=payload, timeout=TIMEOUT_SECONDS)
            if resp.status_code == 429:
                wait = float(resp.json().get("retry_after", 2))
                log.warning("Discord rate limit, waiting %.1fs", wait)
                time.sleep(wait + 0.5)
                continue
            if resp.status_code >= 500 and attempt < 3:
                log.warning("Discord returned %s, retrying", resp.status_code)
                time.sleep(3)
                continue
            if not resp.ok:
                raise RuntimeError(f"Discord returned {resp.status_code}: {resp.text[:300]}")
            time.sleep(PAUSE_BETWEEN_POSTS)
            return
        raise RuntimeError("Discord kept rate limiting the webhook; gave up after 3 tries.")

    def header(self, title: str, intro: str) -> None:
        content = f"## {title}"
        if intro:
            content += f"\n{intro}"
        self._post({"content": content[:2000]})

    def story(self, title: str, url: str, summary: str, category: str, image_url: str) -> None:
        label, color = CATEGORY_STYLE.get(category, CATEGORY_STYLE["industry"])
        embed = {
            "title": title[:256],
            "url": url,
            "description": summary[:4096],
            "color": color,
            "footer": {"text": label},
        }
        payload = {"embeds": [embed]}
        file = _download_image(image_url) if image_url else None
        if file:
            # ANN blocks Discord from loading its images by link, so the image is
            # downloaded here and uploaded with the message instead.
            embed["image"] = {"url": f"attachment://{file[0]}"}
            payload["attachments"] = [{"id": 0, "filename": file[0]}]
        self._post(payload, file)

    def notice(self, text: str) -> None:
        """A plain message, e.g. 'no stories today'."""
        self._post({"content": text[:2000]})

    def warnings(self, lines: list[str]) -> None:
        if not lines:
            return
        body = "\n".join(f"- {line}" for line in lines)
        self._post({"embeds": [{
            "title": "Warnings from this run",
            "description": body[:4096],
            "color": WARNING_COLOR,
        }]})

    def error(self, step: str, error: str) -> None:
        self._post({"embeds": [{
            "title": f"mayqueen-nyan-nyan failed while {step}",
            "description": f"```\n{error[:3900]}\n```",
            "color": ERROR_COLOR,
            "footer": {"text": "Check the Job's logs for the full traceback."},
        }]})