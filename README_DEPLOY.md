# Remake_X Deployment Guide

**Honest launch path: one VPS + Docker Compose.** That is the supported
production setup. Kubernetes manifests exist in `k8s/` but are **deferred**
(see last section) — they are not a complete, tested deployment.

## How releases work

1. Push to `master` → CI runs lint + tests, then builds and pushes
   `ghcr.io/official-noman/remake_x:<git-sha>` and `:latest` to GHCR.
2. On the VPS you pull a specific tag, run migrations + collectstatic as
   one-off containers, then start the stack. Deploy is manual
   (GitHub Actions → "Deploy (manual)" → pick the tag), never automatic.

## One-VPS production (Docker Compose)

Prerequisites: a VPS (2 vCPU / 4 GB is comfortable; 1 vCPU / 2 GB works),
Docker with Compose v2 (`docker compose version`), DNS pointing at the VPS
if you have a domain, firewall allowing only 22/80/443.

```bash
git clone https://github.com/official-noman/Remake_X.git /opt/remake_x
cd /opt/remake_x
cp .env.example .env   # then edit with REAL values, see below
```

### `.env` (production values)

```ini
DEBUG=False
SECRET_KEY=<long random value, unique to production>
ALLOWED_HOSTS=your-domain.example,www.your-domain.example
POSTGRES_USER=remake_user
POSTGRES_PASSWORD=<strong password>
POSTGRES_DB=remake_db
DATABASE_URL=postgres://remake_user:<same password>@db:5432/remake_db
REDIS_URL=redis://redis:6379/0
CELERY_BROKER_URL=redis://redis:6379/0
# plus Odoo / Stripe / Groq keys as needed
```

Notes: `db` and `redis` are compose service names — the database and Redis
publish **no ports** to the host; only nginx publishes 80/443. Never commit
`.env` (it is gitignored; `.env.example` is the only env file in git).

### Deploy / upgrade

```bash
cd /opt/remake_x
export IMAGE_TAG=<git-sha>     # pin a known-good tag; omit for latest
docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml run --rm web python manage.py migrate --no-input
docker compose -f docker-compose.prod.yml run --rm web python manage.py collectstatic --no-input
docker compose -f docker-compose.prod.yml up -d
curl -fsS http://127.0.0.1/healthz    # liveness
curl -fsS http://127.0.0.1/readyz     # readiness (DB/Redis)
```

`make prod` runs exactly this sequence. Migrations/collectstatic run
**before** `up -d` so new code never serves against an old schema.
`docker-compose.prod.yml` is standalone — do **not** combine it with
`docker-compose.yml` (that would re-expose dev bind mounts and ports).

### TLS (HTTPS)

Port 443 is published but nginx serves HTTP only until you enable the
commented TLS server block in `nginx/nginx.conf`:

1. Point DNS at the VPS; set `server_name` in the TLS block to your domain.
2. Uncomment the `certbot_www` volume + `/.well-known/acme-challenge/`
   location, start the stack, then issue a cert with certbot webroot mode.
3. Uncomment the `/etc/letsencrypt` volume mount in
   `docker-compose.prod.yml` and the TLS server block in `nginx.conf`.
4. `docker compose -f docker-compose.prod.yml exec nginx nginx -t`, then
   restart nginx; make the port-80 server redirect to HTTPS.
5. Renewal: `certbot renew` on a cron/systemd timer + nginx reload.

Until TLS is on, do not take real payments/logins over plain HTTP.

### Backups (do this before real users)

Daily `pg_dump` + media archive, copied **off the VPS** (another server or
object storage). Example cron on the VPS (`crontab -e`, 03:15 daily):

```cron
15 3 * * * cd /opt/remake_x && docker compose -f docker-compose.prod.yml exec -T db pg_dump -U remake_user remake_db | gzip > /opt/backups/remake_db-$(date +\%F).sql.gz
20 3 * * * docker run --rm -v remake_x_media_volume:/media:ro -v /opt/backups:/backup alpine tar czf /backup/media-$(date +\%F).tar.gz -C /media .
30 3 * * * find /opt/backups -name '*.gz' -mtime +14 -delete
```

(Check the real volume name with `docker volume ls` — it is prefixed with
the compose project name.) Then sync `/opt/backups` off-box, e.g. `rclone`
or `rsync` to another machine. A backup that only lives on the same VPS is
not a backup.

**Restore test (monthly, and before you rely on backups):** restore the
latest dump into a throwaway database and check row counts, e.g.

```bash
docker compose -f docker-compose.prod.yml exec -T db createdb -U remake_user restore_test
zcat /opt/backups/remake_db-<date>.sql.gz | docker compose -f docker-compose.prod.yml exec -T db psql -U remake_user restore_test
docker compose -f docker-compose.prod.yml exec -T db dropdb -U remake_user restore_test
```

An untested backup should be assumed broken.

### Rollback

Images are tagged by git SHA, so rollback = redeploy the previous tag:

```bash
export IMAGE_TAG=<previous-git-sha>
docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml up -d
curl -fsS http://127.0.0.1/healthz
```

Caveat: if the bad release ran a destructive migration, rolling back the
image alone is not enough — restore the pre-deploy database backup.
Take a `pg_dump` immediately before every deploy that includes migrations.

### Operations

```bash
docker compose -f docker-compose.prod.yml ps
docker compose -f docker-compose.prod.yml logs -f --tail=100 web worker beat ws nginx
make prod-logs
```

Logs rotate automatically (10 MB × 3 per service). Trigger an Odoo sync:
`make sync-now` (against a locally reachable web port) or via Django admin.

## Local development

```bash
cp .env.example .env
make dev          # docker compose up --build (runserver, bind mounts)
make migrate
pip install -r requirements-dev.txt && make test   # host-side pytest
make lint         # ruff
```

`requirements.txt` is runtime-only; test/lint tools are in
`requirements-dev.txt` and are not in the production image.

## Kubernetes — DEFERRED

The `k8s/` manifests are a starting sketch, **not production-ready**:
there are no Postgres/Redis manifests, no separate WebSocket deployment
(the service's 8001 port has nothing behind it), no media/static storage
story, and the ingress host is a placeholder (`remake.example.com`).
Image names and probes (`/healthz`, `/readyz`) have been corrected, and
secrets are an example file only (`k8s/secret.example.yaml` — create the
real secret with `kubectl create secret generic remake-secret
--from-env-file=.env.prod -n remake-x`, never commit it).

Do not launch on Kubernetes until those gaps are closed and tested.
One VPS + Compose above is the launch path; revisit k8s only when traffic
actually needs it.
