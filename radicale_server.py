import os
import secrets
from pathlib import Path

import bcrypt


def main():
    password_path = Path("/radicale-config/caldav-password")
    password_path.parent.mkdir(parents=True, exist_ok=True)
    if not password_path.exists():
        temp = password_path.with_suffix(".tmp")
        temp.write_text(secrets.token_urlsafe(32) + "\n", encoding="ascii")
        temp.chmod(0o600)
        temp.replace(password_path)
    password = password_path.read_text(encoding="ascii").strip().encode()
    users_path = password_path.with_name("users")
    hashed = bcrypt.hashpw(password, bcrypt.gensalt()).decode()
    users_path.write_text(f"schedule:{hashed}\n", encoding="ascii")
    users_path.chmod(0o600)
    os.execvp("radicale", ["radicale", "--config", "/app/radicale.ini"])


if __name__ == "__main__":
    main()
