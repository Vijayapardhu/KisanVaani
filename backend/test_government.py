from datetime import UTC, datetime, timedelta


def test_daily_guides(monkeypatch, tmp_path):
    from app import government, schemes

    monkeypatch.setattr(government, "CACHE", tmp_path / "guides.json")
    monkeypatch.setattr(government, "SOURCES", {"ts": government.SOURCES["ts"]})
    calls = []

    def fetch(*args):
        calls.append(True)
        if len(calls) > 1:
            raise TimeoutError
        return "Rythu Bharosa amount of ₹7,000 per acre per season, totalling ₹14,000 per acre annually"

    monkeypatch.setattr(government, "public_text", fetch)
    government.refresh(force=True)
    government.refresh()
    assert len(calls) == 1
    assert "🔄" in str(schemes.scheme_menu("Telangana", "te"))
    assert "7,000" in schemes.guide_page("Telangana", "hi", "ts", "benefits")[0]
    sections = schemes.scheme_data("Telangana", "en", "ts")["sections"]
    assert sections["benefits"]["mode"] == "government"
    assert any(section["mode"] == "saved_guide" for section in sections.values())
    cache = government.refresh(force=True)
    assert government.lookup("ts", "te")["benefits"]["mode"] == "previous"
    cache["entries"]["ts"]["checked_at"] = (datetime.now(UTC) - timedelta(days=8)).isoformat()
    assert not government.lookup("ts", "en", cache)
