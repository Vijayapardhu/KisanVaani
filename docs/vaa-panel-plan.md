# VAA Panel — implementation plan

Status: implemented · See the reference documentation in [vaa-panel.md](vaa-panel.md).

The VAA panel is a village-scoped review console. A VAA sees only claims from assigned villages, ordered by the 72-hour evidence deadline, reviews evidence and land details, and either forwards to the MAO or returns the claim to the farmer. Every action is attributed and append-only.

## 1. Current state vs. required

| Area | Today | Required by spec |
|---|---|---|
| Roles | `farmer`, `officer`, `admin` (`backend/app/db.py`) | Add `vaa` (village scope) and `mao` (forward destination) |
| Queue | `GET /officer/claims` returns every claim to any officer (`backend/app/tracking.py`) | Village-scoped queue, deadline order, overdue flag, filters, search, counters |
| Claim detail | Status, transcript, verification result, timeline | Farmer details, geo-tagged photos, map, parcel check, flags, action history |
| Actions | Generic status change | Confirm evidence/survey, forward, return with mandatory reason, re-photo, site visit, misuse flag |
| Land tools | None | Parcel polygon lookup, point-in-polygon result, walk-the-boundary capture, area comparison |
| Parcel data | None | Local `parcels` table (no external land registry) |
| Audit | `audit_log` for login/status/export | Every VAA action with officer, time and reason, append-only |
| Notifications | Farmer status notices only | New claim, approaching deadline, returned item |
| UI | Desktop-first officer queue (`web/src/Officer.tsx`, `Tracking.tsx`) | Mobile-first VAA console, English + Telugu, offline queue |
| Session | JWT `sub` + `exp` only (`backend/app/auth.py`) | Role and village scope carried for the UI, enforced server-side |

## 2. Decisions

- **D1 — Roles.** Add `vaa` and `mao` to `Role`. Keep `officer` unchanged as the legacy district reviewer so existing tests and the current review flow keep working. Seed demo accounts for all five roles.
- **D2 — Workflow state.** Add `Status.returned` to the claim lifecycle. The VAA queue counters (`new`, `pending`, `returned`, `forwarded`) come from a separate `vaa_reviews` row, so VAA routing does not overload the claim status. Forwarding also moves the claim to `under_review`; returning moves it to `returned`.
- **D3 — Scope.** Village assignment lives in `vaa_villages` and is enforced in a FastAPI dependency on every VAA query. The JWT carries `scope` for display and defense in depth, but the server always re-reads assignments from the database.
- **D4 — Parcel data.** There is no land-registry integration. Parcels are stored locally in `parcels` keyed by `(village_key, survey_no)`. A VAA walk-the-boundary capture creates or updates the polygon. Admins can also upload GeoJSON. This keeps the demo self-contained and honest about provenance.
- **D5 — Map.** No map library is installed and none is needed. `VaaMap.tsx` projects lat/lon to local metres and draws village boundary, parcel polygon, photo points and accuracy circles as SVG. No network tiles, works offline.
- **D6 — Offline.** Queue actions and boundary points in `localStorage` with a client-generated UUID. The server stores `client_id` uniquely, so a retry after a dropped response is idempotent. The app shell must be loaded once; full service-worker caching is out of scope for this pass.
- **D7 — Languages.** English and Telugu are required; Hindi keys are added too so the shared i18n bundle stays complete.

## 3. Data model

New tables in `backend/app/db.py`:

| Table | Columns | Notes |
|---|---|---|
| `vaa_villages` | `id`, `user_id` FK users, `village`, `village_key`, `district`, `state`, `active`, `created_at` | Unique `(user_id, village_key)` |
| `parcels` | `id`, `village_key`, `village`, `survey_no`, `geojson`, `area_acres`, `updated_by` FK users, `updated_at` | Unique `(village_key, survey_no)` |
| `village_areas` | `id`, `village_key`, `village`, `geojson`, `updated_at` | Optional admin-uploaded boundary |
| `vaa_reviews` | `claim_id` PK FK claims, `state`, `vaa_id` FK users, `reason`, `missing_json`, `note`, `updated_at` | `state` ∈ `new`, `in_review`, `returned`, `forwarded`, `flagged` |
| `vaa_actions` | `id`, `claim_id` FK, `vaa_id` FK, `client_id` unique, `action`, `reason`, `note`, `payload_json`, `created_at` | Append-only; no update/delete endpoints |
| `boundary_captures` | `id`, `claim_id` FK, `survey_no`, `geojson`, `area_acres`, `captured_by` FK, `captured_at` | History of walk-the-boundary captures |
| `vaa_notifications` | `id`, `user_id` FK, `claim_id` FK, `kind`, `body`, `created_at`, `read_at` | In-app notifications for VAA and farmer |

Column additions to `claims`:

- `village_key` (indexed) — normalized `" ".join(village.split()).casefold()`.
- Backfill in `migrate()` for existing rows.

`Status` addition: `returned = "returned"`.

Transition map changes in `backend/app/tracking.py`:

- `submitted` → `under_review`, `returned`
- `under_review` → `verified`, `returned`
- `returned` → `submitted` (farmer re-submits with new information)
- Evidence upload is allowed while `returned`; a successful new batch moves the claim to `under_review` and resets the VAA review to `new`.

## 4. API surface

All routes are under `/vaa` and require `Role.vaa`. Out-of-scope claims return `404` so village names cannot be enumerated.

| Method | Route | Purpose |
|---|---|---|
| GET | `/vaa/me` | Officer identity, assigned villages, counters, unread notifications |
| GET | `/vaa/claims` | Scoped queue. Query: `state`, `village`, `crop`, `date`, `q`, `limit`, `offset` |
| GET | `/vaa/claims/{id}` | Full detail: farmer, photos, parcel check, flags, history, allowed actions |
| GET | `/vaa/claims/{id}/photos/{photo_id}` | Protected original JPEG, scope-checked |
| POST | `/vaa/claims/{id}/confirm` | Confirm field evidence and survey number; body `{survey_no?, note?, client_id}` |
| POST | `/vaa/claims/{id}/forward` | Forward to MAO; body `{note?, client_id}` |
| POST | `/vaa/claims/{id}/return` | Return to farmer; body `{reason, missing[], client_id}` — reason mandatory |
| POST | `/vaa/claims/{id}/request` | Re-photo or site visit; body `{kind, reason, client_id}` |
| POST | `/vaa/claims/{id}/flag` | Flag suspected misuse; body `{reason, client_id}` |
| POST | `/vaa/claims/{id}/boundary` | Walk-the-boundary capture; body `{survey_no, points[], client_id}` |
| GET | `/vaa/notifications` | Notification list |
| POST | `/vaa/notifications/read` | Mark notifications read |
| GET | `/admin/vaa` | List VAA accounts and their villages |
| POST | `/admin/vaa/{user_id}/villages` | Assign a village |
| DELETE | `/admin/vaa/{user_id}/villages/{village_key}` | Remove a village |
| POST | `/admin/villages/{village_key}/boundary` | Upload village boundary GeoJSON |
| POST | `/admin/parcels` | Upload or replace a parcel polygon |

Response shapes:

- Queue row: `id, status, vaa_state, crop, damage_type, village, loss_date, deadline, overdue, farmer_name, survey_no, photo_count, flags[]`.
- Detail adds: `farmer {name, phone, village, survey_no, crop}`, `photos [{id, taken_at, latitude, longitude, accuracy_m, source, label, confidence}]`, `parcel_check {result, parcel_id, survey_no, area_acres, distance_m}`, `flags [{code, detail}]`, `history [{at, actor, action, reason}]`, `boundary`, `actions[]`.
- Parcel result: `inside`, `ambiguous`, `outside`, `no_map`.

Flags map to the existing verification output (`backend/app/evidence.py`):

- `duplicatePhoto` ← `reusedPhoto`, `similarBatch`
- `imageModel` ← `damageMismatch`, `uncertain`, per-photo label/confidence
- `weatherMismatch` ← `dryFlood`, `wetDrought`, `incompleteWeather`
- `locationMismatch` ← `gpsMismatch`, `weakLocation`
- `parcelMismatch` ← parcel check `outside` / `ambiguous`

Flags are advisory only. No flag changes a status automatically.

## 5. UI

New files:

- `web/src/Vaa.tsx` — queue + detail shell, mobile-first.
- `web/src/VaaQueue.tsx` — counters, filters, search, deadline-sorted list.
- `web/src/VaaDetail.tsx` — farmer card, photo strip, flags, parcel check, history, actions.
- `web/src/VaaMap.tsx` — dependency-free SVG map.
- `web/src/VaaActions.tsx` — confirm/forward/return/request/flag forms with mandatory reasons.
- `web/src/VaaBoundary.tsx` — GPS walk capture and area comparison.
- `web/src/vaaOffline.ts` — localStorage queue, UUID idempotency, flush on `online`.
- `web/src/vaa.css` — mobile-first layout.

Changes:

- `web/src/main.tsx` — add `vaa` to `Session["role"]`; render `<Vaa />` for VAA; show MAO placeholder if needed.
- `web/src/en.json`, `hi.json`, `te.json` — VAA keys (queue, actions, flags, parcel results, offline states).
- `web/src/Tracking.tsx` — reuse `request`/`reason` helpers or extract them to a shared module.

Field-use details:

- Sticky bottom action bar on phones.
- `tel:` and `sms:`/WhatsApp links from the farmer card.
- Deadline countdown; overdue rows get a red left border and label.
- Notification bell with unread count; browser Notification API opt-in.
- Offline banner; queued actions show "waiting to sync" and disable duplicates.

