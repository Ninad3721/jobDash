import os
import secrets
from pathlib import Path
from zoneinfo import ZoneInfo

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql+psycopg://jobdash:jobdash@db:5432/jobdash")
DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
PUBLIC_URL = os.environ.get("PUBLIC_URL", "http://localhost:8420").rstrip("/")
COOKIE_SECURE = PUBLIC_URL.startswith("https://")
TZ = ZoneInfo(os.environ.get("TIMEZONE") or "Asia/Kolkata")


def _secret(env: str, filename: str) -> str:
    """Use the environment value, or create one on first start and keep it in the data volume."""
    if value := os.environ.get(env):
        return value
    path = DATA_DIR / filename
    try:
        # O_EXCL so the API and worker can't both create it with different values.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_urlsafe(32))
    except FileExistsError:
        pass
    return path.read_text().strip()


DATA_DIR.mkdir(parents=True, exist_ok=True)
SECRET_KEY = _secret("SECRET_KEY", "secret.key")
SETUP_TOKEN = _secret("SETUP_TOKEN", "setup.token")
