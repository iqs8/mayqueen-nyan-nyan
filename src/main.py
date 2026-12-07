"""Daily run: scrape yesterday's ANN news, summarize it, post it to Discord.

Exit codes: 0 = posted (or nothing to post), 1 = a step failed, 2 = missing settings.
A non-zero exit marks the Kubernetes Job as failed.
"""

import logging
import sys
import traceback
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import config
from discord_webhook import Webhook
from scrape import scrape
from summarize import load_persona, summarize

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    stream=sys.stdout,
)
log = logging.getLogger("main")


def day_label(d) -> str:
    return f"{d:%A}, {d:%B} {d.day}"  # e.g. "Saturday, December 5"


def run(cfg: config.Config, hook: Webhook) -> None:
    step = "scraping Anime News Network"
    try:
        yesterday = datetime.now(ZoneInfo(cfg.timezone)).date() - timedelta(days=1)
        feed = scrape()

        warnings = list(feed.warnings)
        if feed.day != yesterday:
            warnings.insert(0, (
                f"Expected news for {day_label(yesterday)}, but the newest finished day on ANN "
                f"is {day_label(feed.day)}. ANN may not have posted anything yet today, "
                f"so these stories could be older than usual."
            ))

        if not feed.stories:
            hook.notice(f"No anime news was posted on {day_label(feed.day)}.")
            hook.warnings(warnings)
            log.info("No stories, nothing else to post.")
            return

        step = "summarizing the stories"
        persona = load_persona(cfg.persona_file)
        digest = summarize(feed.stories, cfg.anthropic_api_key, cfg.anthropic_model, persona)
        warnings += digest.warnings

        step = "posting to Discord"
        hook.header(f"Anime news for {day_label(feed.day)}", digest.intro)
        for story, summary in zip(feed.stories, digest.summaries):
            hook.story(
                title=story.title,
                url=story.url,
                summary=summary.text,
                category=summary.category,
                image_url=story.image_url or cfg.default_image_url,
            )
        hook.warnings(warnings)
        log.info("Posted %d stories.", len(feed.stories))

    except Exception as e:
        log.error("Failed while %s:\n%s", step, traceback.format_exc())
        try:
            hook.error(step, f"{type(e).__name__}: {e}")
        except Exception:
            log.error("Could not post the error to Discord either:\n%s", traceback.format_exc())
        raise


def main() -> int:
    cfg = config.load()
    missing = config.missing(cfg)
    if missing:
        log.error("Missing required settings: %s", ", ".join(missing))
        if cfg.discord_webhook_url:
            try:
                Webhook(cfg.discord_webhook_url).error(
                    "starting up", f"Missing settings: {', '.join(missing)}"
                )
            except Exception:
                pass
        return 2

    try:
        run(cfg, Webhook(cfg.discord_webhook_url, dry_run=cfg.dry_run))
    except Exception:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
