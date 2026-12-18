# KisanVaani · Step 4

Use synthetic data only. This checkpoint includes sign-in, SQLite, WhatsApp voice intake, PDF packets evidence verification, claim tracking and reports.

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

Sign out between accounts. Try the language selector and an incorrect password. The web client keeps the bearer token in memory until sign-out or reload. Tokens expire after 30 minutes.

Run `.venv\Scripts\python -m pytest backend -q` for the isolated role and ownership test and `npm.cmd --prefix web run build` for the production web build.

## Step 2 · WhatsApp sandbox

Keep credentials in .env. Unconfigured channels reject webhook requests with 403. Use only synthetic claim information and a controlled sandbox test identity. Never commit credentials or real phone numbers.

1. Set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_WHATSAPP_NUMBER (including the whatsapp:+ prefix), and GROQ_API_KEY. Use the Twilio WhatsApp Sandbox and a free Groq account.
2. Run docker compose up --build. Copy the HTTPS origin from docker compose logs tunnel into PUBLIC_BASE_URL without a trailing slash. In another terminal run docker compose up -d --no-deps --force-recreate backend. Keep the tunnel running. Update both URLs whenever the temporary hostname changes.
3. In the Twilio sandbox settings set **When a message comes in** to POST to the exact PUBLIC_BASE_URL followed by /webhook/whatsapp. Send the displayed join code to the sandbox number. Rejoin after 72 hours of inactivity.
4. Run docker compose exec backend python -m app.link. Enter farmer and the test sender number including the plus sign. This stores an HMAC binding using JWT_SECRET. Changing that secret invalidates existing bindings. Only a linked account can submit or query claims.
5. Send a voice note such as “On June 2, 2025, flooding damaged three acres of rice in Rampur.” Reply to the survey number question by voice or text. Use status KV-YYYY-NNNNNN with the returned ID to check progress. Send original evidence only through the web portal in Step 3. The link opens PUBLIC_BASE_URL/portal/?claim=ID through the same tunnel as the webhook. Run npm.cmd --prefix web run build before testing the tunnel in local mode.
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

## Step 3 · Evidence

On an existing checkout, update the backend dependencies, rebuild the web app and restart the API. Docker users can run `docker compose up --build`. The trained checkpoint is included. There is no model download during startup. The CPU packages target Python 3.11 on x86-64 Linux or Windows.

### Local demo without Twilio or Groq

```powershell
.venv\Scripts\python -m pip install -r backend/requirements.txt
npm.cmd --prefix web run build
.venv\Scripts\python backend/demo.py
.venv\Scripts\python backend/local.py
```

If using a uv-created environment without pip, install with `uv pip install -r backend/requirements.txt` or use a pip-enabled venv. Each demo run adds one synthetic claim to local.db and creates three artificial test pictures under demo-photos. Open the URL printed by demo.py, sign in with farmer and FARMER_PASSWORD from .env and select all three files together. Expect an officer review flag for these artificial shapes. Reload and sign in to verify persistence. Drop one image or use a JPEG without location metadata to test rejection before submitting. The local demo does not change Docker data.

### Verification rules

