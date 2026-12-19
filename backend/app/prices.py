"""Fetch spot/mandi prices from e-NAM (primary) and Agmarknet (fallback).

Covers Telangana (stateCode 36) and Andhra Pradesh (stateCode 28).
Results are normalised and upserted into the ``commodity_prices`` table.
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, date, datetime
from typing import Any

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import (
    CommodityMap,
    CommodityPrice,
    engine,
    session,
)

log = logging.getLogger(__name__)

# e-NAM and Agmarknet state codes.
STATE_TELANGANA = "36"
STATE_ANDHRA_PRADESH = "28"
STATES = {STATE_TELANGANA: "Telangana", STATE_ANDHRA_PRADESH: "Andhra Pradesh"}

# Internal commodity id -> external codes and display name.
# e-NAM codes are taken from the e-NAM commodity master; Agmarknet codes are
# best-effort and may be refined once the scraper is tested against the live site.
COMMODITIES: dict[str, dict[str, Any]] = {
    "paddy_common": {
        "name": "Paddy Common",
        "enam_code": "31",
        "agmarknet_code": "1",
    },
    "wheat": {
        "name": "Wheat",
        "enam_code": "15",
        "agmarknet_code": "2",
    },
    "red_gram": {
        "name": "Red Gram (Tur/Arhar)",
        "enam_code": "45",
        "agmarknet_code": "56",
    },
    "bengal_gram": {
        "name": "Bengal Gram (Chana)",
        "enam_code": "13",
        "agmarknet_code": "3",
    },
    "black_gram": {
        "name": "Black Gram (Urad)",
        "enam_code": "47",
        "agmarknet_code": "7",
    },
    "green_gram": {
        "name": "Green Gram (Moong)",
        "enam_code": "48",
        "agmarknet_code": "8",
    },
    "maize": {
        "name": "Maize",
        "enam_code": "24",
        "agmarknet_code": "11",
    },
    "cotton": {
        "name": "Cotton",
        "enam_code": "36",
        "agmarknet_code": "22",
    },
    "groundnut": {
        "name": "Groundnut",
        "enam_code": "40",
        "agmarknet_code": "24",
    },
    "sunflower": {
        "name": "Sunflower",
        "enam_code": "58",
        "agmarknet_code": "66",
    },
    "jowar": {
        "name": "Jowar (Sorghum)",
        "enam_code": "20",
        "agmarknet_code": "14",
    },
    "bajra": {
        "name": "Bajra (Pearl Millet)",
        "enam_code": "19",
        "agmarknet_code": "15",
    },
    "rice": {
        "name": "Rice",
        "enam_code": "30",
        "agmarknet_code": "1",
    },
}

ENAM_BASE = "https://enam.gov.in/web/api"
AGMARKNET_BASE = "https://agmarknet.gov.in"
USER_AGENT = "KisanVaani/1.0"

REQUEST_TIMEOUT = 20
MAX_RETRIES = 3
BACKOFF_BASE = 2  # seconds; delay = BASE ** attempt


def _retry_delay(attempt: int) -> float:
    """Exponential backoff delay in seconds for a given 0-based attempt."""
    return BACKOFF_BASE ** attempt


def _fetch_with_retry(
    client: httpx.Client, method: str, url: str, **kwargs: Any
) -> httpx.Response | None:
    """Fetch a URL with exponential backoff retries. Returns None on total failure."""
    last_error: str = ""
    for attempt in range(MAX_RETRIES):
        try:
            response = client.request(method, url, timeout=REQUEST_TIMEOUT, **kwargs)
            if response.status_code == 200:
                return response
            last_error = f"HTTP {response.status_code}"
            log.warning(
                "Attempt %d/%d failed for %s: %s", attempt + 1, MAX_RETRIES, url, last_error
            )
        except httpx.HTTPError as exc:
            last_error = type(exc).__name__
            log.warning(
                "Attempt %d/%d error for %s: %s", attempt + 1, MAX_RETRIES, url, last_error
            )
        if attempt < MAX_RETRIES - 1:
            time.sleep(_retry_delay(attempt))
    log.error("Giving up on %s after %d attempts (last error: %s)", url, MAX_RETRIES, last_error)
    return None


def _seed_commodity_map(db: Session) -> None:
    """Insert commodity_map rows for Telangana and Andhra Pradesh if absent."""
    for internal_id, info in COMMODITIES.items():
        for state_code in (STATE_TELANGANA, STATE_ANDHRA_PRADESH):
            existing = db.scalar(
                select(CommodityMap).where(
                    CommodityMap.internal_id == internal_id,
                    CommodityMap.state_code == state_code,
                )
            )
            if existing:
                continue
            db.add(
                CommodityMap(
                    internal_id=internal_id,
                    name=info["name"],
                    enam_code=info.get("enam_code"),
                    agmarknet_code=info.get("agmarknet_code"),
                    state_code=state_code,
                )
            )
    db.commit()


def _upsert_price(
    db: Session,
    commodity_id: str,
    state_code: str,
    district_code: str | None,
    market_code: str | None,
    market_name: str | None,
    modal_price: float | None,
    min_price: float | None,
    max_price: float | None,
    price_date: date,
    price_time: str | None,
    source: str,
) -> None:
    """Insert or update a single commodity price row."""
    existing = db.scalar(
        select(CommodityPrice).where(
            CommodityPrice.commodity_id == commodity_id,
            CommodityPrice.state_code == state_code,
            CommodityPrice.district_code == district_code,
            CommodityPrice.market_code == market_code,
            CommodityPrice.price_date == price_date,
        )
    )
    if existing:
        existing.market_name = market_name
        existing.modal_price = modal_price
        existing.min_price = min_price
        existing.max_price = max_price
        existing.price_time = price_time
        existing.source = source
        existing.fetched_at = datetime.now(UTC).replace(tzinfo=None)
    else:
        db.add(
            CommodityPrice(
                commodity_id=commodity_id,
                state_code=state_code,
                district_code=district_code,
                market_code=market_code,
                market_name=market_name,
                modal_price=modal_price,
                min_price=min_price,
                max_price=max_price,
                price_date=price_date,
                price_time=price_time,
                source=source,
            )
        )


def _parse_price(text: str | None) -> float | None:
    """Parse a price string into a float, stripping commas and currency symbols."""
    if text is None:
        return None
    cleaned = text.replace(",", "").replace("₹", "").replace("Rs", "").replace("rs", "").strip()
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _parse_date(text: str | None) -> date | None:
    """Parse a date string (DD-MM-YYYY or YYYY-MM-DD) into a date."""
    if not text:
        return None
    text = text.strip()
    for fmt in ("%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def fetch_enam_prices(client: httpx.Client, db: Session) -> int:
    """Fetch mandi prices from the e-NAM REST API.

    Returns the number of price records stored.
    """
    stored = 0
    _seed_commodity_map(db)

    for internal_id, info in COMMODITIES.items():
        enam_code = info.get("enam_code")
        if not enam_code:
            continue
        for state_code in (STATE_TELANGANA, STATE_ANDHRA_PRADESH):
            # e-NAM daily arrival/price report endpoint.
            url = (
                f"{ENAM_BASE}/reports/getCommodityWiseDailyReport"
                f"?stateCode={state_code}&commodityCode={enam_code}"
            )
            response = _fetch_with_retry(client, "GET", url, headers={"User-Agent": USER_AGENT})
            if response is None:
                continue
            try:
                payload = response.json()
            except ValueError as exc:
                log.warning("e-NAM returned non-JSON for %s/%s: %s", state_code, enam_code, exc)
                continue

            records = payload if isinstance(payload, list) else payload.get("data", [])
            if not isinstance(records, list):
                continue

            for record in records:
                if not isinstance(record, dict):
                    continue
                market_name = record.get("market") or record.get("marketName") or record.get("mandi")
                district_code = str(record.get("districtCode") or record.get("district") or "")
                market_code = str(record.get("marketCode") or record.get("market_id") or "")
                modal_price = _parse_price(
                    record.get("modalPrice") or record.get("modal_price") or record.get("modal")
                )
                min_price = _parse_price(
                    record.get("minPrice") or record.get("min_price") or record.get("min")
                )
                max_price = _parse_price(
                    record.get("maxPrice") or record.get("max_price") or record.get("max")
                )
                price_date = _parse_date(
                    record.get("priceDate") or record.get("date") or record.get("arrival_date")
                )
                price_time = record.get("priceTime") or record.get("time")
                if price_date is None:
                    price_date = date.today()
                _upsert_price(
                    db=db,
                    commodity_id=internal_id,
                    state_code=state_code,
                    district_code=district_code or None,
                    market_code=market_code or None,
                    market_name=market_name,
                    modal_price=modal_price,
                    min_price=min_price,
                    max_price=max_price,
                    price_date=price_date,
                    price_time=price_time,
                    source="enam",
                )
                stored += 1
            db.commit()
    log.info("e-NAM fetch stored %d price records", stored)
    return stored


def fetch_agmarknet_prices(client: httpx.Client, db: Session) -> int:
    """Scrape mandi prices from Agmarknet HTML tables (fallback).

    Returns the number of price records stored.
    """
    stored = 0
    _seed_commodity_map(db)

    for internal_id, info in COMMODITIES.items():
        agmarknet_code = info.get("agmarknet_code")
        if not agmarknet_code:
            continue
        for state_code in (STATE_TELANGANA, STATE_ANDHRA_PRADESH):
            url = (
                f"{AGMARKNET_BASE}/StateCommodityPrices.aspx"
                f"?stateCode={state_code}&commodityCode={agmarknet_code}"
            )
            response = _fetch_with_retry(client, "GET", url, headers={"User-Agent": USER_AGENT})
            if response is None:
                continue
            try:
                soup = BeautifulSoup(response.text, "html.parser")
            except Exception as exc:  # pragma: no cover - bs4 rarely raises
                log.warning("Agmarknet HTML parse failed for %s/%s: %s", state_code, agmarknet_code, exc)
                continue

            # Agmarknet renders results in HTML tables; locate the price table.
            table = soup.find("table")
            if table is None:
                log.warning("No price table found on Agmarknet for %s/%s", state_code, agmarknet_code)
                continue

            rows = table.find_all("tr")
            for row in rows[1:]:  # skip header
                cells = [c.get_text(strip=True) for c in row.find_all(["td", "th"])]
                if len(cells) < 4:
                    continue
                market_name = cells[0] or None
                district_code = cells[1] if len(cells) > 1 else None
                modal_price = _parse_price(cells[2]) if len(cells) > 2 else None
                price_date = _parse_date(cells[3]) if len(cells) > 3 else date.today()
                min_price = _parse_price(cells[4]) if len(cells) > 4 else None
                max_price = _parse_price(cells[5]) if len(cells) > 5 else None
                _upsert_price(
                    db=db,
                    commodity_id=internal_id,
                    state_code=state_code,
                    district_code=district_code or None,
                    market_code=None,
                    market_name=market_name,
                    modal_price=modal_price,
                    min_price=min_price,
                    max_price=max_price,
                    price_date=price_date or date.today(),
                    price_time=None,
                    source="agmarknet",
                )
                stored += 1
            db.commit()
    log.info("Agmarknet fetch stored %d price records", stored)
    return stored


def fetch_prices() -> dict[str, int]:
    """Fetch prices from e-NAM (primary) with Agmarknet fallback.

    Returns a dict with source names and record counts stored.
    """
    results: dict[str, int] = {"enam": 0, "agmarknet": 0}
    with Session(engine) as db:
        try:
            with httpx.Client(headers={"User-Agent": USER_AGENT}) as client:
                results["enam"] = fetch_enam_prices(client, db)
        except Exception as exc:  # pragma: no cover - network edge cases
            log.exception("e-NAM fetch failed entirely: %s", exc)
        # Fallback to Agmarknet if e-NAM returned nothing.
        if results["enam"] == 0:
            try:
                with httpx.Client(headers={"User-Agent": USER_AGENT}) as client:
                    results["agmarknet"] = fetch_agmarknet_prices(client, db)
            except Exception as exc:  # pragma: no cover - network edge cases
                log.exception("Agmarknet fetch failed entirely: %s", exc)
    total = results["enam"] + results["agmarknet"]
    log.info("Price fetch complete: enam=%d, agmarknet=%d, total=%d", results["enam"], results["agmarknet"], total)
    return results


def latest_price(
    db: Session,
    commodity_id: str,
    state_code: str,
    district_code: str | None = None,
    market_code: str | None = None,
) -> CommodityPrice | None:
    """Return the most recent price row for a commodity/state/district/market."""
    stmt = select(CommodityPrice).where(
        CommodityPrice.commodity_id == commodity_id,
        CommodityPrice.state_code == state_code,
    )
    if district_code is not None:
        stmt = stmt.where(CommodityPrice.district_code == district_code)
    if market_code is not None:
        stmt = stmt.where(CommodityPrice.market_code == market_code)
    stmt = stmt.order_by(CommodityPrice.price_date.desc(), CommodityPrice.fetched_at.desc())
    return db.scalar(stmt.limit(1))
