# KisanVaani Trust Layer delivery

Branch `hackathon-final`. This report distinguishes the original workspace run from the clean checkout. No production deployment, migration or notifications to real accounts were performed.

## Clean checkout verification

At commit `f249c76`, a new clone without a local .env passed **128 tests, zero failures and zero skips** in 252.14 seconds with one Starlette test client deprecation warning. The command was `python -m pytest backend -q --tb=short` using the existing Python 3.11 environment with torch 2.7.1+cpu and torchvision 0.22.1+cpu. No external SQLite test helper was used. This verified a clean source checkout. Python packages were already installed. The web checkout passed npm ci, TypeScript no-emit and npm run build with a bundle size warning.

Two independent launches of `./scripts/demo.ps1` passed the six-role Chrome walkthrough, from farmer claim through VAA forwarding, MAO verification, district alert, insurer approval and admin history verification. The rehearsal caught an admin detail bug involving SQLAlchemy rows for flags and photos. The fix uses scalar model results and the seeded flow test now checks the admin response. Six screenshots and an offline viewer were saved locally without the terminal or password. All six images loaded with networking disabled.

The six previously uncommitted files were reconciled in commits `517e6ff` and `c593b1d`. The packet benchmark now uses isolated storage. The coverage threshold is a target and this run did not measure coverage.

## Checks by phase

Counts below are individual runs and overlap. The final run is the full workspace suite.

| Phase | Implementation and evidence | Checks |
|---|---|---|
| A | Branch and existing environment with actual torch and model. npm install and Vite build succeeded. | 108 passed, 0 failed |
| B | Shared IST deadline, legacy access isolation, Meta callback secret, flag generation and model report. Empty MAO scope already denied access. Telegram already required a secret and login was limited to 15/minute. | 4 red regressions, then 14 passed, 0 failed with Meta tests |
| C | DEMO village register, automatic assignment, audited correction, mean GPS and accuracy check, polygon validation. Mixed inside/outside samples remain ambiguous. | 3 focused tests passed, 0 failed |
| D | Extended existing VAA panel and API. Both forwarding paths require evidence and confirmations. Added review, information requests, personal activity, scoped notifications and mobile filters. | 28 focused tests passed, 0 failed |
| E1 and E4 | Five-minute escalation scan, farmer clock, MAO workload, event hash chain, verified and legacy states. | 2 focused tests passed, 0 failed |
| E2 | District filtering, map, stage ageing, cluster calculations and locally scoped alert delivery. | Cluster and district cases passed in full suite |
| F | Guarded, repeatable DEMO seed, 60 reports, 20 farmers, 3 escalations and an eight-report flood cluster. Separate temporary database and random password. | Seed, scope, alert, end-to-end and browser checks passed |
| E5 | District-to-organisation assignment and MAO-verified insurer review. | Two-organisation access checks, masked evidence, rejection validation and completion passed |
| G | Ran extraction, injected errors, pipeline and model scripts. Generated JSON and PNG files. | 30 typed inputs, 40 simulated verification cases. Timing protocol only |
| H | Wrote sourced pitch notes, architecture, demo, Q&A, limits and run instructions. Updated the PDF model row and checked its rendering. | See [pitch evidence](PITCH_NUMBERS.md) |
| E3 | Opt-in Sentinel-2 advisory, isolated worker, finite timeout and scene metadata. | Four outcomes tested with substitutes for network and raster reads. Storage and flag removal tested |

**Original workspace run.** The original 128 passed count included three then-untracked scope tests and an uncommitted fix to the end-to-end fixture. Commit 09de10b contained 125 test cases and could fail during collection without configured environment variables. The full run used an external pytest helper that set temporary test SQLite connections to memory journaling and synchronous writes off. Production settings are unchanged. The original baseline ran without this helper. One Starlette test client deprecation warning. Real CPU model available. TypeScript no-emit and npm production build passed. Vite warned about bundle size and Lucide directives. npm install reported one moderate audit finding. Chrome opened all six role types including a 360-pixel VAA viewport, the farmer clock, protected insurer image and admin command view. Browser tests blocked external map tiles. The API demo test followed KV-2026-000001 through start, request, forward, verify, assess and chain verification.

## Access and data handling

- Login and Telegram checks retained. Inbound Meta processing refuses missing or invalid signatures. Browser restoration now uses the saved session shape. Server-side checks read the active account.
- VAAs cannot use generic status changes, legacy queues, summaries or reports. Generic claim and evidence reads use the same server scope as VAA review. Existing village assignments and explicit claim ownership restrict broad codes. Removed assignments stay inactive. Existing out-of-scope claim IDs produce audited 403 responses. Unrecognised IDs return 404.
- Only admins correct geography, configure insurers and access the chain endpoint. The existing admin parcel upload accepts a source and village code. Survey captures cannot overwrite official geometry. VAA field actions record users, reasons and timestamps. The existing MAO check protects independent decisions.
- Farmer phone masking remains in the VAA response because the repository explicitly tests that privacy boundary. The VAA panel still uses its existing paged queue, action history, offline IDs and separate notification view. It also receives the event timeline. Existing name, assignment and routing restrictions take precedence over matching a broad code.
- Information requests are in-app and can be sent to a verified Telegram binding after commit, except in DEMO mode. Delivery is best effort. Re-upload requests do not delete originals. Escalations use an inactive system actor and active, scoped recipients.
- District officers receive district-scoped statistics and may create alerts. Affected MAOs receive local village names and a claim in their scope. Admin can see all districts. Insurers require a current assignment, assessment status and MAO verification history. The assessor receives masked contact data and re-encoded pictures without original EXIF. Claim decisions are audited.
- OpenStreetMap tile requests can reveal an approximate area. Optional satellite lookup sends mean coordinates and a date window to Microsoft Planetary Computer. The setting defaults off. Evaluation sent only the supplied synthetic typed examples to the configured Sarvam extractor.