- POST /claims/{id}/evidence accepts a multipart photos list from the owning farmer. Submit one batch of 3–6 distinct original JPEGs, each up to 8 MiB and 24 megapixels. Browsers send the required Content-Length header. A matching SHA-256 within the batch is rejected. Missing EXIF GPS or DateTimeOriginal rejects the whole batch. Original images, metadata, predictions and verification are committed together in SQLite.
- GET /claims/{id}/verification returns the saved result or null when pending. GET /claims/{id}/photos/{photo_id} serves a protected original. Both require a JWT for the owner or an officer. Keep the database private because originals retain GPS. Use synthetic data only.
- A pHash distance up to five bits in the batch or across claims triggers review. The claim fingerprint uses farmer ID, loss date, normalized crop and village. Checks run at submission. The CNN compares each prediction with the reported cause and flags confidence below 60%. Additional review reasons include capture dates outside days 0–3 and GPS spread over 0.05 degrees on either axis. EXIF can be edited and does not prove authenticity.
- [Open-Meteo archive](https://open-meteo.com/en/docs/historical-weather-api) receives median photo coordinates rounded to three decimals. The claimed village is used for duplicate checks. The archive query covers the loss date ±3 days through today in India. The result includes total rain, maximum daily temperature and peak wind. Incomplete data flags the report. Network or invalid archive responses return 503 without committing photos. Flood with less than 1 mm or drought with at least 50 mm in seven complete days triggers review. These heuristics do not determine eligibility or change the claim status.

### Reproduce the model benchmark

```powershell
.venv\Scripts\python backend/dataset.py
.venv\Scripts\python backend/train.py
.venv\Scripts\python backend/eval.py
```

The download script uses [sources.json](backend/sources.json) to fetch specific Wikimedia Commons thumbnails, verify SHA-256 and create a local ImageFolder dataset. Each source page identifies its author and license. Respect those terms before redistribution. The raw dataset is ignored by Git. If a request is rate limited, wait and rerun to resume. Existing files are verified. For another free, labeled Kaggle or PlantVillage-style collection, download the archive according to its license and organize reviewed images in a separate checkout under backend/dataset/{train,test}/{drought,flood,hail_lodging,pest}. Keep all photos of each farm or event in one split. Exclude unrelated disease labels and personal identifiers. Skip dataset.py for custom data.

Training freezes the ImageNet V2 MobileNetV2 feature extractor, fits a class-weighted four-way head with training-only horizontal flips, and replaces backend/app/damage.pt. Restart the API after training. Evaluation writes backend/metrics.json and exits nonzero below 80%. The confusion matrix has actual classes in rows and predictions in columns.

**Small demonstration benchmark** · 39 training images and 12 held-out images with three per class. The checkpoint scored 10/12 (83.33%). It missed one drought and one flood, both classified as lodging. The set includes cracked ground, insects, flooded fields and flattened crops. Hail is represented by lodging. Source and scene differences may influence the model. Accuracy on independent farmer phone photos remains unknown. Treat labels and softmax scores as review aids only.

## Step 4 · Tracking and review

Rebuild using docker compose up --build or install the updated backend dependencies, run npm.cmd --prefix web run build and restart backend/local.py. The seed step adds the reminder tables without clearing existing records. Use one API worker for this SQLite sandbox.

1. Sign in as officer with OFFICER_PASSWORD from .env. Filter by ID, crop, cause, village, status or evidence result. Select a claim to see the transcript, timeline, verification flags, weather and protected images. Open a thumbnail for the original.
2. The officer can move submitted → under_review while waiting for photos. The farmer can still upload during review. Verification requires a saved evidence batch. Flags inform human review. They do not change status automatically. The next steps are verified → approved or rejected → settled. Settlement closes either branch in this demo. It never initiates a payment. The timeline preserves the decision. Repeated, skipped and backward transitions return 409.
3. Sign in as farmer, select the same ID and use Refresh to view the updated timeline. The status refreshes every 30 seconds. WhatsApp also accepts status followed by the ID. Older synthetic claims may already show an overdue notice. Late uploads remain available.
4. Monthly report uses submission month in India time and the current status. Choose the month and download the CSV. Each row includes month, dimension, category and count. The three dimensions count the same population separately. Status changes and exports are audited.

The sandbox interprets a date-only loss as midnight Asia/Kolkata. The deadline is 72 hours later. APScheduler checks once per minute and at startup. For incomplete evidence, it attempts one reminder in hours 48–66 and one in hours 66–72, only during the currently active interval. No catch-up burst or message is sent after expiry. Reservations survive restart. A crash after reservation can leave a missed send. The farmer countdown and overdue indicator work independently.

The last signed inbound message from a linked sender opens a 24-hour window. The address is encrypted using a key derived from JWT_SECRET and cleared by the scheduler after expiry. The HMAC binding and language remain. Outside the window the app skips free-form sends. Signed delivery callbacks at /webhook/reminder record delivery failures, including [Twilio error 63016](https://www.twilio.com/docs/api/errors/63016). No manual callback registration is needed. Missing credentials or an unlinked demo farmer leave only the in-app notice.

### Tracking API

- GET /claims/{claim_id} returns the owning farmer or officer view with timestamps, deadline, results and permitted actions.
- GET /officer/claims lists the review queue. POST /claims/{claim_id}/status accepts a JSON body such as {"status":"under_review"}.
- GET /reports/monthly?month=2026-12 and GET /reports/monthly.csv?month=2026-12 require an officer token.
- Run .venv\Scripts\python -m pytest backend -q for the isolated backend tests. Reminder tests mock Twilio without sending any messages.
