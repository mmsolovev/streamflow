"""Check or regenerate the production API snapshot without running ASGI lifespan."""
import argparse
from contextlib import chdir
from difflib import unified_diff
from itertools import islice
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

SNAPSHOT = Path(__file__).resolve().parents[1] / "frontend" / "openapi.json"


def schema():
    # Run only in this CLI process. Ignore the developer's dotenv files and
    # isolate backend settings (pydantic reads .env relative to cwd).
    os.environ.update(
        PYTHON_DOTENV_DISABLED="1",
        TELEGRAM_ENABLED="false",
        TELEGRAM_BOT_TOKEN="",
        TELEGRAM_CHANNEL_ID="",
        DATABASE_URL="postgresql+asyncpg://tests:tests@127.0.0.1:1/tests",
        BACKEND_API_PREFIX="/api/v1",
    )
    with TemporaryDirectory() as folder, chdir(folder):
        from unittest.mock import patch

        with patch("utils.logger.configure_logging"):
            from backend.main import app
        return app.openapi()


def check(document, path):
    previous = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if previous == document:
        return True
    old, new = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True).splitlines()
                for value in (previous, document))
    diff = unified_diff(old, new, fromfile="frontend/openapi.json", tofile="FastAPI", lineterm="")
    print("\n".join(islice(diff, 80)), file=sys.stderr)
    print("Run python -m tests.openapi --write and npm --prefix frontend run gen:api:file", file=sys.stderr)
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Replace frontend/openapi.json")
    args = parser.parse_args()
    document = schema()
    if any(route.startswith("/api/sandbox") for route in document["paths"]):
        raise ValueError("Sandbox routes in production OpenAPI")
    if args.write:
        SNAPSHOT.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8", newline="\n")
    return 0 if check(document, SNAPSHOT) else 1


if __name__ == "__main__":
    sys.exit(main())
