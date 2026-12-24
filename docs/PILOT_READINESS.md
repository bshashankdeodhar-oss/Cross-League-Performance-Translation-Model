# Pilot hardening and evaluation

This is a research system with a security and evaluation foundation for a controlled pilot. It is not certified production-ready. Commercial data permissions, operational deployment controls, and prospective validation of the serving model remain release gates. A limited retrospective serving release is now qualified for the outputs listed below.

## Configured local pilot

The local pilot is configured in `.pilot/`, using a dedicated SQLite database. Your original project databases are untouched. Docker's PostgreSQL service was unavailable, so this is a loopback-only local setup, not an external club deployment.

Open http://127.0.0.1:5173 and sign in as `pilot-analyst`. The generated password is in `.pilot/credentials.json`; the signing secret is in `.pilot/environment.json`. These files are git-ignored and their directory is restricted to your Windows account, SYSTEM, and Administrators. Do not copy credentials into source files or share the signing secret.

From the repository root:

```powershell
# One-time setup, or safely rerun to migrate and verify a backup without rotating credentials:
.venv/Scripts/python.exe -m scripts.pilot setup

# Build the frontend after frontend changes:
npm --prefix frontend run build

# Start both services hidden, bound to loopback, and wait for readiness:
./scripts/start-pilot.ps1

# Verify named login, a real forecast, audit history, access denials, and frontend HTTP:
.venv/Scripts/python.exe -m scripts.pilot smoke

# Stop only the recorded pilot processes:
./scripts/stop-pilot.ps1
```

If the pilot is already running, the start command refuses to replace the processes occupying its ports. Stop it first to restart. Process records and logs are in `.pilot/`; setup and smoke checks write non-secret result JSON there. The start command does not install dependencies: use `npm ci` in frontend if node_modules is missing. The API uses the current virtual environment and the already-qualified release; setup never silently promotes another model.

Setup creates a consistent SQLite backup before migration on repeat runs, then verifies a second backup by restoring it to a separate file and checking schema revision and club/user/player/prediction counts. Backups and restore-drill files live in `.pilot/backups/` under the same private permissions. Repeat setup preserves existing credentials, club ownership, and prediction history; unexpected existing configuration fails instead of being overwritten.

A live smoke test creates an audited example prediction in the local Pilot Club workspace. It never prints the password or token. This covers HTTP/API integration and static frontend delivery; it does not establish a browser UI acceptance test or readiness for public hosting. Use PostgreSQL, TLS, managed secrets, and gateway controls before any external deployment.

## Required setup

The application does not load .env files automatically. Set environment variables in PowerShell or your deployment secret manager. JWT_SECRET must be private, random, at least 32 characters, and not the example placeholder. Changing it invalidates existing tokens. Never commit it.

```powershell
$env:JWT_SECRET = python -c "import secrets; print(secrets.token_urlsafe(48))"
$env:DATABASE_URL = 'sqlite:///./pilot.db'
$env:CORS_ORIGINS = 'http://localhost:5173,http://127.0.0.1:5173'
$env:ENABLE_DEMO_ACCOUNTS = 'false'
$env:ENABLE_ADMIN_RETRAIN = 'false'
python -m alembic upgrade head
python scripts/load_to_postgres.py
python -m scripts.create_account --club 'Pilot Club' --username pilot-analyst --role viewer
uvicorn api.main:app --port 8000
```

Use PostgreSQL for the deployed pilot. Back up existing databases before upgrading. Revision 002 preserves the legacy lowercase players table, creates the current relational tables where absent, and adds club membership to users and predictions. Existing users and historical predictions remain unassigned: they are inaccessible through authenticated APIs until a reviewed migration assigns ownership. Do not bulk-assign historical predictions to a customer without verifying ownership. Provision new named accounts with private passwords; existing demo accounts are not converted automatically.

Frontend: copy frontend/.env.example to frontend/.env.local, set the API URL, keep VITE_ENABLE_DEMO_LOGIN=false, then run npm ci and npm run dev from frontend. The new sign-in gate uses named accounts. Sign-out reloads the application to clear the previous workspace's rendered state.

Only an isolated demo may enable ENABLE_DEMO_ACCOUNTS=true during seeding and VITE_ENABLE_DEMO_LOGIN=true in the frontend. Demo credentials must never be used for a customer deployment. /health is public; reference data, telemetry, benchmarks, test transfers, prediction, and history require valid sessions. Roles and club membership are checked against the database on every request. Prediction history and prediction counts are club-scoped, including for admins. Admin-triggered global retraining is disabled unless explicitly enabled; do not enable it for customer admins.

## Evaluation

```powershell
python -m src.models.evaluate
```

The evaluation reads dated cross-league transfer pairs, not the seasonless feature dataset. For each of the last two destination seasons it trains fresh candidate models only on earlier destination-season outcomes and removes all held-out player identities from training. Numeric preprocessing is fitted on training data only. Features are explicitly allowlisted source-season statistics plus source/destination league and source position. Target-season statistics are labels only. Invalid season ranges, duplicate identities within a season, negative metrics, and null identifiers are rejected. FBref years-days ages are parsed explicitly.

The report includes per-target MAE/RMSE against carry-forward and league-strength baselines, classifier AUC/Brier scores against a training-prevalence Brier baseline, sample counts, split metadata, package versions, configuration, and input checksum. Folds with fewer than 30 test pairs are flagged and do not publish performance metrics. Missing target values are excluded per metric and sample counts are shown. Forecasts are in evaluation/backtest_report.csv; protocol metadata is in evaluation/metrics.json. The dashboard shows the actual candidate errors without converting MAE into an accuracy percentage.

