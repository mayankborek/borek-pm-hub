# Main instance on Azure

The `main` branch runs in its own resource group, separate from dev (`dev-borek-flow`).

| Resource | Name | Notes |
|---|---|---|
| Resource group | `borek-pm-hub` | West Europe, subscription "Azure subscription 1" |
| Container app | `borek-pm-hub` | `web` (nginx + frontend) and `api` (gunicorn) in one replica; autoscale 1-3 replicas on HTTP load |
| Migration job | `borek-pm-hub-migrate` | `migrate.sh`: `alembic upgrade head`, then the SQL files of `supabase/migrations/`, then `scripts.bootstrap_users`; run before every rollout |
| Database | `borek-pm-hub-db` | PostgreSQL 16 Flexible Server, Burstable B1ms, 32 GB, 7-day backups |
| Registry | `borekpmhub` | ACR Basic |
| Secrets | `borek-pm-hub-kv` | `database-url`, `secret-key`, `postgres-password`, `breakglass-password` |
| Attachments | `borekpmhubfiles` / share `uploads` | Mounted at `/app/uploads` |
| Logs | `borek-pm-hub-logs` | 30 days, 0.5 GB daily cap |
| Deploy identity | `borek-pm-hub-github` | GitHub OIDC, `refs/heads/main` only |

Site: https://borek-pm-hub.grayriver-6ec18789.westeurope.azurecontainerapps.io

## Deployment

`.github/workflows/deploy-main.yml` runs after CI passes on a push to `main` (or by hand from the
Actions tab): it builds both images, runs the migration job, rolls the container app to the new
images and checks the public site.

## Settings (the `.env` of this instance)

There is no `.env` file on the server: settings are environment variables of the container app
(`api` container) and the migration job; secrets are in Key Vault. To add or change them, put the
values in `.env.live` in the repository folder (git-ignored, never commit it), using the names
from `live.env.example`, then run:

```bash
az login
bash deploy/azure/set-env.sh --file .env.live
# or single values:  bash deploy/azure/set-env.sh MAIL_MODE=graph
```

`SECRET_KEY`, `MAIL_CLIENT_SECRET`, `AI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` and the bootstrap passwords go to Key Vault automatically.
`DATABASE_URL`, `POSTGRES_PASSWORD`, `AUTH_MODE`, `ENVIRONMENT` and the ports are managed here
and skipped. Deployments keep these settings.

`nginx.conf` replaces `frontend/nginx.conf` in the web image only because the API is reached on
`127.0.0.1:8000` inside the replica instead of the `api` host name of Docker Compose.
