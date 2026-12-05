"""Regression tests for NEXUS-MM server browser URLs."""

import pytest

from mm.server import browser_url, main


@pytest.mark.parametrize(
    "host,port,public_port,expected",
    [
        (
            "0.0.0.0",
            8000,
            None,
            "http://127.0.0.1:8000",
        ),
        (
            "127.0.0.1",
            8000,
            None,
            "http://127.0.0.1:8000",
        ),
        (
            "localhost",
            8000,
            None,
            "http://localhost:8000",
        ),
        (
            "0.0.0.0",
            9000,
            None,
            "http://127.0.0.1:9000",
        ),
        (
            "0.0.0.0",
            8000,
            8080,
            "http://127.0.0.1:8080",
        ),
        (
            "127.0.0.1",
            8000,
            9000,
            "http://127.0.0.1:9000",
        ),
        (
            "",
            8000,
            None,
            "http://127.0.0.1:8000",
        ),
    ],
)
def test_browser_url(
    host,
    port,
    public_port,
    expected,
):

    assert browser_url(
        host,
        port,
        public_port,
    ) == expected


@pytest.mark.parametrize(
    "port",
    ["0", "-1", "65536"],
)
def test_invalid_public_port_rejected(port):

    with pytest.raises(SystemExit) as exc:

        main(["--public-port", port])

    assert exc.value.code == 2


@pytest.mark.parametrize(
    "port",
    ["0", "-1", "65536"],
)
def test_invalid_server_port_rejected(port):

    with pytest.raises(SystemExit) as exc:

        main(["--port", port])

    assert exc.value.code == 2