# Deploying to Render

This guide puts the Flask app online for free:

- **Render** (free web service) runs the app from the `Dockerfile`, using `render.yaml`.
- **TiDB Cloud Starter** (free, MySQL-compatible) holds the database.
- Prometheus and Grafana stay on your PC with `docker compose`. They are not deployed.

Allow about 30 minutes. Website menus change from time to time, so a button may have a slightly different name than written here.

---

## 1. Pick the database

| Option | Free? | Notes |
|---|---|---|
| **TiDB Cloud Starter** (recommended) | Yes: 5 GiB storage and 50 million request units a month, enough for this project | It is MySQL-compatible, not MySQL itself, but this app's schema works on it. It needs TLS and uses port **4000**. Its certificate is publicly trusted, so no CA file is needed. |
| **Aiven for MySQL** | **No.** Aiven stopped creating free MySQL services on 6 Nov 2026. The "Developer" plan costs about $5 a month. | Real MySQL 8. Its certificate is Aiven's own, so you must paste Aiven's CA certificate into `DB_SSL_CA`. |

In short: use TiDB Cloud because it is free and needs no certificate file. Pay for Aiven only if you want exact MySQL 8.

---

## 2. Before you start

1. Commit step 10 and push it: `git push origin main`.
2. On GitHub, open **Actions** and wait for the CI run to show a green tick. Render deploys only commits that passed CI.
3. Make two random secrets and keep them in a notepad for a few minutes. In PowerShell, in the project folder:

   ```powershell
   docker compose run --rm --no-deps web python -c "import secrets; print(secrets.token_urlsafe(48))"
   docker compose run --rm --no-deps web python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

   The first one is your **SECRET_KEY**. The second one is your **METRICS_TOKEN**.
   Do not reuse the values from your local `.env`. The app refuses a SECRET_KEY shorter than 32 characters, or one starting with `change-me`, when it runs on Render.

---

## 3. Create the free TiDB Cloud database

1. Go to <https://tidbcloud.com> and sign up. "Sign in with GitHub" or Google is fine. No card is needed for the free plan.
2. Click **Create Cluster** (it may say **Create Instance**). Then:
   - Plan: **Starter** (the free one).
   - Cloud provider / region: **AWS, Singapore (ap-southeast-1)**. This is the same region as Render, so it is fast.
   - Name: `electricity-tracker`.
   - Click **Create** and wait about a minute until it shows **Available**.
3. Open the cluster and click **Connect** (top right). Then:
   - "Connect With": **General**.
   - Click **Generate Password**. Copy it now, because it is shown only once. This is your **DB_PASSWORD**.
   - Copy **HOST** (looks like `gateway01.ap-southeast-1.prod.aws.tidbcloud.com`). This is your **DB_HOST**.
   - Note **PORT**: `4000`.
   - Copy **USERNAME** (looks like `4AbCdEfGh.root`; the part before the dot is your prefix). This is your **DB_USER**. Copy the whole value, including the prefix.
4. Create the empty database. In the left menu, open **SQL Editor** and run:

   ```sql
   CREATE DATABASE IF NOT EXISTS electricity_tracker;
   ```

   The app creates all the tables by itself the first time it starts.

---

## 4. Create the Render service

1. Go to <https://render.com> and sign up with **GitHub**.
2. When asked, let Render see the `electricity-tracker` repository. Either "All repositories" or "Only select repositories" with this one works.
3. In the Render dashboard, click **New +**, then **Blueprint**.
4. Pick the `naveenn108786-web/electricity-tracker` repository and branch `main`. Render finds `render.yaml` and shows one web service, `electricity-tracker` (Docker, Free).
5. Give the Blueprint a name, for example `electricity-tracker`.
6. Render now asks for the values marked secret in `render.yaml`. Fill them in:

   | Variable | What to enter |
   |---|---|
   | `SECRET_KEY` | the first random value from step 2 |
   | `DB_HOST` | TiDB **HOST** |
   | `DB_USER` | TiDB **USERNAME**, including the prefix (e.g. `4AbCdEfGh.root`) |
   | `DB_PASSWORD` | TiDB password from step 3 |
   | `METRICS_TOKEN` | the second random value from step 2 |

   These are already set by `render.yaml`, so you don't need to type them:
   - `DB_PORT=4000`
   - `DB_NAME=electricity_tracker`
   - `DB_SSL=1`
   - `APP_TIMEZONE=Asia/Kolkata`
   - `WEB_WORKERS=2`

   Render also sets `RENDER=true` and `PORT` by itself. The app uses these to switch on secure cookies and to pick the port.
7. Click **Apply** (or **Deploy Blueprint**). The first build takes about 3–6 minutes. Watch it under the service's **Logs** tab.
8. When it says **Live**, your URL is shown at the top, for example `https://electricity-tracker-xxxx.onrender.com`.

