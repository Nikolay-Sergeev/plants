from datetime import date

from app.schedule import task_status


def test_snooze_cannot_shorten_a_winter_interval():
    task = dict(interval_days=7, winter_interval_days=12, cycle_start="2026-12-01",
                last_done="2026-12-01", created_at="2026-11-01", snoozed_until="2026-12-05")
    status = task_status(task, {"months": [12], "multiplier": 2}, date(2026, 12, 6))
    assert status["next_due"] == "2026-12-13"
    assert status["state"] == "upcoming"
    assert not status["snoozed"]
