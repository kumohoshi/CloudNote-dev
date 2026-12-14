import click
from flask import abort, g, redirect, render_template, url_for


def init_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS operation_logs (
        id INTEGER PRIMARY KEY,
        actor INTEGER NOT NULL REFERENCES users(id),
        action TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")


def record(db, actor, action):
    db.execute("INSERT INTO operation_logs(actor, action) VALUES (?, ?)",
               (actor, action))


def install(app, get_db):
    @app.cli.command("set-role")
    @click.argument("username")
    @click.argument("role", type=click.Choice(["admin", "user"]))
    def set_role(username, role):
        """Change an existing account's role from the local console."""
        with get_db() as db:
            row = db.execute("SELECT id, role FROM users WHERE username=?",
                             (username,)).fetchone()
            if not row:
                raise click.ClickException("账号不存在，请先注册。")
            if row["role"] != role:
                db.execute("UPDATE users SET role=? WHERE id=?", (role, row["id"]))
                record(db, row["id"], "控制台设置角色为 " + role)
        click.echo(f"{username} -> {role}")

    @app.get("/admin")
    def dashboard():
        if not g.user:
            return redirect(url_for("auth"))
        if g.user["role"] != "admin":
            abort(403)
        db = get_db()
        users = db.execute("SELECT username, role, created_at FROM users ORDER BY id DESC").fetchall()
        logs = db.execute("""
            SELECT u.username, l.action, l.created_at
            FROM operation_logs l JOIN users u ON l.actor=u.id
            ORDER BY l.id DESC LIMIT 100
        """).fetchall()
        return render_template("admin.html", users=users, logs=logs)