## Existing tests changed

- `test_meta.py` signs requests in the inbound parsing fixture. Unconfigured requests now fail closed.
- `test_mao_r2.py` supplies saved evidence and confirmations for forwarding. The low-risk fixture uses an official parcel result since advisory polygons cannot authorize bulk verification.
- `test_vaa.py` expects audited 403 for known out-of-scope claims, supplies confirmations and adds saved evidence for the boundary/forward test.
- `test_e2e_flow.py` defers app imports until fixtures set up the environment, creates tokens while SQLAlchemy objects remain attached, and uses distinct JPEGs, the current weather schema, matching geography and both confirmations. It verifies three labels and writes its packet under pytest’s temporary directory.
- `test_scope_logic.py` includes the three previously untracked village routing and active coverage tests.
- `test_trust.py` is new. Regression tests were added before the main fixes. Some UI and integration adjustments were tested after implementation. No claim of exhaustive test-first coverage for every change.

## Limits and operations

Use [the run guide](RUN.md) and [five-minute walkthrough](DEMO_SCRIPT.md). After dependencies are installed, run `./scripts/demo.ps1` from the project root. Open http://127.0.0.1:8086/portal/ using the terminal password. Ctrl+C stops the server.

See [limits](LIMITS.md). The approach preserves masking and existing VAA assignment safeguards, so it differs from the requested unmasked phone and unrestricted code matching. The supplied decks were not edited. No live satellite run, Telegram delivery test to a real user, timed human trial, speech validation, independent translation review or production insurer integration was performed. The chain covers ClaimEvent rows. Older transition-only actions are outside that chain. Per-endpoint tests cover representative denials and transitions, not every combination of role, scope and state.

## Changed files through the implementation commits

- `.env.example`
- `R1_R2_Team_Guide -.pdf`
- `README.md`
- `backend/app/admin.py`
- `backend/app/claims.py`
- `backend/app/command.py`
- `backend/app/config.py`
- `backend/app/db.py`
- `backend/app/evidence.py`
- `backend/app/geography.py`
- `backend/app/insurer.py`
- `backend/app/main.py`
- `backend/app/mao.py`
- `backend/app/meta.py`
- `backend/app/notify.py`
- `backend/app/reminders.py`
- `backend/app/satellite.py`
- `backend/app/scope.py`
- `backend/app/seed.py`
- `backend/app/sla.py`
- `backend/app/status_alerts.py`
- `backend/app/tracking.py`
- `backend/app/vaa.py`
- `backend/data/villages.csv`
- `backend/requirements.txt`
- `backend/seed_demo.py`
- `backend/test_e2e_flow.py`
- `backend/test_mao_r2.py`
- `backend/test_meta.py`
- `backend/test_trust.py`
- `backend/test_vaa.py`
- `docs/ARCHITECTURE.md`
- `docs/DEMO_SCRIPT.md`
- `docs/LIMITS.md`
- `docs/MODEL_CORRECTION.md`
- `docs/PITCH_NUMBERS.md`
- `docs/QA_PREP.md`
- `docs/RUN.md`
- `docs/TRANSLATION_REVIEW.md`
- `docs/figures/extraction.png`
- `docs/figures/fraud.png`
- `docs/figures/pipeline.png`
- `docs/results/extraction.json`
- `docs/results/fraud.json`
- `docs/results/pipeline.json`
- `eval/common.py`
- `eval/extraction_eval.py`
- `eval/extraction_samples.csv`
- `eval/fraud_injection.py`
- `eval/pipeline_stats.py`
- `eval/requirements.txt`
- `eval/timing.csv`
- `eval/timing.py`
- `eval/timing_protocol.md`
- `scripts/demo.ps1`
- `scripts/load_villages.py`
- `scripts/model_report.py`
- `scripts/serve_demo.py`
- `scripts/smoke.py`
- `web/package-lock.json`
- `web/package.json`
- `web/src/AdminClaimDetail.tsx`
- `web/src/Command.tsx`
- `web/src/FarmerHome.tsx`
- `web/src/Insurer.tsx`
- `web/src/Mao.tsx`
- `web/src/Satellite.tsx`
- `web/src/Tracking.tsx`
- `web/src/Vaa.tsx`
- `web/src/VaaActions.tsx`
- `web/src/VaaDetail.tsx`
- `web/src/VaaQueue.tsx`
- `web/src/en.json`
- `web/src/hi.json`
- `web/src/main.tsx`
- `web/src/te.json`
- `web/src/trust.css`
- `web/src/vaaTypes.ts`
- `web/trust-smoke.mjs`