The research report still includes all six candidate outputs; it does not certify all of them for serving. The serving release has its own qualification manifest and only exposes outputs that pass its gates. The public prediction path now requires an active qualified artifact and never falls back to legacy models. Existing adaptation retraining rejects seasonless feature joins instead of matching arbitrary seasons by player name. Consequently the legacy full training pipeline may stop at adaptation until season-aware features are supplied.

Limitations: season boundaries approximate availability dates; exact transfer dates are unavailable. Source data may omit low-minute failures and have provider/identity errors. The latest season is sparse. Annual source/destination pairing does not validate in-window transfers. No uncertainty-coverage claim is made. Further experiments need a new untouched future test window; these reported windows must not become repeated tuning targets.

## Checks and remaining release gates

```powershell
python -m pytest tests -q
cd frontend
npm test
npm run build
npm run lint
```

Tests use temporary databases, never the repository's existing database. They cover invalid/expired/missing tokens, deleted or unassigned users, database-authoritative roles, cross-club history isolation, disabled retraining, schema upgrades, temporal/player separation, and target-feature exclusion.

Before a customer deployment: obtain commercial training/output rights; collect a representative outcome dataset including unsuccessful/low-minute transfers; obtain prospective validation and calibrated uncertainty for the qualified serving model; configure TLS, managed secrets, login throttling at the gateway, backup/restore drills, operational logging/alerts, and dependency review. The current local token storage should also be reviewed for the deployment's session threat model. No external deployment or migration of your existing database was performed by this change.


## Qualified serving release

```powershell
python -m src.models.release
```

This command uses the same transfer split, preprocessing, regressor builder, clipping, and metric calculation as the rebuilt evaluator. It chooses the latest destination season with at least 100 cases, purges held-out players from training, and freezes the fitted pre-holdout models. It does not refit them using held-out outcomes after qualification. The serialized artifact is reloaded, prediction parity is checked exactly, and its metrics are measured again before activation.

The primary goals/90 model must improve MAE by more than 5% against both carry-forward and league-adjusted baselines, with at least 100 test cases and 50 training pairs. Each secondary output must independently beat both baselines on at least 100 cases. A failed primary gate leaves the active pointer unchanged. Outputs that fail their individual gate are unavailable.

The current 2024-2025 qualification uses 754 training pairs and 137 held-out transfers, with no shared player URLs. Qualified outputs are goals/90, assists/90, xG/90, and progressive passes/90. xAG and progressive carries are withheld. Adaptation/risk probabilities, minutes forecasts, intervals, SHAP explanations, and tactical effects are also withheld: they have not been qualified for this model. Selecting a destination club is descriptive and does not alter forecasts. This release supports cross-league scenarios with a unique dated source profile and at least 600 source minutes.

This is retrospective pilot qualification, not new independent evidence: the evaluation windows and candidate results were inspected before the promotion policy was introduced. Do not advertise these gates as preregistered or the results as prospective. A new future-window evaluation and uncertainty analysis are still required before wider deployment. The latest season has only one recorded transfer and cannot establish performance.

Artifacts live in models/releases/<release_id>/bundle.joblib with validation.json. models/releases/active.json is changed atomically only after qualification succeeds. Keep these files private and deployment-controlled: joblib loads trusted local Python artifacts. Loading checks the artifact checksum, release ID, and exact sklearn/pandas/numpy versions; incompatible or missing releases fail closed. Keep a copy of the previous active.json and its release directory for rollback, and restore that pointer only after checking the matching validation manifest and artifact. The model artifact includes an immutable dated profile snapshot, so the same model and source season reproduce the same result.

POST /predict accepts an optional source_season (YYYY-YYYY). By default the model uses the latest unambiguous season with at least 600 minutes in the requested source league. When the source league is omitted, a tie across leagues needs an explicit choice. Explicit years never fall back. The partial 2025/26 snapshot tops out at 450 minutes. Responses show the actual source season, team, minutes, observed rates and model release. Ambiguous identities, split team seasons within the league and invalid destinations are rejected.

GET /players returns one entry per player and source league, with eligible season records ordered newest first. Search is accent insensitive. GET /predictions/history reopens the saved forecast, including its original release. A missing historical source metric displays as a dash. The authenticated workspace is a single page with player search, scoring leaders, a comparison, printable reports and a model explanation.

Before using an existing database with the new API, run python -m alembic upgrade head to apply revision 003. It adds nullable model-release, source-season, and full-payload fields to prediction audits without changing historical ownership. New predictions persist their exact response payload and provenance. History exposes the release ID and source season within the authenticated club. Old predictions retain null provenance; they are not retroactively certified.

End-to-end tests build a fresh qualified artifact in a temporary directory, check the serving adapter against at least 100 historical held-out profiles, then run real login, real prediction, audit persistence, and cross-club history checks using an isolated database. HTTP transport is exercised through FastAPI TestClient; this is not a browser automation or deployed infrastructure test.

The promotion command also checks the complete serving source-profile adapter before activation: 122 of the 137 historical cases have an unambiguous supported source profile. The remaining 15 are rejected and counted by reason in the manifest. Per-target gates must pass again on this supported subset; its goals/90 MAE is 0.0817 against 0.0992 carry-forward and 0.0982 league-adjusted. Report this subset denominator alongside its scores, rather than mixing it with the full 137-case research backtest. Loading verifies the validation-manifest checksum and the evaluator/serving implementation fingerprints as well as the model checksum. Code changes require a new qualification run.
