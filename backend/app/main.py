from collections.abc import Awaitable, Callable
from pathlib import Path

import bcrypt
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import func, select, text

from .limits import limiter
from .accounts import router as account_router
from .auth import DB, Login, Token, issue, require, create_session, update_last_activity, check_idle_timeout
from .config import settings
from .db import Audit, Claim, Role, Status, User
from .evidence import router as evidence_router
from .farmer_info import router as farmer_router
from .scope import vaa_scope, village_keys, villages_for
from .notify import scope_codes
from .mandal import router as mandal_router
from .operations import router as operations_router
from .mao import router as mao_router
from .admin import router as admin_router
from .registry import router as registry_router
from .meta import router as meta_router
from .photos import MAX_BYTES
from .reminders import lifespan
from .scheme_api import router as scheme_router
from .scope import scopes_for
from .prices_api import router as prices_router
from .telegram import router as telegram_router
from .tracking import router as tracking_router
from .vaa import router as vaa_router
from .whatsapp import router

app = FastAPI(lifespan=lifespan, docs_url="/docs", redoc_url="/redoc", openapi_url="/openapi.json")


app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.include_router(account_router)
app.include_router(farmer_router)
app.include_router(scheme_router)


@app.middleware("http")
async def bound_uploads(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    if request.method == "POST" and request.url.path.endswith(
        ("/evidence", "/evidence/live")
    ):
        size = request.headers.get("content-length", "")
        if not size.isdecimal() or len(size) > 10 or int(size) > 6 * MAX_BYTES + 65536:
            return JSONResponse({"detail": "tooLarge"}, status_code=413)
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.web_origin],
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.exception_handler(RequestValidationError)
async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse({"detail": "Invalid request"}, status_code=422)


@app.exception_handler(Exception)
async def failure(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse({"detail": "Internal server error"}, status_code=500)


@app.post("/login")
@limiter.limit("15/minute")
def login(data: Login, request: Request, db: DB) -> Token:
    user = db.scalar(select(User).where(User.username == data.username))
    if not user or not user.active or not bcrypt.checkpw(
        data.password.get_secret_value().encode(), user.password_hash
    ):
        raise HTTPException(401, "Invalid credentials")
    if request.client is None:
        raise HTTPException(400, "Client address required")
    db.add(
        Audit(
            user_id=user.id,
            role=user.role,
            action="login",
            target=str(user.id),
            ip=request.client.host,
        )
    )
    tokens = issue(user, scopes_for(db, user))
    create_session(
        db, user, tokens.refresh_token, request.client.host, None
    )
    update_last_activity(db, user)
    db.commit()
    return tokens


@app.get("/health")
def health(db: DB):
    """Health check: database connectivity and basic status."""
    try:
        db.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception:
        db_status = "error"
    return {"status": "ok" if db_status == "ok" else "degraded", "database": db_status}


@app.get("/claims")
@limiter.limit("30/minute")
def claims(
    request: Request,
    db: DB,
    user: User = Depends(require(Role.farmer, Role.officer, Role.vaa, Role.mao)),
) -> list[dict[str, str]]:
    query = select(Claim.id, Claim.status).where(
        Claim.deleted_at.is_(None), Claim.merged_into.is_(None)
    )
    if user.role == Role.farmer:
        query = query.where(Claim.farmer_id == user.id)
    elif user.role == Role.vaa:
        query = query.where(vaa_scope(db, user, village_keys(db, user.id)))
    elif user.role == Role.mao and "*" not in scope_codes(user):
        query = query.where(Claim.mandal_lgd.in_(scope_codes(user)))
    return [{"id": key, "status": status.value} for key, status in db.execute(query)]


@app.get("/officer/summary")
@limiter.limit("30/minute")
def summary(
    request: Request,
    db: DB,
    user: User = Depends(require(Role.officer)),
) -> dict[Status, int]:
    counts = select(Claim.status, func.count()).group_by(Claim.status)
    if user.role == Role.vaa:
        counts = counts.where(vaa_scope(db, user, village_keys(db, user.id)))
    return dict(db.execute(counts).all())


@app.get("/admin/mandals")
def mandals(db: DB, user: User = Depends(require(Role.admin))) -> dict:
    groups = {}
    unresolved = 0
    unscoped = []

    def group(code):
        return groups.setdefault(code, {"code": code, "maos": [], "vaas": [], "total": 0, "pending": 0})

    officers = db.scalars(select(User).where(
        User.active.is_(True), User.role.in_([Role.mao, Role.vaa])
    ).order_by(User.username))
    for officer in officers:
        codes = scope_codes(officer) - {"", "*"}
        name = officer.name or officer.username
        if not codes or "*" in scope_codes(officer) or (officer.role == Role.vaa and len(codes) != 1):
            unscoped.append(officer.username)
            continue
        for code in codes:
            if officer.role == Role.mao:
                group(code)["maos"].append(name)
            else:
                group(code)["vaas"].append({
                    "name": name,
                    "villages": [v.village for v in villages_for(db, officer.id)],
                })
    for code, status, count in db.execute(
        select(Claim.mandal_lgd, Claim.status, func.count()).group_by(Claim.mandal_lgd, Claim.status)
    ):
        if not code:
            unresolved += count
            continue
        group(code)["total"] += count
        if status == Status.mao_review:
            group(code)["pending"] += count
    return {"mandals": [groups[k] for k in sorted(groups)], "unresolved": unresolved, "unscoped": unscoped}


@app.get("/admin/users")
def accounts(
    db: DB, user: User = Depends(require(Role.admin))
) -> list[dict[str, int | Role]]:
    return [
        {"id": key, "role": role}
        for key, role in db.execute(select(User.id, User.role))
    ]


from .geography import router as geo_router
from .command import router as command_router
from .insurer import router as insurer_router
app.include_router(insurer_router)
app.include_router(command_router)
app.include_router(geo_router)


app.include_router(prices_router)
app.include_router(tracking_router)
app.include_router(vaa_router)
app.include_router(router)
app.include_router(meta_router)
app.include_router(telegram_router)
app.include_router(evidence_router)
app.include_router(mao_router)
app.include_router(mandal_router)
app.include_router(operations_router)
app.include_router(admin_router)
app.include_router(registry_router)
app.mount(
    "/portal",
    StaticFiles(
        directory=Path(__file__).resolve().parents[2] / "web/dist",
        html=True,
        check_dir=False,
    ),
    name="portal",
)

@app.get("/mode")
def mode():
    return {"demo":settings.demo_mode}



@app.get("/test-prices")
def test_prices_page() -> FileResponse:
    """Serve the mandi price test webpage from the same origin as the API."""
    return FileResponse(Path(__file__).resolve().parent.parent / "test_prices.html")
