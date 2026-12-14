# Loan Simulator — Frontend

React + TypeScript + Vite frontend for the loan simulator. All financial
calculations happen in the backend; this app only collects inputs, calls the
API, and formats results (dashboard, Recharts charts, transaction ledger,
CSV/Excel/PDF export).

## Run

Start the backend first (from `../backend/`):

```bash
uvicorn app.main:app --reload --port 8000
```

Then, from this `frontend/` folder:

```bash
npm install
npm run dev        # http://localhost:5173
```

Other scripts: `npm run build` (type-check + production build to `dist/`),
`npm run preview` (serve the production build on port 5173).

## Configuration

The API base URL comes from `VITE_API_URL` (default `http://localhost:8000`).
Copy `.env.example` to `.env` to override it. Note this is a Vite build-time
variable: for Docker/production builds it must be set at build time
(`docker build --build-arg VITE_API_URL=... .`, see `Dockerfile`).