> **Using Aiven instead?** Use Aiven's host, port and user. Set `DB_NAME` to your Aiven database, for example `defaultdb`, or create `electricity_tracker`. Download the **CA certificate** from the Aiven service page. Add an env var `DB_SSL_CA` in Render (Environment tab) and paste the whole certificate text, including the `-----BEGIN CERTIFICATE-----` lines.

---

## 5. Check that it works

Replace `YOUR-APP` with your Render URL.

1. **Health check.** Open `https://YOUR-APP.onrender.com/healthz`. You should see `{"database":"up","status":"ok"}`.
   If it says `"down"`, see *Troubleshooting* below.
2. **The app.** Open `https://YOUR-APP.onrender.com`, register an account, log in, add a reading, and open the 3D simulator. These should all work like they do locally.
3. **Metrics are protected.**
   - `https://YOUR-APP.onrender.com/metrics` should show **Unauthorized**.
   - `https://YOUR-APP.onrender.com/metrics?token=YOUR_METRICS_TOKEN` should show the metrics text.
4. **CI-gated deploys.** In Render, open the service, then **Settings** → **Build & Deploy** → **Auto-Deploy**. It should say **After CI Checks Pass**.
   To test it, push a small change. Render waits for the GitHub Actions run, then deploys.
5. **Make yourself admin**, so you can edit the tariff. Render's free plan has no shell, so do it in TiDB's **SQL Editor**:

   ```sql
   UPDATE electricity_tracker.users SET role = 'admin' WHERE email = 'you@example.com';
   ```

   Log out and in again.

**About the free plan:** the service sleeps after 15 minutes without visitors. The next visit takes about 1 minute to wake it, so open the site a minute before a demo.

---

## 6. Roll back a bad deploy

**Quick: go back to the previous version in Render**
1. Open the service in Render and click **Events** (or **Deploys**).
2. Find the last deploy that worked (green, "Deploy live").
3. Click **Rollback** next to it and confirm. Within a minute or two the old version is live again.
4. Render may switch **Auto-Deploy off** after a rollback, so a new push doesn't undo it. When your fix is ready, switch it back on in **Settings** → **Build & Deploy**.

**Proper: undo the commit in Git**

```powershell
git log --oneline -5          # find the bad commit's id
git revert <commit-id>        # makes a new commit that undoes it
git push origin main          # CI runs, then Render deploys the reverted code
```

**The database is not rolled back.** The app only adds tables and columns, never removes them, so older versions still run on the newer schema. Your data stays as it is.

---

## Troubleshooting

Look at the Render **Logs** tab first.

| What you see | Fix |
|---|---|
| Deploy fails with "health check failed", and logs say `Database init failed: ... Access denied` | `DB_USER` must include the TiDB prefix (`xxxx.root`). Check `DB_PASSWORD`. |
| `Unknown database 'electricity_tracker'` | Run the `CREATE DATABASE` line from step 3.4. |
| `Connections using insecure transport are prohibited` / SSL errors | `DB_SSL` must be `1`. For Aiven, add `DB_SSL_CA`. |
| `RuntimeError: SECRET_KEY is too weak for production` | Use the 48-character random value from step 2. |
| `/healthz` is `"down"` right after the service wakes up | Wait 30 seconds and reload. The app retries the database connection by itself. |

**Change a variable later:** open the service in Render, go to **Environment**, edit the value, then **Save Changes**. Render restarts the app.
