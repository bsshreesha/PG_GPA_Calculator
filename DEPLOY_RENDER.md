# Deploy this existing Flask service on Render

This repository is a Flask application with SQLite. It can run on Render, but **SQLite and profile-photo files must be stored on a Render Persistent Disk** if they must survive a deploy or instance restart.

## 1. Do not create another service

Open your existing Render Web Service connected to `bsshreesha/PG_GPA_Calculator`. Confirm it deploys the `main` branch. Keep the same service and URL.

## 2. Set the build and start commands

Build command:

```bash
pip install -r requirements.txt
```

Start command:

```bash
gunicorn --workers 1 --threads 4 --timeout 120 --bind 0.0.0.0:$PORT app:app
```

The repository now includes Gunicorn in `requirements.txt`. One worker is intentional for this SQLite-backed app; do not scale to multiple instances/workers sharing a SQLite file.

## 3. Check persistent storage BEFORE changing database paths

In Render, open the service and inspect **Disks**.

- If a Persistent Disk is already attached, note its exact mount path and use that path in the environment variables below.
- If no disk is attached, do not switch `DATABASE_PATH` yet. The app currently defaults to its original local `portal.db` and profile upload directory. Back up the live database and profile photos first, then attach a disk and copy the backup onto it before switching paths.
- A disk mounted at `/var/data` is the suggested layout. Render Persistent Disks are available on paid web services and persist only data written under the mount path.

## 4. Environment variables

For a disk mounted at `/var/data`, add these in Render → Environment:

| Key | Value |
|---|---|
| `SECRET_KEY` | A stable, randomly generated secret of at least 32 characters |
| `COOKIE_SECURE` | `1` |
| `ADMIN_LOGIN_PATH` | `/admin/login` |
| `DATABASE_PATH` | `/var/data/portal.db` |
| `PROFILE_UPLOAD_DIR` | `/var/data/uploads/profiles` |
| `FLASK_DEBUG` | `0` |

The profile-photo templates now use an authenticated `/profile-photo/<filename>` route backed by `PROFILE_UPLOAD_DIR`. This is necessary because the persistent profile directory is outside Flask's public `static/` directory. A student can request only the photo filename currently associated with their own account.

Keep `SECRET_KEY` unchanged across deploys; rotating it logs users out. Do not set `ADMIN_USERNAME` / `ADMIN_PASSWORD` unless you intentionally want the startup bootstrap to create or reset that account. SuperAdmin creation/reset remains available with the Flask CLI command in the README.

## 5. Move the existing production data safely

Do not let the app initialise a blank database on a newly attached disk and assume that the old records have moved. The current code supports custom `DATABASE_PATH` and `PROFILE_UPLOAD_DIR`, but it does not automatically migrate a database from an old ephemeral filesystem.

Before changing `DATABASE_PATH`, take a verified SQLite backup of the current live `portal.db` and a copy of the existing profile-photo directory. Then place the database at `/var/data/portal.db` and photos under `/var/data/uploads/profiles/` using Render Shell / the supported file-transfer workflow for your service. Confirm the database contains the expected users, admins, course mappings and marks before restarting on the new path.

Do not commit `portal.db`, user photos, passwords, or secret keys to GitHub.

## 6. Deploy and verify

After confirming the persistent disk and data placement, use **Manual Deploy → Deploy latest commit** (or let the existing GitHub auto-deploy run). Check Render Logs for a successful Gunicorn startup.

Smoke-test:
- Student sign-in and sign-up
- Admin and SuperAdmin sign-in
- Subject mapping, elective selection, subject edit and delete
- Marks, Semester I–IV SGPA and CGPA
- Profile edit and profile-photo display
- 320px mobile layout

## 7. SQLite operating limits

This configuration uses one Gunicorn worker with four threads and a 30-second SQLite busy timeout. It is suitable for a small single-instance portal. If the portal needs multiple service instances, more write concurrency, or higher availability, migrate to PostgreSQL instead of sharing SQLite across instances.

## Render reference

- Flask deployment: https://render.com/docs/deploy-flask
- Persistent disks: https://render.com/docs/disks
