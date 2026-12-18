# KisanVaani · Step 1

Use synthetic data only. This checkpoint provides sign-in, role-specific summaries and persistent SQLite storage. Claim creation and messaging come later.

## Docker Compose

On a fresh clone run `python scripts/setup.py` once to generate .env from .env.example. It refuses to overwrite an existing file. Keep passwords unchanged for the lifetime of the seeded database.

Run `docker compose up` and visit http://localhost:5173. The API listens on port 8000. The tunnel service publishes the backend on a random public HTTPS URL printed in its logs. Treat this as a sandbox only. Login throttling is scheduled for Step 5 in the build order (security, R4). To test privately use `docker compose up backend web`. Stop with `docker compose down` to retain the claims volume.

## Local PowerShell test without Docker

With Python 3.11 and Node 22.12+ installed, prepare a fresh checkout with the setup script above and these commands.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r backend/requirements.txt pytest httpx
npm.cmd ci --prefix web
```

From the repository root run each command in its own terminal.

```powershell
.venv\Scripts\python backend/local.py
npm.cmd --prefix web run dev -- --host localhost --strictPort
```

Open http://localhost:5173. Local mode uses a separate local.db and no public tunnel.

| Username | Password key in .env | Expected on first login |
|---|---|---|
| farmer | FARMER_PASSWORD | 0 own claims |
| officer | OFFICER_PASSWORD | 0 total claims |
| admin | ADMIN_PASSWORD | 3 users |

Sign out between accounts. Try the language selector and an incorrect password. The web client discards its bearer token after fetching the summary. Tokens expire after 30 minutes.

Run `.venv\Scripts\python -m pytest backend -q` for the isolated role and ownership test and `npm.cmd --prefix web run build` for the production web build.
