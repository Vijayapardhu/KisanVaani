# KisanVaani Trust Layer

```mermaid
flowchart LR
  F[Farmer] --> T[Telegram / WhatsApp]
  F --> P[Farmer portal]
  T --> API[FastAPI]
  P --> API
  API --> L[Speech and field extraction]
  API --> E[MobileNetV2 / weather / GPS / polygons]
  API <--> DB[(SQLite claims and evidence)]
  V[VAA] --> API
  M[MAO] --> API
  I[Insurer assessor] --> API
  D[DAO / admin Command Center] --> API
  S[Five-minute scheduler] --> DB
  API --> N[Notifications / status delivery]
  S --> N
```

## Evidence
Each report links original photos, model results, location, weather and survey geometry. Field polygons remain advisory. Check individual points when the mean conceals spread. Flags guide human review.

## Accountability
Village assignments and role checks apply on the server. The VAA confirms evidence and survey details. A different MAO can return, reject or verify. A district assignment enables insurer review. Reporting deadlines start at midnight IST on the supplied loss date. Separate operational clocks measure officer delay.

## District command
The API filters by district before aggregation. It links same-damage points within five kilometres during a rolling 72-hour period. Defaults require five reports and three farmers. Endpoints of a connected group can be farther apart. Weather agreement counts complete compatible flood or drought checks over all reports. A human decides whether to alert affected mandals.

## Record integrity
Each decision event links to its predecessor using SHA-256 and a UTC timestamp. The administrator can recompute the sequence. Unhashed records are identified separately. The chain excludes photo bytes and separate audit tables. A privileged rewrite or deletion of the tail may go undetected.
