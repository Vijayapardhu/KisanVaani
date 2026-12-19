# VAA Panel

Status: implemented · Implementation plan: [vaa-panel-plan.md](vaa-panel-plan.md)

The Village Agriculture Assistant (VAA) panel is the first-level officer console for KisanVaani crop-loss claims. Each VAA is assigned one or more villages and only sees claims from those villages. Claims are ordered by the 72-hour evidence deadline, and every verification action is recorded against the officer, time and reason in an append-only log.

## 1. Roles and accounts

| Role | Purpose | Env password | Seeded username |
|---|---|---|---|
| `farmer` | Files claims, uploads photos | `FARMER_PASSWORD` | `farmer` |
| `officer` | Legacy district review console | `OFFICER_PASSWORD` | `officer` |
| `admin` | Manages VAA assignments and land data | `ADMIN_PASSWORD` | `admin` |
| `vaa` | Village-scoped first-level review | `VAA_PASSWORD` | `vaa` |
| `mao` | Mandal Agriculture Officer, receives forwarded and flagged claims | `MAO_PASSWORD` | `mao` |

`scripts/setup.py` generates `VAA_PASSWORD` and `MAO_PASSWORD` alongside the existing secrets. `backend/app/seed.py` creates one account per role on first run. Passwords stay in `.env` for the lifetime of the seeded database.

The session token (`POST /login`) carries the role and, for VAA accounts, the `scope` list of assigned village names. The server always re-reads assignments from `vaa_villages`, so claims are scoped even if the database changes while a token is valid. Tokens expire after 30 minutes.

## 2. Claim lifecycle and queue states

### Claim status (existing plus one addition)

`submitted → under_review → verified → approved | rejected → settled`

plus `returned` (claim sent back to the farmer for more information). Existing officer transitions are unchanged. New VAA-related transitions:

- `submitted → under_review` (VAA forwards a confirmed claim)
- `submitted → returned` (VAA returns the claim or requests a re-photo)
- `under_review → returned` (VAA returns the claim from review)
- `returned → submitted` (farmer re-submits with new information)
- Evidence upload remains allowed while a claim is `returned`; a successful new batch moves it back to `under_review` and resets the VAA review bucket to `new`.

### VAA queue buckets

The queue bucket (`vaa_state`) is derived from both the claim `status` and the `vaa_reviews.state` row, so VAA routing never overloads the claim status:

| Bucket | Meaning |
|---|---|
| `new` | Newly submitted (or resubmitted after a return); not yet confirmed |
| `pending` | Confirmed by a VAA (`in_review`) or flagged for MAO attention (`flagged`); still editable by the VAA |
| `returned` | Returned to the farmer; wait for a re-submission |
| `forwarded` | Forwarded to the MAO, or moved forward by another reviewer |
| closed (not listed) | Withdrawn or settled claims |

Allowed actions per bucket (`GET /vaa/claims/{id}` → `actions`):

| Bucket | Actions |
|---|---|
| `new` | `confirm`, `return`, `request`, `flag`, `boundary` |
| `pending` | `confirm`, `forward`, `return`, `request`, `flag`, `boundary` |
| `returned` | `flag`, `boundary` |
| `forwarded` | none |

The UI filters `actions` into the five form actions (`confirm`, `forward`, `return`, `request`, `flag`) and renders the boundary tool separately when `boundary` is present.

### Deadlines

The deadline is 72 hours after the loss date (interpreted as midnight Asia/Kolkata). Queue rows include `deadline` and `overdue`; `overdue` is true when the bucket is `new` or `pending` and the deadline has passed. The queue is sorted by `loss_date` ascending, which is the same as deadline order.

## 3. Data model

All new tables are created by `Base.metadata.create_all`; existing SQLite databases are migrated on startup (`migrate()` adds `claims.village_key` and backfills it as `" ".join(village.split()).casefold()`).

