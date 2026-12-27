"""Exercise migrations, API and Caddy in a disposable Compose project."""
import argparse
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def prepare(directory: Path):
    # Build from an allowlist. Never give Compose the developer's .env or storage.
    for name in ("Dockerfile", ".dockerignore", "requirements.txt", "alembic.ini", "bot.py",
                 "docker-compose.yml", "tests/compose.ci.yml"):
        shutil.copyfile(ROOT / name, directory / Path(name).name)
    for package in ("alembic", "backend", "commands", "config", "core", "database",
                    "pipeline", "runtime", "services", "telegram", "utils"):
        for source in (ROOT / package).rglob("*.py"):
            destination = directory / source.relative_to(ROOT)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
    frontend = directory / "frontend"
    frontend.mkdir()
    for name in ("Caddyfile", "Dockerfile", "package.json", "package-lock.json",
                 "index.html", "vite.config.ts", "playwright.config.ts", "tsconfig.json",
                 "tsconfig.app.json", "tsconfig.node.json", "tsconfig.e2e.json"):
        shutil.copyfile(ROOT / "frontend" / name, frontend / name)
    for name in ("src", "public", "e2e"):
        shutil.copytree(ROOT / "frontend" / name, frontend / name,
                        ignore=shutil.ignore_patterns(".env*", "credentials.json"))
    password = secrets.token_hex(16)
    settings = {
        "APP_DOMAIN": "ci.invalid", "POSTGRES_USER": "ci", "POSTGRES_DB": "ci",
        "POSTGRES_PASSWORD": password,
        "DATABASE_URL": f"postgresql+asyncpg://ci:{password}@db:5432/ci",
        "TELEGRAM_ENABLED": "false", "TELEGRAM_BOT_TOKEN": "", "TELEGRAM_CHANNEL_ID": "",
    }
    (directory / ".env").write_text(
        "".join(f"{key}={value}\n" for key, value in settings.items()), encoding="utf-8"
    )
    return settings


def run(directory: Path, config_only: bool):
    project = "sfcheck" + secrets.token_hex(8)
    env = {k: v for k, v in os.environ.items() if not k.startswith("COMPOSE_")}
    env.update(prepare(directory))

    def compose(*args, capture=False, override=None):
        extra = ["-f", override] if override else []
        result = subprocess.run(
            ["docker", "compose", "-p", project, "--env-file", ".env",
             "-f", "docker-compose.yml", "-f", "compose.ci.yml", *extra, *args],
            cwd=directory, env=env, check=True, text=True, stdout=subprocess.PIPE if capture else None,
        )
        return result.stdout.strip() if capture else None

    # Render production dependencies too, without ever starting the bot.
    full = json.loads(compose("--profile", "disabled", "config", "--format", "json", capture=True))
    bot = full["services"]["bot"]
    data_sync = full["services"]["data-sync"]
    if (bot["depends_on"]["migrate"]["condition"] != "service_completed_successfully"
            or bot["image"] != full["services"]["migrate"]["image"]
            or not any(v["source"] == "bot_tokens" for v in bot["volumes"])):
        raise RuntimeError("Missing bot migration dependency or persistent credentials")
    if (data_sync["depends_on"]["migrate"]["condition"] != "service_completed_successfully"
            or data_sync["image"] != full["services"]["migrate"]["image"]
            or data_sync["command"] != ["python", "-m", "pipeline.orchestrator.data_sync"]):
        raise RuntimeError("Data refresh must use the migrated application image")
    config = json.loads(compose("config", "--format", "json", capture=True))
    services = config["services"]
    volume = config["volumes"]["postgres_data"]
    if (set(services) != {"db", "migrate", "backend", "frontend"} or volume.get("external")
            or volume["name"] != project + "_postgres_data"
            or not config["networks"]["default"]["internal"]
            or services["backend"]["environment"]["TELEGRAM_ENABLED"] != "false"
            or services["backend"]["depends_on"]["migrate"]["condition"] != "service_completed_successfully"
            or services["migrate"]["command"] != ["alembic", "upgrade", "head"]
            or services["backend"]["image"] != services["migrate"]["image"]):
        raise RuntimeError("Unexpected Compose configuration")
    for name, service in services.items():
        if (service["container_name"] != f"{project}-{name}" or service.get("ports")
                or set(service["networks"]) != {"default"}
                or any(m["type"] != "volume" or m["source"] != "postgres_data"
                       for m in service.get("volumes", []))):
            raise RuntimeError(f"Unsafe service configuration: {name}")
    if config_only:
        print("Isolated Compose configuration OK")
        return

    def db(*args):
        return compose("exec", "-T", "db", *args, capture=True)

    def sql(query, database="ci"):
        return db("psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", "ci", "-d", database, "-Atc", query)

    def check_proxy():
        for path, expected in (("/api/v1/health", '"database":"ok"'), ("/games", 'id="root"')):
            body = compose("exec", "-T", "frontend", "wget", "-qO-",
                           "http://127.0.0.1" + path, capture=True)
            if expected not in body:
                raise RuntimeError(f"Unexpected Caddy response at {path}")

    up = ("--wait", "--wait-timeout", "120", "frontend")
    try:
        compose("build", "migrate", "frontend")
        compose("up", "--wait", "--wait-timeout", "120", "db")
        (directory / "fail.yml").write_text(
            "services:\n  migrate:\n    command: [alembic, upgrade, invalid_revision]\n",
            encoding="utf-8",
        )
        try:
            compose("up", *up, override="fail.yml")
        except subprocess.CalledProcessError:
            stopped = compose("ps", "--all", "--status", "exited", "--services", capture=True).splitlines()
            running = compose("ps", "--status", "running", "--services", capture=True).splitlines()
            if "migrate" not in stopped or running != ["db"]:
                raise RuntimeError("Migration failure did not isolate the database")
        else:
            raise RuntimeError("Invalid migration unexpectedly succeeded")
        compose("up", *up)
        check_proxy()
        sql("INSERT INTO games(name) VALUES ('CI restore probe')")
        probe = "SELECT version_num FROM alembic_version WHERE (SELECT count(*) FROM games WHERE name='CI restore probe') = 1"
        revision = sql(probe)
        if not revision:
            raise RuntimeError("Missing migration revision or probe")
        db("pg_dump", "-U", "ci", "-Fc", "-f", "/tmp/ci.dump", "ci")
        compose("stop", "frontend", "backend", "db")
        compose("up", *up)
        check_proxy()
        if sql(probe) != revision:
            raise RuntimeError("Database changed after restart")
        db("createdb", "-U", "ci", "restored")
        db("pg_restore", "-U", "ci", "--exit-on-error", "-d", "restored", "/tmp/ci.dump")
        if sql(probe, "restored") != revision:
            raise RuntimeError("Restored database differs from source")
        print(f"Restart and restore OK at {revision}")
    finally:
        compose("down", "--volumes", "--rmi", "local")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config-only", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="sfcheck-") as temp:
        run(Path(temp), args.config_only)
