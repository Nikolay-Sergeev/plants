from app.services.notifications import in_quiet_hours


def test_overnight_quiet_hours_include_start_and_exclude_end():
    assert in_quiet_hours(21, 21, 8)
    assert in_quiet_hours(0, 21, 8)
    assert not in_quiet_hours(8, 21, 8)
    assert not in_quiet_hours(21, 21, 21)
