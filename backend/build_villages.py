"""Build the offline place-name index from GeoNames India (CC BY)."""

import gzip
import io
import zipfile
from pathlib import Path

import httpx
from place_labels import labels


def build(archive_path=None):
    if not archive_path:
        response = httpx.get(
            "https://download.geonames.org/export/dump/IN.zip", timeout=75
        )
        response.raise_for_status()
        archive_path = io.BytesIO(response.content)
    rows = {}
    with (
        zipfile.ZipFile(archive_path) as archive,
        archive.open("IN.txt") as data,
    ):
        for raw in data:
            parts = raw.decode("utf8").split("\t")
            if parts[6] != "P" or parts[7] in ("PPLH", "PPLQ", "PPLW", "PPLX"):
                continue
            name = parts[2] or parts[1]
            if not name.isprintable() or not 1 <= len(name) <= 60:
                continue
            key = (round(float(parts[4]) * 10000), round(float(parts[5]) * 10000), name)
            rows[key] = labels(name, parts[1], parts[3].split(","))
    if len(rows) < 50000:
        raise ValueError("Incomplete India index")
    path = Path(__file__).parent / "app" / "india_places.tsv.gz"
    label_path = path.with_name("india_labels.tsv.gz")
    with (
        gzip.GzipFile(filename=str(path), mode="wb", mtime=0) as dest,
        gzip.GzipFile(filename=str(label_path), mode="wb", mtime=0) as local,
    ):
        for lat, lon, name in sorted(rows):
            dest.write(f"{lat}\t{lon}\t{name}\n".encode())
            te, hi = rows[lat, lon, name]
            local.write(f"{te}\t{hi}\n".encode())
    print(len(rows), path.stat().st_size)


if __name__ == "__main__":
    build()