| Table | Purpose | Notes |
|---|---|---|
| `vaa_villages` | VAA ↔ village assignments | Unique `(user_id, village_key)`; `active` flag; optional `district`, `state` |
| `parcels` | Local parcel polygons | Unique `(village_key, survey_key)`; stores GeoJSON, area in acres, last editor and time |
| `village_areas` | Optional village boundary polygons | One row per `village_key` |
| `vaa_reviews` | VAA routing state per claim | `state` ∈ `new`, `in_review`, `returned`, `forwarded`, `flagged`; last VAA, reason, missing items, note |
| `vaa_actions` | Append-only action log | Unique `client_id` for idempotency; action, reason, note, JSON payload, timestamp |
| `boundary_captures` | Walk-the-boundary history | One row per capture; survey number, GeoJSON, area, officer, time |
| `vaa_notifications` | In-app notifications for VAA and MAO users | `kind`, optional `claim_id`, `read_at` |

`vaa_actions` has no update or delete routes. Corrections are recorded as new actions. Every action also writes a row to the existing `Audit` table (`action` prefixed `vaa_`, `target` = claim ID or land key, IP address).

`Status` gains `returned = "returned"`; `Role` gains `vaa` and `mao`.

## 4. API reference

All `/vaa/*` routes require a `vaa` token. Out-of-scope or missing claims return `404 unknownClaim` so other villages cannot be enumerated. Validation errors return `422` with `{"detail":"Invalid request"}` (global handler). State conflicts return `409 invalidTransition`. Action routes are rate-limited to 60 requests/minute.

### Shared body field

Every `POST /vaa/claims/{id}/*` action body accepts `client_id`:

- `client_id`: 8–64 characters matching `^[A-Za-z0-9_-]+$`.
- Replaying the same `client_id` for the same claim and officer returns the current detail (or the original boundary result) without recording a second action.
- Reusing a `client_id` for a different claim or officer returns `409 conflict`.

### Queue and detail

| Method | Route | Description |
|---|---|---|
| `GET` | `/vaa/me` | `{id, username, villages: [{village, village_key, district, state}], counters: {new, pending, returned, forwarded}}` |
| `GET` | `/vaa/claims` | Scoped queue. Query: `state` (`all` default, or `new`/`pending`/`returned`/`forwarded`), `village`, `crop` (exact, case-insensitive), `date` (`YYYY-MM-DD` on `loss_date`), `q` (search in claim ID, survey number, farmer name, village), `limit` 1–200 (default 100), `offset` |
| `GET` | `/vaa/claims/{claim_id}` | Full claim detail (below) |
| `GET` | `/vaa/claims/{claim_id}/photos/{photo_id}` | Original JPEG, scope-checked; `Cache-Control: private, no-store` |

`GET /vaa/claims` response (`QueuePage`):

```json
{
  "items": [
    {
      "id": "KV-2026-000001",
      "status": "submitted",
      "vaa_state": "new",
      "crop": "paddy",
      "damage_type": "flood",
      "village": "Rampur",
      "loss_date": "2026-12-15",
      "deadline": "2026-12-18T18:30:00Z",
      "overdue": true,
      "farmer_name": "Demo Farmer",
      "survey_no": "42/1A",
      "photo_count": 3,
      "flags": ["weatherMismatch", "parcelMismatch"]
    }
  ],
  "counters": {"new": 1, "pending": 0, "returned": 0, "forwarded": 0},
  "total": 1
}
```

`counters` are computed over all assigned villages before applying queue filters (they are not affected by `state`, `village`, `crop`, `date` or `q`). `total` is the count after filters and before `limit`/`offset`.

`GET /vaa/claims/{claim_id}` returns the row fields above plus:

