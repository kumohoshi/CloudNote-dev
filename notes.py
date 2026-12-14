"""CloudNote private notebook. All user-facing queries are owner scoped."""
from flask import abort, flash, g, redirect, render_template, request, url_for

SCHEMA = """
CREATE TABLE IF NOT EXISTS categories(
    id INTEGER PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users(id),
    name TEXT NOT NULL, UNIQUE(owner,name)
);
CREATE TABLE IF NOT EXISTS notes(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner INTEGER NOT NULL REFERENCES users(id),
    title TEXT NOT NULL, body TEXT NOT NULL,
    category INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    state TEXT NOT NULL CHECK(state IN ('draft','saved')),
    trashed INTEGER NOT NULL DEFAULT 0,
    updated TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS owner_notes ON notes(owner,trashed,updated);
CREATE TABLE IF NOT EXISTS tags(
    id INTEGER PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users(id),
    name TEXT NOT NULL, UNIQUE(owner,name)
);
CREATE TABLE IF NOT EXISTS note_tags(
    note INTEGER REFERENCES notes(id) ON DELETE CASCADE,
    tag INTEGER REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY(note,tag)
);
"""


from admin import record


def install(app, get_db):
    @app.before_request
    def open_notebook():
        if request.endpoint not in {"workspace", "save_note", "change", "category"}:
            return
        if not g.user:
            return redirect(url_for("auth"))
        g.owner = g.user["id"]
        get_db().executescript(SCHEMA)

    def home(**params):
        return redirect(url_for("workspace", **params))

    def owned(note_id):
        row = get_db().execute(
            "SELECT * FROM notes WHERE id=? AND owner=?", (note_id, g.owner)
        ).fetchone()
        if row is None:
            abort(404)
        return row

    @app.get("/notes")
    def workspace():
        db = get_db()
        args = request.args
        mode = args.get("view", "all")
        query = args.get("q", "").strip()[:100]
        cat = args.get("cat", type=int)
        tag = args.get("tag", "")
        sql = """
        SELECT n.*, c.name AS folder,
            (SELECT group_concat(t.name, ', ') FROM tags t JOIN note_tags nt
             ON t.id=nt.tag WHERE nt.note=n.id AND t.owner=n.owner) AS labels
        FROM notes n LEFT JOIN categories c ON c.id=n.category AND c.owner=n.owner
        WHERE n.owner=? AND n.trashed=?"""
        params = [g.owner, mode == "trash"]
        if mode == "draft":
            sql += " AND n.state='draft'"
        if cat:
            sql += " AND n.category=?"
            params.append(cat)
        if tag:
            sql += """ AND EXISTS (SELECT 1 FROM note_tags nt JOIN tags t
                       ON t.id=nt.tag WHERE nt.note=n.id AND t.name=? AND t.owner=n.owner)"""
            params.append(tag)
        rows = db.execute(sql+" ORDER BY n.updated DESC,n.id DESC", params).fetchall()
        rows = [r for r in rows if query.casefold() in
                " ".join([r["title"], r["body"], r["labels"] or ""]).casefold()]
        selected = args.get("id", type=int)
        current = next((r for r in rows if r["id"] == selected), None)
        if not selected and rows and "new" not in args:
            current = rows[0]
        folders = db.execute("SELECT * FROM categories WHERE owner=? ORDER BY name",
                             (g.owner,)).fetchall()
        tags = db.execute("""SELECT DISTINCT t.name FROM tags t JOIN note_tags nt
            ON t.id=nt.tag JOIN notes n ON n.id=nt.note
            WHERE t.owner=? AND n.owner=t.owner AND n.trashed=0 ORDER BY t.name""",
                          (g.owner,)).fetchall()
        return render_template("notes.html", rows=rows, note=current,
                               folders=folders, tags=tags, mode=mode, cat=cat,
                               filters=dict(view=mode, q=query, cat=cat, tag=tag))

    def check_version(row):
        if request.form.get("revision", type=int) != row["revision"]:
            abort(409, "笔记已变更，请返回并复制未保存的内容，再刷新。")

    def clean_tags(db):
        db.execute("""DELETE FROM tags WHERE owner=? AND NOT EXISTS
                    (SELECT 1 FROM note_tags WHERE tag=tags.id)""", (g.owner,))

    @app.post("/notes/save")
    def save_note():
        form = request.form
        title = form["title"].strip()
        body = form["body"]
        state = form["state"]
        cat = int(form["category"]) if form["category"].isdigit() else None
        labels = {x.strip() for x in form.get("tags","").replace("，",",").split(",")
                  if x.strip()}
        if (not 1 <= len(title) <= 100 or len(body) > 3000
                or state not in ("draft","saved") or len(labels) > 10
                or any(len(x) > 24 for x in labels)):
            abort(400, "请检查标题、正文或标签长度，返回修改后重试。")
        db = get_db()
        with db:
            db.execute("BEGIN IMMEDIATE")
            if cat and not db.execute("SELECT 1 FROM categories WHERE id=? AND owner=?",
                                      (cat, g.owner)).fetchone():
                abort(404)
            values = (title, body, state, cat, g.owner)
            if form.get("id"):
                row = owned(form["id"])
                check_version(row)
                if row["trashed"]:
                    abort(409)
                nid = row["id"]
                db.execute("""UPDATE notes SET title=?,body=?,state=?,category=?,
                    revision=revision+1,updated=strftime('%Y-%m-%d %H:%M:%f','now')
                    WHERE owner=? AND id=?""", values+(nid,))
                db.execute("DELETE FROM note_tags WHERE note=?", (nid,))
            else:
                nid = db.execute("""INSERT INTO notes(title,body,state,category,owner,updated)
                    VALUES(?,?,?,?,?,strftime('%Y-%m-%d %H:%M:%f','now'))""", values).lastrowid
            record(db, g.owner, "编辑笔记" if form.get("id") else "新建笔记")
            for label in sorted(labels):
                db.execute("INSERT OR IGNORE INTO tags(owner,name) VALUES(?,?)",
                           (g.owner,label))
                db.execute("""INSERT INTO note_tags SELECT ?,id FROM tags
                            WHERE owner=? AND name=?""", (nid,g.owner,label))
            clean_tags(db)
        flash("草稿已保存" if state=="draft" else "笔记已保存")
        return home(id=nid)

    @app.post("/notes/<int:nid>/<action>")
    def change(nid, action):
        db = get_db()
        with db:
            db.execute("BEGIN IMMEDIATE")
            row = owned(nid)
            check_version(row)
            if action not in ("trash","restore","purge") or bool(row["trashed"]) != (action!="trash"):
                abort(409)
            if action == "purge":
                db.execute("DELETE FROM notes WHERE id=? AND owner=?", (nid,g.owner))
                clean_tags(db)
            else:
                db.execute("UPDATE notes SET trashed=?, revision=revision+1 WHERE id=? AND owner=?",
                           (action=="trash",nid,g.owner))
            record(db, g.owner, dict(trash="移入回收站", restore="恢复笔记", purge="彻底删除")[action])
        flash(dict(trash="已移入回收站",restore="笔记已恢复",purge="笔记已彻底删除")[action])
        return home(view="trash" if action=="purge" else "all",
                    id=nid if action=="restore" else None)

    @app.post("/categories")
    def category():
        db = get_db()
        form = request.form
        name = form.get("name","").strip()
        with db:
            if form.get("remove"):
                result = db.execute("DELETE FROM categories WHERE owner=? AND id=?",
                           (g.owner,form["remove"]))
                flash("已删除分类，原有笔记仍保留")
                if result.rowcount:
                    record(db, g.owner, "删除分类")
            elif 1 <= len(name) <= 24:
                if form.get("rename"):
                    result = db.execute("UPDATE OR IGNORE categories SET name=? WHERE owner=? AND id=?",
                                        (name,g.owner,form["rename"]))
                else:
                    result = db.execute("INSERT OR IGNORE INTO categories(owner,name) VALUES(?,?)",
                                        (g.owner,name))
                if result.rowcount:
                    record(db, g.owner, "重命名分类" if form.get("rename") else "新建分类")
                flash("分类已更新" if result.rowcount else "分类重复或不存在")
            else:
                flash("请填写 1–24 个字符的分类名")
        return home()
