# may-queen-nyan-nyan

A daily anime news bot for Discord.

Every morning at 7:00 (Toronto time) it:

1. Scrapes the previous day's news stories from [Anime News Network](https://www.animenewsnetwork.com).
2. Has Claude (Haiku) summarize each one, in a default voice or a custom persona.
3. Posts them to a Discord channel: a header message, then one message per story with a link to the article and its cover image.

If anything fails, the error is posted to the same channel.

It's a rewrite of [AniNews](https://github.com/iqs8/AniNews), which ran as an Azure Function. 

## Layout

| Path | What it is |
| --- | --- |
| `src/main.py` | Runs the three steps and reports errors |
| `src/scrape.py` | Reads yesterday's News stories from the ANN homepage, with each article's text, link and cover image |
| `src/summarize.py` | Sends the stories to Claude and gets back a category and summary for each; holds the default voice and the fixed rules |
| `src/discord_webhook.py` | Posts the header, stories, warnings and errors |
| `src/config.py` | Reads settings from environment variables |
| `assets/default-cover.png` | Shown when a story has no cover image |
| `Dockerfile` | How the image is built |
| `.github/workflows/build.yml` | Builds and pushes the image when a version tag is pushed |

## Settings

| Variable | Required | Default | Meaning |
| --- | --- | --- | --- |
| `DISCORD_WEBHOOK_URL` | yes | | Webhook of the news channel |
| `ANTHROPIC_API_KEY` | yes | | Claude API key from the Claude Console |
| `ANTHROPIC_MODEL` | no | `claude-haiku-5-5` | Model used for summaries |
| `DEFAULT_IMAGE_URL` | no | none | Image for stories without a cover |
| `PERSONA_FILE` | no | `/etc/may-queen-nyan-nyan/persona.txt` | Text file with a custom voice; if it's missing, the default voice is used |
| `TIMEZONE` | no | `America/Toronto` | Used to work out "yesterday" |
| `DRY_RUN` | no | off | `1` prints the Discord messages instead of posting them |

## Custom persona

`src/summarize.py` has a default voice: a neutral news brief. To give the bot a different voice, write a prompt describing it in a text file. If that file exists, its text replaces the default voice. The fixed rules (keep facts exact, summary length, categories) are always added after it, so a persona changes how the bot sounds, not what it reports.

In the cluster, the file comes from a Secret mounted at `/etc/may-queen-nyan-nyan/persona.txt`:

```sh
kubectl -n may-queen-nyan-nyan create secret generic may-queen-nyan-nyan-persona \
  --from-file=persona.txt=./persona.txt
```

Delete that Secret to go back to the default voice. Locally, put `persona.txt` in the repo folder (it's git-ignored) and set `PERSONA_FILE=./persona.txt`, or mount it with Docker: `-v ./persona.txt:/etc/may-queen-nyan-nyan/persona.txt:ro`.

## Run it locally

With Docker:

```sh
cp .env.example .env        # then fill in the values
docker build -t may-queen-nyan-nyan .
docker run --rm --env-file .env may-queen-nyan-nyan
```

Or with Python 3.12+:

```sh
python -m venv .venv
source .venv/bin/activate   # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cd src
DRY_RUN=1 ANTHROPIC_API_KEY=sk-ant-... PERSONA_FILE=../persona.txt python main.py
```

`DRY_RUN=1` still calls Claude, but prints the messages instead of posting them.

## Release a new version

1. Push the change to `main`.
2. Tag it: `git tag v1.0.1 && git push origin v1.0.1`. The workflow builds `ghcr.io/iqs8/may-queen-nyan-nyan:v1.0.1`.
3. In the homelab repo, change the image tag in `may-queen-nyan-nyan/cronjob.yaml` and push. Argo CD deploys it, and the next run uses it.
