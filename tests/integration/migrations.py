import os
from pathlib import Path
import subprocess
import sys


def upgrade(url: str, target: str) -> None:
    """Run the same Alembic entry point as deployment, against the test database."""
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", target],
        cwd=Path(__file__).resolve().parents[2],
        env={**os.environ, "DATABASE_URL": url},
        check=True,
    )
