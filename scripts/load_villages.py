import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from sqlalchemy.orm import Session
from app.db import Base, engine, migrate
from app.geography import load

if __name__ == "__main__":
    Base.metadata.create_all(engine)
    migrate()
    with Session(engine) as db:
        load(db)
        db.commit()
