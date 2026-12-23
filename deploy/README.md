# Managed deployment: reusable, sign-in protected pilot

This package targets Render managed web hosting and managed PostgreSQL, without requiring a customer or custom domain. The Docker image is portable to another managed container host. No cloud resources have been created, and no local pilot data or credentials are exported.

## Prepared topology

Browser → Render-managed HTTPS → one non-root Python web container → private managed PostgreSQL.

The image builds the React frontend with `/api` as its API base, serves it from the same origin as the backend, and disables demo login. API requests remain authenticated and club-scoped. There is no public signup, shared demo account, or default password. The free-plan setup creates one private Internal Demo workspace with username pilot-owner and a password generated in Render secrets. Create separate workspaces when clubs arrive.

`render.yaml` declares:

- A single web instance and a private PostgreSQL 16 database in the same region.
- A generated JWT signing secret and injected internal database URL; neither is in source control.
- `PGSSLMODE=require` so the internal PostgreSQL connection cannot fall back to plaintext.
- Public database access disabled with an empty IP allowlist.
- Serialized startup migrations and initial reference-data seeding, plus optional one-time private owner provisioning.
- `/ready` checks that verify database connectivity, schema revision, and the qualified model artifact.
- Manual deployments, with automatic deployments switched off.

Render manages certificates, renewal, and HTTP-to-HTTPS redirects on its assigned `*.onrender.com` address. A custom domain can be added later. Internal PostgreSQL TLS uses the provider's self-signed certificate: `sslmode=require` encrypts it but does not authenticate a public CA chain. This setting is specific to the private Render connection. For another provider, use its authenticated TLS settings (`verify-full` and its CA when supported).

The Blueprint now targets free web hosting and free PostgreSQL in Frankfurt. This is a $0 compute evaluation target, not a permanent customer deployment: the web service sleeps after inactivity, included usage limits apply, and the database expires after 30 days. Export or upgrade before expiry; no automatic paid upgrade is authorized. Free plans are not high availability and have no persistent backup/PITR entitlement. Monitor the 512 MB web instance for memory pressure; upgrade only after reviewing measured need and price.

## Release and build behavior

Build with:

```sh
docker build -f deploy/Dockerfile -t transferworth-pilot .
```

The build context excludes `.pilot`, environment files, local databases, node_modules, and local model artifacts. The image copies only the required source and reference datasets. It installs pinned inference dependencies and re-qualifies the model inside Linux, including serialized-artifact and source-adapter gates. This avoids accepting a Windows artifact against Linux source checksums/package versions. A qualification failure fails the image build; the existing local active release is untouched. The image's `/app/qualification.json` and `models/releases/*/validation.json` retain its evidence.

The serving process runs as UID 10001. Source code and model artifacts remain root-owned. Only logs/evaluation directories and the container's temporary area need writes. The runtime imports no legacy LightGBM/SHAP training stack. Database credentials are supplied at runtime, never during image build.

The production launcher requires PostgreSQL, HTTPS public-origin configuration, encrypted database connections, and disabled demo/retraining flags. Render supplies `RENDER_EXTERNAL_URL`; another host must supply `PUBLIC_ORIGIN=https://your-assigned-hostname`. `DATABASE_URL_FILE` and `JWT_SECRET_FILE` are supported for secret-file injection, mutually exclusive with their direct environment variables.

## Launch steps once hosting details are supplied

1. Commit the deployment changes, source data required for model qualification, and the frontend lockfile to the chosen repository/branch. Verify that the dataset's permission terms permit this hosting and intended use. Do not commit `.pilot`, account passwords, local backups, or environment files.
2. Connect the repository to your Render workspace. Create a Blueprint using `render.yaml`. Review the plan, region, monthly cost, and public database allowlist before approving resource creation. If using an existing database, take a provider backup before applying migrations.
3. Wait for the Linux image build, startup migration/seeding, and readiness check. Free web instances do not support pre-deploy commands or interactive Shell access; initialization is serialized with a PostgreSQL advisory lock. The service receives an HTTPS `onrender.com` URL. No DNS changes or customer details are needed.
4. In Render's service Environment page, privately reveal/copy the generated `BOOTSTRAP_PASSWORD` and sign in as `pilot-owner`. Store it in your password manager; do not paste it into chat or GitHub. The initial workspace is `Internal Demo`, not a customer workspace. Startup creates the account only if absent, verifies existing membership/role, and never resets an existing password. Do not regenerate this secret expecting a password reset. The account is a viewer; global retraining stays disabled.

   On a later paid service with Shell access, provision distinct workspaces with:

   ```sh
   python -m scripts.create_account --club 'Club Name' --username chosen-user --role viewer
   ```

