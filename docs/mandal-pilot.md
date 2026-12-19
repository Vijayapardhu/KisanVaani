# KisanVaani | One-mandal pilot proposal

**Decision requested**  
Nominate one Mandal Agriculture Officer (MAO), two Village Agriculture Assistants (VAAs) covering different villages, and an administrator for a four-week evaluation alongside the current process. Start with fictional records and obtain department approval before using farmer data.

## Opening pitch

When a farmer reports crop damage, a missing survey number or an unclear photo can mean another trip to the village office. KisanVaani gives the farmer and both officers a shared claim number. The village assistant checks the evidence, the mandal officer records a decision or asks for a specific correction, and the administrator sees where work is waiting. We want to measure whether this reduces repeat visits and delays while preserving a record of who changed what.

## Five-minute demonstration

1. Submit a fictional crop-loss report in Telugu. Keep the receipt and claim ID visible.
2. Open the assigned village queue. Confirm the survey number against the sample record and inspect the photos. Explain any location warning. Forward the claim.
3. Find the same ID in the MAO queue. Return it with “Confirm whether the survey number is 42/1 or 42/2.” Show that reason in the VAA history.
4. Correct the number from the sample record and forward again. Show the MAO the evidence and record the review note. Verification is a review milestone. Payment and eligibility remain departmental decisions.
5. Open the administrator view. Show the mandal, both assistants, villages, pending reviews and missing assignments. Use a separate test mandal to demonstrate isolation.

## How to judge the pilot

Compare the same villages and damage categories against a baseline from the current process. Report counts and sample sizes weekly. Track unresolved cases separately so long waits remain visible.

| Question | Measure |
| --- | --- |
| Are farmers making fewer trips? | Repeat office visits reported per claim, using the same follow-up question in both groups |
| Are reviews faster? | Median and 90th percentile hours from submission to first MAO decision, plus age of open cases |
| Are records accurate? | Share of independently sampled claims matching the source record on village, survey number, crop, acreage and loss date |
| Is rework declining? | Claims returned at least twice divided by claims reaching MAO review |
| Can decisions be explained? | Share of sampled decisions with actor, time, evidence reference and reason where required |

Pause the pilot for any confirmed cross-mandal disclosure. Investigate mismatches with the original records. Do not promise zero errors or savings before measuring them.

## Team preparation

- For an isolated demo database, set VAA_SCOPE_CODES and MAO_SCOPE_CODES to the same single-code JSON array, for example `["M1"]`. M1 is fictional. Seed accounts and assign villages using the admin village assignment endpoint. The default seed creates one account per role. Provision separate accounts for a second VAA and the isolation check.
- The administrator has global visibility. The mandal code links officers, without an explicit supervisor account. Multiple MAOs sharing a code share its queue. One active VAA receives the assignment directly. Several VAAs in the same mandal can share initial review for a village.
- Resolve missing or conflicting village mappings before intake. A claim without a resolved mandal needs manual investigation. The overview counts these records. It does not correct them.
- Before live use, validate village and mandal identifiers against departmental records, restrict legacy officer and wildcard access, review offline storage and retention, and test simultaneous updates. Local parcel boundaries are advisory. No official land-record integration or measured accuracy is claimed.
