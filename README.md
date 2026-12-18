# KisanVaani · Step 2

Use synthetic data only. This checkpoint includes sign-in, SQLite, WhatsApp voice intake and PDF packets.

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

## Step 2 · WhatsApp sandbox

Keep credentials in .env. Unconfigured channels reject webhook requests with 403. Use only synthetic claim information and a controlled sandbox test identity. Never commit credentials or real phone numbers.

1. Set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_WHATSAPP_NUMBER (including the whatsapp:+ prefix), and GROQ_API_KEY. Use the Twilio WhatsApp Sandbox and a free Groq account.
2. Run docker compose up --build. Copy the HTTPS origin from docker compose logs tunnel into PUBLIC_BASE_URL without a trailing slash. In another terminal run docker compose up -d --no-deps --force-recreate backend. Keep the tunnel running. Update both URLs whenever the temporary hostname changes.
3. In the Twilio sandbox settings set **When a message comes in** to POST to the exact PUBLIC_BASE_URL followed by /webhook/whatsapp. Send the displayed join code to the sandbox number. Rejoin after 72 hours of inactivity.
4. Run docker compose exec backend python -m app.link. Enter farmer and the test sender number including the plus sign. This stores an HMAC binding using JWT_SECRET. Changing that secret invalidates existing bindings. Only a linked account can submit or query claims.
5. Send a voice note such as “On June 2, 2025, flooding damaged three acres of rice in Rampur.” Reply to the survey number question by voice or text. Use status KV-YYYY-NNNNNN with the returned ID to check progress. Send original evidence only through the web portal in Step 3. The link uses WEB_ORIGIN and ?claim=ID. The local default opens on the development computer only.
6. The PDF uses the demo username, an estimated season based on the loss month and reported acreage. It is a draft. The audio and PDF links are random bearer URLs valid for one hour. Stored files remain on the data volume. Each claim is saved before outbound delivery. Delivery failures are logged. This sandbox uses one process with in-process background tasks. Restarting during a message can interrupt that message. Committed drafts survive restarts.

For local mode, run the setup above with a separately configured HTTPS tunnel to port 8000. After starting backend/local.py, link from the project root with the following PowerShell command.

```powershell
.venv\Scripts\python -c "from dotenv import load_dotenv; load_dotenv(); import os,sys; os.environ['DATABASE_PATH']='local.db'; sys.path.insert(0,'backend'); from app.link import link; link()"
```

## Voice evaluation

The eval directory includes 30 synthetic Edge TTS recordings with six labels each. Run from the repository root with the backend dependencies installed.

```powershell
.venv\Scripts\python -m pytest backend -q
.venv\Scripts\python eval/generate.py
.venv\Scripts\python eval/eval_extraction.py
```

Generation skips existing clips. Evaluation sends the clips to Groq Whisper and uses Llama 3.3 forced tool calling with a Pydantic JSON schema. It consumes 30 transcriptions and 30 chat requests, bypasses WhatsApp, reports per-field and overall accuracy, and exits nonzero below 85%. The synthetic set measures these examples only. Use the free quota and check availability before running.
