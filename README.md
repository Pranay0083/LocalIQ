# LocalIQ — Neighbourhood Quality Reports

A multi-agent system that writes a scored, fully cited quality report for any of 34 Bengaluru
localities, shaped to who is asking (family with kids, bachelor, investor, ...).

[![CI](https://github.com/Pranay0083/LocalIQ/actions/workflows/ci.yml/badge.svg)](https://github.com/Pranay0083/LocalIQ/actions/workflows/ci.yml)

![Demo: pick a scoring lens and a locality, the agents run, the report renders with scores and sources](docs/media/demo.gif)

Every number on screen traces back to a source retrieved during the run; missing data is shown as
missing, never averaged away; and the cost of each report is metered to the token.

```bash
cp backend/.env.example backend/.env   # add one LLM key, see "Choosing an LLM provider"
docker compose up --build              # http://localhost:3000
```

| | |
|---|---|
| Backend | FastAPI · MongoDB (Motor) · LangGraph |
| Frontend | React 19 · Tailwind · Recharts |
| Agents | intake → 4 parallel collectors → verifier → scorer → synthesiser → presenter |
| Data | OpenStreetMap Overpass · OpenWeather AQI · Google News RSS + publisher pages · Wikipedia · Reddit |
| LLMs | Groq (`gpt-oss-20b` / `gpt-oss-120b`) or any OpenAI-compatible API, switched by env |
| Quality | 66 golden eval checks · 44 unit tests · 82 API tests · CI on every push |

A full report page, top to bottom: [screenshot](project/screenshots/web/light/05-report.png).
Architecture, data model, API reference, cost model and test strategy live in
[`project/docs/`](project/README.md).

## Code map

```
backend/
├── server.py                  ASGI entry (uvicorn server:app)
├── app/
│   ├── main.py, bootstrap.py  FastAPI app; startup: indexes, demo users, city stats
│   ├── config.py, db.py       settings from .env; Motor client and indexes
│   ├── agents/                LangGraph report graph, collectors, verifier, scorer, presenter, advisor
│   ├── services/llm/          provider routing (Groq / OpenAI-compatible), retries, cost ledger
│   ├── services/              research retrieval, geo (OSM), air, dossier cache, city stats
│   ├── routers/               auth, reports, share, community, contribute, billing, evals
│   ├── rubric.py              modules, personas, weights, scoring and freshness policy
│   └── evals/                 golden dataset and runner
├── scripts/                   warm.py · seed.py · run_evals.py
├── seed/corpus.json.gz        the shared 34-locality corpus
└── tests/                     HTTP API suite; tests/unit/ holds the pure-logic unit tests
frontend/src/
├── pages/                     one file per route; landing/ holds the landing page, its CSS and data
├── components/                layout/ · report/ · community/ · ui/
├── context/AuthContext.jsx    session
└── lib/api.js                 axios client, formatting helpers
```

## Run it locally

Prerequisite: Docker. One command builds and starts MongoDB, loads the 34-locality corpus, then
runs the backend and the frontend:

```bash
cp backend/.env.example backend/.env   # then add an LLM key (see below)
docker compose up --build
```

| URL | |
|---|---|
| http://localhost:3000 | the app |
| http://localhost:8001/api/health | backend health check |

The corpus is loaded only into an empty database, so restarting never overwrites fresher data.
`docker compose down` stops everything; add `-v` to also delete the database volume.
Without any key the app still runs: OpenStreetMap layers are collected and scored, and the
narrative and web-research layers are shown as unavailable.

<details>
<summary>Without Docker for the app (hot reload while developing)</summary>

Needs [uv](https://docs.astral.sh/uv/) and Node 20+.

```bash
docker compose up -d mongo                                   # just the database

cd backend
uv venv --python 3.11 && source .venv/bin/activate
uv pip install -r requirements.txt
cp .env.example .env                                         # add an LLM key
python scripts/seed.py import                                # load the 34-locality corpus
uvicorn server:app --port 8001 --reload

cd frontend                                                  # new terminal, from the repo root
cp .env.example .env
corepack yarn install
corepack yarn start                                          # http://localhost:3000
```

</details>

Demo accounts are created on startup:

| Email | Password | Plan |
|---|---|---|
| `pro@localiq.in` | `pro12345` | Pro (unlimited reports, compare, recommend) |
| `buyer@localiq.in` | `buyer123` | Free (5 reports) |
| `admin@localiq.in` | `admin123` | Admin |

## Choosing an LLM provider

The agents ask for a *fast* and a *smart* model; the provider decides which ids those are.

| Setup | `.env` |
|---|---|
| Groq (default) — also provides hosted web search | `LLM_PROVIDER=groq` · `GROQ_API_KEY=...` |
| Any OpenAI-compatible API | `LLM_PROVIDER=openai` · `OPENAI_BASE_URL=...` · `OPENAI_API_KEY=...` · `OPENAI_MODEL_FAST=...` · `OPENAI_MODEL_SMART=...` |

Without a Groq key, web research runs on the built-in retrieval pipeline (Google News RSS,
Wikipedia, Reddit) and the configured model only extracts facts from the fetched pages. A model
served from `localhost` (Ollama, LM Studio) is metered at $0.

Presets that work well (model ids current as of November 2026):

| Preset | Cost | `.env` |
|---|---|---|
| Groq, paid Developer tier | ~$1 for 15 reports | `LLM_PROVIDER=groq` · `GROQ_API_KEY=...` |
| Gemini free + Groq free for search | $0, free-tier prompts may be used for training | `LLM_PROVIDER=openai` · `OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/` · `OPENAI_MODEL_FAST=gemini-3.5-flash-lite` · `OPENAI_MODEL_SMART=gemini-3.5-flash-lite` · `GROQ_API_KEY=...` |
| OpenRouter | pay-as-you-go, cents | `LLM_PROVIDER=openai` · `OPENAI_BASE_URL=https://openrouter.ai/api/v1` · `OPENAI_MODEL_FAST=openai/gpt-oss-20b` · `OPENAI_MODEL_SMART=openai/gpt-oss-120b` |
| Ollama, fully offline | $0, slow on 8 GB machines; fine for chat | `LLM_PROVIDER=openai` · `OPENAI_BASE_URL=http://localhost:11434/v1` · `OPENAI_MODEL_FAST=qwen3:4b` · `OPENAI_MODEL_SMART=qwen3:4b` |

Groq's free tier caps each model at 8K tokens per minute, which is smaller than a research-extraction
request; on that tier the oversized calls fall through to the OpenAI-compatible provider.

## Data

The locality corpus (OSM geometry, air quality and web-research layers per locality) is cached in
MongoDB and shared by every user, so a warm report costs one synthesiser call. The committed seed
file holds the OSM layer for all 34 localities, collected on 2026-12-26 and fresh for 30 days; air and
web layers are collected once keys are set.

```bash
python scripts/warm.py geo        # free layers (OSM + AQI) for all 34 localities
python scripts/warm.py geo --delay 8   # same, one at a time with backoff (how the seed is refreshed)
python scripts/warm.py web 6      # web-research layers for the first 6 localities
python scripts/seed.py export     # snapshot the corpus to backend/seed/corpus.json.gz
```

With the Docker stack, run the same scripts inside it, e.g.
`docker compose run --rm backend python scripts/warm.py geo`.

Layers expire on a per-domain freshness policy (AQI 6 h, news 7 days, OSM 30 days); a report on a
stale layer re-collects it.

## Tests

```bash
cd backend
ruff check .                                   # lint
python -m pytest tests/unit                    # unit tests: rubric, persona shaping, verifier, citations
python scripts/run_evals.py                    # 66 golden evals, no LLM (needs MongoDB running)
python -m pytest tests --ignore=tests/unit     # 82 API tests against a running backend on :8001
python -m pytest tests --ignore=tests/unit -m "not needs_keys"   # the 43 that need no API keys
```

API tests that generate a report, call the LLM or create a Razorpay order are marked `needs_keys`.
[CI](.github/workflows/ci.yml) runs lint, unit tests, golden evals and every key-free API test
against a real MongoDB, plus the frontend lint and production build, with no secrets.