5. Run the external acceptance check from a trusted machine:

   ```sh
   python -m scripts.check_deployment --url https://ASSIGNED-NAME.onrender.com --username your-chosen-username
   ```

   It validates the HTTPS certificate and hostname, readiness, named login, a qualified real forecast, persisted audit history, denied anonymous access, and security headers. It prompts for the password and does not print tokens. It creates one audited example prediction in that account's workspace.
6. Confirm production `/api/docs` and `/api/openapi.json` are unavailable, database external access remains disabled, and backups/restore testing are configured before inviting outsiders.

## Security controls and boundaries

The managed entrypoint serves the UI and `/api` together. It restricts Host to the configured public hostname, caps submitted request bodies at 64 KiB (including streamed bodies), sets a restrictive script policy and security headers, disables caching of responses, and returns JSON 404s for missing API routes rather than HTML. Browser font/logo requests retain their existing Google Fonts/ESPN origins.

Login attempts are bounded to 8 per username per minute and 120 total per process per minute. This deliberately does not trust arbitrary client forwarding headers. The limiter is bounded in memory and resets on process restart; shared egress users and abusive requests can consume the global allowance. Keep one process and one service instance. Before horizontal scaling or a higher-risk public launch, move limits to a shared Redis/gateway service and add stronger identity controls such as MFA/SSO. The current browser token storage also needs review for those deployments. Platform TLS termination is assumed; do not expose this HTTP container directly to the internet.

The supplied database credential is the managed database owner used for migrations and runtime; public database access is blocked, but this is not a separate DML-only runtime role. Before storing real customer data, split migration/runtime roles, verify backup restoration, enable monitoring, and review database privileges. The application's club-level authorization is enforced independently of database roles.

No prediction intervals, risk probabilities, or club-specific effects become qualified just because the app is hosted. The release remains a limited retrospective research pilot, pending future-window validation and commercial data rights.

## Backups, migration, and rollback

Use the provider's paid backup/PITR capability, confirm its retention in the selected plan, and arrange an off-provider copy if required. A restore drill must use a separate database, verify schema, user/club counts, prediction payloads, and club isolation, and only then be considered successful. Do not restore over the live database as a test. Raw local SQLite copies are not PostgreSQL backups. For manual exports use the provider's supported `pg_dump` procedure and `pg_restore` into an isolated destination.

Keep the previous deployed image available for rollback. Startup migrations preserve existing ownership and provenance; schema downgrades intentionally fail rather than delete them. An application rollback does not undo database changes: verify schema compatibility or use a reviewed database recovery plan. Do not rotate JWT_SECRET during ordinary redeploys; deliberate rotation invalidates active sessions.

## Verification available before deployment

```sh
python -m pytest tests -q
npm --prefix frontend test
npm --prefix frontend run build
```

`.github/workflows/deployment.yml` builds the exact Linux container on a GitHub-hosted runner and exercises an isolated PostgreSQL 16 service using `scripts.check_postgres`. The check covers real migrations, seeding, login, prediction, stored provenance, static UI, and cross-club isolation. Its database name must end in `_test`, `APP_ENV=test` is required, and credentials are ephemeral CI-only values. PostgreSQL TLS is disabled only for that isolated CI service; the production guard is tested separately and requires TLS. The workflow does not deploy anything.

The local Docker daemon was unavailable during preparation. Therefore Linux image construction, PostgreSQL integration, platform configuration, real public TLS, and provider backups must still pass on CI/the selected host. Local unit/ASGI tests do not establish those checks.

## Details still needed

- Render workspace/account access, or a different managed-host choice.
- The Git repository and branch to deploy, including authorization to push these changes if you want that handled here.
- A monthly spend cap and preferred region/data-residency requirements (or acceptance of the reviewable defaults).
- Your chosen owner/demo username when provisioning the first internal workspace. No customer, custom domain, SMTP account, or billing integration is needed yet.

Do not paste API tokens, account passwords, database URLs containing passwords, or private SSH keys into chat. Use the provider's account connection and secret manager.

Reference documentation: [Render web services and TLS](https://render.com/docs/web-services), [Blueprint specification](https://render.com/docs/blueprint-spec), [private PostgreSQL connections and SSL modes](https://render.com/docs/postgresql-creating-connecting), and [PostgreSQL backup/restore](https://www.postgresql.org/docs/16/backup-dump.html).

Free-plan reference: https://render.com/docs/free . Set a calendar reminder before the 30-day database expiry; this package does not schedule or purchase an upgrade.
