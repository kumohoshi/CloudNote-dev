import tempfile
import unittest
from pathlib import Path

from app import app


class AdminTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(app.config.update, app.config.copy())
        app.config.update(TESTING=True, DATABASE=Path(tmp.name) / "admin.db")
        self.client = app.test_client()
        self.runner = app.test_cli_runner()

    def post(self, path, **data):
        with self.client.session_transaction() as session:
            data["csrf"] = session["csrf"]
        return self.client.post(path, data=data, follow_redirects=True)

    def account(self, name):
        self.client.get("/register")
        data = dict(username=name, password="test-only", role="admin")
        self.post("/register", **data)
        self.post("/login", **data)

    def test_permissions(self):
        self.assertEqual(self.client.get("/admin").location, "/login")
        self.account("cloud")
        self.assertEqual(self.client.get("/admin").status_code, 403)
        self.assertNotEqual(self.runner.invoke(args=["set-role","unknown","admin"]).exit_code, 0)
        for role, code in [("admin", 200), ("user", 403)]:
            result = self.runner.invoke(args=["set-role", "cloud", role])
            self.assertEqual(result.exit_code, 0)
            self.assertEqual(self.client.get("/admin").status_code, code)

    def test_private_logs(self):
        self.account("writer")
        self.post("/notes/save", title="private-title", body="private-body",
                  category="", state="saved", tags="private-tag")
        self.post("/logout")
        self.account("manager")
        self.runner.invoke(args=["set-role", "manager", "admin"])
        self.assertIn("/admin", self.client.get("/notes").text)
        page = self.client.get("/admin").text
        for value in ("writer", "manager", "注册账号", "新建笔记", "退出登录", "普通用户"):
            self.assertIn(value, page)
        for value in ("private-", "test-only", "scrypt:"):
            self.assertNotIn(value, page)
