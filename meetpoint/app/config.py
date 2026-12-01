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


    # ---------- recording / media ----------
    @property
    def media_dir(self) -> str:
        return os.getenv("MEDIA_DIR", "media")

    @property
    def keep_video(self) -> bool:
        return os.getenv("KEEP_VIDEO", "true").lower() in ("1", "true", "yes")

    @property
    def video_height(self) -> int:
        return int(os.getenv("VIDEO_HEIGHT", "480"))

    @property
    def storage_backend(self) -> str:
        return os.getenv("STORAGE_BACKEND", "local").lower()  # local | s3

    @property
    def s3(self) -> dict:
        return {
            "endpoint": os.getenv("S3_ENDPOINT", ""),  # R2: https://<account>.r2.cloudflarestorage.com
            "bucket": os.getenv("S3_BUCKET", ""),
            "key": os.getenv("S3_ACCESS_KEY", ""),
            "secret": os.getenv("S3_SECRET_KEY", ""),
            "region": os.getenv("S3_REGION", "auto"),
        }

    # ---------- transcription ----------
    @property
    def transcriber(self) -> str:
        return os.getenv("TRANSCRIBER", "local").lower()  # local | groq | openai

    @property
    def whisper_model(self) -> str:
        return os.getenv("WHISPER_MODEL", "small")

    @property
    def transcribe_language(self) -> str | None:
        return os.getenv("TRANSCRIBE_LANGUAGE") or None  # e.g. uk; empty = auto-detect

    @property
    def groq_key(self) -> str:
        return os.getenv("GROQ_API_KEY", "")

    @property
    def openai_key(self) -> str:
        return os.getenv("OPENAI_API_KEY", "")


settings = Settings()
