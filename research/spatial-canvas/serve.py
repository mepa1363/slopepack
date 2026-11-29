"""Start the local prototype servers and stop our child processes together on exit."""

import os
import signal
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    servers = []
    try:
        for package, port in (("map", 4178), ("editor", 4177), ("hybrid", 4367)):
            servers.append(
                subprocess.Popen(
                    [
                        "npm",
                        "run",
                        "dev",
                        "--",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(port),
                        "--strictPort",
                    ],
                    cwd=ROOT / package,
                    start_new_session=True,
                )
            )
        while all(server.poll() is None for server in servers):
            time.sleep(0.25)
        return next((server.returncode for server in servers if server.returncode is not None), 1)
    except KeyboardInterrupt:
        return 0
    finally:
        for server in servers:
            if server.poll() is None:
                os.killpg(server.pid, signal.SIGTERM)
        for server in servers:
            server.wait(timeout=10)


if __name__ == "__main__":
    raise SystemExit(main())
