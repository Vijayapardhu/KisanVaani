# KisanVaani explained file by file

[GitHub snapshot cdcc301](https://github.com/Vijayapardhu/KisanVaani/tree/cdcc301) · 162 tracked files · English, Hindi and Telugu

KisanVaani helps a farmer report crop damage, submit evidence and follow an officer’s review. It also explains government schemes in chat. This repository is a sandbox. A KisanVaani receipt acknowledges an internal report. Filing an insurance claim, confirming eligibility and paying compensation remain external processes.

## A five-minute walkthrough

Imagine a farmer saying “Heavy rain flooded two acres of my rice field yesterday.” The sentence could supply the crop, damage type, area and date. The app still needs the village and survey number. The farmer can answer one question at a time. A shared location can suggest villages, but the farmer chooses which village to record.

1. **Receive.** Telegram delivers an update. The local poller forwards it to the Telegram worker. The webhook converts it to an Incoming object. A common processor checks whether this message was already processed and finds the farmer.
2. **Understand.** A voice note is converted to text. The conversation code checks for a scheme question, an existing claim action or an answer to a pending question. The extraction model proposes structured values. Validation rejects impossible inputs such as a future loss date.
3. **Remember.** A Conversation row holds the incomplete draft. A Claim row is created once all six fields are present. The farmer’s contact is stored separately, which lets an updated telephone number appear on a newly generated receipt for an older claim.
4. **Check.** The farmer supplies three photos. The service compares location, time, weather, image similarity and predicted damage. For example, an image confidence below 0.60 adds an uncertainty flag. A Telegram location used in place of embedded photo GPS also triggers review.
5. **Review.** An officer opens the claim and sees the evidence and the history. An allowed status change updates the claim and records a transition. A separate delivery job sends the linked farmer a status message. A failed message does not undo the review.
6. **Follow up.** The farmer opens My Claims or asks the bot for status. A submitted or under-review claim can be withdrawn with confirmation. Its history remains available.

## Architecture

```text
Telegram → polling worker or webhook → telegram.py ┐
WhatsApp → Meta or Twilio webhook ────────────────┴→ whatsapp.process
                                                        │
                                       chat actions or voice and text
                                          ├─ claims.py → evidence.py → PDF
                                          └─ schemes.py → guides and alerts
                                                        │
                                       SQLite through SQLAlchemy
                                                        │
React browser portal ↔ FastAPI routes ↔ farmer and officer records
```

The arrows summarize responsibilities. Receipts can be created before or after photo submission. The database is shared by the local API and Telegram worker. The web client talks to authenticated HTTP endpoints.

## How to read the file guide

Each filename opens the exact GitHub snapshot. Linked names beneath a Python file jump to its functions or classes. Start with main.py, telegram.py, whatsapp.py, chat.py, claims.py, db.py and web/src/main.tsx. Read the supporting files when you reach their part of the workflow.



## 1. Starting and deploying the app

**[README.md](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/README.md)**  
Setup, local commands, sandbox notes and example workflows. Some notes reflect earlier checkpoints.

**[.env.example](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/.env.example)**  
Template for environment settings. Copy or generate a private .env locally. Never put working credentials in the template.

**[.gitignore](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/.gitignore)**  
Excludes local secrets, SQLite files, temporary media, build products and logs from Git.

**[.dockerignore](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/.dockerignore)**  
Controls which project-root files Docker receives during a build.

**[compose.yaml](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/compose.yaml)**  
Defines how containers, ports, shared storage and the public tunnel fit together.

**[scripts/setup.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/scripts/setup.py)**  
Prepares the local environment file for a fresh checkout. Avoids overwriting an existing configuration.

**[backend/.dockerignore](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/.dockerignore)**  
Filters files when building from the backend directory.

**[backend/Dockerfile](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/Dockerfile)**  
Builds the Python API runtime and defines container startup.

**[backend/requirements.txt](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/requirements.txt)**  
Lists the Python libraries needed for the server, messaging, speech, image processing and reports.

**[backend/local.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/local.py)**  
Loads the project environment, selects local.db, seeds initial accounts and launches the main FastAPI app on port 8000.  
[`main`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/local.py#L8)

**[backend/telegram_local.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/telegram_local.py)**  
Starts a smaller webhook server on port 8011 against the same database. The main service retains scheduled tasks.  
[`main`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/telegram_local.py#L11)

**[backend/telegram_poll.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/telegram_poll.py)**  
Asks Telegram for updates, forwards them to port 8011 and advances the update offset. Useful for a local demo.  
[`forward`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/telegram_poll.py#L15) · [`main`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/telegram_poll.py#L27)

**[backend/telegram_webhook.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/telegram_webhook.py)**  
Registers a public HTTPS endpoint with Telegram. Choose webhook delivery or polling for a bot, since they compete for the same updates.  
[`main`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/telegram_webhook.py#L11)


## 2. API, database and accounts

**[backend/app/main.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/main.py)**  
Creates the FastAPI application, adds middleware, exposes login and summary routes, registers routers and serves web/dist at /portal/.  
[`bound_uploads`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/main.py#L40) · [`invalid`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/main.py#L61) · [`failure`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/main.py#L66) · [`login`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/main.py#L72) · [`claims`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/main.py#L94) · [`summary`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/main.py#L104) · [`accounts`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/main.py#L112)

**[backend/app/config.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/config.py)**  
Validates the database path, web origin and JWT secret when the Python app starts.  
[`Settings`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/config.py#L6)

**[backend/app/db.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py)**  
Defines SQLAlchemy tables, foreign keys, sessions and schema updates. Start with User, Conversation, Claim, Evidence, Verification and Transition.  
[`foreign_keys`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L15) · [`session`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L19) · [`Role`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L24) · [`Status`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L30) · [`Base`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L40) · [`User`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L44) · [`Claim`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L53) · [`Conversation`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L68) · [`Evidence`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L76) · [`Transition`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L91) · [`Audit`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L100) · [`Receipt`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L111) · [`Original`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L117) · [`Verification`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L125) · [`Contact`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L133) · [`SchemeMessage`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L141) · [`SchemeHistory`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L149) · [`SchemeTopic`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L157) · [`SchemeSubscription`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L166) · [`DiscoverySource`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L173) · [`Announcement`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L180) · [`SchemeDelivery`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L191) · [`Reminder`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L200) · [`AccessCode`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L209) · [`ChatPhoto`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L217) · [`PhotoTarget`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L230) · [`FarmerProfile`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L237) · [`FieldPin`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L243) · [`StatusNotice`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L252) · [`FarmerState`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L260) · [`ChatLocation`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L266) · [`migrate`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/db.py#L275)

**[backend/app/seed.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/seed.py)**  
Creates missing demo accounts for the farmer, officer and admin roles. Checks configured passwords against existing bcrypt hashes.  
[`seed`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/seed.py#L9)

**[backend/app/auth.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/auth.py)**  
Validates login input, signs 30-minute access tokens and verifies the user and required role on protected routes.  
[`Login`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/auth.py#L17) · [`Token`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/auth.py#L35) · [`issue`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/auth.py#L40) · [`current`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/auth.py#L50) · [`require`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/auth.py#L69)

**[backend/app/accounts.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/accounts.py)**  
Handles registration, chat pairing, one-use login links and farmer browser sessions. A 30-day HttpOnly cookie can restore access. The database stores a digest of its random value.  
[`Registration`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/accounts.py#L31) · [`Exchange`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/accounts.py#L44) · [`register`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/accounts.py#L51) · [`grant`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/accounts.py#L68) · [`redeem`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/accounts.py#L84) · [`exchange`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/accounts.py#L104) · [`chat_url`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/accounts.py#L113) · [`telegram_url`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/accounts.py#L125) · [`support`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/accounts.py#L130) · [`support_telegram`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/accounts.py#L141) · [`connect`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/accounts.py#L153) · [`chat_farmer`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/accounts.py#L168) · [`pair`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/accounts.py#L185) · [`browser_digest`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/accounts.py#L198) · [`forget`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/accounts.py#L206) · [`remember`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/accounts.py#L216) · [`resume`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/accounts.py#L249) · [`logout`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/accounts.py#L271)

**[backend/app/link.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/link.py)**  
Interactive helper for connecting a demo farmer to a WhatsApp sender or Telegram chat. It checks for an existing binding.  
[`link`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/link.py#L11)

**[backend/app/farmer_info.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_info.py)**  
Validates and encrypts contact details. Provides farmer land records, receipts, photo and location access, plus audited officer contact views and notification status.  
[`Profile`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_info.py#L31) · [`MobileOnly`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_info.py#L76) · [`telegram_profile`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_info.py#L87) · [`cipher`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_info.py#L99) · [`save`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_info.py#L108) · [`load`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_info.py#L117) · [`own_profile`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_info.py#L132) · [`write_profile`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_info.py#L138) · [`farmer_info`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_info.py#L146) · [`delivery`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_info.py#L193) · [`land_records`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_info.py#L207) · [`receipt`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_info.py#L227) · [`farmer_media`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_info.py#L249) · [`pending_photo`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_info.py#L285)


## 3. Chat and speech

**[backend/app/channel.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/channel.py)**  
Defines the shared Incoming format, reads provider settings, retrieves media and sends text, buttons, voice and documents. Derives the sender identity used for account matching.  
[`Channel`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/channel.py#L47) · [`twilio_ready`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/channel.py#L100) · [`meta_ready`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/channel.py#L109) · [`whatsapp_ready`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/channel.py#L117) · [`own_whatsapp`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/channel.py#L121) · [`telegram_ready`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/channel.py#L129) · [`telegram_link_ready`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/channel.py#L133) · [`Incoming`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/channel.py#L137) · [`identity`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/channel.py#L155) · [`send_claim_pdf`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/channel.py#L258) · [`media_bytes`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/channel.py#L306) · [`download`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/channel.py#L314) · [`answer_callback`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/channel.py#L332) · [`send_voice`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/channel.py#L341) · [`MetaAPIError`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/channel.py#L425) · [`send`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/channel.py#L487)

**[backend/app/telegram.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/telegram.py)**  
Validates Telegram webhook requests, turns buttons, contacts, location pins, photos and audio into common messages, then schedules processing.  
[`TelegramUser`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/telegram.py#L19) · [`TelegramChat`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/telegram.py#L24) · [`TelegramFile`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/telegram.py#L29) · [`TelegramPhoto`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/telegram.py#L36) · [`TelegramLocation`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/telegram.py#L43) · [`ReplyTarget`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/telegram.py#L49) · [`SharedContact`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/telegram.py#L57) · [`TelegramMessage`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/telegram.py#L64) · [`TelegramCallbackQuery`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/telegram.py#L80) · [`TelegramUpdate`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/telegram.py#L88) · [`command`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/telegram.py#L95) · [`document_mime`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/telegram.py#L122) · [`translate`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/telegram.py#L139) · [`body`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/telegram.py#L235) · [`webhook`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/telegram.py#L245)

**[backend/app/meta.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/meta.py)**  
Implements the Meta WhatsApp Cloud API handshake, signature checks, message parsing and delivery status handling.  
[`config`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/meta.py#L24) · [`verify`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/meta.py#L36) · [`incoming`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/meta.py#L56) · [`status`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/meta.py#L95) · [`webhook`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/meta.py#L117)

**[backend/app/whatsapp.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/whatsapp.py)**  
Contains the Twilio webhook and common processor used by Telegram too. process handles duplicates and user lookup. respond coordinates speech, routing, extraction and replies.  
[`file`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/whatsapp.py#L70) · [`transcribe`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/whatsapp.py#L79) · [`spoken_step`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/whatsapp.py#L103) · [`clarify`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/whatsapp.py#L178) · [`respond`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/whatsapp.py#L191) · [`process`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/whatsapp.py#L575) · [`signed`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/whatsapp.py#L618) · [`webhook`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/whatsapp.py#L659) · [`Delivery`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/whatsapp.py#L678) · [`delivery`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/whatsapp.py#L685)

**[backend/app/chat.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/chat.py)**  
Routes commands before general extraction. Handles contact sharing, language, locations, claim selection, photo uploads, PDF requests and scheme menus.  
[`welcome`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/chat.py#L46) · [`reply`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/chat.py#L61) · [`greet`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/chat.py#L73) · [`link_account`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/chat.py#L113) · [`portal`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/chat.py#L133) · [`select_claim`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/chat.py#L141) · [`stored_photo`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/chat.py#L165) · [`active_pin`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/chat.py#L185) · [`photo`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/chat.py#L192) · [`photo_choices`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/chat.py#L307) · [`updated_document`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/chat.py#L314) · [`step_reply`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/chat.py#L342) · [`simple_schemes`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/chat.py#L404) · [`telegram_menu`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/chat.py#L452) · [`handle`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/chat.py#L556)

**[backend/app/telegram_ui.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/telegram_ui.py)**  
Holds translated bot prompts and controls which button callbacks are accepted. A label is what the farmer sees. The callback value identifies the action.  
[`say`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/telegram_ui.py#L370) · [`choices`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/telegram_ui.py#L374) · [`action`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/telegram_ui.py#L378)

**[backend/app/messages.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/messages.py)**  
Provides translated message templates shared by the conversational flows.  
[`message`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/messages.py#L125)

**[backend/app/greetings.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/greetings.py)**  
Builds or selects the language-choice, location and support recordings used during onboarding.  
[`audio_path`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/greetings.py#L31) · [`build_intro`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/greetings.py#L35) · [`build_prompts`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/greetings.py#L46)

**[backend/app/speech.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/speech.py)**  
Converts reply text into MP3 audio with Edge TTS voices selected by language.  
[`speak`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/speech.py#L14)

**[backend/app/groq.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/groq.py)**  
Defines the six claim fields and transcription types. Uses Whisper large v3 for Groq transcription and GPT-OSS 20B for structured extraction.  
[`Fields`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/groq.py#L15) · [`Transcript`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/groq.py#L39) · [`transcribe`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/groq.py#L66) · [`CropTurn`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/groq.py#L116) · [`extract`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/groq.py#L132)

**[sarvam_sample.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/sarvam_sample.py)**  
Standalone Sarvam transcription example using the Telugu welcome recording. The live Sarvam-first path is in whatsapp.py, with Groq as backup.

**[backend/app/farmer_steps.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_steps.py)**  
Builds localized choices, interprets crop answers and prepares short prompts and topic buttons.  
[`local`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_steps.py#L12) · [`options`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_steps.py#L41) · [`crop_buttons`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_steps.py#L51) · [`crop_answer`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_steps.py#L72) · [`topic_question`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_steps.py#L92) · [`topic_buttons`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/farmer_steps.py#L105)

**[backend/app/claims.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/claims.py)**  
Combines earlier answers with newly extracted facts. record asks for the first missing field or creates the claim, location snapshot, first history event and audit entry.  
[`crop_context`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/claims.py#L21) · [`new_facts`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/claims.py#L38) · [`followup`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/claims.py#L46) · [`record`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/claims.py#L72)

**[backend/app/claim_progress.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/claim_progress.py)**  
Builds Telegram claim pages, timelines, photo counts and receipt buttons for the current farmer.  
[`crop_name`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/claim_progress.py#L15) · [`narration`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/claim_progress.py#L22) · [`requested`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/claim_progress.py#L34) · [`stage`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/claim_progress.py#L61) · [`history`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/claim_progress.py#L67) · [`detail`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/claim_progress.py#L97)


## 4. Locations, evidence and officer review

**[backend/app/states.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/states.py)**  
Tests a coordinate against local state polygons. Its result helps choose scheme information.  
[`boundaries`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/states.py#L10) · [`inside`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/states.py#L23) · [`state_at`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/states.py#L35)

**[backend/app/india_states.json.gz](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/india_states.json.gz)**  
Compressed state boundary polygons used for offline point-in-polygon lookup.

**[backend/app/INDIA_STATES.md](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/INDIA_STATES.md)**  
Documents boundary sources, attribution and approximation limits.

**[backend/app/villages.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/villages.py)**  
Searches nearby place records, formats localized names and validates a selected village against the offered choices.  
[`cells`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/villages.py#L16) · [`nearby_places`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/villages.py#L30) · [`nearby`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/villages.py#L53) · [`location_button`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/villages.py#L57) · [`suggest`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/villages.py#L61) · [`selection`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/villages.py#L85) · [`display_name`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/villages.py#L113)

**[backend/app/india_places.tsv.gz](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/india_places.tsv.gz)**  
Compressed place index used by nearby village search.

**[backend/app/india_labels.tsv.gz](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/india_labels.tsv.gz)**  
Compressed language labels for place names.

**[backend/build_villages.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/build_villages.py)**  
Builds the offline village search data.  
[`build`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/build_villages.py#L12)

**[backend/place_labels.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/place_labels.py)**  
Produces localized place labels, including phonetic conversions.  
[`phonetic`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/place_labels.py#L30) · [`labels`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/place_labels.py#L57)

**[backend/app/photos.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/photos.py)**  
Decodes JPEGs, reads EXIF coordinates and time, prepares live captures and checks near-duplicate images.  
[`Photo`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/photos.py#L21) · [`coordinate`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/photos.py#L32) · [`read_photo`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/photos.py#L47) · [`read_live_photo`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/photos.py#L51) · [`jpeg_image`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/photos.py#L70) · [`parse_photo`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/photos.py#L94) · [`parse_live_photo`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/photos.py#L117) · [`near_duplicate`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/photos.py#L150)

**[backend/app/model.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/model.py)**  
Loads MobileNetV2 with a four-class output layer and returns each photo’s highest scoring damage label and confidence.  
[`network`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/model.py#L14) · [`trained`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/model.py#L21) · [`predict`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/model.py#L31)

**[backend/app/damage.pt](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/damage.pt)**  
Saved PyTorch parameters and label information. The server loads this checkpoint for predictions.

**[backend/app/weather.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/weather.py)**  
Requests historical Open-Meteo data for up to seven days around the reported loss. Compares rain, heat and wind with the reported damage.  
[`Daily`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/weather.py#L9) · [`Weather`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/weather.py#L17) · [`lookup`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/weather.py#L24) · [`mismatch`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/weather.py#L72)

**[backend/app/evidence.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/evidence.py)**  
Authorizes claim access, checks batches of three images, calls the classifier and weather service, records evidence and flags mismatches for review.  
[`Prediction`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/evidence.py#L53) · [`Result`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/evidence.py#L61) · [`authorized`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/evidence.py#L69) · [`fingerprint`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/evidence.py#L76) · [`duplicate_claim`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/evidence.py#L85) · [`reasons_for`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/evidence.py#L96) · [`save_batch`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/evidence.py#L138) · [`upload`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/evidence.py#L199) · [`upload_live`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/evidence.py#L214) · [`verify_batch`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/evidence.py#L245) · [`verification`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/evidence.py#L262) · [`evidence_photo`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/evidence.py#L269)

**[backend/app/packet.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/packet.py)**  
Draws a one-page A4 receipt using ReportLab. Includes contact, village, survey number, crop, affected acreage, loss date, photo status and sandbox notice.  
[`allocate`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/packet.py#L26) · [`packet`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/packet.py#L31)

**[backend/app/fonts/Devanagari.ttf](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/fonts/Devanagari.ttf)**  
Embedded typeface used for Hindi text in receipts.

**[backend/app/fonts/Devanagari-OFL.txt](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/fonts/Devanagari-OFL.txt)**  
License terms for the Devanagari font.

**[backend/app/fonts/Telugu.ttf](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/fonts/Telugu.ttf)**  
Embedded typeface used for Telugu text in receipts.

**[backend/app/fonts/Telugu-OFL.txt](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/fonts/Telugu-OFL.txt)**  
License terms for the Telugu font.

**[backend/app/tracking.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/tracking.py)**  
Lists claims, enforces the officer status sequence, handles farmer withdrawals and produces monthly summaries and CSV exports.  
[`deadline`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/tracking.py#L51) · [`masked`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/tracking.py#L55) · [`Row`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/tracking.py#L59) · [`Event`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/tracking.py#L71) · [`Detail`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/tracking.py#L76) · [`Change`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/tracking.py#L85) · [`row`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/tracking.py#L90) · [`queue`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/tracking.py#L108) · [`detail`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/tracking.py#L121) · [`audit`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/tracking.py#L147) · [`change`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/tracking.py#L162) · [`Withdrawal`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/tracking.py#L178) · [`withdraw`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/tracking.py#L184) · [`transition`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/tracking.py#L198) · [`Monthly`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/tracking.py#L225) · [`report`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/tracking.py#L233) · [`monthly`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/tracking.py#L252) · [`export`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/tracking.py#L257)

**[backend/app/status_alerts.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/status_alerts.py)**  
Reserves each status delivery, verifies the linked private Telegram address, sends the translated status and retries selected transient errors.  
[`now`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/status_alerts.py#L15) · [`deliver`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/status_alerts.py#L19) · [`flush`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/status_alerts.py#L85)

**[backend/app/reminders.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/reminders.py)**  
Runs scheduled work, including evidence reminders, scheme discovery, guide refreshes and pending status messages. Tracks the contact address separately from the farmer’s mobile.  
[`cipher`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/reminders.py#L40) · [`inbound`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/reminders.py#L47) · [`failure`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/reminders.py#L58) · [`deliver`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/reminders.py#L70) · [`tick`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/reminders.py#L109) · [`lifespan`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/reminders.py#L175)


## 5. Government schemes and notifications

**[backend/app/schemes.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/schemes.py)**  
Builds state menus, chooses national and regional cards, combines updates with saved material and formats benefits, eligibility, documents and application steps.  
[`tr`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/schemes.py#L29) · [`catalog`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/schemes.py#L33) · [`state_picker`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/schemes.py#L57) · [`timestamp`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/schemes.py#L72) · [`public_listing`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/schemes.py#L76) · [`scheme_menu`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/schemes.py#L95) · [`scheme_data`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/schemes.py#L138) · [`pages`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/schemes.py#L179) · [`guide_page`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/schemes.py#L190) · [`save_state`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/schemes.py#L238) · [`show_menu`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/schemes.py#L244) · [`locate`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/schemes.py#L261) · [`schemes`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/schemes.py#L271)

**[backend/app/scheme_api.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/scheme_api.py)**  
Provides authenticated read-only routes under /api/schemes for listings, details and announcements.  
[`listing`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/scheme_api.py#L20) · [`announcements`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/scheme_api.py#L47) · [`detail`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/scheme_api.py#L61)

**[backend/app/scheme_guides.json](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/scheme_guides.json)**  
Saved multilingual scheme summaries, state labels and regional guidance for fallback use.

**[backend/app/scheme_links.json](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/scheme_links.json)**  
Maps states to government reference links used by the catalog.

**[backend/app/government.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/government.py)**  
Fetches public HTML and PDF sources, extracts text, checks summaries and maintains the guide cache.  
[`download`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/government.py#L55) · [`public_text`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/government.py#L68) · [`read_public_page`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/government.py#L74) · [`amount`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/government.py#L104) · [`facts`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/government.py#L111) · [`passage`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/government.py#L231) · [`checked_summary`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/government.py#L246) · [`summarize`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/government.py#L280) · [`summarize_scheme`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/government.py#L285) · [`read_cache`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/government.py#L344) · [`publish`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/government.py#L354) · [`refresh`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/government.py#L363) · [`lookup`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/government.py#L434)

**[backend/app/regional.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/regional.py)**  
Recognizes specific text patterns in state agriculture department pages and returns structured guidance.  
[`regional`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/regional.py#L6)

**[backend/app/myscheme.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/myscheme.py)**  
Optional API Setu myScheme client with search, detail retrieval, translation and caching. Availability depends on credentials.  
[`credentials`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/myscheme.py#L26) · [`cached`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/myscheme.py#L35) · [`request`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/myscheme.py#L63) · [`clean`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/myscheme.py#L83) · [`rich`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/myscheme.py#L87) · [`hits`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/myscheme.py#L99) · [`translate`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/myscheme.py#L114) · [`search`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/myscheme.py#L151) · [`listing`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/myscheme.py#L188) · [`fetch_details`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/myscheme.py#L203) · [`details`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/myscheme.py#L244)

**[backend/app/announcement_sources.json](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/announcement_sources.json)**  
Configuration for the public sources monitored for announcements.

**[backend/app/discovery.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/discovery.py)**  
Scans sources, distinguishes the initial baseline from new items, deduplicates announcements and prepares translated notices.  
[`now`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/discovery.py#L77) · [`region`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/discovery.py#L81) · [`candidates`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/discovery.py#L99) · [`record`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/discovery.py#L167) · [`health`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/discovery.py#L194) · [`scan`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/discovery.py#L212) · [`translate`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/discovery.py#L256) · [`notice_guide`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/discovery.py#L292) · [`discover`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/discovery.py#L321)

**[backend/app/alerts.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/alerts.py)**  
Manages opt-in preferences. Matches announcements to state and language, sends text and voice and records delivery attempts.  
[`preferences`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/alerts.py#L39) · [`headline`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/alerts.py#L62) · [`bind_message`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/alerts.py#L66) · [`notice_details`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/alerts.py#L78) · [`voice_audio`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/alerts.py#L93) · [`deliver_audio`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/alerts.py#L101) · [`recent`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/alerts.py#L162) · [`deliver`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/alerts.py#L185) · [`dispatch`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/alerts.py#L263)

**[backend/app/scheme_history.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/scheme_history.py)**  
Stores limited, encrypted conversational history. Helps resolve references such as “the second one” and supports forgetting the context.  
[`cipher`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/scheme_history.py#L19) · [`redact`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/scheme_history.py#L25) · [`read`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/scheme_history.py#L34) · [`append`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/scheme_history.py#L46) · [`forget`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/scheme_history.py#L76) · [`focus`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/scheme_history.py#L83) · [`last_list`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/scheme_history.py#L93) · [`ordinal`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/scheme_history.py#L97)

**[backend/app/dialogue.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/dialogue.py)**  
Interprets follow-up questions and checks that replies are supported by available scheme information.  
[`Decision`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/dialogue.py#L26) · [`decide`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/dialogue.py#L108) · [`numbers`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/dialogue.py#L149) · [`normalize`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/dialogue.py#L153) · [`supported`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/dialogue.py#L163) · [`dialogue`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/dialogue.py#L192)

**[backend/app/voice_schemes.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/voice_schemes.py)**  
Uses reply IDs, scheme names and recent context to recognize spoken scheme questions before crop-loss extraction.  
[`compact`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/voice_schemes.py#L64) · [`named`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/voice_schemes.py#L68) · [`remember`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/voice_schemes.py#L90) · [`reply_context`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/voice_schemes.py#L102) · [`answer`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/voice_schemes.py#L122)

**[backend/send_scheme.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/send_scheme.py)**  
Manual notification utility. Previews by default, filters subscribed farmers, sends voice and buttons and prevents duplicate sends within a campaign.  
[`ManualNotice`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/send_scheme.py#L32) · [`recipient`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/send_scheme.py#L40) · [`compose`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/send_scheme.py#L73) · [`run`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/send_scheme.py#L95) · [`main`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/send_scheme.py#L173)

**[send_scheme.cmd](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/send_scheme.cmd)**  
Windows CMD launcher for the Python utility. Uses the project virtual environment and forwards arguments.


## 6. Browser portal

**[web/index.html](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/index.html)**  
HTML shell containing the React mount point.

**[web/src/main.tsx](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/src/main.tsx)**  
Initializes the three languages, restores sessions, exchanges private login links and chooses the farmer, officer or admin screen.

**[web/src/Access.tsx](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/src/Access.tsx)**  
Login and registration forms with validation, password visibility controls and error messages.

**[web/src/Support.tsx](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/src/Support.tsx)**  
Connects the portal to Telegram and WhatsApp support links. Selects the API base according to where the UI is served.

**[web/src/FarmerHome.tsx](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/src/FarmerHome.tsx)**  
Farmer workspace with My Claims and My Details, farm records, PDF download and withdrawal confirmation.

**[web/src/Contact.tsx](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/src/Contact.tsx)**  
Displays the farmer’s saved contact, offers Telegram sharing when missing and refreshes officer contact and map information.

**[web/src/Evidence.tsx](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/src/Evidence.tsx)**  
Coordinates the selected claim, camera capture, file uploads, location permissions and verification results.

**[web/src/Tracking.tsx](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/src/Tracking.tsx)**  
Shared claim details and timeline, farmer photo gallery and map, officer dashboard, filters, queue and status controls.

**[web/src/Officer.tsx](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/src/Officer.tsx)**  
Composes the officer workspace and implements the monthly report and CSV download. The overview and claim queue live in Tracking.tsx.

**[web/src/Report.tsx](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/src/Report.tsx)**  
Displays evidence flags, per-photo predictions, confidence scores and the weather summary.

**[web/src/Valley.tsx](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/src/Valley.tsx)**  
Draws the agricultural landscape used on the entry page.

**[web/src/en.json](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/src/en.json)**  
English labels, prompts and validation messages for the web UI.

**[web/src/hi.json](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/src/hi.json)**  
Hindi translations for the same interface keys.

**[web/src/te.json](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/src/te.json)**  
Telugu translations for the same interface keys.

**[web/src/style.css](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/src/style.css)**  
Shared base styles for forms, evidence, queue controls and reports.

**[web/src/portal.css](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/src/portal.css)**  
Shared portal appearance, entry screen, header, responsive frame and inner scrolling.

**[web/src/farmer.css](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/src/farmer.css)**  
Farmer-specific layouts for claims, contacts, farm records, image previews and maps.

**[web/src/officer.css](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/src/officer.css)**  
Full-width dashboard layout, navigation, summary counts, status colors and responsive claim rows.

**[web/package.json](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/package.json)**  
Frontend dependencies and npm development and production build commands.

**[web/package-lock.json](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/package-lock.json)**  
Pinned dependency graph for reproducible npm installs.

**[web/tsconfig.json](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/tsconfig.json)**  
TypeScript compiler configuration and strict checking rules.

**[web/vite.config.ts](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/vite.config.ts)**  
Vite development configuration and API routing.

**[web/nginx.conf](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/nginx.conf)**  
Serves the built frontend and proxies /api/ requests to the backend container.

**[web/Dockerfile](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/Dockerfile)**  
Builds the web client and prepares the runtime web server.

**[web/.dockerignore](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/web/.dockerignore)**  
Excludes unnecessary frontend files from the web container build.


## 7. Model training, evaluation and demo data

**[backend/dataset.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/dataset.py)**  
Downloads and loads the image dataset by split for training or evaluation.  
[`dataset`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/dataset.py#L15) · [`download`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/dataset.py#L22)

**[backend/sources.json](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/sources.json)**  
Source manifest for acquiring the image examples.

**[backend/train.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/train.py)**  
Intended training and fine-tuning script. Line 189 joins a file write and a print statement without a separator. This snapshot cannot run this script until that syntax error is fixed.

**[backend/eval.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/eval.py)**  
Checks for identical benchmark files, runs the saved network, builds a confusion matrix and calculates test accuracy.  
[`hashes`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/eval.py#L11) · [`evaluate`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/eval.py#L19)

**[metrics.json](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/metrics.json)**  
Root evaluation record. Its SHA-256 checkpoint identifier matches the checked-in damage.pt. Reports 12 correct out of 12 test images.

**[backend/metrics.json](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/metrics.json)**  
Different checkpoint record. Reports 10 correct out of 12. Its checkpoint identifier does not match this snapshot’s damage.pt.

**[backend/demo.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/demo.py)**  
Generates a synthetic claim and JPEG evidence fixtures with controllable GPS and time metadata.  
[`fixture`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/demo.py#L14) · [`demo`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/demo.py#L39)

**[eval/labels.json](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/labels.json)**  
Expected speech examples and ground truth used for extraction evaluation.

**[eval/generate.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/generate.py)**  
Synthesizes missing evaluation recordings from the labeled example text.

**[eval/eval_extraction.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/eval_extraction.py)**  
Runs the speech and extraction benchmark against expected fields.  
[`with_quota_wait`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/eval_extraction.py#L19)


## 8. Automated tests

**[backend/conftest.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/conftest.py)**  
Sets up a temporary test database and resets the tables between tests.  
[`isolated_database`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/conftest.py#L8) · [`reset_tables`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/conftest.py#L26)

**[backend/test_access.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_access.py)**  
Checks signup and chat intake.  
[`test_registration`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_access.py#L13) · [`test_chat_intake`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_access.py#L39)

**[backend/test_alerts.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_alerts.py)**  
Checks scheme discovery, regional targeting and notification delivery.  
[`test_discovery_and_delivery`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_alerts.py#L8) · [`test_pib_scope`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_alerts.py#L140)

**[backend/test_crop_chat.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_crop_chat.py)**  
Checks Sarvam and fallback transcription, spoken or tapped crop answers and village selection.  
[`test_telegram_sarvam_and_backup`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_crop_chat.py#L10) · [`test_tap_and_speak_crop_steps`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_crop_chat.py#L34) · [`test_localized_village_options`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_crop_chat.py#L153) · [`test_location_during_crop_conversation`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_crop_chat.py#L183) · [`test_manual_village_when_offline_index_cannot_match`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_crop_chat.py#L308)

**[backend/test_dialogue.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_dialogue.py)**  
Checks clarification, contextual replies and handling of uncertain audio or unsupported facts.  
[`test_clarification_language_and_audio`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_dialogue.py#L5) · [`test_unclear_before_location`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_dialogue.py#L31) · [`test_contextual_spoken_answers`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_dialogue.py#L58) · [`test_reject_unsupported_amount_and_wrong_script`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_dialogue.py#L122) · [`test_uncertain_audio_second_pass`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_dialogue.py#L144)

**[backend/test_evidence.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_evidence.py)**  
Tests image upload, live capture, weather, similarity and evidence schema migration.  
[`test_weather`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_evidence.py#L11) · [`test_upload`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_evidence.py#L37) · [`test_live_upload`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_evidence.py#L121) · [`test_migrate_adds_live_columns`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_evidence.py#L206) · [`test_pass_and_similarity`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_evidence.py#L247)

**[backend/test_government.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_government.py)**  
Tests cached guide updates and parsing of public source material.  
[`test_daily_guides`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_government.py#L4)

**[backend/test_meta.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_meta.py)**  
Tests Meta webhook verification, message delivery, media retrieval and provider configuration.  
[`configure`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_meta.py#L20) · [`payload`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_meta.py#L40) · [`text_message`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_meta.py#L59) · [`audio_message`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_meta.py#L63) · [`test_handshake`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_meta.py#L76) · [`test_inbound_text_and_known_bad`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_meta.py#L133) · [`test_signature_required_when_secret_set`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_meta.py#L196) · [`test_send_routes_to_meta`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_meta.py#L237) · [`test_send_error_is_meta_api_error`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_meta.py#L288) · [`test_partial_meta_config_rejected`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_meta.py#L319) · [`test_meta_media_download_and_known_bad`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_meta.py#L341) · [`test_reminder_status_mapping`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_meta.py#L420) · [`test_support_link_uses_meta`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_meta.py#L444)

**[backend/test_myscheme.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_myscheme.py)**  
Tests the optional live scheme integration, fallback, caching and multilingual guide pages.  
[`feed`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_myscheme.py#L9) · [`test_dynamic_scheme_and_telegram`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_myscheme.py#L67) · [`test_fallback_and_key_reload`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_myscheme.py#L100) · [`test_upstream_error_and_cache`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_myscheme.py#L115) · [`test_languages_and_pages`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_myscheme.py#L130)

**[backend/test_roles.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_roles.py)**  
Tests API role restrictions.  
[`test_access`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_roles.py#L8)

**[backend/test_scheme_history.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_scheme_history.py)**  
Tests follow-up references, switching schemes and retention.  
[`test_conversation_remembers_order_and_switches`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_scheme_history.py#L6) · [`test_history_retention_and_language_references`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_scheme_history.py#L77)

**[backend/test_send_scheme.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_send_scheme.py)**  
Simulates a manual campaign and checks preview, recipient filters, unsubscribe and duplicate prevention.  
[`test_manual_notification`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_send_scheme.py#L7)

**[backend/test_telegram.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_telegram.py)**  
Tests webhook authentication, account links, location, photos, PDFs, scheme guides and Telegram transport.  
[`configure`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_telegram.py#L20) · [`update`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_telegram.py#L41) · [`message`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_telegram.py#L45) · [`webhook`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_telegram.py#L64) · [`test_webhook_security_help_and_dedupe`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_telegram.py#L78) · [`test_support_connect_and_linking`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_telegram.py#L252) · [`test_telegram_location_pin_and_photos`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_telegram.py#L327) · [`test_guides_for_every_language_and_state`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_telegram.py#L619) · [`test_offline_state_catalog`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_telegram.py#L647) · [`test_telegram_send_and_download`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_telegram.py#L663) · [`test_telegram_translate`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_telegram.py#L772) · [`test_telegram_reminder_ignores_whatsapp_window`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_telegram.py#L936)

**[backend/test_tracking.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_tracking.py)**  
Tests claim progression, withdrawals, contact details, remembered sessions, reports, notifications, receipts and farmer galleries.  
[`case`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_tracking.py#L14) · [`test_flow`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_tracking.py#L52) · [`test_reminders`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_tracking.py#L126) · [`test_closed_window`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_tracking.py#L179) · [`test_farmer_details_and_alert`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_tracking.py#L209) · [`test_remembered_farmer`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_tracking.py#L286) · [`test_withdraw_own_application`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_tracking.py#L325) · [`test_mobile_formats`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_tracking.py#L355) · [`test_land_and_receipt`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_tracking.py#L364) · [`test_partial_farmer_gallery`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_tracking.py#L413)

**[backend/test_voice.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_voice.py)**  
Tests voice intake, transcription hints, downloads and message spacing.  
[`test_voice`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_voice.py#L12) · [`test_transcribe_hints_language_and_domain_terms`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_voice.py#L136) · [`test_download`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_voice.py#L161) · [`test_sandbox_spacing`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_voice.py#L211)

**[backend/test_voice_schemes.py](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_voice_schemes.py)**  
Checks that asking about a scheme during an unfinished crop claim reaches the right conversation.  
[`test_scheme_voice_with_pending_claim`](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/test_voice_schemes.py#L8)


## 9. Audio library

**[backend/app/welcome_en.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/welcome_en.mp3)**  
English welcome and location request.

**[backend/app/welcome_hi.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/welcome_hi.mp3)**  
Hindi welcome and location request.

**[backend/app/welcome_intro.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/welcome_intro.mp3)**  
Combined multilingual greeting that asks the farmer to choose a language.

**[backend/app/welcome_location_en.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/welcome_location_en.mp3)**  
English location-sharing prompt.

**[backend/app/welcome_location_hi.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/welcome_location_hi.mp3)**  
Hindi location-sharing prompt.

**[backend/app/welcome_location_te.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/welcome_location_te.mp3)**  
Telugu location-sharing prompt.

**[backend/app/welcome_support_en.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/welcome_support_en.mp3)**  
English explanation of crop and scheme support.

**[backend/app/welcome_support_hi.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/welcome_support_hi.mp3)**  
Hindi explanation of crop and scheme support.

**[backend/app/welcome_support_te.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/welcome_support_te.mp3)**  
Telugu explanation of crop and scheme support.

**[backend/app/welcome_te.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/backend/app/welcome_te.mp3)**  
Telugu welcome and location request.

**[eval/en1.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/en1.mp3)**  
Synthetic English example 1. Compare it with record en1 in eval/labels.json.

**[eval/en10.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/en10.mp3)**  
Synthetic English example 10. Compare it with record en10 in eval/labels.json.

**[eval/en2.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/en2.mp3)**  
Synthetic English example 2. Compare it with record en2 in eval/labels.json.

**[eval/en3.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/en3.mp3)**  
Synthetic English example 3. Compare it with record en3 in eval/labels.json.

**[eval/en4.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/en4.mp3)**  
Synthetic English example 4. Compare it with record en4 in eval/labels.json.

**[eval/en5.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/en5.mp3)**  
Synthetic English example 5. Compare it with record en5 in eval/labels.json.

**[eval/en6.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/en6.mp3)**  
Synthetic English example 6. Compare it with record en6 in eval/labels.json.

**[eval/en7.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/en7.mp3)**  
Synthetic English example 7. Compare it with record en7 in eval/labels.json.

**[eval/en8.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/en8.mp3)**  
Synthetic English example 8. Compare it with record en8 in eval/labels.json.

**[eval/en9.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/en9.mp3)**  
Synthetic English example 9. Compare it with record en9 in eval/labels.json.

**[eval/hi1.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/hi1.mp3)**  
Synthetic Hindi example 1. Compare it with record hi1 in eval/labels.json.

**[eval/hi10.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/hi10.mp3)**  
Synthetic Hindi example 10. Compare it with record hi10 in eval/labels.json.

**[eval/hi2.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/hi2.mp3)**  
Synthetic Hindi example 2. Compare it with record hi2 in eval/labels.json.

**[eval/hi3.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/hi3.mp3)**  
Synthetic Hindi example 3. Compare it with record hi3 in eval/labels.json.

**[eval/hi4.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/hi4.mp3)**  
Synthetic Hindi example 4. Compare it with record hi4 in eval/labels.json.

**[eval/hi5.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/hi5.mp3)**  
Synthetic Hindi example 5. Compare it with record hi5 in eval/labels.json.

**[eval/hi6.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/hi6.mp3)**  
Synthetic Hindi example 6. Compare it with record hi6 in eval/labels.json.

**[eval/hi7.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/hi7.mp3)**  
Synthetic Hindi example 7. Compare it with record hi7 in eval/labels.json.

**[eval/hi8.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/hi8.mp3)**  
Synthetic Hindi example 8. Compare it with record hi8 in eval/labels.json.

**[eval/hi9.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/hi9.mp3)**  
Synthetic Hindi example 9. Compare it with record hi9 in eval/labels.json.

**[eval/te1.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/te1.mp3)**  
Synthetic Telugu example 1. Compare it with record te1 in eval/labels.json.

**[eval/te10.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/te10.mp3)**  
Synthetic Telugu example 10. Compare it with record te10 in eval/labels.json.

**[eval/te2.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/te2.mp3)**  
Synthetic Telugu example 2. Compare it with record te2 in eval/labels.json.

**[eval/te3.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/te3.mp3)**  
Synthetic Telugu example 3. Compare it with record te3 in eval/labels.json.

**[eval/te4.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/te4.mp3)**  
Synthetic Telugu example 4. Compare it with record te4 in eval/labels.json.

**[eval/te5.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/te5.mp3)**  
Synthetic Telugu example 5. Compare it with record te5 in eval/labels.json.

**[eval/te6.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/te6.mp3)**  
Synthetic Telugu example 6. Compare it with record te6 in eval/labels.json.

**[eval/te7.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/te7.mp3)**  
Synthetic Telugu example 7. Compare it with record te7 in eval/labels.json.

**[eval/te8.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/te8.mp3)**  
Synthetic Telugu example 8. Compare it with record te8 in eval/labels.json.

**[eval/te9.mp3](https://github.com/Vijayapardhu/KisanVaani/blob/cdcc301/eval/te9.mp3)**  
Synthetic Telugu example 9. Compare it with record te9 in eval/labels.json.

## Where the data lives

| Question | Database records | Practical meaning |
|---|---|---|
| Who is this farmer? | User, Contact, FarmerProfile | The account binding, encrypted messaging address and name/mobile serve different purposes. User.phone is a sender identity digest. A Telegram chat ID cannot supply the mobile number. |
| What was the last question? | Conversation | A draft holds known fields and the next missing field until claim creation. |
| What land did they report? | Claim, FieldPin | Each claim records the village, survey number, crop, affected acres, damage type and date. Two claims can overlap. Never add their affected acres to infer total holdings. |
| Where are the pictures? | ChatPhoto, PhotoTarget, Evidence, Original, Verification | Partial uploads are staged. Completed batches have evidence metadata, original JPEGs and a verification report. |
| Who changed a claim? | Transition, Audit, StatusNotice | The history shows status events, the audit records actions and the notice tracks delivery separately. |
| What does “this scheme” mean? | FarmerState, SchemeMessage, SchemeTopic, SchemeHistory | The saved state narrows the list. Reply IDs and recent context help identify the scheme being discussed. |
| Has this notification already gone out? | SchemeSubscription, Announcement, SchemeDelivery, ManualNotice | Automatic announcements and manual campaigns have separate delivery records. |
| What does Receipt store? | Receipt | Incoming message IDs prevent duplicate processing. The PDF is rendered separately by packet.py. |

## Claim decisions

```text
Submitted → Under review → Verified → Approved → Settled
                                   ↘ Rejected → Settled
Submitted or Under review → Withdrawn
```

Verification requires a stored evidence report. A flag calls attention to a possible issue. The classifier does not approve a claim. The application has a Settled status, but updating it does not transfer money.

## What to say during a demonstration

- **Why voice?** A farmer can describe the loss in a familiar language and answer only the missing questions. Buttons provide an alternative when speech recognition is uncertain.
- **Why three photographs?** Several views allow comparison of image content, timestamps and locations. These checks can still be wrong.
- **Why can a scheme answer be out of date?** Sources have different update schedules. The bot can fall back to stored guides. The official department decides eligibility and deadlines.
- **How accurate is the image model?** The matching metrics file reports 12 correct predictions on 12 test images. That small benchmark cannot establish field accuracy across crops, regions or seasons. The voice benchmark also uses synthetic recordings.
- **What worked in the reviewed snapshot?** The app uses saved model weights. A separate training script has a syntax error at line 189. The application test suite does not cover that script.

## Reading and running the project

The commands below assume the local dependencies and private configuration already exist. Run them from the KisanVaani directory. Use separate terminals for long-running processes. Avoid starting duplicate workers on a machine where they are already active.

```bat
npm.cmd --prefix web run build
.venv\Scripts\python.exe backend\local.py
```

Open [the local portal](http://127.0.0.1:8000/portal/). For local Telegram polling, start the worker and poller in separate terminals.

```bat
.venv\Scripts\python.exe backend\telegram_local.py
.venv\Scripts\python.exe backend\telegram_poll.py
```

The following commands run the backend tests, type-check the web application and preview a scheme notification without sending it.

```bat
.venv\Scripts\python.exe -m pytest backend -q
web\node_modules\.bin\tsc.cmd -p web\tsconfig.json
send_scheme.cmd kisan
```

The local .env, local.db, media directory, web/dist, .venv and node_modules contain configuration, runtime data or generated dependencies. They are outside this 162-file snapshot. Keep credentials and farmer records private.