"""Start the local user interface: uv run python -m pii_pseudonymizer"""

import os
import socket
import threading
import time
import webbrowser

import uvicorn

from pii_pseudonymizer.monitoring import init_sentry, without_trace_headers

# Only this machine can reach the app. Not configurable on purpose.
HOST = "127.0.0.1"


def server_config(port: int) -> uvicorn.Config:
    from pii_pseudonymizer.app import create_app

    return uvicorn.Config(
        without_trace_headers(create_app(port=port)),
        host=HOST,
        port=port,
        # An access line holds the path and query of each request: no log of them.
        access_log=False,
        proxy_headers=False,
        server_header=False,
        date_header=False,
        log_level="warning",
    )


def main() -> None:
    init_sentry()
    port = int(os.environ.get("PII_APP_PORT", "8501"))
    with socket.socket() as probe:
        # As uvicorn does: closed connections of a previous run must not block a restart.
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((HOST, port))
        except OSError:
            raise SystemExit(
                f"Port {port} is in use. Close the other app or set PII_APP_PORT."
            ) from None
    server = uvicorn.Server(server_config(port))
    url = f"http://{HOST}:{port}/"

    def open_browser():
        for _ in range(600):
            if server.started:
                webbrowser.open(url)
                return
            time.sleep(0.1)

    threading.Thread(target=open_browser, daemon=True).start()
    print(f"The app runs on {url} (only this laptop can open it). Stop it with Ctrl+C.")
    server.run()


if __name__ == "__main__":
    main()