## 6. Security and audit

- `vaa_scope` dependency returns assigned `village_key`s; every query starts with `Claim.village_key.in_(scope)`.
- `authorized_vaa(db, claim_id, user)` returns `404` for missing or out-of-scope claims.
- Every action writes both `Audit` (`action="vaa_confirm"`, `target=claim.id`, IP) and `VaaAction` (reason, note, payload) in one transaction.
- `vaa_actions` is append-only: no update or delete route; corrections are new actions.
- Return requires a non-empty reason and at least one missing item; request and flag require a reason.
- Photo endpoint re-checks scope; originals keep `Cache-Control: private, no-store`.
- `client_id` unique constraint makes offline retries idempotent.
- Login rate limit already exists; add a modest per-user action limit on POST routes.

## 7. Build phases

### Phase 1 — Foundation (schema, roles, scope)
- Add roles `vaa`, `mao`; `Status.returned`; `village_key`; new tables and `migrate()` additions.
- Seed demo accounts; update `conftest.py`, `.env.example`, `scripts/setup.py`, README account table.
- `vaa_scope` dependency, `GET /vaa/me`, admin village-assignment routes.
- Tests: role access, scope enforcement, assignment CRUD, migration backfill.
- **Done when:** a VAA token can call `/vaa/me` and sees only assigned villages; other roles get 403; existing tests pass.

### Phase 2 — Queue and claim detail
- Scoped queue with deadline ordering, overdue flag, filters, search, counters.
- Detail with farmer profile (decrypted), photos, flags, parcel placeholder, merged timeline.
- Protected VAA photo endpoint.
- Tests: ordering, overdue, filters, search, cross-village 404, flag mapping.
- **Done when:** the API returns the full detail payload for an in-scope claim and 404 for out-of-scope.

### Phase 3 — Actions, audit, farmer-visible return
- Confirm, forward, return, request, flag endpoints with validation.
- `Status.returned` transitions; farmer re-upload path; status notices.
- Append-only action log and audit rows; notification creation.
- Tests: mandatory reasons, idempotent `client_id`, transition guards, audit rows, farmer sees return.
- **Done when:** every action is recorded with officer/time/reason and the farmer sees a returned claim with the missing-items list.

### Phase 4 — Land and crop tools
- Point-in-polygon, boundary distance and polygon area in `backend/app/parcels.py` (pure Python, no new dependency).
- Parcel check in detail; walk-the-boundary capture; upsert parcel; declared vs recorded acreage comparison.
- Re-photo and site-visit request flow; new evidence batch after a request.
- Tests: inside/ambiguous/outside/no_map, area tolerance, capture history, re-photo reset.
- **Done when:** a captured polygon changes the parcel result on the next detail load and the area comparison is shown.

### Phase 5 — VAA UI
- Mobile-first queue, detail, map, actions, boundary capture, offline queue, notifications.
- English + Telugu strings; Hindi keys for completeness.
- **Done when:** `npm run build` passes and the panel works at phone width with an offline action queued and replayed.

### Phase 6 — Docs and demo
- README section for VAA accounts, assignment, parcel data and limitations.
- Demo seed: VAA assigned to one village, one parcel, one claim with flags.
- Full backend test run and web build.
- **Done when:** `pytest backend -q` and `npm --prefix web run build` pass; README explains the flow.

## 8. Test plan

New `backend/test_vaa.py`:

- Scope: VAA A cannot read/act on village B; 404 not 403.
- Queue: deadline ascending, overdue at 72h, counters, filters, search by ID/name/survey.
- Detail: farmer profile, photos, flags, parcel result, history order.
- Actions: confirm/forward/return/request/flag; missing reason → 422; invalid transition → 409.
- Audit: `Audit` and `VaaAction` rows carry actor, reason and time.
- Offline: same `client_id` twice creates one action.
- Parcels: inside/ambiguous/outside/no_map; area comparison tolerance.
- Auth: VAA token scope claim, expiry, role gate.

Update `backend/test_roles.py` and `backend/conftest.py` for the new roles and passwords.

## 9. Risks and open questions

- **Parcel provenance.** Local polygons are demo data, not a land register. The UI must label them as officer-captured or admin-uploaded.
- **Village boundary.** Optional; without it the map shows photo points and parcel only. Admin upload is the source.
- **MAO panel.** Out of scope here. Forwarding records the destination and leaves a queue for the future MAO console.
- **Offline scope.** Actions queue, but the app shell is not cached by a service worker in this pass.
- **Existing officer role.** Kept as-is to avoid breaking the current review flow and tests; the VAA panel is additive.
- **Non-ASCII village matching.** `casefold()` handles most cases; exact official spellings still matter. A future village-ID table would remove ambiguity.
