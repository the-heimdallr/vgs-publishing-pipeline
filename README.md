# Velazquez Global Strategy — publishing pipeline

A zero-cost publishing system for an independent strategic-intelligence site: a landing page updated twice a month and a blog with daily posts on geopolitics, cyber defense and financial risk.

**Live site:** <https://velazquez-global-strategy-web.velaz.workers.dev/> (content in Spanish)

![Home page](capturas/portada.png)

## What it does

- **Writing is plain Markdown.** Each post is a `.md` file with a short header (title, date, area, summary, draft flag). The landing page content lives in `portada.md`, so updating it never means editing HTML.
- **One Python script builds everything.** `blog.py` turns the Markdown into the full static site: landing page, blog index, one page per topic area, one page per post, RSS feed, `sitemap.xml`, `robots.txt` and Open Graph tags for link previews.
- **Publishing is automatic.** A GitHub Actions workflow builds and deploys on every push and once a day, so posts with a future date go live on their own that morning.
- **Distribution helpers.** `blog.py resumen` drafts the bi-weekly newsletter from recent posts, and `blog.py linkedin` drafts a LinkedIn post (text plus link for the first comment).

## Architecture

```mermaid
flowchart LR
    A["Private repo<br/>Markdown, templates, notes"] -->|push / daily cron| B["GitHub Actions<br/>python blog.py construir"]
    B -->|built site only| C["Public repo<br/>velazquez-global-strategy-web"]
    B -->|code + published posts| D["This repo<br/>(portfolio)"]
    C --> E["Cloudflare Workers<br/>static assets"]
    C --> F["GitHub Pages"]
```

## Design decisions

- **Free tier only, and careful with quotas.** The previous host allowed about 20 deploys a month for the whole account, which doesn't fit daily publishing. The site now deploys to Cloudflare and GitHub Pages. The upload step only commits when the built output actually changed, so days without new content cost no deploys.
- **Private by default.** Drafts, internal notes and commit history with personal data stay in a private repository. Only the built HTML goes to the public site repo, and only code and already-published posts come to this repo. Each target repo has its own write-only deploy key, stored as a GitHub Actions secret.
- **Deterministic builds.** The same input always produces the same output, which is what makes "no changes, no deploy" possible.
- **No secrets or personal data in code.** The contact address is injected at build time from a repository variable and assembled client-side, so it never appears verbatim in the HTML.
- **Fail loudly on bad content.** Missing fields, malformed dates, unknown areas or unfilled template markers stop the build with a clear message instead of publishing a broken page.

## Tech stack

Python 3.12 (standard library + [Python-Markdown](https://python-markdown.github.io/)) · GitHub Actions · Cloudflare Workers static assets · GitHub Pages · Tailwind CSS (CDN) · Bash

## Run it locally

```bash
pip install -r requirements.txt
python3 blog.py nueva "Post title" --area ciberdefensa --formato senal   # new post from a template
python3 blog.py construir                                                 # build into _site/
cd _site && python3 -m http.server 8000                                   # preview at localhost:8000
```

Other commands: `python3 blog.py resumen --dias 15` (newsletter draft) and `python3 blog.py linkedin <post>` or `--semana` (LinkedIn draft).

## Project structure

| Path | Purpose |
|------|---------|
| `blog.py` | Site generator and helper commands |
| `portada.md` / `portada.html` | Landing page content / template with `{{markers}}` |
| `publicaciones/` | Published posts (Markdown) |
| `imagenes/` | Link-preview image |
| `.github/workflows/publicar.yml` | Build and deploy workflow |
| `.github/subir.sh` | Pushes a folder to another repo with a deploy key, only if it changed |

<p align="center"><img src="capturas/celular.png" alt="Mobile view" width="260"></p>

## About

Built and written by Javier Velazquez: data and intelligence analysis with Python, SQL and Power BI. Open to remote work.
