import pytest

from .helpers import PORT, start_server


@pytest.fixture(scope="module")
def app_url(tmp_path_factory):
    proc, url = start_server(tmp_path_factory.mktemp("browser"), PORT)
    try:
        yield url
    finally:
        proc.terminate()
        proc.wait(timeout=5)
