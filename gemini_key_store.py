import os
import tempfile
from pathlib import Path


KEY_FILE = Path(__file__).resolve().parent / ".resq-local" / "gemini-key"


def read_saved_key() -> str:
    try:
        return KEY_FILE.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return ""


def save_key(key: str) -> None:
    key = key.strip()
    if not key or len(key) > 256 or any(character.isspace() for character in key):
        raise ValueError("Invalid API key format")

    KEY_FILE.parent.mkdir(mode=0o700, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=KEY_FILE.parent)
    temporary_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as temporary:
            temporary.write(key)
        temporary_path.replace(KEY_FILE)
    finally:
        temporary_path.unlink(missing_ok=True)


def remove_saved_key() -> None:
    KEY_FILE.unlink(missing_ok=True)
