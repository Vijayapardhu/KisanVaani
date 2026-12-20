from fastapi import Request
from sqlalchemy.orm import Session


def test_calendar_alerts_and_audit():
    from app import admin
    from app.db import Audit, Role, User, engine

    request = Request({"type": "http", "client": ("127.0.0.1", 8080)})
    with Session(engine) as db:
        user = User(username="calendar-admin", role=Role.admin, password_hash=b"x")
        farmer = User(username="reader", role=Role.farmer, password_hash=b"x")
        db.add_all([user, farmer])
        db.flush()
        crop = admin.CropCalendarIn(crop="rice", planting_start="2026-06-01")
        saved = admin.create_crop_calendar(crop, request, db, user)
        assert admin.list_crop_calendar(db, user) == [saved]
        holiday = admin.HolidayCalendarIn(holiday_name="Test", holiday_date="2026-01-01")
        saved_day = admin.create_holiday_calendar(holiday, request, db, user)
        assert admin.list_holiday_calendar(db, user) == [saved_day]
        alert = admin.WeatherAlertIn(
            alert_type="flood", severity="high", message="Test alert",
            effective_from="2020-01-01T00:00:00", district="East",
        )
        saved_alert = admin.create_weather_alert(alert, request, db, user)
        assert admin.list_weather_alerts(db, user) == [saved_alert]
        assert admin.farmer_weather_alerts(db, farmer, None) == [saved_alert]
        assert admin.farmer_weather_alerts(db, farmer, "West") == []
        assert db.query(Audit).count() == 3
