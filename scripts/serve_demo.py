"""Launch only on loopback, with fresh temporary storage and process-local secrets."""

import os, secrets, sys, tempfile
from pathlib import Path
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))


def main():
    with tempfile.TemporaryDirectory(prefix="kv-demo-") as folder:
        password = secrets.token_hex(16)
        os.environ.update(
            DEMO_MODE="1",
            SCHEME_REFRESH="0",
            WEB_ORIGIN="http://127.0.0.1:8086",
            JWT_SECRET=secrets.token_hex(32),
            REFRESH_TOKEN_SECRET=secrets.token_hex(32),
            DATABASE_PATH=str(Path(folder) / "demo.db"),
        )
        from app.db import Role, engine
        from seed_demo import seed

        for role in Role:
            os.environ[role.name.upper() + "_PASSWORD"] = password
        try:
            seed()
            print("DEMO http://127.0.0.1:8086/portal/   Password", password, flush=True)
            uvicorn.run("app.main:app", host="127.0.0.1", port=8086)
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
