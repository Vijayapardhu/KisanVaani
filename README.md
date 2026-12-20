# KisanVaani Trust Layer

[Setup and evaluations](docs/RUN.md) · [Five-minute demo](docs/DEMO_SCRIPT.md) · [Evidence](docs/PITCH_NUMBERS.md) · [Limits](docs/LIMITS.md)

After installing dependencies, run `./scripts/demo.ps1` in PowerShell. All seeded data are DEMO. The [installed model](docs/MODEL_CORRECTION.md) has a tiny 12-image test set and lacks field validation. Use the linked guides for the current workflow. Earlier notes follow.

# KisanVaani · Farmer access and claim tracking

Use synthetic data only. This checkpoint includes sign-in, SQLite, WhatsApp voice intake, PDF packets, evidence verification, claim tracking and reports.

## Problem

In crop-loss insurance, a survey officer visits the farm, inspects the damage, and files the verification. In practice that inspection can be bought — officers have accepted bribes to certify fake or exaggerated losses using borrowed photos, wrong dates, or no field visit at all. The farmer with the real loss gets nothing, while a fabricated claim gets paid. There is no tamper-resistant record of where, when, or under what conditions the evidence was captured.

## Solution — zero-tolerance verification

KisanVaani removes the officer's discretion over evidence authenticity. Every claim packet is built from farmer-submitted evidence that carries its own proof of origin:

- **Geo-tagged, time-stamped photos** — at least 3 original JPEGs per claim, each carrying EXIF GPS coordinates and DateTimeOriginal. Photos without valid metadata are rejected outright.
- **Live location capture** — when EXIF is unavailable (e.g. Telegram compressed files), the farmer shares a live location pin with accuracy in metres and server receive time; batches from live or Telegram-location sources are flagged `weakLocation` for officer review instead of silently passing.
- **CNN damage classification** — each photo is classified (drought, flood, hail/lodging, pest) and compared with the reported cause; mismatches and confidence below 60% flag the batch.
- **Weather cross-check** — Open-Meteo historical data for the claimed date ±3 days at the photo coordinates; flood with <1 mm rain or drought with ≥50 mm in seven complete days triggers review.
- **Duplicate detection** — SHA-256 within a batch, pHash across batches and claims (sameFile / similarBatch / reusedPhoto), and a farmer+date+crop+village fingerprint prevent resubmission of the same loss under new claim IDs.
- **No automatic approval** — flags inform human review; they never change claim status. The officer still decides verified → approved or rejected → settled, but cannot manufacture evidence that passes the checks.

There is no single point where a payment can be manufactured. A bribed officer can still review, but cannot create GPS coordinates, server timestamps, weather records, or CNN classifications that match a fabricated story.

## Features

- **Voice claim intake** — farmer records a voice note in English, Hindi or Telugu; Groq Whisper transcribes it and GPT-OSS extracts crop, damage type, date, area, village and survey number. Missing fields are asked back by voice.
- **Claim packet PDF** — PMFBY-aligned receipt with crop, cause, affected acres, loss date, village, survey number, season, farmer name and phone; delivered as a bearer URL valid one hour.
- **Dual-provider WhatsApp** — Twilio and Meta Cloud API, env-switched; Meta takes priority when its three variables are set, Twilio stays the fallback.
- **Telegram bot (free)** — language pills, `/report`, `/login`, `/status`, `/photos`, `/connect`, scheme guides, announcements and alerts in three languages.
- **Farmer portal** — sign-in/register, claim list, refresh every 30 seconds, evidence upload, monthly CSV reports for officers.
- **Officer review queue** — filter by ID, crop, cause, village, status or evidence result; view transcript, timeline, verification flags, weather and protected originals; transition statuses (submitted → under_review → verified/approved or rejected → settled).
- **Synthetic data only** — never commit credentials, real phone numbers or farmer PII.

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.11, FastAPI, SQLAlchemy, SQLite, APScheduler |
| Transcription | Groq Whisper large-v3 |
| Extraction | Groq GPT-OSS 20B (strict Pydantic JSON schema) |
| Damage classification | MobileNetV2 + custom checkpoint (`damage.pt`), CPU |
| Weather | Open-Meteo historical archive API |
| PDF generation | ReportLab (Telugu/Devanagari fonts) |
| TTS | Edge TTS (spoken follow-ups in three languages) |
| Frontend | React, Vite, i18next (en/hi/te) |
| Channels | Twilio WhatsApp, Meta Cloud API, Telegram bot |
| Tunnel | cloudflared (public HTTPS for webhooks) |
| Tests | pytest (56 passing) |

## Real-world scenario

