import os
import notes
import admin
import secrets
import sqlite3
from pathlib import Path

from flask import (Flask, abort, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"], timeout=5)
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.row_factory = sqlite3.Row
        g.db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        admin.init_schema(g.db)
    return g.db


app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.getenv("CLOUDNOTE_SECRET") or secrets.token_hex(32),
    DATABASE=Path(app.instance_path) / "cloudnote.sqlite3",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    MAX_CONTENT_LENGTH=65536,
)


@app.teardown_appcontext
def close_db(error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


@app.before_request
def prepare_request():
    if request.endpoint == "static":
        return
    if request.method == "POST":
        token = session.get("csrf")
        if not token or not secrets.compare_digest(
            token.encode(), request.form.get("csrf", "").encode()
        ):
            abort(400, "页面已过期，请刷新后重试。")
    elif "csrf" not in session:
        session["csrf"] = secrets.token_hex(24)
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    g.user = None
    if "user_id" in session:
        g.user = get_db().execute(
            "SELECT id, username, role FROM users WHERE id = ?", (session["user_id"],)
        ).fetchone()


@app.get("/")
def index():
    if not g.user:
        return redirect(url_for("auth"))
    return redirect(url_for("workspace"))


@app.route("/login", methods=["GET", "POST"])
@app.route("/register", methods=["GET", "POST"], endpoint="register")
def auth():
    if g.user:
        return redirect(url_for("index"))
    registering = request.endpoint == "register"
    name = request.form.get("username", "").strip()
    error = None
    if request.method == "POST":
        password = request.form.get("password", "")
        if not 2 <= len(name) <= 32 or not 8 <= len(password) <= 128:
            error = "用户名需为 2–32 个字符，密码需为 8–128 个字符。"
        elif registering:
            db = get_db()
            try:
                with db:
                    created = db.execute(
                        "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                        (name, generate_password_hash(password)),
                    )
                    admin.record(db, created.lastrowid, "注册账号")
            except sqlite3.IntegrityError:
                error = "用户名已被使用，请换一个试试。"
            else:
                return redirect(url_for("auth", created=1))
        else:
            user = get_db().execute(
                "SELECT * FROM users WHERE username = ?", (name,)
            ).fetchone()
            if user and check_password_hash(user["password_hash"], password):
                with get_db() as db:
                    admin.record(db, user["id"], "登录")
                session.clear()
                session["user_id"] = user["id"]
                return redirect(url_for("index"))
            error = "用户名或密码不正确。"
    return render_template("index.html", registering=registering,
                           error=error, name=name[:32])


@app.post("/logout")
def logout():
    if g.user:
        with get_db() as db:
            admin.record(db, g.user["id"], "退出登录")
    session.clear()
    return redirect(url_for("auth"))


notes.install(app, get_db)
admin.install(app, get_db)


if __name__ == "__main__":
    app.run()
