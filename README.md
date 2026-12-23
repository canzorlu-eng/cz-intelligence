# CZ Intelligence

A self-hosted open-source intelligence console for one person. It brings face search, social media search, live aircraft and ship tracking, a relation graph and an AI assistant into one place, and keeps the evidence behind every claim.

The interface is in English and Turkish. Switch at the top right.

![Command screen with a live globe](docs/screenshots/command.png)

## Quick start

You need Docker with Compose, `make`, `openssl` and an [OpenAI API key](https://platform.openai.com/api-keys).

```bash
make init       # creates .env with random secrets
                # then put your OPENAI_API_KEY in .env
make up         # http://127.0.0.1:8088
make password   # shows the admin password
make down       # stops it, your data stays
```

The first start takes a few minutes: it downloads the images and a 290 MB face model.

## What it does

### Track aircraft and ships

Live positions, past tracks and route prediction for 5 to 60 minutes. The uncertainty area comes from the error measured on that craft's own track once there is enough of it. "Moving together" scores groups by distance, course, speed and time spent together.

![Tracking screen with a predicted route](docs/screenshots/tracking.png)

### Search faces

Search one face across your local index, across social profiles found by name, or through the official FaceCheck.ID and search4faces APIs if you have keys. You fill the local index by adding photos or crawling a site.

![Face search on a NASA crew portrait](docs/screenshots/faces.png)

### Search social media

Bluesky, Mastodon, Hacker News, Telegram channels and Google News directly. Instagram, Facebook, X, TikTok, LinkedIn, Reddit and YouTube through a search engine. Includes sentiment, statistics, saved monitors with alerts, CSV export and a username scan over about 600 sites.

![Social search with sentiment labels](docs/screenshots/social.png)

### Ask the assistant

The model proposes a plan, then a rule-based validator checks it against an [ontology](backend/app/ontology/ontology.yaml) without using the model. Every step that reaches outside the app waits for your approval. Answers cite evidence numbers, and numbers the model made up are removed.

![Assistant waiting for approval](docs/screenshots/approval.png)

### Connect the evidence

A relation cannot enter the graph without evidence. Each case has a timeline and an AI report that cites its sources.

![Relation graph](docs/screenshots/graph.png)

![Case report](docs/screenshots/report.png)

## Commands

| Command | What it does |
|---|---|
| `make up` / `make down` | Start or stop. Run `make up` again after changing `.env` |
| `make logs` / `make ps` | Logs or status |
| `make test` | Unit and integration tests against a separate `cz_test` database |
| `make e2e` | Browser test. Uses the real external services and your OpenAI key |
| `make secrets` | Scans the project for leaked secrets with gitleaks |
| `make reset` | Deletes all data, after asking |

## Settings

All settings are in `.env`. Only the first block of [.env.example](.env.example) is required.

| Setting | Effect |
|---|---|
| `TRACK_AREAS` | Where to follow civilian aircraft. Military aircraft are worldwide |
| `SEA_AREAS` | Where to follow ships with [Open Waters AIS](https://openwaters.io/ais/). No key needed up to 100 square degrees; the default covers the seas around Türkiye |
| `OPENWATERS_TOKEN` | Free personal token, raises the ship area to 400 square degrees |
| `CONTACT` | URL or email sent to data providers in the User-Agent. **Open Waters refuses requests without one from 1 February 2027** |
| `FACECHECK_API_TOKEN` | FaceCheck.ID search, paid. Set `FACECHECK_TESTING_MODE=false` for real results |
| `SEARCH4FACES_API_KEY` | search4faces search, paid |
| `OPENAI_MODEL`, `OPENAI_FAST_MODEL` | Models for the assistant and reports, and for bulk labels |

FaceCheck.ID and search4faces are only tested against recorded response formats, not the live services.

## Use it responsibly

Face search can hurt people. You are responsible for having a lawful basis; in the EU and Türkiye, face vectors are special-category data (GDPR art. 9, KVKK art. 6). These limits are built in:

- Every face search needs a case and a stated basis, and goes into an audit log that the app cannot edit.
- Face alerts work only for yourself and people who gave consent.
- Faces with an estimated age under 21 are not searched or indexed. This protects minors despite estimation error, so some young adults are refused too.
- A match is a candidate until you confirm it. The score measures similarity, not identity.
- Query photos and their vectors are deleted after 48 hours. A face alert keeps its vector until you delete the alert.
- Anyone can be opted out, which deletes their indexed faces and blocks future searches.
- The crawler obeys `robots.txt` and does not touch social networks. Nothing logs in to scrape.

**Do not put this on the internet.** It is built for `127.0.0.1`, with one password and no TLS.

### What leaves your machine

- OpenAI receives post texts, case evidence and your questions to the assistant. It never receives photos.
- Searches go to the sites you search. FaceCheck.ID and search4faces receive only the crop of the face you selected.
- Map tiles come from OpenFreeMap.
- Voice commands use the browser's speech recognition; in Chrome that runs on Google's servers.

## How it is built

```
backend/app/
  ontology/   entity types, relations, tool profiles, plan validator, evidence store
  faces/      insightface + pgvector, crawler, external APIs, opt-out
  social/     sources, people search, sentiment, monitors
  tracking/   live feeds, route prediction, collective movement
  agent/      plan, validation, approval, execution, cited answer
  cases/      cases, timeline, reports
  i18n.py     Turkish messages
frontend/     React, MapLibre, Cytoscape. Turkish text in src/locale.tr.ts
```

Three containers: the app (FastAPI, which also serves the UI), Postgres with pgvector, and SearXNG.

To add an assistant tool, write its profile in `ontology.yaml` and its function in `agent/tools.py`. A UI text without a Turkish version fails the build, and a server message without one fails the tests.

## Data sources and licences

The code is under the [MIT licence](LICENSE). What it uses has its own terms:

| Source | Terms |
|---|---|
| [insightface](https://github.com/deepinsight/insightface) `buffalo_l` model | **Non-commercial research only.** Downloaded at build time, not included here |
| [adsb.lol](https://adsb.lol) | ODbL |
| [Open Waters AIS](https://openwaters.io/ais/faq/license/) | Free for non-commercial use. Volunteer data ODbL, some positions from [AISHub](https://www.aishub.net). Passing raw positions on to others has limits |
| Fintraffic / [digitraffic.fi](https://www.digitraffic.fi) | CC BY 4.0 |
| [OpenFreeMap](https://openfreemap.org), © OpenMapTiles, data from © OpenStreetMap contributors | ODbL |
| [WhatsMyName](https://github.com/WebBreacher/WhatsMyName) | CC BY-SA 4.0, downloaded at run time |

Screenshots contain map and position data from the sources above. The crew portrait is a public-domain NASA photo (S69-31739); NASA does not endorse this project.

This project is not affiliated with Palantir, PimEyes, FaceCheck.ID, search4faces or Social Searcher.
