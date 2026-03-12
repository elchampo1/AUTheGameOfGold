# AU: The Gold Cycle (StackBlitz)

This folder is a StackBlitz-ready React JSX app.

## What It Includes

- `src/App.jsx`: React frontend for both AU modes
- `src/engine/gameController.js`: turn/round controller logic
- `src/engine/pyodideBridge.js`: JS <-> Python bridge
- `src/engine/python/au_gold_rush_sim.py`: existing Gold Rush backend sim (copied)
- `src/engine/python/au_capital_markets_sim.py`: existing Capital Markets backend sim (copied)

## Run Locally

```bash
npm install
npm run dev
```

## StackBlitz

Upload/import the `stackblitz-au` folder. StackBlitz should detect Vite and run with `npm run dev`.

The frontend is JSX/React; backend simulation runs in-browser via Pyodide using the same Python sim logic.
