from collections.abc import Iterator
from secrets import token_urlsafe

import pytest


@pytest.fixture(scope="session", autouse=True)
def isolated_database(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    with pytest.MonkeyPatch.context() as env:
        env.setenv("SCHEME_REFRESH", "0")
        env.setenv("SCHEME_DIALOGUE","0")
        env.delenv("MYSCHEME_API_KEY", raising=False)
        env.delenv("KV_LOCAL_SCHEME_ENV", raising=False)
        env.setenv("DATABASE_PATH", str(tmp_path_factory.mktemp("db") / "test.db"))
        env.setenv("WEB_ORIGIN", "http://localhost:5173")
        env.setenv("JWT_SECRET", token_urlsafe(32))
        env.setenv("REFRESH_TOKEN_SECRET", token_urlsafe(32))
        for role in ("farmer", "officer", "admin", "vaa", "mao"):
            env.setenv(role.upper() + "_PASSWORD", token_urlsafe(24))
        yield
        from app.db import engine

        engine.dispose()


@pytest.fixture(autouse=True)
def reset_tables(isolated_database: None) -> None:
    from app.db import Base, engine

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


@pytest.fixture(autouse=True)
def disable_rate_limits() -> None:
    from app.limits import limiter

    limiter.enabled = False
