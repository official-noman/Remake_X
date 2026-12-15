# Remake_X Deployment Guide

## Which platform?

**Use Railway.** Remake_X is a Django app with a database, file uploads and
WebSockets. It needs a long-running Python server, which Railway provides.

**Cloudflare Workers/Pages can't host it.** Workers can't run a full Django
app with Postgres drivers, Pillow and Channels. You can still put Cloudflare
in front of Railway as free DNS, CDN and SSL (see the last section).

The app runs as **one container**. Daphne serves HTTP and WebSockets on
`$PORT`, and WhiteNoise serves the static files. Redis, Celery workers and
nginx are optional, so it fits a free or trial plan.

---

## Demo mode (`DEMO_MODE=True`, enabled in `render.yaml`)

Every start runs `python manage.py seed_demo`, which:
- **Creates a demo login:** `demo@remakex.com` / `demo1234`. The login page
  shows these details and a "Fill demo login" button. The account is staff,
  so it can open the Odoo dashboard.
- **Adds 6 marketplace products** with photos and discounts: denim backpack,
  console table, glass vase, knit throw, dining set and watch.
- **Adds 8 Odoo products:** 6 synced (shown in the shop with a "Synced from
  Odoo" badge), 1 conflict and 1 error.
- **Adds Odoo sync history:** full, delta, manual, partial and webhook runs.

**Simulated parts:**
- **Checkout:** without Stripe keys, checkout shows a "Demo Payment" button
  that completes the order without charging anything.
- **Odoo:** without `ODOO_URL`, the dashboard's "Trigger Sync" buttons and
  the health check simulate a working Odoo.

**Where the Odoo features are visible:**
- **Home page:** an integration strip with stats.
- **Product cards:** a "Synced from Odoo" badge.
- **Cart:** an "Odoo" tag on Odoo items.
- **Nav bar:** an "Odoo Sync" link to `/admin/odoo-sync/dashboard/`.

Anyone who sees the demo login can use it, including the admin pages. To
change the credentials, set `DEMO_USER_EMAIL` and `DEMO_USER_PASSWORD`.

---

## Deploy to Render (free, SQLite)

1. Open <https://render.com/deploy?repo=https://github.com/official-noman/Remake_X>
   and sign in with GitHub. Render reads `render.yaml` and sets up a free
   Docker web service. `SECRET_KEY` is generated for you.
2. Fill in the optional variables Render asks for:
   - `DJANGO_SUPERUSER_EMAIL` / `DJANGO_SUPERUSER_PASSWORD`: your admin login.
     It is recreated on every start, so it survives data resets.
   - Stripe keys: leave empty if you don't use checkout.
3. Click **Apply**. The first build takes about 5–10 minutes.

The app uses **SQLite** stored inside the container, so no database service
is needed. The Render domain is trusted automatically through
`RENDER_EXTERNAL_HOSTNAME`.

**Free-tier limits:**
- **All data resets** (user accounts, products, uploaded images) whenever the
  service restarts, redeploys, or wakes up after sleeping. The free plan has
  no persistent disk.
- The app sleeps after 15 minutes with no visitors, so the first visit
  afterwards takes about a minute.

**To keep data permanently later:** create a free Postgres at <https://neon.com>
and add its connection string as `DATABASE_URL` in Render. No code changes
are needed.

---

## Deploy to Railway

### 1. Push the code to GitHub
Railway deploys from your GitHub repo.

### 2. Create the project
1. Go to <https://railway.com> → **New Project** → **Deploy from GitHub repo** → pick `Remake_X`.
2. Railway finds `railway.json` and builds with the `Dockerfile`.

### 3. Add a Postgres database
In the project, click **+ New** → **Database** → **PostgreSQL**.

### 4. Set environment variables on the web service (**Variables** tab)

| Variable | Value |
|---|---|
| `SECRET_KEY` | Output of `python -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `DEBUG` | `False` |
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` (a reference variable) |
| `DJANGO_SUPERUSER_EMAIL` | Your admin email (optional) |
| `DJANGO_SUPERUSER_PASSWORD` | A strong password (optional) |
| `STRIPE_PUBLIC_KEY` / `STRIPE_SECRET_KEY` | Your Stripe keys, if you use checkout |
| `CHAT_ENABLED` + `GROQ_API_KEY` | AI chat is **temporarily stopped** by default. To turn it back on, set `CHAT_ENABLED=True` and add your Groq key. |
| `ODOO_URL` / `ODOO_DB` / `ODOO_USERNAME` / `ODOO_PASSWORD` | Optional. Leave these out and Odoo sync stays off. |

You don't need to set `ALLOWED_HOSTS` for the Railway domain. The app reads
the `RAILWAY_PUBLIC_DOMAIN` variable that Railway sets automatically.

### 5. Generate a public URL
Open the web service and go to **Settings** → **Networking** → **Generate Domain**.

### 6. Keep uploaded images across redeploys (recommended)
The container's disk is wiped on every deploy. Uploaded product and profile
images need a volume:
1. Right-click the service → **Attach Volume** → mount path `/data`.
2. Add these variables:
   - `MEDIA_ROOT=/data/media`
   - `RAILWAY_RUN_UID=0` (lets the app write to the volume)

### What happens on each deploy
- **Build:** installs the dependencies and runs `collectstatic`.
- **Start (`start.sh`):** runs `migrate`, creates the superuser if one is
  configured and missing, then starts Daphne.
- **Health check:** Railway calls `GET /healthz/`.

---

## Optional: Redis + Celery (costs more on Railway)
With no `REDIS_URL` set:
- Celery tasks, such as an Odoo sync triggered from the admin, run inline in
  the request.
- WebSocket status updates use an in-memory channel layer.

For background workers and scheduled syncs:
1. Add a Redis service and set `REDIS_URL=${{Redis.REDIS_URL}}` on the web service.
2. Create a second service from the same repo. Give it the same variables and
   set its start command to `celery -A upcycle worker -B -l info`.

---

## Optional: Cloudflare in front of Railway (custom domain)
1. In Railway, open the web service → **Settings** → **Networking** →
   **Custom Domain**, and add `yourdomain.com`. Railway shows a CNAME target.
2. In Cloudflare DNS, add that CNAME record with the proxy (orange cloud) turned on.
3. In Cloudflare, go to **SSL/TLS** and set the mode to **Full**.
4. On Railway, add these variables:
   - `ALLOWED_HOSTS=yourdomain.com`
   - `CSRF_TRUSTED_ORIGINS=https://yourdomain.com`

---

## Local development
```bash
cp .env.example .env              # then set DEBUG=True
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```
The full stack (Postgres, Redis, worker and nginx) still runs with
`make dev` (docker-compose).

## Other targets
`docker-compose.prod.yml` (for a VPS) and `k8s/` (for K3s) are unchanged.
For those setups, `REDIS_URL` must be set.
