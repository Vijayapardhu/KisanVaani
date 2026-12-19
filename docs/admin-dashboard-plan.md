# KisanVaani admin dashboard plan

**Goal** — Give the administrator one place to answer three questions. Who is responsible for each village? Where are claims waiting? Which changes require an administrator’s decision?

## 1. Hierarchy and authority

One admin oversees multiple mandals and MAOs. Each mandal has one proposed lead MAO and can have additional authorized MAOs. Each MAO supervises multiple VAAs. A VAA can cover several villages in one mandal. A village serves many farmers. A farmer may have fields in different villages, so route each claim by the affected field.

**Proposed pilot default** — Give each village one primary VAA. Allow a dated substitute for leave or an authorized shared roster when needed. Keep one accountable owner on each claim. Confirm this policy with the department before enforcing it. Existing shared assignments need review during migration.

| Decision | Admin | MAO | VAA |
| --- | --- | --- | --- |
| Appoint, transfer or deactivate an officer | Execute with reason | Request change | View own assignment |
| Change permanent village coverage | Approve and apply | Propose | View affected villages |
| Balance work within the mandal | Monitor, resolve exceptions | Assign cases and visits | Complete assigned work |
| Verify, return or reject a claim | Inspect, reopen eligible cases with reason | Decide in scope | Check evidence and forward |
| Read reports | Across mandals | Assigned mandals | Own operational queue |

Keep routine claim decisions with the MAO. Make admin access to evidence explicit, logged and read-only. Mask phone numbers by default. Keep status, evidence and correction histories when officers move.

## 2. Home screen

Illustrative figures for three fictional mandals. Select any count to see the matching records.

```text
Administration                         All mandals ▾   Last 30 days ▾   Refresh
3 mandals      4 MAOs      12 VAAs      30 villages      2 coverage gaps

320 claims       58 pending MAO review       14 waiting ≥ 48 h       6 escalations

Claim concentration by mandal                Decisions needed
  A   146 locations                          2 villages without a primary VAA
  B    90 locations                          3 coverage requests
  C    64 locations                          5 claims without a confirmed mandal
300 mapped • 20 unresolved                  Review exceptions →

Mandal   Lead MAO   VAAs   Villages   Total   MAO queue   ≥48h   Unresolved GPS
A        Rao          5       12       150        24        6          4
B        Devi         4       10        95        20        5          5
C        Kumar        3        8        70        14        3          6
Unrouted  —           —        —         5         0        0          5
```

Show an explicit unrouted row in the global view. The example assumes all five unrouted claims lack usable GPS. A claim can have coordinates and still lack a verified jurisdiction. Never infer jurisdiction from a marker alone.

Default claim metrics to the last 30 loss dates in IST. Keep staff and coverage counts current and label them “As of today”. Show unresolved work across dates by default in the exceptions inbox. Label active filters and preserve the table page and scroll position on return.

## 3. Pages

| Route | Page | Main actions |
| --- | --- | --- |
| #admin/overview | Overview | Compare mandals, open queues, identify uncovered villages and overdue reviews |
| #admin/mandals | Mandals | View official codes, villages, boundaries, leads, staffing gaps and workload |
| #admin/maos | MAO management | Create an officer account, assign a lead or additional MAO, transfer responsibilities, suspend or reactivate access |
| #admin/vaas | VAA management | Search by officer, MAO or village, view workloads and active visits, assign or replace coverage |
| #admin/coverage | Village allocation | Compare covered, vacant, overlapping and temporary assignments on a table or map. Preview changes before confirmation |
| #admin/claims | All claims | Search claim and survey references, inspect timelines, route exceptions and reopen eligible decisions |
| #admin/map | Claim map | Drill down from mandal to village to claim. Toggle counts, pending cases, visits, GPS conflicts and coverage gaps |
| #admin/requests | Requests and escalations | Approve, decline or return coverage requests with a reason. Assign a follow-up owner and due date |
| #admin/reports | Reports | Compare periods, review processing times and export filtered CSV/PDF summaries |
| #admin/audit | Audit and access | Search by actor, record, date or action. Inspect before/after values and export history |

Use a desktop sidebar and a mobile drawer. Support English, Telugu and Hindi. Provide a keyboard-accessible table for each map and text labels alongside colors. Preserve the existing MAO dashboard for MAO accounts.

## 4. Critical workflows

### Appoint or transfer an MAO

1. Select an active account or create one. Verify a unique staff reference, role and mandal code.
2. Choose the lead or additional-officer role, start date, optional end date and reason. Display the current lead, VAAs, villages, open reviews and escalations.
3. If the outgoing officer is the last lead, select a replacement or explicitly record a vacancy with an accountable admin and follow-up date.
4. Apply the change atomically. Recheck permission on every request, invalidate stale access and notify affected officers. Preserve the original reviewer on historical decisions.

### Assign a VAA to villages

