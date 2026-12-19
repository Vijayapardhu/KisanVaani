# KisanVaani MAO dashboard plan

**Pilot scope** — One Mandal Agriculture Officer supervises several Village Agriculture Assistants (VAAs). Each VAA covers one or more villages. An administrator oversees mandals and controls jurisdiction. Use a second fictional mandal to test isolation.

The first screen should answer three questions. Where are claims concentrated? Which cases need action today? Who can follow up?

## 1. What we have

The current MAO panel in `web/src/Mao.tsx` has four tabs. Keep the review decisions, claim reassignment, workload, notifications and CSV/PDF reports. Split these into routes with browser history, shared filters and links back to the previous view.

The existing `GET /mao/claims` returns only claims awaiting MAO review. A map built from that queue would hide newly submitted, returned and completed cases. Build a separate all-status register. The existing VAA map draws one case at a time. Reuse it for case detail.

## 2. Overview layout

Illustrative data for a demonstration. All counts below use the same date range and jurisdiction.

```text
Mandal A       Loss date ▾    Village ▾    VAA ▾    Crop ▾    Reset   EN / తెలుగు / हिन्दी
-----------------------------------------------------------------------------------------
Claims 120       Farmers 96       MAO review 24       Returned to VAA 9       Unassigned 5
-----------------------------------------------------------------------------------------
Claim locations                         108 mapped   | Today's work
                                                     |  6 reviews waiting over 48 hours
     North  46              East  32                 |  5 claims without an owner
                                                     |  4 location conflicts
                South  22             West  8        |  3 field visits due
                                                     |
  Light red → dark red    12 without usable location |  Open priority list →
-----------------------------------------------------------------------------------------
Village       VAA         Total    Pending MAO   Returned   Oldest pending     Open list
North         A. Rao         50           12          4          3 days             →
East          B. Devi        36            6          2          1 day              →
South         C. Kumar       24            4          2          2 days             →
West          D. Rani        10            2          1          1 day              →
```

The map counts usable points. The table includes records without coordinates. Explain that difference beside the legend. Work items may overlap. Show last refresh time in IST and a clear retry action after a failed request. On mobile, show the priority list above the map and open map details in a bottom sheet.

## 3. Pages and officer actions

| Page | Main content | What the MAO can do |
| --- | --- | --- |
| Overview | Summary counts, map preview, urgent work, village table, seven-day trend | Open a filtered list by selecting a number or village |
| Claim map | Count clusters, village boundaries, damage and crop filters, missing locations | Zoom to a cluster, inspect matching records, flag a location for checking |
| Claims | All claims, my review queue, returned, unassigned, flagged and closed views | Search claim ID or survey number, sort by waiting time, assign or open a case |
| Claim detail | Farmer reference, crop, reported acres, photos, field pin, survey boundary, VAA note and event history | Verify, return with a specific correction, reject with reason, request a visit or reassign |
| VAA management | Active officers, coverage, unassigned villages, workload, oldest pending case and open visits | Open an officer's case list, compare workloads, reassign within the mandal and record a reason |
| Farmers | Distinct claimants, repeat claimants, open cases and incomplete profiles | Find a farmer by reference or permitted name, view in-scope claim history, request missing information through the VAA |
| Field visits | Requests grouped by village, due date and assigned VAA | Assign a visit and review the submitted observation, photos and completion date |
| Alerts | New forwards, repeat returns, ageing reviews, assignment gaps and location conflicts | Open the record, acknowledge an alert or follow up. Acknowledgement leaves the claim unchanged |
| Reports | Village and crop totals, reported acreage, review time, return frequency, missing locations and workload | Compare periods, inspect contributing records and export the filtered summary |

Keep the navigation visible on desktop and use a drawer on phones. Preserve filter selections, pagination and scroll position after returning from detail. Default the review queue to all outstanding cases regardless of date. Show a clear indicator whenever filters hide older work.

### Officer authority

- **Admin** provisions accounts, authorizes mandal membership and permanent village coverage, and resolves conflicting jurisdiction records. MAOs can request changes.
- **MAO** directs work within the assigned mandal. Reassignment changes the case owner while preserving the original forwarding officer. Display the previous owner, new owner, reason and timestamp. Require confirmation for bulk actions and list skipped cases individually.
- **VAA** confirms evidence, handles corrections and records field observations. When a claim returns, show the MAO's reason and require a response before forwarding again.
- Keep original farmer statements and evidence. Store corrections with the old and new values, actor, reason and time. Verification, approval and payment remain separate stages.

## 4. Map specification

**Default layer — claim concentration.** At mandal zoom show numbered circles. Group nearby points by zoom level. As the officer zooms in, split groups into smaller clusters, then individual claim markers. Use both size and color to show volume. Keep overlapping claims selectable through a list.

| Distinct claims per cluster | Fill | Label color |
| --- | --- | --- |
| 1–4 | #FEE2E2 | #451A1A |
| 5–14 | #FCA5A5 | #451A1A |
| 15–29 | #DC2626 | White |
| 30+ | #7F1D1D | White |

These are initial display thresholds. Keep them fixed across filters for comparison and review them after observing pilot volumes. Use a neutral basemap and a visible outline. Dark red means more reports in the cluster. It says nothing about damage severity, fraud or compensation.

