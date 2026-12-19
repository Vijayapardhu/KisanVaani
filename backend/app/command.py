from datetime import datetime, timedelta, UTC
from collections import Counter, defaultdict
from statistics import mean, median
from math import radians, cos, sin, asin, sqrt
from typing import Annotated
from hashlib import sha256
import json
from sqlalchemy import select
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ValidationError
from .auth import DB, require
from .db import (
    Claim,
    Transition,
    Village,
    Role,
    User,
    Evidence,
    Verification,
    CalamityAlert,
)
from .config import settings
from .notify import notify, scope_codes, deadline_at
from .weather import Weather, mismatch
from .sla import clock

router = APIRouter(prefix="/command")
Reader = Annotated[User, Depends(require(Role.admin, Role.dao))]


def distance(a, b):
    x, y = map(radians, (a["lat"], b["lat"]))
    return 12742 * asin(
        sqrt(
            sin((x - y) / 2) ** 2
            + cos(x) * cos(y) * sin(radians(a["lon"] - b["lon"]) / 2) ** 2
        )
    )


def clusters(rows, radius=None, minimum=None):
    radius = radius or settings.cluster_radius_km
    remaining = list(rows)
    result = []
    while remaining:
        group = [remaining.pop()]
        for a in group:
            for b in remaining[:]:
                if a["damage"] == b["damage"] and distance(a, b) <= radius:
                    remaining.remove(b)
                    group.append(b)
        farmers = len({r["farmer"] for r in group})
        if len(group) < (minimum or settings.cluster_min_claims) or farmers < 3:
            continue
        center = {k: mean(r[k] for r in group) for k in ("lat", "lon")}
        ids = sorted(r["id"] for r in group)
        result.append(
            dict(
                id=sha256(",".join(ids).encode()).hexdigest(),
                centroid=center,
                radius=max(distance(center, r) for r in group),
                count=len(group),
                farmers=farmers,
                villages=sorted({r["village"] for r in group}),
                damage_type=a["damage"],
                first=min(r["at"] for r in group),
                last=max(r["at"] for r in group),
                weather_share=mean(r["agrees"] for r in group),
                ids=ids,
            )
        )
    return result


def scoped(db, user):
    q = select(Claim)
    if user.role != Role.admin:
        if user.scope_type != "district":
            return []
        q = q.where(Claim.district_lgd.in_(scope_codes(user) - {"*", ""}))
    return db.scalars(q).all()


def stages(db, claims):
    periods = defaultdict(list)
    funnel = Counter()
    for c in claims:
        events = db.scalars(
            select(Transition)
            .where(Transition.claim_id == c.id)
            .order_by(Transition.timestamp, Transition.id)
        ).all()
        funnel.update({c.status, *(e.status for e in events)})
        for a, b in zip(events, events[1:]):
            periods[a.status].append((b.timestamp - a.timestamp).total_seconds() / 3600)
    return dict(
        funnel=funnel, median_hours={k: round(median(v), 2) for k, v in periods.items()}
    )


@router.get("/summary")
def summary(db: DB, user: Reader):
    claims = scoped(db, user)
    now = datetime.now(UTC)
    times = [clock(db, c, now) for c in claims]
    return dict(
        by_status=Counter(c.status for c in claims),
        overdue=sum(
            deadline_at(c) < now for c, t in zip(claims, times) if t["limit_hours"]
        ),
        escalated=sum(bool(t["escalated_level"]) for t in times),
        ageing=[
            sum(lo <= t["hours_in_stage"] < hi for t in times if t["limit_hours"])
            for lo, hi in [(0, 24), (24, 48), (48, float("inf"))]
        ],
        **stages(db, claims),
    )


@router.get("/sla")
def breaches(db: DB, user: Reader):
    return [
        dict(id=c.id, **t)
        for c in scoped(db, user)
        if (t := clock(db, c))["limit_hours"] and t["hours_in_stage"] > t["limit_hours"]
    ]


@router.get("/map")
def village_map(db: DB, user: Reader):
    counts = Counter(c.village_lgd for c in scoped(db, user))
    return [
        dict(
            village=v.name,
            lat=v.latitude,
            lon=v.longitude,
            count=counts[v.village_lgd],
            source=v.source,
        )
        for v in db.scalars(
            select(Village).where(Village.village_lgd.in_(list(counts)))
        )
    ]


@router.get("/clusters")
def detect(db: DB, user: Reader):
    rows = []
    villages = {v.village_lgd: v for v in db.scalars(select(Village))}
    now = datetime.now(UTC).replace(tzinfo=None)
    for c in scoped(db, user):
        if not c.damage_type or not now - timedelta(hours=72) <= c.created_at <= now:
            continue
        points = db.scalars(
            select(Evidence).where(Evidence.claim_id == c.id)
        ).all() or [villages.get(c.village_lgd)]
        if not points[0]:
            continue
        ver = db.get(Verification, c.id)
        agrees = False
        if ver and c.damage_type in ("flood", "drought"):
            try:
                agrees = not mismatch(
                    Weather.model_validate(json.loads(ver.result_json)["weather"]),
                    c.damage_type,
                )
            except (KeyError, ValidationError, ValueError):
                pass
        rows.append(
            dict(
                id=c.id,
                lat=mean(p.latitude for p in points),
                lon=mean(p.longitude for p in points),
                at=c.created_at.isoformat() + "Z",
                damage=c.damage_type,
                farmer=c.farmer_id,
                village=c.village,
                agrees=agrees,
            )
        )
    return [
        dict(g, alerted=bool(db.get(CalamityAlert, g["id"]))) for g in clusters(rows)
    ]


class Alert(BaseModel):
    cluster_id: str


@router.post("/alerts")
def alert(data: Alert, db: DB, user: Reader):
    group = next((g for g in detect(db, user) if g["id"] == data.cluster_id), None)
    if not group:
        raise HTTPException(404, "unknownCluster")
    if group["alerted"]:
        raise HTTPException(409, "conflict")
    db.add(
        CalamityAlert(
            cluster_id=data.cluster_id, created_by=user.id, payload=json.dumps(group)
        )
    )
    claims = db.scalars(select(Claim).where(Claim.id.in_(group["ids"]))).all()
    for u in db.scalars(select(User).where(User.role == Role.mao, User.active)):
        codes = scope_codes(u)
        local = [
            c
            for c in claims
            if c.mandal_lgd and (c.mandal_lgd in codes or "*" in codes)
        ]
        if local:
            notify(
                db,
                u.id,
                local[0].id,
                "calamity",
                group["damage_type"]
                + " · "
                + ", ".join(sorted({c.village for c in local})),
            )
    db.commit()
    return data