Ravi grows rice on two acres in Rampur. On 1 June 2025, flooding damages his crop. He opens KisanVaani on his phone, sends a voice note in Telugu: “నా రెండు ఎకరాల వరి పంట 1 జూన్ 2025న వరద వల్ల నశించింది.” The bot transcribes it, confirms rice / flood / 2 acres / 1 June 2025 / Rampur / survey number, then asks for the missing survey number by voice. Ravi shares a live location pin at the farm and attaches three original JPEG photos as documents. Each photo carries EXIF GPS and capture time from the day of the loss.

The backend runs the checks: CNN classifies all three photos as flood-consistent; Open-Meteo shows 80 mm of rain over seven days at those coordinates on 1 June; pHash confirms the three photos are distinct and not reused from another claim; the farmer+date+crop+village fingerprint shows no duplicate claim. The claim is saved as `KV-2025-XXXXXX`, and Ravi receives a PMFBY-aligned PDF packet with crop, cause, acres, date, season and survey number. An officer reviews the verification result — outcome `pass`, no flags — and moves the claim to verified. No cash changed hands, and no fake photo could have passed the GPS, weather and duplicate checks.

## What this is not

KisanVaani does not initiate payments, decide eligibility, or replace the officer's judgment. It makes evidence tamper-evident so that a corrupted inspection cannot manufacture a valid claim packet. Labels and softmax scores are review aids only; EXIF can be edited and does not by itself prove authenticity. Use synthetic data only.

## Local PowerShell test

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
| admin | ADMIN_PASSWORD | 5 users |
| vaa | VAA_PASSWORD | VAA panel, no villages until admin assigns one |
| mao | MAO_PASSWORD | Mandal overview, map, claim register and review queue |

Sign out between accounts. Try the language selector and an incorrect password. The web client keeps the bearer token in memory until sign-out or reload. Tokens expire after 30 minutes.

Run `.venv\Scripts\python -m pytest backend -q` for the isolated role and ownership test and `npm.cmd --prefix web run build` for the production web build.

## Step 2 · WhatsApp sandbox

Keep credentials in .env. Unconfigured channels reject webhook requests with 403. Use only synthetic claim information and a controlled sandbox test identity. Never commit credentials or real phone numbers.

1. Set TWILIO_ACCOUNT_SID (the AC-prefixed Account SID), TWILIO_AUTH_TOKEN (the account Auth Token for signature verification), TWILIO_WHATSAPP_NUMBER (whatsapp:+ followed by the exact international number shown in the testing environment), and GROQ_API_KEY. An SK-prefixed API key and secret cannot replace the account credentials for this integration. Use the Twilio WhatsApp Sandbox and a free Groq account.
2. Copy the HTTPS origin from your public tunnel into PUBLIC_BASE_URL without a trailing slash. In another terminal run the backend again to pick up the new env. Keep the tunnel running. Update both URLs whenever the temporary hostname changes.
3. In One Console, open Home > Try out WhatsApp, select your tester and send the displayed join code from that phone. Under Receive a message > Inbound message settings, choose the webhook option. In the legacy sandbox use **When a message comes in**. Save the POST endpoint `PUBLIC_BASE_URL/webhook/whatsapp`. If your tunnel hostname changes, update both the environment and Twilio, then restart the backend.
4. For a template-only trial set `TWILIO_INBOUND_ONLY=true` and restart. Signed messages return HTTP 204 and log only a text flag and media count. Chat links, automatic replies and claim processing are disabled for WhatsApp in this mode. For a sender supporting custom replies, set it to false.
5. For two-way testing, use a controlled test WhatsApp identity. Send help or a voice note to the sandbox after joining. A signed first message creates a farmer profile without a website password. If you already have an unlinked web profile, sign in first and use Continue with WhatsApp to send the prefilled connection code before starting a chat. The code expires in ten minutes. Only send a connection message generated by your own session. Bound accounts cannot be reassigned or merged through chat.
6. Send a voice note such as “On June 2, 2025, flooding damaged three acres of rice in Rampur.” Answer missing fields by voice or text. Once the language pill is chosen, voice notes send that language hint and an agricultural domain prompt to Groq Whisper to improve Telugu, Hindi and Indian English accuracy. After receiving your claim ID, share a live location pin once and attach three JPEGs as documents, one per message; the backend records the pin location and server receive time for un-geotagged Telegram files. Original JPEGs with EXIF GPS and DateTimeOriginal remain accepted, each up to 8 MiB and 24 MP. Partial batches survive a restart. The third distinct valid photo runs the same CNN, pHash and weather checks as a web submission. Duplicate messages are ignored. If the weather service is unavailable, resend the third photo later. Telegram compressed photos are rejected because Telegram strips GPS metadata.
7. The PDF uses the demo username, an estimated season based on the loss month and reported acreage. It is a draft. The audio and PDF links are random bearer URLs valid for one hour. Stored files remain on the data volume. Each claim is saved before outbound delivery. Delivery failures are logged. This sandbox uses one process with in-process background tasks. Restarting during a message can interrupt that message. Committed drafts survive restarts.