**Village layer.** Shade verified village polygons by total claims, including cases with a known village but missing GPS. Use a separate legend for this layer. Show zero as neutral and missing boundary data as unavailable. Never place an invented field marker at a village centre. Provide a sortable table for all villages, including those without polygons.

**Other layers.** Switch between all reports, pending MAO reviews, field visits and location conflicts. Add reported acreage only with its own units and legend. Repeated reports can include the same land. Avoid presenting summed acreage as unique damaged land.

**Location rules**

1. Use one representative point per claim. Prefer a confirmed field location, then a valid farmer field pin, then a representative geotagged evidence point. Retain the source and accuracy. Multiple photos never increase the count.
2. Reject invalid coordinates. Flag conflicting evidence or a point outside the expected village for review. Keep unresolved conflicts in the exception list until checked. Do not move a point to fit a boundary.
3. Show the equation **mapped + unresolved location = filtered claims**. Use mutually exclusive reasons for unresolved records, including missing, invalid and conflicting coordinates. Panning affects visible clusters only. An explicit “Search this area” action applies a geographic filter.
4. Selecting a cluster opens a side panel with count, pending reviews, crop breakdown, damage types and matching claims. A single marker shows claim reference, village, date, crop, status, VAA and location source. Open precise evidence only through authorized detail.
5. Provide a keyboard-accessible list equivalent. If map tiles fail, retain totals and list navigation. Keep coordinates, farmer names and phone numbers out of external map queries, browser URLs and routine exports.

## 5. Metric definitions

| Label | Counting rule |
| --- | --- |
| Total claims | Distinct claim IDs in scope, with explicit status filters. Include all statuses by default |
| Farmers | Distinct farmer IDs on matching claims. This counts claimants only |
| MAO review | Current status equals mao_review |
| Returned to VAA | Current status equals returned_to_vaa. Keep farmer corrections separate |
| Unassigned | Open claim with no assigned VAA. A missing mandal goes to admin resolution |
| Review age | Time since the latest transition into MAO review. Reassignment does not restart the clock |
| Repeat returns | Claims returned to a VAA twice or more, counted once per claim |
| First decision time | Median and 90th percentile from first forward to first MAO decision. Report undecided cases separately |

Use loss date for damage reporting and submission date for intake trends. Label both explicitly. Default overview to the last 30 days by loss date. Separate review age targets from farmer reporting windows. The 48-hour example is a proposed operational reminder for discussion with the department.

## 6. Delivery sequence

### Release 1 — overview, claims and map

- Extract the current MAO tabs into separate pages. Keep existing actions working. Use a shared filter model and stable detail links.
- Add scoped read endpoints `GET /mao/overview`, `GET /mao/register` and `GET /mao/map`. Return aggregates, paginated claim rows and clustered counts respectively. Reuse the existing detail and decision endpoints.
- Build a common server-side claim selection by authorized mandal, date basis, village, crop, damage, VAA and status. Count distinct claims before joining photos or event history. Return location exclusions and a generated timestamp.
- Use Leaflet with an approved tile source and a local boundary overlay. Cluster on the server for larger datasets. Start with precomputed representative coordinates and index mandal, status, loss date and assignee. Validate performance against a fictional 10,000-claim dataset.
- Migrate village and parcel lookups from normalized names to verified jurisdiction identifiers before relying on boundaries across mandals. Hold ambiguous matches for admin review.

### Release 2 — people and workload

- Extend `GET /mao/vaas` with village coverage and workload, including officers with zero cases. Add scoped farmer list and detail endpoints. Never expose another mandal's history for a shared farmer.
- Add assignment history, conflict checks for concurrent edits, and workload previews before reassignment. Store explicit supervisor relationships if the department requires one named MAO per VAA. The current model shares access by mandal code.
- Introduce the field visit record with claim ID, assignee, request reason, due date, status, observations, evidence references and completion time. Track requested, assigned, visited and reviewed states separately from claim decisions.

### Release 3 — monitoring and reporting

- Convert reminders into actionable alerts, deduplicate repeat notifications and escalate unresolved work using agreed targets. Add weekly comparisons and filtered CSV/PDF summaries.
- Reconcile reporting totals against the register. Record export actor, filters, time and row count. Verify English, Telugu and Hindi on desktop and mobile.

## 7. Acceptance tests for a government demonstration

1. Load the example with 120 claims and 96 claimants. Confirm the table totals 120, the point map totals 108 and the unresolved list contains 12. Add three photos to one mapped claim and verify all counts remain unchanged.
2. Select North. Its register shows 50 claims, with 46 usable points and four exceptions. Select pending MAO reviews to see 12 records. Returning from a claim restores the filters.
3. Return a case, read the correction as the VAA, resubmit and verify the updated queue, review clock and history. Reassign another case and confirm the previous owner loses access.
4. Test a second mandal with the same village name, an officer without scope and one farmer with claims in both mandals. Check map counts, lists, detail, photos, visits and exports for isolation.
5. Check zero records, absent polygons, conflicting GPS, slow connections, failed tiles, concurrent decisions, missing field evidence and rejected exports. Never substitute zero for unavailable data.
6. Demonstrate the same workflow in all three languages. Measure review time, repeat corrections and independently checked record accuracy during the [one-mandal pilot](mandal-pilot.md).