1. Choose a mandal, supervising MAO and eligible active VAA. Search and select villages by official code and name.
2. Present a preview per village with current owner, proposed owner, effective date, conflicting assignments and workload before and after.
3. Choose how open claims and visits move. Default to keeping current case owners only while their access remains valid. Require a successor for open work before removing access. Keep completed visits attributed to the original VAA.
4. Confirm with a reason. Reject stale edits and duplicate requests. If any selected change is invalid, show the affected villages before writing anything.
5. Record the change and notify both VAAs and the MAO. Confirm that new intake goes to the new owner and that the outgoing officer can no longer read transferred work, photos or notifications.

### Handle a coverage request

Replace the existing message-only flow with a tracked request. Store the requester, village IDs, proposed VAA, dates, reason and record version. Use pending, needs information, approved, declined and cancelled states. Approval applies the assignment in the same transaction. Acknowledging an alert alone changes no permissions.

### Monitor claims across mandals

Use shared filters for date range and basis, mandal, village, MAO, VAA, status, crop, damage, location quality and outstanding work. Selecting an MAO filters by their authorized mandals. Never count the same claim twice when two MAOs share a mandal. Report named reviewer activity separately using decision events.

Open unresolved cases with the original intake details, candidate villages and evidence. Require a verified destination and reason to correct routing. For same-name villages, present the district, mandal and official village code. Preserve the original text and historical assignment. A reopened case goes back into the MAO review queue.

## 5. Metrics and map

- **Claim volume** counts distinct claim IDs. **Claimants** counts distinct farmer IDs across the filtered set. Do not sum per-mandal claimant totals.
- **Coverage gap** means a village in the official roster with no currently effective primary assignment, including villages with zero claims. Report overlapping primary assignments separately.
- **Review age** starts at the most recent entry into MAO review. A transfer does not reset the clock. Exclude unknown timestamps from age calculations and show their count.
- **First decision time** shows median and 90th percentile from first forward to first decision, including returns. Show the timed sample size and cases still waiting.
- **Map** uses one approximate point per claim. Start with the MAO light-to-dark red count bands for clusters. Use a separate labelled legend for mandal totals. Red represents volume only. Use neutral grey for absent boundaries. Keep the unresolved list beside the map.
- **Escalations** reuse the pilot’s 48-hour MAO reminder and 72-hour admin review threshold. Keep reporting deadlines separate. Confirm targets before live rollout.
- **Exports** use the same filters and totals as the register. Record requester, timestamp, filters and row count. Exclude exact locations and contact details from routine exports.

## 6. Implementation sequence

### Phase 1 — cross-mandal visibility

Reuse the current Mandals admin view, escalation feed and audit endpoint. Build the admin shell, overview, all-status register, detail and map. Extract common aggregate logic from the MAO dashboard and use a separate admin-only scope. Never grant global MAO wildcard access to implement this view.

Add admin-only overview, register and map endpoints with the same filters and count rules. Include unrouted claims and distinguish missing boundary data. Reconcile every KPI, map count and row against two or more mandals before enabling writes.

### Phase 2 — officer and village management

Create a mandal and village registry keyed by verified identifiers, plus effective-dated MAO appointments, VAA supervision and village assignments. Keep staff identity separate from employment status. Backfill existing scope codes and village links in a dry run. Quarantine missing, ambiguous and conflicting links for review.

Add officer lifecycle actions, assignment preview and confirmation endpoints, handover transactions and tracked coverage requests. Apply role and jurisdiction checks server-side. Use record versions and idempotency keys. Reconcile existing legacy assignment routes with the same rules so they cannot bypass conflict checks. Test revocation, future start dates, expired substitutes and concurrent edits.

### Phase 3 — accountability and reporting

Connect escalation ownership, resolution history, comparative reports, exports and audit search. Include manual routing corrections and the existing admin reopen action. Align admin decision controls with the server’s MAO-only verification rules. Add mobile and multilingual regression checks, export reconciliation and a staged migration rehearsal using a copy of fictional data.

## 7. Demonstration and release checks

1. Seed three mandals with four MAOs, including two in one mandal, twelve VAAs and thirty villages. Include two villages with the same name, one empty village and a farmer with cases in two mandals.
2. Confirm the example totals of 320 claims, 300 mapped, 20 unresolved, 58 awaiting MAO review and 14 waiting at least 48 hours.
3. Assign a vacant village, submit a fictional claim and confirm it reaches the intended VAA and the correct MAO. Verify unrelated officers cannot see it.
4. Transfer a VAA with an active visit. Confirm handover, original authorship, revocation and the audit trail. Submit a competing edit and verify it fails without partial changes.
5. Replace a lead MAO and test access from the outgoing officer’s existing session. Check notifications, evidence and exports as well as the visible dashboard.
6. Reconcile a filtered export with the register. Test empty results, unmapped locations, failed tile requests, keyboard navigation and all three languages on mobile and desktop.

**Before implementation** — The existing admin summary, alerts and basic village APIs are reusable. The registry, named supervisor relationships, effective-dated transfers and approval lifecycle described here are proposed work. The current one-mandal preview cannot validate cross-mandal administration.
