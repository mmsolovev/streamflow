"""Persistent bot credentials. The Compose volume belongs only to the bot."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
from tempfile import mkstemp

from backend.security.token_crypto import decrypt_token, encrypt_token


def store_path() -> Path | None:
    value = os.getenv("BOT_TOKEN_FILE")
    return Path(value) if value else None


def atomic_write(path: Path, text: str) -> None:
    fd, name = mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp:
            tmp.write(text)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def _identity() -> str:
    bot_id = os.getenv("BOT_ID", "")
    if not bot_id.isdecimal():
        raise RuntimeError("A numeric BOT_ID is required for the bot token store")
    return bot_id


def read_pair(path: Path) -> tuple[str, str] | None:
    try:
        encrypted = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    data = json.loads(decrypt_token(encrypted))
    if not isinstance(data, dict) or data.get("bot_id") != _identity():
        raise RuntimeError("Bot token store belongs to a different account")
    if not all(isinstance(data.get(k), str) and data[k] for k in ("access", "refresh")):
        raise RuntimeError("Incomplete bot token store")
    return data["access"], data["refresh"]


def write_pair(path: Path, access: str, refresh: str) -> None:
    if not access or not refresh:
        raise ValueError("Incomplete bot credentials")
    data = {"bot_id": _identity(), "access": access, "refresh": refresh}
    atomic_write(path, encrypt_token(json.dumps(data)))


@contextmanager
def exclusive_bot_store():
    """Only one Linux bot process may rotate credentials on the same volume."""
    path = store_path()
    if path is None:
        yield
        return
    import fcntl

    _identity()
    encrypt_token("startup-check")  # Fail before contacting Twitch if the key is missing.
    with path.with_name(path.name + ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Another bot owns this token store") from exc
        yield
