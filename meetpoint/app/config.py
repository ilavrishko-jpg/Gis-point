import os
from pathlib import Path


def _load_dotenv() -> None:
    env = Path(__file__).resolve().parent.parent / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()


class Settings:
    @property
    def anthropic_key(self) -> str:
        return os.getenv("ANTHROPIC_API_KEY", "")

    @property
    def model(self) -> str:
        return os.getenv("MEETPOINT_MODEL", "claude-opus-5-5")

    @property
    def tldv_key(self) -> str:
        return os.getenv("TLDV_API_KEY", "")

    @property
    def internal_domain(self) -> str:
        return os.getenv("INTERNAL_DOMAIN", "gis-point.com").lower()

    @property
    def db_path(self) -> str:
        return os.getenv("MEETPOINT_DB", "meetpoint.db")

    @property
    def odoo(self) -> dict:
        return {
            "url": os.getenv("ODOO_URL", ""),
            "db": os.getenv("ODOO_DB", ""),
            "user": os.getenv("ODOO_USER", ""),
            "key": os.getenv("ODOO_API_KEY", ""),
        }

    @property
    def odoo_ready(self) -> bool:
        return all(self.odoo.values())

    @property
    def app_user(self) -> str:
        return os.getenv("APP_USER", "admin")

    @property
    def app_password(self) -> str:
        return os.getenv("APP_PASSWORD", "")


settings = Settings()
