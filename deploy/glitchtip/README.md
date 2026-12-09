# GlitchTip for CIXCI (errors.cixci.com)

Self-hosted error tracking. One GlitchTip instance on the application server collects
errors from both environments; inside GlitchTip you filter by environment (`test` or
`live`). GlitchTip is open source and self-hosting has no licence cost.

- Runs beside the application in its own Docker Compose project, with its own PostgreSQL
  and volumes. It does not touch the CIXCI database (Cloud SQL).
- Reached only through nginx at `https://errors.cixci.com`; the container listens on
  `127.0.0.1:8010`.
- No mail server is configured: emails (invitations, password resets, alerts) are written
  to the container log instead of being sent.
- Measured on a local run of this compose file (GlitchTip 6.2.6): about 250 MB of memory
  for the three containers when idle.

## What is sent to GlitchTip

Backend (`backend/config/error_reporting.py`) and frontend
(`frontend/src/lib/errorReporting.ts`) send the error, its stack trace, the URL path and
method, and the environment name. They do not send request bodies, cookies, the
`Authorization` / `X-API-Key` headers, query-string values that look like credentials,
local variable values, console output, or who the user is. Company API keys and bearer
tokens inside an error message are masked. Errors only: no performance tracing, no
session tracking, no session replay.

## One-time setup on the server

DNS first: an **A record** `errors.cixci.com` → `34.70.87.253` (the address
`testnew.cixci.com` and `livenew.cixci.com` resolve to).

1. Start GlitchTip. The repository is already on the server; use either checkout:

   ```bash
   cd /srv/cixci/live/deploy/glitchtip
   cp .env.example .env
   # put a value in each of the two secrets:
   echo "secret key:  $(openssl rand -hex 32)"
   echo "db password: $(openssl rand -hex 32)"
   nano .env
   sudo docker compose up -d
   sudo docker compose ps          # postgres healthy, web and valkey running
   curl -I http://127.0.0.1:8010/  # HTTP 200 after about half a minute
   ```

2. nginx. `nginx/cixci.conf` in the repository now has a third server block for
   `errors.cixci.com`. Add that block to the site file in use on the server,
   `/etc/nginx/sites-available/cixci` (that file also holds the certificate lines certbot
   wrote for the other two sites, so add the block rather than replacing the file), then:

   ```bash
   sudo nginx -t && sudo systemctl reload nginx
   ```

3. HTTPS, after the DNS record has spread:

   ```bash
   sudo certbot --nginx -d errors.cixci.com
   ```

4. First account. Open `https://errors.cixci.com` **straight away** and register: sign-up
   is closed, but GlitchTip lets the very first account register and create the first
   organization. Create the organization (for example `CIXCI`).

5. Projects. In the organization create two projects:

   | Project | Platform | Used by |
   | --- | --- | --- |
   | `cixci-backend` | Django | backend, Celery worker and beat of test and live |
   | `cixci-frontend` | React | the web app of test and live |

   Each project shows its **DSN** under Settings → Projects → the project. One DSN per
   project serves both environments.

6. Connect the application. In **both** `/srv/cixci/test/test.env` and
   `/srv/cixci/live/live.env` add the same two lines:

   ```bash
   GLITCHTIP_DSN=<DSN of cixci-backend>
   VITE_GLITCHTIP_DSN=<DSN of cixci-frontend>
   ```

   `ENV_NAME` in each file (`test` / `live`) becomes the environment name in GlitchTip.
   Then rebuild each environment the usual way; the frontend must be rebuilt too because
   its DSN is built in:

   ```bash
   cd /srv/cixci/test && sudo docker compose -f docker-compose.prod.yml --env-file test.env up -d --build
   cd /srv/cixci/live && sudo docker compose -f docker-compose.prod.yml --env-file live.env up -d --build
   ```

7. Check. In GlitchTip open Issues and choose the environment filter. To see an event
   arrive from the test backend:

   ```bash
   sudo docker exec cixci_backend_test python -c "import django; django.setup(); import sentry_sdk; sentry_sdk.capture_message('GlitchTip check from test'); sentry_sdk.flush()"
   ```

   If nothing arrives, the backend container cannot reach `https://errors.cixci.com`;
   check with `sudo docker exec cixci_backend_test python -c "import urllib.request; print(urllib.request.urlopen('https://errors.cixci.com/api/settings/').status)"`.

## Later

- **More people.** Invite them in GlitchTip (organization → Members). With no mail server
  the invitation is not emailed; read the link from the log:
  `sudo docker compose logs web | grep -i -A20 invit`. To send real email, set
  `GLITCHTIP_EMAIL_URL` in `.env` to an SMTP URL and run `sudo docker compose up -d`.
- **Alerts.** Without a mail server GlitchTip cannot email alerts; a project alert can post
  to a webhook instead (Project settings → Alerts).
- **How long events are kept.** `GLITCHTIP_RETENTION_DAYS` in `.env` (90).
- **Upgrade.** `sudo docker compose pull && sudo docker compose stop && sudo docker compose up -d`.
  Database migrations run by themselves. The image tag `glitchtip/glitchtip:6` follows
  version 6; a move to a later major version is a deliberate edit of the compose file.
- **Backup.** The data is in the Docker volumes `cixci-glitchtip_pg-data` (database) and
  `cixci-glitchtip_uploads`. A database dump:
  `sudo docker compose exec postgres pg_dump -U glitchtip glitchtip > glitchtip.sql`.
- **Turn reporting off** for an environment: empty the two DSN lines in its env file and
  rebuild. GlitchTip itself: `sudo docker compose down` (data stays in the volumes).
- **Disk.** GlitchTip's own guidance is about 30 GB for a million events a month; CIXCI
  sends errors only, far below that. Watch the server's free disk and memory after the
  first days.
