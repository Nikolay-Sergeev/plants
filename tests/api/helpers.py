from datetime import date, timedelta

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def days_ago(n):
    return (date.today() - timedelta(days=n)).isoformat()


def setup_admin(c):
    assert c.post("/api/setup", json={"username": "admin-test", "password": "password-123"}).status_code == 200
