"""Internal price lookup API: GET /api/prices and GET /health/prices."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from .auth import DB
from .db import CommodityMap, CommodityPrice
from .prices import COMMODITIES, fetch_prices, latest_price

router = APIRouter()


def _price_row_to_dict(row: CommodityPrice) -> dict[str, Any]:
    return {
        "commodity_id": row.commodity_id,
        "state_code": row.state_code,
        "district_code": row.district_code,
        "market_code": row.market_code,
        "market_name": row.market_name,
        "modal_price": row.modal_price,
        "min_price": row.min_price,
        "max_price": row.max_price,
        "price_unit": row.price_unit,
        "price_date": row.price_date.isoformat() if row.price_date else None,
        "price_time": row.price_time,
        "source": row.source,
        "fetched_at": row.fetched_at.isoformat() if row.fetched_at else None,
    }


@router.get("/api/prices")
def prices(
    commodity: str | None = Query(None, description="Internal commodity id, e.g. paddy_common"),
    state: str | None = Query(None, description="State code, e.g. 36 for Telangana"),
    district: str | None = Query(None, description="District code"),
    market: str | None = Query(None, description="Market/mandi code"),
    db: DB = None,
) -> list[dict[str, Any]]:
    """Return commodity price rows matching the optional filters."""
    stmt = select(CommodityPrice)
    if commodity:
        stmt = stmt.where(CommodityPrice.commodity_id == commodity)
    if state:
        stmt = stmt.where(CommodityPrice.state_code == state)
    if district:
        stmt = stmt.where(CommodityPrice.district_code == district)
    if market:
        stmt = stmt.where(CommodityPrice.market_code == market)
    stmt = stmt.order_by(
        CommodityPrice.price_date.desc(), CommodityPrice.fetched_at.desc()
    )
    rows = db.scalars(stmt.limit(100)).all()
    return [_price_row_to_dict(row) for row in rows]


@router.get("/api/prices/latest")
def price_latest(
    commodity: str,
    state: str,
    district: str | None = None,
    market: str | None = None,
    db: DB = None,
) -> dict[str, Any] | None:
    """Return the single most recent price for a commodity/state/district/market."""
    row = latest_price(db, commodity, state, district, market)
    if row is None:
        return None
    return _price_row_to_dict(row)


@router.get("/api/prices/commodities")
def commodities(
    state: str | None = Query(None, description="Filter commodities by state code"),
    db: DB = None,
) -> list[dict[str, Any]]:
    """List available commodity mappings, optionally filtered by state."""
    stmt = select(CommodityMap).where(CommodityMap.active.is_(True))
    if state:
        stmt = stmt.where(CommodityMap.state_code == state)
    rows = db.scalars(stmt).all()
    return [
        {
            "internal_id": row.internal_id,
            "name": row.name,
            "enam_code": row.enam_code,
            "agmarknet_code": row.agmarknet_code,
            "state_code": row.state_code,
        }
        for row in rows
    ]


@router.post("/api/prices/refresh")
def prices_refresh() -> dict[str, int]:
    """Manually trigger a price fetch (e-NAM primary, Agmarknet fallback)."""
    return fetch_prices()


@router.get("/health/prices")
def health_prices(db: DB = None) -> dict[str, Any]:
    """Health check: reports whether price data is present and how fresh it is."""
    newest = db.scalar(select(func.max(CommodityPrice.fetched_at)))
    count = db.scalar(select(func.count()).select_from(CommodityPrice))
    stale = False
    if newest is not None:
        delta = datetime.now(UTC).replace(tzinfo=None) - newest
        stale = delta.total_seconds() > 24 * 3600
    return {
        "status": "ok" if count and not stale else "stale",
        "record_count": count or 0,
        "newest_fetched_at": newest.isoformat() if newest else None,
        "stale": stale,
    }
