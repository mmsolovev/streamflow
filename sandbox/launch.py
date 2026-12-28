"""Local Windows supervisor. No project imports or dotenv in this process."""
import argparse
import contextlib
import hashlib
import http.client
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(os.environ.get("LOCALAPPDATA", Path.home())).resolve() / "StreamflowSandbox" / hashlib.sha256(
    str(ROOT).encode()
).hexdigest()[:12]
PG_PORT, API_PORT, WEB_PORT = 15439, 18091, 15174
MODULES = ("alembic", "backend", "commands", "config", "core", "database",
           "pipeline", "runtime", "services", "telegram", "utils", "sandbox")


def clean_env():
    allowed = ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATH", "PATHEXT", "TEMP", "TMP",
               "LOCALAPPDATA", "APPDATA", "USERPROFILE", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS")
    return {**{k: os.environ[k] for k in allowed if k in os.environ},
            "PYTHON_DOTENV_DISABLED": "1", "PYTHONUTF8": "1", "TELEGRAM_ENABLED": "false"}


def pg_bin(explicit):
    if explicit:
        return Path(explicit).resolve()
    if (HOME / "bin.txt").exists():
        return Path((HOME / "bin.txt").read_text(encoding="utf8"))
    for version in ("18", "17", "16"):
        folder = Path(os.environ["ProgramFiles"]) / "PostgreSQL" / version / "bin"
        if (folder / "pg_ctl.exe").is_file():
            return folder
    raise SystemExit("Specify -PgBin pointing to PostgreSQL bin.")


def check_port(port):
    with socket.socket() as sock:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind(("127.0.0.1", port))


