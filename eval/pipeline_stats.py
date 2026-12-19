from common import isolated, save
import os, sys, secrets, tempfile
from pathlib import Path
from sqlalchemy.orm import Session

with tempfile.TemporaryDirectory() as folder:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(folder) / "demo.db"
    if len(sys.argv) > 1 and not path.is_file():
        raise SystemExit("Missing DEMO database")
    isolated(path)
    from app.db import Claim, Role, engine, DemoRecord
    from app.command import stages
    from seed_demo import seed

    if len(sys.argv) == 1:
        for r in Role:
            os.environ[r.name.upper() + "_PASSWORD"] = secrets.token_hex(16)
        seed()
    with Session(engine) as db:
        claims = db.query(Claim).all()
        if not claims or not all(db.get(DemoRecord, c.id) for c in claims):
            raise SystemExit("DEMO only")
        results = stages(db, claims)
        save(
            "pipeline",
            dict(dataset="DEMO generated transition times", **results),
            results["funnel"],
            "Claims reaching each stage",
        )
    engine.dispose()
