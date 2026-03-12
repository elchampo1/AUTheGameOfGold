# AU: The Game of Gold

AU is a digital board game prototype with two boards:

- `Gold Rush`
- `The Golden Trade`

The project keeps the Python game engines authoritative and layers a React client on top for play, replay, simulation, and rules.

## Stack

- Frontend: React + TypeScript + Vite + TailwindCSS + Framer Motion
- Backend: FastAPI
- Engines:
  - `/Users/benjaminchinnock/Documents/AU-THEGOLDCYCLE/au_gold_rush_sim.py`
  - `/Users/benjaminchinnock/Documents/AU-THEGOLDCYCLE/au_capital_markets_sim.py`
- API entrypoint:
  - `/Users/benjaminchinnock/Documents/AU-THEGOLDCYCLE/au-engine/engine_api.py`

## Features

- Human vs bots play
- Bots vs bots autoplay
- Replay timeline
- Per-game telemetry charts
- Backend-driven simulation mode
  - single game
  - batch runs
  - win rate / NW tables
  - averaged by-round charts
- Real board and card assets

## Local development

### Backend

```bash
cd /Users/benjaminchinnock/Documents/AU-THEGOLDCYCLE/au-engine
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn engine_api:app --reload --host 127.0.0.1 --port 8000
```

Optional env file:

```bash
cp /Users/benjaminchinnock/Documents/AU-THEGOLDCYCLE/au-engine/.env.example /Users/benjaminchinnock/Documents/AU-THEGOLDCYCLE/au-engine/.env
```

### Frontend

```bash
cd /Users/benjaminchinnock/Documents/AU-THEGOLDCYCLE/au-client
npm install
npm run dev
```

Optional env file:

```bash
cp /Users/benjaminchinnock/Documents/AU-THEGOLDCYCLE/au-client/.env.example /Users/benjaminchinnock/Documents/AU-THEGOLDCYCLE/au-client/.env
```

The app defaults to same-origin API calls in production. In local Vite development it uses the dev proxy in `vite.config.ts`.

## Production build validation

### Frontend

```bash
cd /Users/benjaminchinnock/Documents/AU-THEGOLDCYCLE/au-client
npm run build
```

### Backend

```bash
python3 -m py_compile /Users/benjaminchinnock/Documents/AU-THEGOLDCYCLE/au-engine/*.py
```

## API surface

### Play API

- `POST /api/games`
- `GET /api/games/{game_id}/state`
- `POST /api/games/{game_id}/step`
- `POST /api/games/{game_id}/autoplay`
- `GET /api/games/{game_id}/telemetry`

### Simulation API

- `POST /api/simulations`
- `GET /api/simulations/{job_id}`

Simulation jobs run in-memory on the backend and are intended for showcase/demo scale usage.

## Deploy backend on Render

This repo includes:

- `/Users/benjaminchinnock/Documents/AU-THEGOLDCYCLE/render.yaml`

Recommended steps:

1. Push the repo to GitHub.
2. Create a new Render Blueprint or Web Service from the repo.
3. Use the included `render.yaml`.
4. Set:
   - `AU_CORS_ALLOW_ORIGINS=https://your-au-client.vercel.app`
5. Deploy.

Backend health check:

- `GET /api/health`

## Deploy frontend on Vercel

Recommended project root:

- `/Users/benjaminchinnock/Documents/AU-THEGOLDCYCLE/au-client`

Set environment variable in Vercel:

- `VITE_API_BASE=https://your-au-engine.onrender.com`

Build settings:

- Framework preset: `Vite`
- Build command: `npm run build`
- Output directory: `dist`

This repo includes:

- `/Users/benjaminchinnock/Documents/AU-THEGOLDCYCLE/au-client/vercel.json`

## Notes

- Asset URLs are versioned from file mtimes in the backend manifest so updated board/card art invalidates cleanly.
- The backend still supports serving the built frontend from `au-client/dist` for local single-host testing.
