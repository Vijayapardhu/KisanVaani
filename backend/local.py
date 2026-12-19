from pathlib import Path

import uvicorn
from dotenv import load_dotenv
import os


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    load_dotenv(root / ".env")
    os.environ["KV_LOCAL_SCHEME_ENV"] = str(root / ".env")
    os.environ["DATABASE_PATH"] = str(root / "local.db")
    from app.seed import seed
    seed(local_demo=True)
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, access_log=False)


if __name__ == "__main__":
    main()
