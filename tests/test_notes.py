import tempfile
import unittest
from pathlib import Path

from app import app, get_db


class NotesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(app.config.update, app.config.copy())
        app.config.update(TESTING=True, DATABASE=Path(tmp.name)/"test.db")
        self.client = app.test_client()
        self.login("first")
        self.post("/categories", name="课程")
        self.data = dict(title="CloudNote", body="笔记正文", category="1",
                         state="draft", tags="学习，Flask,学习")
        self.assertIn("草稿已保存", self.post("/notes/save", **self.data).text)

    def post(self, path, **data):
        with self.client.session_transaction() as s:
            data["csrf"] = s["csrf"]
        return self.client.post(path, data=data, follow_redirects=True)

    def login(self, name):
        self.client.get("/register")
        data = dict(username=name, password="test-only")
        self.post("/register", **data)
        self.post("/login", **data)

    def test_search_and_edit(self):
        for args in (dict(q="cloudnote"), dict(q="正文"), dict(tag="学习"),
                     dict(cat=1), dict(view="draft")):
            self.assertIn("笔记正文", self.client.get("/notes", query_string=args).text)
        self.assertNotIn("笔记正文", self.client.get("/notes?q=missing").text)
        self.data.update(id=1, revision=1, state="saved", body="云"*3000, tags="新标签")
        page = self.post("/notes/save", **self.data).text
        self.assertIn("云"*3000, page)
        self.assertNotIn("Flask", page)
        self.assertEqual(self.post("/notes/save", **self.data).status_code, 409)

    def test_other_account(self):
        self.post("/logout")
        self.login("second")
        page = self.client.get("/notes").text
        for text in ["笔记正文", "课程", "学习"]:
            self.assertNotIn(text, page)
        for action in ["trash", "restore", "purge"]:
            self.assertEqual(self.post("/notes/1/"+action, revision=1).status_code, 404)
        self.assertEqual(self.post("/notes/save", **self.data).status_code, 404)
        self.data.update(category="", id=1, revision=1)
        self.assertEqual(self.post("/notes/save", **self.data).status_code, 404)

    def test_trash(self):
        self.assertEqual(self.post("/notes/1/purge", revision=1).status_code, 409)
        self.post("/notes/1/trash", revision=1)
        self.assertIn("笔记正文", self.client.get("/notes?view=trash").text)
        self.post("/notes/1/restore", revision=2)
        self.assertIn("笔记正文", self.client.get("/notes?view=draft").text)
        self.post("/notes/1/trash", revision=3)
        self.post("/notes/1/purge", revision=4)
        with app.app_context():
            for table in ("notes", "tags", "note_tags"):
                self.assertFalse(get_db().execute("SELECT * FROM "+table).fetchall())

    def test_categories(self):
        self.assertIn("期末", self.post("/categories", rename=1, name="期末").text)
        page = self.post("/categories", remove=1).text
        self.assertIn("未分类", page)
        self.assertIn("笔记正文", page)
