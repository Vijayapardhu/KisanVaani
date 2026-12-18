from datetime import date, datetime, timedelta

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .groq import IST


class Daily(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    time: list[date]
    rain_sum: list[float | None]
    temperature_2m_max: list[float | None]
    wind_speed_10m_max: list[float | None]


class Weather(BaseModel):
    days: int = Field(ge=0, le=7)
    rain_mm: float | None
    max_c: float | None
    max_kmh: float | None


def lookup(loss: date, lat: float, lon: float) -> Weather:
    start = loss - timedelta(days=3)
    end = min(loss + timedelta(days=3), datetime.now(IST).date())
    try:
        response = httpx.get(
            "https://archive-api.open-meteo.com/v1/archive",
            timeout=12,
            params={
                "latitude": round(lat, 3),
                "longitude": round(lon, 3),
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "daily": "rain_sum,temperature_2m_max,wind_speed_10m_max",
                "timezone": "Asia/Kolkata",
                "wind_speed_unit": "kmh",
            },
        )
        response.raise_for_status()
        day = Daily.model_validate(response.json()["daily"])
        expected = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        if day.time != expected:
            raise ValueError("Unexpected archive dates")
        rows = list(
            zip(
                day.rain_sum,
                day.temperature_2m_max,
                day.wind_speed_10m_max,
                day.time,
                strict=True,
            )
        )
    except (httpx.HTTPError, ValidationError, ValueError, TypeError, KeyError) as exc:
        from fastapi import HTTPException

        raise HTTPException(503, "weatherError") from exc
    valid = [
        (r, t, w)
        for r, t, w, _ in rows
        if r is not None and t is not None and w is not None
    ]
    if not valid:
        return Weather(days=0, rain_mm=None, max_c=None, max_kmh=None)
    rain, temp, wind = zip(*valid)
    return Weather(
        days=len(valid), rain_mm=round(sum(rain), 2), max_c=max(temp), max_kmh=max(wind)
    )


def mismatch(weather: Weather, damage: str) -> list[str]:
    if weather.days != 7 or weather.rain_mm is None:
        return ["incompleteWeather"]
    if damage == "flood" and weather.rain_mm < 1:
        return ["dryFlood"]
    if damage == "drought" and weather.rain_mm >= 50:
        return ["wetDrought"]
    return []
