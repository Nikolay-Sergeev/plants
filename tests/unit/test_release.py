import pytest

from scripts.release import next_version


@pytest.mark.parametrize(("message", "version"), [
    ("feat(backup): verify copies", "0.6.0"),
    ("fix: retry delivery", "0.5.2"),
    ("refactor(ui): split forms", "0.5.2"),
    ("feat(api)!: change schema", "1.0.0"),
    ("fix: change format\n\nBREAKING CHANGE: new format", "1.0.0"),
])
def test_conventional_versions(message, version):
    assert next_version("0.5.1", message) == version


def test_nonconventional_message_rejected():
    with pytest.raises(ValueError):
        next_version("0.5.1", "update")