@contextlib.contextmanager
def postgres(folder):
    data = HOME / "pgdata"
    password = HOME / "password"
    env = clean_env()

    def run(tool, *args):
        subprocess.run([folder / (tool + ".exe"), *args], cwd=HOME, env=env, check=True)

    if not data.exists():
        password.write_text(secrets.token_hex(32), encoding="ascii")
        run("initdb", "-D", data, "-U", "sf_sandbox", "--auth=scram-sha-256",
            "--pwfile=" + str(password), "--no-locale", "-E", "UTF8")
        (HOME / "bin.txt").write_text(str(folder), encoding="utf8")
    if data.resolve() != data or not password.is_file() or not (HOME / "bin.txt").is_file():
        raise RuntimeError("Unrecognized Sandbox cluster")
    log_path = HOME / "postgres.log"
    # Running postgres directly avoids pg_ctl starting it under a second
    # restricted Windows token. Keep the process group separate from Ctrl+C.
    with log_path.open("ab") as log:
        server = subprocess.Popen(
            [folder / "postgres.exe", "-D", data, "-h", "127.0.0.1", "-p", str(PG_PORT),
             "-c", "max_connections=32"],
            cwd=HOME, env=env, stdout=log, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if server.poll() is not None:
                raise RuntimeError(f"Sandbox PostgreSQL exited with code {server.returncode}. See {log_path}")
            ready = subprocess.run(
                [folder / "pg_isready.exe", "-h", "127.0.0.1", "-p", str(PG_PORT), "-q", "-t", "1"],
                cwd=HOME, env=env,
            )
            if ready.returncode == 0:
                break
            time.sleep(0.25)
        else:
            raise RuntimeError(f"Sandbox PostgreSQL did not become ready. See {log_path}")
        yield password.read_text(encoding="ascii").strip()
    finally:
        if server.poll() is None:
            run("pg_ctl", "-D", data, "-w", "-m", "fast", "stop")
            server.wait(timeout=10)


def sources():
    # Never copy config files, real storage, credentials or .env into the worker.
    return {p.relative_to(ROOT): p.stat().st_mtime_ns
            for name in MODULES for p in (ROOT / name).rglob("*.py")
            if not p.is_symlink() and p.resolve().is_relative_to(ROOT) and "__pycache__" not in p.parts
            } | {Path("alembic.ini"): (ROOT / "alembic.ini").stat().st_mtime_ns}


def sync(work, old, new):
    for path in old.keys() - new.keys():
        (work / path).unlink(missing_ok=True)
    for path, version in new.items():
        if old.get(path) != version:
            (work / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / path, work / path)


def finish(child):
    if child and child.poll() is None:
        child.terminate()
        child.wait(timeout=10)


def wait_for_proxy(api, web):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        if api.poll() is not None or web.poll() is not None:
            raise RuntimeError("Sandbox failed to start")
        if (HOME / "stop").exists():
            return False
        # Avoid logging proxy errors while FastAPI is still importing routers.
        try:
            with socket.create_connection(("127.0.0.1", API_PORT), timeout=0.4):
                pass
        except OSError:
            time.sleep(0.3)
            continue
        conn = http.client.HTTPConnection("127.0.0.1", WEB_PORT, timeout=1)
        try:
            conn.request("GET", "/api/sandbox/revision")
            if conn.getresponse().status == 200:
                return True
        except (OSError, http.client.HTTPException):
            pass
        finally:
            conn.close()
        time.sleep(0.35)
    raise RuntimeError("Sandbox API did not become ready")


def supervise(args, work, password, node):
    profile = "empty" if args.empty else "large" if args.large else "demo"
    pointer = HOME / (profile + ".txt")
    fresh = args.reset or not pointer.exists()
    db = "sandbox_" + secrets.token_hex(8) if fresh else pointer.read_text(encoding="ascii")
    storage = HOME / db
    if not db.startswith("sandbox_") or len(db) != 24 or not db[8:].isalnum():
        raise RuntimeError("Invalid sandbox profile")
    storage.mkdir(exist_ok=True)
    (work / "storage").mkdir()
    (work / "storage/info.json").write_text(
        '{"стример": "SandboxStreamer — тестовый канал", "комп": "Демонстрационная конфигурация"}',
        encoding="utf8",
    )
    token = secrets.token_hex(32)
    env = dict(clean_env(), SANDBOX_KEY=token, SANDBOX_PROFILE=profile,
               SANDBOX_DATA=str(HOME / "pgdata"), OWNER_TWITCH_LOGIN="sandboxowner",
               OWNER_TWITCH_USER_ID="990000001", TELEGRAM_CHANNEL_ID="-1000000000001",
               TWITCH_CHANNEL="sandboxstreamer", RECOMMENDATIONS_STREAMER_DISPLAY_NAME="SandboxStreamer",
               DATABASE_URL=f"postgresql+asyncpg://sf_sandbox:{password}@127.0.0.1:{PG_PORT}/{db}",
               BACKEND_COOKIE_NAME="sf_sandbox_session", BACKEND_CSRF_COOKIE_NAME="sf_sandbox_csrf",
               MEDIA_STORAGE_DIR=str(storage / "media"), BOT_LOG_FILE=str(storage / "sandbox.log"),
               RECOMMENDATIONS_STREAMER_LOGIN="sandboxstreamer", SHEETS_STREAMER_ID="2")
    # Launch the interpreter directly so stopping the worker also releases its port
    # on Windows (venv python.exe is a forwarding process).
    python = [sys._base_executable, "-I", "-B", "-c",
              f"import site,runpy;site.addsitedir({str(Path(sys.prefix) / 'Lib/site-packages')!r});"
              "runpy.run_path('sandbox/worker.py',run_name='__main__')"]
    seen = sources()
    sync(work, {}, seen)
    subprocess.run([*python, "create" if fresh else "upgrade"], cwd=work, env=env, check=True)
    if fresh:
        temp = pointer.with_suffix(".tmp")
        temp.write_text(db, encoding="ascii")
        temp.replace(pointer)
    migration_failed = False
    api = web = None
    try:
        api = subprocess.Popen([*python, "serve"], cwd=work, env=env)
        web = subprocess.Popen([node, "node_modules/vite/bin/vite.js", "--mode", "sandbox",
                                "--host", "127.0.0.1", "--port", str(WEB_PORT), "--strictPort"],
                               cwd=ROOT / "frontend", env=dict(clean_env(), SANDBOX_KEY=token))
        if not wait_for_proxy(api, web):
            return
        print(f"Sandbox [{profile}] http://127.0.0.1:{WEB_PORT}  |  Ctrl+C or .\\dev.ps1 -Stop", flush=True)
        print(f"Dashboard: http://127.0.0.1:{WEB_PORT}/dev", flush=True)
        while not (HOME / "stop").exists():
            if web.poll() is not None:
                raise RuntimeError("Vite stopped")
            if api and api.poll() is not None:
                print("API stopped. Save a Python file to retry.", flush=True)
                api = None
            current = sources()
            if current != seen:
                finish(api)
                api = None
                schema = {path for path in current.keys() | seen.keys()
                          if path.parts[0] in ("alembic", "alembic.ini") and current.get(path) != seen.get(path)}
                sync(work, seen, current)
                seen = current
                if schema or migration_failed:
                    migration_failed = subprocess.run([*python, "upgrade"], cwd=work, env=env).returncode != 0
                if not migration_failed:
                    api = subprocess.Popen([*python, "serve"], cwd=work, env=env)
            time.sleep(0.8)
    finally:
        finish(web)
        finish(api)


def main():
    import msvcrt

    parser = argparse.ArgumentParser()
    parser.add_argument("--pg-bin")
    for flag in ("empty", "large", "reset", "stop"):
        parser.add_argument("--" + flag, action="store_true")
    args = parser.parse_args()
    HOME.mkdir(parents=True, exist_ok=True)
    with (HOME / "lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            if not args.stop:
                raise SystemExit("Sandbox already running. Use .\\dev.ps1 -Stop first.")
            (HOME / "stop").touch()
            for _ in range(120):
                time.sleep(0.5)
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    return
                except OSError:
                    continue
            raise SystemExit("Sandbox is still stopping")
        if args.stop:
            print("Sandbox is not running")
            return
        (HOME / "stop").unlink(missing_ok=True)
        node = shutil.which("node")
        if not node:
            bundled = Path(os.environ["LOCALAPPDATA"]) / "JetBrains"
            node = next(bundled.glob("PyCharm*/acp-agents/.runtimes/air/node/*/node.exe"), None)
        if not node or not (ROOT / "frontend/node_modules/vite/bin/vite.js").is_file():
            raise SystemExit("Install Node and frontend dependencies first")
        for port in (PG_PORT, API_PORT, WEB_PORT):
            check_port(port)
        print("Sandbox files:", HOME, flush=True)
        with tempfile.TemporaryDirectory(dir=HOME) as temp, postgres(pg_bin(args.pg_bin)) as password:
            supervise(args, Path(temp), password, node)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