### Sign-in and WhatsApp access

- For local testing run npm.cmd --prefix web run build and start backend/local.py. Open http://127.0.0.1:8000/portal/ on this computer. For a phone, open the configured public HTTPS tunnel followed by /portal/. A phone cannot access the development computer through its own localhost. Vite proxies /api/ to the backend.
- The registration form creates farmers only. Use a synthetic username of 3–32 English letters, digits and underscores starting with a letter. Sign-in ignores surrounding username spaces and capitalization. Passwords are case-sensitive and keep their spaces. Registration needs ten or more characters, including a letter and a digit, within bcrypt’s 72-byte limit.
- Send help for instructions, status for recent claims, or status KV-YYYY-NNNNNN for a specific claim. When multiple claims need photos, send photos KV-YYYY-NNNNNN to select one for 30 minutes before attaching originals. The server verifies ownership for every batch.
- Send login in WhatsApp for a private, single-use sign-in link valid for ten minutes. Anyone with the link could redeem it, so never forward it. The portal clears the code from the URL and exchanges it for a farmer session. The portal now prefers live capture: allow location, take three rear-camera JPEGs, and submit with the browser position, accuracy and server receive time; original JPEG files with EXIF GPS and capture time remain under “Use original JPEG camera files instead.” If a chat photo arrives without valid location or timestamp metadata, the bot requests an original or live capture and provides a direct sign-in link for the claim. Completing a web submission clears partial chat uploads and saved location pins for the claim.
- Twilio can change or reject media depending on its type. Confirm GPS preservation with synthetic files in your own sandbox before relying on chat-only intake. See [Twilio WhatsApp media support](https://help.twilio.com/articles/360017961894-Sending-and-Receiving-Media-with-WhatsApp-Messaging-on-Twilio). Without the five channel settings in .env, the WhatsApp help panel explains that the service is offline. Registration and password sign-in still work locally.
- Test the complete backend with .venv\Scripts\python -m pytest backend -q. Tests exercise signed requests, account isolation, original metadata checks, chat intake, partial batches, duplicate delivery and one-time link redemption using mocked external services.

### Meta WhatsApp Cloud API (dual provider)

Twilio and Meta Cloud API are both supported and the environment switches between them. When `META_WHATSAPP_TOKEN`, `META_PHONE_NUMBER_ID` and `META_WHATSAPP_NUMBER` are all set, Meta is the active WhatsApp provider for outbound text, audio, documents, support links and sign-in links. Setting only some of the three is a configuration error and rejects requests with 403. Remove all three to fall back to Twilio. `TWILIO_INBOUND_ONLY=true` still disables Twilio sends and never blocks Meta sends.

1. Set `META_WHATSAPP_TOKEN` (Cloud API bearer token), `META_PHONE_NUMBER_ID` (numeric ID from the app dashboard), `META_WHATSAPP_NUMBER` (`whatsapp:+` followed by the display number in E.164 form) and `META_VERIFY_TOKEN` (any 16+ character secret you generate) in .env, then restart the backend.
2. In the Meta app dashboard open WhatsApp > Configuration. Set the Callback URL to `PUBLIC_BASE_URL/webhook/meta` and the Verify token to `META_VERIFY_TOKEN`, then subscribe to the `messages` webhook field. `GET /webhook/meta` echoes `hub.challenge` only when `hub.mode=subscribe` and the verify token match; otherwise it returns 403. Any tunnel hostname change needs both `PUBLIC_BASE_URL` and the dashboard URL updated.
3. `POST /webhook/meta` accepts `whatsapp_business_account` payloads only for the configured phone number ID; other IDs, malformed JSON, malformed payloads and bodies above 64 KiB are rejected. Inbound text, captions, voice notes and documents are converted to the same message pipeline as Twilio. Media is fetched from the Graph API, must be 8 MiB or less and is checked against Meta's sha256 when present. Meta message IDs (`wamid.…`) are used as receipt IDs, so duplicate deliveries are ignored.
4. Signatures are accepted unsigned for now. Setting `META_APP_SECRET` enables `X-Hub-Signature-256` HMAC verification and rejects unsigned or mismatched POSTs with 403; leave it empty to accept unsigned posts.
5. Delivery statuses arrive on the same webhook. `delivered`/`read` mark the related reminder as delivered and `failed` records the failure code, replacing Twilio's `/webhook/reminder` callback for Meta sends.
6. Unit tests for Meta are in `backend/test_meta.py`. They mock Graph API calls and check the handshake, phone-number filtering, signature verification, send payloads, media checks and status mapping.

## Step 2b · Telegram bot (free)

Telegram is the free chat channel. Twilio WhatsApp remains supported as a fallback when Telegram is not configured. Keep the same `PUBLIC_BASE_URL` tunnel and `.env` file.

1. In Telegram, open **@BotFather**, send `/newbot`, choose a display name and a username ending in `bot`. Copy the token (`123456:AA...`). Optional: `/setcommands` with `help`, `status`, `login`, `photos`, `connect`.
2. Add these lines to `.env`:
   - `TELEGRAM_BOT_TOKEN` — token from BotFather.
   - `TELEGRAM_BOT_USERNAME` — username without `@`.
   - `TELEGRAM_WEBHOOK_SECRET` — a random 16–256 character string using letters, digits, `-` or `_`. Generate one with `.venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(32))"`.
   - `PUBLIC_BASE_URL` — current HTTPS tunnel origin without a trailing slash.
3. Keep a tunnel running (`cloudflared tunnel --url http://localhost:8000`), put its HTTPS hostname in `PUBLIC_BASE_URL`, and restart `backend/local.py`. Confirm `backend\local.py` loads the new env by checking `http://127.0.0.1:8000/support/telegram` (or `/api/support/telegram` through Vite) returns `{"url":"https://t.me/<username>?start=help"}`.
4. Register the webhook with `.venv\Scripts\python backend/telegram_webhook.py`. It calls `setWebhook`, sets `secret_token` and `allowed_updates=["message","callback_query"]`, then prints `getWebhookInfo` and the bot username. If the tunnel hostname changes, update `PUBLIC_BASE_URL` and rerun the script.
5. Open `https://t.me/<username>?start=help`, send `/start` to get the language pills, then tap English/हिंदी/తెలుగు. After choosing, send a voice message, follow-up text, or photos. For un-geotagged camera photos, send a Telegram live location pin first, then send three original JPEG files as **File** (paperclip → File), one per message; the bot saves the pin location and server time, and flags the result `weakLocation` for officer review. Original JPEGs with EXIF GPS and capture time still pass without that flag. Telegram compressed photos are rejected because Telegram strips EXIF. Each file must be up to 8 MiB. Voice notes should be OGG/Opus (Telegram voice message default); MP3, M4A and WAV attachments are also accepted. PDF packets and generated MP3 replies are sent back as links from `PUBLIC_BASE_URL`.
6. Telegram requests are accepted only at `/webhook/telegram` with `content-type: application/json`, a body under 256 KiB, a valid `X-Telegram-Bot-Api-Secret-Token`, and a private-chat message. Duplicate deliveries are ignored by `tg:<chat_id>:<message_id>` receipt IDs. Group chats and bot senders are ignored. The bot supports the same commands as WhatsApp (`help`, `status`, `status KV-YYYY-NNNNNN`, `login`, `photos KV-YYYY-NNNNNN`) plus `/start`, `/help`, `/login`, `/status`, `/photos`, `/connect`. `/start connect_<code>` links an existing web account; the code expires in ten minutes. Language buttons are Telegram `callback_query` updates with callback data `lang:en`, `lang:hi` or `lang:te`.
7. Local unit tests for Telegram are in `backend/test_telegram.py`. They mock `_telegram_post` and `httpx.stream`; a live smoke test is to send `/start` and verify a reply appears in Telegram.

## Live scheme guides

Send `/schemes` to the Telegram bot and choose a state. Inline buttons show benefits, eligibility, documents and application steps in English, Hindi or Telugu. A 🔄 marks guides with at least one freshly checked section. The date records the check, not the publication date.

The default provider needs no API Setu credentials. It monitors public government pages and a PDF for 14 curated guides, including two national schemes. See `backend/app/government.py` for sources and `backend/app/regional.py` for regional rules. Groq can process public excerpts when regional rules cannot extract fields. No farmer profile, messages or files are sent for scheme refreshes.

The running backend checks at startup and hourly for a refresh due every 24 hours. Set `SCHEME_REFRESH=0` to disable background downloads. Persist `government-guides.json` alongside the database. After a failed check, previous results remain available for up to seven days from their last successful check. Other fields use the bundled local guides.

Use a bearer token with `GET /api/schemes?state=Telangana&lang=te` and `GET /api/schemes/{id}?state=Telangana&lang=te`. Reuse the returned ID with the same state and language (`en`, `hi`, `te`). Check each section's `source`, `checked_at` and `mode` (`government`, `previous` or `saved_guide`) for provenance. The legacy provider requires explicit `SCHEME_PROVIDER=apisetu` and its credentials.

### Telegram polling for local testing

Keep the main backend on port 8000 for scheduled jobs, portal and PDF links. Run `python backend/telegram_local.py` for the Telegram-only worker on 8011, then `python backend/telegram_poll.py` in another process. The poller uses port 8012 as a local single-instance lock. It verifies the worker before removing the configured Telegram webhook and preserves pending updates. Both processes must stay running to receive messages. No new public tunnel is needed for incoming Telegram messages. To switch back, stop the poller and run `python backend/telegram_webhook.py` with the main backend's reachable HTTPS address configured.

### Telegram crop conversations

Send `/report` and speak or type the damage details in any order. The bot uses the draft, the previous question and the last four report answers to interpret corrections and short replies. A voice report receives spoken follow-ups. The bot checks the next question against the missing fields in the saved draft.

At the village step, **Share my current location** opens Telegram’s native location-sharing flow in a private chat. Only use it at the farm. You can also type or say the village. The bot suggests up to three populated places within 5 km. Confirm the name used on your land records or supply a different village. Options expire after 30 minutes. The existing temporary photo pin and saved state are updated. Coordinates are processed locally for this lookup.

The offline place index uses [GeoNames India](https://download.geonames.org/export/dump/IN.zip) under [CC BY](https://www.geonames.org/export/). It contains rounded coordinates and simplified populated-place names. This is a proximity lookup and does not establish village boundaries or ownership. Telugu and Hindi labels use local spellings where available. Automatic transliterations may differ from official spellings. To rebuild, install the build-only dependency with `uv pip install indic-transliteration==2.3.117` and run `python backend/build_villages.py`. Deploy `india_places.tsv.gz` and `india_labels.tsv.gz` together because their rows correspond by position.

### Telegram voice questions

Free-form Telegram questions use Groq GPT-OSS 120B with the farmer's current question, the recent scheme and topic, and relevant guide sections. On model access or rate-limit errors the bot tries GPT-OSS 20B. The original guide menus and keyword routing remain available when the service fails or `SCHEME_DIALOGUE=0`. The model must provide source evidence for paraphrased scheme answers. Eligibility lists are read from the source guide. Model-based interpretation can still be wrong. Confirm current conditions through the official link.

Whisper uses separate vocabulary for scheme replies and crop reports. When audio is uncertain it can try a second decoding without a language hint. Ambiguous Telegram claim recordings prompt a retry before changing the draft. The question and any alternative transcript are processed by the configured Groq service. For each farmer, the backend keeps up to ten encrypted scheme exchanges and list selections from the last 24 hours for the current state. Recent questions and replies are shared with Groq for follow-ups after basic redaction. Audio files are not stored in this history. Avoid sharing private information. Send `/forget` to clear this context. The command leaves Telegram messages, explicit reply mappings, claims, alerts and saved preferences in place.

After choosing a state and language, record a voice message such as “What’s new for farmers?”, “पीएम किसान के लिए कौन से दस्तावेज़ चाहिए?” or “రైతు భరోసా గురించి చెప్పండి”. The bot sends text, buttons and a short spoken reply. Follow up naturally about benefits, eligibility, documents or application steps. Say “the second one” after a list, then “Am I eligible?” without repeating the scheme name. News queries use the newest matching notice or clearly label an existing guide if there is no news. A headline alone cannot establish eligibility. Speech synthesis failures leave the text and buttons available.

Use Telegram's **Reply** on either the alert text or the voice note and record a question. The bot stores outgoing message IDs by farmer and scheme, so a direct reply can refer to an older alert even after another scheme was discussed. For older untracked bot messages, it tries to identify the scheme from the quoted text or transcribed bot audio. Unclear scheme replies prompt clarification without advancing the claim form. Explicit replies take precedence over the recent conversation.

### Automatic announcements

In a private Telegram chat choose a language and state, then open `/alerts` and tap **Turn on alerts**. The bot stores an encrypted chat address separately from expiring claim reminders until `/unsubscribe` or a Telegram block. The latest saved state and language govern delivery. Existing accounts are not subscribed automatically. Use `/latest` to see recent notices without subscribing.

While the backend is running, the scheduler checks for due work every 30 minutes. It polls 29 PIB editions about hourly and 51 government portal and directory pages daily. See `backend/app/announcement_sources.json` and `backend/app/discovery.py`. The first successful scan per source establishes a silent baseline. New agricultural scheme headlines and directory listings are matched against all 36 states and territories. Regional PIB publication alone does not establish geographic scope. Chandigarh relies on PIB. Some portals cover only a district. Announcements can be missed when absent from these sources, worded differently, ambiguous or removed between scans. A newly indexed listing may predate discovery. Check the linked notice for dates and eligibility. Discovery does not automatically generate a full four-section guide.

The bot checks pending deliveries every five minutes for seven days. Each alert includes text and a short voice note in the selected language. Groq processes the public headline and approved government notice text. The bot checks extracted evidence and numbers, then uses Edge TTS for the spoken summary. Missing benefits, eligibility or application instructions are identified as unconfirmed. Check the linked source for complete conditions. If a translation is unavailable, the original headline appears in text. No farmer messages or coordinates are included in discovery requests.

Text and voice have separate delivery states. Speech generation failures, connection failures and rate limits can be retried without resending the text. A timeout with unknown delivery status is not automatically resent. Only new notices are enriched. Older notifications are not replayed.

Use the existing bearer token with `GET /api/schemes/announcements?state=Telangana&lang=te` for up to ten notices from the past 30 days and source health. Times are UTC discovery times. Persist the SQLite database to keep baselines, preferences and delivery history. `SCHEME_REFRESH=0` disables scheduled discovery, alerts and guide refresh.

## Voice evaluation

The eval directory includes 30 synthetic Edge TTS recordings with six labels each. Run from the repository root with the backend dependencies installed.

```powershell
.venv\Scripts\python -m pytest backend -q
.venv\Scripts\python eval/generate.py
.venv\Scripts\python eval/eval_extraction.py
```

Generation skips existing clips. Evaluation sends the clips to Groq Whisper and uses Groq-hosted GPT-OSS 20B with a strict Pydantic JSON schema. It consumes 30 transcriptions and 30 chat requests, bypasses WhatsApp, reports per-field and overall accuracy, and exits nonzero below 85%. The synthetic set measures these examples only. Use the free quota and check availability before running.

## Step 3 · Evidence

On an existing checkout, update the backend dependencies, rebuild the web app and restart the API. The trained checkpoint is included. There is no model download during startup. The CPU packages target Python 3.11 on x86-64 Linux or Windows.

### Local demo without Twilio or Groq

```powershell
.venv\Scripts\python -m pip install -r backend/requirements.txt
npm.cmd --prefix web run build
.venv\Scripts\python backend/demo.py
.venv\Scripts\python backend/local.py
```

If using a uv-created environment without pip, install with `uv pip install -r backend/requirements.txt` or use a pip-enabled venv. Each demo run adds one synthetic claim to local.db and creates three artificial test pictures under demo-photos. Open the URL printed by demo.py, sign in with farmer and FARMER_PASSWORD from .env and select all three files together. Expect an officer review flag for these artificial shapes. Reload and sign in to verify persistence. Drop one image or use a JPEG without location metadata to test rejection before submitting. The local demo does not change other data.

### Verification rules

- POST /claims/{id}/evidence accepts a multipart photos list from the owning farmer. Submit one batch of 3–6 distinct original JPEGs, each up to 8 MiB and 24 megapixels. Browsers send the required Content-Length header. A matching SHA-256 within the batch is rejected. Missing EXIF GPS or DateTimeOriginal rejects the whole batch. Original images, metadata, predictions and verification are committed together in SQLite.
- POST /claims/{id}/evidence/live accepts three to six plain JPEGs without EXIF plus multipart fields `latitude`, `longitude`, `accuracy` (metres, above 0 and at most 500) and `captured_at` (epoch milliseconds within 120 seconds of server time). Each stored evidence row records `source` (`exif`, `live` or `telegram_location`) and `accuracy_m`; live and Telegram-location batches are flagged `weakLocation` when accuracy is missing or over 100 m. Other checks (JPEG validity, 8 MiB/24 MP limits, SHA-256 duplicates, pHash, CNN, weather, dates, GPS spread) run unchanged. Existing databases add these columns automatically on startup; old rows default to `exif`.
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

Rebuild by installing the updated backend dependencies, run npm.cmd --prefix web run build and restart backend/local.py. The seed step adds the reminder tables without clearing existing records. Use one API worker for this SQLite sandbox.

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

## MAO dashboard

The [dashboard plan](docs/mao-dashboard-plan.md) describes the phased rollout. The dashboard includes a mandal overview, claim map, register, review queue, VAA management, farmer history, field work, workload, action alerts, notifications and reports. The overview initially covers the last 30 loss dates in IST. Clear filters to include older claims. The dedicated review queue always starts with outstanding reviews across dates.

[Desktop overview](docs/mao-overview.png) · [Mobile claim map](docs/mao-mobile.png)

### Isolated demonstration

Build the portal from the project root and launch a disposable preview.

```powershell
npm.cmd --prefix web ci
npm.cmd --prefix web run build
.venv\Scripts\python.exe backend/mao_preview.py
```

Open the loopback address printed by the preview and sign in as `mao` with the temporary password printed beside it. Stop with Ctrl+C. Use separate browser sessions for the temporary `vaa`, `vaa2` and `admin` logins printed by the preview. The preview uses a temporary database, disables scheduled jobs, and has fictional data only. It does not seed the regular database.

The 120-claim example has 96 claimants, 108 mapped locations and 12 missing locations. Select a circle for matching claims. Choose **By village** for totals that include records without GPS. Use **All claims** for search, filters and pagination. The 48-hour reminder is an example review target measured from the latest recorded entry to MAO review. Missing entry times display a dash.

For the automated desktop and phone checks, run the preview with `--test` or `--test --size 10000` after building. They use Playwright Core with installed Chrome. The large fixture repeats locations and is a functional test, not a production benchmark.

### Field work and reporting walkthrough

1. Open **VAA management** as the MAO. Inspect coverage and workload. Follow an officer to their register or open the unassigned list. A coverage request goes to the in-app admin inbox. Admin acknowledgement does not alter permanent jurisdiction.
2. In **Farmers**, search by farmer reference, name or village. Select a farmer and open a claim. Only records in the signed-in MAO’s mandals contribute to the list. Names require readable farmer profiles. No contact number is returned in this directory.
3. Open the review queue and choose the fictional claim ending in 000001. Use **Assign field work** for a visit or information request. The current VAA owns the task. If needed, reassign the claim with a reason. Outstanding assigned work transfers with it. Submitted observations retain the original author.
4. Sign in as `vaa` for the original Rampur assignment. Open **Field work**, submit observations and optionally attach an image under 3 MB. This form requires connectivity. The MAO reviews the submission and records a separate review note. A field task never authorizes a claim or payout.
5. Filter **Claim map** or **All claims** by follow-up type. **Reports** carries the same register filters into the summary, CSV and PDF. First decision time runs from the first recorded entry into MAO review to the first verification, return to VAA or rejection. Weekly figures use the last two seven-day windows ending on the selected end date, limited to the filtered records. Short selections can yield partial weeks.
6. Open **Action alerts** to acknowledge work. The admin escalation view is computed when opened or refreshed. Acknowledgement belongs to the individual officer and does not close the underlying issue.

Pilot defaults bring pending reviews to the MAO’s attention at 48 hours and to the admin at 72 hours. The admin also sees claims unassigned for 72 hours, location conflicts on claims at least 72 hours old, a third return, requests or submitted findings waiting 72 hours, and field work two calendar days past due in IST. Confirm these operating thresholds with the department before live use. All alerts and coverage requests are internal to the application.

[Officer coverage](docs/mao-staff.png) · [Farmer history](docs/mao-farmers.png) · [Visit review](docs/mao-visits.png) · [Reporting](docs/mao-report.png)

### Pilot configuration

- Set `MAO_SCOPE_CODES` and `VAA_SCOPE_CODES` to JSON arrays of assigned mandal codes in the local environment. Use explicit identifiers such as `["M1"]` for fictional records. The new views exclude wildcard and missing codes. Restart through the regular seed/startup workflow to create the boundary table and indexes.
- Admins can upload GeoJSON to `POST /admin/villages/{key}/boundary` with `mandal_lgd`, `village` and `geojson` fields. The overview uses only boundaries tied to a mandal. Legacy name-only polygons require review and a scoped re-upload. Village keys still use normalized village names within a mandal.
- The map uses OpenStreetMap basemap tiles by default (`VITE_MAO_TILE_URL`, `VITE_MAO_TILE_CREDIT` in `web/.env`). A tile provider receives viewport tile requests. Review any configured tile provider before displaying real field locations, including the detailed evidence view. To disable the basemap, remove `VITE_MAO_TILE_URL`.
- The overview rounds locations to three decimal places and uses one point per claim, preferring a field pin and then the most accurate photo. Points separated by more than 500 metres or their combined uncertainty, whichever is greater, require review. Points outside a scoped boundary beyond their recorded accuracy or 15 metres also require review. These are pilot heuristics. Red intensity represents report counts. It does not establish loss severity or eligibility.
- The browser clusters approximate points by zoom. The API computes the filtered data on demand. Before larger rollouts, measure with representative evidence volumes and consider server-side spatial aggregation.

## VAA panel

The Village Agriculture Assistant (VAA) panel is a mobile-first, village-scoped review console for claims. Full reference: [docs/vaa-panel.md](docs/vaa-panel.md). Implementation plan: [docs/vaa-panel-plan.md](docs/vaa-panel-plan.md).

- **Roles.** `vaa` and `mao` join the existing `farmer`, `officer` and `admin` roles. The seed creates one account per role using `*_PASSWORD` values from `.env` (`VAA_PASSWORD`, `MAO_PASSWORD` included). The legacy officer console is unchanged.
- **Scope.** A VAA only sees claims from villages assigned by an admin (`vaa_villages`). The JWT carries the village scope, and the server re-checks assignments on every `/vaa/*` request. Out-of-scope claims return 404.
- **Queue.** `GET /vaa/claims` returns claims sorted by loss date / 72-hour deadline with `new`, `pending`, `returned`, `forwarded` buckets, overdue flags, counters and filters for village, crop, state, date and free-text search (claim ID, farmer name, survey number).
- **Claim detail.** Farmer info with call/SMS links, geo-tagged photos (protected endpoint), SVG map of village boundary, parcel polygon, walked boundary and photo points, parcel check (`inside`/`ambiguous`/`outside`/`no_map`), automated flags, weather, masked transcript and merged history. Flags are advisory and never change a claim status.
- **Actions.** Confirm evidence and survey number, forward to MAO (requires confirm first), return to farmer with a mandatory reason and missing-items list, request re-photo (clears existing photos and returns the claim) or site visit, flag suspected misuse for MAO attention, and walk-the-boundary GPS capture. Every action is stored with officer, time and reason in the append-only `vaa_actions` table plus the `Audit` log; `client_id` makes offline retries idempotent.
- **Land tools.** `POST /vaa/claims/{id}/boundary` turns 3+ GPS corners into a polygon, stores a capture and upserts the local parcel for `(village, survey_no)`, then compares recorded area with declared area (tolerance `max(0.1, 10%)` acres). Parcels and village boundaries are demo data, not a land-registry feed; admins upload them via `POST /admin/parcels` and `POST /admin/villages/{key}/boundary`.
- **Offline and notifications.** Actions queue in `localStorage` (`kv-vaa-queue`) and replay in order when online. In-app notifications cover new claims, deadlines within 12 hours (`vaa`) and forwarded/flagged/site-visit events (`mao`). Browser notifications are opt-in. The shell must be loaded once; there is no service-worker cache.
- **Languages.** English, Hindi and Telugu strings are included for the panel.

### Try it locally

1. Sign in as `admin` (`ADMIN_PASSWORD`) and assign a village to the `vaa` user, for example with the API:

   ```powershell
   $admin = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/login -ContentType application/json -Body '{"username":"admin","password":"<ADMIN_PASSWORD>"}'
   $h = @{ Authorization = "Bearer $($admin.access_token)" }
   $vaa = (Invoke-RestMethod -Uri http://127.0.0.1:8000/admin/vaa -Headers $h) | Where-Object username -eq "vaa"
   Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/admin/vaa/$($vaa.id)/villages" -Headers $h -ContentType application/json -Body '{"village":"Rampur"}'
   ```

2. Sign in as `vaa` (`VAA_PASSWORD`). Its claims from assigned villages appear ordered by deadline. Confirm a claim, then forward it to the MAO or return it with a reason and missing items; use Walk boundary to record a plot polygon from the field.
3. Sign in as `mao` (`MAO_PASSWORD`) to open the dashboard. Use Queue to review forwarded claims and Notifications to follow up on alerts.
4. Run `.venv\Scripts\python -m pytest backend/test_vaa.py -q` for the VAA tests and `npm.cmd --prefix web run build` for the web build.

## Fresh checkout and performance checks

With Python 3.11 and Node 22 installed on Windows, run `./start.ps1` to install dependencies, type-check, test, build and launch a temporary DEMO at http://127.0.0.1:8086/portal/. Use `./start.ps1 -NoStart` for verification only. No local .env is needed. For configured deployments see [the run guide](docs/RUN.md).

- `.venv/Scripts/python -m pytest backend -q` runs the suite including the real model upload test and the separate mocked handoff and PDF test.
- `.venv/Scripts/python scripts/measure_coverage.py` measures backend/app line coverage with coverage.py. The script fails below the 60% target or on a test failure.
- `.venv/Scripts/python backend/measure_packet.py` times one synthetic PDF without photos in isolated storage. The target is under one minute.
- `./scripts/demo.ps1` starts another demo after setup. The launcher prints a temporary password. Keep the terminal off-screen.
