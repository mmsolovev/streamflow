"""Run the release script against shell functions, never against a Docker daemon."""
import os
from pathlib import Path
import subprocess

import pytest


SCRIPT = (Path(__file__).resolve().parents[1] / "deploy/deploy.sh").read_text(encoding="utf-8")
BASH = Path("C:/Program Files/Git/bin/bash.exe" if os.name == "nt" else "/bin/bash")
SHA = "a" * 40

STUBS = """
export DEPLOY_DIR=. BACKUP_DIR=./backups
git() {
    if [[ "$1" == rev-parse ]]; then echo "$CHECKOUT"; fi
}
docker() {
    echo "$*" >> calls
    if [[ -n "$REJECT" && "$*" == *"$REJECT"* ]]; then return 23; fi
    case "$*" in
        *pg_dump*) echo fixture ;;
        *pg_restore*) grep -q fixture ;;
        *printenv*) echo example.invalid ;;
    esac
}
curl() {
    echo "$*" >> calls
    if [[ -n "$REJECT" && "$*" == *"$REJECT"* ]]; then echo '<html>oops</html>'; return; fi
    case "$*" in
        */health) echo '{"database":"ok"}' ;;
        */games) echo '<div id="root"></div>' ;;
    esac
}
readonly -f git docker curl
"""


def release(tmp_path, reject="", checkout=SHA):
    env = {**os.environ, "DEPLOY_SHA": SHA, "CHECKOUT": checkout, "REJECT": reject}
    env.pop("BASH_ENV", None)
    result = subprocess.run([BASH, "-c", STUBS + SCRIPT], cwd=tmp_path, env=env,
                            text=True, capture_output=True, timeout=20)
    calls = tmp_path / "calls"
    return result, calls.read_text() if calls.exists() else ""


def test_deploy_probes_proxy_before_bot(tmp_path):
    result, calls = release(tmp_path)
    assert result.returncode == 0, result.stderr
    steps = ["stop frontend bot backend data-sync", "pg_dump", "pg_restore", "--exit-code-from migrate",
             "150 backend", "60 frontend", "/health", "/games", "150 bot", "30 data-sync", "compose ps"]
    positions = [calls.index(step) for step in steps]
    assert positions == sorted(positions)
    assert SHA in next((tmp_path / "backups").iterdir()).name


def test_wrong_revision_never_reaches_compose(tmp_path):
    result, calls = release(tmp_path, checkout="b" * 40)
    assert result.returncode != 0
    assert not calls


@pytest.mark.parametrize(("failure", "forbidden"), [
    ("pg_dump", "--exit-code-from"),
    ("pg_restore", "--exit-code-from"),
    ("--exit-code-from", "150 backend"),
    ("150 backend", "60 frontend"),
    ("60 frontend", "150 bot"),
    ("/health", "150 bot"),
    ("/games", "150 bot"),
    ("150 bot", "compose ps"),
])
def test_failed_step_blocks_later_services(tmp_path, failure, forbidden):
    result, calls = release(tmp_path, reject=failure)
    assert result.returncode != 0
    assert failure in calls
    assert forbidden not in calls
