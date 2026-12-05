"""Local HTTP server for the eight-strategy NEXUS-MM arena."""

from __future__ import annotations

import argparse
import json

from http.server import (
    BaseHTTPRequestHandler,
    ThreadingHTTPServer,
)

from pathlib import Path
from urllib.parse import urlsplit

from mm.arena import ArenaConfig
from mm.fusion_benchmark import FusionArena, LABELS


WEB_DIR = Path(__file__).resolve().parent / "web"

MAX_BODY_SIZE = 8192

STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": (
        "index.html",
        "text/html; charset=utf-8",
    ),
    "/style.css": (
        "style.css",
        "text/css; charset=utf-8",
    ),
    "/app.js": (
        "app.js",
        "application/javascript; charset=utf-8",
    ),
}


class ArenaHTTPServer(ThreadingHTTPServer):

    daemon_threads = True

    def __init__(self, address, arena):

        self.arena = arena

        super().__init__(
            address,
            ArenaRequestHandler,
        )


class ArenaRequestHandler(BaseHTTPRequestHandler):

    server_version = "NEXUS-MM/1.0"

    def setup(self):

        super().setup()

        self.connection.settimeout(15)

    def _send(self, status, content, content_type):

        self.send_response(status)

        self.send_header(
            "Content-Type",
            content_type,
        )

        self.send_header(
            "Content-Length",
            str(len(content)),
        )

        self.send_header(
            "Cache-Control",
            "no-store",
        )

        self.send_header(
            "X-Content-Type-Options",
            "nosniff",
        )

        self.send_header(
            "X-Frame-Options",
            "DENY",
        )

        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self'; "
            "connect-src 'self'; "
            "img-src 'self' data:; "
            "object-src 'none'; "
            "frame-ancestors 'none'; "
            "base-uri 'none'",
        )

        self.end_headers()

        self.wfile.write(content)

    def _json(self, status, payload):

        content = json.dumps(
            payload,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")

        self._send(
            status,
            content,
            "application/json; charset=utf-8",
        )

    def _error(self, status, message):

        self._json(
            status,
            {
                "ok": False,
                "error": message,
            },
        )

    def _read_json(self):

        content_type = self.headers.get(
            "Content-Type",
            "",
        )

        if (
            content_type.split(";")[0]
            .strip()
            .lower()
            != "application/json"
        ):
            raise ValueError(
                "Content-Type must be application/json"
            )

        if self.headers.get("Transfer-Encoding"):

            raise ValueError(
                "Transfer-Encoding is not supported"
            )

        raw_length = self.headers.get(
            "Content-Length",
            "0",
        )

        try:

            length = int(raw_length)

        except ValueError:

            raise ValueError(
                "Invalid Content-Length"
            ) from None

        if not 0 < length <= MAX_BODY_SIZE:

            raise ValueError(
                "Invalid request body size"
            )

        raw = self.rfile.read(length)

        if len(raw) != length:

            raise ValueError(
                "Incomplete request body"
            )

        try:

            payload = json.loads(
                raw.decode("utf-8")
            )

        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
        ):

            raise ValueError(
                "Invalid JSON request"
            ) from None

        if not isinstance(payload, dict):

            raise ValueError(
                "JSON body must be an object"
            )

        return payload

    @staticmethod
    def _check_fields(payload, allowed):

        unexpected = set(payload) - set(allowed)

        if unexpected:

            raise ValueError(
                "Unexpected fields: "
                + ", ".join(sorted(unexpected))
            )

    def do_GET(self):

        path = urlsplit(self.path).path

        if path == "/api/health":

            state = self.server.arena.state()

            self._json(
                200,
                {
                    "ok": True,
                    "engine": "NEXUS-MM",
                    "simulation_only": True,
                    "flagship": "nexus_fusion",
                    "strategy_count": len(
                        state["traders"]
                    ),
                    "strategies": list(
                        state["traders"]
                    ),
                },
            )

            return

        if path == "/api/state":

            self._json(
                200,
                self.server.arena.state(),
            )

            return

        if path in STATIC_FILES:

            filename, content_type = STATIC_FILES[path]

            file_path = WEB_DIR / filename

            if not file_path.is_file():

                self._error(
                    404,
                    "Dashboard file not found",
                )

                return

            self._send(
                200,
                file_path.read_bytes(),
                content_type,
            )

            return

        self._error(
            404,
            "Endpoint not found",
        )

    def do_POST(self):

        path = urlsplit(self.path).path

        routes = {
            "/api/step",
            "/api/attack",
            "/api/reset",
            "/api/stop",
        }

        if path not in routes:

            self._error(
                404,
                "Endpoint not found",
            )

            return

        try:

            payload = self._read_json()

            arena = self.server.arena

            if path == "/api/step":

                self._check_fields(
                    payload,
                    {"count"},
                )

                state = arena.advance(
                    payload.get("count", 1)
                )

            elif path == "/api/attack":

                self._check_fields(
                    payload,
                    {"attack", "duration"},
                )

                attack = payload.get("attack")

                if not isinstance(attack, str):

                    raise ValueError(
                        "attack must be a string"
                    )

                state = arena.inject_attack(
                    attack,
                    payload.get("duration", 250),
                )

            elif path == "/api/reset":

                self._check_fields(
                    payload,
                    {"seed"},
                )

                seed = payload.get("seed")

                if seed is not None:

                    if (
                        type(seed) is not int
                        or not -(2**53 - 1)
                        <= seed
                        <= 2**53 - 1
                    ):

                        raise ValueError(
                            "Invalid integer seed"
                        )

                state = arena.reset(seed)

            else:

                self._check_fields(
                    payload,
                    set(),
                )

                state = arena.emergency_stop()

            self._json(200, state)

        except ValueError as exc:

            self._error(
                400,
                str(exc),
            )

        except RuntimeError as exc:

            self._error(
                409,
                str(exc),
            )

        except Exception as exc:

            self.log_error(
                "Arena request failed: %r",
                exc,
            )

            self._error(
                500,
                "Internal arena error",
            )


