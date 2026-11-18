"""Start the local demo before launching a chat client, or reuse its running backend."""
import fcntl
import http.client
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
HOST = "127.0.0.1"
PORT = 8765
SERVICE = "jbrowse-micro-demo"
PROFILE = os.environ.get("JBROWSE_DATASET")
if PROFILE:
    sys.path.insert(0, str(ROOT))
    from jbrowse_demo.dataset import active_dataset
    dataset = active_dataset()
    PORT = dataset.port
    WORK = dataset.directory / "work"


def get_json(path):
    # A direct loopback connection also works on Macs with HTTP_PROXY set.
    connection = http.client.HTTPConnection(HOST, PORT, timeout=2)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError(f"GET {path} returned HTTP {response.status}.")
        return json.loads(response.read())
    finally:
        connection.close()


def backend_health():
    try:
        health = get_json("/health")
    except ConnectionRefusedError:
        return None
    except PermissionError as error:
        raise RuntimeError("Loopback access was denied. Run ./scripts/chat.sh in a terminal on this Mac.") from error
    except (OSError, ValueError, RuntimeError, http.client.HTTPException) as error:
        raise RuntimeError(f"Cannot identify the listener at {HOST}:{PORT}: {error}") from error

    if isinstance(health, dict) and health.get("status") == "ok" and isinstance(health.get("bridge"), bool):
        if health.get("service") == SERVICE:
            expected_path = str(Path(PROFILE).resolve()) if PROFILE else None
            if health.get("dataset_path") != expected_path:
                raise RuntimeError(f"Port {PORT} is serving another dataset. Choose a different port for this import.")
            return health
        # Older copies of this demo only returned status and bridge.
        if not PROFILE and "service" not in health:
            spec = get_json("/openapi.json")
            if (spec.get("info", {}).get("title") == "JBrowse micro demo"
                    and "/bridge/state" in spec.get("paths", {})):
                return health
    raise RuntimeError(f"Another service is listening on {HOST}:{PORT}. The demo needs that port.")


def ensure_backend():
    WORK.mkdir(exist_ok=True)
    # Two terminal windows opened at once must share one listener.
    with (WORK / "backend-start.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        health = backend_health()
        if health is not None:
            print(f"Using the running JBrowse backend at {HOST}:{PORT}.", file=sys.stderr)
            return health

        log_path = WORK / "backend.log"
        with log_path.open("a") as log:
            process = subprocess.Popen(
                [str(ROOT / "scripts/start.sh")], cwd=ROOT,
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        print(f"Starting the JBrowse backend on {HOST}:{PORT} ...", file=sys.stderr)
        deadline = time.monotonic() + 15
        try:
            while time.monotonic() < deadline:
                health = backend_health()
                if health is not None:
                    print(f"JBrowse backend ready. Log: {log_path}", file=sys.stderr)
                    return health
                code = process.poll()
                if code is not None:
                    raise RuntimeError(f"Backend exited with status {code}. See {log_path}.")
                time.sleep(0.2)
            raise RuntimeError(f"Backend did not become ready in 15 seconds. See {log_path}.")
        except BaseException:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
            raise


if __name__ == "__main__":
    try:
        ensure_backend()
    except (OSError, ValueError, RuntimeError, http.client.HTTPException) as error:
        sys.exit(f"JBrowse startup failed: {error}")
