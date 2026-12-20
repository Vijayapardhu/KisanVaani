# Running KisanVaani on Windows

From the repository root use Python 3.11, Node with npm and PowerShell.

```powershell
py -3.11 -m venv .venv
.venv/Scripts/python -m pip install -r backend/requirements-dev.txt -r eval/requirements.txt
Push-Location web
npm ci
npx tsc --noEmit
npm run build
Pop-Location
```

## One-command DEMO

```powershell
./scripts/demo.ps1
```

Open http://127.0.0.1:8086/portal/ with the random password printed in that terminal. Accounts are admin, dao, mao1, mao2, vaa1 through vaa3, insurer_assessor and farmer1 through farmer20. Each launch creates a fresh temporary SQLite database. Stop with Ctrl+C. Never point seed_demo.py at a live database. [Demo walkthrough](DEMO_SCRIPT.md).

## Configured instance

Use a private .env based on .env.example. Set DATABASE_PATH to an absolute path. Use fresh JWT and refresh secrets, unique passwords and explicit scopes. Leave DEMO_MODE=0. Only configure providers approved for your data. Use DAO_SCOPE_TYPE=district. DAO_SCOPE_CODES is a JSON list of district codes. Set INSURER_ASSESSOR_ORG_ID and create the district assignment through POST /admin/insurer-assignments as admin. Replace the included DEMO CSV with verified rows for a real installation.

```powershell
.venv/Scripts/python -m dotenv -f .env run -- .venv/Scripts/python scripts/load_villages.py
Push-Location backend
../.venv/Scripts/python -m dotenv -f ../.env run -- ../.venv/Scripts/python -m app.seed
../.venv/Scripts/python -m uvicorn app.main:app --env-file ../.env --host 127.0.0.1 --port 8086
Pop-Location
```

## Verification and evaluation

```powershell
.venv/Scripts/python -m pytest backend -q
.venv/Scripts/python scripts/smoke.py
.venv/Scripts/python scripts/model_report.py
.venv/Scripts/python eval/extraction_eval.py
.venv/Scripts/python eval/fraud_injection.py
.venv/Scripts/python eval/pipeline_stats.py
```

The smoke test needs Chrome and a built web directory. Extraction sends the included typed DEMO sentences to Sarvam 105B using SARVAM_API_KEY. The five scored fields are crop, damage type, village, date and acreage. The script scores valid responses only. Check the response count before comparing results. The village registry is applied later when saving a claim. The pipeline script builds a fresh DEMO database or accepts a previously seeded database path. See [timing instructions](../eval/timing_protocol.md) before running eval/timing.py. Outputs go to docs/results and docs/figures.

Set SATELLITE_ENABLED=1 only with permission to send the mean photo coordinates and date window to Microsoft Planetary Computer. The background worker runs after evidence verification outside demo mode. The check is off by default.
