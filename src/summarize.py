"""Summarize the scraped stories with Claude.

Claude only writes the words: a short intro for the header message, plus a
category and summary for each story. Titles, links and images come straight
from the scraper, so the model can't change or invent them.

The reply is forced through a tool call, so it always comes back as
structured data instead of free text that has to be parsed.
"""

import json
import logging
from dataclasses import dataclass
from pathlib import Path

import anthropic

from scrape import Story

log = logging.getLogger(__name__)

CATEGORIES = ["anime", "manga", "games", "industry"]
MAX_SUMMARY_CHARS = 600  # what the prompt asks for
HARD_SUMMARY_LIMIT = 1000  # what the code enforces (Discord allows 4096)
MAX_INTRO_CHARS = 400

# The voice the bot writes in. If a persona file exists (mounted from a
# Kubernetes Secret, or a local persona.txt for testing), its text is used
# instead. The rules below are always added after either one, so a custom
# persona can change the voice but not the facts or the output format.
DEFAULT_PERSONA = """You are the editor of a short daily anime news digest. \
Write clearly and neutrally, like a good news brief."""

RULES = f"""Rules that always apply:
- Facts come only from the article text given. Do not add anything that isn't in it.
- Keep names, titles, dates, times, prices, numbers, studios, companies and platforms exactly as written.
- Each summary: 2 to 4 sentences, under {MAX_SUMMARY_CHARS} characters. Say what happened and the key \
details (dates, where to watch or buy, who is involved).
- Don't repeat the story title at the start of the summary; it is shown above it.
- Pick one category per story:
  anime = anime, live-action, films, streaming and broadcast news
  manga = manga, light novels and publishing
  games = video games and game adaptations
  industry = companies, events, people, merchandise and anything else
- The intro is 1 or 2 sentences greeting the reader before yesterday's news. Under {MAX_INTRO_CHARS} characters.
- Return a summary for every story id you are given, using the publish_digest tool."""

TOOL = {
    "name": "publish_digest",
    "description": "Publish the daily digest: the intro line and one entry per story.",
    "input_schema": {
        "type": "object",
        "properties": {
            "intro": {"type": "string", "description": "Greeting shown in the header message."},
            "stories": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "integer"},
                        "category": {"type": "string", "enum": CATEGORIES},
                        "summary": {"type": "string"},
                    },
                    "required": ["id", "category", "summary"],
                },
            },
        },
        "required": ["intro", "stories"],
    },
}


@dataclass
class Summary:
    category: str
    text: str


@dataclass
class Digest:
    intro: str
    summaries: list[Summary]  # same order as the stories passed in
    warnings: list[str]


def _fallback(story: Story) -> str:
    """Used if Claude skipped a story: the start of the article itself."""
    text = " ".join(story.text.split())
    if len(text) <= MAX_SUMMARY_CHARS:
        return text or "(No summary available.)"
    return text[:MAX_SUMMARY_CHARS].rsplit(" ", 1)[0] + "..."


def _trim(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0] + "..."


def load_persona(path: str) -> str:
    """The custom persona if the file exists and isn't empty, else the default."""
    file = Path(path)
    if file.is_file():
        text = file.read_text(encoding="utf-8").strip()
        if text:
            log.info("Using the custom persona from %s", file)
            return text
    log.info("No persona file at %s, using the default voice", file)
    return DEFAULT_PERSONA


def summarize(stories: list[Story], api_key: str, model: str, persona: str) -> Digest:
    system = persona.strip() + "\n\n" + RULES
    payload = [
        {"id": i, "title": s.title, "article": s.text} for i, s in enumerate(stories)
    ]

    client = anthropic.Anthropic(api_key=api_key, max_retries=3, timeout=180)
    response = client.messages.create(
        model=model,
        max_tokens=8000,
        system=system,
        tools=[TOOL],
        tool_choice={"type": "tool", "name": "publish_digest"},
        messages=[
            {
                "role": "user",
                "content": "Yesterday's stories, as JSON:\n\n"
                + json.dumps(payload, ensure_ascii=False, indent=1),
            }
        ],
    )
    log.info(
        "Claude usage: %s input tokens, %s output tokens",
        response.usage.input_tokens,
        response.usage.output_tokens,
    )

    result = next((b.input for b in response.content if b.type == "tool_use"), None)
    if result is None:
        raise RuntimeError(f"Claude did not return a digest (stop_reason={response.stop_reason}).")

    by_id = {}
    for item in result.get("stories", []):
        if isinstance(item, dict) and isinstance(item.get("id"), int):
            by_id[item["id"]] = item

    warnings = []
    summaries = []
    for i, story in enumerate(stories):
        item = by_id.get(i)
        if item and str(item.get("summary", "")).strip():
            category = item.get("category") if item.get("category") in CATEGORIES else "industry"
            summaries.append(Summary(category, _trim(item["summary"], HARD_SUMMARY_LIMIT)))
        else:
            warnings.append(f"\"{story.title}\": no summary came back, showing the article's opening instead.")
            summaries.append(Summary("industry", _fallback(story)))

    intro = _trim(str(result.get("intro", "")), MAX_INTRO_CHARS)
    return Digest(intro=intro, summaries=summaries, warnings=warnings)
