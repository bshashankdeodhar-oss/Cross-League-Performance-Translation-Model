# TransferWorth frontend

React dashboard for cross-league player projections, transfer benchmarks, and scenario exploration.

From the repository root, start the backend after installing Python dependencies and seeding the database (see the root README):

```powershell
uvicorn api.main:app --reload --port 8000
```

In another terminal:

```powershell
cd frontend
npm ci
npm run dev
```

Open the local URL printed by Vite. The API defaults to http://127.0.0.1:8000. To use another backend, copy .env.example to .env.local and edit VITE_API_BASE_URL before starting Vite.

Sign in with a provisioned club account. Demo auto-login is disabled by default. Only for an isolated demo, enable VITE_ENABLE_DEMO_LOGIN=true and seed backend demo accounts explicitly. Concurrent demo API calls wait for the same login request. Sessions rejected by the backend return to sign-in.

Only in explicit demo mode, when the API is unavailable, the predictor can display illustrative results for bundled player presets. Production fails closed without simulated forecasts. These are labeled Offline Fallback and are not live model inference. Offline club choices come from the bundled league mapping, which can include historical teams; unknown team strength uses a neutral 1.0 multiplier. A player without an offline preset requires the backend. API validation and authentication failures display errors rather than simulated results.

Checks:

```powershell
npm test
npm run lint
npm run build
```

Tests use Node's built-in runner and mocked HTTP transport, so they require no running API or database. They cover authentication ordering, retries, offline league choices, and validation error formatting.

The production prediction response identifies its model release and dated source season. Only individually qualified goals, assists, xG, and progressive-pass forecasts are shown; unsupported risk scores and intervals are unavailable. Source season can be specified in the prediction form. See ../docs/PILOT_READINESS.md for promotion and migration commands.
