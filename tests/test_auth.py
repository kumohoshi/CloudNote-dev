import tempfile
import unittest
from pathlib import Path

from app import app, get_db


class AuthTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(app.config.update, app.config.copy())
        app.config.update(TESTING=True, DATABASE=Path(folder.name) / "test.db")
        self.client = app.test_client()
        self.client.get("/register")
        self.data = dict(username="cloud", password="sample-pass")
        with self.client.session_transaction() as session:
            self.data["csrf"] = session["csrf"]

    def register(self):
        result = self.client.post("/register", data=self.data, follow_redirects=True)
        self.assertIn("注册成功", result.text)

    def test_session(self):
        self.assertEqual(self.client.get("/").status_code, 302)
        self.register()
        result = self.client.post("/login", data=self.data, follow_redirects=True)
        self.assertIn("你好，cloud", result.text)
        with self.client.session_transaction() as session:
            csrf = session["csrf"]
        self.assertEqual(self.client.post("/logout", data={"csrf": csrf}).status_code, 302)
        self.assertEqual(self.client.get("/").location, "/login")

    def test_duplicate_and_hash(self):
        self.register()
        self.assertIn("已被使用", self.client.post("/register", data=self.data).text)
        with app.app_context():
            rows = get_db().execute("SELECT password_hash FROM users").fetchall()
            self.assertEqual(len(rows), 1)
            self.assertNotEqual(rows[0][0], self.data["password"])

    def test_wrong_password(self):
        self.register()
        self.data["password"] = "wrong-password"
        self.assertIn("不正确", self.client.post("/login", data=self.data).text)
        self.assertEqual(self.client.get("/").location, "/login")

    def test_form_validation(self):
        self.assertEqual(self.client.post("/register").status_code, 400)
        self.data["password"] = "abc"
        self.assertIn("密码需", self.client.post("/register", data=self.data).text)
