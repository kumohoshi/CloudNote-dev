"""WSGI entry point for the HTTPS deployment."""
from pathlib import Path

from app import app as application

data = Path.home() / ".cloudnote"
data.mkdir(mode=0o700, exist_ok=True)
secret = (data / "secret").read_text(encoding="ascii").strip()
if len(secret) < 32:
    raise RuntimeError("Generate a private CloudNote session key before deployment.")

application.config.update(
    SECRET_KEY=secret,
    DATABASE=data / "cloudnote.sqlite3",
    SESSION_COOKIE_SECURE=True,
)


@application.get("/version")
def version():
    build = Path(__file__).with_name("release.txt")
    return (build.read_text(encoding="ascii").strip() if build.exists() else "local",
            200, {"Content-Type": "text/plain", "Cache-Control": "no-store"})
