import os
from pathlib import Path
import subprocess
import sys


def run_alembic(url: str, *args: str) -> None:
    """Run the same Alembic entry point as deployment, against the test database."""
    subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=Path(__file__).resolve().parents[2],
        env={**os.environ, "DATABASE_URL": url},
        check=True,
    )


def upgrade(url: str, target: str) -> None:
    run_alembic(url, "upgrade", target)
