# Electricity Consumption Tracker

[![CI](https://github.com/naveenn108786-web/electricity-tracker/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/naveenn108786-web/electricity-tracker/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12-blue)
![Docker](https://img.shields.io/badge/docker-compose-2496ED)
[![Live on Render](https://img.shields.io/badge/live%20demo-Render-46E3B7?logo=render&logoColor=white)](https://electricity-tracker-zcen.onrender.com)

**Live demo:** <https://electricity-tracker-zcen.onrender.com> (free plan: the first visit after 15 idle minutes takes about a minute to wake up)

This is a web app to record, understand and reduce household and workplace electricity use. It has the following parts:

- A Flask web app on MySQL with slab-tariff bills, usage limits and alerts.
- An interactive **3D simulator** (house, office and factory) that generates realistic readings.
- A complete **DevOps pipeline**: Docker, GitHub Actions CI, CI-gated deployment to Render, and monitoring with Prometheus and Grafana.

It was built as a 5th-semester DevOps mini project.

## Why it matters: UN SDG 7

This project supports **[Sustainable Development Goal 7: Affordable and Clean Energy](https://sdgs.un.org/goals/goal7)**, and especially **target 7.3**: *double the global rate of improvement in energy efficiency*.

People cannot save energy they cannot see. The tracker does three things:

- It shows where kWh go: by appliance, by day and by scene.
- It turns usage into rupees with real slab tariffs.
- It warns users when they cross a daily or monthly limit.

The 3D simulator lets students try "what if I switch the AC off at night?" without touching a real meter.

## Features

- **Accounts:** register, log in and log out. Passwords are hashed and every form is CSRF-protected.
- **Readings:** add readings by hand, and list them filtered by source and date range. A JSON API (`POST /api/readings`) is used by the simulator.
- **CSV export and import:**
  - **Export CSV** downloads your readings (`date, time, appliance, kWh, source`) with the filters you picked.
  - **Import CSV** uploads a file in the same format, up to 1 MB. Every row is checked first. If any row is wrong, nothing is saved and the page lists each bad line and why. Imported readings get the source `import`.
- **Dashboard:** today's kWh, this month's kWh, the estimated bill and the top appliance, plus two charts (Chart.js, bundled with the app, no CDN):
  - daily kWh for the current month, with days over the daily limit in red;
  - the monthly bill for the last 6 months, with this month as its projected bill.
- **Bill history** (`/bills`): each month's kWh and slab bill for the last 12 months, newest first, with this month's bill so far and its projected bill.
- **Energy-saving tips:** three personal tips on the dashboard, from simple rules you can check by hand (no AI):
  - how close you are to your limits;
  - your top appliance, and the ₹ saved by using it 1 hour less a day, priced with the real slab tariff;
  - how much of your usage falls in the 6–10 PM peak;
  - this month against the same days last month.
- **Bill calculation:** slab tariffs with Indian domestic rates by default. Bills always use the current slabs.
- **Admin area** (`/admin`, admins only; everyone else gets 403):
  - an overview of total users, readings, kWh and alerts fired today;
  - user management: make or remove admins, and deactivate or reactivate accounts (admins can't demote or deactivate themselves);
  - a tariff editor that checks rates are above 0 and upper limits keep increasing.
- **Appliance manager:** shows appliances grouped by room and scene.
- **Limits and alerts:** daily and monthly kWh limits. Each limit alert fires at most once per period, and users can dismiss it. The **Alerts** page (`/alerts`) lists every alert, newest first, with its type and the kWh used against the limit.
- **3D simulator (Three.js):**
  - Three scenes: house, office and factory, with clickable appliances.
  - A time-of-day slider with dusk lighting, office hours and factory shifts.
  - A live meter showing W, kWh and ₹.
  - It posts readings every few seconds, tagged `3d`, `3d-office` or `3d-factory`.
- **Fallback simulator script:** `scripts/simulate.py` keeps posting realistic household readings through the same API until you stop it, for demos without the 3D page.
- **Grafana dashboards:**
  - *Electricity Usage* (from MySQL, through a read-only user): usage over time, by appliance and by source, monthly cost (₹, slab tariff) and peak hours (kWh by hour of day). Every panel follows the Source filter.
  - *App health* (from Prometheus): requests per second, p95 latency, 5xx rate, readings per minute, alerts fired, and whether the DB is up.
- **Operations:**
  - `/healthz` for health checks.
  - `/metrics` for Prometheus, which needs a token in production.
  - The database schema sets itself up automatically, and every setting comes from env vars.

## Screenshots

| Dashboard | 3D simulator |
|---|---|
| ![Dashboard](docs/screenshots/dashboard.png) | ![3D simulator](docs/screenshots/simulator.png) |
| **Grafana: Electricity Usage** | **Grafana: App health** |
| ![Grafana usage dashboard](docs/screenshots/grafana-usage.png) | ![Grafana app health dashboard](docs/screenshots/grafana-app-health.png) |
| **GitHub Actions CI** | **Render deployment** |
| ![CI run](docs/screenshots/ci.png) | ![Render service](docs/screenshots/render.png) |

## Architecture

```mermaid
flowchart LR
    user([Browser<br/>pages + 3D simulator])

    subgraph app["Flask app (Docker, gunicorn)"]
        web[Web pages<br/>+ JSON API]
        metrics["/metrics"]
        health["/healthz"]
    end

    db[(MySQL 8<br/>local container or<br/>TiDB Cloud in production)]
    prom[Prometheus]
    graf[Grafana]

    dev([Developer]) -- git push --> gh[GitHub repo]
    gh --> ci[GitHub Actions CI<br/>pytest + MySQL,<br/>Docker build]
    ci -- checks pass --> render[Render<br/>builds Dockerfile<br/>and runs the app]
    render -. hosts .-> app

    user -- HTTPS --> web
    web -- SQL --> db
    health -- SELECT 1 --> db
    prom -- scrape every 15s --> metrics
    graf -- PromQL --> prom
    graf -- read-only SQL --> db
```

When you run it locally, `docker compose` starts everything above except GitHub and Render. In production, Render runs only the Flask app, and the database is TiDB Cloud.

## Tech stack

| Layer | Tools |
|---|---|
| Backend | Python 3.12, Flask 3, gunicorn, PyMySQL |
| Database | MySQL 8 locally; TiDB Cloud Starter (MySQL-compatible, TLS) in production |
| Frontend | Jinja templates, plain CSS, Three.js r170 (vendored, no CDN) |
| Containers | Docker, Docker Compose |
| CI | GitHub Actions: pytest against a MySQL service container, then a Docker image build |
| CD | Render (Docker web service, `render.yaml` Blueprint, deploys only after CI passes) |
| Monitoring | Prometheus 2.55 (prometheus_client, multiprocess mode), Grafana 11.3 |
| Testing | pytest (unit tests plus database tests against real MySQL) |

## DevOps pipeline

1. **Git:**
   - Work is built in small, reviewed steps (see [PLAN.md](PLAN.md)). New features go on a feature branch and reach `main` through a pull request, after CI passes.
   - Secrets are never committed: `.env` is gitignored, and only `.env.example` is in the repo.
2. **Continuous Integration** ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)), on every push, and on every pull request to `main`:
   - Starts a throwaway MySQL 8 service.
   - Installs the requirements.
   - Runs the full pytest suite with `REQUIRE_DB=1`, so the database tests can't be silently skipped.
   - Builds the Docker image.
3. **Docker:**
   - One `Dockerfile` runs as a non-root user and serves the app with gunicorn on `$PORT`.
   - The same image runs on a laptop, in CI and on Render.
4. **Continuous Deployment** ([`render.yaml`](render.yaml)):
   - Render watches `main`.
   - With `autoDeployTrigger: checksPass`, it deploys a commit only after CI is green.
   - The `/healthz` health check must pass before the new version takes traffic. A broken build never replaces a working one.
   - Rollback is one click (see [docs/DEPLOY.md](docs/DEPLOY.md)).
5. **Monitoring:**
   - The app exposes Prometheus metrics: request rate, latency, status codes, readings by source, alerts, logins and DB status.
   - Prometheus scrapes them every 15 seconds.
   - Grafana shows them on the *App health* dashboard, next to the usage dashboard built from MySQL.

## Run it locally

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) and Git.

```powershell
git clone https://github.com/naveenn108786-web/electricity-tracker.git
cd electricity-tracker
copy .env.example .env        # then open .env and change every "change-me" value
docker compose up -d --build
```

| What | URL |
|---|---|
| App | <http://localhost:5000> |
| Grafana (login from `.env`) | <http://localhost:3000> |
| Prometheus | <http://localhost:9090> |
| Health check | <http://localhost:5000/healthz> |

Useful commands:

```powershell
docker compose run --rm web python -m scripts.seed_readings          # 30 days of sample data
docker compose run --rm web python -m scripts.make_admin you@example.com
docker compose run --rm web python -m scripts.simulate --url http://web:5000 --email you@example.com   # live readings until Ctrl+C
docker compose logs -f web
docker compose down            # stop (data is kept in Docker volumes)
```

## Run the tests

```powershell
docker compose up -d db
docker compose run --rm web pytest
```

- The database tests use the MySQL container and clean up after themselves.
- Without a database they are skipped, except in CI, where they must run.

## Deploy

The app is live at **<https://electricity-tracker-zcen.onrender.com>**. Its health check is at [`/healthz`](https://electricity-tracker-zcen.onrender.com/healthz).

See **[docs/DEPLOY.md](docs/DEPLOY.md)** for step-by-step instructions covering the free TiDB Cloud database, the Render Blueprint, the env vars, how to verify the deploy and how to roll back.

## Environment variables

Copy `.env.example` to `.env` for local use. Never commit `.env`.

| Variable | Used by | Required | Description |
|---|---|---|---|
| `SECRET_KEY` | app | yes | Flask session signing key. Must be 32+ random characters in production. |
| `MYSQL_ROOT_PASSWORD` | compose `db`, `db-setup` | local | Root password of the local MySQL container. |
| `MYSQL_DATABASE` | compose, app | local | Database name (`electricity_tracker`). |
| `MYSQL_USER` / `MYSQL_PASSWORD` | compose, app | local | App's MySQL account. |
| `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD` | compose `grafana` | local | Grafana login. |
| `GRAFANA_DB_USER` / `GRAFANA_DB_PASSWORD` | compose `db-setup`, `grafana` | local | Read-only MySQL user for Grafana. |
| `APP_TIMEZONE` | app | no | Time zone for "today" and "this month" (default `Asia/Kolkata`). |
| `APP_PORT`, `DB_HOST_PORT`, `GRAFANA_PORT`, `PROMETHEUS_PORT` | compose | no | Ports on your machine (5000, 3307, 3000, 9090). |
| `DB_HOST` / `DB_PORT` | app | production | External MySQL host and port (TiDB: port 4000). Compose sets them locally. |
| `DB_NAME` / `DB_USER` / `DB_PASSWORD` | app | production | External database settings. They win over the `MYSQL_*` names. |
| `DB_SSL` | app | production | `1` turns on TLS with certificate and host-name checks. |
| `DB_SSL_CA` | app | no | Extra CA certificate (PEM text or file path) for providers like Aiven. |
| `METRICS_TOKEN` | app | production | When set, `/metrics` needs `Authorization: Bearer <token>` or `?token=<token>`. |
| `PORT` | gunicorn | no | Port to listen on (default 5000; Render sets it). |
| `WEB_WORKERS` | gunicorn | no | Number of gunicorn workers (default 2). |
| `RENDER` / `APP_ENV=production` | app | no | Turns on production mode: secure cookies, HTTPS proxy headers, strict SECRET_KEY. Render sets `RENDER` itself. |

## Project structure

```
electricity-tracker/
├── app/                      Flask application
│   ├── __init__.py           app factory, config from env vars, production settings
│   ├── auth.py               register / login / logout, admin role
│   ├── readings.py           manual readings
│   ├── api.py                JSON API used by the simulator
│   ├── dashboard.py          stat cards, charts and alerts
│   ├── history.py            bill history page
│   ├── alerts.py             alerts page
│   ├── charts.py             month-by-month kWh and bills
│   ├── appliances.py         appliance manager and limits
│   ├── tariff.py             slab tariff page (read-only)
│   ├── admin.py              admin overview, users, tariff editor
│   ├── csvio.py              CSV export/import (validation)
│   ├── tips.py               energy-saving tip rules
│   ├── usage.py              kWh totals, bill, limit checks
│   ├── scenes.py             3D scene and appliance catalog
│   ├── simulator.py          3D simulator page
│   ├── metrics.py            Prometheus /metrics
│   ├── routes.py             home, /health, /healthz
│   ├── db.py                 MySQL connections (TLS), schema setup
│   ├── security.py           CSRF protection
│   ├── templates/            Jinja pages
│   └── static/               CSS, simulator and chart JS, vendored Three.js and Chart.js
├── db/init.sql               schema (safe to run many times)
├── scripts/                  seed_readings.py, make_admin.py, simulate.py
├── tests/                    pytest suite
├── grafana/                  provisioned datasources and dashboards (JSON)
├── prometheus/prometheus.yml scrape config
├── docs/                     DEPLOY.md, screenshots/
├── .github/workflows/ci.yml  GitHub Actions CI
├── Dockerfile                app image (gunicorn, non-root)
├── gunicorn.conf.py          port, workers, metrics hooks
├── docker-compose.yml        db, db-setup, web, prometheus, grafana
├── render.yaml               Render Blueprint
├── PLAN.md                   project plan and build steps
└── .env.example              all settings, no real secrets
```

## License

Built for coursework. Three.js is included under its MIT license (see `app/static/vendor/three/LICENSE`).
