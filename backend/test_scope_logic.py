r"""Focused tests for scope helpers (backend/app/scope.py).

These exercise logic that had no direct test coverage.
Run: .venv\Scripts\python -m pytest backend/test_scope_logic.py -q
"""

from __future__ import annotations

from sqlalchemy.orm import Session


def _user(db: Session, role: str, username: str, scope: str):
    from app.db import Role, User

    u = User(username=username, role=role, password_hash=b"x", scope_codes=scope)
    db.add(u)
    db.flush()
    return u


def _village(db: Session, user, key: str, name: str, active: bool = True) -> None:
    from app.db import VaaVillage

    db.add(
        VaaVillage(
            user_id=user.id,
            village=name,
            village_key=key,
            active=active,
        )
    )


def test_scope_codes_and_villages() -> None:
    from app.db import Role, engine
    from app.scope import scopes_for, village_keys, villages_for

    with Session(engine) as db:
        vaa = _user(db, Role.vaa, "vaa_scope", '["M1", "M2"]')
        _village(db, vaa, "rampur", "Rampur")
        _village(db, vaa, "kothur", "Kothur", active=False)
        db.commit()
        keys = village_keys(db, vaa.id)
        assert keys == {"rampur"}
        assert scopes_for(db, vaa) == ["Rampur"]
        farmer = _user(db, Role.farmer, "farmer_scope", "[]")
        assert scopes_for(db, farmer) == []


def test_village_routes_ambiguous_and_routed() -> None:
    from app.db import Role, engine
    from app.scope import village_routes

    with Session(engine) as db:
        vaa1 = _user(db, Role.vaa, "vaa_route1", '["M1"]')
        vaa2 = _user(db, Role.vaa, "vaa_route2", '["M1"]')
        vaa3 = _user(db, Role.vaa, "vaa_route3", '["M2"]')
        _village(db, vaa1, "rampur", "Rampur")
        _village(db, vaa2, "rampur", "Rampur")
        _village(db, vaa3, "kothur", "Kothur")
        db.commit()
        routes = village_routes(db, {"rampur", "kothur"})
        assert routes["rampur"][0] == "M1"
        assert set(routes["rampur"][1]) == {vaa1.id, vaa2.id}
        assert routes["kothur"][0] == "M2"
        assert routes["kothur"][1] == [vaa3.id]


def test_scopes_for_uses_active_villages_only() -> None:
    from app.db import Role, engine
    from app.scope import scopes_for, village_keys

    with Session(engine) as db:
        vaa = _user(db, Role.vaa, "vaa_active", '["M1"]')
        _village(db, vaa, "rampur", "Rampur", active=False)
        db.commit()
        assert scopes_for(db, vaa) == []
        assert village_keys(db, vaa.id) == set()
