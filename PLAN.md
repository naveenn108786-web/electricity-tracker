# Electricity Consumption Tracker with 3D Live Simulator

DevOps Mini Project (5th Sem, SNPSU) - Title #26, SDG 7 (Affordable and Clean Energy)
Solo project. Full scope.

## 1. Goal

A web app where users log or auto-receive electricity usage, see cost and alerts, and watch a live 3D simulation (house, office, factory) whose appliance usage flows into the main app and Grafana dashboards. The DevOps pipeline (Git, CI/CD, Docker, deployment, monitoring) is the graded core.

## 2. Tech Stack

| Layer | Choice |
|---|---|
| Backend | Python Flask |
| Database | MySQL |
| Frontend | Jinja templates, Tailwind CSS (or Bootstrap), plain JS, Chart.js |
| 3D simulator | Three.js (low-poly scenes) |
| Monitoring | Grafana (+ Prometheus for app metrics) |
| Version control | Git + GitHub (feature branches, PRs) |
| CI/CD | GitHub Actions |
| Containers | Docker + docker-compose |
| Deployment | Render (+ cloud MySQL) |
| UI design | Google Stitch for screens, then converted to templates |
| Build tool | Claude Code |

## 3. Architecture

```
Browser (UI + 3D simulator)
        |
     Flask app  --->  /metrics  --->  Prometheus
        |                                  |
      MySQL  <---------------------  Grafana (reads MySQL + Prometheus)
        ^
  Simulator script (fallback data source)

GitHub -> GitHub Actions (test -> Docker build -> deploy to Render)
```

## 4. Features

**Users**
- Register, login, logout; roles: user and admin

**Readings**
- Manual entry (date, kWh, appliance)
- Live readings from the 3D simulator via `POST /api/readings`
- Simulator script as a fallback source
- CSV import and export

**Billing**
- Slab tariff, monthly bill estimate, cost history

**Alerts and insights**
- Alert when daily or monthly limit is crossed
- Top appliance, peak hours, energy-saving tips

**Admin**
- User list, all-user totals, tariff editor

**3D simulator**
- Scenes: House, Office, Factory
- Clickable appliances with wattage and on/off state
- Time-of-day control (usage varies by hour)
- Live meter overlay: watts, kWh, cost so far
- Posts readings every few seconds to the API

**Dashboards (Grafana)**
- Usage over time, usage by appliance, monthly cost, peak hours, app health

## 5. Database Tables

- `users` (id, name, email, password_hash, role)
- `appliances` (id, user_id, name, room)
- `readings` (id, user_id, appliance_id, timestamp, kwh, source: manual | simulated | 3d)
- `tariff_slabs` (id, from_unit, to_unit, rate)
- `limits` (user_id, daily_kwh, monthly_kwh)
- `alerts` (id, user_id, message, created_at, seen)
- `scenes` (id, name, type: house | office | factory)
- `scene_appliances` (scene_id, name, watts)

## 6. Pages

1. Register / Login
2. User dashboard (stat cards, bill, alerts, tips)
3. Add reading, readings list, CSV import/export
4. Appliances and limits settings
5. 3D Simulator (scene picker + live view + live meter)
6. Admin (users, totals, tariffs)
7. Grafana dashboards (linked or embedded)

## 7. UI/UX Guidelines

- Dark navy theme; green = normal, amber = near limit, red = over limit
- Left sidebar: Dashboard, Readings, Appliances, 3D Simulator, Alerts, Admin
- Stat cards on top, charts below; responsive for mobile
- 3D page: scene fills the screen, side panel with appliance toggles
- Clear success/error messages and empty states
- Design the 4 key screens in Stitch first (dashboard, add reading, 3D simulator, admin)

## 8. Repo Layout

```
app/            Flask app (routes, models, templates, static)
simulator/      fallback data script
simulator-3d/   Three.js scenes
db/init.sql     schema + seed data
grafana/        dashboard JSON + data sources
prometheus/     prometheus.yml
tests/          pytest tests
.github/workflows/ci.yml
Dockerfile
docker-compose.yml
README.md
PLAN.md
```

## 9. Build Order (each step leaves something working)

1. Repo, Dockerfile, compose with Flask + MySQL
2. Login and manual readings, end to end
3. GitHub Actions: tests, then Docker build
4. Grafana with first panels
5. Bill calculation, appliances, limits, alerts
6. `POST /api/readings` endpoint, then 3D simulator (house scene)
7. Office and factory scenes, time-of-day control
8. Admin pages, CSV import/export, tips
9. Prometheus and the metrics panel
10. Deploy to Render, README, architecture diagram
11. Demo rehearsal

Rules: one step at a time, test before moving on, small commits per step, secrets in environment variables / GitHub Secrets only.

## 10. DevOps Checklist (what gets graded)

- [ ] GitHub repo with regular commits and PRs
- [ ] CI pipeline running tests and building the Docker image on every push
- [ ] App runs with one command: `docker-compose up`
- [ ] Deployed app with a working URL
- [ ] Monitoring: Grafana dashboards (+ Prometheus metrics)
- [ ] README with architecture diagram, setup steps, screenshots

## 11. Demo Flow

1. Push a commit and show the pipeline go green
2. Open the live URL and log in
3. Add a manual reading
4. Open the 3D house, switch on appliances, show bill and alerts updating
5. Show Grafana updating live
6. Switch to the factory scene and show the usage jump

## 12. Risks

- 3D is the biggest time sink: keep it low-poly, build it after steps 1 to 5 work
- Grafana hosting on free tier may fail: fall back to running it locally in the demo
- CI/CD and deployment debugging take longer than expected: start them early
