import os
import secrets
import tempfile
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()

DATA_DIR = Path(os.getenv("DATA_DIR") or "data")
RADICALE_URL = (os.getenv("RADICALE_URL") or "").rstrip("/")
RADICALE_PUBLIC_URL = (os.getenv("RADICALE_PUBLIC_URL") or "").rstrip("/")
RADICALE_PORT = os.getenv("RADICALE_PORT") or "5232"
RADICALE_PASSWORD_FILE = Path(os.getenv("RADICALE_PASSWORD_FILE") or DATA_DIR / "caldav-password")
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME") or "admin"
PUBLIC_SCHEDULE = os.getenv("PUBLIC_SCHEDULE", "true").strip().lower() not in {"false", "0", "no", "off"}
TZ = ZoneInfo("Europe/Moscow")

try:
    INSTITUTION_ID = int(os.getenv("INSTITUTION_ID") or "84")
except ValueError:
    INSTITUTION_ID = 84


def write_private_file(path: Path, data: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as file:
        temp = Path(file.name)
        file.write(data)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def persistent_secret(name: str) -> str:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = DATA_DIR / name
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=DATA_DIR, delete=False, mode="w", encoding="ascii") as file:
            temp = Path(file.name)
            file.write(secrets.token_urlsafe(32) + "\n")
        try:
            os.link(temp, path)
        except FileExistsError:
            pass
        finally:
            temp.unlink()
    return path.read_text(encoding="ascii").strip()


def admin_password() -> str:
    value = os.getenv("ADMIN_PASSWORD")
    return value if value and value not in {
        "change_this_to_strong_password", "super_secret_password_123",
    } else persistent_secret("admin-password")


def sync_api_key() -> str:
    value = os.getenv("SYNC_API_KEY")
    return value if value and value not in {
        "your_secret_tampermonkey_api_key", "my_super_secret_tampermonkey_key_999",
    } else persistent_secret("sync-api-key")


if __name__ == "__main__":
    print(f"{ADMIN_USERNAME}: {admin_password()}")
