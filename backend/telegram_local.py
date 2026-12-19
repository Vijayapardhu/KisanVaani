"""Run just the Telegram webhook alongside the existing local server on 8000."""

import os
from pathlib import Path

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    load_dotenv(root / ".env")
    db_path = root / "local.db"
    if not db_path.is_file():
        raise SystemExit("Start the main local backend first.")
    os.environ["DATABASE_PATH"] = str(db_path)
    os.environ["KV_LOCAL_SCHEME_ENV"] = str(root / ".env")
    from app.db import Base, engine, migrate
    from app.telegram import router

    Base.metadata.create_all(engine)
    migrate()
    # Leave media, portal links and all scheduled jobs with the main backend.
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.include_router(router)
    uvicorn.run(app, host="127.0.0.1", port=8011, access_log=False)


if __name__ == "__main__":
    main()
