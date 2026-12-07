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


class Webhook:
    def __init__(self, url: str, dry_run: bool = False):
        self.url = url
        self.dry_run = dry_run

    def _post(self, payload: dict) -> None:
        # Never let text from a story or the model ping @everyone or a role.
        payload["allowed_mentions"] = {"parse": []}

        if self.dry_run:
            print(json.dumps(payload, ensure_ascii=False, indent=2), flush=True)
            return

        for attempt in range(1, 4):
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
        if image_url:
            embed["image"] = {"url": image_url}
        self._post({"embeds": [embed]})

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
            "title": f"may-queen-nyan-nyan failed while {step}",
            "description": f"```\n{error[:3900]}\n```",
            "color": ERROR_COLOR,
            "footer": {"text": "Check the Job's logs for the full traceback."},
        }]})
