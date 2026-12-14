"""Deploy tested application files only. Dependencies are managed separately."""
import os
from pathlib import Path
import re
import subprocess
import time

API = "https://www.pythonanywhere.com/api/v0/user/YXXY"
SITE = "yxxy.pythonanywhere.com"
FILES = ("app.py", "admin.py", "notes.py", "cloudnote_wsgi.py",
         "templates/admin.html", "templates/index.html", "templates/notes.html",
         "static/cloud.css", "static/notes.css", "release.txt")


def deploy():
    token = os.environ.pop("PA_TOKEN", "")
    if not token:
        raise SystemExit("Configure PA_TOKEN in GitHub Actions secrets")
    sha = os.environ["GITHUB_SHA"]
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Invalid commit")
    Path("release.txt").write_text(sha, encoding="ascii")
    for name in FILES:
        if not Path(name).is_file() or not Path(name).resolve().is_relative_to(Path.cwd()):
            raise ValueError(name)

    def api(path, *args):
        subprocess.run(["curl", "-fsS", "--max-time", "30", "-o", "/dev/null",
                        "-H", "@-", *args, API + path],
                       input=f"Authorization: Token {token}\n", text=True, check=True)

    app = f"/webapps/{SITE}/"
    api(app)
    for name in FILES:
        print("Uploading", name, flush=True)
        api("/files/path/home/YXXY/CloudNote-dev/" + name, "-F", "content=@" + name)
    api(app + "reload/", "-X", "POST")
    for _ in range(12):
        response = subprocess.run(["curl", "-fsS", "--max-time", "10",
                                   f"https://{SITE}/version"], capture_output=True, text=True)
        if response.returncode == 0 and response.stdout.strip() == sha:
            print("Verified live commit", sha)
            return
        time.sleep(5)
    raise SystemExit("Live version mismatch. Check PythonAnywhere Web error log.")


if __name__ == "__main__":
    deploy()