| Field | Description |
|---|---|
| `area_acres` | Declared area |
| `transcript` | Masked farmer transcript, or `null` |
| `farmer` | `{name, phone, village, survey_no, crop}` (decrypted profile fields) |
| `photos` | `[{id, taken_at, latitude, longitude, accuracy_m, source, label, confidence}]` (`source` is `exif`, `live` or `telegram_location`) |
| `parcel_check` | `{result, survey_no, parcel_id, area_acres, distance_m, geometry}`; `result` ∈ `inside`, `ambiguous`, `outside`, `no_map` |
| `flags` | `[{code, detail}]` (see [Automated flags](#5-automated-flags)) |
| `history` | Merged chronological timeline of status transitions and VAA actions: `[{at, actor, action, reason}]` |
| `actions` | Allowed VAA actions for the current bucket |
| `boundary` | Latest walk-the-boundary capture (see below) or `null` |
| `weather` | Saved weather summary or `null` |
| `village_boundary` | Village boundary GeoJSON or `null` |

### Verification actions

| Method | Route | Body | Effect |
|---|---|---|---|
| `POST` | `/vaa/claims/{id}/confirm` | `{client_id, survey_no?, note?}` | Marks the review `in_review` (bucket `pending`). An optional corrected `survey_no` is written to the claim; the before/after values are kept in the action payload. Claim status is unchanged. |
| `POST` | `/vaa/claims/{id}/forward` | `{client_id, note?}` | Requires bucket `pending` (confirm first; otherwise `409 confirmFirst`). Sets review to `forwarded`, moves a `submitted` claim to `under_review`, notifies MAO users. |
| `POST` | `/vaa/claims/{id}/return` | `{client_id, reason, missing[]}` | Allowed from `new` or `pending`. `reason` is required (1–500 chars); `missing` needs 1–10 non-empty items (each ≤ 80 chars; duplicates removed). Sets review to `returned`, moves the claim to `returned` and sends the farmer a status notice. |
| `POST` | `/vaa/claims/{id}/request` | `{client_id, kind, reason}` | `kind` is `rephoto` or `site_visit`; `reason` is required. **`rephoto`**: sets review to `returned`, deletes existing evidence rows/originals/verification/chat photos for the claim, moves the claim to `returned` so the farmer can re-upload. **`site_visit`**: moves a `new` review to `in_review`, records the reason, notifies MAO users; claim status is unchanged. |
| `POST` | `/vaa/claims/{id}/flag` | `{client_id, reason}` | Allowed from `new`, `pending` and `returned`. Sets review to `flagged` (bucket stays `pending`), records the reason and notifies MAO users. Claim status is unchanged. |
| `POST` | `/vaa/claims/{id}/boundary` | `{client_id, survey_no, points[]}` | `points` is 3–200 `{lat, lon}` corner points, in walk order. Builds a closed polygon, validates it, computes area, upserts the parcel for `(claim village, survey_no)` and stores a capture. Returns the `BoundaryOut` object below. Allowed in `new`, `pending` and `returned`. |

All actions except `boundary` return the updated claim `Detail`. `boundary` returns:

```json
{
  "geojson": {"type": "Polygon", "coordinates": [[[lon, lat], "...", [lon, lat]]]},
  "area_acres": 2.41,
  "captured_at": "2026-12-19T09:15:00Z",
  "survey_no": "42/1A",
  "declared_acres": 2.5,
  "difference_acres": -0.09,
  "tolerance_acres": 0.25,
  "within_tolerance": true
}
```

The tolerance is `max(0.1, 10% of declared area)` acres; the difference is `recorded − declared`.

Other error codes: `409 invalidTransition` when an action is not allowed for the current bucket, `422 invalidPolygon` for degenerate or self-invalid geometry, `404 unknownPhoto`.

### Notifications

| Method | Route | Who | Description |
|---|---|---|---|
| `GET` | `/vaa/notifications` | `vaa`, `mao` | Latest 50 notifications for the caller (newest first). Before returning, generates missing `vaa` alerts: `new` for each unacknowledged new claim in assigned villages, and `deadline` when a `new`/`pending` claim's deadline is within the next 12 hours. |
| `POST` | `/vaa/notifications/read` | `vaa`, `mao` | Marks all unread notifications of the caller as read. Returns `{read: n}`. |

Notification `kind` values sent today: `new`, `deadline`, `forwarded`, `flagged`, `site_visit`. The UI also carries a `rephoto` label, but a re-photo request currently returns the claim to the farmer (claim status `returned` plus the existing farmer status notice/SMS flow) rather than creating a MAO notification.

### Admin routes (role `admin`)

| Method | Route | Body | Description |
|---|---|---|---|
| `GET` | `/admin/vaa` | — | Lists `vaa` accounts with assigned villages: `[{id, username, villages[]}]` |
| `POST` | `/admin/vaa/{user_id}/villages` | `{village, district?, state?}` | Adds or reactivates an assignment. `404 unknownAccount`, `409 notVaa` for other roles. |
| `DELETE` | `/admin/vaa/{user_id}/villages/{key}` | — | Removes an assignment by normalized `village_key`. |
| `POST` | `/admin/villages/{key}/boundary` | `{geojson, village?}` | Uploads or replaces a village boundary polygon. Returns `{village, village_key, geojson, area_acres}`. |
| `POST` | `/admin/parcels` | `{village, survey_no, geojson}` | Uploads or replaces a parcel polygon keyed by `(village_key, survey_key)`. Returns `{id, village, village_key, survey_no, survey_key, geojson, area_acres}`. |

The `{key}` path parameters are village keys: `" ".join(village.split()).casefold()`. GeoJSON must be a Polygon or MultiPolygon; invalid geometry returns `422 invalidPolygon`. All admin mutations are audited (`vaa_village_assign`, `vaa_village_remove`, `village_boundary_upload`, `parcel_upload`).

## 5. Automated flags

Flags are advisory only; no flag changes a claim status. They are derived from the saved verification result plus the parcel check:

| Flag code | Verification reasons / condition |
|---|---|
| `duplicatePhoto` | `reusedPhoto`, `similarBatch` (pHash checks) |
| `imageModel` | `damageMismatch`, `uncertain` (CNN label/confidence) |
| `weatherMismatch` | `dryFlood`, `wetDrought`, `incompleteWeather` |
| `locationMismatch` | `gpsMismatch`, `weakLocation` |
| `parcelMismatch` | Parcel check result is `outside` or `ambiguous` |
| `noEvidence` | Verification result is missing (no photo batch processed yet), with detail `awaiting photos` |
| `other` | Any other verification reason |

`parcel_check.result` is computed from the claim's photo GPS points (with their accuracy radius) against the parcel polygon for `(village, survey_no)`:

- `no_map` — no parcel polygon exists for this village and survey number, or the stored geometry is unreadable. The detail view tells the VAA to confirm land details in the field.
- `inside` — photo points fall within the parcel.
- `ambiguous` — a point lies near the parcel boundary within the GPS accuracy margin.
- `outside` — photo points fall outside the parcel.

The polygon logic lives in `backend/app/parcels.py` (pure Python, no extra dependencies): geometry parsing, point-in-polygon and boundary distance (`check_points`), and spherical polygon area in acres.

## 6. Frontend

The panel is a mobile-first React view under `web/src/`, rendered when `session.role` is `vaa`. MAO accounts get a small notification feed (`Mao.tsx`) until a full MAO console exists. The legacy officer console (`Officer.tsx`) is untouched.

| File | Responsibility |
|---|---|
| `Vaa.tsx` | Shell: loads `/vaa/me` and `/vaa/claims`, manages filters/search/polling, offline flush, notification bell and browser `Notification` opt-in. |
| `VaaQueue.tsx` | Counter chips, filters (village, crop, state, date), search box, deadline-sorted list with overdue styling. |
| `VaaDetail.tsx` | Claim screen: farmer card with `tel:` and `sms:` action links, parcel check card, flags card, SVG map, photo gallery with protected loading, weather, transcript, action forms, boundary tool, history timeline. |
| `VaaActions.tsx` | Forms for confirm, forward, return (mandatory reason + missing items), request (re-photo / site visit) and flag, with optimistic queuing when offline. |
| `VaaBoundary.tsx` | Walk-the-boundary tool: live GPS watch, corner point list persisted in `localStorage`, save to `/boundary`, comparison with declared area. |
| `VaaMap.tsx` | Dependency-free SVG map projecting lat/lon to local metres; draws village boundary, parcel polygon, recorded boundary, photo points and accuracy circles. No network tiles, works offline. |
| `vaaOffline.ts` | `localStorage` queue (`kv-vaa-queue`) with client-generated UUIDs, change event subscription and online flush. |
| `vaaTypes.ts` | Shared TypeScript types for queue rows, detail, photos and actions. |
| `vaa.css` | Mobile-first layout, scoped under `.portal.vaaPortal`. |
| `Mao.tsx` | MAO notification list with unread badge and mark-read. |
| `main.tsx` | Adds `vaa` and `mao` roles and routes them to `<Vaa />` and `<Mao />`. |
| `en.json`, `hi.json`, `te.json` | New VAA strings in English, Hindi and Telugu. |

### Offline behavior

- Actions submitted while offline are appended to `kv-vaa-queue` as `{client_id, claim_id, kind, body, created_at}`. The detail view shows them as "waiting to sync"; when the browser fires `online` (or the user retries), the queue is flushed in order with the same `client_id`, so retries after dropped responses are idempotent on the server.
- During flush, network failures and 5xx responses stop the run and leave the action queued for a later retry. 4xx responses (conflict or validation, e.g. the claim changed while offline) remove the action from the queue and are counted/reported as rejected, since retrying the identical request cannot succeed; the user is prompted to refresh the claim.
- Boundary corner points are persisted per claim under `kv-vaa-boundary-<claim id>` so a walk can survive a reload.
- The app shell itself is not cached by a service worker: the panel must have been loaded once while online, but queued actions and live location work without a network connection afterwards.

## 7. Using the panel

### Local demo

1. Run `python scripts/setup.py`, install backend and web dependencies, then start the backend and Vite as described in the main README.
2. Sign in as `admin` (password from `ADMIN_PASSWORD`).
3. Assign a village to the `vaa` account. The demo `vaa` user is created with no villages and shows "No villages assigned yet. Contact the admin." until assigned. Example with the API:

   ```powershell
   $admin = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/login -ContentType application/json -Body '{"username":"admin","password":"<ADMIN_PASSWORD>"}'
   $h = @{ Authorization = "Bearer $($admin.access_token)" }
   $vaaUser = (Invoke-RestMethod -Uri http://127.0.0.1:8000/admin/vaa -Headers $h) | Where-Object username -eq "vaa"
   Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/admin/vaa/$($vaaUser.id)/villages" -Headers $h -ContentType application/json -Body '{"village":"Rampur","district":"Demo","state":"Demo"}'
   ```

4. Optionally upload a village boundary (`POST /admin/villages/{village_key}/boundary`) and parcel polygons (`POST /admin/parcels`) for more informative maps and parcel checks.
5. Sign in as `vaa` with `VAA_PASSWORD`. Claims from assigned villages appear, ordered by deadline. Confirm a claim, then forward it to the MAO, or return it with a reason and missing items. Use Walk boundary to record a parcel polygon from the field; the parcel result and area comparison update on the next detail load.
6. Sign in as `mao` with `MAO_PASSWORD` to see forwarded, flagged and site-visit notifications.

### Tests

- `backend/test_vaa.py` covers role and village scoping, queue ordering/filters/search/counters, overdue detection, detail shape, parcel checks (`inside`/`ambiguous`/`outside`/`no_map`), action validation, idempotent `client_id`, audit rows, boundary capture and area tolerance, notifications and admin assignment routes.
- Run `.venv\Scripts\python -m pytest backend/test_vaa.py -q` for the VAA suite or `.venv\Scripts\python -m pytest backend -q --ignore=backend/test_voice.py --ignore=backend/test_telegram.py` for the non-network suite used in this environment.
- `npm.cmd --prefix web run build` compiles and bundles the panel; `web/node_modules/.bin/tsc.cmd --noEmit -p web/tsconfig.json` type-checks it.

## 8. Limitations and notes

- **Parcel provenance.** Parcels and village boundaries are local demo data stored in SQLite, not a land-registry feed. Admin uploads and officer walk captures are the only sources. The UI labels `no_map` explicitly and never invents a polygon.
- **MAO console.** The MAO role, notifications and assignment are implemented, but there is no MAO claim-review API or full console yet. `Mao.tsx` shows the notification feed; forwarded claims remain in the database for a future MAO panel.
- **Existing officer role.** `officer` routes, UI and tests are unchanged. VAA and MAO are additive.
- **Village matching.** Villages are matched by normalized key (`" ".join(value.split()).casefold()`). Spelling variants such as `"Rampur "` match, but genuinely different spellings are treated as different villages.
- **Offline scope.** The app shell must be loaded once; only actions, boundary points and the queue are available offline. Notifications are refreshed when online.
