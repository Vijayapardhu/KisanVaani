"""Advisory Sentinel-2 checks. Limit scene lookup and raster I/O to one worker."""

import json
import sys
import subprocess
from datetime import date, timedelta
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sentinel")


def evaluate(day, search, sample):
    try:
        scenes = list(search())

        def clear(options):
            for key, stamp in options:
                index = sample(key)
                if index is not None:
                    return key, stamp.isoformat(), index

        before = clear(
            sorted(
                [(k, d) for k, d in scenes if day - timedelta(days=20) <= d < day],
                key=lambda p: p[1],
                reverse=True,
            )
        )
        after = clear(
            sorted(
                [(k, d) for k, d in scenes if day < d <= day + timedelta(days=15)],
                key=lambda p: p[1],
            )
        )
        status = "no_clear_scene"
        if before and after:
            status = (
                "consistent"
                if before[2] - after[2] >= 0.15 - 1e-10
                else "not_consistent"
            )
        return dict(
            result=status,
            before=before and before[1],
            after=after and after[1],
            scenes=json.dumps([before, after]),
        )
    except Exception:
        return dict(result="unavailable", scenes="[]")


def remote(day, lon, lat):
    from pystac_client import Client
    from planetary_computer import sign
    import rasterio
    from rasterio.warp import transform
    from rasterio.windows import Window
    from urllib.parse import urlparse

    items = {}

    def search():
        client = Client.open(
            "https://planetarycomputer.microsoft.com/api/stac/v1", timeout=8
        )
        query = client.search(
            collections=["sentinel-2-l2a"],
            intersects={"type": "Point", "coordinates": [lon, lat]},
            datetime=f"{day - timedelta(days=20)}/{day + timedelta(days=15)}",
            query={"eo:cloud_cover": {"lt": 40}},
        )
        for item in query.items():
            items[item.id] = item
            yield item.id, item.datetime.date()

    def sample(key):
        def band(name):
            url = items[key].assets[name].href
            parsed = urlparse(url)
            if parsed.scheme != "https" or not (parsed.hostname or "").endswith(
                ".blob.core.windows.net"
            ):
                raise ValueError("unexpected asset")
            with rasterio.open(sign(url)) as src:
                x, y = transform("EPSG:4326", src.crs, [lon], [lat])
                row, col = src.index(x[0], y[0])
                if name == "SCL":
                    return int(src.read(1, window=Window(col, row, 1, 1))[0, 0])
                return src.read(
                    1, window=Window(col - 1, row - 1, 3, 3), masked=True
                ).astype("float64")

        with rasterio.Env(
            GDAL_HTTP_TIMEOUT="8",
            GDAL_HTTP_CONNECTTIMEOUT="5",
            GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
        ):
            if band("SCL") not in (4, 5, 6, 7):
                return None
            red, nir = band("B04"), band("B08")
            ratios = (nir - red) / (nir + red)
            return float(ratios.mean()) if ratios.count() else None

    return evaluate(day, search, sample)


def fetch(day, lon, lat):
    # Bound the whole task including asset signing and GDAL retries.
    try:
        run = subprocess.run(
            [sys.executable, str(Path(__file__).resolve())],
            input=json.dumps([day.isoformat(), lon, lat]),
            text=True,
            capture_output=True,
            timeout=60,
            check=True,
        )
        return json.loads(run.stdout)
    except (ValueError, subprocess.SubprocessError, OSError):
        return dict(result="unavailable", scenes="[]")


def check(cid):
    from sqlalchemy import select, delete
    from sqlalchemy.orm import Session
    from statistics import mean
    from .db import Claim, Evidence, ClaimFlag, SatelliteCheck, engine

    with Session(engine) as db:

        def photos():
            return db.scalars(
                select(Evidence).where(Evidence.claim_id == cid).order_by(Evidence.id)
            ).all()

        points = photos()
        if not points:
            return
        ids = [p.id for p in points]
        day = db.get_one(Claim, cid).loss_date
        lon, lat = [
            mean(getattr(p, k) for p in points) for k in ("longitude", "latitude")
        ]
        db.close()
        result = fetch(day, lon, lat)
        if ids != [p.id for p in photos()]:
            return
        db.merge(
            SatelliteCheck(claim_id=cid, **{"before": None, "after": None, **result})
        )
        db.execute(
            delete(ClaimFlag).where(
                ClaimFlag.claim_id == cid, ClaimFlag.flag_type == "satellite_no_drop"
            )
        )
        if result["result"] == "not_consistent":
            db.add(
                ClaimFlag(
                    claim_id=cid, flag_type="satellite_no_drop", value=result["result"]
                )
            )
        db.commit()


def detail(db, cid):
    from .db import SatelliteCheck

    r = db.get(SatelliteCheck, cid)
    if r:
        return dict(result=r.result, before=r.before, after=r.after)


if __name__ == "__main__":
    stamp, lon, lat = json.load(sys.stdin)
    print(json.dumps(remote(date.fromisoformat(stamp), lon, lat)))
