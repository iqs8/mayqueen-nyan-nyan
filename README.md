# mayqueen-nyan-nyan

A daily anime news bot for my homelab's Discord server, the same server that gets my Prometheus alerts.

Each run scrapes the previous day's news stories from [Anime News Network](https://www.animenewsnetwork.com), has Claude summarize each one, and posts them to a channel: a header message, then one message per story with a link to the article and its cover image. If a step fails, the error is posted to the same channel.

It's a run-once container: it posts the news and exits. On my homelab it runs every morning as a Kubernetes CronJob on k3s, deployed by Argo CD; the CronJob lives in my [homelab repo](https://github.com/iqs8/homelab). It's a rewrite of [AniNews](https://github.com/iqs8/AniNews), which ran as an Azure Function and sent emails.

## Layout

| Path | What it is |
| --- | --- |
| `src/main.py` | Runs the three steps and reports errors |
| `src/scrape.py` | Reads yesterday's news stories from the ANN homepage, with each article's text, link and cover image |
| `src/summarize.py` | Sends the stories to Claude and gets back a category and summary for each |
| `src/discord_webhook.py` | Posts the header, stories, warnings and errors |
| `src/config.py` | Reads settings from environment variables |
| `Dockerfile` | How the image is built |
| `.github/workflows/build.yml` | Builds and pushes the image when a version tag is pushed |

## Settings

All settings are environment variables.

| Variable | Required | Meaning |
| --- | --- | --- |
| `DISCORD_WEBHOOK_URL` | yes | Webhook of the channel to post in |
| `ANTHROPIC_API_KEY` | yes | Claude API key |
| `ANTHROPIC_MODEL` | no | Model for summaries (default `claude-haiku-5-5`) |
| `PERSONA_FILE` | no | Text file describing a custom voice for the bot (default `/etc/mayqueen-nyan-nyan/persona.txt`; without it, a neutral voice is used) |
| `DEFAULT_IMAGE_URL` | no | Image for stories without a cover |
| `TIMEZONE` | no | Used to work out "yesterday" (default `America/Toronto`) |
| `DRY_RUN` | no | `1` prints the messages instead of posting them |

## Run it on Kubernetes (how it runs on my homelab)

The image is published to `ghcr.io/iqs8/mayqueen-nyan-nyan` (public) whenever a version tag (`v*`) is pushed. The cluster pulls it from there, so there's nothing to build or download by hand.

1. Create the namespace and the Secret with the webhook and API key. Secrets are created by hand and never committed:
   ```sh
   kubectl create namespace mayqueen-nyan-nyan
   kubectl -n mayqueen-nyan-nyan create secret generic mayqueen-nyan-nyan-secrets \
     --from-literal=DISCORD_WEBHOOK_URL='https://discord.com/api/webhooks/...' \
     --from-literal=ANTHROPIC_API_KEY='sk-ant-...'
   ```
   Optional custom voice, mounted by the CronJob at the `PERSONA_FILE` path:
   ```sh
   kubectl -n mayqueen-nyan-nyan create secret generic mayqueen-nyan-nyan-persona \
     --from-file=persona.txt=./persona.txt
   ```
    Secrets are created by hand so they never touch Git. Next step is Sealed Secrets, so they can be stored encrypted in the homelab repo and deployed by Argo CD like everything else.

2. Add the CronJob. Mine is [`mayqueen-nyan-nyan/cronjob.yaml`](https://github.com/iqs8/homelab/blob/main/mayqueen-nyan-nyan/cronjob.yaml) in the homelab repo, deployed by Argo CD. It runs daily at 7:00 Toronto time with a pinned image version. Without Argo CD, `kubectl apply -f cronjob.yaml` does the same.
3. Run it once now instead of waiting for the schedule, and read the output:
   ```sh
   kubectl -n mayqueen-nyan-nyan create job --from=cronjob/mayqueen-nyan-nyan test-1
   kubectl -n mayqueen-nyan-nyan logs -f job/test-1
   kubectl -n mayqueen-nyan-nyan delete job test-1
   ```

To release a new version: push the change, tag it (`git tag v1.0.4 && git push origin v1.0.4`), then bump the image tag in the CronJob.

## Run it once with Docker

For local testing. Each run does exactly what the scheduled run does: post yesterday's news, then exit.

```sh
cp .env.example .env        # fill in the values
docker pull ghcr.io/iqs8/mayqueen-nyan-nyan:v1.0.3
docker run --rm --env-file .env ghcr.io/iqs8/mayqueen-nyan-nyan:v1.0.3

# with a custom voice: mount the file where the app looks for it
docker run --rm --env-file .env \
  -v "$(pwd)/persona.txt:/etc/mayqueen-nyan-nyan/persona.txt:ro" ghcr.io/iqs8/mayqueen-nyan-nyan:v1.0.3
```

To test local code changes, build it instead: `docker build -t mayqueen-nyan-nyan .` and run `mayqueen-nyan-nyan` in place of the image name.