def browser_url(host, port, public_port=None):
    """Return a usable local browser URL for the server."""

    browser_host = (
        "127.0.0.1"
        if host in ("0.0.0.0", "")
        else host
    )

    browser_port = (
        port
        if public_port is None
        else public_port
    )

    return f"http://{browser_host}:{browser_port}"


def main(argv=None):

    parser = argparse.ArgumentParser(
        description=(
            "NEXUS-MM Adversarial Trading Arena"
        )
    )

    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Server listening address",
    )

    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Server listening port",
    )

    parser.add_argument(
        "--public-port",
        type=int,
        default=None,
        help=(
            "Optional host-side port used in displayed "
            "browser URLs for Docker port mappings"
        ),
    )

    parser.add_argument(
        "--seed",
        type=int,
        default=42,
    )

    args = parser.parse_args(argv)

    if not 1 <= args.port <= 65535:

        parser.error(
            "port must be between 1 and 65535"
        )

    if (
        args.public_port is not None
        and not 1 <= args.public_port <= 65535
    ):

        parser.error(
            "public-port must be between 1 and 65535"
        )

    if not -(2**53 - 1) <= args.seed <= 2**53 - 1:

        parser.error(
            "seed must be a JavaScript-safe integer"
        )

    arena = FusionArena(
        ArenaConfig(seed=args.seed)
    )

    server = ArenaHTTPServer(
        (args.host, args.port),
        arena,
    )

    state = arena.state()

    dashboard_url = browser_url(
        args.host,
        args.port,
        args.public_port,
    )

    print("=" * 72)
    print("NEXUS-MM ADVERSARIAL TRADING ARENA")
    print("=" * 72)

    print(f"Dashboard: {dashboard_url}")

    print(
        f"Health API: {dashboard_url}/api/health"
    )

    print(
        f"Server binding: "
        f"{args.host or '0.0.0.0'}:{args.port}"
    )

    print(f"Market seed: {args.seed}")

    print(
        f"Active strategies: "
        f"{len(state['traders'])}"
    )

    print("-" * 72)

    for index, name in enumerate(
        state["traders"],
        start=1,
    ):

        label = LABELS.get(name, name)

        if name == "nexus_fusion":

            label += " - Adversarial Flagship"

        elif name == "nexus_hybrid":

            label += " - Directional Alternative"

        print(f"{index}. {label}")

    print("-" * 72)

    print("Mode: Synthetic market simulation")
    print("All strategies receive identical market events.")
    print("No real orders are submitted.")
    print("Press Ctrl+C to stop the server.")
    print("=" * 72)

    try:

        server.serve_forever()

    except KeyboardInterrupt:

        print("\nStopping arena server...")

    finally:

        server.server_close()

    return 0


if __name__ == "__main__":

    raise SystemExit(main())