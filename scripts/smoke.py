import os, sys, subprocess, tempfile, secrets, time, urllib.request
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "eval"))
from common import isolated

with tempfile.TemporaryDirectory() as folder:
    isolated(Path(folder) / "smoke.db")
    os.environ.update(SCHEME_REFRESH="0", DEMO_PASSWORD=secrets.token_hex(18))
    from app.db import Role, engine

    for r in Role:
        os.environ[r.name.upper() + "_PASSWORD"] = os.environ["DEMO_PASSWORD"]
    from seed_demo import seed

    seed()
    engine.dispose()
    import uvicorn, threading

    server = uvicorn.Server(
        uvicorn.Config("app.main:app", host="127.0.0.1", port=8087, log_level="error")
    )
    worker = threading.Thread(target=server.run)
    worker.start()
    try:
        for i in range(120):
            if server.started:
                break
            if not worker.is_alive():
                raise RuntimeError("Demo failed to start")
            time.sleep(0.5)
        else:
            raise RuntimeError("Demo unavailable")
        subprocess.run(["node", "trust-smoke.mjs"], cwd=root / "web", check=True)
    finally:
        server.should_exit = True
        worker.join()
        engine.dispose()
