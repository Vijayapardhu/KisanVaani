import csv
import math
import unicodedata
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from shapely.geometry import shape, Point
from shapely.affinity import scale
from .auth import DB, require
from .db import Claim, Role, Audit, Village, User

router = APIRouter()


def load(db):
    with (Path(__file__).resolve().parents[1] / "data/villages.csv").open(
        encoding="utf8"
    ) as f:
        for row in csv.DictReader(f):
            if not lookup(db, row["village_lgd"]):
                db.add(Village(**row))
    db.flush()


def lookup(db, code):
    return db.scalar(select(Village).where(Village.village_lgd == code))


def key(text):
    return "".join(
        c
        for c in (text or "").casefold()
        if not c.isspace() and not unicodedata.category(c).startswith("P")
    )


def apply(claim, v):
    claim.village_lgd, claim.mandal_lgd, claim.district_lgd = (
        v.village_lgd,
        v.mandal_lgd,
        v.district_lgd,
    )


def unique_village(db, name):
    k = key(name)
    rows = [
        v
        for v in db.scalars(select(Village))
        if k and k in (key(v.name), key(v.name_te))
    ]
    return rows[0] if len(rows) == 1 else None


def canonical_village(db, name):
    """Use a registered spelling only if it still identifies the same village."""
    row = unique_village(db, name)
    if row and row.name != name and unique_village(db, row.name) is row:
        return row.name
    return name


def assign_geography(db, claim, ip="system"):
    row = unique_village(db, claim.village)
    if row:
        apply(claim, row)
        return True
    db.add(
        Audit(
            user_id=claim.farmer_id,
            role=Role.farmer,
            action="geo_unmapped",
            target=claim.id,
            claim_id=claim.id,
            ip=ip,
        )
    )
    return False


@router.get("/admin/unmapped-claims")
def missing(db: DB, user: User = Depends(require(Role.admin))):
    return [
        dict(id=c.id, village=c.village)
        for c in db.scalars(select(Claim).where(Claim.mandal_lgd == None))
    ]


class Mapping(BaseModel):
    village_lgd: str


@router.post("/admin/claims/{cid}/geography")
def correct(
    cid: str,
    data: Mapping,
    request: Request,
    db: DB,
    user: User = Depends(require(Role.admin)),
):
    c = db.get(Claim, cid)
    v = lookup(db, data.village_lgd)
    if not c or not v:
        raise HTTPException(404, "unknownGeography")
    if (
        c.mandal_lgd
        and c.mandal_lgd != v.mandal_lgd
        and (c.assigned_vaa_id or c.forwarded_by_id)
    ):
        raise HTTPException(409, "conflict")
    apply(c, v)
    db.add(
        Audit(
            user_id=user.id,
            role=user.role,
            action="geo_correct",
            target=v.village_lgd,
            claim_id=c.id,
            ip=request.client.host,
        )
    )
    db.commit()
    return data


def meters(geometry, lat):
    return scale(geometry, 111320 * math.cos(math.radians(lat)), 111320, origin=(0, 0))


def validate_boundary(db, claim, geo):
    poly = shape(geo)
    center = poly.centroid
    if not poly.is_valid or not 0 < meters(poly, center.y).area < 50 * 4046.856:
        raise HTTPException(422, "invalidPolygon")
    village = lookup(db, claim.village_lgd)
    if (
        village
        and meters(center, center.y).distance(
            meters(Point(village.longitude, village.latitude), center.y)
        )
        > 2000
    ):
        raise HTTPException(422, "invalidPolygon")


def classify(geo, photos):
    if not photos:
        return "ambiguous", None
    lat = sum(p.latitude for p in photos) / len(photos)
    point = meters(Point(sum(p.longitude for p in photos) / len(photos), lat), lat)
    poly = meters(shape(geo), lat)
    d = poly.boundary.distance(point)
    if any(
        poly.contains(meters(Point(p.longitude, p.latitude), lat))
        != poly.contains(point)
        for p in photos
    ):
        return "ambiguous", min(
            poly.boundary.distance(meters(Point(p.longitude, p.latitude), lat))
            for p in photos
        )
    if d <= max(p.accuracy_m if p.accuracy_m is not None else 15 for p in photos):
        return "ambiguous", d
    return ("inside" if poly.contains(point) else "outside"), d
